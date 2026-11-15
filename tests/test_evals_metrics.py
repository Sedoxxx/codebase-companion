import json
from decimal import Decimal

import pytest

pytest.importorskip('pydantic')

from companion.evals.adapter import adapt_native
from companion.evals.metrics import clarification_summary, quality_metrics, review_metrics, trace_diagnostics, warehouse_metrics
from companion.tools import Snapshot


def events(rows):
    return [dict(row, run_id='attempt', seq=index, ts=float(row.get('ts', index)))
            for index, row in enumerate(rows, 1)]


def investigation(tmp_path, *, required='answer'):
    source = Snapshot('fixture', tmp_path, 'frozen', 'synthetic',
                      _lines={'code.py': ['one', 'two', 'three', 'four']}, _files=('code.py',))
    task = {'id': 'fixture', 'category': 'change', 'expected_decision': required,
            'required_steps': ['wire the caller'],
            'checklist': [{'id': 'a', 'primary': True, 'span': ['code.py', 1, 4]}]}
    totals = dict(model_calls=1, tool_calls=1, steps=1, input_tokens=10, cached_tokens=0,
                  output_tokens=2, cost_usd=0.0, latency_s=6)
    result = {'answer': 'See code.py:1-4.', 'status': 'complete', 'stop_reason': 'finish',
              'evidence': [('code.py', 1, 2)], 'totals': totals}
    trace = events([{'event': 'run_start'}, {'event': 'model_call', 'model_call': 1, 'latency_s': 1.0,
                     'usage': {'input_tokens': 10, 'output_tokens': 2}},
                    {'event': 'tool_call', 'tool': 'read_lines', 'args': {'path': 'code.py', 'start': 1, 'end': 2}},
                    {'event': 'tool_result', 'tool': 'read_lines', 'ok': True, 'new_evidence': True,
                     'evidence': [['code.py', 1, 2]], 'step': 1},
                    {'event': 'final', 'status': 'complete', 'stop_reason': 'finish'},
                    {'event': 'run_end', 'stop_reason': 'finish'}])
    return task, result, trace, source


def test_citation_observation_support_and_missing_steps_are_distinct(tmp_path):
    task, result, trace, source = investigation(tmp_path)
    review = {'provenance': 'synthetic', 'claim_support': ['supported', 'unsupported', 'unknown'],
              'required_steps': ['missing'], 'decision_appropriate': True,
              'critical_error': False, 'actionable_success': False}
    row = quality_metrics(task, result, trace, source, review=review,
                          legacy_judgment={'coverage': 1.0, 'critical_error': False})
    assert row['deterministic']['citation_validity'] == 1
    assert row['deterministic']['fully_observed_citations'] == 0
    assert row['review']['semantic_claim_precision'] == .5
    assert row['review']['claim_review_coverage'] == 2 / 3
    assert row['review']['recommendation_completeness'] == 0
    assert row['legacy_m2_pass'] is True and row['review']['actionable_success'] is False
    assert row['failures']['primary'] == 'unsupported_claim'
    assert {label['label'] for label in row['failures']['labels']} == {'unsupported_claim', 'incomplete_recommendation'}


def test_missing_and_failed_judgments_stay_ungraded(tmp_path):
    task, result, trace, source = investigation(tmp_path)
    row = quality_metrics(task, result, trace, source, legacy_judgment={'error': 'private failure'})
    assert row['review']['semantic_claim_precision'] is None
    assert row['review']['recommendation_completeness'] is None
    assert row['review']['actionable_success'] is None and row['legacy_m2_pass'] is None
    assert row['failures']['primary'] == 'unknown'
    assert 'private failure' not in str(row)
    invalid = quality_metrics(task, result, trace, source,
                              legacy_judgment={'coverage': 1, 'critical_error': False, 'claims_total': 1, 'claims_unsupported': 2})
    assert invalid['legacy_m2_pass'] is None and invalid['failures']['primary'] == 'unknown'
    legacy = quality_metrics(task, result, trace, source,
                             legacy_judgment={'coverage': 1, 'critical_error': False, 'claims_total': 2, 'claims_unsupported': 1})
    assert legacy['legacy_m2_pass'] is True
    assert legacy['failures']['labels'][0]['provenance'] == 'llm_judged_legacy'
    assert legacy['review']['semantic_claim_precision'] is None
    with pytest.raises(ValueError):
        review_metrics(task, {'provenance': 'human', 'claim_support': [{'private': 'text'}]})


