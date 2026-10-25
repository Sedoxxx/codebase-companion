"""Aggregate runs.jsonl + judgments.jsonl into summary.md and per_task.csv."""

import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path

PASS_COVERAGE = 0.75


def _latest(rows: list[dict]) -> dict:
    out = {}
    for r in rows:
        if not r.get("error"):
            out[(r["system"], r["task_id"], r["run"])] = r
    return out


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def passed(r: dict) -> bool | None:
    """Task-level success: enough checklist coverage, right component, valid citations, nothing misleading."""
    if "coverage" not in r:
        return None
    return (r["coverage"] >= PASS_COVERAGE and r["localization"] == 1 and not r["critical_error"]
            and r["n_citations"] > 0 and r["citation_validity"] == 1.0)


def _mean(values) -> float | None:
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def _fmt(v, pct=False, digits=2) -> str:
    if v is None:
        return "–"
    if pct:
        return f"{100 * v:.0f}%"
    if isinstance(v, float):
        return f"{v:.{digits}f}"
    return str(v)


def merged_rows(out: Path) -> list[dict]:
    runs = _latest(_read(out / "runs.jsonl"))
    judg = _latest(_read(out / "judgments.jsonl"))
    rows = []
    for key, r in sorted(runs.items()):
        j = judg.get(key, {})
        row = {**r, **{k: j[k] for k in ("coverage", "grounded_claim_precision", "recommendation",
                                         "critical_error", "judge_cost_usd", "items", "comment") if k in j}}
        row["pass"] = passed(row)
        rows.append(row)
    return rows


