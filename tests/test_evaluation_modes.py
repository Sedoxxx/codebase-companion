"""Evaluation orchestration with fixtures and temporary budgets only."""
import json
import threading
from pathlib import Path
from unittest.mock import Mock

import pytest

from companion import evaluate
from companion.budget import Ledger, BudgetError, current_launch_id, launch_scope
from companion.config import Settings
from companion.trace import Tracer
from companion.worker import run_cancellable


def _reserve_worker(connection, stopped, request):
    with launch_scope(request['_launch_id']):
        try:
            Ledger().reserve('gpt-6-luna', 4096)
            answer = current_launch_id()
        except BudgetError:
            answer = 'budget-blocked'
    connection.send(('result', {'answer':answer}))
    connection.close()


def test_spawned_attempts_share_one_launch_ceiling(tmp_path, monkeypatch):
    monkeypatch.setenv('COMPANION_LAUNCH_BUDGET_USD', '.4')
    with launch_scope('same-evaluation'):
        first, _ = run_cancellable('agent', 't', 'requests', Settings(), tmp_path/'a', _target=_reserve_worker)
        second, _ = run_cancellable('agent', 't', 'requests', Settings(), tmp_path/'b', _target=_reserve_worker)
    assert first['answer'] == 'same-evaluation'
    assert second['answer'] == 'budget-blocked'
    status = Ledger().status()
    assert len(status['launches']) == 1
    assert status['reserved_usd'] > 0  # unsettled never released by worker shutdown


def test_contract_dev_routes_snapshot_without_gold_to_agent(tmp_path, monkeypatch):
    calls = []
    def offline_worker(system, ticket, repo, settings, trace_path, **kwargs):
        calls.append((ticket, kwargs))
        tracer = Tracer(trace_path)
        totals = dict(model_calls=0,tool_calls=0,steps=0,input_tokens=0,cached_tokens=0,output_tokens=0,cost_usd=0,latency_s=0)
        return dict(answer='', status='partial', stop_reason='finish', evidence=[],totals=totals), tracer
    monkeypatch.setattr(evaluate, 'run_cancellable', offline_worker)
    monkeypatch.setattr(evaluate, 'write_report', lambda *a, **k:'')
    from companion.evaluation_contract import load_contract
    tasks, _ = load_contract('dev')
    evaluate.evaluate(tmp_path, Settings(), ['agent'], task_set='contract-dev', only=[tasks[0]['id']], judge=False)
    assert len(calls) == 1
    ticket, kwargs = calls[0]
    assert ticket == tasks[0]['ticket']
    assert not {'checklist','required_steps','gold','expected_decision'} & kwargs.keys()
    assert kwargs['_snapshot'].name == tasks[0]['repo']
    config = json.loads((tmp_path/'config.json').read_text())
    assert config['task_set'] == 'contract-dev'
    assert config['task_file_sha256'] and config['snapshots']
    row = evaluate._read_rows(tmp_path/'runs.jsonl')[0]
    assert row['error'] is None
    assert row['execution_mode'] == 'live-agent'  # execution semantics, mocked test is not quality evidence


def test_holdout_requires_explicit_access_before_attempt(tmp_path, monkeypatch):
    worker = Mock()
    monkeypatch.setattr(evaluate, 'run_cancellable', worker)
    with pytest.raises(ValueError, match='holdout'):
        evaluate.evaluate(tmp_path, Settings(), ['agent'], task_set='contract-holdout', judge=False)
    worker.assert_not_called()


def test_precancel_and_bounded_queue_leave_unstarted_slots_for_resume(tmp_path, monkeypatch):
    cancelled = threading.Event()
    calls = []
    def run(out, settings, system, task, k):
        calls.append(task['id'])
        cancelled.set()
        return dict(system=system,task_id=task['id'],run=k,trace='traces/a.jsonl',error='cancelled',retryable=True)
    monkeypatch.setattr(evaluate, '_one_run', run)
    monkeypatch.setattr(evaluate, 'write_report', lambda *a,**k:'')
    evaluate.evaluate(tmp_path, Settings(), ['agent'], task_set='dev', workers=1, judge=False, cancel_event=cancelled)
    assert len(calls) == 1
    assert len(evaluate._read_rows(tmp_path/'runs.jsonl')) == 1
    evaluate.evaluate(tmp_path, Settings(), ['agent'], task_set='dev', workers=1, judge=False, cancel_event=cancelled)
    assert len(calls) == 1