def test_justified_reread_is_a_candidate_not_automatic_waste():
    trace = events([{'event': 'run_start'},
        {'event': 'tool_call', 'tool': 'read_lines', 'args': {'path': 'code.py', 'start': 1, 'end': 4}},
        {'event': 'tool_result', 'tool': 'read_lines', 'ok': True, 'evidence': [['code.py', 1, 4]]},
        {'event': 'tool_call', 'tool': 'read_lines', 'args': {'path': 'code.py', 'start': 1, 'end': 4}},
        {'event': 'tool_result', 'tool': 'read_lines', 'ok': True, 'evidence': [['code.py', 1, 4]]},
        {'event': 'final', 'status': 'complete'}, {'event': 'run_end', 'stop_reason': 'finish'}])
    base = trace_diagnostics(trace)
    repeat, = base['repeat_call_candidates']
    assert len(base['reread_result_candidates']) == 1
    assert base['candidate_avoidable_spend_usd'] is None
    reviewed = trace_diagnostics(trace, repeat_reviews={repeat: 'justified'},
                                 estimated_tool_costs={repeat: Decimal('.10')})
    assert reviewed['justified_repeats'] == 1
    assert reviewed['candidate_avoidable_spend_usd'] == 0
    assert trace_diagnostics(trace, repeat_reviews={repeat: 'unjustified'},
                             estimated_tool_costs={repeat: Decimal('.10')})['candidate_avoidable_spend_usd'] == Decimal('.10')
    assert reviewed['tool_attribution'] == 'estimated'
    assert 'not proof of waste' in reviewed['spend_scope']
    changed_path = dict(trace[4], evidence=[['different.py', 1, 4]])
    assert trace_diagnostics(trace[:4] + [changed_path] + trace[5:])['reread_result_candidates'] == []


def test_six_call_sequence_loops_and_repeated_errors():
    rows = [{'event': 'run_start'}]
    for number in list(range(6)) * 2:
        rows += [{'event': 'tool_call', 'tool': 'search', 'args': {'query': str(number)}},
                 {'event': 'tool_result', 'tool': 'search', 'ok': False, 'error_kind': 'empty_result'}]
    rows += [{'event': 'final', 'status': 'partial', 'stop_reason': 'no_progress'}, {'event': 'run_end', 'stop_reason': 'no_progress'}]
    result = trace_diagnostics(events(rows))
    assert len(result['repeat_call_candidates']) == 6
    assert any(loop['period'] == 6 for loop in result['loop_candidates'])
    assert result['repeated_error_results'] == 11
    assert result['trace_complete'] is True
    assert trace_diagnostics(events(rows)[:-1])['trace_complete'] is False


def test_context_is_observed_and_missing_instrumentation_is_unknown():
    base = events([{'event': 'run_start'}, {'event': 'model_call', 'model_call': 1,
                   'usage': {'input_tokens': 12}}, {'event': 'controller', 'action': 'memory_updated',
                   'claims': ['private source'], 'open_questions': ['private question']},
                   {'event': 'final', 'status': 'complete'}, {'event': 'run_end'}])
    output = trace_diagnostics(base)
    assert output['request_input_tokens'] == [12]
    assert output['observed_cumulative_input_tokens'] == 12
    assert output['cumulative_billed_input_tokens'] is None
    assert trace_diagnostics(base, requests_complete=True)['cumulative_billed_input_tokens'] == 12
    assert output['compaction_events'] is None and output['repeated_context_tokens'] is None
    assert 'private source' not in str(output) and 'private question' not in str(output)
    retry = events([base[0], {'event': 'controller', 'action': 'api_retry'}, *base[1:]])
    assert trace_diagnostics(retry, requests_complete=True)['cumulative_billed_input_tokens'] is None
    compacted = events([base[0], {'event': 'controller', 'action': 'context_compacted', 'context_tokens': 8}, *base[1:]])
    assert trace_diagnostics(compacted)['compaction_events'] == 1


