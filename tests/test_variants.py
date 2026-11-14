import pytest

from companion.config import Settings
from companion.tools import Snapshot, ToolError, find_callers
from test_agent_loop import GOOD_ANSWER, call, events_of, reply, run


def test_clarify_asks_before_search(run):
    questions = []
    result, events, choices = run([
        reply(call("assess_ticket", decision="ask", question="Which timeout?")),
        reply(call("ask_user", question="Which timeout?")),
        reply(call("read_lines", path="src/requests/hooks.py", start=12, end=12)),
        reply(call("finish", answer=GOOD_ANSWER, status="complete")),
    ], variant="clarify", ask_user=lambda q: questions.append(q) or "30 seconds")
    assert questions == ["Which timeout?"]
    assert [c["name"] for c in choices[:2]] == ["assess_ticket", "ask_user"]
    assert result["totals"]["model_calls"] == 4
    assert all(e["variant"] == "clarify" for e in events)


def test_clarify_can_proceed_without_asking(run):
    _, events, choices = run([
        reply(call("assess_ticket", decision="proceed", question="")),
        reply(call("finish", answer="No supported answer.", status="partial")),
    ], variant="clarify")
    assert choices[1] == "auto"
    assert not any(e.get("tool") == "ask_user" for e in events)


def test_baseline_cannot_use_variant_tool(run):
    _, events, _ = run([
        reply(call("find_callers", symbol="dispatch_hook")),
        reply(call("finish", answer="No supported answer.", status="partial")),
    ])
    assert events_of(events, "tool_result")[0]["error_kind"] == "unavailable_tool"


def test_callers_tool_is_available_only_to_callers(run):
    _, events, _ = run([
        reply(call("find_callers", symbol="dispatch_hook")),
        reply(call("finish", answer="No supported answer.", status="partial")),
    ], variant="callers")
    observation = events_of(events, "tool_result")[0]
    assert observation["ok"]
    assert "sessions.py" in observation["observation"]
    assert observation["evidence"]


def test_verify_returns_draft_for_one_review(run):
    result, events, _ = run([
        reply(call("read_lines", path="src/requests/hooks.py", start=12, end=12)),
        reply(call("finish", answer=GOOD_ANSWER + " Unsupported claim.", status="complete")),
        reply(call("finish", answer=GOOD_ANSWER, status="complete")),
    ], variant="verify")
    reviews = [e for e in events if e.get("action") == "claim_review_requested"]
    assert len(reviews) == 1
    assert "Unsupported claim" in reviews[0]["draft"]
    assert result["answer"] == GOOD_ANSWER
    assert result["totals"]["model_calls"] == 3
    assert any(e.get("action") == "claim_review_completed" for e in events)


def test_verify_skipped_review_is_partial_at_hard_limit(run):
    result, events, _ = run([
        reply(call("finish", answer="No evidence.", status="complete")),
    ], variant="verify", settings=Settings(max_model_calls=1))
    assert result["status"] == "partial"
    assert any(e.get("action") == "claim_review_skipped" for e in events)
    assert result["totals"]["model_calls"] == 1


def test_find_callers_reuses_search_bounds(tmp_path):
    snap = Snapshot("example", tmp_path, "test", "test")
    snap._files = ("app.py",)
    snap._lines = {"app.py": ["def caller():", "    handle_user_exception(error)"]}
    settings = Settings(max_observation_chars=400)
    observation, evidence = find_callers(snap, settings, "handle_user_exception")
    assert len(observation) <= 400
    assert "Lexical call candidates" in observation
    assert all(snap.lines(path)[start - 1].find("handle_user_exception(") >= 0
               for path, start, end in evidence)
    with pytest.raises(ToolError):
        find_callers(snap, settings, "self.handle_user_exception")


def test_cli_variant_routes_to_existing_runner(monkeypatch, tmp_path):
    from companion import cli
    calls = []
    monkeypatch.setattr(cli, "run_cancellable", lambda *args, **kwargs: calls.append((args, kwargs)) or ({}, None))
    monkeypatch.setattr(cli, "_print_result", lambda *args: None)
    cli.main(["run", "R01", "--variant", "verify", "--trace", str(tmp_path / "trace.jsonl")])
    assert calls[0][0][0] == "verify"
    assert calls[0][1]["task_id"] == "R01"


def test_baseline_schema_and_eval_defaults_stay_m2(monkeypatch):
    from companion import agent, cli
    from companion.trace import Tracer
    seen = []
    def fake_model(*args, **kwargs):
        seen.extend(kwargs["tools"])
        return reply(call("finish", answer="No evidence.", status="partial"))
    monkeypatch.setattr(agent, "call_model", fake_model)
    agent.run_agent("ticket", Snapshot.load("requests"), Settings(), Tracer(None))
    assert [t["name"] for t in seen] == ["list_files", "search", "read_lines", "check_citations", "ask_user", "finish"]
    monkeypatch.setattr(cli, "cmd_eval", lambda args: seen.append(args.systems))
    cli.main(["eval"])
    assert seen[-1] == ["agent", "retrieval", "closed_book"]


@pytest.mark.parametrize("script, limit, phase", [
    ([reply(call("finish", answer="No evidence.", status="complete"))], 1, "assessment"),
    ([reply(call("assess_ticket", decision="ask", question="Which timeout?")),
      reply(call("finish", answer="No evidence.", status="complete"))], 2, "ask_user"),
])
def test_clarify_cannot_complete_with_required_decision_skipped(run, script, limit, phase):
    result, events, _ = run(script, variant="clarify", settings=Settings(max_model_calls=limit))
    assert result["status"] == "partial"
    assert result["totals"]["model_calls"] == limit
    assert any(e.get("action") == "clarification_incomplete" and e["phase"] == phase for e in events)


def test_verify_plain_text_after_draft_is_incomplete(run):
    result, events, _ = run([
        reply(call("finish", answer="Draft.", status="complete")),
        reply(text="This is my checked answer."),
        reply(text="This is my checked answer."),
    ], variant="verify")
    assert result["status"] == "partial"
    assert result["stop_reason"] == "no_finish_call"
    assert any(e.get("action") == "claim_review_incomplete" for e in events)
    assert not any(e.get("action") == "claim_review_completed" for e in events)


@pytest.mark.parametrize('system', ['agent', 'clarify', 'callers', 'verify', 'agent_ranked', 'agent_contract'])
def test_runner_preserves_variant_identity_and_tool_isolation(monkeypatch, tmp_path, system):
    from companion import agent, runner
    from companion.trace import load_trace
    seen = []
    def fake_model(settings, instructions, items, tools=None, tool_choice='auto', **kwargs):
        seen.append([schema['name'] for schema in tools])
        if isinstance(tool_choice, dict) and tool_choice['name'] == 'assess_ticket':
            return reply(call('assess_ticket', decision='proceed', question=''))
        return reply(call('finish', answer='Insufficient evidence.', status='partial'))
    monkeypatch.setattr(agent, 'call_model', fake_model)
    path = tmp_path / f'{system}.jsonl'
    result, tracer = runner.run_system(system, 'ticket', 'requests', Settings(), path, task_id='D01')
    assert result['status'] == 'partial'
    assert tracer.events[0]['system'] == system
    assert all(event['variant'] == system for event in tracer.events)
    assert all(event['variant'] == system for event in load_trace(path))
    assert ('find_callers' in seen[0]) == (system == 'callers')
    assert ('assess_ticket' in seen[0]) == (system == 'clarify')
    assert ('ranked_search' in seen[0]) == (system == 'agent_ranked')
    assert 'update_memory' not in seen[0]
