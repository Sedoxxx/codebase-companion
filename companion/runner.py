"""One place that runs any system (agent or baseline) on one ticket and writes its trace."""

from pathlib import Path
from typing import Callable

from .agent import DEFAULT_USER_REPLY, run_agent
from .baseline import run_closed_book, run_retrieval_baseline
from .config import Settings
from .llm import client_session
from .tools import Snapshot
from .trace import Tracer

VARIANTS = ("agent", "clarify", "callers", "verify")
SYSTEMS = ("agent", "retrieval", "closed_book", "agent_ranked", "agent_contract", "agent_navigation", "agent_memory", "agent_hybrid", "agent_hybrid_rerank", *VARIANTS[1:], "agent_escalate")


def scripted_user(task: dict) -> Callable[[str], str]:
    """In evaluation the developer is simulated: ambiguous tasks have a fixed reply."""
    reply = task.get("clarification") or DEFAULT_USER_REPLY
    return lambda question: reply


def run_system(system: str, ticket: str, repo: str, settings: Settings, trace_path: Path | None,
               ask_user: Callable[[str], str] | None = None, task_id: str | None = None, repo_path: Path | None = None, *, _event_sink=None, _snapshot=None) -> tuple[dict, Tracer]:
    snapshot = _snapshot or (Snapshot.from_path(repo_path, max_file_bytes=settings.max_file_bytes) if repo_path is not None else Snapshot.load(repo))
    snapshot.max_file_bytes = settings.max_file_bytes
    tracer = Tracer(trace_path, variant=system, event_sink=_event_sink)
    with client_session(settings):
        if system in VARIANTS or system in {"agent_ranked", "agent_contract", "agent_navigation", "agent_memory", "agent_hybrid", "agent_hybrid_rerank"}:
            result = run_agent(ticket, snapshot, settings, tracer, ask_user=ask_user, task_id=task_id,
                               variant=system, ranked_tools=system == "agent_ranked",
                               answer_contract=system == "agent_contract")
        elif system == "agent_escalate":
            result = _run_escalating(ticket, snapshot, settings, tracer, ask_user, task_id)
        elif system == "retrieval":
            result = run_retrieval_baseline(ticket, snapshot, settings, tracer, task_id=task_id)
        elif system == "closed_book":
            result = run_closed_book(ticket, snapshot, settings, tracer, task_id=task_id)
        else:
            raise ValueError(f"unknown system {system!r}, choose from {SYSTEMS}")
    return result, tracer


def _run_escalating(ticket, snapshot, settings, tracer, ask_user, task_id):
    """Run the normal agent, then decide in code whether a stronger model reruns the ticket."""
    from . import escalation

    first = run_agent(ticket, snapshot, settings, tracer, ask_user=ask_user, task_id=task_id, variant="agent_escalate")
    decision = escalation.decide(first, tracer.events, snapshot, settings)
    tracer.log("controller", step=first["totals"]["steps"], action="escalation_decision", **decision)
    if not decision["escalate"]:
        return {**first, "escalation": {**decision, "first_status": first["status"]}}
    second = run_agent(ticket, snapshot, escalation.stronger(settings, decision["model"]), tracer,
                       ask_user=ask_user, task_id=task_id, variant="agent_escalate")
    return escalation.combine(first, second, decision)