def test_overlap_timing_keeps_unknown_gaps_out_of_idle():
    trace = events([{'event': 'run_start', 'ts': 0},
                    {'event': 'model_call', 'ts': 4, 'latency_s': 4.0},
                    {'event': 'tool_call', 'ts': 2, 'tool': 'search', 'args': {}, 'duration_s': 4.0},
                    {'event': 'controller', 'action': 'user_wait', 'started_at': 5.0, 'ended_at': 7.0},
                    {'event': 'final', 'ts': 9, 'status': 'complete'}, {'event': 'run_end', 'ts': 10}])
    timing = trace_diagnostics(trace)['timing']
    assert timing['model_s'] == timing['tool_s'] == 4
    assert timing['model_tool_overlap_s'] == 2
    assert timing['observed_busy_union_s'] == 7
    assert timing['idle_exclusive_s'] is None and timing['unknown_wall_s'] == 3
    idle = events([*trace[:-2], {'event': 'controller', 'action': 'idle_interval',
                                'started_at': 6.0, 'ended_at': 10.0}, *trace[-2:]])
    assert trace_diagnostics(idle)['timing']['idle_exclusive_s'] == 3
    assert trace_diagnostics(idle)['timing']['unknown_wall_s'] == 0
    unknown = trace_diagnostics(events([{'event': 'run_start', 'ts': 0}, {'event': 'tool_call', 'ts': 1, 'tool': 'read_lines'},
                                       {'event': 'final', 'ts': 2}, {'event': 'run_end', 'ts': 3}]))['timing']
    assert unknown['tool_s'] is None and unknown['idle_exclusive_s'] is None
    assert unknown['unknown_wall_s'] == 3


def test_failure_precedence_and_clarification_unknowns(tmp_path):
    task, result, trace, source = investigation(tmp_path, required='clarify')
    missing = quality_metrics(task, result, trace, source)
    assert missing['failures']['primary'] == 'clarification_failure'
    assert clarification_summary([missing])['recall'] == 0
    incomplete = quality_metrics(task, result, trace[:2], source)
    assert incomplete['clarification']['asked'] is None
    assert clarification_summary([incomplete])['recall'] is None
    failure = events([*trace[:4], {'event': 'controller', 'action': 'api_error_stop'},
                      {'event': 'final', 'status': 'partial', 'stop_reason': 'api_error'},
                      {'event': 'run_end', 'stop_reason': 'api_error'}])
    review = {'provenance': 'human', 'claim_support': ['unsupported'], 'required_steps': ['missing'],
              'clarification_reply_available': True, 'decision_appropriate': False}
    classified = quality_metrics(task, {**result, 'status': 'partial'}, failure, source, review=review)
    assert classified['failures']['primary'] == 'api_error'
    assert 'unsupported_claim' in {label['label'] for label in classified['failures']['labels']}
    assert review_metrics(task, {**review, 'clarification_reply_available': False})['recommendation_completeness'] is None


