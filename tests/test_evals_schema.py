"""Offline contract checks, including native-to-storage privacy boundaries."""
import hashlib
import json

import pytest

pytest.importorskip('pydantic')
from pydantic import ValidationError

from companion.evals.adapter import adapt_line, adapt_native, canonical_argument_hash
from companion.evals.fixtures import synthetic_attempts, write_fixtures
from companion.evals.migrations import CHECKSUM_V1, CHECKSUM_V2, CHECKSUM_V3, DDL_V1, TABLES, migrate
from companion.evals.schema import Attempt, Evidence, IngestionReject, ModelCall, NativeEvent, Outcome, Usage
from companion.trace import Tracer

CANARY = 'sk-' + 'syntheticSecretCanary0123456789'


def test_unknowns_and_token_subsets_remain_honest():
    assert ModelCall(id='m', attempt_id='a', ordinal=1).usage.input_total is None
    assert Outcome(id='o', attempt_id='a').task_success is None
    for args in ({'input_total': 2, 'cached_input': 3}, {'output_total': 1, 'reasoning_output': 2},
                 {'input_total': -1}, {'completeness': 'complete'}):
        with pytest.raises(ValidationError):
            Usage(**args)
    assert Usage(input_total=10, cached_input=10, output_total=2, reasoning_output=2,
                 completeness='complete', provenance='observed').cache_write is None
    with pytest.raises(ValidationError):
        Evidence(id='e', attempt_id='a', start_line=8, end_line=2)
    with pytest.raises(ValidationError):
        Evidence(id='e', attempt_id='a', fully_observed=True, truncated=True)
    with pytest.raises(ValidationError):
        Attempt(id='a', experiment_id='e', started_at=2, ended_at=1)


def test_native_tracer_adapter_metadata_and_explicit_redacted_opt_in(tmp_path):
    trace = Tracer(tmp_path / 'trace')
    event = trace.log('tool_call', tool='read_lines', args={'path': 'private.py', 'password': CANARY},
                      reason='private explanation', future_field={'password': CANARY})
    metadata = adapt_native(event)
    serialized = metadata.model_dump_json()
    assert CANARY not in serialized and 'private.py' not in serialized
    assert 'private explanation' not in serialized and metadata.redacted_payload is None
    assert canonical_argument_hash('future_field') in metadata.legacy_fields
    explicit = adapt_native(event, retain_text=True)
    assert explicit.redacted_payload['future_field'] == {'password': '[REDACTED]'}
    assert explicit.redacted_payload['args']['path'] == 'private.py'
    assert metadata.metadata['argument_hash'] == canonical_argument_hash(event['args'])


def test_unknown_legacy_identity_provenance_and_missing_observations():
    raw = {'seq': 1, 'run_id': 'native-run', 'attempt_id': 'attempt-2', 'retry_of': 'attempt-1',
           'experiment_id': 'exp', 'fingerprint': 'sha', 'event': 'model_call',
           'usage': {'input_tokens': None, 'unrecognized_provider_field': 5},
           'future_nested': {'data': 7}}
    event = adapt_native(raw)
    assert event.attempt_id == 'attempt-2'
    assert event.metadata['retry_of'] == 'attempt-1'
    assert event.metadata['fingerprint'] == 'sha'
    assert event.metadata['usage'] == {'input_tokens': None}
    assert event.metadata['usage_unknown_fields'] == [canonical_argument_hash('unrecognized_provider_field')]
    assert adapt_native(raw, retain_text=True).redacted_payload['future_nested'] == {'data': 7}
    assert adapt_native(raw, attempt_id='filename-attempt').attempt_id == 'filename-attempt'


def test_argument_hash_is_canonical_after_redaction_not_original_secret():
    first = {'a': 1, 'password': 'first secret'}
    second = {'password': 'different secret', 'a': 1}
    assert canonical_argument_hash(first) == canonical_argument_hash(second)
    assert canonical_argument_hash(first) != canonical_argument_hash({'a': 2, 'password': 'first secret'})
    assert first['password'] == 'first secret'


@pytest.mark.parametrize('line,reason', [
    ('{broken ' + CANARY, 'malformed_json'),
    (json.dumps({'event': CANARY, 'seq': 1, 'run_id': 'a'}), 'invalid_event'),
    (json.dumps({'event': 'final', 'seq': 1, 'run_id': 'a', 'schema_version': 99,
                 'secret': CANARY}), 'unsupported_version'),
    ('[1,2]', 'invalid_event'), ('{"ts":NaN}', 'malformed_json'),
])
def test_rejects_never_serialize_raw_or_validation_exceptions(line, reason):
    result = adapt_line(line, line_number=4)
    assert isinstance(result, IngestionReject)
    assert result.reason == reason and result.line == 4
    assert result.source_hash == hashlib.sha256(line.encode()).hexdigest()
    assert CANARY not in result.model_dump_json()
    assert set(result.model_dump()) == {'schema_version', 'synthetic', 'source_hash', 'line', 'reason'}


def test_evidence_partial_ranges_survive_without_source_path():
    event = adapt_native({'event': 'tool_result', 'run_id': 'a', 'seq': 1,
        'evidence': [{'path': 'private.py', 'start': 2, 'end': 8, 'truncated': True,
                      'fully_observed': False, 'text': CANARY}]})
    assert event.metadata['evidence'] == [{'start': 2, 'end': 8, 'fully_observed': False, 'truncated': True}]
    assert 'private.py' not in event.model_dump_json() and CANARY not in event.model_dump_json()


