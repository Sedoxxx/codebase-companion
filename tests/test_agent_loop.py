"""Agent loop tests with a scripted fake model (no API calls)."""

import json

import pytest

from companion import agent
from companion.config import Settings
from companion.llm import LLMError, LLMResponse, ToolCall
from companion.tools import Snapshot
from companion.trace import Tracer

USAGE = {"input_tokens": 10, "cached_tokens": 0, "output_tokens": 5, "reasoning_tokens": 0}


def call(name, **args):
    return ToolCall(call_id=f"c_{name}", name=name, arguments=json.dumps({"reason": "test", **args}))


def reply(*calls, text=""):
    items = [{"type": "function_call", "call_id": c.call_id, "name": c.name, "arguments": c.arguments}
             for c in calls]
    return LLMResponse(text=text, tool_calls=list(calls), output_items=items, usage=USAGE, cost_usd=0.0,
                       latency_s=0.0)


GOOD_ANSWER = "## Current behavior\nHOOKS is defined at `src/requests/hooks.py:12-12`."


@pytest.fixture
def run(monkeypatch):
    def _run(script, settings=None, variant="agent", ask_user=None):
        script = list(script)
        seen_choices = []

        def fake_call_model(settings, instructions, items, tools=None, tool_choice="auto", **kw):
            seen_choices.append(tool_choice)
            step = script.pop(0)
            if isinstance(step, Exception):
                raise step
            return step

        monkeypatch.setattr(agent, "call_model", fake_call_model)
        tracer = Tracer(None)
        result = agent.run_agent("ticket", Snapshot.load("requests"), settings or Settings(), tracer,
                                 variant=variant, ask_user=ask_user)
        return result, tracer.events, seen_choices
    return _run


def events_of(events, kind):
    return [e for e in events if e["event"] == kind]


def test_happy_path(run):
    result, events, _ = run([
        reply(call("read_lines", path="src/requests/hooks.py", start=1, end=20)),
        reply(call("finish", answer=GOOD_ANSWER, status="complete")),
    ])
    assert result["stop_reason"] == "finish"
    assert result["totals"]["tool_calls"] == 1
    assert events_of(events, "gate")[0]["action"] == "pass"


def test_tool_error_becomes_observation(run):
    result, events, _ = run([
        reply(call("read_lines", path="../secret.txt", start=1, end=5)),
        reply(call("read_lines", path="src/requests/hooks.py", start=12, end=12)),
        reply(call("finish", answer=GOOD_ANSWER, status="complete")),
    ])
    res = events_of(events, "tool_result")[0]
    assert not res["ok"] and res["error_kind"] == "bad_path"
    assert "ERROR" in res["observation"]
    assert result["stop_reason"] == "finish"


def test_invalid_citation_triggers_one_repair(run):
    bad = "See `src/requests/hooks.py:500-510`."
    result, events, _ = run([
        reply(call("read_lines", path="src/requests/hooks.py", start=12, end=12)),
        reply(call("finish", answer=bad, status="complete")),
        reply(call("finish", answer=GOOD_ANSWER, status="complete")),
    ])
    gates = events_of(events, "gate")
    assert [g["action"] for g in gates] == ["repair_requested", "pass"]


def test_invalid_citation_annotated_after_failed_repair(run):
    bad = "See `src/requests/hooks.py:500-510`."
    result, _, _ = run([
        reply(call("finish", answer=bad, status="complete")),
        reply(call("finish", answer=bad, status="complete")),
    ])
    assert "[invalid citation]" in result["answer"]


def test_plain_text_gets_one_nudge(run):
    result, events, _ = run([
        reply(text="here is my answer"),
        reply(call("read_lines", path="src/requests/hooks.py", start=12, end=12)),
        reply(call("finish", answer=GOOD_ANSWER, status="complete")),
    ])
    assert any(e.get("action") == "nudge_no_tool_call" for e in events_of(events, "controller"))
    assert result["stop_reason"] == "finish"