def test_replay_never_dispatches_and_preserves_attempt_bytes(tmp_path, monkeypatch):
    source, destination = tmp_path/'source', tmp_path/'replay'
    source.mkdir()
    data = b'{"task_id":"task-A","error":"api_error"}\n'
    (source/'runs.jsonl').write_bytes(data)
    monkeypatch.setattr(evaluate, 'run_cancellable', Mock(side_effect=AssertionError('paid dispatch')))
    monkeypatch.setattr(evaluate, 'write_report', lambda *a,**k:'offline')
    assert evaluate.replay(source,destination) == 'offline'
    assert (source/'runs.jsonl').read_bytes() == (destination/'runs.jsonl').read_bytes() == data
    assert json.loads((destination/'replay.json').read_text())['new_model_runs'] == 0
    with pytest.raises(FileExistsError):
        evaluate.replay(source,destination)


def test_cli_requires_live_optin(monkeypatch, tmp_path):
    from companion.cli import main
    dispatch = Mock()
    monkeypatch.setattr(evaluate, 'evaluate', dispatch)
    with pytest.raises(ValueError, match='--live'):
        main(['eval','--out',str(tmp_path)])
    dispatch.assert_not_called()
    main(['eval','--out',str(tmp_path),'--live','--mode','judge','--timeout','2'])
    assert dispatch.call_args.kwargs['mode'] == 'judge'
    assert dispatch.call_args.args[1].max_wall_seconds == 2


def test_judge_only_uses_saved_attempt_and_never_runs_agent(tmp_path, monkeypatch):
    task = evaluate.load_tasks('dev')[0]
    monkeypatch.setattr(evaluate, 'write_report', lambda *a,**k:'')
    monkeypatch.setattr(evaluate, '_one_run', Mock(side_effect=AssertionError('agent rerun')))
    row = dict(system='agent',variant='agent',task_id=task['id'],run=1,attempt_id='original',repo=task['repo'],answer='saved',error=None)
    def grade(system,ticket,repo,settings,path,**kwargs):
        assert kwargs['_judgment'][1] == 'saved'
        return {'coverage':1,'error':None}, Tracer(path)
    monkeypatch.setattr(evaluate, 'run_cancellable', grade)
    # Normal identity must exist before judge-only resumption.
    from companion.experiment import ensure_config, experiment_config
    ensure_config(tmp_path,experiment_config(Settings(),['agent'],1,'dev',[task]))
    evaluate._append(tmp_path/'runs.jsonl',row)
    evaluate.evaluate(tmp_path,Settings(),['agent'],task_set='dev',only=[task['id']],mode='judge')
    assert evaluate._read_rows(tmp_path/'runs.jsonl') == [row]
    grades=evaluate._read_rows(tmp_path/'judgments.jsonl')
    assert grades[0]['attempt_id']=='original' and grades[0]['execution_mode']=='live-judge'


def test_recover_orphan_trace_keeps_cost_and_retry_lineage(tmp_path, monkeypatch):
    task = evaluate.load_tasks('dev')[0]
    path = tmp_path/'traces'/'agent'/f"{task['id']}__r1_orphan.jsonl"
    tracer = Tracer(path)
    tracer.log('controller',action='budget_settled',cost_usd=.012)
    monkeypatch.setattr(evaluate,'write_report',lambda *a,**k:'')
    def resumed(out,settings,system,task,k):
        return dict(system=system,task_id=task['id'],run=k,trace='traces/new.jsonl',error=None,retryable=False)
    monkeypatch.setattr(evaluate,'_one_run',resumed)
    evaluate.evaluate(tmp_path,Settings(),['agent'],task_set='dev',only=[task['id']],judge=False)
    rows=evaluate._read_rows(tmp_path/'runs.jsonl')
    assert len(rows)==2
    assert rows[0]['error']=='coordinator_interrupted' and rows[0]['cost_usd']==.012
    assert rows[1]['retry_of']==path.stem
    before=path.read_bytes()
    evaluate.evaluate(tmp_path,Settings(),['agent'],task_set='dev',only=[task['id']],judge=False)
    assert path.read_bytes()==before and len(evaluate._read_rows(tmp_path/'runs.jsonl'))==2


