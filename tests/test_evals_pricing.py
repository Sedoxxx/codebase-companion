from decimal import Decimal

import pytest

from companion.budget import PRICE_VERSION, RATES, SCALE, usage_cost
from companion.evals.pricing import load_pricing, price_call, reconcile_attribution, summarize_calls


def usage(**overrides):
    return {'input_total': 1000, 'cached_input': 200, 'cache_write': 300,
            'output_total': 100, 'reasoning_output': 30, **overrides}


def test_historical_rates_are_hashed_and_match_guarded_runtime():
    table, digest = load_pricing()
    assert table['runtime_version'] == PRICE_VERSION
    assert table['verified_at'] == '2026-10-27' and table['synthetic'] is False
    assert table['source'].startswith('https://developers.openai.com/')
    assert len(digest) == 64
    for model, rates in RATES.items():
        assert tuple(table['rates'][model][key] for key in ('input', 'cached_input', 'output')) == rates
    result = price_call('gpt-6-luna', 'openai', usage(), table, digest, reported_cost='0.00014')
    native = dict(input_tokens=1000, cached_tokens=200, cache_write_tokens=300,
                  output_tokens=100, reasoning_tokens=30)
    assert result['recomputed_cost_usd'] == Decimal(usage_cost('gpt-6-luna', native)) / SCALE
    assert result['reported_difference_usd'] == Decimal('-0.000000500')


def test_long_context_and_token_subsets_are_not_double_billed():
    table, digest = load_pricing()
    u = usage(input_total=300000, cached_input=0, cache_write=0, output_total=100000, reasoning_output=99000)
    native = dict(input_tokens=300000, cached_tokens=0, cache_write_tokens=0,
                  output_tokens=100000, reasoning_tokens=99000)
    result = price_call('gpt-6-luna', 'openai', u, table, digest)
    assert result['recomputed_cost_usd'] == Decimal(usage_cost('gpt-6-luna', native)) / SCALE
    assert result['recomputed_cost_usd'] == price_call('gpt-6-luna', 'openai',
        {**u, 'reasoning_output': 0}, table, digest)['recomputed_cost_usd']


@pytest.mark.parametrize(('model', 'provider', 'observed', 'reason'), [
    ('unknown', 'openai', usage(), 'unknown_price'),
    ('gpt-6-luna', 'other', usage(), 'unknown_price'),
    ('gpt-6-luna', 'openai', usage(cache_write=None), 'missing_or_invalid_usage'),
    ('gpt-6-luna', 'openai', usage(cached_input=800, cache_write=300), 'inconsistent_usage'),
    ('gpt-6-luna', 'openai', usage(reasoning_output=101), 'inconsistent_usage'),
    ('gpt-6-luna', 'openai', usage(input_total=1050001), 'inconsistent_usage'),
])
def test_unknown_or_inconsistent_usage_stays_unpriced(model, provider, observed, reason):
    table, digest = load_pricing()
    result = price_call(model, provider, observed, table, digest)
    assert result['recomputed_cost_usd'] is None
    assert result['unknown_reason'] == reason


def test_failed_retries_and_judge_are_separate_and_counted():
    calls = [
        {'investigation_id': 'a', 'role': 'agent', 'attempt_failed': True, 'recomputed_cost_usd': Decimal('.10')},
        {'investigation_id': 'a', 'role': 'agent', 'attempt_failed': False, 'recomputed_cost_usd': Decimal('.20')},
        {'investigation_id': 'a', 'role': 'judge', 'attempt_failed': False, 'recomputed_cost_usd': Decimal('.05')},
        {'investigation_id': 'b', 'role': 'agent', 'attempt_failed': True, 'recomputed_cost_usd': Decimal('.30')},
    ]
    result = summarize_calls(calls, {'a': True, 'b': False}, complete={'agent': True, 'judge': True})
    assert result['successes'] == 1
    assert result['roles']['agent']['cost_per_success_usd'] == Decimal('.60')
    assert result['roles']['agent']['failed_attempt_cost_usd'] == Decimal('.40')
    assert result['roles']['judge']['total_usd'] == Decimal('.05')
    assert result['combined_cost_per_success_usd'] == Decimal('.65')
    assert result['roles']['agent']['observed_call_pricing_coverage'] == 1
    assert summarize_calls(calls, {'a': False, 'b': False}, complete={'agent': True, 'judge': True})['roles']['agent']['cost_per_success_usd'] is None


