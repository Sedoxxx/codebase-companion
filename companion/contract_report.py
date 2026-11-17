"""Offline holdout accounting and paired contract diagnostics; never dispatch models."""
import argparse
import json
import math
from pathlib import Path

from .evals.metrics import review_metrics
from .evals.statistics import paired_comparison
from .evaluation_contract import load_contract
from .optimization import _money
from .report import _read

QUALITY = ('actionable_success', 'semantic_claim_precision', 'recommendation_completeness',
           'decision_appropriate', 'critical_error', 'targeted_clarification',
           'checklist_coverage', 'citation_validity', 'grounded_citation_rate',
           'retrieval_recall', 'latency_s', 'all_attempt_cost_usd')


def summarize(out, *, release_dir=None, seed=26, resamples=10000):
    """First attempts measure quality. All attempts contribute recorded cost.

    Latest judgment of the first agent attempt wins, including failed/invalid
    judgment retries: an old passing judgment cannot conceal a failed latest one.
    Missing slots, grades, labels and timings remain unknown.
    """
    out = Path(out)
    config = json.loads((out/'config.json').read_text(encoding='utf-8'))
    split = config.get('task_set', '').removeprefix('contract-')
    if split not in {'dev','holdout'}:
        raise ValueError('contract experiment required')
    directory = Path(release_dir or config['contract_release_path'])
    tasks, _ = load_contract(split, allow_holdout=split=='holdout', release_dir=directory)
    manifest = json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
    if manifest['fingerprint'] != config.get('release_fingerprint'):
        raise ValueError('contract release fingerprint changed')
    by_id = {t['id']:t for t in tasks}
    if set(config['task_ids']) - by_id.keys():
        raise ValueError('unknown configured task')
    runs = _read(out/'runs.jsonl')
    judges = _read(out/'contract-judgments.jsonl')
    legacy = _read(out/'judgments.jsonl')
    first = {}
    for row in runs:
        key = row['system'], row['task_id'], row['run']
        first.setdefault(key, row)
    latest = {}
    for row in judges:
        latest[row['system'], row['task_id'], row['run'], row.get('attempt_id')] = row
    slots = []
    for system in config['systems']:
        for task_id in config['task_ids']:
            task = by_id[task_id]
            for repeat in range(1,config['runs']+1):
                row = first.get((system, task_id, repeat), {})
                grade = latest.get((system, task_id, repeat, row.get('attempt_id')), {})
                usable = bool(row) and not row.get('error')
                review = grade.get('review') if grade and not grade.get('error') and usable else None
                metrics = review_metrics(task, review)
                values = {k:metrics.get(k) for k in QUALITY}
                for k in ('citation_validity','grounded_citation_rate','retrieval_recall','latency_s'):
                    value = row.get(k)
                    values[k] = value if type(value) in (int,float) and math.isfinite(value) and value >= 0 else None
                values['checklist_coverage'] = grade.get('checklist_coverage') if review else None
                from decimal import Decimal
                cost_parts = [_money([r for r in records if (r['system'],r['task_id'],r['run']) == (system,task_id,repeat)], field)
                    for records,field in ((runs,'cost_usd'),(judges,'judge_cost_usd'),(legacy,'judge_cost_usd'))]
                values['all_attempt_cost_usd'] = float(sum(Decimal(p['total_usd']) for p in cost_parts)) if row and (grade or row.get('error')) and all(p['total_usd'] is not None for p in cost_parts) else None
                # Runtime failure is an observed unsuccessful investigation; missing grade is unknown.
                if row.get('error'):
                    values['actionable_success'] = False
                slots.append(dict(system=system, task_id=task_id, run=repeat,
                    expected_decision=task['expected_decision'], asked_user=row.get('asked_user'),
                    attempt_id=row.get('attempt_id'), agent_error=row.get('error'),
                    grade_error=grade.get('error'), reviewed=review is not None, values=values))
    comparisons = []
    # The conservative development selection stays agent; no holdout-based promotion.
    for metric in QUALITY:
        rows = [dict(config=s['system'],task_id=s['task_id'],repetition_id=str(s['run']),
            attempt_number=1,retry_of=None,value=s['values'][metric],metric=metric,
            cohort=config['fingerprint'],synthetic=False,provenance='deterministic' if metric in {'citation_validity','grounded_citation_rate','retrieval_recall','latency_s','all_attempt_cost_usd'} else 'llm_judge') for s in slots]
        for candidate in config['systems']:
            if candidate != 'agent' and 'agent' in config['systems']:
                comparisons.append(paired_comparison(rows,'agent',candidate,metric=metric,
                    cohort=config['fingerprint'],role='primary' if candidate=='agent_ranked' and metric=='actionable_success' else 'exploratory',seed=seed,resamples=resamples))
    systems = {}
    for system in config['systems']:
        selected = [s for s in slots if s['system']==system]
        means = {}
        for metric in QUALITY:
            values = [s['values'][metric] for s in selected]
            observed = [v for v in values if v is not None]
            means[metric] = dict(mean=sum(observed)/len(observed) if observed else None,
                observed=len(observed),unknown=len(values)-len(observed),
                complete_cohort_mean=sum(observed)/len(values) if len(observed)==len(values) and values else None)
        asks = [s for s in selected if s['asked_user'] is True]
        needed = [s for s in selected if s['expected_decision']=='clarify']
        def ratio(values):
            return sum(values)/len(values) if values and all(v is not None for v in values) else None
        targeted = lambda s: s['values']['targeted_clarification']
        precision = ratio([targeted(s) for s in asks])
        recall = ratio([False if s['asked_user'] is False else targeted(s) for s in needed])
        agent_cost = _money([r for r in runs if r['system']==system], 'cost_usd')
        contract_cost = _money([r for r in judges if r['system']==system], 'judge_cost_usd')
        legacy_cost = _money([r for r in legacy if r['system']==system], 'judge_cost_usd')
        from decimal import Decimal
        costs = (agent_cost, contract_cost, legacy_cost)
        known_subtotal = sum(Decimal(c['known_recorded_usd']) for c in costs)
        complete_cost = all(c['total_usd'] is not None for c in costs)
        success_values = [s['values']['actionable_success'] for s in selected]
        observed_outcomes = sum(type(v) is bool for v in success_values)
        correct = sum(v is True for v in success_values)
        complete_outcomes = observed_outcomes == len(selected) and bool(selected)
        cost_per_correct = dict(
            value_usd=str(known_subtotal / correct) if complete_cost and complete_outcomes and correct else None,
            numerator_known_recorded_usd=str(known_subtotal),
            numerator_total_usd=str(known_subtotal) if complete_cost and complete_outcomes else None,
            correct_first_attempts=correct, outcome_observed=observed_outcomes, slots=len(selected),
            cost_attempts=sum(c['attempts'] for c in costs),
            unknown_or_uncertain_cost_attempts=sum(c['unknown_or_uncertain_attempts'] for c in costs),
            undefined_reason=('incomplete_cost' if not complete_cost else 'incomplete_outcomes' if not complete_outcomes
                              else 'zero_successes' if not correct else None),
            definition='All recorded agent, contract judge and legacy judge attempt costs including failed attempts/retries, divided by correct first agent attempts; incomplete coverage or zero successes is undefined.')
        systems[system] = dict(slots=len(selected),reviewed=sum(s['reviewed'] for s in selected),
            means=means,clarification_precision=precision,clarification_recall=recall,
            asked_slots=len(asks),required_clarification_slots=len(needed),
            agent_cost=agent_cost,contract_judge_cost=contract_cost,legacy_judge_cost=legacy_cost,
            cost_per_correct_investigation=cost_per_correct)
    return dict(schema_version=1, experiment_fingerprint=config['fingerprint'],
        release_fingerprint=manifest['fingerprint'], systems=systems,comparisons=comparisons,slots=slots,
        decision='retain frozen development selection agent; no holdout retuning',
        method='first agent attempt per slot; latest linked contract judgment; task-cluster paired bootstrap',
        caveats=['LLM labels are not human agreement or ground truth.',
            'Cost includes all recorded retries/failures; missing and uncertain charges remain unknown.',
            'Reservation fields are attempt-time diagnostics; consult the shared ledger for current balances.',
            'Intervals condition on these tasks; six repositories do not establish broad repository generalization.',
            'One repetition cannot measure repeated-run reliability. Only ranked minus agent actionable success is primary.'])


