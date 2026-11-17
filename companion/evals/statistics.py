"""Paired task-cluster statistics and explicitly sourced rubric calibration."""
import csv
import random
from collections import Counter, defaultdict
from pathlib import Path

from companion.report import pass_estimators
from companion.privacy import DEFAULT_POLICY
from .adapter import canonical_argument_hash, finite_number

_CALIBRATION_LABELS = {
    'coverage': {'true', 'false', 'unknown'},
    'decision_appropriate': {'true', 'false', 'unknown'},
    'targeted_clarification': {'true', 'false', 'unknown'},
    'critical_error': {'true', 'false', 'unknown'},
    'actionable_success': {'true', 'false', 'unknown'},
    'claim_support': {'supported', 'unsupported', 'unknown'},
    'required_steps': {'present', 'missing', 'unknown'},
    'legacy_recommendation': {'0', '1', '2', 'unknown'},
}
_OUTCOME_SOURCES = {'human', 'llm_judge', 'synthetic', 'synthetic_planted', 'deterministic', 'legacy'}


def _independent(rows):
    slots, retries, unknown_identity = {}, 0, 0
    for row in rows:
        number, parent = row.get('attempt_number'), row.get('retry_of')
        if parent is not None or type(number) is int and number > 1:
            retries += 1
            continue
        if (number != 1 or type(number) is not int or any(not isinstance(row.get(k), str) or not row[k]
                for k in ('task_id', 'repetition_id', 'config'))):
            unknown_identity += 1
            continue
        key = (row['config'], row['task_id'], row['repetition_id'])
        if key in slots:
            raise ValueError('duplicate independent configuration/task/repetition')
        slots[key] = row.get('value')
    return slots, retries, unknown_identity


def paired_comparison(rows, baseline, candidate, *, metric, cohort, role, seed=26, resamples=10000):
    """Task-weighted paired delta and percentile interval; retries are not repeats."""
    if (any(not isinstance(value, str) or not value for value in (baseline, candidate, metric, cohort))
            or baseline == candidate):
        raise ValueError('distinct configurations, metric and cohort must be declared')
    if not isinstance(role, str) or role not in {'primary', 'exploratory'}:
        raise ValueError('comparison role must be primary or exploratory')
    if type(resamples) is not int or resamples < 1 or type(seed) is not int:
        raise ValueError('resamples and integer seed must be valid')
    rows = list(rows)
    if any(row.get('cohort') != cohort or row.get('metric') != metric for row in rows):
        raise ValueError('rows must belong to the declared cohort and metric')
    selected_rows = [row for row in rows if row.get('config') in (baseline, candidate, None)]
    if any(row.get('synthetic') is not None and type(row['synthetic']) is not bool for row in selected_rows):
        raise ValueError('synthetic flag must be boolean or unknown')
    flags = {row.get('synthetic') for row in selected_rows}
    if True in flags and False in flags:
        raise ValueError('real and synthetic attempts must be compared separately')
    if any(row.get('provenance') is not None and not isinstance(row['provenance'], str) for row in selected_rows):
        raise ValueError('invalid outcome provenance')
    sources = {row.get('provenance') for row in selected_rows if row.get('value') is not None}
    if any(source is not None and source not in _OUTCOME_SOURCES for source in sources):
        raise ValueError('unsupported outcome provenance')
    if len(sources - {None}) > 1:
        raise ValueError('outcome provenance must not be mixed')
    slots, retries, unknown_identity = _independent(selected_rows)
    selected = {(task, rep) for config, task, rep in slots if config in (baseline, candidate)}
    pairs, unknown = defaultdict(list), 0
    for task, rep in sorted(selected):
        a = slots.get((baseline, task, rep))
        b = slots.get((candidate, task, rep))
        if a is None or b is None:
            unknown += 1
            continue
        if any(type(v) is not bool and not finite_number(v) for v in (a, b)):
            raise ValueError('paired metric values must be finite numeric or unknown')
        difference = float(b) - float(a)
        if not finite_number(difference):
            raise ValueError('paired difference exceeds finite numeric range')
        pairs[task].append(difference)
    task_deltas = [sum(value / len(pairs[t]) for value in pairs[t]) for t in sorted(pairs)]
    n = len(task_deltas)
    delta = sum(value / n for value in task_deltas) if n else None
    interval = None
    if n >= 5:
        rng = random.Random(seed)
        samples = sorted(sum(rng.choice(task_deltas) / n for _ in range(n)) for _ in range(resamples))
        interval = [samples[int((resamples - 1) * .025)], samples[int((resamples - 1) * .975)]]
    return {'cohort': DEFAULT_POLICY.sanitize_text(cohort), 'metric': DEFAULT_POLICY.sanitize_text(metric),
            'baseline': DEFAULT_POLICY.sanitize_text(baseline), 'candidate': DEFAULT_POLICY.sanitize_text(candidate),
            'difference': delta, 'interval_95_percentile': interval, 'task_count': n,
            'paired_repetitions': sum(map(len, pairs.values())), 'incomplete_slots': unknown,
            'baseline_tasks': len({task for config, task, _ in slots if config == baseline}),
            'candidate_tasks': len({task for config, task, _ in slots if config == candidate}),
            'baseline_slots': sum(config == baseline for config, _, _ in slots),
            'candidate_slots': sum(config == candidate for config, _, _ in slots),
            'excluded_retries': retries, 'unknown_identity': unknown_identity,
            'seed': seed, 'resamples': resamples, 'small_stratum': n < 5,
            'per_task_difference': [{'task_id_hash': canonical_argument_hash(t),
                                     'difference': sum(x / len(v) for x in v)}
                                    for t, v in sorted(pairs.items())],
            'method': 'task-cluster paired percentile bootstrap; equal task weight',
            'synthetic': next(iter(flags)) if len(flags) == 1 else None,
            'outcome_provenance': next(iter(sources)) if len(sources) == 1 else None,
            'role': role, 'multiplicity': 'one preregistered primary comparison; all others exploratory'}