def test_unknown_calls_and_successes_do_not_become_zero():
    calls = [{'investigation_id': 'a', 'role': 'agent', 'attempt_failed': True, 'recomputed_cost_usd': None}]
    result = summarize_calls(calls, {'a': True}, complete={'agent': True, 'judge': True})
    assert result['roles']['agent']['observed_call_pricing_coverage'] == 0
    assert result['roles']['agent']['total_usd'] is None
    assert result['roles']['agent']['failed_attempt_cost_usd'] is None
    assert result['roles']['agent']['cost_per_success_usd'] is None
    calls[0]['recomputed_cost_usd'] = Decimal('.1')
    assert summarize_calls(calls, {}, complete={'agent': True, 'judge': True})['successes'] is None
    assert summarize_calls(calls, {'a': True}, complete={'agent': False, 'judge': False})['roles']['agent']['total_usd'] is None
    calls[0]['attempt_failed'] = None
    assert summarize_calls(calls, {'a': True}, complete={'agent': True, 'judge': True})['roles']['agent']['failed_attempt_cost_usd'] is None


def test_decimal_attribution_keeps_estimated_tools_and_residual_separate():
    result = reconcile_attribution(Decimal('1.00'), model=Decimal('.50'), prompt=Decimal('.20'),
                                   tools={'search': Decimal('.10')})
    assert result['tool_attribution'] == 'estimated'
    assert result['unknown_residual_usd'] == Decimal('.20')
    assert reconcile_attribution(None, model=Decimal(0), prompt=Decimal(0), tools={})['unknown_residual_usd'] is None
    with pytest.raises(ValueError):
        reconcile_attribution(Decimal('1'), model=Decimal('.9'), prompt=Decimal('.2'), tools={})


def test_synthetic_price_snapshots_cannot_price_real_calls(tmp_path):
    table, _ = load_pricing()
    table['synthetic'] = True
    table['provider'] = 'synthetic'
    table['rates'] = {'fictitious': {'input': '1', 'cached_input': '0.1', 'output': '2'}}
    path = tmp_path / 'synthetic.yaml'
    path.write_text(__import__('json').dumps(table))
    table, digest = load_pricing(path)
    assert price_call('fictitious', 'synthetic', usage(), table, digest, synthetic=True)['recomputed_cost_usd'] is not None
    result = price_call('fictitious', 'synthetic', usage(), table, digest, synthetic=False)
    assert result['recomputed_cost_usd'] is None and result['unknown_reason'] == 'price_class_mismatch'


def test_warehouse_recompute_persists_disagreements_idempotently_and_atomically():
    import json
    duckdb = pytest.importorskip("duckdb")
    from companion.evals.migrations import migrate
    from companion.evals.pricing import recompute_warehouse

    con = duckdb.connect(':memory:')
    migrate(con)
    con.execute("INSERT INTO experiment (id, model, provider, synthetic) VALUES ('e', 'gpt-6-luna', 'openai', false)")
    con.execute("INSERT INTO attempt (id, experiment_id) VALUES ('a', 'e')")
    con.execute("INSERT INTO model_call (id, attempt_id, ordinal, usage, synthetic) VALUES ('m', 'a', 1, ?, false)",
                [json.dumps(usage())])
    con.execute("INSERT INTO judge_call (id, attempt_id, ordinal, usage, synthetic, outcome_id, model) "
                "VALUES ('j', 'a', 1, ?, false, 'o', 'gpt-6.1-sol')", [json.dumps(usage(cache_write=None))])
    table, digest = load_pricing()
    report = recompute_warehouse(con, table, {('agent', 'm'): '.00014'}, {('judge', 'j'): 'openai'})
    assert report == {'pricing_hash': digest, 'agent': 1, 'judge': 1, 'priced_agent': 1, 'priced_judge': 0,
                      'settled_agent_requests': 0, 'uncertain_agent_requests': 0}
    rows = con.execute('SELECT role, recomputed_usd, reported_usd, difference_usd, unknown_reason '
                       'FROM eval_price_reconciliation ORDER BY role').fetchall()
    assert rows == [('agent', '0.000139500', '0.00014', '-5.00E-7', None),
                    ('judge', None, None, None, 'missing_or_invalid_usage')]
    assert recompute_warehouse(con, table, {('agent', 'm'): '.00014'}, {('judge', 'j'): 'openai'}) == report
    assert con.execute('SELECT count(*) FROM eval_price_reconciliation').fetchone()[0] == 2
    con.execute("UPDATE model_call SET usage=? WHERE id='m'", [json.dumps(usage(input_total=1001))])
    with pytest.raises(ValueError, match='conflicting price calculation'):
        recompute_warehouse(con, table, {('agent', 'm'): '.00014'}, {('judge', 'j'): 'openai'})
    assert con.execute('SELECT count(*) FROM eval_price_reconciliation').fetchone()[0] == 2
    assert con.execute("SELECT recomputed_cost_usd FROM model_call WHERE id='m'").fetchone()[0] is None
    con.close()


