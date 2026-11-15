"""Optional chunk-level lexical/vector fusion over an existing local index."""
from contextlib import closing
from functools import lru_cache

from .index import _snapshot_files, exact_hits
from .retrieval import Hit, ranked_hits, tokens


def lexical_rerank(pairs):
    """Rerank a shortlist by the fraction of distinct query tokens in each chunk."""
    return [len(set(tokens(query)) & set(tokens(text))) / max(1, len(set(tokens(query))))
            for query, text in pairs]


def hybrid_hits(connection, snapshot, query, query_vector, *, model_revision,
                limit=20, candidates=100, rerank=None, chunk_lines=None):
    """Fuse BM25 line hits mapped to chunks with exact cosine ranks.

    An optional local reranker scores at most `candidates` (query, chunk text)
    pairs; it must return one numeric score per pair in the same order.
    """
    if type(limit) is not int or type(candidates) is not int or not 1 <= limit <= candidates <= 200:
        raise ValueError('require 1 <= limit <= candidates <= 200')
    _, snapshot_id = _snapshot_files(snapshot)
    owned_transaction = not connection.in_transaction
    if owned_transaction:
        connection.execute('BEGIN')
    try:
        metadata = connection.execute('SELECT snapshot_id, model_revision, chunk_lines FROM index_metadata WHERE singleton = 1').fetchone()
        if not metadata or metadata[:2] != (snapshot_id, model_revision) or (chunk_lines is not None and metadata[2] != chunk_lines):
            raise ValueError('index snapshot or model revision does not match')
        chunks = connection.execute('SELECT path, start, end FROM chunk ORDER BY path, start').fetchall()
        by_path = {}
        for path, start, end in chunks:
            by_path.setdefault(path, []).append((start, end))
        lexical = []
        seen = set()
        for hit in ranked_hits(snapshot, query, limit=candidates):
            for start, end in by_path.get(hit.path, []):
                if start <= hit.start <= end:
                    key = (hit.path, start, end)
                    if key not in seen:
                        seen.add(key)
                        lexical.append(key)
                    break
        vector = [(h.path, h.start, h.end) for h in exact_hits(
            connection, query_vector, model_revision=model_revision, limit=candidates)]
        scores = {}
        for ranking in (lexical, vector):
            for rank, key in enumerate(ranking, 1):
                scores[key] = scores.get(key, 0.0) + 1 / (60 + rank)
        ranked = sorted(scores, key=lambda k: (-scores[k], k))[:candidates]
        if rerank:
            import math
            pairs = [(query, snapshot.policy.sanitize_text('\n'.join(snapshot.lines(path)[start - 1:end])))
                     for path, start, end in ranked]
            values = list(rerank(pairs))
            if len(values) != len(ranked) or any(type(v) not in (int, float) or not math.isfinite(v) for v in values):
                raise ValueError('reranker must return one finite numeric score per candidate')
            scores = dict(zip(ranked, values))
            ranked.sort(key=lambda k: (-scores[k], k))
        return [Hit(snapshot_id, path, start, end, scores[path, start, end], 'reranked' if rerank else 'hybrid')
                for path, start, end in ranked[:limit]]
    finally:
        if owned_transaction:
            connection.rollback()


MODEL = 'nomic-ai/CodeRankEmbed'
REVISION = '3c4b60807d71f79b43f3c4363786d9493691f8b1'
MODEL_REVISION = REVISION + ':max512'
PREFIX = 'Represent this query for searching relevant code: '


def hybrid_search(snapshot, settings, query, *, rerank=False):
    """Query a prebuilt local index; only complete returned lines count as evidence."""
    import os
    import sqlite3
    from pathlib import Path
    from .tools import ToolError

    if not query.strip():
        raise ToolError('query must not be empty', 'bad_args')
    query = snapshot.policy.sanitize_text(query)
    directory = os.environ.get('COMPANION_HYBRID_INDEX_DIR')
    if not directory or not Path(directory).is_absolute() or Path(snapshot.name).name != snapshot.name:
        raise ToolError('an absolute COMPANION_HYBRID_INDEX_DIR and named snapshot are required', 'unavailable')
    index = Path(directory) / f'hybrid-{snapshot.name}-{MODEL_REVISION.replace(":", "-")}.sqlite3'
    if not index.is_file():
        raise ToolError('no prebuilt hybrid index for this snapshot', 'unavailable')
    try:
        model = _embedding_model()
        vector = model.encode(PREFIX + query).tolist()
        scorer = lexical_rerank if rerank else None
        # closing releases the file, the plain context manager only commits
        with closing(sqlite3.connect(index.as_uri() + '?mode=ro', uri=True)) as connection:
            hits = hybrid_hits(connection, snapshot, query, vector, model_revision=MODEL_REVISION,
                               limit=min(10, settings.max_search_hits), candidates=100, rerank=scorer,
                               chunk_lines=40)
    except (ImportError, OSError, RuntimeError, sqlite3.Error, ValueError) as error:
        raise ToolError(f'hybrid index or local model unavailable ({type(error).__name__})', 'unavailable') from error
    rows, evidence = [], []
    used = 0
    for hit in hits:
        for number in range(hit.start, hit.end + 1):
            text = snapshot.lines(hit.path)[number - 1]
            row = f'{hit.path}:{number}: {text}'
            if used + len(row) + 1 > settings.max_observation_chars:
                continue
            rows.append(row)
            evidence.append((hit.path, number, number))
            used += len(row) + 1
    return ('\n'.join(rows) if rows else 'No source lines fit the observation budget.'), evidence


@lru_cache(maxsize=1)
def _embedding_model():
    from sentence_transformers import SentenceTransformer
    import torch
    torch.set_num_threads(4)
    model = SentenceTransformer(MODEL, revision=REVISION, trust_remote_code=True,
                                device='cpu', local_files_only=True)
    model.max_seq_length = 512
    return model
