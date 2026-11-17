import random

import pytest

from companion.evals.fixtures import synthetic_attempts
from companion.evals.statistics import calibration, outcome_rows, paired_comparison, repeated_success, warehouse_rows
from companion.report import pass_estimators


def row(config, task, rep, value, **extra):
    return {'config': config, 'task_id': str(task), 'repetition_id': str(rep), 'value': value,
            'metric': 'task_success', 'cohort': 'fixed', 'attempt_number': 1, 'retry_of': None, **extra}


def compare(rows, candidate='b', **kw):
    return paired_comparison(rows, 'a', candidate, metric='task_success', cohort='fixed', role='primary', **kw)


def test_planted_fixture_and_null_keep_task_pairs_and_exclude_retries():
    samples = list(synthetic_attempts())
    rows = outcome_rows([a for a, _, _ in samples], [o for _, _, o in samples],
                        metric='task_success', cohort='fixed', config_source='experiment')
    planted = paired_comparison(rows, 'config-0', 'config-2', metric='task_success', cohort='fixed', role='primary')
    null = paired_comparison(rows, 'config-0', 'config-1', metric='task_success', cohort='fixed', role='exploratory')
    assert planted['difference'] == pytest.approx(-.2)
    assert planted['interval_95_percentile'][1] < 0
    assert planted['task_count'] == 100 and planted['paired_repetitions'] > 100
    assert planted['excluded_retries'] > 0 and planted['resamples'] == 10000
    assert null['difference'] == 0 and null['interval_95_percentile'] == [0, 0]
    recommendation = outcome_rows([a for a, _, _ in samples], [o for _, _, o in samples],
                                  metric='recommendation_completeness', cohort='fixed', config_source='experiment')
    support = outcome_rows([a for a, _, _ in samples], [o for _, _, o in samples],
                           metric='semantic_claim_support', cohort='fixed', config_source='experiment')
    assert paired_comparison(recommendation, 'config-0', 'config-2', metric='recommendation_completeness',
                             cohort='fixed', role='primary')['difference'] == pytest.approx(-.2)
    assert paired_comparison(support, 'config-0', 'config-2', metric='semantic_claim_support',
                             cohort='fixed', role='exploratory')['interval_95_percentile'] == [0, 0]
    assert compare([row('a', 'x', 'r', True), row('b', 'x', 'r', False)])['interval_95_percentile'] is None


def test_paired_repeats_are_clustered_and_incomplete_are_explicit():
    rows = [row(c, t, r, c == 'a') for t in range(5) for r in range(3) for c in ('a', 'b')]
    rows += [row('b', 0, 0, True, attempt_number=2, retry_of='old'), row('a', 9, 0, None)]
    x = compare(rows)
    assert x['difference'] == -1 and x['interval_95_percentile'] == [-1, -1]
    assert x['task_count'] == 5 and x['paired_repetitions'] == 15
    assert x['excluded_retries'] == 1 and x['incomplete_slots'] == 1
    assert len(x['per_task_difference']) == 5 and 'task_id' not in x['per_task_difference'][0]
    with pytest.raises(ValueError, match='duplicate'):
        compare(rows + [rows[0]])
    with pytest.raises(ValueError, match='cohort'):
        compare(rows + [row('a', 'x', 'r', True, cohort='other')])


def test_unequal_repeat_counts_do_not_overweight_a_task():
    rows = [row(c, 0, rep, c == 'a') for rep in range(20) for c in ('a', 'b')]
    rows += [row(c, task, 0, c == 'b') for task in range(1, 5) for c in ('a', 'b')]
    result = compare(rows)
    assert result['difference'] == pytest.approx(.6)
    assert result['paired_repetitions'] == 24 and result['task_count'] == 5


