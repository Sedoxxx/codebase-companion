"""Command line entry point: `python -m companion <command>` (or `companion <command>`)."""

import argparse
import sys
import time
import uuid
from pathlib import Path

from .config import RESULTS_DIR, Settings
from .runner import SYSTEMS, VARIANTS
from .agent import DEFAULT_USER_REPLY
from .worker import run_cancellable
from .trace import format_trace, load_trace
from .tools import Snapshot


def _settings(args) -> Settings:
    s = Settings()
    if getattr(args, "model", None):
        s.model = args.model
    if getattr(args, "effort", None):
        s.reasoning_effort = args.effort
    if getattr(args, "judge_model", None):
        s.judge_model = args.judge_model
    if getattr(args, "timeout", None) is not None:
        s.max_wall_seconds = args.timeout
    # only the agent_escalate system reads these, other runs keep an empty extra dict
    if getattr(args, "escalation_model", None):
        s.extra["escalation_model"] = args.escalation_model
    if getattr(args, "max_run_usd", None) is not None:
        s.extra["max_run_usd"] = args.max_run_usd
    s.__post_init__()
    return s


def _default_trace(name: str) -> Path:
    return RESULTS_DIR / "runs" / f"{time.strftime('%Y%m%d-%H%M%S')}_{name}_{uuid.uuid4().hex}.jsonl"


def _print_progress(event: dict) -> None:
    if event['event'] == 'run_start':
        print(f"Snapshot: {event['snapshot']}", file=sys.stderr, flush=True)
    elif event['event'] == 'tool_result':
        state = 'ok' if event['ok'] else event.get('error_kind', 'error')
        print(f"Step {event.get('step', '?')}: {event['tool']} ({state}), "
              f"{event.get('new_lines', 0)} new source lines", file=sys.stderr, flush=True)


def _print_result(result: dict, trace_path: Path, source_root: Path | None = None) -> None:
    t = result["totals"]
    print(result["answer"] or "(no answer)")
    print("\n---")
    print(f"status={result['status']}  stop_reason={result['stop_reason']}")
    print(f"model calls={t['model_calls']}  tool calls={t['tool_calls']}  "
          f"tokens in/out={t['input_tokens']}/{t['output_tokens']}  cost=${t['cost_usd']:.4f}  time={t['latency_s']}s")
    if result.get("usage_complete") is False:
        print("Usage above covers observed completed calls only; in-flight charges are unknown.")
    print("Unknown: semantic correctness has not been independently reviewed.")
    if result['status'] != 'complete':
        print("Investigation is incomplete; check unresolved requirements and evidence in the answer.")
    spans = sorted(set(tuple(span) for span in result.get('evidence', [])))
    if spans:
        print("Inspected source ranges (observed evidence, not proof of a claim):")
        for path, start, end in spans:
            print(f"  {path}:{start}-{end}")
            if source_root is not None:
                target = (source_root / path).resolve()
                if source_root.resolve() in target.parents:
                    print(f"    {target.as_uri()}#L{start}")
    else:
        print("Inspected source ranges: none recorded.")
    print(f"trace: {trace_path}")


def cmd_ask(args) -> None:
    system = args.variant or args.system

    def on_question(question):
        print(f"\n[agent asks] {question}\nyour answer> ", end='', flush=True)

    pending = []
    def poll_reply():
        if sys.platform == 'win32':
            import msvcrt
            while msvcrt.kbhit():
                char = msvcrt.getwch()
                if char == '\x03':
                    raise KeyboardInterrupt
                if char in ('\r', '\n'):
                    print()
                    reply = ''.join(pending)
                    pending.clear()
                    return reply.strip() if system == "agent_contract" else reply or "No preference, use your best judgement."
                if char == '\b':
                    if pending:
                        pending.pop()
                elif char not in ('\x00', '\xe0'):
                    pending.append(char)
            return None
        import select
        if select.select([sys.stdin], [], [], 0)[0]:
            return sys.stdin.readline().strip() or ("" if system == "agent_contract" else "No preference, use your best judgement.")
        return None

    trace = Path(args.trace) if args.trace else _default_trace(f"{system}_ask_{args.repo}")
    source_root = Path(args.repo_path).resolve() if args.repo_path else Snapshot.load(args.repo).root
    print(f"Investigating {source_root} with {system}. Press Ctrl-C to cancel.", file=sys.stderr, flush=True)
    result, _ = run_cancellable(system, args.question, args.repo, _settings(args), trace,
                           on_question=on_question if sys.stdin.isatty() else None,
                           poll_reply=poll_reply if sys.stdin.isatty() else None, on_event=_print_progress,
                           repo_path=Path(args.repo_path) if args.repo_path else None)
    _print_result(result, trace, source_root)


def cmd_run(args) -> None:
    from .tasks import get_task

    task = get_task(args.task_id)
    system = args.variant or args.system
    trace = Path(args.trace) if args.trace else _default_trace(f"{system}_{task['id']}")
    reply = task.get("clarification") or (DEFAULT_USER_REPLY if system in VARIANTS or system == "agent_contract" else "No preference, use your best judgement.")
    source_root = Snapshot.load(task['repo']).root
    print(f"Investigating {task['id']} in {source_root} with {system}. Press Ctrl-C to cancel.",
          file=sys.stderr, flush=True)
    result, _ = run_cancellable(system, task["ticket"], task["repo"], _settings(args), trace,
                           user_reply=reply, task_id=task["id"], on_event=_print_progress)
    _print_result(result, trace, source_root)


