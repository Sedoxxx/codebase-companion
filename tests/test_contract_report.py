"""Offline contract cohort diagnostics and durable isolated judge integration."""
import json
from unittest.mock import Mock

import pytest

from companion import contract_report, evaluate
from companion.config import ROOT, Settings
from companion.evaluation_contract import load_contract
from companion.trace import Tracer

RELEASE=ROOT/'evaluation/contract-v2'


def test_v2_frozen_release_size_decisions_and_legacy_preservation():
    dev, ds=load_contract('dev',release_dir=RELEASE)
    holdout, hs=load_contract('holdout',release_dir=RELEASE,allow_holdout=True)
    original, _=load_contract('holdout',allow_holdout=True)
    assert len(holdout)==60 and len(hs)==6
    assert not ds.keys() & hs.keys()
    assert sum(t['expected_decision']!='answer' for t in holdout)>=12
    assert holdout[:15]==original
    assert len(dev)==15
    assert json.loads((RELEASE/'source_review.json').read_text())['status']=='approved'


def test_contract_recovery_retry_is_isolated_and_agent_not_rerun(tmp_path,monkeypatch):
    task=load_contract('dev')[0][0]
    monkeypatch.setattr(evaluate,'write_report',lambda *a,**k:'')
    calls=[]
    def worker(system,ticket,repo,settings,path,**kwargs):
        calls.append(kwargs)
        if kwargs.get('_judgment') is not None:
            assert kwargs['_judge_kind']=='contract'
            assert kwargs['_judge_context']['asked_user'] is False
            return dict(review={'provenance':'llm_judge','actionable_success':None},judge_cost_usd=.003,error=None),Tracer(path)
        return dict(answer='saved',status='answered',stop_reason='finish',evidence=[],
            totals=dict(model_calls=0,tool_calls=0,steps=0,input_tokens=0,cached_tokens=0,
                output_tokens=0,cost_usd=0,latency_s=0)),Tracer(path)
    monkeypatch.setattr(evaluate,'run_cancellable',worker)
    evaluate.evaluate(tmp_path,Settings(),['agent'],task_set='contract-dev',only=[task['id']],judge=False)
    config=json.loads((tmp_path/'config.json').read_text())
    agent=evaluate._read_rows(tmp_path/'runs.jsonl')[0]
    orphan=tmp_path/'contract-judge-traces'/'orphan.jsonl'
    tracer=Tracer(orphan)
    tracer.log('controller',action='judge_start',**{k:agent[k] for k in ('system','variant','task_id','run','attempt_id')},
        judgment_attempt_id='orphan',retry_of_judgment=None,judge_kind='contract',experiment_fingerprint=config['fingerprint'])
    tracer.log('controller',action='budget_settled',cost_usd=.012)
    before=orphan.read_bytes()
    for _ in range(2):
        evaluate.evaluate(tmp_path,Settings(),['agent'],task_set='contract-dev',only=[task['id']],mode='judge',judge_kind='contract')
    assert len(calls)==2 and '_judgment' not in calls[0]
    assert calls[1]['_judgment_metadata']['retry_of_judgment']=='orphan'
    grades=evaluate._read_rows(tmp_path/'contract-judgments.jsonl')
    assert len(grades)==2 and grades[0]['judge_cost_usd']==.012
    assert grades[0]['error']=='coordinator_interrupted'
    assert not (tmp_path/'judgments.jsonl').exists()
    assert orphan.read_bytes()==before


def test_offline_report_preserves_missing_latest_invalid_and_every_cost(tmp_path,monkeypatch):
    tasks,_=load_contract('holdout',release_dir=RELEASE,allow_holdout=True)
    task=tasks[0]
    manifest=json.loads((RELEASE/'manifest.json').read_text())
    (tmp_path/'config.json').write_text(json.dumps(dict(task_set='contract-holdout',
        contract_release_path=str(RELEASE),release_fingerprint=manifest['fingerprint'],
        systems=['agent','agent_ranked'],task_ids=[task['id']],runs=1,fingerprint='fixture')))
    base=dict(system='agent',task_id=task['id'],run=1,attempt_id='first',error=None,
        cost_usd=.1,reserved_usd=0,uncertain_reservations=0,latency_s=2,asked_user=False)
    retry={**base,'attempt_id':'retry','error':'api_error','cost_usd':.2,'retry_of':'first'}
    for r in (base,retry): evaluate._append(tmp_path/'runs.jsonl',r)
    for r in (dict(system='agent',task_id=task['id'],run=1,attempt_id='first',error=None,
                   judge_cost_usd=.03,reserved_usd=0,uncertain_reservations=0,review={}),
              dict(system='agent',task_id=task['id'],run=1,attempt_id='first',error='invalid',
                   judge_cost_usd=.04,reserved_usd=.1,uncertain_reservations=1)):
        evaluate._append(tmp_path/'contract-judgments.jsonl',r)
    monkeypatch.setattr(evaluate,'run_cancellable',Mock(side_effect=AssertionError('no dispatch')))
    report=contract_report.summarize(tmp_path,resamples=10)
    result=report['systems']['agent']
    assert result['agent_cost']['known_recorded_usd']=='0.3'
    assert result['agent_cost']['known_failed_attempt_usd']=='0.2'
    assert result['contract_judge_cost']['known_recorded_usd']=='0.07'
    assert result['contract_judge_cost']['total_usd'] is None
    assert result['means']['actionable_success']['mean'] is None
    assert result['means']['latency_s']['mean']==2
    assert report['systems']['agent_ranked']['means']['latency_s']['mean'] is None
    assert report['slots'][0]['grade_error']=='invalid'
    assert all(c['task_count']==0 for c in report['comparisons'])
    assert next(c for c in report['comparisons'] if c['metric']=='actionable_success')['role']=='primary'
    config=json.loads((tmp_path/'config.json').read_text());config['release_fingerprint']='tampered'
    (tmp_path/'config.json').write_text(json.dumps(config))
    with pytest.raises(ValueError,match='fingerprint'):
        contract_report.summarize(tmp_path)


