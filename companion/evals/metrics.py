"""Contract quality labels and metadata-only diagnostics; no agent or judge calls."""
import json
from collections import Counter
from decimal import Decimal

from companion.citations import Citation, fully_observed
from companion.metrics import compute_metrics
from companion.report import passed

from .adapter import adapt_native, finite_number as _finite
from .pricing import reconcile_attribution
from .schema import NativeEvent, Outcome

METRIC_VERSION = 'contract-v1.diagnostics-v1'
FAILURE_PRECEDENCE = ('api_error', 'timeout', 'budget_exhausted', 'loop', 'tool_error',
                      'invalid_citation', 'unsupported_claim', 'incomplete_recommendation',
                      'clarification_failure', 'unresolved', 'unknown')


def review_metrics(task, review=None):
    expected = task['expected_decision']
    steps = task['required_steps']
    if not isinstance(expected, str) or expected not in {'answer', 'clarify', 'abstain'} or not isinstance(steps, list):
        raise ValueError('task must follow the versioned evaluation contract')
    if review is not None and not isinstance(review, dict):
        raise ValueError('review must be an object')
    review = review or {}
    if review and (not isinstance(review.get('provenance'), str) or review['provenance'] not in {'human', 'llm_judge', 'synthetic'}):
        raise ValueError('review provenance is required')
    for key in ('decision_appropriate', 'targeted_clarification', 'critical_error',
                'actionable_success', 'clarification_reply_available'):
        if review.get(key) is not None and type(review[key]) is not bool:
            raise ValueError('review decisions must be boolean or unknown')
    claims = review.get('claim_support')
    labels = review.get('required_steps')
    if claims is not None and (not isinstance(claims, list) or any(not isinstance(x, str) or x not in {'supported', 'unsupported', 'unknown'} for x in claims)):
        raise ValueError('invalid claim support labels')
    if labels is not None and (not isinstance(labels, list) or len(labels) != len(steps)
                              or any(not isinstance(x, str) or x not in {'present', 'missing', 'unknown'} for x in labels)):
        raise ValueError('each required step needs one label')
    counts = Counter(claims or [])
    adjudicated = counts['supported'] + counts['unsupported']
    applicable = expected != 'clarify' or review.get('clarification_reply_available') is True
    recommendation = (labels.count('present') / len(labels) if labels and applicable and 'unknown' not in labels else None)
    success = review.get('actionable_success')
    if success is True and (review.get('critical_error') is not False or review.get('decision_appropriate') is not True
                           or claims is None or counts['unsupported'] or counts['unknown']
                           or steps and recommendation != 1):
        raise ValueError('positive success conflicts with incomplete or negative review evidence')
    return {'provenance': review.get('provenance'), 'semantic_claim_precision': counts['supported'] / adjudicated if adjudicated else None,
            'claims_total': len(claims) if claims is not None else None,
            'claims_unknown': counts['unknown'] if claims is not None else None,
            'claims_unsupported': counts['unsupported'] if claims is not None else None,
            'claim_review_coverage': adjudicated / len(claims) if claims else None,
            'recommendation_completeness': recommendation, 'required_steps': len(steps),
            'steps_missing': labels.count('missing') if labels is not None and applicable else None,
            'steps_unknown': labels.count('unknown') if labels is not None and applicable else None,
            'decision_appropriate': review.get('decision_appropriate'),
            'targeted_clarification': review.get('targeted_clarification'),
            'critical_error': review.get('critical_error'), 'actionable_success': success}


def _union_seconds(intervals):
    end, total = None, 0.0
    for start, stop in sorted(intervals):
        total += max(0, stop - max(start, end if end is not None else start))
        end = max(stop, end if end is not None else stop)
    return total


