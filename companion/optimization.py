"""Preregister development comparisons, conservatively lock a configuration, claim holdout once.

No model dispatch occurs unless run_development/run_holdout receive live=True.
"""
import argparse
import hashlib
import json
import math
import os
import sys
from importlib.metadata import version, PackageNotFoundError
from decimal import Decimal
from pathlib import Path

from .budget import Ledger, amount, launch_scope
from .config import Settings, ROOT
from .evaluation_contract import RELEASE_DIR, load_contract
from .experiment import canonical_hash, provenance, experiment_lock
from .evals.metrics import review_metrics
from .evals.statistics import paired_comparison
from .report import _read

VARIANTS = ('agent', 'agent_ranked', 'agent_hybrid', 'agent_hybrid_rerank', 'agent_memory', 'agent_escalate')


def _exclusive(path, data):
    path = Path(path)
    with path.open('x', encoding='utf-8') as stream:
        json.dump(data, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write('\n')


def _seal(data):
    return {**data, 'sha256':canonical_hash(data)}


def _load(path):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    expected = data.pop('sha256')
    if canonical_hash(data) != expected:
        raise ValueError('immutable protocol/selection was modified')
    return {**data, 'sha256':expected}


def _release(path):
    return json.loads((Path(path)/'manifest.json').read_text(encoding='utf-8'))['fingerprint']


def _location(path):
    path=Path(path).resolve()
    return path.relative_to(ROOT).as_posix() if ROOT in path.parents else str(path)


def _plan_release(plan):
    path=Path(plan['release_dir'])
    return path if path.is_absolute() else ROOT/path


def _environment():
    versions={}
    for package in ('openai','pydantic','sentence-transformers','torch'):
        try:
            versions[package]=version(package)
        except PackageNotFoundError:
            versions[package]=None
    directory=os.environ.get('COMPANION_HYBRID_INDEX_DIR')
    if directory and not Path(directory).is_absolute():
        raise ValueError('hybrid index directory must be absolute')
    return {'python':list(sys.version_info[:2]),'packages':versions,
        'hybrid_index_dir':directory,'hybrid_index_sha256':_artifacts(Path(directory)) if directory else None}


def preregister(directory, *, question, primary='agent_ranked', systems=VARIANTS,
                settings=None, runs=1, task_ids=None, release_dir=RELEASE_DIR,
                budget_usd='1', quality_tolerance=0, cost_tolerance=0, minimum_tasks=5,
                synthetic=False):
    """Create before any study artifacts; only repository-disjoint development tasks."""
    settings = settings or Settings()
    settings.__post_init__()
    if (not isinstance(question,str) or not question.strip() or primary not in systems or primary=='agent'
            or len(set(systems))!=len(systems) or 'agent' not in systems or any(s not in VARIANTS for s in systems)
            or type(runs) is not int or runs<1 or type(minimum_tasks) is not int or minimum_tasks<5
            or type(synthetic) is not bool):
        raise ValueError('declare question, bounded variants, repeats and one primary candidate')
    if not 0 < amount(budget_usd) <= amount('10'):
        raise ValueError('study cap must be positive and at most the default $10 ceiling')
    for value in (quality_tolerance,cost_tolerance):
        if type(value) not in (int,float) or not math.isfinite(value) or not 0<=value<=1:
            raise ValueError('tolerances must be finite fractions between zero and one')
    tasks,_ = load_contract('dev',release_dir=release_dir)
    ids = sorted(task_ids if task_ids is not None else [t['id'] for t in tasks])
    if not ids or len(ids)!=len(set(ids)) or set(ids)-{t['id'] for t in tasks}:
        raise ValueError('task IDs must be unique development tasks')
    source=provenance()
    environment=_environment()
    execution={s:{'system':s,'settings':settings.to_dict(),'source_sha256':source['source_sha256'],'environment':environment} for s in systems}
    plan=_seal(dict(schema_version=1, question=question, split='dev', task_ids=ids, runs=runs,
        release_dir=_location(release_dir), release_fingerprint=_release(release_dir),
        systems=list(systems), primary=primary, configurations=execution,
        configuration_hashes={s:canonical_hash(v) for s,v in execution.items()},
        metric='actionable_success', review_metric_version='contract-v1',
        quality_tolerance=quality_tolerance,cost_tolerance=cost_tolerance,minimum_tasks=minimum_tasks,
        bootstrap_resamples=10000, seed=26, multiplicity='one primary; all other comparisons exploratory',
        budget_usd=str(Decimal(str(budget_usd))), synthetic=synthetic,
        source_sha256=source['source_sha256'],data_sha256=source['data_sha256'],
        judge=False, provider_deterministic=False,environment=environment))
    directory=Path(directory)
    directory.mkdir(parents=True,exist_ok=True)
    if any(directory.iterdir()):
        raise FileExistsError('preregister in a new empty study directory')
    _exclusive(directory/'plan.json',plan)
    return plan


def _validate(plan):
    current=provenance()
    if _environment()!=plan['environment']:
        raise ValueError('runtime packages or hybrid indexes changed after preregistration')
    if any(current[key]!=plan[key] for key in ('source_sha256','data_sha256')):
        raise ValueError('source/data changed; protocol is stale')
    load_contract('dev',release_dir=_plan_release(plan))
    if _release(_plan_release(plan))!=plan['release_fingerprint']:
        raise ValueError('development release changed')


def _live_budget(plan):
    if amount(os.environ.get('COMPANION_LAUNCH_BUDGET_USD','10'))>amount(plan['budget_usd']):
        raise ValueError('export COMPANION_LAUNCH_BUDGET_USD at or below the preregistered cap')
    return Ledger().status()


def run_development(directory, *, live=False, workers=1, cancel_event=None):
    directory=Path(directory)
    plan=_load(directory/'plan.json')
    _validate(plan)
    if (directory/'selection.json').exists() or (directory/'holdout-claim.json').exists():
        raise ValueError('selection is locked; development tuning is closed')
    if not live or plan['synthetic']:
        raise ValueError('live=True and a real preregistration are required for paid dispatch')
    from .evaluate import evaluate
    with experiment_lock(directory/'protocol-lock'):
        if (directory/'selection.json').exists() or (directory/'holdout-claim.json').exists():
            raise ValueError('selection is locked; development tuning is closed')
        before=_live_budget(plan)
        _exclusive(directory/f"budget-before-{len(list(directory.glob('budget-before-*')))}.json",before)
        try:
            with launch_scope('study-'+plan['sha256']):
                evaluate(directory/'evaluation',Settings(**plan['configurations']['agent']['settings']),
                    plan['systems'],runs=plan['runs'],task_set='contract-dev',workers=workers,
                    only=plan['task_ids'],judge=False,cancel_event=cancel_event,release_dir=_plan_release(plan))
        finally:
            _exclusive(directory/f"budget-after-{len(list(directory.glob('budget-after-*')))}.json",Ledger().status())


def _money(rows, field):
    known=Decimal(0)
    failed=Decimal(0)
    unknown=0
    for row in rows:
        value=row.get(field)
        valid=type(value) in (int,float) and math.isfinite(value) and value>=0
        if valid:
            known+=Decimal(str(value))
            if row.get('error'):
                failed+=Decimal(str(value))
        if not valid or row.get('reserved_usd') not in (0,0.0) or row.get('uncertain_reservations'):
            unknown+=1
    return {'attempts':len(rows),'known_recorded_usd':str(known),'known_failed_attempt_usd':str(failed),
        'unknown_or_uncertain_attempts':unknown,'total_usd':str(known) if not unknown else None,
        'scope':'all recorded attempts, including retries; runtime settled costs, not invoice verification'}


def promotion(comparison, baseline_cost, candidate_cost, *, policy, complete, real, critical_delta):
    """Conservative predeclared primary gate. Unknown coverage/cost never passes."""
    interval=comparison.get('interval_95_percentile')
    if (not real or not complete or comparison['task_count']<policy['minimum_tasks'] or interval is None
            or baseline_cost is None or candidate_cost is None or critical_delta is None):
        return 'insufficient_evidence'
    if interval[0] < -policy['quality_tolerance'] or critical_delta>0:
        return 'retain_baseline_quality'
    if candidate_cost > baseline_cost * (Decimal(1)+Decimal(str(policy['cost_tolerance']))):
        return 'retain_baseline_cost'
    # Equal measured quality and equal cost provide no reason to add complexity.
    if comparison['difference']<=0 and candidate_cost>=baseline_cost:
        return 'retain_baseline_no_gain'
    return 'promote'


def compare(directory, *, reviews=None):
    """Offline report. Independent review labels are explicit, never inferred from legacy pass."""
    directory=Path(directory)
    plan=_load(directory/'plan.json')
    _validate(plan)
    tasks,_=load_contract('dev',release_dir=_plan_release(plan))
    tasks={t['id']:t for t in tasks}
    reviews=reviews or {}
    if not isinstance(reviews,dict):
        raise ValueError('reviews must map attempt IDs to explicit contract review labels')
    folder=directory/'evaluation'
    runs=_read(folder/'runs.jsonl')
    judges=_read(folder/'judgments.jsonl')
    if runs or judges:
        config=json.loads((folder/'config.json').read_text(encoding='utf-8'))
        expected={'systems':sorted(plan['systems']),'runs':plan['runs'],'task_set':'contract-dev',
            'task_ids':plan['task_ids'],'settings':plan['configurations']['agent']['settings'],
            'source_sha256':plan['source_sha256'],'data_sha256':plan['data_sha256'],
            'release_fingerprint':plan['release_fingerprint']}
        if any(config.get(k)!=v for k,v in expected.items()):
            raise ValueError('artifacts do not match the preregistered development cohort/configuration')
        if any(r.get('experiment_fingerprint')!=config['fingerprint'] for r in runs):
            raise ValueError('attempt fingerprint mismatch')
    first={}
    attempt_ids=set()
    for row in runs:
        key=(row['system'],row['task_id'],row['run'])
        if (key[0] not in plan['systems'] or key[1] not in plan['task_ids'] or type(key[2]) is not int
                or not 1<=key[2]<=plan['runs'] or row.get('synthetic',False)!=plan['synthetic']):
            raise ValueError('unexpected attempt in study artifacts')
        attempt_id=row.get('attempt_id')
        if not isinstance(attempt_id,str) or not attempt_id or attempt_id in attempt_ids:
            raise ValueError('attempt IDs must be unique and explicit')
        attempt_ids.add(attempt_id)
        if row.get('retry_of') is None:
            if key in first:
                raise ValueError('duplicate independent slot; retries require retry_of')
            first[key]=row
    if any(j.get('system') not in plan['systems'] or j.get('attempt_id') not in attempt_ids for j in judges):
        raise ValueError('judgment does not match study attempts')
    if set(reviews)-{r.get('attempt_id') for r in runs}:
        raise ValueError('review does not match a study attempt')
    values=[]
    critical={s:[] for s in plan['systems']}
    for system in plan['systems']:
        for task_id in plan['task_ids']:
            for repeat in range(1,plan['runs']+1):
                row=first.get((system,task_id,repeat))
                review=reviews.get(row.get('attempt_id')) if row else None
                if review and (review.get('provenance')=='synthetic')!=plan['synthetic']:
                    raise ValueError('synthetic review evidence cannot be mixed with real results')
                measured=review_metrics(tasks[task_id],review)
                value=False if row and row.get('error') else measured['actionable_success']
                critical[system].append(measured['critical_error'])
                values.append(dict(config=system,task_id=task_id,repetition_id=str(repeat),attempt_number=1,
                    retry_of=None,value=value,metric=plan['metric'],cohort=plan['sha256'],
                    synthetic=plan['synthetic'],provenance=measured['provenance'] or 'deterministic'))
    costs={}
    for system in plan['systems']:
        agents=_money([r for r in runs if r['system']==system],'cost_usd')
        grades=_money([r for r in judges if r['system']==system],'judge_cost_usd')
        known=Decimal(agents['known_recorded_usd'])+Decimal(grades['known_recorded_usd'])
        total=known if agents['total_usd'] is not None and grades['total_usd'] is not None else None
        costs[system]={'agent':agents,'judge':grades,'known_recorded_usd':str(known),
            'total_usd':str(total) if total is not None else None}
    comparisons={}
    for candidate in plan['systems']:
        if candidate=='agent':
            continue
        selected=[r for r in values if r['config'] in ('agent',candidate)]
        # Runtime failures and explicit reviews can coexist; use a single declared provenance class.
        sources={r['provenance'] for r in selected if r['value'] is not None and r['provenance']!='deterministic'}
        if len(sources)>1:
            raise ValueError('review provenances must be compared separately')
        for row in selected:
            row['provenance']=next(iter(sources),'deterministic')
        paired=paired_comparison(selected,'agent',candidate,metric=plan['metric'],cohort=plan['sha256'],
            role='primary' if candidate==plan['primary'] else 'exploratory',seed=plan['seed'],resamples=plan['bootstrap_resamples'])
        complete=all(r['value'] is not None for r in selected)
        critical_known=all(v is not None for s in ('agent',candidate) for v in critical[s])
        delta=(sum(critical[candidate])-sum(critical['agent'])) if critical_known else None
        a,b=costs['agent']['total_usd'],costs[candidate]['total_usd']
        # Unrun slots cannot establish free execution.
        executed=all((r['config'],r['task_id'],int(r['repetition_id'])) in first for r in selected)
        decision=promotion(paired,Decimal(a) if a is not None else None,Decimal(b) if b is not None else None,
            policy=plan,complete=complete and executed,real=not plan['synthetic'],critical_delta=delta)
        comparisons[candidate]={'paired':paired,'decision':decision,'critical_error_count_delta':delta,
            'regressed_tasks':[r for r in paired['per_task_difference'] if r['difference']<0]}
    result={'plan_sha256':plan['sha256'],'synthetic':plan['synthetic'],'costs':costs,'comparisons':comparisons,
        'selected':plan['primary'] if comparisons[plan['primary']]['decision']=='promote' else 'agent',
        'selection_basis':comparisons[plan['primary']]['decision'],
        'reviews_sha256':canonical_hash(reviews),'artifact_sha256':_artifacts(folder)}
    (directory/'comparison.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    lines=['# Preregistered development comparison','',f"Question: {plan['question']}",
        f"Plan: `{plan['sha256']}`; split: dev; metric: actionable success; synthetic: {plan['synthetic']}.",
        'One primary comparison; all remaining candidates are exploratory. Missing labels/costs are unknown.',
        '', '| candidate | paired tasks | quality delta | 95% interval | decision |', '|---|---|---|---|---|']
    for system,item in comparisons.items():
        c=item['paired'];lines.append(f"| {system} | {c['task_count']} | {c['difference']} | {c['interval_95_percentile']} | {item['decision']} |")
    lines+=['','## Full recorded attempt spend','', '| system | known agent USD | known judge USD | known failed agent USD | known failed judge USD | unknown agent/judge attempts |', '|---|---|---|---|---|---|']
    for system,c in costs.items():
        lines.append(f"| {system} | {c['agent']['known_recorded_usd']} | {c['judge']['known_recorded_usd']} | {c['agent']['known_failed_attempt_usd']} | {c['judge']['known_failed_attempt_usd']} | {c['agent']['unknown_or_uncertain_attempts']}/{c['judge']['unknown_or_uncertain_attempts']} |")
    lines+=['','Per-task paired regressions (hashed task identifiers):']
    for system,c in comparisons.items():
        lines.extend(f"- {system}: `{r['task_id_hash']}` delta {r['difference']}" for r in c['regressed_tasks'])
    lines+=['',f"Selected: **{result['selected']}** ({result['selection_basis']}). Retaining the baseline is not evidence of superiority.",
        'No human agreement or live quality is inferred from missing labels or synthetic fixtures.',
        'Known costs include every recorded retry/failure; unknown costs and uncertain reservations are not free. Ledger status is authoritative.']
    (directory/'comparison.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return result


def _artifacts(folder):
    return canonical_hash({p.relative_to(folder).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(Path(folder).rglob('*')) if p.is_file() and p.name!='.evaluation.lock'})


def lock_selection(directory, *, reviews=None):
    directory=Path(directory)
    with experiment_lock(directory/'protocol-lock'):
        if (directory/'selection.json').exists():
            raise FileExistsError('configuration already locked')
        result=compare(directory,reviews=reviews)
        plan=_load(directory/'plan.json')
        lock=_seal({'plan_sha256':plan['sha256'],'selected':result['selected'],
            'configuration':plan['configurations'][result['selected']],
            'configuration_sha256':plan['configuration_hashes'][result['selected']],
            'selection_basis':result['selection_basis'],'comparison_sha256':canonical_hash(result),
            'development_artifact_sha256':result['artifact_sha256'],'reviews_sha256':result['reviews_sha256']})
        _exclusive(directory/'reviews.json',reviews or {})
        _exclusive(directory/'selection.json',lock)
        return lock


def claim_holdout(directory, destination, *, release_dir=RELEASE_DIR):
    """One immutable release/output claim; same claim may resume, never select anew."""
    directory,destination=Path(directory),Path(destination)
    plan,selection=_load(directory/'plan.json'),_load(directory/'selection.json')
    _validate(plan)
    if (selection['plan_sha256']!=plan['sha256']
            or selection['selected'] not in plan['configurations']
            or selection['configuration']!=plan['configurations'][selection['selected']]
            or selection['configuration_sha256']!=plan['configuration_hashes'][selection['selected']]
            or selection['configuration_sha256']!=canonical_hash(selection['configuration'])):
        raise ValueError('selection does not match preregistration')
    reviews=json.loads((directory/'reviews.json').read_text(encoding='utf-8'))
    result=json.loads((directory/'comparison.json').read_text(encoding='utf-8'))
    if canonical_hash(reviews)!=selection['reviews_sha256'] or canonical_hash(result)!=selection['comparison_sha256']:
        raise ValueError('review/comparison evidence changed after selection')
    if _artifacts(directory/'evaluation')!=selection['development_artifact_sha256']:
        raise ValueError('development evidence changed after selection')
    load_contract('holdout',release_dir=release_dir,allow_holdout=True)
    development=json.loads((_plan_release(plan)/'manifest.json').read_text(encoding='utf-8'))['repositories']
    heldout=json.loads((Path(release_dir)/'manifest.json').read_text(encoding='utf-8'))['repositories']
    def identities(repositories,split):
        values=set()
        for name,metadata in repositories.items():
            if metadata['split']==split:
                values.add('name:'+name.casefold())
                for key in ('source','tree_sha256'):
                    if metadata.get(key):
                        values.add(key+':'+metadata[key].casefold().rstrip('/').removesuffix('.git'))
        return values
    if identities(development,'dev') & identities(heldout,'holdout'):
        raise ValueError('holdout release overlaps development repositories')
    claim=_seal({'selection_sha256':selection['sha256'],'configuration_sha256':selection['configuration_sha256'],
        'release_fingerprint':_release(release_dir),'release_dir':str(Path(release_dir).resolve()),
        'destination':str(destination.resolve())})
    path=directory/'holdout-claim.json'
    if path.exists():
        if _load(path)!=claim:
            raise ValueError('holdout already claimed; no new release/output or retuning')
    else:
        if destination.exists():
            raise FileExistsError('holdout destination must be fresh on first claim')
        _exclusive(path,claim)
    return claim


def run_holdout(directory, destination, *, release_dir=RELEASE_DIR, live=False, workers=1):
    directory=Path(directory)
    plan=_load(directory/'plan.json')
    selection=_load(directory/'selection.json')
    if not live or plan['synthetic']:
        raise ValueError('live=True and real evidence are required')
    claim=claim_holdout(directory,destination,release_dir=release_dir)
    from .evaluate import evaluate
    with experiment_lock(directory/'protocol-lock'):
        before=_live_budget(plan)
        try:
            with launch_scope('study-'+plan['sha256']):
                evaluate(Path(destination),Settings(**selection['configuration']['settings']),[selection['selected']],
                    runs=plan['runs'],task_set='contract-holdout',workers=workers,judge=False,
                    allow_holdout=True,release_dir=claim['release_dir'])
        finally:
            after=Ledger().status()
            # Status artifacts do not affect locked development evidence.
            with (directory/'holdout-budget.jsonl').open('a',encoding='utf-8') as stream:
                stream.write(json.dumps({'before':before,'after':after})+'\n')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('plan');p.add_argument('directory');p.add_argument('--question',required=True);p.add_argument('--budget-usd',required=True)
    p.add_argument('--release-dir',default=str(RELEASE_DIR));p.add_argument('--primary',default='agent_ranked')
    for command in ('compare','lock','run'):
        p=sub.add_parser(command);p.add_argument('directory')
        if command in ('compare','lock'):p.add_argument('--reviews')
        if command=='run':p.add_argument('--live',action='store_true')
    args=parser.parse_args()
    if args.command=='plan':result=preregister(args.directory,question=args.question,budget_usd=args.budget_usd,primary=args.primary,release_dir=args.release_dir)
    elif args.command=='run':result=run_development(args.directory,live=args.live)
    else:
        reviews=json.loads(Path(args.reviews).read_text(encoding='utf-8')) if args.reviews else None
        result=(compare if args.command=='compare' else lock_selection)(args.directory,reviews=reviews)
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
