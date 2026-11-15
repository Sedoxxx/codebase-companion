"""Run the fixed three-task offline retrieval comparison; no provider calls."""
import json
import sqlite3
import time
from pathlib import Path

import torch
from sentence_transformers import SentenceTransformer

from companion.hybrid import MODEL, MODEL_REVISION, PREFIX, REVISION, hybrid_hits, lexical_rerank
from companion.index import _snapshot_files, update_index
from companion.retrieval import ranked_hits
from companion.tasks import load_tasks
from companion.tools import Snapshot

def main():
    torch.set_num_threads(4)
    model = SentenceTransformer(MODEL, revision=REVISION, trust_remote_code=True, device='cpu')
    model.max_seq_length = 512
    tasks = load_tasks('dev')
    indexes = {}
    rows = []
    for task in tasks:
        repo = task['repo']
        if repo not in indexes:
            snapshot = Snapshot.load(repo)
            db = sqlite3.connect(f'/private/tmp/hybrid-{repo}-{MODEL_REVISION.replace(":", "-")}.sqlite3')
            start = time.perf_counter()
            try:
                existing = db.execute('SELECT snapshot_id, model_revision, chunk_lines FROM index_metadata').fetchone()
            except sqlite3.OperationalError:
                existing = None
            if existing == (_snapshot_files(snapshot)[1], MODEL_REVISION, 40):
                stats = {'snapshot_id': existing[0], 'reused_index': True}
                index_seconds = None
            else:
                texts = []
                for path in sorted(snapshot.files()):
                    captured = snapshot.lines(path)
                    lines = snapshot.policy.sanitize_text('\n'.join(captured)).split('\n') if captured else []
                    texts.extend('\n'.join(lines[i:i+40]) for i in range(0, len(lines), 40))
                texts = list(dict.fromkeys(text for text in texts if text.strip()))
                vectors = model.encode(texts, batch_size=4, show_progress_bar=True)
                embeddings = dict(zip(texts, vectors))
                stats = update_index(db, snapshot, lambda text: embeddings[text].tolist(),
                                     model_revision=MODEL_REVISION, chunk_lines=40)
                index_seconds = time.perf_counter() - start
            indexes[repo] = (snapshot, db, index_seconds, stats)
        snapshot, db, index_seconds, stats = indexes[repo]
        chunks = db.execute('SELECT path, start, end FROM chunk ORDER BY path, start').fetchall()
        t = time.perf_counter()
        lexical = []
        for hit in ranked_hits(snapshot, task['ticket'], limit=100):
            key = next(((p, a, b) for p, a, b in chunks if p == hit.path and a <= hit.start <= b), None)
            if key and key not in lexical:
                lexical.append(key)
        lexical = lexical[:10]
        lexical_seconds = time.perf_counter() - t
        t = time.perf_counter()
        vector = model.encode(PREFIX + task['ticket']).tolist()
        query_seconds = time.perf_counter() - t
        t = time.perf_counter()
        hits = hybrid_hits(db, snapshot, task['ticket'], vector, model_revision=MODEL_REVISION, limit=10, candidates=100)
        hybrid_seconds = time.perf_counter() - t + query_seconds
        t = time.perf_counter()
        reranked = hybrid_hits(db, snapshot, task['ticket'], vector, model_revision=MODEL_REVISION, limit=10,
                               candidates=100, rerank=lexical_rerank)
        rerank_seconds = time.perf_counter() - t + query_seconds
        def score(found):
            return [any(p == item['span'][0] and a <= item['span'][2] and b >= item['span'][1]
                        for p, a, b in found) for item in task['checklist']]
        rows.append({'task_id': task['id'], 'repo': repo, 'snapshot_id': stats['snapshot_id'],
                     'index_seconds': index_seconds, 'index_stats': stats,
                     'lexical_hits': lexical,
                     'hybrid_hits': [(h.path,h.start,h.end) for h in hits],
                     'reranked_hits': [(h.path,h.start,h.end) for h in reranked],
                     'lexical_overlap': score(lexical), 'hybrid_overlap': score([(h.path,h.start,h.end) for h in hits]),
                     'reranked_overlap': score([(h.path,h.start,h.end) for h in reranked]),
                     'lexical_seconds': lexical_seconds, 'hybrid_seconds': hybrid_seconds,
                     'reranked_seconds': rerank_seconds, 'query_seconds': query_seconds})
        print(json.dumps(rows[-1]), flush=True)
        Path('/private/tmp/hybrid-dev-results.json').write_text(json.dumps(rows, indent=2))
    Path('/private/tmp/hybrid-dev-results.json').write_text(json.dumps(rows, indent=2))


if __name__ == '__main__':
    main()