def timing_metrics(events):
    starts = [event.ts for event in events if event.event == 'run_start' and event.ts is not None]
    ends = [event.ts for event in events if event.event == 'run_end' and event.ts is not None]
    wall = (min(starts), max(ends)) if starts and ends and max(ends) >= min(starts) else None
    intervals, clipped = [], 0
    for event in events:
        data = event.metadata.get('diagnostics', {})
        kind = {'model_call': 'model', 'tool_call': 'tool', 'tool_result': 'tool'}.get(event.event)
        if event.event == 'controller':
            kind = {'user_wait': 'user', 'idle_interval': 'idle'}.get(data.get('action'))
        if kind is None:
            continue
        start, end = data.get('started_at'), data.get('ended_at')
        duration = data.get('duration_s', event.metadata.get('latency_s') if kind == 'model' else None)
        if _finite(duration) and duration >= 0:
            if _finite(start) and not _finite(end):
                end = start + duration
            elif _finite(end) and not _finite(start):
                start = end - duration
            elif not (_finite(start) or _finite(end)) and event.ts is not None and event.event != 'controller':
                start, end = (event.ts, event.ts + duration) if event.event == 'tool_call' else (event.ts - duration, event.ts)
        if not (_finite(start) and _finite(end)) or end < start:
            continue
        if wall:
            bounded = max(start, wall[0]), min(end, wall[1])
            clipped += bounded != (start, end)
            start, end = bounded
        if end >= start:
            intervals.append({'event_id': event.event_id, 'kind': kind, 'start': start, 'end': end})
    phases = {kind: [(row['start'], row['end']) for row in intervals if row['kind'] == kind]
              for kind in ('model', 'tool', 'user', 'idle')}
    busy = phases['model'] + phases['tool'] + phases['user']
    all_intervals = busy + phases['idle']
    observed = _union_seconds(busy)
    return {'wall_s': wall[1] - wall[0] if wall else None,
            'model_s': _union_seconds(phases['model']) if phases['model'] else None,
            'tool_s': _union_seconds(phases['tool']) if phases['tool'] else None,
            'user_s': _union_seconds(phases['user']) if phases['user'] else None,
            'model_tool_overlap_s': (_union_seconds(phases['model']) + _union_seconds(phases['tool'])
                                     - _union_seconds(phases['model'] + phases['tool'])) if phases['model'] and phases['tool'] else None,
            'observed_busy_union_s': observed if busy else None,
            'idle_exclusive_s': max(0.0, _union_seconds(all_intervals) - observed) if phases['idle'] else None,
            'unknown_wall_s': max(0.0, wall[1] - wall[0] - _union_seconds(all_intervals)) if wall else None,
            'clipped_intervals': clipped, 'intervals': intervals}


