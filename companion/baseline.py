"""Stage 0 baselines without a loop.

- retrieval: one call proposes up to 4 queries, code retrieves and ranks excerpts,
  one call writes the answer (the "one-stage retrieval" baseline from M1).
- closed_book: a single call with no repository access at all.
"""

import json
import re
import time
from collections import defaultdict

from .citations import annotate_citations, check_answer
from .config import Settings
from .llm import LLMError, call_model, stop_reason
from .prompts import (BASELINE_ANSWER_SYSTEM, BASELINE_QUERY_SYSTEM, CLOSED_BOOK_SYSTEM, PROMPT_VERSION,
                      task_prompt)
from .tools import Snapshot, ToolError, search
from .trace import Tracer

WINDOW = 15  # lines of context on each side of a hit
QUERY_FORMAT = {
    "type": "json_schema",
    "name": "queries",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {"queries": {"type": "array", "items": {"type": "string"}}},
        "required": ["queries"],
        "additionalProperties": False,
    },
}


class _Run:
    """Small helper that records model calls the same way the agent does."""

    def __init__(self, settings: Settings, tracer: Tracer):
        self.settings, self.tracer = settings, tracer
        self.start = time.perf_counter()
        self.totals = {"input_tokens": 0, "cached_tokens": 0, "output_tokens": 0, "reasoning_tokens": 0,
                       "cost_usd": 0.0}
        self.model_calls = 0
        self.tool_calls = 0
        self.repo_chars = 0

    def call(self, step: int, instructions: str, items: list, **kw):
        resp = call_model(self.settings, instructions, items,
                          deadline=self.start + self.settings.max_wall_seconds, **kw)
        self.model_calls += 1
        for k in ("input_tokens", "cached_tokens", "output_tokens", "reasoning_tokens"):
            self.totals[k] += resp.usage[k]
        self.totals["cost_usd"] += resp.cost_usd
        for ev in resp.events:
            self.tracer.log("controller", step=step, **ev)
        self.tracer.log("model_call", step=step, model_call=self.model_calls, input_items=len(items),
                        usage=resp.usage, cost_usd=round(resp.cost_usd, 6), latency_s=resp.latency_s,
                        text=resp.text, decisions=[])
        return resp

    def finish(self, answer: str, stop_reason: str, evidence: list, snapshot: Snapshot, steps: int, require_observed: bool = True) -> dict:
        gate = check_answer(snapshot, answer, evidence)
        if not require_observed:
            gate['unobserved'] = []  # Closed-book intentionally has no repository observations.
        problems = gate['invalid'] or gate['unobserved']
        answer = annotate_citations(answer, gate)
        status = "complete" if answer and not problems else "partial"
        self.tracer.log("gate", step=steps, action="annotated" if problems else "pass", **gate)
        self.tracer.log("final", answer=answer, status=status, stop_reason=stop_reason, model_reason=None)
        totals = {**self.totals, "cost_usd": round(self.totals["cost_usd"], 6), "model_calls": self.model_calls,
                  "tool_calls": self.tool_calls, "steps": steps,
                  "repo_tokens": self.repo_chars // 4,
                  "latency_s": round(time.perf_counter() - self.start, 2)}
        self.tracer.log("run_end", stop_reason=stop_reason, totals=totals)
        return {"answer": answer, "status": status, "stop_reason": stop_reason,
                "evidence": evidence, "totals": totals}


def _terms(queries: list[str]) -> set[str]:
    return {t.lower() for q in queries for t in re.split(r"\W+", q) if len(t) > 2}


