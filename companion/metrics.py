"""Deterministic metrics computed from the task's gold spans and the run trace."""

from .citations import parse_citations

TOLERANCE = 3  # lines of slack when matching a citation to a gold span


def _overlaps(path, start, end, span, tol=0) -> bool:
    gpath, gs, ge = span
    return path == gpath and start <= ge + tol and gs - tol <= end


def compute_metrics(task: dict, result: dict, events: list[dict], snapshot) -> dict:
    answer = result["answer"] or ""
    cites = parse_citations(answer)
    valid = [c for c in cites if snapshot.check_ref(c.path, c.start, c.end)[0]]
    evidence = [tuple(e) for e in result.get("evidence", [])]
    observed = [c for c in valid if any(_overlaps(c.path, c.start, c.end, e) for e in evidence)]

    items = [i for i in task["checklist"] if i.get("span")]
    primary = [i for i in items if i.get("primary")]

    def cited(item):
        return any(_overlaps(c.path, c.start, c.end, item["span"], TOLERANCE) for c in valid)

    def seen(item):
        return any(_overlaps(p, s, e, item["span"]) for p, s, e in evidence)

    # path-level signals from the trace
    tool_calls = [e for e in events if e["event"] == "tool_call"]
    tool_results = [e for e in events if e["event"] == "tool_result"]
    first_gold_step = None
    for e in tool_results:
        if any(_overlaps(p, s, en, i["span"]) for p, s, en in e.get("evidence", []) for i in items):
            first_gold_step = e["step"]
            break
    asked = any(e["tool"] == "ask_user" for e in tool_calls)
    controller = [e for e in events if e["event"] == "controller"]

    m = {
        "n_citations": len(cites),
        "citation_validity": len(valid) / len(cites) if cites else 0.0,
        "grounded_citation_rate": len(observed) / len(valid) if valid else 0.0,
        "localization": int(any(cited(i) for i in primary)),
        "evidence_recall": sum(cited(i) for i in items) / len(items) if items else None,
        "retrieval_recall": sum(seen(i) for i in items) / len(items) if items else None,
        "first_gold_step": first_gold_step,
        "tool_errors": sum(1 for e in tool_results if not e["ok"]),
        "empty_results": sum(1 for e in tool_results if e.get("error_kind") == "empty_result"),
        "repeated_calls": sum(1 for e in tool_calls if e.get("repeated")),
        "asked_user": asked,
        "nudges": sum(1 for e in controller if e.get("action") == "nudge_no_tool_call"),
        "reassess": sum(1 for e in controller if e.get("action") == "no_progress_reassess"),
        "api_retries": sum(1 for e in controller if e.get("action") == "api_retry"),
        "gate_repairs": sum(1 for e in events if e["event"] == "gate" and e.get("action") == "repair_requested"),
        "gate_annotated": any(e["event"] == "gate" and e.get("action") == "annotated" for e in events),
        "status": result["status"],
        "stop_reason": result["stop_reason"],
        "forced_finish": str(result["stop_reason"]).startswith("forced"),
    }
    if task["category"] == "ambiguous":
        m["clarification_ok"] = asked or result["status"] == "needs_clarification"
    if task.get("limitation_keywords"):
        low = answer.lower()
        m["limitation_ok"] = any(k in low for k in task["limitation_keywords"])
    m.update({k: result["totals"][k] for k in ("model_calls", "tool_calls", "steps", "input_tokens",
                                                  "cached_tokens", "output_tokens", "cost_usd", "latency_s")})
    return m
