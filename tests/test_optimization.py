"""Offline protocol fixtures; no human study or provider dispatch."""
import json
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

import pytest

from companion import optimization as opt
from companion.config import Settings
from companion.experiment import canonical_hash
from companion.evaluation_contract import load_contract


def study(tmp_path,**kwargs):
    directory=tmp_path/'study'
    plan=opt.preregister(directory,question='Does the primary improve actionable success without raising cost?',
        systems=('agent','agent_ranked'),budget_usd='10',**kwargs)
    return directory,plan


def add_artifacts(directory,plan,*,missing_cost=False):
    folder=directory/'evaluation';folder.mkdir()
    config={'systems':sorted(plan['systems']),'runs':plan['runs'],'task_set':'contract-dev',
        'task_ids':plan['task_ids'],'settings':plan['configurations']['agent']['settings'],
        'source_sha256':plan['source_sha256'],'data_sha256':plan['data_sha256'],
        'release_fingerprint':plan['release_fingerprint'],'fingerprint':'fixture-fingerprint'}
    (folder/'config.json').write_text(json.dumps(config),encoding='utf-8')
    tasks,_=load_contract('dev')
    tasks={t['id']:t for t in tasks}
    rows,reviews=[],{}
    for system in plan['systems']:
        for tid in plan['task_ids']:
            attempt=f'{system}:{tid}'
            rows.append(dict(system=system,task_id=tid,run=1,attempt_id=attempt,error=None,
                retry_of=None,cost_usd=None if missing_cost else .01,reserved_usd=0,uncertain_reservations=[],
                experiment_fingerprint='fixture-fingerprint',synthetic=plan['synthetic']))
            reviews[attempt]=dict(provenance='synthetic' if plan['synthetic'] else 'llm_judge',
                actionable_success=True,decision_appropriate=True,critical_error=False,clarification_reply_available=True,
                claim_support=['supported'],required_steps=['present']*len(tasks[tid]['required_steps']))
    (folder/'runs.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows),encoding='utf-8')
    return rows,reviews


def test_preregistration_is_dev_only_and_immutable(tmp_path):
    directory,plan=study(tmp_path)
    assert plan['split']=='dev' and plan['configurations']['agent']['settings']==Settings().to_dict()
    assert set(plan['configuration_hashes'])=={'agent','agent_ranked'}
    with pytest.raises(FileExistsError):
        opt.preregister(directory,question='late tuning',systems=('agent','agent_ranked'),budget_usd='1')
    plan['quality_tolerance']=.5
    (directory/'plan.json').write_text(json.dumps(plan),encoding='utf-8')
    with pytest.raises(ValueError,match='modified'):
        opt.compare(directory)


def test_missing_evidence_retains_baseline_and_locks_concretely(tmp_path):
    directory,plan=study(tmp_path)
    result=opt.compare(directory)
    assert result['selected']=='agent' and result['selection_basis']=='insufficient_evidence'
    lock=opt.lock_selection(directory)
    assert lock['configuration_sha256']==plan['configuration_hashes']['agent']
    with pytest.raises(FileExistsError):opt.lock_selection(directory)
    with pytest.raises(ValueError,match='locked'):opt.run_development(directory,live=True)
    assert 'not evidence of superiority' in (directory/'comparison.md').read_text()


def test_synthetic_fixture_cannot_promote_even_perfect_labels(tmp_path):
    directory,plan=study(tmp_path,synthetic=True)
    rows,reviews=add_artifacts(directory,plan)
    result=opt.compare(directory,reviews=reviews)
    assert result['selected']=='agent'
    assert result['comparisons']['agent_ranked']['paired']['task_count']==len(plan['task_ids'])
    with pytest.raises(ValueError,match='real preregistration'):opt.run_development(directory,live=True)


def test_gate_regression_unknown_cost_and_small_sample():
    policy={'minimum_tasks':5,'quality_tolerance':.02,'cost_tolerance':0}
    comparison={'task_count':10,'interval_95_percentile':[0,.2],'difference':.1}
    def gate(**kwargs):
        args=dict(comparison=comparison,baseline_cost=Decimal('1'),candidate_cost=Decimal('.8'),
            policy=policy,complete=True,real=True,critical_delta=0)
        args.update(kwargs);return opt.promotion(**args)
    assert gate()=='promote'
    assert gate(candidate_cost=None)=='insufficient_evidence'
    assert gate(real=False)=='insufficient_evidence'
    assert gate(complete=False)=='insufficient_evidence'
    assert gate(critical_delta=1)=='retain_baseline_quality'
    assert gate(comparison={**comparison,'interval_95_percentile':[-.03,.2]})=='retain_baseline_quality'
    assert gate(candidate_cost=Decimal('2'))=='retain_baseline_cost'
    assert gate(comparison={**comparison,'task_count':4})=='insufficient_evidence'


def test_all_attempt_spend_includes_failed_retry_and_unknowns(tmp_path):
    directory,plan=study(tmp_path,synthetic=True)
    rows,reviews=add_artifacts(directory,plan)
    retry={**rows[0],'attempt_id':'retry','retry_of':rows[0]['attempt_id'],'error':'api_error','cost_usd':.25}
    with (directory/'evaluation/runs.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(retry)+'\n')
    result=opt.compare(directory,reviews=reviews)
    cost=result['costs']['agent']['agent']
    assert Decimal(cost['known_failed_attempt_usd'])==Decimal('.25')
    assert cost['attempts']==len(plan['task_ids'])+1
    retry['attempt_id']='uncertain';retry['cost_usd']=None;retry['reserved_usd']=.26
    with (directory/'evaluation/runs.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(retry)+'\n')
    cost=opt.compare(directory,reviews=reviews)['costs']['agent']['agent']
    assert cost['unknown_or_uncertain_attempts']==1 and cost['total_usd'] is None


def test_incompatible_cohort_and_reviews_are_rejected(tmp_path):
    directory,plan=study(tmp_path,synthetic=True)
    rows,reviews=add_artifacts(directory,plan)
    reviews[next(iter(reviews))]['provenance']='human'
    with pytest.raises(ValueError,match='synthetic'):opt.compare(directory,reviews=reviews)
    config=directory/'evaluation/config.json'
    data=json.loads(config.read_text());data['task_set']='eval';config.write_text(json.dumps(data))
    with pytest.raises(ValueError,match='cohort'):opt.compare(directory)


def test_one_holdout_claim_is_resumable_but_cannot_change_output_or_release(tmp_path):
    directory,plan=study(tmp_path)
    opt.lock_selection(directory)
    destination=tmp_path/'heldout'
    claim=opt.claim_holdout(directory,destination)
    assert opt.claim_holdout(directory,destination)==claim
    with pytest.raises(ValueError,match='already claimed'):opt.claim_holdout(directory,tmp_path/'other')
    with pytest.raises(ValueError,match='locked'):opt.run_development(directory,live=True)
    (directory/'evaluation').mkdir()
    (directory/'evaluation/changed').write_text('new evidence')
    with pytest.raises(ValueError,match='evidence changed'):opt.claim_holdout(directory,destination)


def test_paid_wrapper_requires_optin_and_predeclared_ceiling(tmp_path,monkeypatch):
    directory,plan=study(tmp_path)
    from companion import evaluate
    dispatch=Mock()
    monkeypatch.setattr(evaluate,'evaluate',dispatch)
    with pytest.raises(ValueError,match='live=True'):opt.run_development(directory)
    monkeypatch.setenv('COMPANION_LAUNCH_BUDGET_USD','11')
    with pytest.raises(ValueError,match='cap'):opt.run_development(directory,live=True)
    dispatch.assert_not_called()
    monkeypatch.setenv('COMPANION_LAUNCH_BUDGET_USD','10')
    opt.run_development(directory,live=True)
    assert dispatch.call_args.kwargs['task_set']=='contract-dev'
    assert dispatch.call_args.kwargs['only']==plan['task_ids']
    assert dispatch.call_args.kwargs['judge'] is False


def test_source_drift_and_holdout_task_ids_rejected(tmp_path,monkeypatch):
    directory,plan=study(tmp_path)
    monkeypatch.setattr(opt,'provenance',lambda:{'source_sha256':'changed','data_sha256':plan['data_sha256']})
    with pytest.raises(ValueError,match='source/data'):opt.compare(directory)
    with pytest.raises(ValueError,match='development tasks'):
        opt.preregister(tmp_path/'bad',question='x',task_ids=['not-dev'],budget_usd='1')


def test_retry_cannot_be_substituted_for_independent_repeat(tmp_path):
    directory,plan=study(tmp_path,synthetic=True)
    rows,reviews=add_artifacts(directory,plan)
    victim=rows[0]
    victim['retry_of']='missing-parent'
    (directory/'evaluation/runs.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))
    report=opt.compare(directory,reviews=reviews)
    paired=report['comparisons']['agent_ranked']['paired']
    assert paired['incomplete_slots']==1
    assert report['selection_basis']=='insufficient_evidence'


def test_decimal_fractional_cost_tolerance():
    policy={'minimum_tasks':5,'quality_tolerance':0,'cost_tolerance':.05}
    c={'task_count':10,'interval_95_percentile':[0,.2],'difference':.1}
    assert opt.promotion(c,Decimal('1'),Decimal('1.04'),policy=policy,complete=True,real=True,critical_delta=0)=='promote'


def test_explicit_release_location_is_provenance_not_identity(tmp_path):
    import shutil
    import threading
    from companion.evaluate import evaluate
    from companion.evaluation_contract import RELEASE_DIR
    alternate=tmp_path/'release'
    shutil.copytree(RELEASE_DIR,alternate)
    cancelled=threading.Event();cancelled.set()
    outputs=[tmp_path/'first',tmp_path/'second']
    for output,release in zip(outputs,[RELEASE_DIR,alternate]):
        evaluate(output,Settings(),['agent'],task_set='contract-dev',judge=False,
            cancel_event=cancelled,release_dir=release)
    a,b=[json.loads((output/'config.json').read_text()) for output in outputs]
    assert a['release_fingerprint']==b['release_fingerprint']
    assert a['fingerprint']==b['fingerprint']
    assert a['contract_release_path']!=b['contract_release_path']


def test_selection_cannot_change_settings_even_if_resealed(tmp_path):
    directory,plan=study(tmp_path)
    selected=opt.lock_selection(directory)
    selected.pop('sha256')
    selected['configuration']['settings']['model']='changed'
    selected['configuration_sha256']=canonical_hash(selected['configuration'])
    (directory/'selection.json').write_text(json.dumps(opt._seal(selected)))
    with pytest.raises(ValueError,match='selection does not match'):
        opt.claim_holdout(directory,tmp_path/'heldout')


def test_distinct_holdout_release_cannot_reuse_development_repository(tmp_path):
    import shutil
    from companion.evaluation_contract import RELEASE_DIR
    directory,plan=study(tmp_path)
    opt.lock_selection(directory)
    alternate=tmp_path/'overlap'
    shutil.copytree(RELEASE_DIR,alternate)
    path=alternate/'manifest.json'
    manifest=json.loads(path.read_text())
    sources=manifest['repositories']
    dev=next(meta['source'] for meta in sources.values() if meta['split']=='dev')
    target=next(meta for meta in sources.values() if meta['split']=='holdout')
    target['source']=dev
    manifest['fingerprint']=canonical_hash({key:manifest[key] for key in ('schema_version','repositories','task_files','metric_contract_sha256')})
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError,match='overlaps development'):
        opt.claim_holdout(directory,tmp_path/'out',release_dir=alternate)
