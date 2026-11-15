"""Offline SQLite chunks and exact vectors over privacy-filtered Snapshot text."""
import hashlib
import json
import math

from .retrieval import Hit, definitions

_SCHEMA = (
    'CREATE TABLE IF NOT EXISTS index_metadata (singleton INTEGER PRIMARY KEY CHECK (singleton = 1), '
    'schema_version INTEGER NOT NULL, snapshot_id TEXT NOT NULL, source_revision TEXT NOT NULL, '
    'chunker_revision TEXT NOT NULL, model_revision TEXT NOT NULL, chunk_lines INTEGER NOT NULL)',
    'CREATE TABLE IF NOT EXISTS indexed_file (path TEXT PRIMARY KEY, blob_hash TEXT NOT NULL)',
    'CREATE TABLE IF NOT EXISTS chunk (path TEXT NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL, '
    'snapshot_id TEXT NOT NULL, blob_hash TEXT NOT NULL, symbols TEXT NOT NULL, text_hash TEXT NOT NULL, '
    'chunker_revision TEXT NOT NULL, model_revision TEXT NOT NULL, PRIMARY KEY (path, start))',
    'CREATE TABLE IF NOT EXISTS embedding (model_revision TEXT NOT NULL, text_hash TEXT NOT NULL, '
    'vector TEXT NOT NULL, PRIMARY KEY (model_revision, text_hash))',
)


def _vector(value):
    vector = list(value)
    if not vector or any(type(x) not in (int, float) or not math.isfinite(x) for x in vector):
        raise ValueError('embedding must be a nonempty finite numeric vector')
    return vector


def _snapshot_files(snapshot):
    files = {}
    for path in sorted(snapshot.files()):
        captured = snapshot.lines(path)
        text = snapshot.policy.sanitize_text('\n'.join(captured))
        lines = text.split('\n') if captured else []
        files[path] = (lines, hashlib.sha256(json.dumps(lines, ensure_ascii=False).encode()).hexdigest())
    snapshot_id = hashlib.sha256(json.dumps([(path, blob) for path, (_, blob) in files.items()],
                                          separators=(',', ':')).encode()).hexdigest()
    return files, snapshot_id


def update_index(connection, snapshot, embed, *, model_revision, chunk_lines=40):
    """Atomically replace active chunks; embed must be a trusted local function."""
    if not isinstance(model_revision, str) or not model_revision or type(chunk_lines) is not int or chunk_lines < 1:
        raise ValueError('a model revision and positive chunk size are required')
    chunker_revision = f'lines-v1:{chunk_lines}'
    files, snapshot_id = _snapshot_files(snapshot)
    counts = {'reused_files': 0, 'changed_files': 0, 'embedded_chunks': 0, 'cached_chunks': 0}
    connection.execute('BEGIN IMMEDIATE')
    try:
        for statement in _SCHEMA:
            connection.execute(statement)
        previous = connection.execute('SELECT schema_version, chunker_revision, model_revision '
                                      'FROM index_metadata WHERE singleton = 1').fetchone()
        if previous and previous[0] != 1:
            raise ValueError('unsupported index schema')
        old_files = dict(connection.execute('SELECT path, blob_hash FROM indexed_file'))
        same_settings = previous is not None and previous[1:] == (chunker_revision, model_revision)
        chunks = []
        dimension = connection.execute('SELECT vector FROM embedding WHERE model_revision = ? LIMIT 1',
                                       (model_revision,)).fetchone()
        dimension = len(json.loads(dimension[0])) if dimension else None
        for path, (lines, blob) in files.items():
            if same_settings and old_files.get(path) == blob:
                rows = connection.execute('SELECT path, start, end, blob_hash, symbols, text_hash, '
                                          'chunker_revision, model_revision FROM chunk WHERE path = ?', (path,)).fetchall()
                chunks.extend((row[0], row[1], row[2], snapshot_id, *row[3:]) for row in rows)
                counts['reused_files'] += 1
                continue
            counts['changed_files'] += 1
            symbols = list(definitions(lines)) if path.endswith('.py') else []
            for offset in range(0, len(lines), chunk_lines):
                text = '\n'.join(lines[offset:offset + chunk_lines])
                if not text.strip():
                    continue
                start, end = offset + 1, min(offset + chunk_lines, len(lines))
                text_hash = hashlib.sha256(text.encode()).hexdigest()
                cached = connection.execute('SELECT vector FROM embedding WHERE model_revision = ? AND text_hash = ?',
                                            (model_revision, text_hash)).fetchone()
                if cached:
                    counts['cached_chunks'] += 1
                else:
                    vector = _vector(embed(text))
                    if dimension is not None and len(vector) != dimension:
                        raise ValueError('embedding dimensions changed within a model revision')
                    dimension = len(vector)
                    connection.execute('INSERT INTO embedding VALUES (?, ?, ?)',
                                       (model_revision, text_hash, json.dumps(vector)))
                    counts['embedded_chunks'] += 1
                names = sorted(name for name, first, last in symbols if first <= end and last >= start)
                chunks.append((path, start, end, snapshot_id, blob, json.dumps(names), text_hash,
                               chunker_revision, model_revision))
        connection.execute('DELETE FROM chunk')
        connection.executemany('INSERT INTO chunk VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)', chunks)
        connection.execute('DELETE FROM indexed_file')
        connection.executemany('INSERT INTO indexed_file VALUES (?, ?)',
                               [(path, blob) for path, (_, blob) in files.items()])
        connection.execute('INSERT OR REPLACE INTO index_metadata VALUES (1, 1, ?, ?, ?, ?, ?)',
                           (snapshot_id, snapshot.commit, chunker_revision, model_revision, chunk_lines))
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    return {'snapshot_id': snapshot_id, **counts}


def exact_hits(connection, query_vector, *, model_revision, limit=20):
    """Search the active snapshot with an already computed local query vector."""
    query = _vector(query_vector)
    rows = connection.execute('SELECT m.schema_version, m.model_revision, c.snapshot_id, c.path, '
                              'c.start, c.end, e.vector FROM index_metadata m '
                              'LEFT JOIN chunk c ON c.snapshot_id = m.snapshot_id AND c.model_revision = m.model_revision '
                              'LEFT JOIN embedding e ON c.model_revision = e.model_revision AND c.text_hash = e.text_hash '
                              'WHERE m.singleton = 1').fetchall()
    if not rows or rows[0][:2] != (1, model_revision):
        raise ValueError('query model revision must match the active index')
    if type(limit) is not int or limit < 1:
        raise ValueError('result limit must be positive')
    norm = math.sqrt(sum(x * x for x in query))
    hits = []
    for _, _, snapshot_id, path, start, end, raw in rows:
        if path is None:
            continue
        vector = json.loads(raw)
        if len(vector) != len(query):
            raise ValueError('query dimensions must match the active model')
        denominator = norm * math.sqrt(sum(x * x for x in vector))
        score = sum(x * y for x, y in zip(query, vector)) / denominator if denominator else 0.0
        hits.append(Hit(snapshot_id, path, start, end, score, 'vector'))
        hits.sort(key=lambda hit: (-hit.score, hit.path, hit.start, hit.end))
        del hits[limit:]
    return hits