def retrieve(snapshot: Snapshot, settings: Settings, queries: list[str]) -> tuple[list, list]:
    """Search every query, rank hits by query-term overlap, and cut excerpt windows
    around the best hits until the repo-text budget is used."""
    hits = []
    for q in queries[:4]:
        try:
            _, ev = search(snapshot, settings, q)
        except ToolError:
            continue
        hits.extend((p, line) for p, line, _ in ev)
    terms = _terms(queries)

    def score(hit):
        p, line = hit
        text = snapshot.lines(p)[line - 1].lower()
        return (-sum(t in text for t in terms), p, line)  # stable tie-break by path and line

    ranked = sorted(set(hits), key=score)
    windows = defaultdict(list)
    used = 0
    for p, line in ranked:
        n = len(snapshot.lines(p))
        s, e = max(1, line - WINDOW), min(n, line + WINDOW)
        cost = sum(len(snapshot.lines(p)[i - 1]) + 8 for i in range(s, e + 1))
        if used + cost > settings.max_repo_chars:
            continue
        windows[p].append([s, e])
        used += cost

    excerpts, evidence = [], []
    for p, ranges in windows.items():
        ranges.sort()
        merged = [ranges[0]]
        for s, e in ranges[1:]:
            if s <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], e)
            else:
                merged.append([s, e])
        for s, e in merged:
            lines = snapshot.lines(p)
            body = "\n".join(f"{i:>5}| {lines[i - 1]}" for i in range(s, e + 1))
            excerpts.append(f"--- {p} lines {s}-{e}\n{body}")
            evidence.append((p, s, e))
    return excerpts, evidence


def run_retrieval_baseline(ticket: str, snapshot: Snapshot, settings: Settings, tracer: Tracer,
                           task_id: str | None = None) -> dict:
    tracer.log("run_start", system="retrieval", task_id=task_id, snapshot=snapshot.label, model=settings.model,
               reasoning_effort=settings.reasoning_effort, prompt_version=PROMPT_VERSION,
               settings=settings.to_dict(), ticket=ticket, system_prompt=BASELINE_ANSWER_SYSTEM)
    run = _Run(settings, tracer)
    try:
        r1 = run.call(1, BASELINE_QUERY_SYSTEM, [{"role": "user", "content": task_prompt(snapshot, ticket)}],
                      text_format=QUERY_FORMAT)
        try:
            queries = json.loads(r1.text)["queries"][:4]
        except (json.JSONDecodeError, KeyError, TypeError):
            queries = []
            tracer.log("controller", step=1, action="bad_query_json", text=r1.text[:300])

        excerpts, evidence = retrieve(snapshot, settings, queries)
        run.tool_calls = len(queries)
        run.repo_chars = sum(len(x) for x in excerpts)
        obs = "\n\n".join(excerpts) if excerpts else "(no excerpts found)"
        tracer.log("tool_call", step=2, tool="retrieve", args={"queries": queries}, reason="fixed retrieval stage",
                   repeated=False)
        tracer.log("tool_result", step=2, tool="retrieve", ok=True, error_kind=None if excerpts else "empty_result",
                   observation=obs, chars=len(obs), new_evidence=bool(excerpts), new_lines=0, no_progress_streak=0,
                   evidence=evidence)

        content = f"{task_prompt(snapshot, ticket)}\n\nRetrieved excerpts:\n\n{obs}"
        r2 = run.call(3, BASELINE_ANSWER_SYSTEM, [{"role": "user", "content": content}])
        return run.finish(r2.text, "single_pass", evidence, snapshot, steps=3)
    except LLMError as e:
        for ev in e.events:
            tracer.log("controller", step=0, **ev)
        reason = stop_reason(e)
        tracer.log("controller", step=0, action="cancelled_stop" if reason == "cancelled" else "api_error_stop",
                   error=str(e), retryable=e.retryable)
        return run.finish("", reason, [], snapshot, steps=0)


def run_closed_book(ticket: str, snapshot: Snapshot, settings: Settings, tracer: Tracer,
                    task_id: str | None = None) -> dict:
    tracer.log("run_start", system="closed_book", task_id=task_id, snapshot=snapshot.label, model=settings.model,
               reasoning_effort=settings.reasoning_effort, prompt_version=PROMPT_VERSION,
               settings=settings.to_dict(), ticket=ticket, system_prompt=CLOSED_BOOK_SYSTEM)
    run = _Run(settings, tracer)
    try:
        r = run.call(1, CLOSED_BOOK_SYSTEM, [{"role": "user", "content": task_prompt(snapshot, ticket)}])
        return run.finish(r.text, "single_pass", [], snapshot, steps=1, require_observed=False)
    except LLMError as e:
        for ev in e.events:
            tracer.log("controller", step=0, **ev)
        reason = stop_reason(e)
        tracer.log("controller", step=0, action="cancelled_stop" if reason == "cancelled" else "api_error_stop",
                   error=str(e), retryable=e.retryable)
        return run.finish("", reason, [], snapshot, steps=0)