def write_report(out):
    """Write separate artifacts without changing historical M2 report semantics."""
    out=Path(out)
    result=summarize(out)
    (out/'contract-summary.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    lines=['# Contract holdout diagnostics','',
        'Frozen development selection remains `agent`. Only ranked minus agent actionable success is primary.',
        'Labels are LLM reviews; missing grades remain unknown. No human agreement is claimed.','',
        '| System | Reviewed / slots | Actionable (known mean) | Unknown success | Agent recorded USD | Contract judge recorded USD | Cost per correct USD |',
        '|---|---:|---:|---:|---:|---:|---:|']
    for system,data in result['systems'].items():
        success=data['means']['actionable_success']
        mean='unknown' if success['mean'] is None else f"{success['mean']:.3f}"
        cost_per_correct = data['cost_per_correct_investigation']['value_usd'] or 'undefined'
        lines.append(f"| {system} | {data['reviewed']} / {data['slots']} | {mean} | {success['unknown']} | {data['agent_cost']['known_recorded_usd']} | {data['contract_judge_cost']['known_recorded_usd']} | {cost_per_correct} |")
    lines+=['','Known cost subtotals include every recorded failed attempt and retry; unknown charges are not free.',
        'Full per-metric coverage, clarification precision/recall, paired intervals and attempt-time cost uncertainty are in `contract-summary.json`.',
        'Current balances come only from the shared ledger.','']
    lines+=result['caveats']
    text='\n'.join(lines)+'\n'
    (out/'contract-summary.md').write_text(text,encoding='utf-8')
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--release-dir',type=Path)
    parser.add_argument('--seed',type=int,default=26)
    args=parser.parse_args()
    print(json.dumps(summarize(args.out,release_dir=args.release_dir,seed=args.seed),indent=2,allow_nan=False))


if __name__=='__main__':
    main()