def test_reliability_estimators_exclude_retry_and_unknown():
    rows = [row('a', 'x', i, v) for i, v in enumerate([True, True, False])]
    rows += [row('a', 'x', 0, False, attempt_number=2, retry_of='id'), row('a', 'y', 0, None)]
    result = repeated_success(rows, 'a', 2, expected_repetitions=3)
    assert result['pass_at_k'] == 1 and result['pass_all_k'] == pytest.approx(1 / 3)
    assert result['eligible_tasks'] == 1 and result['unscored_tasks'] == 1 and result['excluded_retries'] == 1
    assert repeated_success(rows, 'a', 2)['pass_at_k'] is None
    assert pass_estimators(3, 0, 3) == (0, 0)
    assert pass_estimators(3, 3, 3) == (1, 1)
    assert repeated_success(rows, 'a', 4, expected_repetitions=3)['pass_at_k'] is None
    for args in [(0, 0, 1), (3, 4, 1), (3, 1, 0), (True, 1, 1)]:
        with pytest.raises(ValueError): pass_estimators(*args)
    with pytest.raises(ValueError): repeated_success(rows, 'a', 'bad')


def test_calibration_requires_declared_provenance_and_does_not_invent_human_data(tmp_path):
    assert calibration(None, [], source='human')['status'] == 'no_labels'
    file = tmp_path / 'fixture.csv'
    file.write_text('attempt_id,dimension,item_id,label,provenance\na,critical_error,,false,synthetic\nb,critical_error,,true,synthetic\nc,critical_error,,unknown,synthetic\n')
    judged = [{'attempt_id': x, 'dimension': 'critical_error', 'item_id': '', 'label': label} for x, label in [('a','false'),('b','false'),('c','unknown')]]
    result = calibration(file, judged, source='synthetic')
    assert result['human_agreement_observed'] is False
    assert result['dimensions']['critical_error']['paired'] == 2
    assert result['dimensions']['critical_error']['agreement'] == .5
    assert result['dimensions']['critical_error']['kappa'] == 0
    with pytest.raises(ValueError, match='CSV label'):
        calibration(file, judged, source='human')
    file.write_text('attempt_id,dimension,item_id,label,provenance\na,critical_error,,true,synthetic\nb,critical_error,,true,synthetic\n')
    same = calibration(file, [{'attempt_id': x, 'dimension':'critical_error', 'item_id':'', 'label':'true'} for x in ('a','b')], source='synthetic')
    assert same['dimensions']['critical_error']['kappa'] is None


def test_fixed_null_controls_do_not_systematically_trigger():
    rng = random.Random(17)
    excluded_zero = 0
    for seed in range(40):
        rows = [row(c, task, 0, rng.random() < .5) for task in range(40) for c in ('a', 'b')]
        lo, hi = compare(rows, seed=seed, resamples=1000)['interval_95_percentile']
        excluded_zero += lo > 0 or hi < 0
    assert excluded_zero <= 6  # fixed simulation guard, not a universal false-positive guarantee


def test_native_system_repetitions_pair_within_the_same_experiment():
    from companion.evals.schema import Attempt, Outcome
    attempts = [Attempt(id=f'{system}-{i}', experiment_id='exp', task_id='t',
                        repetition_id=f'{system}:{i}', attempt_number=1)
                for system in ('agent', 'variant') for i in (1, 2)]
    outcomes = [Outcome(id=f'o-{a.id}', attempt_id=a.id, task_success=a.id.startswith('agent')) for a in attempts]
    rows = outcome_rows(attempts, outcomes, metric='task_success', cohort='exp', config_source='native_system')
    result = paired_comparison(rows, 'agent', 'variant', metric='task_success', cohort='exp', role='primary')
    assert result['difference'] == -1 and result['paired_repetitions'] == 2
    assert repeated_success(rows, 'agent', 2, expected_repetitions=2)['pass_all_k'] == 1
    with pytest.raises(ValueError, match='declared experiment'):
        outcome_rows(attempts, outcomes, metric='task_success', cohort='other', config_source='native_system')
    with pytest.raises(ValueError, match='multiple outcomes'):
        outcome_rows(attempts, outcomes + outcomes[:1], metric='task_success', cohort='exp', config_source='native_system')


def test_overflow_inputs_do_not_crash_and_invalid_values_are_rejected():
    with pytest.raises(ValueError, match='finite'):
        compare([row('a', 'x', 'r', 10**1000), row('b', 'x', 'r', 0)])
    with pytest.raises(ValueError, match='finite'):
        compare([row('a', 'x', 'r', -1e308), row('b', 'x', 'r', 1e308)])


