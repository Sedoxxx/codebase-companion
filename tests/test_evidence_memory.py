"""Behavioral checks for the opt-in task memory; all model responses are mocked."""

from companion import agent
from companion.config import Settings
from companion.tools import Snapshot
from companion.trace import Tracer
from test_agent_loop import GOOD_ANSWER, call, events_of, reply, run


def test_memory_deduplicates_read_and_keeps_original_evidence(run, monkeypatch):
    original = agent.REPO_TOOLS['read_lines']
    reads = []
    def read(*args, **kwargs):
        reads.append(kwargs)
        return original(*args, **kwargs)
    monkeypatch.setitem(agent.REPO_TOOLS, 'read_lines', read)
    result, events, _ = run([
        reply(call('read_lines', path='src/requests/hooks.py', start=1, end=20)),
        reply(call('read_lines', path='src/requests/hooks.py', start=1, end=20)),
        reply(call('update_memory', open_questions=['Who calls the hook?'], claims=[GOOD_ANSWER])),
        reply(call('finish', answer=GOOD_ANSWER, status='complete')),
    ], variant='agent_memory')
    assert len(reads) == 1
    results = events_of(events, 'tool_result')
    assert 'original observation remains above' in results[1]['observation']
    assert result['memory']['open_questions'] == ['Who calls the hook?']
    assert result['memory']['claims'] == [GOOD_ANSWER]
    assert not next(e for e in results if e['tool'] == 'update_memory')['new_evidence']
    assert result['memory']['inspected_spans'] == [('src/requests/hooks.py', 1, 20)]
    assert events_of(events, 'gate')[-1]['action'] == 'pass'
    assert result['status'] == 'complete'


def test_memory_rejects_unobserved_claim_and_allows_resolution(run):
    result, events, _ = run([
        reply(call('update_memory', open_questions=['Where is it?'], claims=[])),
        reply(call('update_memory', open_questions=[], claims=[GOOD_ANSWER])),
        reply(call('read_lines', path='src/requests/hooks.py', start=12, end=12)),
        reply(call('update_memory', open_questions=[], claims=[GOOD_ANSWER])),
        reply(call('finish', answer=GOOD_ANSWER, status='complete')),
    ], variant='agent_memory')
    failures = [e for e in events_of(events, 'tool_result') if not e['ok']]
    assert len(failures) == 1 and failures[0]['error_kind'] == 'unobserved_memory_citation'
    updates = [e for e in events_of(events, 'controller') if e.get('action') == 'memory_updated']
    assert [e['open_questions'] for e in updates] == [['Where is it?'], []]
    assert result['memory']['claims'] == [GOOD_ANSWER]


def test_default_agent_does_not_deduplicate_or_expose_memory(run, monkeypatch):
    original = agent.REPO_TOOLS['read_lines']
    reads = []
    def read(*args, **kwargs):
        reads.append(kwargs)
        return original(*args, **kwargs)
    monkeypatch.setitem(agent.REPO_TOOLS, 'read_lines', read)
    result, _, _ = run([
        reply(call('read_lines', path='src/requests/hooks.py', start=12, end=12)),
        reply(call('read_lines', path='src/requests/hooks.py', start=12, end=12)),
        reply(call('finish', answer=GOOD_ANSWER, status='complete')),
    ])
    assert len(reads) == 2 and 'memory' not in result


def test_runner_and_experiment_identify_optional_memory_system(monkeypatch):
    from companion import runner
    from companion.experiment import experiment_config
    from companion.prompts import MEMORY_PROMPT_VERSION
    from companion.tasks import load_tasks
    seen = []
    def fake(*args, **kwargs):
        seen.append(kwargs)
        return {}
    monkeypatch.setattr(runner, 'run_agent', fake)
    runner.run_system('agent_memory', 'ticket', 'requests', Settings(), None)
    assert seen[0]['variant'] == 'agent_memory'
    config = experiment_config(Settings(), ['agent_memory'], 1, 'dev', load_tasks('dev')[:1])
    assert config['system_prompt_versions']['agent_memory'] == MEMORY_PROMPT_VERSION


def test_original_observation_remains_in_model_history_after_cached_read(monkeypatch):
    seen = []
    script = iter([
        reply(call('read_lines', path='src/requests/hooks.py', start=12, end=12)),
        reply(call('read_lines', path='src/requests/hooks.py', start=12, end=12)),
        reply(call('finish', answer=GOOD_ANSWER, status='complete')),
    ])
    def model(settings, instructions, items, **kwargs):
        seen.append(list(items))
        return next(script)
    monkeypatch.setattr(agent, 'call_model', model)
    result = agent.run_agent('ticket', Snapshot.load('requests'), Settings(), Tracer(None), variant='agent_memory')
    observations = [item['output'] for item in seen[-1] if item.get('type') == 'function_call_output']
    assert len(observations) == 2
    assert 'HOOKS' in observations[0]
    assert 'original observation remains above' in observations[1]
    assert result['status'] == 'complete'


def test_memory_trace_events_remain_compatible_with_native_adapter(run):
    from companion.evals.adapter import adapt_native
    _, events, _ = run([
        reply(call('update_memory', open_questions=['Where?'], claims=[])),
        reply(call('finish', answer='Unknown.', status='partial')),
    ], variant='agent_memory')
    assert any(event.get('action') == 'memory_updated' for event in events)
    for event in events:
        assert adapt_native(event).event == event['event']