def trace_diagnostics(events, *, estimated_tool_costs=None, repeat_reviews=None, requests_complete=None):
    if requests_complete is not None and type(requests_complete) is not bool:
        raise ValueError('request completeness must be explicitly boolean or unknown')
    normalized = [event if isinstance(event, NativeEvent) else adapt_native(event) for event in events]
    unique = {}
    for event in normalized:
        if event.event_id in unique and unique[event.event_id] != event:
            raise ValueError('conflicting trace event identity')
        unique[event.event_id] = event
    events = sorted(unique.values(), key=lambda event: event.seq)
    if len({event.attempt_id for event in events}) > 1:
        raise ValueError('diagnostics require one attempt')
    complete = bool(events and events[0].event == 'run_start' and events[-1].event == 'run_end'
                    and any(event.event == 'final' for event in events)
                    and [event.seq for event in events] == list(range(1, len(events) + 1)))
    calls, repeats, sequence, loops, seen = [], [], [], [], set()
    errors, rereads, ranges = Counter(), [], []
    error_count, errors_without_kind = 0, 0
    context, model_inputs = [], []
    for event in events:
        metadata, detail = event.metadata, event.metadata.get('diagnostics', {})
        if event.event == 'tool_call':
            key = (metadata.get('tool'), metadata.get('argument_hash')) if metadata.get('argument_hash') else None
            if (key is not None and key in seen) or detail.get('repeated') is True:
                repeats.append(event.event_id)
            if key is not None:
                seen.add(key)
            calls.append(event.event_id)
            sequence.append(key)
            for period in range(1, 7):
                length = max(6, 2 * period)
                tail = sequence[-length:]
                if len(tail) == length and all(item is not None for item in tail) and all(tail[i] == tail[i % period] for i in range(length)):
                    loops.append({'end_seq': event.seq, 'period': period, 'calls': length})
                    break
        if event.event == 'tool_result':
            if metadata.get('ok') is False:
                error_count += 1
                if metadata.get('tool') is not None and metadata.get('error_kind') is not None:
                    errors[(metadata['tool'], metadata['error_kind'])] += 1
                else:
                    errors_without_kind += 1
            hashes = metadata.get('evidence_path_hashes', [])
            evidence = metadata.get('evidence', [])
            duplicate, additions = False, []
            for index, span in enumerate(evidence):
                path = hashes[index] if index < len(hashes) else None
                start, end = span.get('start_line', span.get('start')), span.get('end_line', span.get('end'))
                if path is None or type(start) is not int or type(end) is not int or not 1 <= start <= end:
                    continue
                duplicate |= fully_observed(Citation(path, start, end), ranges)
                additions.append((path, start, end))
            ranges.extend(additions)
            if duplicate:
                rereads.append(event.event_id)
        if event.event == 'model_call':
            tokens = (metadata.get('usage') or {}).get('input_tokens')
            model_inputs.append(tokens if type(tokens) is int and tokens >= 0 else None)
        if detail.get('action') in {'context_overflow', 'context_compacted', 'context_reused', 'memory_updated'} or 'context_tokens' in detail:
            context.append({'event_id': event.event_id, **detail})
    repeat_reviews = repeat_reviews or {}
    if set(repeat_reviews) - set(repeats) or any(not isinstance(value, str) or value not in {'justified', 'unjustified', 'unknown'} for value in repeat_reviews.values()):
        raise ValueError('repeat review must label observed repeat candidates')
    attribution = reconcile_attribution(None, model=None, prompt=None, tools=estimated_tool_costs)
    if estimated_tool_costs is not None and set(estimated_tool_costs) - set(calls):
        raise ValueError('tool estimates require observed call identities')
    candidates = [event_id for event_id in repeats if repeat_reviews.get(event_id) != 'justified']
    estimate = (sum((estimated_tool_costs[event_id] for event_id in candidates), Decimal(0))
                if complete and estimated_tool_costs is not None and all(event_id in estimated_tool_costs for event_id in candidates) else None)
    context_complete = complete and any(event.metadata.get('diagnostics', {}).get('context_events_complete') is True for event in events)
    compactions = sum(row.get('action') == 'context_compacted' for row in context)
    unknown_requests = any(event.metadata.get('accounting_action') == 'budget_uncertain'
                           or event.metadata.get('diagnostics', {}).get('action') in {'api_retry', 'api_error_stop'}
                           or event.metadata.get('diagnostics', {}).get('usage_complete') is False for event in events)
    observed_input = sum(model_inputs) if model_inputs and all(value is not None for value in model_inputs) else None
    return {'trace_complete': complete, 'events': len(events), 'observed_tool_calls': len(calls),
            'repeat_call_candidates': repeats, 'reread_result_candidates': rereads,
            'justified_repeats': sum(value == 'justified' for value in repeat_reviews.values()),
            'repeated_error_results': sum(max(0, count - 1) for count in errors.values()),
            'observed_tool_errors': error_count, 'errors_without_kind': errors_without_kind, 'loop_candidates': loops,
            'request_input_tokens': model_inputs,
            'observed_cumulative_input_tokens': observed_input,
            'cumulative_billed_input_tokens': observed_input if requests_complete is True and complete and not unknown_requests else None,
            'requests_complete_asserted': requests_complete,
            'input_scope': 'completed model_call events; absent or failed request usage is unknown',
            'context_events': context,
            'compaction_events': compactions if compactions or context_complete else None,
            'repeated_context_tokens': None, 'context_attribution': 'not instrumented at message/chunk lifecycle level',
            'candidate_avoidable_spend_usd': estimate, 'tool_attribution': attribution['tool_attribution'],
            'spend_scope': 'estimated repeated tool calls only; repetition is not proof of waste; model/prompt/context residual unknown',
            'timing': timing_metrics(events)}


def _clarification(task, diagnostics, review, asked):
    required = task['expected_decision'] == 'clarify'
    observed = True if asked else False if diagnostics['trace_complete'] else None
    correct = None
    if observed is False:
        correct = False
    elif observed is True:
        verdicts = review['decision_appropriate'], review['targeted_clarification']
        if False in verdicts:
            correct = False
        elif all(value is True for value in verdicts):
            correct = True
    return {'required': required, 'asked': observed, 'correct': correct,
            'unexpected_question': observed is True and not required}