def test_calibration_pairs_multiple_step_ids_and_rejects_free_text(tmp_path):
    file = tmp_path / 'labels.csv'
    file.write_text('attempt_id,dimension,item_id,label,provenance\na,required_steps,step1,present,synthetic\na,required_steps,step2,missing,synthetic\n')
    judge = [{'attempt_id':'a', 'dimension':'required_steps', 'item_id':item, 'label':label}
             for item, label in [('step1','present'), ('step2','present')]]
    result = calibration(file, judge, source='synthetic')['dimensions']['required_steps']
    assert result['paired'] == 2 and result['agreement'] == .5
    judge[0]['label'] = 'private source content'
    with pytest.raises(ValueError, match='judge label'):
        calibration(file, judge, source='synthetic')


def test_synthetic_and_real_attempts_cannot_be_combined():
    with pytest.raises(ValueError, match='synthetic'):
        compare([row('a', 'x', 'r', True, synthetic=True), row('b', 'x', 'r', True, synthetic=False)])
    with pytest.raises(ValueError, match='provenance'):
        compare([row('a', 'x', 'r', True, provenance='human'), row('b', 'x', 'r', True, provenance='llm_judge')])


def test_warehouse_uses_latest_judgment_and_native_system_pairing():
    duckdb = pytest.importorskip('duckdb')
    from companion.evals.ingest import store
    from companion.evals.migrations import migrate
    from companion.evals.schema import Attempt, Outcome
    db = duckdb.connect(':memory:')
    migrate(db)
    for system in ('agent', 'variant'):
        attempt = Attempt(id=system, experiment_id='exp', task_id='t', repetition_id=f'{system}:1', attempt_number=1)
        store(db, 'attempt', attempt)
        store(db, 'outcome', Outcome(id=f'{system}-old', attempt_id=system, task_success=True))
    db.execute("INSERT INTO judgment_attempt VALUES ('j', 'variant', 2, 'failed', '{}')")
    rows = warehouse_rows(db, ['exp'], metric='task_success', cohort='exp', config_source='native_system')
    assert {r['config']: r['value'] for r in rows} == {'agent': True, 'variant': None}
    result = paired_comparison(rows, 'agent', 'variant', metric='task_success', cohort='exp', role='primary')
    assert result['difference'] is None and result['incomplete_slots'] == 1


def test_cli_reads_unicode_typed_jsonl_with_non_utf8_default(tmp_path, monkeypatch, capsys):
    import json
    import sys
    from pathlib import Path
    from companion.evals.schema import Attempt, Outcome
    from companion.evals.statistics import main

    attempts = [Attempt(id=f'{system}-Á', experiment_id='exp', task_id='task-Á',
                        repetition_id=f'{system}:1', attempt_number=1)
                for system in ('agent', 'variant')]
    outcomes = [Outcome(id=f'outcome-{a.id}', attempt_id=a.id,
                        task_success=a.id.startswith('agent')) for a in attempts]
    paths = [tmp_path / 'attempts.jsonl', tmp_path / 'outcomes.jsonl']
    for path, records in zip(paths, (attempts, outcomes)):
        path.write_text('\n'.join(record.model_dump_json() for record in records), encoding='utf-8')

    original_read_text = Path.read_text

    def legacy_read_text(path, encoding=None, errors=None):
        return original_read_text(path, encoding=encoding or 'cp1252', errors=errors)

    monkeypatch.setattr(Path, 'read_text', legacy_read_text)
    monkeypatch.setattr(sys, 'argv', ['statistics', '--attempts', str(paths[0]),
                        '--outcomes', str(paths[1]), '--baseline', 'agent',
                        '--candidate', 'variant', '--metric', 'task_success',
                        '--cohort', 'exp', '--config-source', 'native_system', '--role', 'primary'])
    main()
    report = json.loads(capsys.readouterr().out)
    assert report['task_count'] == 1
    assert report['paired_repetitions'] == 1
    assert report['difference'] == -1
