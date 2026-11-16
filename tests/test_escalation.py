"""Escalation decisions and the agent_escalate runner path, with a fake model (no api calls)."""

import pytest

from companion import agent, escalation, runner
from companion.config import Settings
from companion.tools import Snapshot
from companion.trace import load_trace
from test_agent_loop import GOOD_ANSWER, call, reply

TOTALS = {"input_tokens": 20_000, "cached_tokens": 15_000, "output_tokens": 1_000, "reasoning_tokens": 0,
          "cost_usd": 0.0015, "model_calls": 9, "tool_calls": 8, "steps": 9, "repo_tokens": 2_000, "latency_s": 20.0}


def first(**kw):
    return {"answer": GOOD_ANSWER, "status": "complete", "stop_reason": "finish", "evidence": [], "totals": dict(TOTALS), **kw}


@pytest.fixture(scope="module")
def snap():
    return Snapshot.load("requests")


@pytest.mark.parametrize("result, events, trigger", [
    (first(), [], None),
    (first(status="partial"), [], "partial"),
    (first(stop_reason="forced_finish:tool_call_budget"), [], "forced_finish"),
    (first(), [{"event": "gate", "action": "annotated"}], "invalid_citations"),
    (first(answer="no citations here"), [], "no_valid_citation"),
    (first(answer="see `src/requests/hooks.py:900-910`"), [], "no_valid_citation"),
])
def test_triggers(snap, result, events, trigger):
    d = escalation.decide(result, events, snap, Settings())
    assert d["trigger"] == trigger
    assert d["escalate"] == (trigger is not None)
    assert d["reason"]


@pytest.mark.parametrize("result", [first(stop_reason="api_error", status="partial"),
                                    first(stop_reason="cancelled", status="partial"),
                                    first(status="needs_clarification")])
def test_no_escalation_when_a_stronger_model_cannot_help(snap, result):
    d = escalation.decide(result, [], snap, Settings())
    assert not d["escalate"] and d["trigger"] is None


def test_run_budget_blocks_escalation_with_a_reason(snap):
    d = escalation.decide(first(status="partial"), [], snap, Settings(extra={"max_run_usd": 0.01}))
    assert d["trigger"] == "partial" and not d["escalate"]
    assert "run budget" in d["reason"]


def test_unknown_first_cost_blocks_escalation(snap):
    result = first(status="partial")
    result["totals"]["cost_usd"] = None
    d = escalation.decide(result, [], snap, Settings())
    assert not d["escalate"] and "unknown" in d["reason"]


def test_estimate_uses_the_stronger_price():
    luna = escalation.estimate_cost(TOTALS, "gpt-6-luna")
    sol = escalation.estimate_cost(TOTALS, "gpt-6.1-sol")
    assert sol > 10 * luna


def test_unknown_escalation_model_is_rejected(snap):
    with pytest.raises(ValueError, match="no price"):
        escalation.decide(first(status="partial"), [], snap, Settings(extra={"escalation_model": "nope"}))


def test_combine_adds_totals_and_keeps_the_first_answer():
    second = first(answer="better", evidence=[("a.py", 1, 2)])
    combined = escalation.combine(first(status="partial", evidence=[("b.py", 3, 3)]), second,
                                  {"escalate": True, "trigger": "partial", "reason": "r"})
    assert combined["answer"] == "better"
    assert combined["totals"]["model_calls"] == 18 and combined["totals"]["cost_usd"] == 0.003
    assert combined["evidence"] == [("b.py", 3, 3), ("a.py", 1, 2)]
    assert combined["escalation"]["first_status"] == "partial"


def _fake(script, models):
    script = list(script)

    def fake(settings, instructions, items, tools=None, tool_choice="auto", **kw):
        models.append(settings.model)
        return script.pop(0)
    return fake


def test_runner_escalates_a_partial_answer(monkeypatch, tmp_path):
    models = []
    monkeypatch.setattr(agent, "call_model", _fake([
        reply(call("finish", answer="not sure", status="partial")),
        reply(call("read_lines", path="src/requests/hooks.py", start=12, end=12)),
        reply(call("finish", answer=GOOD_ANSWER, status="complete")),
    ], models))
    path = tmp_path / "t.jsonl"
    result, tracer = runner.run_system("agent_escalate", "ticket", "requests", Settings(), path, task_id="D01")
    assert models == ["gpt-6-luna", "gpt-6.1-sol", "gpt-6.1-sol"]
    assert result["status"] == "complete" and result["escalation"]["first_answer"] == "not sure"
    assert result["totals"]["model_calls"] == 3
    events = load_trace(path)
    decision = [e for e in events if e.get("action") == "escalation_decision"]
    assert len(decision) == 1 and decision[0]["escalate"] and decision[0]["trigger"] == "partial"
    assert sum(e["event"] == "run_start" for e in events) == 2
    assert all(e["variant"] == "agent_escalate" for e in events)


def test_runner_keeps_a_good_first_answer(monkeypatch, tmp_path):
    models = []
    monkeypatch.setattr(agent, "call_model", _fake([
        reply(call("read_lines", path="src/requests/hooks.py", start=12, end=12)),
        reply(call("finish", answer=GOOD_ANSWER, status="complete")),
    ], models))
    result, tracer = runner.run_system("agent_escalate", "ticket", "requests", Settings(), tmp_path / "t.jsonl")
    assert models == ["gpt-6-luna", "gpt-6-luna"]
    assert not result["escalation"]["escalate"]
    assert result["escalation"]["reason"] == "the first answer passed every cheap check"