def repeated_success(rows, config, k, *, expected_repetitions=None):
    """Estimate pass@k and pass^k from independent, fully scored repetitions."""
    if not isinstance(config, str) or not config:
        raise ValueError('configuration is required')
    if type(k) is not int or k < 1:
        raise ValueError('k must be a positive integer')
    if expected_repetitions is not None and (type(expected_repetitions) is not int or expected_repetitions < 1):
        raise ValueError('expected repetitions must be a positive integer or unknown')
    slots, retries, unknown_identity = _independent(row for row in rows if row.get('config') in (config, None))
    tasks = defaultdict(list)
    for (name, task, _), value in slots.items():
        if name == config:
            tasks[task].append(value)
    estimates, unscored, insufficient = [], 0, 0
    for values in tasks.values():
        if expected_repetitions is None or len(values) != expected_repetitions or any(v is None for v in values):
            unscored += 1
        elif any(type(v) is not bool for v in values):
            raise ValueError('success labels must be boolean or unknown')
        elif len(values) < k:
            insufficient += 1
        else:
            estimates.append(pass_estimators(len(values), sum(values), k))
    return {'config': DEFAULT_POLICY.sanitize_text(config), 'k': k, 'eligible_tasks': len(estimates), 'unscored_tasks': unscored,
            'insufficient_repeats_tasks': insufficient, 'excluded_retries': retries,
            'unknown_identity': unknown_identity,
            'expected_repetitions': expected_repetitions,
            'pass_at_k': sum(x[0] for x in estimates) / len(estimates) if estimates else None,
            'pass_all_k': sum(x[1] for x in estimates) / len(estimates) if estimates else None,
            'assumption': 'independent exchangeable repeats; random subset without replacement'}