def test_warehouse_keeps_failed_latest_judgment_ungraded_and_enriches_same_bytes(tmp_path):
    duckdb = pytest.importorskip('duckdb')
    from companion.evals.import_experiment import ingest_experiment
    folder = tmp_path / 'experiment'
    folder.mkdir()
    (folder / 'config.json').write_text('{}')
    trace = events([{'event': 'run_start'}, {'event': 'controller', 'action': 'memory_updated'},
                    {'event': 'tool_call', 'tool': 'search', 'args': {'query': 'x'}, 'repeated': False},
                    {'event': 'tool_result', 'tool': 'search', 'ok': True},
                    {'event': 'final', 'status': 'complete'}, {'event': 'run_end'}])
    path = folder / 'trace.jsonl'
    path.write_text(''.join(json.dumps(row) + '\n' for row in trace))
    (folder / 'runs.jsonl').write_text(json.dumps({'system': 'agent', 'task_id': 'task', 'run': 1, 'attempt_id': 'one', 'trace': 'trace.jsonl'}) + '\n')
    (folder / 'judgments.jsonl').write_text(json.dumps({'system': 'agent', 'task_id': 'task', 'run': 1, 'coverage': 1, 'critical_error': False}) + '\n'
                                          + json.dumps({'system': 'agent', 'task_id': 'task', 'run': 1, 'error': 'private text'}) + '\n')
    db = duckdb.connect(':memory:')
    ingest_experiment(db, folder)
    attempt, = db.execute('SELECT id FROM attempt').fetchone()
    task = {'expected_decision': 'answer', 'required_steps': []}
    summary = warehouse_metrics(db, attempt, task=task)
    assert summary['legacy_judge'] is None and summary['stored_outcome'] is None
    assert summary['review']['semantic_claim_precision'] is None
    assert summary['citations_recomputed'] is False and summary['deterministic']['citation_validity'] is None
    records = db.execute("SELECT event_id, metadata FROM native_event WHERE event='controller'").fetchall()
    for identity, raw in records:
        metadata = json.loads(raw)
        metadata.pop('diagnostics', None)
        db.execute('UPDATE native_event SET metadata=? WHERE event_id=?', [json.dumps(metadata), identity])
    assert ingest_experiment(db, folder)['conflicts'] == 0
    assert warehouse_metrics(db, attempt, task=task)['diagnostics']['context_events']


def test_budget_constraint_does_not_relabel_a_completed_answer_as_failed(tmp_path):
    task, result, trace, source = investigation(tmp_path)
    for row in trace[-2:]:
        row['stop_reason'] = 'forced_finish:repo_text_budget'
    complete = quality_metrics(task, result, trace, source)
    assert complete['failures']['primary'] == 'unknown'
    assert complete['failures']['labels'] == [{'label': 'budget_exhausted', 'provenance': 'observed', 'terminal': False}]
    trace[-2]['status'] = 'partial'
    partial = quality_metrics(task, {**result, 'status': 'partial'}, trace, source)
    assert partial['failures']['primary'] == 'budget_exhausted'


def test_generic_llm_stop_preserves_timeout_cause(tmp_path):
    task, result, trace, source = investigation(tmp_path)
    trace = events([*trace[:-2], {'event': 'controller', 'action': 'api_error_stop'},
                    {'event': 'final', 'status': 'partial', 'stop_reason': 'wall_time'},
                    {'event': 'run_end', 'stop_reason': 'wall_time'}])
    row = quality_metrics(task, {**result, 'status': 'partial'}, trace, source)
    assert row['failures']['primary'] == 'timeout'
    assert row['failures']['primary_provenance'] == 'observed'
    assert all(label['label'] != 'api_error' for label in row['failures']['labels'])


def test_oversized_legacy_fraction_is_unknown(tmp_path):
    task, result, trace, snapshot = investigation(tmp_path)
    row = quality_metrics(task, result, trace, snapshot,
                          legacy_judgment={'coverage': 10**310,
                                           'grounded_claim_precision': -(10**310),
                                           'critical_error': False})
    assert row['legacy_judge']['coverage'] is None
    assert row['legacy_judge']['grounded_claim_precision'] is None
    assert row['legacy_m2_pass'] is None