def test_tool_budget_forces_finish(run):
    s = Settings(max_tool_calls=2)
    result, _, choices = run([
        reply(call("search", query="hooks", path_filter=None)),
        reply(call("search", query="dispatch_hook", path_filter=None)),
        reply(call("finish", answer="Investigation incomplete.", status="partial")),
    ], settings=s)
    assert choices[-1] == {"type": "function", "name": "finish"}
    assert result["stop_reason"] == "forced_finish:tool_call_budget"


def test_no_progress_reassess(run):
    s = Settings(no_progress_limit=2)
    same = call("read_lines", path="src/requests/hooks.py", start=1, end=20)
    result, events, _ = run([reply(same), reply(same), reply(same),
                             reply(call("finish", answer=GOOD_ANSWER, status="partial"))], settings=s)
    assert any(e.get("action") == "no_progress_reassess" for e in events_of(events, "controller"))
    assert sum(e["repeated"] for e in events_of(events, "tool_call")) == 2


def test_api_failure_stops_cleanly(run):
    result, events, _ = run([LLMError("down")])
    assert result["stop_reason"] == "api_error"
    assert events_of(events, "run_end")


def test_api_retry_is_logged(run):
    # regression test: logging a retry used to crash the run (found in the M2 eval, F06 run 3)
    first = reply(call("read_lines", path="src/requests/hooks.py", start=12, end=12))
    first.events = [{"action": "api_retry", "attempt": 1, "error": "RateLimitError: 429", "wait_s": 2}]
    result, events, _ = run([first, reply(call("finish", answer=GOOD_ANSWER, status="complete"))])
    assert result["stop_reason"] == "finish"
    assert any(e.get("action") == "api_retry" for e in events_of(events, "controller"))


@pytest.mark.parametrize("arguments", ['[]', 'null', '1', '{"query": 12}', '{'])
def test_bad_argument_shapes_are_recoverable(run, arguments):
    result, events, _ = run([
        reply(ToolCall('bad', 'search', arguments)),
        reply(call('finish', answer='Insufficient evidence.', status='partial')),
    ])
    assert events_of(events, 'tool_result')[0]['error_kind'] == 'bad_args'
    assert result['status'] == 'partial'


def test_unobserved_citation_requests_read_then_repairs(run):
    result, events, _ = run([
        reply(call('finish', answer=GOOD_ANSWER, status='complete')),
        reply(call('read_lines', path='src/requests/hooks.py', start=12, end=12)),
        reply(call('finish', answer=GOOD_ANSWER, status='complete')),
    ])
    assert [e['action'] for e in events_of(events, 'gate')] == ['repair_requested', 'pass']
    assert result['status'] == 'complete'


def test_unobserved_citation_downgrades_and_marks(run):
    result, _, _ = run([reply(call('finish', answer=GOOD_ANSWER, status='complete'))],
                        settings=Settings(max_gate_repairs=0))
    assert result['status'] == 'partial'
    assert '[unobserved citation]' in result['answer']


def test_cancellation_reports_cancelled_and_keeps_retry_events(run):
    from companion.llm import InvestigationCancelled
    result, events, _ = run([InvestigationCancelled('cancelled', retryable=False,
                            events=[{'action': 'api_retry', 'attempt': 1}])])
    assert result['stop_reason'] == 'cancelled'
    assert any(e.get('action') == 'api_retry' for e in events)
    assert any(e.get('action') == 'cancelled_stop' for e in events)


@pytest.mark.parametrize('system', ['retrieval', 'closed_book'])
def test_baselines_report_cancellation(monkeypatch, system):
    from companion import baseline
    from companion.llm import InvestigationCancelled
    def cancelled(*args, **kwargs):
        raise InvestigationCancelled('cancelled', retryable=False)

    monkeypatch.setattr(baseline, 'call_model', cancelled)
    tracer = Tracer(None)
    fn = baseline.run_retrieval_baseline if system == 'retrieval' else baseline.run_closed_book
    result = fn('ticket', Snapshot.load('requests'), Settings(), tracer)
    assert result['stop_reason'] == 'cancelled'
    assert any(e.get('action') == 'cancelled_stop' for e in tracer.events)
