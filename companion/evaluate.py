"""Run systems over the frozen task sample, score every run, and write a report.

Output folder layout:
    config.json          settings, task file hash, git commit
    traces/<system>/<task>__r<k>.jsonl
    runs.jsonl           one row per run: deterministic metrics + cost
    judgments.jsonl      one row per run: LLM judge scores
    summary.md, per_task.csv
Re-running the same command skips runs that already have a row (resume after a crash).
"""

import hashlib
import json
import subprocess
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .config import TASK_DIR, Settings
from .judge import judge_answer
from .metrics import compute_metrics
from .report import write_report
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


def _git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return None


def _one_run(out: Path, settings: Settings, system: str, task: dict, k: int) -> dict:
    trace_path = out / "traces" / system / f"{task['id']}__r{k}.jsonl"
    snapshot = Snapshot.load(task["repo"])
    try:
        result, tracer = run_system(system, task["ticket"], task["repo"], settings, trace_path,
                                    ask_user=scripted_user(task), task_id=task["id"])
        metrics = compute_metrics(task, result, tracer.events, snapshot)
        error = None
    except Exception as e:  # keep the evaluation going, record the crash
        result, metrics, error = {"answer": ""}, {}, f"{type(e).__name__}: {e}"
        traceback.print_exc()
    return {"system": system, "task_id": task["id"], "run": k, "repo": task["repo"], "category": task["category"],
            "trace": trace_path.relative_to(out).as_posix(), "error": error, "answer": result.get("answer", ""),
            **metrics}


def evaluate(out: Path, settings: Settings, systems: list[str], runs: int = 1, task_set: str = "eval",
             workers: int = 4, only: list[str] | None = None, judge: bool = True) -> None:
    out.mkdir(parents=True, exist_ok=True)
    tasks = load_tasks(task_set)
    if only:
        tasks = [t for t in tasks if t["id"] in only]
    task_file = TASK_DIR / f"{task_set}_tasks.json"
    (out / "config.json").write_text(json.dumps({
        "settings": settings.to_dict(),
        "systems": systems,
        "runs": runs,
        "task_set": task_set,
        "task_file_sha256": hashlib.sha256(task_file.read_bytes()).hexdigest(),
        "n_tasks": len(tasks),
        "git_commit": _git_commit(),
    }, indent=2), encoding="utf-8")

    runs_path, judg_path = out / "runs.jsonl", out / "judgments.jsonl"
    done = {(r["system"], r["task_id"], r["run"]) for r in _read_rows(runs_path) if not r.get("error")}
    jobs = [(s, t, k) for k in range(1, runs + 1) for t in tasks for s in systems if (s, t["id"], k) not in done]
    print(f"{len(jobs)} runs to do ({len(done)} already done)", flush=True)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_one_run, out, settings, s, t, k): (s, t["id"], k) for s, t, k in jobs}
        for i, f in enumerate(as_completed(futures), 1):
            row = f.result()
            _append(runs_path, row)
            print(f"[{i}/{len(jobs)}] {row['system']:<11} {row['task_id']} r{row['run']}  "
                  f"loc={row.get('localization')} cites={row.get('n_citations')} "
                  f"${row.get('cost_usd', 0):.4f} {row.get('latency_s')}s {row['error'] or ''}", flush=True)

    if judge:
        by_id = {t["id"]: t for t in tasks}
        judged = {(r["system"], r["task_id"], r["run"]) for r in _read_rows(judg_path) if not r.get("error")}
        todo = [r for r in _read_rows(runs_path)
                if not r.get("error") and r["task_id"] in by_id and (r["system"], r["task_id"], r["run"]) not in judged]
        print(f"judging {len(todo)} answers with {settings.judge_model}")

        def _judge(row):
            key = {"system": row["system"], "task_id": row["task_id"], "run": row["run"]}
            try:
                return {**key, **judge_answer(by_id[row["task_id"]], row["answer"], Snapshot.load(row["repo"]),
                                              settings), "error": None}
            except Exception as e:
                return {**key, "error": f"{type(e).__name__}: {e}"}

        with ThreadPoolExecutor(max_workers=workers) as pool:
            for f in as_completed([pool.submit(_judge, r) for r in todo]):
                _append(judg_path, f.result())

    print(write_report(out))


def rescore(out: Path) -> None:
    """Recompute deterministic metrics from saved traces (e.g. after fixing a metric)."""
    tasks = {t["id"]: t for t in load_tasks("eval") + load_tasks("dev")}
    rows = _read_rows(out / "runs.jsonl")
    new_rows = []
    for r in rows:
        if r.get("error"):
            continue
        events = load_trace(out / r["trace"])
        final = next(e for e in events if e["event"] == "final")
        end = next(e for e in events if e["event"] == "run_end")
        evidence = [ev for e in events if e["event"] == "tool_result" for ev in e.get("evidence", [])]
        result = {"answer": final["answer"], "status": final["status"], "stop_reason": final["stop_reason"],
                  "evidence": evidence, "totals": end["totals"]}
        task = tasks[r["task_id"]]
        r.update(compute_metrics(task, result, events, Snapshot.load(task["repo"])))
        new_rows.append(r)
    (out / "runs.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in new_rows),
                                    encoding="utf-8")