def write_report(out: Path) -> str:
    rows = merged_rows(out)
    if not rows:
        return "no runs yet"
    config = json.loads((out / "config.json").read_text(encoding="utf-8")) if (out / "config.json").exists() else {}
    systems = [s for s in ("agent", "retrieval", "closed_book") if any(r["system"] == s for r in rows)]
    by_sys = {s: [r for r in rows if r["system"] == s] for s in systems}
    L = []
    s = config.get("settings", {})
    L.append("# Evaluation summary\n")
    L.append(f"Model: `{s.get('model')}` (reasoning effort `{s.get('reasoning_effort')}`), judge: "
             f"`{s.get('judge_model')}`. Tasks: {len({r['task_id'] for r in rows})}, runs per task: "
             f"{config.get('runs')}. Task file sha256: `{str(config.get('task_file_sha256'))[:12]}`.\n")
    L.append(f"Pass = judge coverage >= {PASS_COVERAGE}, localization = 1, no critical error, "
             "at least one citation and all citations valid.\n")

    L.append("## Quality (mean over all runs)\n")
    L.append("| system | runs | pass rate | coverage | grounded claim precision | citation validity | "
             "localization | evidence recall | recommendation (0-2) | critical errors |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for sy in systems:
        rs = by_sys[sy]
        L.append(f"| {sy} | {len(rs)} | {_fmt(_mean([r['pass'] for r in rs]), True)} | "
                 f"{_fmt(_mean([r.get('coverage') for r in rs]), True)} | "
                 f"{_fmt(_mean([r.get('grounded_claim_precision') for r in rs]), True)} | "
                 f"{_fmt(_mean([r['citation_validity'] for r in rs]), True)} | "
                 f"{_fmt(_mean([r['localization'] for r in rs]), True)} | "
                 f"{_fmt(_mean([r['evidence_recall'] for r in rs]), True)} | "
                 f"{_fmt(_mean([r.get('recommendation') for r in rs]))} | "
                 f"{sum(1 for r in rs if r.get('critical_error'))} |")

    L.append("\n## Cost per task (mean, with median / max latency)\n")
    L.append("| system | steps | model calls | tool calls | input tokens | cached | output tokens | $ per task | "
             "latency s (mean / median / max) |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for sy in systems:
        rs = by_sys[sy]
        lat = [r["latency_s"] for r in rs]
        L.append(f"| {sy} | {_fmt(_mean([r['steps'] for r in rs]), digits=1)} | "
                 f"{_fmt(_mean([r['model_calls'] for r in rs]), digits=1)} | "
                 f"{_fmt(_mean([r['tool_calls'] for r in rs]), digits=1)} | "
                 f"{_mean([r['input_tokens'] for r in rs]):.0f} | {_mean([r['cached_tokens'] for r in rs]):.0f} | "
                 f"{_mean([r['output_tokens'] for r in rs]):.0f} | ${_mean([r['cost_usd'] for r in rs]):.4f} | "
                 f"{_mean(lat):.1f} / {statistics.median(lat):.1f} / {max(lat):.1f} |")
    judge_cost = sum(r.get("judge_cost_usd", 0) for r in rows)
    run_cost = sum(r["cost_usd"] for r in rows)
    L.append(f"\nTotal spend: runs ${run_cost:.3f}, judge ${judge_cost:.3f}.\n")

    L.append("## Path level\n")
    L.append("| system | retrieval recall | first gold hit (median step) | tool errors / run | empty results / run | "
             "repeated calls / run | forced finishes | nudges |")
    L.append("|---|---|---|---|---|---|---|---|")
    for sy in systems:
        rs = by_sys[sy]
        fg = [r["first_gold_step"] for r in rs if r.get("first_gold_step") is not None]
        L.append(f"| {sy} | {_fmt(_mean([r['retrieval_recall'] for r in rs]), True)} | "
                 f"{_fmt(statistics.median(fg) if fg else None)} | "
                 f"{_fmt(_mean([r['tool_errors'] for r in rs]))} | {_fmt(_mean([r['empty_results'] for r in rs]))} | "
                 f"{_fmt(_mean([r['repeated_calls'] for r in rs]))} | "
                 f"{sum(1 for r in rs if r['forced_finish'])} | {sum(r['nudges'] for r in rs)} |")

    L.append("\n## Behaviour checks\n")
    L.append("| system | asked on ambiguous tasks | asked on clear tasks | names missing dependency (out-of-snapshot) |")
    L.append("|---|---|---|---|")
    for sy in systems:
        rs = by_sys[sy]
        amb = [r for r in rs if r["category"] == "ambiguous"]
        clear = [r for r in rs if r["category"] != "ambiguous"]
        lim = [r for r in rs if "limitation_ok" in r]
        L.append(f"| {sy} | {sum(r['clarification_ok'] for r in amb)}/{len(amb)} | "
                 f"{sum(r['asked_user'] for r in clear)}/{len(clear)} | "
                 f"{sum(r['limitation_ok'] for r in lim)}/{len(lim)} |")

    L.append("\n## By category (pass rate / coverage)\n")
    cats = sorted({r["category"] for r in rows})
    L.append("| category | tasks | " + " | ".join(systems) + " |")
    L.append("|---|---|" + "---|" * len(systems))
    for c in cats:
        cells = []
        for sy in systems:
            rs = [r for r in by_sys[sy] if r["category"] == c]
            cells.append(f"{_fmt(_mean([r['pass'] for r in rs]), True)} / {_fmt(_mean([r.get('coverage') for r in rs]), True)}")
        n = len({r["task_id"] for r in rows if r["category"] == c})
        L.append(f"| {c} | {n} | " + " | ".join(cells) + " |")

    L.append("\n## Run-to-run spread (pass rate per repetition)\n")
    L.append("| system | " + " | ".join(f"run {k}" for k in sorted({r['run'] for r in rows})) + " |")
    L.append("|---|" + "---|" * len({r['run'] for r in rows}))
    for sy in systems:
        cells = [_fmt(_mean([r["pass"] for r in by_sys[sy] if r["run"] == k]), True)
                 for k in sorted({r["run"] for r in rows})]
        L.append(f"| {sy} | " + " | ".join(cells) + " |")

    L.append("\n## Per task (passes / runs, mean coverage)\n")
    L.append("| task | category | " + " | ".join(systems) + " |")
    L.append("|---|---|" + "---|" * len(systems))
    table = []
    for tid in sorted({r["task_id"] for r in rows}):
        cells, csv_row = [], {"task_id": tid}
        cat = next(r["category"] for r in rows if r["task_id"] == tid)
        csv_row["category"] = cat
        for sy in systems:
            rs = [r for r in by_sys[sy] if r["task_id"] == tid]
            p = sum(1 for r in rs if r["pass"])
            cov = _mean([r.get("coverage") for r in rs])
            cells.append(f"{p}/{len(rs)}, {_fmt(cov, True)}")
            csv_row[f"{sy}_passes"] = p
            csv_row[f"{sy}_runs"] = len(rs)
            csv_row[f"{sy}_coverage"] = round(cov, 3) if cov is not None else ""
            csv_row[f"{sy}_cost_usd"] = round(_mean([r["cost_usd"] for r in rs]) or 0, 5)
        L.append(f"| {tid} | {cat} | " + " | ".join(cells) + " |")
        table.append(csv_row)

    with (out / "per_task.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(table[0]))
        w.writeheader()
        w.writerows(table)

    text = "\n".join(L) + "\n"
    (out / "summary.md").write_text(text, encoding="utf-8")
    return text
