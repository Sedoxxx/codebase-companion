import json
from unittest.mock import Mock

import pytest

from companion import evaluate, judge
from companion.config import Settings
from companion.experiment import canonical_hash, ensure_config, experiment_config, experiment_lock
from companion.report import merged_rows, write_report
from companion.tasks import load_tasks
from companion.tools import Snapshot


def row(**kw):
    return {'system': 'agent', 'task_id': 'R01', 'run': 1, 'category': 'multi_hop', 'error': None, **kw}


def write_rows(path, rows):
    path.write_text(''.join(json.dumps(r) + '\n' for r in rows))


def test_config_resume_is_immutable_and_rejects_changes(tmp_path):
    tasks = load_tasks('eval')[:1]
    config = experiment_config(Settings(), ['agent'], 1, 'eval', tasks)
    ensure_config(tmp_path, config)
    before = (tmp_path / 'config.json').read_bytes()
    ensure_config(tmp_path, config)
    changed = experiment_config(Settings(model='other'), ['agent'], 1, 'eval', tasks)
    with pytest.raises(ValueError, match='choose a new'):
        ensure_config(tmp_path, changed)
    assert (tmp_path / 'config.json').read_bytes() == before
    for field, value in [('source_sha256', 'changed'), ('task_ids', ['other']), ('prompt_version', 'new')]:
        identity = {k: v for k, v in config.items() if k not in
                    {'fingerprint', 'schema_version', 'n_tasks', 'git_commit', 'task_categories'}}
        identity[field] = value
        with pytest.raises(ValueError):
            ensure_config(tmp_path, {**config, 'fingerprint': canonical_hash(identity)})


def test_legacy_config_requires_new_directory(tmp_path):
    (tmp_path / 'config.json').write_text('{"model":"old"}')
    with pytest.raises(ValueError, match='legacy'):
        ensure_config(tmp_path, {'fingerprint': 'new'})


def test_lock_excludes_second_writer_and_releases(tmp_path):
    with experiment_lock(tmp_path):
        with pytest.raises(RuntimeError, match='another evaluator'):
            with experiment_lock(tmp_path):
                pass
    with experiment_lock(tmp_path):
        pass


def test_report_counts_crash_and_missing_slots(tmp_path):
    write_rows(tmp_path / 'runs.jsonl', [row(error='crash')])
    (tmp_path / 'config.json').write_text(json.dumps({'systems': ['agent'], 'task_ids': ['R01', 'R02'],
        'runs': 1, 'task_categories': {'R01': 'multi_hop', 'R02': 'change'}}))
    rows = merged_rows(tmp_path)
    assert len(rows) == 2 and all(r['pass'] is False for r in rows)
    text = write_report(tmp_path)
    assert '| agent | 2 | 0 | 1 | 1 | 0 |' in text
    assert '0%' in text


def test_report_does_not_reuse_judgment_for_different_attempt(tmp_path):
    write_rows(tmp_path / 'runs.jsonl', [row(attempt_id='new')])
    write_rows(tmp_path / 'judgments.jsonl', [row(attempt_id='old', coverage=1.0)])
    assert 'coverage' not in merged_rows(tmp_path)[0]


def test_resume_retries_transient_failure_and_skips_success(tmp_path, monkeypatch):
    task = load_tasks('eval')[0]
    config = experiment_config(Settings(), ['agent'], 1, 'eval', [task])
    ensure_config(tmp_path, config)
    write_rows(tmp_path / 'runs.jsonl', [row(task_id=task['id'], error='api_error', retryable=True)])
    run = Mock(return_value=row(task_id=task['id'], trace='traces/new.jsonl'))
    monkeypatch.setattr(evaluate, '_one_run', run)
    monkeypatch.setattr(evaluate, 'write_report', lambda *a, **k: '')
    evaluate.evaluate(tmp_path, Settings(), ['agent'], only=[task['id']], judge=False)
    assert run.call_count == 1
    evaluate.evaluate(tmp_path, Settings(), ['agent'], only=[task['id']], judge=False)
    assert run.call_count == 1
    rows = evaluate._read_rows(tmp_path / 'runs.jsonl')
    assert len(rows) == 2
    assert rows[-1]['source_sha256'] == config['source_sha256']


