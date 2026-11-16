"""The agent: a single ReAct loop where the model picks every tool call and decides when to stop."""

import json
import time
from dataclasses import replace
from typing import Callable

from .citations import annotate_citations, check_answer
from .config import Settings
from .llm import LLMError, ToolArgumentsError, call_model, stop_reason as llm_stop_reason
from .prompts import (AGENT_SYSTEM, CONTRACT_AGENT_SYSTEM, CONTRACT_PROMPT_VERSION,
                      MEMORY_AGENT_SYSTEM, MEMORY_PROMPT_VERSION, PROMPT_VERSION, task_prompt)
from .tools import BASE_TOOL_SCHEMAS, CONTRACT_TOOL_SCHEMAS, REPO_TOOLS, TOOL_SCHEMAS, Snapshot, ToolError
from .trace import Tracer

DEFAULT_USER_REPLY = ("No further information is available. Proceed with your best interpretation "
                      "and state your assumption in the answer.")


class Budget:
    def __init__(self, settings: Settings):
        self.s = settings
        self.start = time.perf_counter()
        self.model_calls = 0
        self.tool_calls = 0
        self.repo_chars = 0

    def elapsed(self) -> float:
        return time.perf_counter() - self.start

    def exhausted(self) -> str | None:
        """Return a reason if the agent must stop exploring now."""
        if self.model_calls >= self.s.max_model_calls - 1:  # keep one call for the final answer
            return "model_call_budget"
        if self.tool_calls >= self.s.max_tool_calls:
            return "tool_call_budget"
        if self.repo_chars >= self.s.max_repo_chars:
            return "repo_text_budget"
        if self.elapsed() >= self.s.max_wall_seconds:
            return "wall_time"
        return None

    def status_line(self) -> str:
        return (f"[budget: tool calls {self.tool_calls}/{self.s.max_tool_calls}, model calls "
                f"{self.model_calls}/{self.s.max_model_calls}, repo text ~{self.repo_chars // 4}/"
                f"{self.s.max_repo_tokens} tokens]")


def _new_lines(evidence: list, seen: set) -> int:
    """Count lines in `evidence` the agent has not seen before, and mark them seen."""
    new = 0
    for path, start, end in evidence:
        for i in range(start, end + 1):
            if (path, i) not in seen:
                seen.add((path, i))
                new += 1
    return new