def test_preregistration_exclusive_binds_selection_indexes_and_shared_budget(tmp_path,monkeypatch):
    import runpy
    module=runpy.run_path(str(ROOT/'scripts/freeze_holdout_study.py'))
    index_dir=tmp_path/'indexes';index_dir.mkdir()
    (index_dir/'fixture.sqlite3').write_bytes(b'offline-index-fixture')
    destination=tmp_path/'protocol.json'
    result=module['freeze'](destination,index_dir=index_dir)
    selection=json.loads((ROOT/'results/development-selection/selection.json').read_text())
    assert result['settings']==selection['configuration']['settings']
    assert result['selected_system']==selection['selected']=='agent'
    assert result['agent_slots']==240 and result['development_smoke_slots']==4
    assert result['budget']['study_ceiling_usd']=='10'
    assert result['budget']['launch_id']=='issue15-heldout-v2'
    assert result['environment']['hybrid_index_sha256']
    assert result['live_evaluation']=='not_started'
    before=destination.read_bytes()
    with pytest.raises(FileExistsError): module['freeze'](destination,index_dir=index_dir)
    assert destination.read_bytes()==before


def test_cost_per_correct_counts_every_attempt_and_undefined_coverage(tmp_path):
    from decimal import Decimal
    tasks,_=load_contract('holdout',release_dir=RELEASE,allow_holdout=True)
    task=tasks[0]
    manifest=json.loads((RELEASE/'manifest.json').read_text())
    config=dict(task_set='contract-holdout',contract_release_path=str(RELEASE),
        release_fingerprint=manifest['fingerprint'],systems=['agent'],task_ids=[task['id']],runs=1,fingerprint='fixture')
    (tmp_path/'config.json').write_text(json.dumps(config))
    agent=dict(system='agent',task_id=task['id'],run=1,attempt_id='first',error=None,
               cost_usd=.1,reserved_usd=0,uncertain_reservations=0,asked_user=False)
    evaluate._append(tmp_path/'runs.jsonl',agent)
    evaluate._append(tmp_path/'runs.jsonl',{**agent,'attempt_id':'retry','error':'api_error','cost_usd':.2})
    review=dict(provenance='llm_judge',claim_support=['supported'],required_steps=['present']*len(task['required_steps']),
                decision_appropriate=True,critical_error=False,actionable_success=True)
    grade=dict(system='agent',task_id=task['id'],run=1,attempt_id='first',error=None,
               review=review,judge_cost_usd=.03,reserved_usd=0,uncertain_reservations=0)
    evaluate._append(tmp_path/'contract-judgments.jsonl',grade)
    evaluate._append(tmp_path/'judgments.jsonl',{**grade,'error':'failed','judge_cost_usd':.04})
    data=contract_report.summarize(tmp_path,resamples=10)['systems']['agent']['cost_per_correct_investigation']
    assert Decimal(data['value_usd'])==Decimal('.37')
    assert data['correct_first_attempts']==1 and data['cost_attempts']==4
    assert data['outcome_observed']==data['slots']==1
    assert 'Cost per correct USD' in contract_report.write_report(tmp_path)
    evaluate._append(tmp_path/'contract-judgments.jsonl',{**grade,'review':{**review,'actionable_success':False},'judge_cost_usd':.01})
    data=contract_report.summarize(tmp_path,resamples=10)['systems']['agent']['cost_per_correct_investigation']
    assert data['value_usd'] is None and data['undefined_reason']=='zero_successes'
    evaluate._append(tmp_path/'contract-judgments.jsonl',{**grade,'error':'invalid','judge_cost_usd':.01,'reserved_usd':.1})
    data=contract_report.summarize(tmp_path,resamples=10)['systems']['agent']['cost_per_correct_investigation']
    assert data['value_usd'] is None and data['unknown_or_uncertain_cost_attempts']==1
    assert data['undefined_reason']=='incomplete_cost'
    config['task_ids'].append(tasks[1]['id'])
    (tmp_path/'config.json').write_text(json.dumps(config))
    data=contract_report.summarize(tmp_path,resamples=10)['systems']['agent']['cost_per_correct_investigation']
    assert data['value_usd'] is None and data['outcome_observed']<data['slots']
