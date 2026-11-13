import json

import duckdb
import pytest

from companion.evals.ingest import ingest_trace


def test_trace_ingestion_idempotence_conflict_and_private_reject(tmp_path):
    connection = duckdb.connect(':memory:')
    path = tmp_path / 'trace.jsonl'
    raw = {'run_id': 'one', 'seq': 1, 'event': 'run_start', 'ticket': 'private-source'}
    path.write_text(json.dumps(raw) + '\n' + '{private secret\n')
    assert ingest_trace(connection, path) == {'inserted': 1, 'duplicates': 0, 'conflicts': 0, 'rejected': 1, 'orphan_results': 0, 'missing_final': 1}
    assert ingest_trace(connection, path) == {'inserted': 0, 'duplicates': 1, 'conflicts': 0, 'rejected': 1, 'orphan_results': 0, 'missing_final': 1}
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


def test_import_experiment_retries_judgment_and_parquet(tmp_path):
    from companion.evals.import_experiment import export_events_parquet, ingest_experiment
    folder = tmp_path / 'experiment'
    folder.mkdir()
    (folder / 'config.json').write_text(json.dumps({'fingerprint': 'frozen', 'task_set': 'dev', 'settings': {}}))
    trace = folder / 'traces' / 'agent'
    trace.mkdir(parents=True)
    for name, answer in [('first', 'secret-source-1'), ('second', 'secret-source-2')]:
        (trace / (name + '.jsonl')).write_text(json.dumps({'run_id': name, 'seq': 1,
            'event': 'run_start', 'ticket': answer}) + '\n')
    runs = [dict(system='agent', task_id='D01', run=1, trace=f'traces/agent/{name}.jsonl',
                 attempt_id=name, experiment_fingerprint='frozen', error='timeout' if name == 'first' else None)
            for name in ('first', 'second')]
    runs.append(dict(system='agent', task_id='D02', run=1, trace='outside',
                     attempt_id='wrong', experiment_fingerprint='changed'))
    (folder / 'runs.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in runs))
    (folder / 'judgments.jsonl').write_text(json.dumps(dict(system='agent', task_id='D01',
        run=1, attempt_id='second', coverage=.75)) + '\n' + json.dumps(dict(system='agent',
        task_id='unknown', run=1, coverage=1)) + '\n')
    db = duckdb.connect(':memory:')
    result = ingest_experiment(db, folder)
    assert result['rejected'] == 2
    assert db.execute('SELECT count(*) FROM ingestion_reject').fetchone()[0] == 2
    assert db.execute('SELECT count(*) FROM attempt').fetchone()[0] == 2
    assert db.execute('SELECT attempt_number FROM latest_attempt').fetchall() == [(2,)]
    assert db.execute('SELECT count(*) FROM outcome').fetchone()[0] == 1
    assert db.execute('SELECT count(*) FROM native_event').fetchone()[0] == 2
    rerun = ingest_experiment(db, folder)
    assert rerun['conflicts'] == 0
    assert db.execute('SELECT count(*) FROM ingestion_reject').fetchone()[0] == 2
    assert db.execute('SELECT count(*) FROM attempt').fetchone()[0] == 2
    output = tmp_path / 'events.parquet'
    export_events_parquet(db, output)
    assert 'secret-source' not in str(db.execute('SELECT * FROM read_parquet(?)', [str(output)]).fetchall())
    with pytest.raises(FileExistsError):
        export_events_parquet(db, output)


def test_orphan_result_and_missing_final_are_counted(tmp_path):
    connection = duckdb.connect(':memory:')
    path = tmp_path / 'trace.jsonl'
    path.write_text(json.dumps({'run_id': 'r', 'seq': 1, 'event': 'tool_result',
                               'tool': 'search', 'observation': 'secret'}) + '\n')
    counts = ingest_trace(connection, path)
    assert counts['orphan_results'] == 1 and counts['missing_final'] == 1
    assert connection.execute('SELECT count(*) FROM ingestion_reject').fetchone()[0] == 1
    assert 'secret' not in str(connection.execute('SELECT * FROM ingestion_reject').fetchall())
    assert connection.execute('SELECT count(*) FROM native_event').fetchone()[0] == 0


def test_import_rejects_missing_trace_without_losing_attempt(tmp_path):
    from companion.evals.import_experiment import ingest_experiment
    (tmp_path / 'config.json').write_text('{}')
    (tmp_path / 'runs.jsonl').write_text(json.dumps(dict(system='agent', task_id='D01', run=1,
        trace='traces/not-written.jsonl', error='crash')) + '\n')
    db = duckdb.connect(':memory:')
    counts = ingest_experiment(db, tmp_path)
    assert counts['missing_traces'] == 1
    assert db.execute('SELECT status FROM attempt').fetchone()[0] == 'failed'
    assert db.execute('SELECT count(*) FROM native_event').fetchone()[0] == 0


def test_duplicate_run_is_not_a_retry(tmp_path):
    from companion.evals.import_experiment import ingest_experiment
    (tmp_path / 'config.json').write_text('{}')
    run = dict(system='agent', task_id='D01', run=1, trace='a.jsonl', attempt_id='a')
    (tmp_path / 'a.jsonl').write_text('{"run_id":"a","seq":1,"event":"final"}\n')
    (tmp_path / 'runs.jsonl').write_text((json.dumps(run) + '\n') * 2)
    db = duckdb.connect(':memory:')
    counts = ingest_experiment(db, tmp_path)
    assert counts['conflicts'] == 0 and counts['duplicates'] == 1
    assert db.execute('SELECT count(*) FROM attempt').fetchone()[0] == 1


def test_manifest_rejects_are_safe_and_deduplicated(tmp_path):
    from companion.evals.import_experiment import ingest_experiment
    (tmp_path / 'config.json').write_text('{"fingerprint":"expected"}')
    lines = ['{private source', json.dumps({'system': 'agent', 'task_id': 'D01', 'run': 1,
        'trace': 'x', 'experiment_fingerprint': 'wrong', 'answer': 'another private source'})]
    (tmp_path / 'runs.jsonl').write_text('\n'.join(lines) + '\n')
    db = duckdb.connect(':memory:')
    for _ in range(2):
        assert ingest_experiment(db, tmp_path)['rejected'] == 2
    rows = db.execute('SELECT * FROM ingestion_reject ORDER BY line').fetchall()
    assert len(rows) == 2 and 'private source' not in str(rows)
    assert {row[-1] for row in rows} == {'malformed_json', 'invalid_event'}
