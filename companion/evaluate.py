"""Run systems over the frozen task sample, score every run, and write a report.

Output folder layout:
    config.json          settings, task file hash, git commit
    traces/<system>/<task>__r<k>.jsonl
    runs.jsonl           one row per run: deterministic metrics + cost
    judgments.jsonl      one row per run: LLM judge scores
    summary.md, per_task.csv
Re-running the same command skips runs that already have a row (resume after a crash).
"""

import json
import shutil
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .config import Settings
from .experiment import ensure_config, experiment_config, experiment_lock
from .judge import judge_answer
from .llm import budget_diagnostics
from .metrics import compute_metrics
from .report import _latest, write_report
from .runner import run_system, scripted_user
from .tasks import load_tasks
from .tools import Snapshot
from .trace import load_trace

_lock = threading.Lock()


def _append(path: Path, row: dict) -> None:
    with _lock, path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _read_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _one_run(out: Path, settings: Settings, system: str, task: dict, k: int) -> dict:
    trace_path = out / "traces" / system / f"{task['id']}__r{k}_{uuid.uuid4().hex}.jsonl"
    snapshot = Snapshot.load(task["repo"])
    events = []
    try:
        result, tracer = run_system(system, task["ticket"], task["repo"], settings, trace_path,
                                    ask_user=scripted_user(task), task_id=task["id"])
        events = tracer.events
        metrics = compute_metrics(task, result, events, snapshot)
        error = result['stop_reason'] if result['stop_reason'] in {'api_error', 'wall_time', 'cancelled'} else None
        retryable = any(e.get('retryable') for e in tracer.events if e.get('action') == 'api_error_stop')
    except Exception as e:  # keep the evaluation going, record the crash
        result, metrics, error = {"answer": ""}, {}, f"{type(e).__name__}: {e}"
        retryable = False
        traceback.print_exc()
        if trace_path.exists():
            events = load_trace(trace_path)
    diagnostics = budget_diagnostics(events)
    if diagnostics['settled_cost_usd'] is not None:
        metrics['cost_usd'] = diagnostics['settled_cost_usd']
    return {"system": system, "variant": system, "task_id": task["id"], "run": k, "repo": task["repo"], "category": task["category"],
            "trace": trace_path.relative_to(out).as_posix(), "error": error, "retryable": retryable, "answer": result.get("answer", ""),
            **metrics, **({"escalation": result["escalation"]} if "escalation" in result else {}),
            "reserved_usd": diagnostics["reserved_usd"],
            "uncertain_reservations": diagnostics["uncertain_reservations"]}


def evaluate(out: Path, settings: Settings, systems: list[str], runs: int = 1, task_set: str = "eval",
             workers: int = 4, only: list[str] | None = None, judge: bool = True) -> None:
    if runs < 1 or workers < 1:
        raise ValueError('runs and workers must be positive')
    if not systems or len(set(systems)) != len(systems):
        raise ValueError('systems must be nonempty and unique')
    from .runner import SYSTEMS
    if any(s not in SYSTEMS for s in systems):
        raise ValueError('unknown evaluation system')
    with experiment_lock(out):
        _evaluate(out, settings, systems, runs, task_set, workers, only, judge)


