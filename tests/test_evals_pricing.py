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
    assert result['roles']['agent']['pricing_coverage'] == 1
    assert summarize_calls(calls, {'a': False, 'b': False}, complete={'agent': True, 'judge': True})['roles']['agent']['cost_per_success_usd'] is None


def test_unknown_calls_and_successes_do_not_become_zero():
    calls = [{'investigation_id': 'a', 'role': 'agent', 'attempt_failed': True, 'recomputed_cost_usd': None}]
    result = summarize_calls(calls, {'a': True}, complete={'agent': True, 'judge': True})
    assert result['roles']['agent']['pricing_coverage'] == 0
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
    report = recompute_warehouse(con, table, {('agent', 'm'): '.00014'})
    assert report == {'pricing_hash': digest, 'agent': 1, 'judge': 1, 'priced_agent': 1, 'priced_judge': 0}
    rows = con.execute('SELECT role, recomputed_usd, reported_usd, difference_usd, unknown_reason '
                       'FROM eval_price_reconciliation ORDER BY role').fetchall()
    assert rows == [('agent', '0.000139500', '0.00014', '-5.00E-7', None),
                    ('judge', None, None, None, 'missing_or_invalid_usage')]
    assert recompute_warehouse(con, table, {('agent', 'm'): '.00014'}) == report
    assert con.execute('SELECT count(*) FROM eval_price_reconciliation').fetchone()[0] == 2
    con.execute("UPDATE model_call SET usage=? WHERE id='m'", [json.dumps(usage(input_total=1001))])
    with pytest.raises(ValueError, match='conflicting price calculation'):
        recompute_warehouse(con, table, {('agent', 'm'): '.00014'})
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
