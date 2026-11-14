"""Offline contract checks; scripted responses do not establish model quality."""

import json
from argparse import Namespace

import pytest

from companion import agent
from companion import cli
from companion.citations import check_answer
from companion.config import Settings
from companion.llm import LLMResponse, ToolCall
from companion.prompts import CONTRACT_AGENT_SYSTEM
from companion.tasks import get_task
from companion.tools import Snapshot
from companion.trace import Tracer


def response(name, **args):
    call = ToolCall('call', name, json.dumps({'reason': 'test', **args}))
    return LLMResponse('', [call], [{'type': 'function_call', 'call_id': call.call_id,
                                   'name': name, 'arguments': call.arguments}],
                       {'input_tokens': 1, 'cached_tokens': 0, 'output_tokens': 1, 'reasoning_tokens': 0},
                       0.0, 0.0)


def run_script(monkeypatch, script, ask_user=None):
    calls = iter(script)
    monkeypatch.setattr(agent, 'call_model', lambda *a, **kw: next(calls))
    tracer = Tracer(None)
    result = agent.run_agent('ticket', Snapshot.load('requests'), Settings(), tracer, ask_user=ask_user, answer_contract=True)
    return result, tracer.events


@pytest.mark.parametrize(('status', 'decision'), [('complete', 'answerable'),
                         ('partial', 'insufficient_evidence'),
                         ('needs_clarification', 'needs_clarification')])
def test_explicit_result_decision_keeps_status_compatibility(monkeypatch, status, decision):
    result, events = run_script(monkeypatch, [response('finish', answer='Unknowns stated.', status=status)])
    assert result['status'] == status and result['answerability'] == decision
    assert next(e for e in events if e['event'] == 'final')['answerability'] == decision


def test_unavailable_clarification_cannot_be_complete_or_repeat(monkeypatch):
    result, events = run_script(monkeypatch, [
        response('ask_user', question='Which retryable failures are in scope?'),
        response('ask_user', question='Same question?'),
        response('finish', answer='Conditional proposal.', status='complete'),
    ])
    assert result['status'] == 'needs_clarification'
    assert result['answerability'] == 'needs_clarification'
    assert 'Clarification remains unresolved' in result['answer']
    tool_results = [e for e in events if e['event'] == 'tool_result']
    assert not tool_results[0]['new_evidence']
    assert tool_results[1]['error_kind'] == 'clarification_limit'


def test_useful_reply_allows_answerable_and_callback_is_once(monkeypatch):
    questions = []
    def answer(question):
        questions.append(question)
        return 'Only connection failures, for GET calls.'
    result, _ = run_script(monkeypatch, [
        response('ask_user', question='Which failures and request methods are in scope?'),
        response('ask_user', question='Do you mean GET?'),
        response('finish', answer='Use the specified GET policy.', status='complete'),
    ], ask_user=answer)
    assert result['answerability'] == 'answerable'
    assert len(questions) == 1


def test_empty_reply_preserves_uncertainty(monkeypatch):
    result, _ = run_script(monkeypatch, [response('ask_user', question='Which environment?'),
                          response('finish', answer='Unknown environment.', status='complete')],
                          ask_user=lambda question: '  ')
    assert result['status'] == 'needs_clarification'


def test_empty_interactive_reply_stays_unresolved(monkeypatch, capsys):
    script = iter([
        response('ask_user', question='Which environment changes the configuration?'),
        response('finish', answer='Conditional proposal.', status='complete'),
    ])
    monkeypatch.setattr(agent, 'call_model', lambda *a, **kw: next(script))
    monkeypatch.setattr(cli.sys.stdin, 'isatty', lambda: True)
    monkeypatch.setattr('select.select', lambda *args: ([cli.sys.stdin], [], []))
    monkeypatch.setattr(cli.sys.stdin, 'readline', lambda: '  \n')

    def local_run(system, ticket, repo, settings, path, *, on_question, poll_reply, repo_path, on_event=None):
        tracer = Tracer(None)
        return agent.run_agent(ticket, Snapshot.load(repo), settings, tracer,
                               ask_user=lambda question: poll_reply(), answer_contract=True), tracer

    monkeypatch.setattr(cli, 'run_cancellable', local_run)
    cli.cmd_ask(Namespace(trace=None, repo='requests', question='Question',
                          system='agent_contract', variant=None, repo_path=None))
    assert 'status=needs_clarification' in capsys.readouterr().out