@pytest.mark.parametrize('ids', [['a', 'a'], ['a'], ['a', 'unknown'], ['a', 'b', 'a']])
def test_judge_rejects_duplicate_missing_unknown_ids(monkeypatch, ids):
    payload = {'items': [{'id': i, 'covered': True} for i in ids],
               'claims_total': 2, 'claims_unsupported': 0}
    monkeypatch.setattr(judge, 'call_model', lambda *a, **k: Mock(text=json.dumps(payload), cost_usd=0))
    task = {'ticket': 't', 'checklist': [{'id': i, 'fact': i} for i in ['a', 'b']]}
    with pytest.raises(ValueError, match='exactly once'):
        judge.judge_answer(task, '', Snapshot.load('requests'), Settings())


@pytest.mark.parametrize('total,unsupported', [(1, -1), (1, 2), (-1, 0), (True, 0)])
def test_judge_rejects_invalid_claim_counts(monkeypatch, total, unsupported):
    payload = {'items': [{'id': 'a', 'covered': True}],
               'claims_total': total, 'claims_unsupported': unsupported}
    monkeypatch.setattr(judge, 'call_model', lambda *a, **k: Mock(text=json.dumps(payload)))
    with pytest.raises(ValueError, match='claim counts'):
        judge.judge_answer({'ticket': 't', 'checklist': [{'id': 'a', 'fact': 'a'}]}, '',
                           Snapshot.load('requests'), Settings())


def test_rescore_preserves_source_and_failed_attempts(tmp_path):
    from pathlib import Path
    from companion.config import ROOT
    source, dest = tmp_path / 'old', tmp_path / 'new'
    source.mkdir()
    trace = 'traces/agent/R05__r2.jsonl'
    (source / trace).parent.mkdir(parents=True)
    (source / trace).write_bytes((ROOT / 'results/m2-eval' / trace).read_bytes())
    old = [json.loads(l) for l in (ROOT / 'results/m2-eval/runs.jsonl').read_text(encoding='utf-8').splitlines()]
    success = next(r for r in old if r['system'] == 'agent' and r['task_id'] == 'R05' and r['run'] == 2)
    failed = row(task_id='R05', run=1, error='original crash')
    write_rows(source / 'runs.jsonl', [failed, success])
    before = (source / 'runs.jsonl').read_bytes()
    evaluate.rescore(source, dest)
    assert (source / 'runs.jsonl').read_bytes() == before
    assert evaluate._read_rows(dest / 'runs.jsonl')[0] == failed
    assert (dest / 'rescore.json').is_file()
    with pytest.raises(FileExistsError):
        evaluate.rescore(source, dest)
    with pytest.raises(ValueError):
        evaluate.rescore(source, source / 'nested')


def test_m3_report_variants_reliability_pairs_and_per_task_costs(tmp_path):
    import csv

    runs, judgments = [], []
    for system, outcomes in [('agent', [True, True, False]), ('verify', [True, True, True])]:
        for k, success in enumerate(outcomes, 1):
            runs.append(row(system=system, run=k, localization=1, citation_validity=1,
                            n_citations=1, steps=4, model_calls=4, tool_calls=3,
                            input_tokens=100, output_tokens=20, latency_s=2,
                            cost_usd=.01 if system == 'agent' else .02))
            judgments.append(row(system=system, run=k, coverage=1 if success else .5,
                                 critical_error=False))
    write_rows(tmp_path / 'runs.jsonl', runs)
    write_rows(tmp_path / 'judgments.jsonl', judgments)
    (tmp_path / 'config.json').write_text(json.dumps({'systems': ['agent', 'verify'],
        'task_ids': ['R01'], 'runs': 3, 'task_categories': {'R01': 'multi_hop'}}))
    text = write_report(tmp_path)
    assert '| agent | 2 | 1 | 33% |' in text
    assert '| agent | 3 | 1 | 0% |' in text
    assert '| verify | 3 | 1 | 100% |' in text
    assert '| verify | 1 | 3 | 33.33 | 0.01000 |' in text
    assert 'not pass@k' in text
    with (tmp_path / 'per_task.csv').open() as f:
        task = next(csv.DictReader(f))
    assert task['verify_cost_usd'] == '0.02'
    assert task['verify_steps'] == '4.0'
    assert task['verify_model_calls'] == '4.0'
    assert task['verify_input_tokens'] == '100.0'
    assert task['verify_latency_s'] == '2.0'


def test_m3_report_unjudged_runs_are_not_measured_failures(tmp_path):
    write_rows(tmp_path / 'runs.jsonl', [row(system='clarify'), row(system='callers', error='api_error')])
    text = write_report(tmp_path)
    quality = text.split('## Quality')[1].split('## Cost')[0]
    assert '| clarify | 1 | – |' in quality
    assert '| callers | 1 | 0% |' in quality
    assert '| clarify | 1 | 0 | – |' in text
    assert '(ungraded)' in text