def clarification_summary(rows):
    values = [row['clarification'] for row in rows]
    asked = [row for row in values if row['asked'] is True]
    required = [row for row in values if row['required']]
    def score(selected):
        return sum(row['correct'] is True for row in selected) / len(selected) if selected and all(row['correct'] is not None for row in selected) else None
    complete = all(row['diagnostics']['trace_complete'] for row in rows)
    return {'precision': score(asked) if complete else None, 'recall': score(required), 'collection_complete': complete, 'asked': len(asked),
            'required': len(required), 'unreviewed_questions': sum(row['correct'] is None for row in asked),
            'unscored_required': sum(row['correct'] is None for row in required),
            'unexpected_questions': sum(row['unexpected_question'] for row in values)}


def _failure_labels(events, diagnostics, deterministic, reviewed, clarification, legacy=None):
    labels = {}
    terminal = set()
    stop_map = {'api_error': 'api_error', 'wall_time': 'timeout', 'tool_budget': 'budget_exhausted',
                'model_budget': 'budget_exhausted', 'context_budget': 'budget_exhausted',
                'model_call_budget': 'budget_exhausted', 'model_call_budget_hard': 'budget_exhausted',
                'tool_call_budget': 'budget_exhausted', 'repo_text_budget': 'budget_exhausted',
                'no_progress': 'loop', 'tool_error': 'tool_error'}
    finals = [event.metadata.get('status') for event in events if event.event == 'final']
    final_status = finals[-1] if finals else None
    terminal_reasons = {event.metadata.get('stop_reason') for event in events if event.event in {'final', 'run_end'}}
    for event in events:
        metadata, detail = event.metadata, event.metadata.get('diagnostics', {})
        action = detail.get('action')
        if action == 'api_retry' or action == 'api_error_stop' and 'api_error' in terminal_reasons:
            labels['api_error'] = 'observed'
            if action == 'api_error_stop':
                terminal.add('api_error')
        if metadata.get('ok') is False:
            labels['tool_error'] = 'observed'
        reason = metadata.get('stop_reason')
        cause = reason.removeprefix('forced_finish:') if isinstance(reason, str) else None
        if event.event in {'final', 'run_end'} and cause in stop_map:
            label = stop_map[cause]
            labels[label] = 'observed'
            if not reason.startswith('forced_finish:') or final_status in {'partial', 'needs_clarification'}:
                terminal.add(label)
    if deterministic.get('n_citations', 0) and deterministic.get('citation_validity') != 1:
        labels['invalid_citation'] = 'deterministic'
        terminal.add('invalid_citation')
    if reviewed.get('claims_unsupported'):
        labels['unsupported_claim'] = reviewed['provenance']
        terminal.add('unsupported_claim')
    if reviewed.get('steps_missing'):
        labels['incomplete_recommendation'] = reviewed['provenance']
        terminal.add('incomplete_recommendation')
    if (clarification['required'] and clarification['correct'] is False) or (clarification['asked'] is True and reviewed['decision_appropriate'] is False):
        labels['clarification_failure'] = reviewed['provenance'] if clarification['asked'] else 'observed_contract'
        terminal.add('clarification_failure')
    if legacy and type(legacy.get('claims_unsupported')) is int and legacy['claims_unsupported'] > 0 and 'unsupported_claim' not in labels:
        labels['unsupported_claim'] = 'llm_judged_legacy'
        terminal.add('unsupported_claim')
    if reviewed['critical_error'] is True or (legacy or {}).get('critical_error') is True:
        labels['unresolved'] = reviewed['provenance'] or 'llm_judged_legacy'
        terminal.add('unresolved')
    if reviewed['actionable_success'] is True and not terminal:
        primary = None
    else:
        partial = any(event.event == 'final' and event.metadata.get('status') in {'partial', 'needs_clarification'} for event in events)
        primary = next((label for label in FAILURE_PRECEDENCE if label in terminal),
                       'unresolved' if diagnostics['trace_complete'] and (partial or reviewed['actionable_success'] is False) else 'unknown')
    basis = labels.get(primary)
    if basis is None and primary == 'unknown':
        basis = 'ungraded'
    elif basis is None and primary == 'unresolved':
        basis = reviewed['provenance'] if reviewed['actionable_success'] is False else 'observed'
    return {'primary': primary, 'primary_provenance': basis, 'review_conflict': reviewed['actionable_success'] is True and bool(terminal), 'labels': [{'label': label, 'provenance': labels[label], 'terminal': label in terminal}
                                          for label in FAILURE_PRECEDENCE if label in labels]}


