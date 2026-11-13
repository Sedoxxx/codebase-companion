"""Transactional metadata-only ingestion of native JSONL traces."""
import json
from pathlib import Path

from .adapter import adapt_line
from .migrations import migrate
from .schema import IngestionReject


def ingest_trace(connection, path: Path, *, attempt_id: str | None = None) -> dict:
    """Import one complete trace atomically; repeat imports are idempotent."""
    migrate(connection)
    counts = {'inserted': 0, 'duplicates': 0, 'conflicts': 0, 'rejected': 0}
    connection.execute('BEGIN TRANSACTION')
    try:
        for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
            event = adapt_line(line, line_number=number, attempt_id=attempt_id)
            if isinstance(event, IngestionReject):
                existing = connection.execute(
                    'SELECT 1 FROM ingestion_reject WHERE source_hash = ? AND line = ? AND reason = ?',
                    [event.source_hash, event.line, event.reason]).fetchone()
                if not existing:
                    connection.execute('INSERT INTO ingestion_reject VALUES (?, ?, ?, ?, ?)',
                                       [event.schema_version, event.synthetic, event.source_hash, event.line, event.reason])
                counts['rejected'] += 1
                continue
            data = event.model_dump(mode='json')
            old = connection.execute('SELECT to_json(native_event) FROM native_event WHERE event_id = ?',
                                     [event.event_id]).fetchone()
            if old:
                if json.loads(old[0]) == data:
                    counts['duplicates'] += 1
                else:
                    counts['conflicts'] += 1
                continue
            connection.execute('INSERT INTO native_event VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                [event.schema_version, event.synthetic, event.attempt_id, event.event_id, event.seq,
                 event.ts, event.event, json.dumps(event.metadata), json.dumps(event.legacy_fields),
                 json.dumps(event.redacted_payload) if event.redacted_payload is not None else None])
            counts['inserted'] += 1
        connection.execute('COMMIT')
    except BaseException:
        connection.execute('ROLLBACK')
        raise
    return counts