def _evaluate(out, settings, systems, runs, task_set, workers, only, judge):
    tasks = load_tasks(task_set)
    if only:
        unknown = set(only) - {t['id'] for t in tasks}
        if unknown:
            raise ValueError(f'unknown task IDs: {sorted(unknown)}')
        tasks = [t for t in tasks if t["id"] in only]
    if not tasks:
        raise ValueError('no tasks selected')
    config = experiment_config(settings, systems, runs, task_set, tasks)
    ensure_config(out, config)

    runs_path, judg_path = out / "runs.jsonl", out / "judgments.jsonl"
    previous = _latest(_read_rows(runs_path))
    # Successful attempts are immutable; transient failures may be retried on resume.
    done = {key for key, row in previous.items() if not row.get('error') or not row.get('retryable', True)}
    jobs = [(s, t, k) for k in range(1, runs + 1) for t in tasks for s in systems if (s, t["id"], k) not in done]
    print(f"{len(jobs)} runs to do ({len(done)} already done)", flush=True)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_one_run, out, settings, s, t, k): (s, t["id"], k) for s, t, k in jobs}
        for i, f in enumerate(as_completed(futures), 1):
            row = f.result()
            row['source_sha256'] = config['source_sha256']
            row['experiment_fingerprint'] = config['fingerprint']
            row['git_commit'] = config['git_commit']
            row['attempt_id'] = Path(row['trace']).stem
            _append(runs_path, row)
            cost = row.get('cost_usd')
            cost_text = f"known ${cost:.4f}" if cost is not None else "cost unknown"
            print(f"[{i}/{len(jobs)}] {row['system']:<11} {row['task_id']} r{row['run']}  "
                  f"loc={row.get('localization')} cites={row.get('n_citations')} "
                  f"{cost_text} {row.get('latency_s')}s {row['error'] or ''}", flush=True)

    if judge:
        by_id = {t["id"]: t for t in tasks}
        judged = {(r['system'], r['task_id'], r['run'], r.get('attempt_id'))
                  for r in _latest(_read_rows(judg_path)).values() if not r.get('error')}
        todo = [r for r in _latest(_read_rows(runs_path)).values()
                if not r.get("error") and r["task_id"] in by_id and (r["system"], r["task_id"], r["run"], r.get("attempt_id")) not in judged]
        print(f"judging {len(todo)} answers with {settings.judge_model}")

        def _judge(row):
            key = {"system": row["system"], "variant": row["system"], "task_id": row["task_id"], "run": row["run"], "attempt_id": row.get("attempt_id")}
            try:
                return {**key, **judge_answer(by_id[row["task_id"]], row["answer"], Snapshot.load(row["repo"]),
                                              settings), "error": None}
            except Exception as e:
                diagnostics = budget_diagnostics(getattr(e, 'events', []))
                return {**key, "error": f"{type(e).__name__}: {e}",
                        "judge_cost_usd": diagnostics['settled_cost_usd'],
                        "reserved_usd": diagnostics['reserved_usd'],
                        "uncertain_reservations": diagnostics['uncertain_reservations']}

        with ThreadPoolExecutor(max_workers=workers) as pool:
            for f in as_completed([pool.submit(_judge, r) for r in todo]):
                _append(judg_path, f.result())

    print(write_report(out, locked=True))


def rescore(out: Path, destination: Path) -> str:
    """Rescore an archival experiment into a new directory, preserving the originals."""
    if out.resolve() == destination.resolve() or out.resolve() in destination.resolve().parents:
        raise ValueError('rescore destination must be outside the source experiment')
    with experiment_lock(out):
        if destination.exists():
            raise FileExistsError('rescore destination already exists; choose a new directory')
        shutil.copytree(out, destination, ignore=shutil.ignore_patterns('.evaluation.lock'))
    with experiment_lock(destination):
        _rescore(destination)
        return write_report(destination, locked=True)


def _rescore(out: Path) -> None:
    """Recompute deterministic metrics from saved traces (e.g. after fixing a metric)."""
    tasks = {t["id"]: t for t in load_tasks("eval") + load_tasks("dev")}
    rows = _read_rows(out / "runs.jsonl")
    new_rows = []
    for r in rows:
        if r.get("error"):
            new_rows.append(r)
            continue
        events = load_trace(out / r["trace"])
        final = next(e for e in events if e["event"] == "final")
        end = next(e for e in events if e["event"] == "run_end")
        task = tasks[r["task_id"]]
        snapshot = Snapshot.load(task['repo'])
        # Legacy search traces marked a whole line seen even when only its prefix was shown.
        # Remove that evidence; a later read_lines can still supply complete coverage.
        for e in events:
            if e.get('event') == 'tool_result' and e.get('tool') == 'search':
                e['evidence'] = [ev for ev in e.get('evidence', [])
                                 if len(snapshot.lines(ev[0])[ev[1] - 1].strip()) <= 160]
        evidence = [ev for e in events if e["event"] == "tool_result" for ev in e.get("evidence", [])]
        result = {"answer": final["answer"], "status": final["status"], "stop_reason": final["stop_reason"],
                  "evidence": evidence, "totals": end["totals"]}
        r.update(compute_metrics(task, result, events, snapshot))
        new_rows.append(r)
    target = out / "runs.rescored.tmp"
    target.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in new_rows),
                                    encoding="utf-8")
    target.replace(out / "runs.jsonl")
    from .experiment import provenance
    (out / 'rescore.json').write_text(json.dumps({
        'method': 'full interval coverage; truncated legacy search lines excluded',
        'source': provenance(), 'preserves_original_traces_and_judgments': True,
    }, indent=2), encoding='utf-8')