def test_agent_cost_remains_known_when_judge_coverage_is_unknown():
    calls = [{'investigation_id': 'a', 'role': 'agent', 'attempt_failed': False,
              'recomputed_cost_usd': Decimal('.1')}]
    result = summarize_calls(calls, {'a': True}, complete={'agent': True, 'judge': False})
    assert result['roles']['agent']['total_usd'] == Decimal('.1')
    assert result['roles']['agent']['cost_per_success_usd'] == Decimal('.1')
    assert result['roles']['judge']['total_usd'] is None
    assert result['combined_usd'] is None and result['combined_cost_per_success_usd'] is None


def test_mismatched_pricing_hash_is_rejected():
    table, digest = load_pricing()
    table['rates']['gpt-6-luna']['input'] = '99'
    with pytest.raises(ValueError, match='hash does not match'):
        price_call('gpt-6-luna', 'openai', usage(), table, digest)


def test_synthetic_trace_import_price_reimport_keeps_normalized_rows_immutable(tmp_path):
    import json
    duckdb = pytest.importorskip('duckdb')
    from companion.evals.ingest import ingest_trace, store
    from companion.evals.migrations import migrate
    from companion.evals.pricing import recompute_warehouse
    from companion.evals.schema import Attempt, Experiment

    db = duckdb.connect(':memory:')
    migrate(db)
    store(db, 'experiment', Experiment(id='synthetic-experiment', synthetic=True,
        model='fictitious', provider='synthetic'))
    store(db, 'attempt', Attempt(id='fixture-attempt', experiment_id='synthetic-experiment', synthetic=True))
    trace = tmp_path / 'synthetic.jsonl'
    events = [
        {'run_id': 'fixture-attempt', 'seq': 1, 'event': 'run_start', 'synthetic': True},
        {'run_id': 'fixture-attempt', 'seq': 2, 'event': 'controller', 'step': 1,
         'action': 'budget_uncertain', 'reservation_id': 'failed-retry', 'reserved_usd': .25, 'synthetic': True},
        {'run_id': 'fixture-attempt', 'seq': 3, 'event': 'controller', 'step': 1,
         'action': 'budget_settled', 'reservation_id': 'settled-call', 'cost_usd': .0011,
         'pricing_version': 'synthetic-v1', 'synthetic': True,
         'usage': {'input_tokens': 1000, 'cached_tokens': 200, 'cache_write_tokens': 300,
                   'output_tokens': 100, 'reasoning_tokens': 30}},
        {'run_id': 'fixture-attempt', 'seq': 4, 'event': 'model_call', 'model_call': 1, 'step': 1,
         'cost_usd': .001, 'synthetic': True, 'usage': {'input_tokens': 1000, 'cached_tokens': 200,
             'cache_write_tokens': 300, 'output_tokens': 100, 'reasoning_tokens': 30}},
        {'run_id': 'fixture-attempt', 'seq': 5, 'event': 'final', 'synthetic': True},
    ]
    trace.write_text(''.join(json.dumps(e) + '\n' for e in events))
    assert ingest_trace(db, trace, attempt_id='fixture-attempt')['conflicts'] == 0
    before = db.execute('SELECT to_json(model_call) FROM model_call').fetchall()
    table, _ = load_pricing()
    table['synthetic'] = True
    table['provider'] = 'synthetic'
    table['runtime_version'] = 'synthetic-v1'
    table['rates'] = {'fictitious': {'input': '1', 'cached_input': '.1', 'output': '2'}}
    report = recompute_warehouse(db, table)
    assert report['agent'] == report['priced_agent'] == 1
    assert report['judge'] == 0
    assert report['uncertain_agent_requests'] == report['settled_agent_requests'] == 1
    unknown = db.execute("SELECT reserved_usd, recomputed_usd, unknown_reason FROM eval_request_accounting WHERE action='budget_uncertain'").fetchone()
    assert unknown == ('0.25', None, 'unsettled_request')
    settled = db.execute("SELECT model_call_id, recomputed_usd, reported_usd FROM eval_request_accounting WHERE action='budget_settled'").fetchone()
    assert settled[0] is not None and settled[1:] == ('0.001095000', '0.0011')
    difference = db.execute('SELECT reported_usd, difference_usd FROM eval_price_reconciliation').fetchone()
    assert difference == ('0.001', '0.000095000')
    # Never treat the recorded reservation as a settled failed-retry charge.
    calls = [{'investigation_id': 'one', 'role': 'agent', 'attempt_failed': False,
              'recomputed_cost_usd': Decimal(settled[1])},
             {'investigation_id': 'one', 'role': 'agent', 'attempt_failed': True,
              'recomputed_cost_usd': unknown[1]}]
    summary = summarize_calls(calls, {'one': True}, complete={'agent': True, 'judge': False})
    assert summary['roles']['agent']['cost_per_success_usd'] is None
    assert summary['roles']['agent']['observed_call_pricing_coverage'] == Decimal('.5')
    assert ingest_trace(db, trace, attempt_id='fixture-attempt')['conflicts'] == 0
    assert db.execute('SELECT to_json(model_call) FROM model_call').fetchall() == before
    db.close()