def _budgeted_provider(connection, stopped, request):
    """Child-only fixture: emulates provider dispatch using a temporary ledger."""
    from companion.trace import Tracer
    with launch_scope(request['_launch_id']):
        try:
            Ledger().reserve('gpt-6-luna',4096)
        except BudgetError:
            connection.send(('error','BudgetError'))
            connection.close()
            return
    if request['_judgment'] is not None:
        result={'coverage':1,'error':None}
    else:
        result=dict(answer='',status='answered',stop_reason='finish',evidence=[],
            totals=dict(model_calls=0,tool_calls=0,steps=0,input_tokens=0,cached_tokens=0,output_tokens=0,cost_usd=0,latency_s=0))
    connection.send(('result',result))
    connection.close()


def test_evaluator_concurrent_agent_and_judge_children_share_launch(tmp_path,monkeypatch):
    tasks=evaluate.load_tasks('dev')[:2]
    monkeypatch.setenv('COMPANION_LAUNCH_BUDGET_USD','.8')
    monkeypatch.setattr(evaluate,'write_report',lambda *a,**k:'')
    def supervised(*args,**kwargs):
        return run_cancellable(*args,**kwargs,_target=_budgeted_provider)
    monkeypatch.setattr(evaluate,'run_cancellable',supervised)
    with launch_scope('agents-and-judges'):
        evaluate.evaluate(tmp_path,Settings(),['agent'],task_set='dev',only=[t['id'] for t in tasks],workers=2)
    status=Ledger().status()
    assert len(status['launches'])==1 and status['launches'][0]['launch_id']=='agents-and-judges'
    assert status['launches'][0]['calls']==3
    assert len(evaluate._read_rows(tmp_path/'runs.jsonl'))==2
    grades=evaluate._read_rows(tmp_path/'judgments.jsonl')
    assert len(grades)==2 and sum(r.get('error') is not None for r in grades)==1
    assert status['reserved_usd']>0  # all three fixture dispatches remain uncertain/pending


def _hanging_judge(connection,stopped,request):
    if request['_judgment'] is None:
        _budgeted_provider(connection,stopped,request)
        return
    tracer=Tracer(None,event_sink=lambda e:connection.send(('event',e)))
    tracer.log('controller',action='judge_ready')
    import time
    time.sleep(30)


def test_cancel_during_judge_reaps_child_and_preserves_grade_attempt(tmp_path,monkeypatch):
    import multiprocessing as mp
    task=evaluate.load_tasks('dev')[0]
    cancelled=threading.Event()
    before={p.pid for p in mp.active_children()}
    def supervised(*args,**kwargs):
        return run_cancellable(*args,**kwargs,_target=_hanging_judge,
            on_event=lambda e:cancelled.set() if e.get('action')=='judge_ready' else None,
            shutdown_grace_s=.05)
    monkeypatch.setattr(evaluate,'run_cancellable',supervised)
    monkeypatch.setattr(evaluate,'write_report',lambda *a,**k:'')
    evaluate.evaluate(tmp_path,Settings(max_wall_seconds=10),['agent'],task_set='dev',only=[task['id']],cancel_event=cancelled)
    grade=evaluate._read_rows(tmp_path/'judgments.jsonl')[0]
    assert grade['error']=='cancelled' and (tmp_path/grade['trace']).exists()
    assert {p.pid for p in mp.active_children()}==before