def calibration(human_csv, judged, *, source):
    """Compare explicitly sourced CSV labels with judge labels, by dimension."""
    if not isinstance(source, str) or source not in {'human', 'synthetic'}:
        raise ValueError('label source must be human or synthetic')
    if human_csv is None:
        return {'source': source, 'dimensions': {}, 'status': 'no_labels', 'human_agreement_observed': False}
    with Path(human_csv).open(newline='', encoding='utf-8') as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ['attempt_id', 'dimension', 'item_id', 'label', 'provenance']:
            raise ValueError('CSV columns must be attempt_id,dimension,item_id,label,provenance')
        labels = {}
        for row in reader:
            key = row['attempt_id'], row['dimension'], row['item_id']
            if (not all(key[:2]) or key[2] is None or key in labels or None in row or row['provenance'] != source
                    or row['label'] not in _CALIBRATION_LABELS.get(row['dimension'], set())):
                raise ValueError('invalid or duplicate CSV label')
            labels[key] = row['label']
    judge = {}
    for row in judged:
        key = row.get('attempt_id'), row.get('dimension'), row.get('item_id')
        if (set(row) != {'attempt_id', 'dimension', 'item_id', 'label'}
                or any(not isinstance(value, str) or not value for value in (*key[:2], row.get('label')))
                or not isinstance(key[2], str)
                or key in judge or row['label'] not in _CALIBRATION_LABELS.get(row['dimension'], set())):
            raise ValueError('invalid or duplicate judge label')
        judge[key] = row['label']
    dimensions = {}
    for dimension in sorted({key[1] for key in labels} | {key[1] for key in judge}):
        keys = sorted(key for key in labels.keys() & judge.keys()
                      if key[1] == dimension and labels[key] != 'unknown' and judge[key] != 'unknown')
        left, right = Counter(labels[k] for k in keys), Counter(judge[k] for k in keys)
        n = len(keys)
        observed = sum(labels[k] == judge[k] for k in keys) / n if n else None
        expected = sum(left[v] * right[v] for v in left.keys() | right.keys()) / n**2 if n else None
        kappa = ((observed - expected) / (1 - expected)) if n >= 2 and expected != 1 else None
        dimensions[dimension] = {'paired': n, 'agreement': observed, 'kappa': kappa, 'small_sample': n < 30,
            'human_or_fixture_labels': sum(key[1] == dimension for key in labels),
            'judge_labels': sum(key[1] == dimension for key in judge),
            'reference_prevalence': dict(left), 'judge_prevalence': dict(right)}
    return {'source': source, 'dimensions': dimensions, 'status': 'labels_compared',
            'human_agreement_observed': source == 'human' and any(d['paired'] for d in dimensions.values())}


def outcome_rows(attempts, outcomes, *, metric, cohort, config_source):
    """Adapt existing typed attempt/outcome records without choosing a retry."""
    fields = {'task_success', 'legacy_success', 'recommendation_completeness',
              'semantic_claim_support', 'checklist_coverage', 'citation_validity', 'fully_observed_citations'}
    if (not isinstance(metric, str) or metric not in fields or not isinstance(cohort, str) or not cohort
            or not isinstance(config_source, str) or config_source not in {'experiment', 'native_system'}):
        raise ValueError('known outcome metric, cohort and configuration source are required')
    by_attempt = {}
    for outcome in outcomes:
        if outcome.attempt_id in by_attempt:
            raise ValueError('multiple outcomes for an attempt require explicit selection')
        by_attempt[outcome.attempt_id] = outcome
    rows = []
    for attempt in attempts:
        config, repetition = attempt.experiment_id, attempt.repetition_id
        if config_source == 'native_system':
            if attempt.experiment_id != cohort:
                raise ValueError('native attempts must belong to the declared experiment')
            config, separator, repetition = (repetition or '').partition(':')
            if not separator:
                config, repetition = None, None
        outcome = by_attempt.get(attempt.id)
        if outcome is not None and attempt.synthetic != outcome.synthetic:
            raise ValueError('attempt and outcome synthetic flags disagree')
        rows.append({'config': config, 'task_id': attempt.task_id,
                     'repetition_id': repetition, 'attempt_number': attempt.attempt_number,
                     'retry_of': attempt.retry_of, 'value': getattr(outcome, metric) if outcome else None,
                     'metric': metric, 'cohort': cohort, 'synthetic': attempt.synthetic,
                     'provenance': outcome.provenance if outcome and outcome.provenance in _OUTCOME_SOURCES else None})
    if len({row['synthetic'] for row in rows}) > 1:
        raise ValueError('real and synthetic attempts must be compared separately')
    return rows