def test_imported_native_unknown_provider_remains_unpriced(tmp_path):
    import json
    duckdb = pytest.importorskip('duckdb')
    from companion.evals.import_experiment import ingest_experiment
    from companion.evals.pricing import recompute_warehouse

    (tmp_path / 'config.json').write_text(json.dumps({'settings': {'model': 'gpt-6-luna'}}))
    (tmp_path / 'runs.jsonl').write_text(json.dumps({'system': 'agent', 'task_id': 'D01', 'run': 1,
        'trace': 'trace.jsonl', 'attempt_id': 'attempt'}) + '\n')
    events = [{'run_id': 'attempt', 'seq': 1, 'event': 'run_start'},
              {'run_id': 'attempt', 'seq': 2, 'event': 'model_call', 'model_call': 1,
               'usage': {'input_tokens': 1000, 'cached_tokens': 200, 'cache_write_tokens': 300,
                         'output_tokens': 100, 'reasoning_tokens': 30}},
              {'run_id': 'attempt', 'seq': 3, 'event': 'final'}]
    (tmp_path / 'trace.jsonl').write_text(''.join(json.dumps(e) + '\n' for e in events))
    db = duckdb.connect(':memory:')
    assert ingest_experiment(db, tmp_path)['conflicts'] == 0
    report = recompute_warehouse(db, load_pricing()[0])
    assert report['agent'] == 1 and report['priced_agent'] == 0
    assert db.execute('SELECT recomputed_usd, unknown_reason FROM eval_price_reconciliation').fetchone() == (None, 'unknown_price')
    assert ingest_experiment(db, tmp_path)['conflicts'] == 0
    db.close()


def test_judge_provider_is_never_inferred_from_agent_experiment():
    import json
    duckdb = pytest.importorskip('duckdb')
    from companion.evals.migrations import migrate
    from companion.evals.pricing import recompute_warehouse

    db = duckdb.connect(':memory:')
    migrate(db)
    db.execute("INSERT INTO experiment (id, model, provider, synthetic) VALUES ('e', 'gpt-6-luna', 'openai', false)")
    db.execute("INSERT INTO attempt (id, experiment_id) VALUES ('a', 'e')")
    db.execute("INSERT INTO judge_call (id, attempt_id, ordinal, usage, synthetic, outcome_id, model) "
               "VALUES ('j', 'a', 1, ?, false, 'o', 'gpt-6.1-sol')", [json.dumps(usage())])
    assert recompute_warehouse(db, load_pricing()[0])['priced_judge'] == 0
    assert db.execute('SELECT recomputed_usd, unknown_reason FROM eval_price_reconciliation').fetchone() == (None, 'unknown_price')
    db.close()


def test_synthetic_call_cannot_be_priced_under_real_experiment():
    import json
    duckdb = pytest.importorskip('duckdb')
    from companion.evals.migrations import migrate
    from companion.evals.pricing import recompute_warehouse

    db = duckdb.connect(':memory:')
    migrate(db)
    db.execute("INSERT INTO experiment (id, model, provider, synthetic) VALUES ('e', 'gpt-6-luna', 'openai', false)")
    db.execute("INSERT INTO attempt (id, experiment_id) VALUES ('a', 'e')")
    db.execute("INSERT INTO model_call (id, attempt_id, ordinal, usage, synthetic) VALUES ('m', 'a', 1, ?, true)", [json.dumps(usage())])
    table, _ = load_pricing()
    table['synthetic'] = True
    assert recompute_warehouse(db, table)['priced_agent'] == 0
    assert db.execute('SELECT unknown_reason FROM eval_price_reconciliation').fetchone()[0] == 'synthetic_provenance_mismatch'
    db.close()