def run_agent(
    ticket: str,
    snapshot: Snapshot,
    settings: Settings,
    tracer: Tracer,
    ask_user: Callable[[str], str] | None = None,
    task_id: str | None = None,
    variant: str = "agent",
    ranked_tools: bool = False,
    answer_contract: bool = False,
) -> dict:
    # agent_escalate runs the plain agent loop, the name only tags its trace records
    if variant not in {"agent", "clarify", "callers", "verify", "agent_ranked", "agent_contract", "agent_navigation", "agent_memory", "agent_hybrid", "agent_hybrid_rerank", "agent_escalate"}:
        raise ValueError(f"unknown agent variant {variant!r}")
    tracer.variant = variant
    system_prompt = MEMORY_AGENT_SYSTEM if variant == "agent_memory" else CONTRACT_AGENT_SYSTEM if answer_contract else AGENT_SYSTEM
    tools = list(CONTRACT_TOOL_SCHEMAS if answer_contract else TOOL_SCHEMAS if ranked_tools else BASE_TOOL_SCHEMAS)
    if ranked_tools:
        tools = [t for t in tools if t["name"] not in {"assess_ticket", "find_callers", "navigate_symbol", "update_memory", "hybrid_search"}]
    if variant in {"agent_hybrid", "agent_hybrid_rerank"}:
        tools.append(next(t for t in TOOL_SCHEMAS if t["name"] == "hybrid_search"))
    if variant == "agent_navigation":
        tools.append(next(t for t in TOOL_SCHEMAS if t["name"] == "navigate_symbol"))
    if variant == "clarify":
        tools.append(next(t for t in TOOL_SCHEMAS if t["name"] == "assess_ticket"))
    elif variant == "callers":
        tools.append(next(t for t in TOOL_SCHEMAS if t["name"] == "find_callers"))
    if variant == "agent_memory":
        tools.append(next(t for t in TOOL_SCHEMAS if t["name"] == "update_memory"))
    ask_user = ask_user or (lambda q: DEFAULT_USER_REPLY)
    budget = Budget(settings)
    totals = {"input_tokens": 0, "cached_tokens": 0, "output_tokens": 0, "reasoning_tokens": 0, "cost_usd": 0.0}

    tracer.log("run_start", system=variant, task_id=task_id, snapshot=snapshot.label, model=settings.model,
               reasoning_effort=settings.reasoning_effort, prompt_version=MEMORY_PROMPT_VERSION if variant == "agent_memory" else CONTRACT_PROMPT_VERSION if answer_contract else PROMPT_VERSION,
               settings=settings.to_dict(), ticket=ticket, system_prompt=system_prompt)

    items: list[dict] = [{"role": "user", "content": task_prompt(snapshot, ticket)}]
    evidence: list[tuple[str, int, int]] = []
    seen_lines: set = set()
    seen_calls: set = set()
    cached_observations = {}
    memory = {"open_questions": [], "claims": []}
    no_progress = 0
    nudges = 0
    gate_repairs = 0
    tool_choice: str | dict = "auto"
    assessment_pending = variant == "clarify"
    clarification_pending = False
    review_requested = False
    review_skipped = False
    if assessment_pending:
        tool_choice = {"type": "function", "name": "assess_ticket"}
    forced_why = None
    final = None
    clarification_asked = False
    clarification_unresolved = False
    stop_reason = None
    step = 0

    while final is None:
        step += 1
        if budget.elapsed() >= settings.max_wall_seconds:
            stop_reason = "wall_time"
            break
        reason = budget.exhausted()
        if reason and (tool_choice == "auto" or assessment_pending or clarification_pending):
            # Out of budget: the next call must be finish.
            tool_choice = {"type": "function", "name": "finish"}
            forced_why = reason
            items.append({"role": "user", "content": f"Budget exhausted ({reason}). Call finish now with what "
                                                     "you have, status 'partial' if evidence is missing."})
            tracer.log("controller", step=step, action="force_finish", why=reason)
        if budget.model_calls >= settings.max_model_calls:
            stop_reason = "model_call_budget_hard"
            break

        try:
            resp = call_model(settings, system_prompt, items, tools=tools, tool_choice=tool_choice,
                              deadline=budget.start + settings.max_wall_seconds)
        except LLMError as e:
            for ev in e.events:
                tracer.log("controller", step=step, **ev)
            stop_reason = llm_stop_reason(e)
            tracer.log("controller", step=step, action="cancelled_stop" if stop_reason == "cancelled" else "api_error_stop",
                       error=str(e), retryable=e.retryable)
            break
        budget.model_calls += 1
        for k in ("input_tokens", "cached_tokens", "output_tokens", "reasoning_tokens"):
            totals[k] += resp.usage[k]
        totals["cost_usd"] += resp.cost_usd
        for ev in resp.events:
            tracer.log("controller", step=step, **ev)

        decisions = []
        for c in resp.tool_calls:
            try:
                args = c.parsed_args()
            except ToolArgumentsError:
                args = {"_raw": c.arguments}
            decisions.append({"tool": c.name, "args": {k: v for k, v in args.items() if k != "reason"},
                              "reason": args.get("reason")})
        tracer.log("model_call", step=step, model_call=budget.model_calls, input_items=len(items),
                   usage=resp.usage, cost_usd=round(resp.cost_usd, 6), latency_s=resp.latency_s,
                   text=resp.text, decisions=decisions)
        items.extend(resp.output_items)

        if not resp.tool_calls:
            # The model answered in plain text instead of calling a tool.
            if nudges == 0 and resp.text:
                nudges += 1
                items.append({"role": "user", "content": "Use a tool to continue, or call finish to deliver "
                                                         "your answer. Do not answer in plain text."})
                tracer.log("controller", step=step, action="nudge_no_tool_call")
                continue
            final = {"answer": resp.text, "status": "partial", "reason": "model replied without calling finish"}
            stop_reason = "no_finish_call"
            break

        for call in resp.tool_calls:
            try:
                args = call.parsed_args()
            except ToolArgumentsError:
                obs, ok, kind = "ERROR: arguments must match the tool schema; correct them and retry.", False, "bad_args"
                tracer.log("tool_result", step=step, tool=call.name, ok=ok, error_kind=kind,
                           observation=obs, chars=len(obs), new_evidence=False)
                items.append({"type": "function_call_output", "call_id": call.call_id, "output": obs})
                continue

            if call.name not in {t["name"] for t in tools} or (
                    assessment_pending and forced_why is None and call.name != "assess_ticket") or (
                    clarification_pending and forced_why is None and call.name != "ask_user"):
                obs = "ERROR: use the tool required for the current decision phase."
                tracer.log("tool_result", step=step, tool=call.name, ok=False, error_kind="unavailable_tool",
                           observation=obs, chars=len(obs), new_evidence=False)
                items.append({"type": "function_call_output", "call_id": call.call_id, "output": obs})
                continue

            if call.name == "finish":
                if variant == "verify" and not review_requested:
                    if budget.model_calls < settings.max_model_calls and budget.elapsed() < settings.max_wall_seconds:
                        review_requested = True
                        obs = ("Review this draft against the source lines already observed. Check each code claim, "
                               "branch condition and example for contradictions; distinguish missing evidence from facts. "
                               "Remove unsupported claims and unrelated recommendations. Read more only if the remaining "
                               "budget permits, then call finish with the corrected final answer.\nDraft:\n" + args["answer"])
                        tracer.log("controller", step=step, action="claim_review_requested", draft=args["answer"])
                        items.append({"type": "function_call_output", "call_id": call.call_id, "output": obs})
                        break
                    review_skipped = True
                    tracer.log("controller", step=step, action="claim_review_skipped", why="budget")
                gate = check_answer(snapshot, args.get("answer", ""), evidence)
                problems = gate["invalid"] + [{"citation": c, "why": "lines not fully observed"} for c in gate["unobserved"]]
                if problems and gate_repairs < settings.max_gate_repairs and \
                        budget.model_calls < settings.max_model_calls - 1:
                    gate_repairs += 1
                    bad = "; ".join(f"{g['citation']} ({g['why']})" for g in problems)
                    obs = (f"Answer rejected by the citation check: {bad}. Fix or remove these citations "
                           "(read the code again if needed) and call finish again.")
                    tracer.log("gate", step=step, action="repair_requested", **gate)
                    items.append({"type": "function_call_output", "call_id": call.call_id, "output": obs})
                    break
                answer = args.get("answer", "")
                action = "pass"
                if problems:
                    answer = annotate_citations(answer, gate)
                    action = "annotated"
                tracer.log("gate", step=step, action=action, **gate)
                status = "partial" if problems or review_skipped else args["status"]
                if answer_contract and clarification_unresolved and status == "complete":
                    status = "needs_clarification"
                    answer += ("\n\nClarification remains unresolved: no usable developer reply was available. "
                               "Treat any proposed steps as conditional on the missing requirement.")
                final = {"answer": answer, "status": status, "reason": args.get("reason")}
                stop_reason = "finish" if forced_why is None else f"forced_finish:{forced_why}"
                break

            budget.tool_calls += 1
            key = (call.name, json.dumps({k: v for k, v in args.items() if k != "reason"}, sort_keys=True))
            repeated = key in seen_calls
            seen_calls.add(key)
            tracer.log("tool_call", step=step, tool=call.name, args={k: v for k, v in args.items() if k != "reason"},
                       reason=args.get("reason"), repeated=repeated)

            ok, kind, new, ev = True, None, 0, []
            if call.name == "assess_ticket":
                assessment_pending = False
                clarification_pending = args["decision"] == "ask"
                tool_choice = {"type": "function", "name": "ask_user"} if clarification_pending else "auto"
                obs = (f"Ask the developer now: {args['question']}" if clarification_pending else
                       "Assessment recorded. Investigate the ticket with repository tools.")
                tracer.log("controller", step=step, action="ticket_assessed", decision=args["decision"],
                           question=args["question"], reason=args["reason"])
                new = 1
            elif call.name == "update_memory":
                gates = [check_answer(snapshot, claim, evidence) for claim in args["claims"]]
                if any(not gate["n_citations"] or gate["invalid"] or gate["unobserved"] for gate in gates):
                    ok, kind = False, "unobserved_memory_citation"
                    obs = "Memory unchanged: each claim needs valid citations fully observed in this run."
                else:
                    updated = {"open_questions": args["open_questions"], "claims": args["claims"]}
                    new = int(updated != memory)
                    memory = updated
                    tracer.log("controller", step=step, action="memory_updated", **memory)
                    obs = "Memory updated. Citations identify observed lines, not verified semantic support."
            elif call.name == "ask_user":
                clarification_pending = False
                if forced_why is None:
                    tool_choice = "auto"
                if not answer_contract:
                    reply = ask_user(args.get("question", ""))
                    obs = f"Developer reply: {reply}"
                    new = 1
                elif clarification_asked:
                    obs = ("Clarification already requested. Do not ask again; finish with the available "
                           "evidence and state any unresolved requirement.")
                    ok, kind = False, "clarification_limit"
                else:
                    clarification_asked = True
                    reply = ask_user(args.get("question", ""))
                    clarification_unresolved = not reply or not reply.strip() or reply == DEFAULT_USER_REPLY
                    obs = ("No usable developer reply is available. Retain the missing requirement and "
                           "finish with needs_clarification or partial; do not assume it is resolved."
                           if clarification_unresolved else f"Developer reply: {reply}")
                    new = 0 if clarification_unresolved else 1
            elif call.name in REPO_TOOLS:
                if variant == "agent_memory" and key in cached_observations:
                    obs = f"Identical {call.name} already returned in step {cached_observations[key]}; its original observation remains above."
                elif budget.repo_chars >= settings.max_repo_chars:
                    break
                else:
                    tool_settings = replace(settings, max_observation_chars=max(1, min(
                        settings.max_observation_chars, settings.max_repo_chars - budget.repo_chars)))
                    fn_args = {k: v for k, v in args.items() if k != "reason"}
                    if call.name == "hybrid_search":
                        fn_args['rerank'] = variant == "agent_hybrid_rerank"
                    try:
                        obs, ev = REPO_TOOLS[call.name](snapshot, tool_settings, **fn_args)
                        evidence.extend(ev)
                        new = _new_lines(ev, seen_lines)
                        if obs.startswith("No ") and not ev:
                            kind = "empty_result"
                        if variant == "agent_memory" and call.name in {"read_lines", "search"}:
                            cached_observations[key] = step
                    except ToolError as e:
                        ok, kind, obs = False, e.kind, f"ERROR: {e}"
                    except TypeError as e:
                        ok, kind, obs = False, "bad_args", f"ERROR: bad arguments for {call.name}: {e}"
            else:
                ok, kind, obs = False, "unknown_tool", f"ERROR: unknown tool {call.name!r}"

            budget.repo_chars += len(obs) if call.name in REPO_TOOLS else 0
            no_progress = 0 if new else no_progress + 1
            obs_full = f"{snapshot.label} | {obs}\n{budget.status_line()}"
            tracer.log("tool_result", step=step, tool=call.name, ok=ok, error_kind=kind, observation=obs_full,
                       chars=len(obs), new_evidence=bool(new) and call.name != "update_memory",
                       new_lines=new if call.name != "update_memory" else 0, no_progress_streak=no_progress,
                       evidence=ev)
            items.append({"type": "function_call_output", "call_id": call.call_id, "output": obs_full})

        if final is None and no_progress >= settings.no_progress_limit and tool_choice == "auto":
            items.append({"role": "user", "content": (
                f"The last {no_progress} actions added no new evidence. Reassess: either try a clearly different "
                "search, or call finish (status 'partial' if something is still unknown).")})
            tracer.log("controller", step=step, action="no_progress_reassess", streak=no_progress)
            if no_progress >= 2 * settings.no_progress_limit:
                tool_choice = {"type": "function", "name": "finish"}
                forced_why = "no_progress"
                tracer.log("controller", step=step, action="force_finish", why="no_progress")

    if final is None:
        final = {"answer": "", "status": "partial", "reason": stop_reason}

    if assessment_pending or clarification_pending:
        final["status"] = "partial"
        tracer.log("controller", step=step, action="clarification_incomplete",
                   phase="assessment" if assessment_pending else "ask_user", why=stop_reason)
    if review_requested:
        if stop_reason == "finish" or (stop_reason or "").startswith("forced_finish:"):
            tracer.log("controller", step=step, action="claim_review_completed")
        else:
            tracer.log("controller", step=step, action="claim_review_incomplete", why=stop_reason)

    if stop_reason == "no_finish_call":
        gate = check_answer(snapshot, final["answer"], evidence)
        final["answer"] = annotate_citations(final["answer"], gate)
        tracer.log("gate", step=step, action="annotated", **gate)
    extra = {}
    if answer_contract:
        answerability = {"complete": "answerable", "needs_clarification": "needs_clarification",
                         "partial": "insufficient_evidence"}[final["status"]]
        extra["answerability"] = "needs_clarification" if clarification_unresolved else answerability
    tracer.log("final", answer=final["answer"], status=final["status"], stop_reason=stop_reason,
               model_reason=final.get("reason"), **extra)
    result_totals = {**totals, "cost_usd": round(totals["cost_usd"], 6), "model_calls": budget.model_calls,
                     "tool_calls": budget.tool_calls, "steps": step, "repo_tokens": budget.repo_chars // 4,
                     "latency_s": round(budget.elapsed(), 2)}
    tracer.log("run_end", stop_reason=stop_reason, totals=result_totals)
    if variant == "agent_memory":
        extra["memory"] = {**memory, "inspected_spans": evidence}
    return {"answer": final["answer"], "status": final["status"], "stop_reason": stop_reason, **extra,
            "evidence": evidence, "totals": result_totals}