def test_r05_citation_gate_does_not_establish_caller_completeness(monkeypatch):
    """A cited explanation can omit mounting; the semantic rubric must catch it."""
    snap = Snapshot.load('requests')
    task = get_task('R05')
    assert any('Session.mount' in item['fact'] for item in task['checklist'])
    negative = ('Default adapters are mounted at `src/requests/sessions.py:446-449`. '
                'Create HTTPAdapter(max_retries=3).')
    positive = negative + (' Create a Session, mount the adapter with session.mount("http://", adapter) '
                           'and session.mount("https://", adapter), then call session.get(url). '
                           'See `src/requests/sessions.py:799-810`.')
    evidence = [('src/requests/sessions.py', 446, 449), ('src/requests/sessions.py', 799, 810)]
    for answer in (negative, positive):
        gate = check_answer(snap, answer, evidence)
        assert not gate['invalid'] and not gate['unobserved']
    # Script the complete caller answer through the runtime, preserving the key step.
    result, _ = run_script(monkeypatch, [
        response('read_lines', path='src/requests/sessions.py', start=446, end=449),
        response('read_lines', path='src/requests/sessions.py', start=799, end=810),
        response('finish', answer=positive, status='complete'),
    ])
    assert result['status'] == 'complete'
    assert 'session.mount("https://", adapter)' in result['answer']
    assert 'concrete caller/configuration/change steps' in CONTRACT_AGENT_SYSTEM


def test_partial_preserves_unresolved_clarification(monkeypatch):
    result, events = run_script(monkeypatch, [response('ask_user', question='Which environment?'),
                          response('finish', answer='Unknown environment.', status='partial')])
    assert result['status'] == 'partial'
    assert result['answerability'] == 'needs_clarification'
    assert next(e for e in events if e['event'] == 'final')['answerability'] == 'needs_clarification'


def test_cli_run_missing_clarification_uses_default_reply(monkeypatch, capsys):
    script = iter([response('ask_user', question='Which environment?'),
                   response('finish', answer='Conditional proposal.', status='complete')])
    monkeypatch.setattr(agent, 'call_model', lambda *a, **kw: next(script))
    monkeypatch.setattr('companion.tasks.get_task', lambda _:
                        {'id': 'R01', 'ticket': 'Question', 'repo': 'requests'})

    def local_run(system, ticket, repo, settings, path, *, user_reply, task_id, on_event=None):
        tracer = Tracer(None)
        return agent.run_agent(ticket, Snapshot.load(repo), settings, tracer,
                               ask_user=lambda question: user_reply, answer_contract=True), tracer

    monkeypatch.setattr(cli, 'run_cancellable', local_run)
    cli.cmd_run(Namespace(trace=None, task_id='R01', system='agent_contract', variant=None))
    assert 'status=needs_clarification' in capsys.readouterr().out


def test_default_agent_preserves_baseline_prompt_schema_and_clarification(monkeypatch):
    import hashlib
    from companion.prompts import AGENT_SYSTEM
    from companion.tools import BASE_TOOL_SCHEMAS
    script = iter([response('ask_user', question='First?'),
                   response('ask_user', question='Second?'),
                   response('finish', answer='Conditional proposal.', status='complete')])
    calls, questions = [], []
    def model(settings, instructions, items, **kwargs):
        calls.append((instructions, kwargs['tools']))
        return next(script)
    monkeypatch.setattr(agent, 'call_model', model)
    result = agent.run_agent('ticket', Snapshot.load('requests'), Settings(), Tracer(None),
                             ask_user=lambda q: questions.append(q) or '')
    assert hashlib.sha256(calls[0][0].encode()).hexdigest() == '62d9b96380c92e074d68e5aeb06e6f54da6a0a7b455b89b09165869c6f77c58a'
    assert calls[0][1] == BASE_TOOL_SCHEMAS
    assert calls[0][1][-2]['description'] == 'Ask the developer one question when a missing requirement would change the recommendation.'
    assert calls[0][1][-1]['parameters']['properties']['status'] == {'type': 'string', 'enum': ['complete', 'partial', 'needs_clarification']}
    assert questions == ['First?', 'Second?']
    assert result['status'] == 'complete' and 'answerability' not in result


def test_contract_runner_selects_mode(monkeypatch, tmp_path):
    from companion import runner
    received = {}
    def fake(ticket, snapshot, settings, tracer, **kwargs):
        received.update(kwargs)
        return {}
    monkeypatch.setattr(runner, 'run_agent', fake)
    runner.run_system('agent_contract', 'ticket', 'requests', Settings(), None)
    assert received['answer_contract'] is True and received['ranked_tools'] is False


def test_contract_experiment_records_prompt_version():
    from companion.experiment import experiment_config
    from companion.prompts import CONTRACT_PROMPT_VERSION, PROMPT_VERSION
    from companion.tasks import load_tasks
    task = load_tasks('dev')[:1]
    baseline = experiment_config(Settings(), ['agent'], 1, 'dev', task)
    contract = experiment_config(Settings(), ['agent_contract'], 1, 'dev', task)
    assert baseline['prompt_version'] == PROMPT_VERSION
    assert 'system_prompt_versions' not in baseline
    assert contract['system_prompt_versions'] == {'agent_contract': CONTRACT_PROMPT_VERSION}