def warehouse_rows(connection, experiment_ids, *, metric, cohort, config_source, synthetic=False):
    """Read attempts with the same latest-judgment semantics as warehouse metrics."""
    from .metrics import stored_judgment_outcome
    from .schema import Attempt, Outcome

    if (not isinstance(experiment_ids, (list, tuple)) or not experiment_ids
            or any(not isinstance(value, str) or not value for value in experiment_ids) or type(synthetic) is not bool):
        raise ValueError('experiment IDs are required')
    marks = ','.join('?' for _ in experiment_ids)
    records = connection.execute(f'SELECT to_json(attempt) FROM attempt WHERE experiment_id IN ({marks}) AND synthetic = ?',
                                 [*experiment_ids, synthetic]).fetchall()
    attempts = [Attempt.model_validate_json(record[0]) for record in records]
    outcomes = []
    for attempt in attempts:
        stored, _ = stored_judgment_outcome(connection, attempt.id)
        if stored is not None:
            outcomes.append(Outcome.model_validate(stored))
    return outcome_rows(attempts, outcomes, metric=metric, cohort=cohort, config_source=config_source)


def main():
    import argparse
    import json
    from .schema import Attempt, Outcome

    parser = argparse.ArgumentParser(description='Offline paired comparison of typed JSONL records')
    parser.add_argument('--attempts')
    parser.add_argument('--outcomes')
    parser.add_argument('--warehouse')
    parser.add_argument('--baseline', required=True)
    parser.add_argument('--candidate', required=True)
    parser.add_argument('--metric', required=True)
    parser.add_argument('--cohort', required=True)
    parser.add_argument('--config-source', choices=['experiment', 'native_system'], required=True)
    parser.add_argument('--synthetic', action='store_true', help='select synthetic instead of real attempts')
    parser.add_argument('--role', choices=['primary', 'exploratory'], required=True)
    parser.add_argument('--seed', type=int, default=26)
    parser.add_argument('--k', type=int, default=3)
    parser.add_argument('--expected-repeats', type=int)
    parser.add_argument('--human-csv')
    parser.add_argument('--judge-csv')
    parser.add_argument('--label-source', choices=['human', 'synthetic'])
    args = parser.parse_args()
    if args.warehouse:
        if args.attempts or args.outcomes:
            parser.error('choose warehouse or both JSONL files')
        import duckdb
        experiments = [args.cohort] if args.config_source == 'native_system' else [args.baseline, args.candidate]
        with duckdb.connect(args.warehouse, read_only=True) as connection:
            rows = warehouse_rows(connection, experiments, metric=args.metric, cohort=args.cohort,
                                  config_source=args.config_source, synthetic=args.synthetic)
    else:
        if not args.attempts or not args.outcomes:
            parser.error('provide warehouse or both JSONL files')
        attempts = [Attempt.model_validate_json(line) for line in Path(args.attempts).read_text(encoding='utf-8').splitlines() if line.strip()]
        outcomes = [Outcome.model_validate_json(line) for line in Path(args.outcomes).read_text(encoding='utf-8').splitlines() if line.strip()]
        attempts = [a for a in attempts if a.synthetic == args.synthetic]
        outcomes = [o for o in outcomes if o.synthetic == args.synthetic]
        rows = outcome_rows(attempts, outcomes, metric=args.metric, cohort=args.cohort, config_source=args.config_source)
    report = paired_comparison(rows, args.baseline, args.candidate, metric=args.metric,
                               cohort=args.cohort, role=args.role, seed=args.seed)
    if args.metric in {'task_success', 'legacy_success'}:
        report['reliability'] = {name: repeated_success(rows, name, args.k, expected_repetitions=args.expected_repeats)
                                 for name in (args.baseline, args.candidate)}
    if bool(args.human_csv) != bool(args.judge_csv) or bool(args.human_csv) != bool(args.label_source):
        parser.error('human-csv, judge-csv and label-source must be supplied together')
    if args.human_csv:
        with Path(args.judge_csv).open(newline='', encoding='utf-8') as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames != ['attempt_id', 'dimension', 'item_id', 'label']:
                raise ValueError('judge CSV columns must be attempt_id,dimension,item_id,label')
            report['calibration'] = calibration(args.human_csv, list(reader), source=args.label_source)
    else:
        report['calibration'] = calibration(None, [], source='human')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