def test_accounting_preserves_unknown_costs_and_all_attempts(tmp_path):
    import csv

    write_rows(tmp_path / 'runs.jsonl', [row(error='api_error', cost_usd=.01, reserved_usd=.25),
                                       row(cost_usd=.02, reserved_usd=0),
                                       row(task_id='R02', error='crash')])
    (tmp_path / 'config.json').write_text(json.dumps({'systems': ['agent'],
        'task_ids': ['R01', 'R02', 'R03'], 'runs': 1}))
    rows = merged_rows(tmp_path)
    assert [r['cost_usd'] for r in rows] == [.02, None, None]
    text = write_report(tmp_path)
    assert '| agent runs | 3 | 0.030000 | 1 | 0.250000 | 1 |' in text
    costs = text.split('## Cost per task')[1].split('## Recorded accounting')[0]
    assert '| agent | – | – | – | – | – | – | – |' in costs
    with (tmp_path / 'per_task.csv').open() as f:
        rows = list(csv.DictReader(f))
    assert rows[1]['agent_cost_usd'] == rows[2]['agent_cost_usd'] == ''


def test_crashed_run_recovers_known_spend_and_reservations_from_trace(tmp_path, monkeypatch):
    def crash(system, ticket, repo, settings, trace_path, **kwargs):
        trace_path.parent.mkdir(parents=True)
        write_rows(trace_path, [{'event': 'controller', 'action': 'budget_settled', 'cost_usd': .01},
                               {'event': 'controller', 'action': 'budget_uncertain',
                                'reservation_id': 'request-1', 'reserved_usd': .25}])
        raise RuntimeError('after a paid request')

    monkeypatch.setattr(evaluate, 'run_system', crash)
    result = evaluate._one_run(tmp_path, Settings(), 'verify', load_tasks('dev')[0], 1)
    assert result['variant'] == 'verify'
    assert result['cost_usd'] == .01
    assert result['reserved_usd'] == .25
    assert result['uncertain_reservations'] == ['request-1']
    assert result['error'].startswith('RuntimeError:')


def test_reliability_excludes_partial_tasks_but_counts_failed_runs(tmp_path):
    write_rows(tmp_path / 'runs.jsonl', [row(run=1, error='api_error'), row(run=2, error='api_error'),
                                       row(task_id='R02', run=1), row(task_id='R02', run=2, error='crash')])
    text = write_report(tmp_path)
    reliability = text.split('## Repeated-run reliability')[1].split('## Paired comparison')[0]
    assert '| agent | 1 | 1 | 0% |' in reliability
    assert '| agent | 2 | 1 | 0% |' in reliability


def test_judge_validation_failure_preserves_paid_response_accounting(monkeypatch):
    events = [{'action': 'budget_settled', 'cost_usd': .02},
              {'action': 'budget_uncertain', 'reservation_id': 'judge-1', 'reserved_usd': .3}]
    monkeypatch.setattr(judge, 'call_model', lambda *a, **k: Mock(text='invalid json', events=events))
    with pytest.raises(ValueError) as caught:
        judge.judge_answer({'ticket': 't', 'checklist': [{'id': 'a', 'fact': 'a'}]}, '',
                           Snapshot.load('requests'), Settings())
    assert caught.value.events == events


def test_successful_judge_keeps_retry_reservation_metadata(monkeypatch):
    events = [{'action': 'budget_settled', 'cost_usd': .02},
              {'action': 'budget_uncertain', 'reservation_id': 'judge-1', 'reserved_usd': .3}]
    payload = {'items': [{'id': 'a', 'covered': True}], 'claims_total': 1, 'claims_unsupported': 0}
    monkeypatch.setattr(judge, 'call_model', lambda *a, **k: Mock(
        text=json.dumps(payload), events=events, cost_usd=.02))
    result = judge.judge_answer({'ticket': 't', 'checklist': [{'id': 'a', 'fact': 'a'}]}, '',
                               Snapshot.load('requests'), Settings())
    assert result['judge_cost_usd'] == .02
    assert result['reserved_usd'] == .3
    assert result['uncertain_reservations'] == ['judge-1']


def test_report_includes_optional_ranked_system(tmp_path):
    write_rows(tmp_path / 'runs.jsonl', [row(system='agent_ranked', error='api_error')])
    assert '| agent_ranked |' in write_report(tmp_path)
