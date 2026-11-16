"""Optional escalation: rerun a ticket with a stronger model when cheap checks say the first answer is weak.

The rule only uses signals the run already has (status, stop reason, citation gate),
so the decision is free and every decision is logged with an explicit reason.
Routing is opt in through the agent_escalate system and is off by default, see
docs/escalation.md for the measured trial.
"""

from dataclasses import replace

from .citations import parse_citations
from .budget import RATES
from .config import Settings

DEFAULT_MODEL = "gpt-6.1-sol"
DEFAULT_MAX_RUN_USD = 0.10
# token counts of the second run are unknown before it starts, so price the first
# run at the stronger rates and add a margin
ESTIMATE_MARGIN = 1.5
INFRA_STOPS = {"api_error", "cancelled", "wall_time"}


def escalation_settings(settings: Settings) -> tuple[str, float]:
    model = settings.extra.get("escalation_model", DEFAULT_MODEL)
    max_run_usd = float(settings.extra.get("max_run_usd", DEFAULT_MAX_RUN_USD))
    # only models the budget controller can price are allowed
    if model not in RATES:
        raise ValueError(f"no price for escalation model {model!r}")
    if not max_run_usd > 0:
        raise ValueError("max_run_usd must be positive")
    return model, max_run_usd


def estimate_cost(totals: dict, model: str) -> float:
    p_in, p_cached, p_out = (float(x) for x in RATES[model])
    uncached = max(totals["input_tokens"] - totals["cached_tokens"], 0)
    raw = (uncached * p_in + totals["cached_tokens"] * p_cached + totals["output_tokens"] * p_out) / 1_000_000
    return raw * ESTIMATE_MARGIN


def decide(result: dict, events: list[dict], snapshot, settings: Settings) -> dict:
    """Return {"escalate": bool, "reason": str, ...} for one finished first run."""
    model, max_run_usd = escalation_settings(settings)
    stop, status = str(result.get("stop_reason")), result.get("status")
    valid = [c for c in parse_citations(result.get("answer") or "") if snapshot.check_ref(c.path, c.start, c.end)[0]]
    gate_annotated = any(e["event"] == "gate" and e.get("action") == "annotated" for e in events)

    if stop in INFRA_STOPS:
        trigger, reason = None, f"infrastructure stop ({stop}), a stronger model would not fix it"
    elif status == "needs_clarification":
        trigger, reason = None, "the agent asked for clarification, a stronger model cannot answer for the developer"
    elif stop.startswith("forced_finish"):
        trigger, reason = "forced_finish", "a budget ran out before the agent chose to finish"
    elif status == "partial":
        trigger, reason = "partial", "the agent marked its own answer as partial"
    elif gate_annotated:
        trigger, reason = "invalid_citations", "citations were still invalid after the repair round"
    elif not valid:
        trigger, reason = "no_valid_citation", "the answer has no valid citation"
    else:
        trigger, reason = None, "the first answer passed every cheap check"

    first_cost = result["totals"].get("cost_usd")
    estimate = estimate_cost(result["totals"], model)
    decision = {"escalate": False, "trigger": trigger, "reason": reason, "model": model,
                "first_cost_usd": first_cost, "estimated_cost_usd": round(estimate, 6), "max_run_usd": max_run_usd}
    if trigger is None:
        return decision
    if first_cost is None:
        decision["reason"] = f"{reason}, but the first run cost is unknown so the run budget cannot be checked"
        return decision
    if first_cost + estimate > max_run_usd:
        decision["reason"] = (f"{reason}, but ${first_cost + estimate:.4f} would exceed the "
                              f"${max_run_usd:.2f} run budget")
        return decision
    decision["escalate"] = True
    return decision


def stronger(settings: Settings, model: str) -> Settings:
    return replace(settings, model=model, extra=dict(settings.extra))


def combine(first: dict, second: dict, decision: dict) -> dict:
    """Totals cover both runs, the answer and status come from the escalated run."""
    totals = {}
    for key, value in first["totals"].items():
        other = second["totals"].get(key)
        if isinstance(value, (int, float)) and isinstance(other, (int, float)):
            totals[key] = round(value + other, 6) if isinstance(value, float) else value + other
        else:
            totals[key] = None if value is None or other is None else value
    return {**second, "evidence": first["evidence"] + second["evidence"], "totals": totals,
            "escalation": {**decision, "first_answer": first["answer"], "first_status": first["status"],
                           "first_stop_reason": first["stop_reason"], "first_totals": first["totals"]}}