def cmd_eval(args) -> None:
    from .evaluate import evaluate

    if not args.live:
        raise ValueError("evaluation makes paid calls; pass --live after declaring tasks and budget")
    evaluate(Path(args.out), _settings(args), systems=args.systems, runs=args.runs, task_set=args.tasks,
             workers=args.workers, only=args.only.split(",") if args.only else None, judge=not args.no_judge, mode=args.mode, allow_holdout=args.allow_holdout, release_dir=args.release_dir, judge_kind=args.judge_kind)


def cmd_report(args) -> None:
    from .report import write_report

    print(write_report(Path(args.out)))


def cmd_show(args) -> None:
    print(format_trace(load_trace(Path(args.trace), allow_partial=True), full=args.full))


def cmd_rescore(args) -> None:
    from .evaluate import rescore

    print(rescore(Path(args.source), Path(args.out)))


def cmd_replay(args):
    from .evaluate import replay
    print(replay(Path(args.source), Path(args.out)))


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="companion", description="Codebase Companion: read-only codebase agent")
    sub = p.add_subparsers(dest="command", required=True)

    def model_opts(sp, *, worker=False):
        if worker:
            sp.add_argument("--timeout", type=float, help="investigation deadline in seconds, including worker startup")
        sp.add_argument("--model", help="override the agent model (default gpt-6-luna)")
        sp.add_argument("--effort", choices=["none", "low", "medium", "high"], help="reasoning effort")
        sp.add_argument("--escalation-model", help="agent_escalate only: stronger model (default gpt-6.1-sol)")
        sp.add_argument("--max-run-usd", type=float, help="agent_escalate only: cost budget per run (default 0.10)")

    a = sub.add_parser("ask", help="investigate your own question on a snapshot")
    a.add_argument("question")
    a.add_argument("--repo", default="requests", choices=["requests", "flask"])
    a.add_argument("--repo-path", help="Git repository root: read a frozen copy of tracked working-tree text")
    a.add_argument("--system", default="agent", choices=SYSTEMS)
    a.add_argument("--variant", choices=VARIANTS, help="agent mechanism (overrides --system)")
    a.add_argument("--trace", help="where to write the JSONL trace")
    model_opts(a, worker=True)
    a.set_defaults(func=cmd_ask)

    r = sub.add_parser("run", help="run one task from data/tasks by id (e.g. R01)")
    r.add_argument("task_id")
    r.add_argument("--system", default="agent", choices=SYSTEMS)
    r.add_argument("--variant", choices=VARIANTS, help="agent mechanism (overrides --system)")
    r.add_argument("--trace")
    model_opts(r, worker=True)
    r.set_defaults(func=cmd_run)

    e = sub.add_parser("eval", help="run the evaluation on the frozen task sample")
    e.add_argument("--out", default=str(RESULTS_DIR / "m2-eval"))
    e.add_argument("--systems", nargs="+", default=["agent", "retrieval", "closed_book"], choices=SYSTEMS)
    e.add_argument("--runs", type=int, default=1, help="repetitions per task and system")
    e.add_argument("--tasks", default="eval", choices=["eval", "dev", "contract-dev", "contract-holdout"])
    e.add_argument("--release-dir", help="separate immutable contract release directory")
    e.add_argument("--allow-holdout", action="store_true", help="explicitly authorize the frozen holdout split")
    e.add_argument("--live", action="store_true", help="opt in to paid agent/judge execution")
    e.add_argument("--mode", choices=["live", "judge"], default="live", help="judge only never reruns agents")
    e.add_argument("--only", help="comma separated task ids")
    e.add_argument("--workers", type=int, default=4)
    e.add_argument("--no-judge", action="store_true", help="skip the LLM judge")
    e.add_argument("--judge-model")
    e.add_argument("--judge-kind", choices=["legacy", "contract"], default="legacy", help="separate contract label rubric; legacy M2 grading is unchanged")
    model_opts(e, worker=True)
    e.set_defaults(func=cmd_eval)

    rp = sub.add_parser("report", help="rebuild summary.md from an eval folder")
    rp.add_argument("--out", default=str(RESULTS_DIR / "m2-eval"))
    rp.set_defaults(func=cmd_report)

    rs = sub.add_parser('rescore', help='recompute deterministic metrics into a new folder; no API calls')
    rs.add_argument('--source', required=True, help='saved evaluation folder')
    rs.add_argument('--out', required=True, help='new destination folder; must not already exist')
    rs.set_defaults(func=cmd_rescore)

    replay = sub.add_parser("replay", help="copy saved attempts and rebuild report; no API calls")
    replay.add_argument("--source", required=True)
    replay.add_argument("--out", required=True)
    replay.set_defaults(func=cmd_replay)

    s = sub.add_parser("show", help="pretty-print a trace file")
    s.add_argument("trace")
    s.add_argument("--full", action="store_true", help="do not shorten long fields")
    s.set_defaults(func=cmd_show)

    args = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252
    args.func(args)


if __name__ == "__main__":
    main()