def test_import_preserves_safe_retry_accounting_and_enriches_old_metadata(tmp_path):
    import json
    duckdb = pytest.importorskip('duckdb')
    from companion.evals.ingest import ingest_trace

    path = tmp_path / 'trace.jsonl'
    events = [
        {'run_id': 'r', 'seq': 1, 'event': 'run_start'},
        {'run_id': 'r', 'seq': 2, 'event': 'controller', 'step': 1, 'action': 'budget_uncertain',
         'reservation_id': 'private-reservation-value', 'reserved_usd': 0.25},
        {'run_id': 'r', 'seq': 3, 'event': 'controller', 'step': 1, 'action': 'budget_settled',
         'reservation_id': 'another-reservation', 'cost_usd': .001, 'pricing_version': '2026-10-27-standard-30m-149847ab8ae4',
         'usage': {'input_tokens': 1000, 'cached_tokens': 200, 'cache_write_tokens': 300,
                   'output_tokens': 100, 'reasoning_tokens': 30}},
        {'run_id': 'r', 'seq': 4, 'event': 'model_call', 'step': 1, 'model_call': 1, 'cost_usd': .001},
        {'run_id': 'r', 'seq': 5, 'event': 'final'},
    ]
    path.write_text(''.join(json.dumps(event) + '\n' for event in events))
    db = duckdb.connect(':memory:')
    assert ingest_trace(db, path)['conflicts'] == 0
    records = db.execute("SELECT seq, metadata FROM native_event WHERE event = 'controller' ORDER BY seq").fetchall()
    first, second = (json.loads(row[1]) for row in records)
    assert first['accounting_action'] == 'budget_uncertain' and first['accounting_reserved_usd'] == '0.25'
    assert second['accounting_action'] == 'budget_settled' and second['accounting_reported_usd'] == '0.001'
    assert len(first['reservation_ref']) == 64 and 'private-reservation-value' not in str(records)
    assert second['accounting_pricing_version'].startswith('2026-10-27')
    # Simulate data imported by the earlier adapter before accounting metadata existed.
    stripped = {k: v for k, v in first.items() if k not in {'accounting_action', 'reservation_ref', 'accounting_reserved_usd'}}
    db.execute('UPDATE native_event SET metadata = ? WHERE seq = 2', [json.dumps(stripped)])
    assert ingest_trace(db, path)['conflicts'] == 0
    assert json.loads(db.execute('SELECT metadata FROM native_event WHERE seq = 2').fetchone()[0]) == first
    assert ingest_trace(db, path)['conflicts'] == 0
    db.close()


def test_untrusted_nonstring_accounting_action_is_not_a_crash():
    from companion.evals.adapter import adapt_native
    event = adapt_native({'run_id': 'a', 'seq': 1, 'event': 'controller',
                          'action': ['private arbitrary text'], 'reservation_id': 'secret'})
    assert 'accounting_action' not in event.metadata
    assert 'private arbitrary text' not in event.model_dump_json()


def test_huge_integer_accounting_values_do_not_overflow_adapter():
    from companion.evals.adapter import adapt_native
    event = adapt_native({'run_id': 'a', 'seq': 1, 'event': 'controller',
                          'action': 'budget_uncertain', 'reserved_usd': 10**310})
    assert event.metadata['accounting_reserved_usd'] == str(10**310)


def test_resumed_trace_can_enrich_accounting_link(tmp_path):
    import json
    duckdb = pytest.importorskip('duckdb')
    from companion.evals.ingest import ingest_trace
    from companion.evals.pricing import recompute_warehouse

    trace = tmp_path / 'resumed.jsonl'
    events = [{'run_id': 'r', 'seq': 1, 'event': 'run_start'},
              {'run_id': 'r', 'seq': 2, 'event': 'controller', 'step': 1,
               'action': 'budget_settled', 'reservation_id': 'reservation', 'cost_usd': .001}]
    trace.write_text(''.join(json.dumps(event) + '\n' for event in events))
    db = duckdb.connect(':memory:')
    ingest_trace(db, trace)
    table, _ = load_pricing()
    recompute_warehouse(db, table)
    before = db.execute('SELECT * FROM eval_request_accounting').fetchone()
    assert before[7] is None
    events.append({'run_id': 'r', 'seq': 3, 'event': 'model_call', 'step': 1, 'model_call': 1})
    trace.write_text(''.join(json.dumps(event) + '\n' for event in events))
    assert ingest_trace(db, trace)['conflicts'] == 0
    recompute_warehouse(db, table)
    after = db.execute('SELECT * FROM eval_request_accounting').fetchone()
    assert after[7] is not None and before[:7] + before[8:] == after[:7] + after[8:]
    recompute_warehouse(db, table)
    assert db.execute('SELECT * FROM eval_request_accounting').fetchall() == [after]
    db.close()