def test_synthetic_5000_reproducible_scenarios_and_planted_control(tmp_path):
    rows = list(synthetic_attempts())
    assert len(rows) == 5000 and len({a.id for a, _, _ in rows}) == 5000
    assert all(a.synthetic and o.synthetic for a, _, o in rows)
    assert len({a.experiment_id for a, _, _ in rows}) == 3
    assert any(a.retry_of for a, _, _ in rows)
    assert any(not any(e['event'] == 'final' for e in events) for _, events, _ in rows)
    assert any(len(events) > 10 for _, events, _ in rows)
    assert any(e.get('usage', 'absent') is None for _, events, _ in rows for e in events)
    controls = {o.semantic_claim_support for _, _, o in rows}
    assert controls == {0.8}
    for config in range(3):
        cohort = [o for a, _, o in rows if a.experiment_id == f'config-{config}']
        average = sum(o.recommendation_completeness for o in cohort) / len(cohort)
        assert (average < 0.9) if config == 2 else (average == 1)
    write_fixtures(tmp_path / 'one', count=30)
    write_fixtures(tmp_path / 'two', count=30)
    for path in (tmp_path / 'one').iterdir():
        assert path.read_bytes() == (tmp_path / 'two' / path.name).read_bytes()
    events = [NativeEvent.model_validate_json(line) for line in (tmp_path / 'one/events.jsonl').read_text(encoding='utf-8').splitlines()]
    assert events[0] == events[-1]
    assert all(e.synthetic and e.redacted_payload is None for e in events)
    with pytest.raises(FileExistsError):
        write_fixtures(tmp_path / 'one')


def test_migration_bootstrap_roundtrip_and_drift_rollback():
    duckdb = pytest.importorskip('duckdb')
    con = duckdb.connect(':memory:')
    migrate(con)
    migrate(con)
    assert con.execute('SELECT * FROM eval_schema_migration').fetchall() == [(1, CHECKSUM_V1), (2, CHECKSUM_V2), (3, CHECKSUM_V3)]
    tables = {row[0] for row in con.execute('SHOW TABLES').fetchall()}
    assert set(TABLES) <= tables
    attempt = Attempt(id='a', experiment_id='e')
    dump = attempt.model_dump()
    columns = ','.join(f'"{k}"' for k in dump)
    placeholders = ','.join('?' for _ in dump)
    con.execute(f'INSERT INTO attempt ({columns}) VALUES ({placeholders})', list(dump.values()))
    assert con.execute('SELECT retry_of, attempt_number, synthetic FROM attempt').fetchone() == (None, None, False)
    con.execute("UPDATE eval_schema_migration SET checksum='modified'")
    with pytest.raises(ValueError):
        migrate(con)
    assert con.execute('SELECT count(*) FROM attempt').fetchone() == (1,)
    con.close()


def test_migration_conflict_leaves_no_partial_tables():
    duckdb = pytest.importorskip('duckdb')
    con = duckdb.connect(':memory:')
    con.execute('CREATE TABLE tool_call (id VARCHAR)')
    with pytest.raises(duckdb.Error):
        migrate(con)
    assert con.execute('SHOW TABLES').fetchall() == [('tool_call',)]
    con.close()


def test_direct_unsanitized_valid_native_input_cannot_reach_storage():
    raw = {'event': 'final', 'seq': 1, 'run_id': 'a', 'answer': CANARY,
           'future': {'password': 'low entropy secret'}, 'status': 'partial'}
    for retain_text in (False, True):
        event = adapt_line(json.dumps(raw), line_number=1, retain_text=retain_text)
        assert isinstance(event, NativeEvent)
        assert CANARY not in event.model_dump_json()
        assert 'low entropy secret' not in event.model_dump_json()
    assert raw['answer'] == CANARY


def test_retry_preserves_independent_repeat_identity():
    rows = {a.id: a for a, _, _ in synthetic_attempts()}
    for attempt in rows.values():
        if attempt.retry_of:
            parent = rows[attempt.retry_of]
            assert (attempt.task_id, attempt.experiment_id, attempt.repetition_id) == (
                parent.task_id, parent.experiment_id, parent.repetition_id)
            assert attempt.attempt_number == parent.attempt_number + 1


def test_native_trace_tuple_evidence_survives_without_paths():
    from pathlib import Path

    trace = Path(__file__).resolve().parent.parent / 'results/m2-eval/traces/agent/R01__r1.jsonl'
    events = [json.loads(line) for line in trace.read_text(encoding='utf-8').splitlines()]
    raw = next(e for e in events if e['event'] == 'tool_result' and e.get('evidence'))
    assert isinstance(raw['evidence'][0], list)
    event = adapt_native(raw)
    expected = [{'start': start, 'end': end} for path, start, end in raw['evidence']]
    assert event.metadata['evidence'] == expected
    assert event.metadata['evidence_path_hashes'] == [canonical_argument_hash(path)
                                                     for path, _, _ in raw['evidence']]
    assert all(path not in event.model_dump_json() for path, _, _ in raw['evidence'])


def test_unknown_property_names_are_hashed_in_metadata():
    from companion.evals.adapter import adapt_native

    secret = 'Customer private source text in arbitrary key'
    event = adapt_native({'event': 'model_call', 'seq': 1, 'run_id': 'a',
                          secret: 1, 'usage': {secret: 9}})
    assert secret not in event.model_dump_json()
    assert canonical_argument_hash(secret) in event.legacy_fields
    assert event.metadata['usage_unknown_fields'] == [canonical_argument_hash(secret)]
