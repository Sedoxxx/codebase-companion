import json

import duckdb
import pytest

from companion.evals.ingest import ingest_trace


def test_trace_ingestion_idempotence_conflict_and_private_reject(tmp_path):
    connection = duckdb.connect(':memory:')
    path = tmp_path / 'trace.jsonl'
    raw = {'run_id': 'one', 'seq': 1, 'event': 'run_start', 'ticket': 'private-source'}
    path.write_text(json.dumps(raw) + '\n' + '{private secret\n')
    assert ingest_trace(connection, path) == {'inserted': 1, 'duplicates': 0, 'conflicts': 0, 'rejected': 1}
    assert ingest_trace(connection, path) == {'inserted': 0, 'duplicates': 1, 'conflicts': 0, 'rejected': 1}
    raw['model'] = 'different'
    path.write_text(json.dumps(raw) + '\n')
    assert ingest_trace(connection, path)['conflicts'] == 1
    assert connection.execute('SELECT COUNT(*) FROM native_event').fetchone()[0] == 1
    assert 'private' not in str(connection.execute('SELECT * FROM native_event').fetchall())
    assert 'private' not in str(connection.execute('SELECT * FROM ingestion_reject').fetchall())


def test_failed_import_rolls_back_batch(tmp_path, monkeypatch):
    connection = duckdb.connect(':memory:')
    path = tmp_path / 'trace.jsonl'
    path.write_text('{"run_id":"one","seq":1,"event":"run_start"}\n' * 2)
    from companion.evals import ingest
    original = ingest.adapt_line
    def fail_second(line, **kwargs):
        if kwargs['line_number'] == 2:
            raise RuntimeError('injected interruption')
        return original(line, **kwargs)
    monkeypatch.setattr(ingest, 'adapt_line', fail_second)
    with pytest.raises(RuntimeError):
        ingest_trace(connection, path)
    assert connection.execute('SELECT COUNT(*) FROM native_event').fetchone()[0] == 0