def _legacy_quality(judgment):
    if judgment is None:
        return None
    if not isinstance(judgment, dict):
        raise ValueError('legacy judgment must be an object')
    values = {}
    for key in ('coverage', 'grounded_claim_precision'):
        value = judgment.get(key)
        values[key] = value if _finite(value) and 0 <= value <= 1 else None
    for key in ('claims_total', 'claims_unsupported'):
        value = judgment.get(key)
        values[key] = value if type(value) is int and value >= 0 else None
    value = judgment.get('recommendation')
    values['recommendation'] = value if type(value) is int and value in (0, 1, 2) else None
    value = judgment.get('critical_error')
    values['critical_error'] = value if type(value) is bool else None
    invalid = (values['claims_total'] is not None and values['claims_unsupported'] is not None
               and values['claims_unsupported'] > values['claims_total'])
    if judgment.get('error') or invalid:
        return {**dict.fromkeys(values), 'error': True}
    return {**values, 'error': False}


def quality_metrics(task, result, events, snapshot, *, review=None, legacy_judgment=None, **diagnostic_options):
    deterministic = compute_metrics(task, result, events, snapshot)
    deterministic['fully_observed_citations'] = deterministic['grounded_citation_rate']
    legacy = _legacy_quality(legacy_judgment)
    reviewed = review_metrics(task, review)
    native = [adapt_native(event) for event in events]
    diagnostics = trace_diagnostics(native, **diagnostic_options)
    clarification = _clarification(task, diagnostics, reviewed, deterministic['asked_user'])
    known_legacy = legacy is not None and not legacy['error'] and legacy['coverage'] is not None and legacy['critical_error'] is not None
    legacy_pass = None
    if result.get('error'):
        legacy_pass = False
    elif known_legacy:
        legacy_pass = passed({**deterministic, **legacy})
    return {'metric_version': METRIC_VERSION, 'deterministic': deterministic, 'review': reviewed,
            'clarification': clarification, 'legacy_m2_pass': legacy_pass, 'legacy_judge': legacy, 'diagnostics': diagnostics,
            'failures': _failure_labels(native, diagnostics, deterministic, reviewed, clarification, legacy)}


def stored_judgment_outcome(connection, attempt_id):
    latest = connection.execute('SELECT id, status, metadata FROM latest_judgment WHERE attempt_id=?', [attempt_id]).fetchone()
    stored, legacy = None, None
    if latest:
        if latest[1] == 'graded':
            legacy = _legacy_quality(json.loads(latest[2]) if isinstance(latest[2], str) else latest[2])
            outcome = connection.execute('SELECT to_json(outcome) FROM outcome WHERE id=?', [latest[0]]).fetchone()
            stored = Outcome.model_validate_json(outcome[0]).model_dump() if outcome else None
    else:
        outcomes = connection.execute('SELECT to_json(outcome) FROM outcome WHERE attempt_id=?', [attempt_id]).fetchall()
        stored = Outcome.model_validate_json(outcomes[0][0]).model_dump() if len(outcomes) == 1 else None
    return stored, legacy


def warehouse_metrics(connection, attempt_id, *, task, review=None, **diagnostic_options):
    rows = connection.execute('SELECT to_json(native_event) FROM native_event WHERE attempt_id=? ORDER BY seq', [attempt_id]).fetchall()
    events = [NativeEvent.model_validate_json(row[0]) for row in rows]
    diagnostics = trace_diagnostics(events, **diagnostic_options)
    reviewed = review_metrics(task, review)
    clarification = _clarification(task, diagnostics, reviewed, any(event.event == 'tool_call' and event.metadata.get('tool') == 'ask_user' for event in events))
    stored, legacy = stored_judgment_outcome(connection, attempt_id)
    deterministic = {'citation_validity': stored.get('citation_validity') if stored else None,
                     'fully_observed_citations': stored.get('fully_observed_citations') if stored else None}
    return {'metric_version': METRIC_VERSION, 'review': reviewed, 'clarification': clarification,
            'stored_outcome': stored, 'legacy_judge': legacy, 'diagnostics': diagnostics,
            'legacy_m2_pass': stored.get('legacy_success') if stored else None,
            'citations_recomputed': False, 'deterministic': deterministic,
            'failures': _failure_labels(events, diagnostics, deterministic, reviewed, clarification, legacy)}
