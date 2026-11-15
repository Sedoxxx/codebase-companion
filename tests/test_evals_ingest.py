import json

import pytest

duckdb = pytest.importorskip('duckdb')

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
    with pytest.raises(ValueError, match='trace artifact changed'):
        ingest_trace(connection, path)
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


def test_legacy_trace_basenames_do_not_collide_between_systems(tmp_path):
    from companion.evals.import_experiment import ingest_experiment

    (tmp_path / 'config.json').write_text('{}')
    runs = []
    for system in ('agent', 'retrieval'):
        folder = tmp_path / 'traces' / system
        folder.mkdir(parents=True)
        (folder / 'R01__r1.jsonl').write_text(json.dumps(
            {'run_id': system, 'seq': 1, 'event': 'final', 'status': 'partial'}) + '\n')
        runs.append({'system': system, 'task_id': 'R01', 'run': 1,
                     'trace': f'traces/{system}/R01__r1.jsonl'})
    (tmp_path / 'runs.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in runs))
    db = duckdb.connect(':memory:')
    result = ingest_experiment(db, tmp_path)
    assert result['conflicts'] == 0
    assert db.execute('SELECT count(*) FROM attempt').fetchone()[0] == 2
    assert db.execute('SELECT count(*) FROM native_event').fetchone()[0] == 2
    assert db.execute('SELECT count(*) FROM latest_attempt').fetchone()[0] == 2
    assert ingest_experiment(db, tmp_path)['conflicts'] == 0


def test_identical_invalid_lines_in_different_artifacts_remain_distinct(tmp_path):
    db = duckdb.connect(':memory:')
    first = tmp_path / 'first.jsonl'
    second = tmp_path / 'second.jsonl'
    for path in (first, second):
        path.write_text('{bad private line\n')
        assert ingest_trace(db, path)['rejected'] == 1
    assert db.execute('SELECT count(*) FROM ingestion_reject').fetchone()[0] == 2
    assert len({row[0] for row in db.execute('SELECT source_hash FROM ingestion_reject').fetchall()}) == 2
    ingest_trace(db, first)
    assert db.execute('SELECT count(*) FROM ingestion_reject').fetchone()[0] == 2
    assert 'private' not in str(db.execute('SELECT * FROM ingestion_reject').fetchall())


def test_normalize_real_native_trace_without_inventing_parentage():
    from pathlib import Path

    trace = Path(__file__).resolve().parent.parent / 'results/m2-eval/traces/agent/R01__r1.jsonl'
    lines = [json.loads(line) for line in trace.read_text(encoding='utf-8').splitlines()]
    model = next(e for e in lines if e['event'] == 'model_call')
    spans = [span for e in lines if e['event'] == 'tool_result' for span in e.get('evidence', [])]
    db = duckdb.connect(':memory:')
    assert ingest_trace(db, trace)['conflicts'] == 0
    ordinal, usage = db.execute('SELECT ordinal, usage FROM model_call ORDER BY ordinal LIMIT 1').fetchone()
    assert ordinal == model['model_call']
    assert json.loads(usage)['input_total'] == model['usage']['input_tokens']
    assert db.execute('SELECT count(*) FROM tool_call').fetchone()[0] > 0
    assert db.execute('SELECT count(*) FROM tool_call WHERE parent_model_call_id IS NOT NULL').fetchone()[0] == 0
    assert db.execute('SELECT count(*) FROM evidence').fetchone()[0] == len(spans)
    origins = db.execute('SELECT native_event_id, path_hash FROM evidence_origin').fetchall()
    assert len(origins) == len(spans) and all(event_id and path_hash for event_id, path_hash in origins)
    assert all(path not in str(origins) for path, _, _ in spans)
    assert all(path not in str(db.execute('SELECT * FROM evidence').fetchall()) for path, _, _ in spans)
    assert ingest_trace(db, trace)['conflicts'] == 0
    assert db.execute('SELECT count(*) FROM evidence').fetchone()[0] == len(spans)


def test_invalid_usage_preserves_native_event_and_records_safe_reject(tmp_path):
    trace = tmp_path / 'trace.jsonl'
    trace.write_text(json.dumps({'run_id': 'a', 'seq': 1, 'event': 'model_call', 'model_call': 1,
        'usage': {'input_tokens': 1, 'cached_tokens': 2}, 'ticket': 'sensitive source'}) + '\n')
    db = duckdb.connect(':memory:')
    counts = ingest_trace(db, trace)
    assert counts['rejected'] == 1
    assert db.execute('SELECT count(*) FROM native_event').fetchone()[0] == 1
    assert db.execute('SELECT count(*) FROM model_call').fetchone()[0] == 0
    assert 'sensitive source' not in str(db.execute('SELECT * FROM ingestion_reject').fetchall())


def test_mismatched_trace_is_rejected_without_persisting_private_source(tmp_path):
    from companion.evals.import_experiment import ingest_experiment

    (tmp_path / 'config.json').write_text('{"fingerprint":"fp"}')
    (tmp_path / 'runs.jsonl').write_text(json.dumps({'system': 'agent', 'task_id': 'D01', 'run': 1,
        'trace': 'wrong.jsonl', 'attempt_id': 'a', 'experiment_fingerprint': 'fp'}) + '\n')
    (tmp_path / 'judgments.jsonl').write_text(json.dumps({'system': 'agent', 'task_id': 'D01',
        'run': 1, 'attempt_id': 'a', 'coverage': 1}) + '\n')
    (tmp_path / 'wrong.jsonl').write_text(json.dumps({'run_id': 'x', 'event': 'run_start', 'seq': 1,
        'system': 'agent', 'task_id': 'D02', 'ticket': 'customer private source'}) + '\n')
    db = duckdb.connect(':memory:')
    for _ in range(2):
        counts = ingest_experiment(db, tmp_path)
        assert counts['mismatched_traces'] == 1
    assert db.execute('SELECT status FROM attempt').fetchone()[0] == 'trace_mismatch'
    assert db.execute('SELECT count(*) FROM native_event').fetchone()[0] == 0
    assert db.execute('SELECT count(*) FROM outcome').fetchone()[0] == 0
    assert db.execute('SELECT count(*) FROM ingestion_reject').fetchone()[0] == 2
    assert 'customer private source' not in str(db.execute('SELECT * FROM ingestion_reject').fetchall())


def test_changed_trace_aborts_manifest_without_replacing_previous_data(tmp_path):
    from companion.evals.import_experiment import ingest_experiment

    (tmp_path / 'config.json').write_text('{}')
    run = {'system': 'agent', 'task_id': 'D01', 'run': 1, 'attempt_id': 'a', 'trace': 'trace.jsonl'}
    (tmp_path / 'runs.jsonl').write_text(json.dumps(run) + '\n')
    (tmp_path / 'judgments.jsonl').write_text(json.dumps({'system': 'agent', 'task_id': 'D01',
        'run': 1, 'attempt_id': 'a', 'coverage': 1}) + '\n')
    trace = tmp_path / 'trace.jsonl'
    first = {'run_id': 'a', 'seq': 1, 'event': 'run_start', 'system': 'agent', 'task_id': 'D01'}
    trace.write_text(json.dumps(first) + '\n')
    db = duckdb.connect(':memory:')
    ingest_experiment(db, tmp_path)
    before = {table: db.execute(f'SELECT * FROM {table}').fetchall()
              for table in ('attempt', 'outcome', 'native_event', 'trace_artifact')}
    first['task_id'] = 'D02'
    trace.write_text(json.dumps(first) + '\n')
    with pytest.raises(ValueError, match='trace artifact changed'):
        ingest_experiment(db, tmp_path)
    after = {table: db.execute(f'SELECT * FROM {table}').fetchall() for table in before}
    assert before == after


def test_partial_trace_append_resumes_without_changing_imported_prefix(tmp_path):
    trace = tmp_path / 'trace.jsonl'
    first = json.dumps({'run_id': 'a', 'seq': 1, 'event': 'run_start'}) + '\n'
    trace.write_text(first)
    db = duckdb.connect(':memory:')
    ingest_trace(db, trace)
    with trace.open('a') as f:
        f.write(json.dumps({'run_id': 'a', 'seq': 2, 'event': 'final'}) + '\n')
    result = ingest_trace(db, trace)
    assert result['duplicates'] == 1 and result['inserted'] == 1
    assert result['missing_final'] == 0


def test_distinct_paths_for_equal_spans_keep_event_linkage(tmp_path):
    from companion.evals.adapter import canonical_argument_hash

    trace = tmp_path / 'trace.jsonl'
    events = [{'run_id': 'a', 'seq': 1, 'event': 'tool_call', 'tool': 'read_lines'},
              {'run_id': 'a', 'seq': 2, 'event': 'tool_result', 'tool': 'read_lines',
               'evidence': [['first.py', 1, 4], ['second.py', 1, 4]]}]
    trace.write_text(''.join(json.dumps(event) + '\n' for event in events))
    db = duckdb.connect(':memory:')
    ingest_trace(db, trace)
    rows = db.execute('SELECT e.start_line, e.end_line, o.native_event_id, o.path_hash '
                      'FROM evidence e JOIN evidence_origin o ON e.id = o.evidence_id').fetchall()
    assert len(rows) == 2 and {(r[0], r[1]) for r in rows} == {(1, 4)}
    assert {r[3] for r in rows} == {canonical_argument_hash('first.py'), canonical_argument_hash('second.py')}
    assert len({r[2] for r in rows}) == 1
    assert 'first.py' not in str(rows) and 'second.py' not in str(rows)


def test_append_cannot_change_a_previously_accepted_unterminated_line(tmp_path):
    trace = tmp_path / 'trace.jsonl'
    trace.write_text(json.dumps({'run_id': 'a', 'seq': 1, 'event': 'final'}))
    db = duckdb.connect(':memory:')
    ingest_trace(db, trace)
    with trace.open('a') as f:
        f.write(' invalid')
    with pytest.raises(ValueError, match='previously accepted artifact line'):
        ingest_trace(db, trace)
    assert db.execute('SELECT count(*) FROM native_event').fetchone()[0] == 1


def test_trace_change_after_manifest_validation_rolls_back_everything(tmp_path, monkeypatch):
    from companion.evals import import_experiment

    (tmp_path / 'config.json').write_text('{}')
    run = {'system': 'agent', 'task_id': 'D01', 'run': 1, 'attempt_id': 'a', 'trace': 'trace.jsonl'}
    (tmp_path / 'runs.jsonl').write_text(json.dumps(run) + '\n')
    (tmp_path / 'judgments.jsonl').write_text(json.dumps({'system': 'agent', 'task_id': 'D01',
        'run': 1, 'attempt_id': 'a', 'coverage': 1}) + '\n')
    trace = tmp_path / 'trace.jsonl'
    trace.write_text(json.dumps({'run_id': 'a', 'seq': 1, 'event': 'run_start',
                                 'system': 'agent', 'task_id': 'D01'}) + '\n')
    original = import_experiment.ingest_trace_batch
    def change_source(connection, path, **kwargs):
        path.write_text(json.dumps({'run_id': 'a', 'seq': 1, 'event': 'run_start',
                                    'system': 'agent', 'task_id': 'D02'}) + '\n')
        return original(connection, path, **kwargs)
    monkeypatch.setattr(import_experiment, 'ingest_trace_batch', change_source)
    db = duckdb.connect(':memory:')
    with pytest.raises(ValueError, match='trace artifact changed after manifest validation'):
        import_experiment.ingest_experiment(db, tmp_path)
    for table in ('experiment', 'attempt', 'outcome', 'native_event', 'trace_artifact'):
        assert db.execute(f'SELECT count(*) FROM {table}').fetchone()[0] == 0


def test_old_untracked_trace_requires_new_warehouse(tmp_path):
    from companion.evals.migrations import CHECKSUM_V1, DDL_V1

    db = duckdb.connect(':memory:')
    db.execute('CREATE TABLE eval_schema_migration (version INTEGER PRIMARY KEY, checksum VARCHAR NOT NULL)')
    db.execute(DDL_V1)
    db.execute('INSERT INTO eval_schema_migration VALUES (1, ?)', [CHECKSUM_V1])
    db.execute("INSERT INTO native_event (attempt_id, event_id, seq, event) VALUES ('a', 'old', 1, 'final')")
    trace = tmp_path / 'trace.jsonl'
    trace.write_text('{"run_id":"a","seq":1,"event":"final"}\n')
    with pytest.raises(ValueError, match='before artifact tracking'):
        ingest_trace(db, trace)
    assert db.execute('SELECT count(*) FROM native_event').fetchone()[0] == 1
    assert db.execute('SELECT count(*) FROM trace_artifact').fetchone()[0] == 0


def test_appended_mismatched_run_start_aborts_previously_imported_attempt(tmp_path):
    from companion.evals.import_experiment import ingest_experiment

    (tmp_path / 'config.json').write_text('{}')
    run = {'system': 'agent', 'task_id': 'D01', 'run': 1, 'attempt_id': 'a', 'trace': 'trace.jsonl'}
    (tmp_path / 'runs.jsonl').write_text(json.dumps(run) + '\n')
    judgment = {'system': 'agent', 'task_id': 'D01', 'run': 1, 'attempt_id': 'a', 'coverage': 1}
    (tmp_path / 'judgments.jsonl').write_text(json.dumps(judgment) + '\n')
    trace = tmp_path / 'trace.jsonl'
    first = {'run_id': 'a', 'seq': 1, 'event': 'run_start', 'system': 'agent', 'task_id': 'D01'}
    trace.write_text(json.dumps(first) + '\n')
    db = duckdb.connect(':memory:')
    ingest_experiment(db, tmp_path)
    tables = ('attempt', 'outcome', 'native_event', 'trace_artifact', 'ingestion_reject')
    before = {table: db.execute(f'SELECT * FROM {table}').fetchall() for table in tables}
    with trace.open('a') as f:
        f.write(json.dumps({'run_id': 'a', 'seq': 2, 'event': 'run_start',
                            'system': 'agent', 'task_id': 'D02'}) + '\n')
    with pytest.raises(ValueError, match='previously imported trace now conflicts'):
        ingest_experiment(db, tmp_path)
    assert {table: db.execute(f'SELECT * FROM {table}').fetchall() for table in tables} == before


def test_judgment_attempts_preserve_retry_metadata_and_missing_grades(tmp_path):
    from companion.evals.import_experiment import ingest_experiment

    (tmp_path / 'config.json').write_text('{}')
    run = {'system': 'agent', 'task_id': 'D01', 'run': 1, 'attempt_id': 'a', 'trace': 'trace.jsonl'}
    (tmp_path / 'runs.jsonl').write_text(json.dumps(run) + '\n')
    (tmp_path / 'trace.jsonl').write_text(json.dumps({'run_id': 'a', 'seq': 1, 'event': 'final'}) + '\n')
    key = {'system': 'agent', 'task_id': 'D01', 'run': 1, 'attempt_id': 'a'}
    judgments = [dict(key, coverage=.5, recommendation=1, critical_error=False, claims_total=3,
                      claims_unsupported=1, items=[{'id': 'private checklist', 'covered': False,
                      'note': 'private explanation'}, {'id': 'b', 'covered': True}]),
                 dict(key, error='private provider error')]
    (tmp_path / 'judgments.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in judgments))
    db = duckdb.connect(':memory:')
    assert ingest_experiment(db, tmp_path)['conflicts'] == 0
    rows = db.execute('SELECT status, metadata FROM judgment_attempt ORDER BY source_line').fetchall()
    assert [row[0] for row in rows] == ['graded', 'failed']
    assert json.loads(rows[0][1])['recommendation'] == 1
    assert len(json.loads(rows[0][1])['items']) == 2
    assert all('private' not in str(row) for row in rows)
    assert db.execute('SELECT status FROM latest_judgment').fetchone()[0] == 'failed'
    assert db.execute('SELECT count(*) FROM outcome').fetchone()[0] == 1
    assert ingest_experiment(db, tmp_path)['conflicts'] == 0
    assert db.execute('SELECT count(*) FROM judgment_attempt').fetchone()[0] == 2
    with (tmp_path / 'judgments.jsonl').open('a') as f:
        f.write(json.dumps(dict(key, coverage='invalid private source')) + '\n')
    assert ingest_experiment(db, tmp_path)['rejected'] == 1
    assert db.execute('SELECT status FROM latest_judgment').fetchone()[0] == 'invalid'
    assert 'private' not in str(db.execute('SELECT * FROM judgment_attempt').fetchall())


def test_changed_manifests_fail_without_changing_existing_warehouse(tmp_path):
    from companion.evals.import_experiment import ingest_experiment

    (tmp_path / 'config.json').write_text('{}')
    run = {'system': 'agent', 'task_id': 'D01', 'run': 1, 'attempt_id': 'a', 'trace': 'trace.jsonl'}
    runs = tmp_path / 'runs.jsonl'
    runs.write_text(json.dumps(run) + '\n')
    judgment = {'system': 'agent', 'task_id': 'D01', 'run': 1, 'attempt_id': 'a', 'coverage': 1}
    judgments = tmp_path / 'judgments.jsonl'
    judgments.write_text(json.dumps(judgment) + '\n')
    (tmp_path / 'trace.jsonl').write_text('{"run_id":"a","seq":1,"event":"final"}\n')
    db = duckdb.connect(':memory:')
    ingest_experiment(db, tmp_path)
    tables = ('attempt', 'judgment_attempt', 'outcome', 'native_event', 'trace_artifact')
    before = {table: db.execute(f'SELECT * FROM {table}').fetchall() for table in tables}
    judgment['coverage'] = 0
    judgments.write_text(json.dumps(judgment) + '\n')
    with pytest.raises(ValueError, match='artifact changed'):
        ingest_experiment(db, tmp_path)
    assert before == {table: db.execute(f'SELECT * FROM {table}').fetchall() for table in tables}
    judgments.unlink()
    with pytest.raises(ValueError, match='manifest is missing'):
        ingest_experiment(db, tmp_path)


def test_fingerprinted_configuration_is_verified_before_import(tmp_path):
    from companion.evals.import_experiment import ingest_experiment
    from companion.experiment import canonical_hash

    identity = {'settings': {}, 'systems': ['agent'], 'runs': 1, 'task_set': 'dev',
                'task_ids': ['D01'], 'task_file_sha256': 'tasks', 'prompt_version': 'p',
                'source_sha256': 'source', 'data_sha256': 'data'}
    config = {**identity, 'schema_version': 2, 'fingerprint': canonical_hash(identity)}
    path = tmp_path / 'config.json'
    path.write_text(json.dumps(config))
    db = duckdb.connect(':memory:')
    ingest_experiment(db, tmp_path)
    assert db.execute('SELECT count(*) FROM experiment').fetchone()[0] == 1
    config['source_sha256'] = 'altered'
    path.write_text(json.dumps(config))
    with pytest.raises(ValueError, match='fingerprint does not match'):
        ingest_experiment(db, tmp_path)
    assert db.execute('SELECT count(*) FROM experiment').fetchone()[0] == 1


def test_config_keeps_operational_settings_without_extra_source(tmp_path):
    from companion.evals.import_experiment import ingest_experiment

    config = {'settings': {'model': 'gpt-6-luna', 'max_model_calls': 24,
                           'extra': {'private_source': 'customer code'}},
              'systems': ['agent'], 'runs': 3, 'task_ids': ['D01'], 'task_set': 'dev'}
    (tmp_path / 'config.json').write_text(json.dumps(config))
    db = duckdb.connect(':memory:')
    ingest_experiment(db, tmp_path)
    raw = db.execute('SELECT metadata FROM experiment_config').fetchone()[0]
    metadata = json.loads(raw)
    assert metadata['settings'] == {'model': 'gpt-6-luna', 'max_model_calls': 24}
    assert metadata['systems'] == ['agent'] and metadata['runs'] == 3
    assert 'customer code' not in raw and 'private_source' not in raw
    assert ingest_experiment(db, tmp_path)['conflicts'] == 0


@pytest.mark.parametrize('field,value', [('system', []), ('task_id', {}), ('run', True), ('attempt_id', [])])
def test_malformed_judgment_identity_preserves_valid_attempt(tmp_path, field, value):
    from companion.evals.import_experiment import ingest_experiment
    (tmp_path / 'config.json').write_text('{}')
    run = dict(system='agent', task_id='D01', run=1, trace='trace.jsonl', attempt_id='one')
    (tmp_path / 'runs.jsonl').write_text(json.dumps(run) + '\n')
    (tmp_path / 'trace.jsonl').write_text('{"run_id":"one","seq":1,"event":"final"}\n')
    judgment = dict(system='agent', task_id='D01', run=1, attempt_id='one', coverage=1)
    judgment[field] = value
    (tmp_path / 'judgments.jsonl').write_text(json.dumps(judgment) + '\n')
    db = duckdb.connect(':memory:')
    assert ingest_experiment(db, tmp_path)['rejected'] == 1
    assert db.execute('SELECT count(*) FROM attempt').fetchone()[0] == 1
    assert db.execute('SELECT count(*) FROM judgment_attempt').fetchone()[0] == 0


@pytest.mark.parametrize('version', [999, True, '2', None])
def test_unknown_config_version_is_rejected_before_import(tmp_path, version):
    from companion.evals.import_experiment import ingest_experiment
    (tmp_path / 'config.json').write_text(json.dumps({'schema_version': version}))
    db = duckdb.connect(':memory:')
    with pytest.raises(ValueError, match='unsupported experiment schema version'):
        ingest_experiment(db, tmp_path)
    assert db.execute('SELECT count(*) FROM experiment').fetchone()[0] == 0


@pytest.mark.parametrize('system', ['agent_memory', 'agent_contract'])
def test_generated_optional_prompt_identity_imports_and_rejects_tampering(tmp_path, monkeypatch, system):
    from companion import experiment
    from companion.config import Settings
    from companion.evals.import_experiment import ingest_experiment
    monkeypatch.setattr(experiment, 'provenance', lambda: {
        'git_commit': 'fixture', 'source_sha256': 'source', 'data_sha256': 'data'})
    config = experiment.experiment_config(Settings(), [system], 1, 'dev',
                                          [{'id': 'D01', 'category': 'explain'}])
    path = tmp_path / 'config.json'
    path.write_text(json.dumps(config))
    db = duckdb.connect(':memory:')
    assert ingest_experiment(db, tmp_path)['conflicts'] == 0
    before = db.execute('SELECT * FROM experiment').fetchall()
    config['system_prompt_versions'][system] = 'tampered'
    path.write_text(json.dumps(config))
    with pytest.raises(ValueError, match='fingerprint does not match'):
        ingest_experiment(db, tmp_path)
    assert db.execute('SELECT * FROM experiment').fetchall() == before


def test_oversized_diagnostic_integer_does_not_abort_valid_peers(tmp_path):
    connection = duckdb.connect(':memory:')
    path = tmp_path / 'trace.jsonl'
    rows = [{'run_id': 'one', 'seq': 1, 'event': 'run_start'},
            {'run_id': 'one', 'seq': 2, 'event': 'controller',
             'action': 'user_wait', 'started_at': 10**310, 'ended_at': 2},
            {'run_id': 'one', 'seq': 3, 'event': 'run_end'}]
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    counts = ingest_trace(connection, path)
    assert counts['inserted'] == 3 and counts['rejected'] == 0
    assert connection.execute('SELECT COUNT(*) FROM native_event').fetchone()[0] == 3