def test_recover_orphan_judge_keeps_cost_link_and_retry_lineage(tmp_path, monkeypatch):
    from companion.experiment import ensure_config, experiment_config
    task = evaluate.load_tasks('dev')[0]
    config = experiment_config(Settings(), ['agent'], 1, 'dev', [task])
    ensure_config(tmp_path, config)
    agent = dict(system='agent', variant='agent', task_id=task['id'], run=1,
                 attempt_id='saved-agent', repo=task['repo'], answer='saved', error=None)
    evaluate._append(tmp_path / 'runs.jsonl', agent)
    path = tmp_path / 'judge-traces' / 'orphan-judge.jsonl'
    tracer = Tracer(path)
    tracer.log('controller', action='judge_start', **{k: agent[k] for k in
               ('system', 'variant', 'task_id', 'run', 'attempt_id')},
               judgment_attempt_id='orphan-judge', retry_of_judgment=None,
               experiment_fingerprint=config['fingerprint'], launch_id='old-launch')
    tracer.log('controller', action='budget_settled', cost_usd=.012)
    def grade(system, ticket, repo, settings, path, **kwargs):
        assert kwargs['_judgment_metadata']['retry_of_judgment'] == 'orphan-judge'
        return dict(coverage=1, error=None, judge_cost_usd=.003), Tracer(path)
    monkeypatch.setattr(evaluate, 'run_cancellable', grade)
    monkeypatch.setattr(evaluate, 'write_report', lambda *a, **k: '')
    before = path.read_bytes()
    for _ in range(2):
        evaluate.evaluate(tmp_path, Settings(), ['agent'], task_set='dev', only=[task['id']], mode='judge')
    rows = evaluate._read_rows(tmp_path / 'judgments.jsonl')
    assert len(rows) == 2
    assert rows[0]['error'] == 'coordinator_interrupted'
    assert rows[0]['judge_cost_usd'] == .012
    assert rows[0]['attempt_id'] == rows[1]['attempt_id'] == 'saved-agent'
    assert rows[1]['retry_of_judgment'] == rows[0]['judgment_attempt_id'] == 'orphan-judge'
    assert rows[1]['judgment_attempt_id'] != 'orphan-judge'
    assert path.read_bytes() == before


def test_successful_judge_worker_streams_budget_events(monkeypatch):
    from companion import worker, judge
    class Connection:
        def __init__(self): self.sent = []
        def send(self, item): self.sent.append(item)
        def close(self): pass
    def grade(task, answer, snapshot, settings, *, _event_sink):
        _event_sink(dict(action='budget_settled', reservation_id='settled-id', cost_usd=.012))
        return dict(coverage=1, judge_cost_usd=.012)
    monkeypatch.setattr(judge, 'judge_answer', grade)
    connection = Connection()
    worker._investigate(connection, threading.Event(), dict(_launch_id='same-launch',
        _judgment=({'repo': 'requests'}, 'private answer'), _snapshot=object(), settings=Settings()))
    events = [item for kind, item in connection.sent if kind == 'event']
    assert evaluate.budget_diagnostics(events)['settled_cost_usd'] == .012
    assert 'private answer' not in json.dumps(connection.sent)


def test_contract_rescore_pins_release_and_legacy_selected_task_identity(tmp_path, monkeypatch):
    import hashlib
    import shutil
    from companion.evaluation_contract import RELEASE_DIR
    from companion.experiment import canonical_hash
    release = tmp_path / 'release'
    shutil.copytree(RELEASE_DIR, release)
    out = tmp_path / 'experiment'
    cancelled = threading.Event()
    cancelled.set()
    monkeypatch.setattr(evaluate, 'write_report', lambda *a, **k: '')
    from companion.evaluation_contract import load_contract
    tasks, _ = load_contract('dev', release_dir=release)
    evaluate.evaluate(out, Settings(), ['agent'], task_set='contract-dev', only=[tasks[0]['id']],
                      release_dir=release, judge=False, cancel_event=cancelled)
    # A byte-identical release moved elsewhere remains usable.
    moved = tmp_path / 'moved'
    shutil.copytree(release, moved)
    config_path = out / 'config.json'
    config = json.loads(config_path.read_text())
    config['contract_release_path'] = str(moved)
    config_path.write_text(json.dumps(config))
    evaluate._rescore(out)
    before = (out / 'rescore.json').read_bytes()
    legacy = dict(config)
    legacy.pop('release_fingerprint')
    config_path.write_text(json.dumps(legacy))
    evaluate._rescore(out)  # matching old selected-task and snapshot identities
    labels = moved / 'dev_tasks.jsonl'
    rows = [json.loads(line) for line in labels.read_text().splitlines()]
    rows[0]['limitation_keywords'] = ['different-label']
    labels.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    manifest_path = moved / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    manifest['task_files']['dev_tasks.jsonl'] = hashlib.sha256(labels.read_bytes()).hexdigest()
    manifest['fingerprint'] = canonical_hash({k: manifest[k] for k in
        ('schema_version', 'repositories', 'task_files', 'metric_contract_sha256')})
    manifest_path.write_text(json.dumps(manifest))
    for original, pattern in ((config, 'release differs'), (legacy, 'identity')):
        config_path.write_text(json.dumps(original))
        with pytest.raises(ValueError, match=pattern):
            evaluate._rescore(out)
        assert (out / 'rescore.json').read_bytes() == before
