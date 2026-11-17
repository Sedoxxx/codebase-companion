"""Aggregate runs.jsonl + judgments.jsonl into summary.md and per_task.csv."""

import csv
import json
import math
import statistics
from pathlib import Path

from .experiment import experiment_lock

PASS_COVERAGE = 0.75


def pass_estimators(n: int, c: int, k: int) -> tuple[float, float]:
    if any(type(x) is not int for x in (n, c, k)) or not 0 <= c <= n or not 1 <= k <= n:
        raise ValueError('require 0 <= successes <= repeats and 1 <= k <= repeats')
    all_pass = math.prod((c - i) / (n - i) for i in range(k)) if c >= k else 0.0
    at_least_one = 1 - math.prod((n - c - i) / (n - i) for i in range(k)) if n - c >= k else 1.0
    return at_least_one, all_pass


def _latest(rows: list[dict]) -> dict:
    out = {}
    for r in rows:
        out[(r["system"], r["task_id"], r["run"])] = r
    return out


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def passed(r: dict) -> bool | None:
    """Task-level success: enough checklist coverage, right component, valid citations, nothing misleading."""
    if r.get("error"):
        return False
    if "coverage" not in r:
        return None
    return (r["coverage"] >= PASS_COVERAGE and r["localization"] == 1 and not r["critical_error"]
            and r["n_citations"] > 0 and r["citation_validity"] == 1.0)


def _mean(values) -> float | None:
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def _fmt(v, pct=False, digits=2, pct_digits=0) -> str:
    if v is None:
        return "–"
    if pct:
        return f"{100 * v:.{pct_digits}f}%"
    if isinstance(v, float):
        return f"{v:.{digits}f}"
    return str(v)


def _measured_mean(rows: list[dict], field: str) -> float | None:
    values = [r.get(field) for r in rows]
    return _mean(values) if all(v is not None for v in values) else None


def _pass_rate(rows: list[dict]) -> float | None:
    if not rows or any(r["pass"] is None or r.get("error") == "not_run" for r in rows):
        return None
    return _mean([r["pass"] for r in rows])


def merged_rows(out: Path) -> list[dict]:
    runs = _latest(_read(out / "runs.jsonl"))
    judg = _latest(_read(out / "judgments.jsonl"))
    config_path = out / 'config.json'
    config = json.loads(config_path.read_text()) if config_path.exists() else {}
    for system in config.get('systems', []):
        for tid in config.get('task_ids', []):
            for k in range(1, config.get('runs', 0) + 1):
                runs.setdefault((system, tid, k), {'system': system, 'task_id': tid, 'run': k,
                    'category': config.get('task_categories', {}).get(tid, 'unknown'), 'error': 'not_run'})
    rows = []
    for key, original in sorted(runs.items()):
        r = dict(original)
        for field in ('n_citations', 'citation_validity', 'localization', 'evidence_recall', 'retrieval_recall',
                      'tool_errors', 'empty_results', 'repeated_calls', 'nudges'):
            r.setdefault(field, 0)
        for field in ('forced_finish', 'asked_user', 'clarification_ok'):
            r.setdefault(field, False)
        for field in ('cost_usd', 'steps', 'model_calls', 'tool_calls', 'input_tokens', 'cached_tokens',
                      'output_tokens', 'latency_s', 'reserved_usd'):
            r.setdefault(field, None)
        j = judg.get(key, {})
        if (j.get('error') or r.get('error') or j.get('attempt_id') != r.get('attempt_id')):
            j = {}
        row = {**r, **{k: j[k] for k in ("coverage", "grounded_claim_precision", "recommendation",
                                         "critical_error", "judge_cost_usd", "items", "comment") if k in j}}
        row["pass"] = passed(row)
        rows.append(row)
    return rows


def write_report(out: Path, *, locked: bool = False) -> str:
    if locked:
        return _write_report(out)
    with experiment_lock(out):
        return _write_report(out)


def _write_report(out: Path) -> str:
    rows = merged_rows(out)
    if not rows:
        return "no runs yet"
    config = json.loads((out / "config.json").read_text(encoding="utf-8")) if (out / "config.json").exists() else {}
    systems = list(dict.fromkeys(config.get("systems", []) + [r["system"] for r in rows]))
    by_sys = {s: [r for r in rows if r["system"] == s] for s in systems}
    L = []
    s = config.get("settings", {})
    L.append("# Evaluation summary\n")
    L.append(f"Model: `{s.get('model')}` (reasoning effort `{s.get('reasoning_effort')}`), judge: "
             f"`{s.get('judge_model')}`. Tasks: {len({r['task_id'] for r in rows})}, runs per task: "
             f"{config.get('runs')}. Task file sha256: `{str(config.get('task_file_sha256'))[:12]}`.\n")
    L.append(f"Pass = judge coverage >= {PASS_COVERAGE}, localization = 1, no critical error, "
             "at least one citation and all citations valid.\n")

    L.append("## Completion and failures\n")
    L.append("| system | expected slots | completed | failed | not run | missing judgments |")
    L.append("|---|---|---|---|---|---|")
    for sy, rs in by_sys.items():
        L.append(f"| {sy} | {len(rs)} | {sum(not r.get('error') for r in rs)} | "
                 f"{sum(bool(r.get('error')) and r['error'] != 'not_run' for r in rs)} | "
                 f"{sum(r.get('error') == 'not_run' for r in rs)} | "
                 f"{sum(not r.get('error') and 'coverage' not in r for r in rs)} |")
    L.append("\nPass rates are ungraded (–) until every included slot has a verdict; failed runs count as failures, "
             "unrun slots and missing judgments do not establish failure. Coverage/claim scores average available "
             "judgments only. Cost totals contain recorded spend only.\n")
    L.append("## Quality\n")
    L.append("| system | runs | pass rate | coverage | grounded claim precision | grounded citation rate | citation validity | "
             "localization | evidence recall | recommendation (0-2) | critical errors |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for sy in systems:
        rs = by_sys[sy]
        L.append(f"| {sy} | {len(rs)} | {_fmt(_pass_rate(rs), True)} | "
                 f"{_fmt(_mean([r.get('coverage') for r in rs]), True)} | "
                 f"{_fmt(_mean([r.get('grounded_claim_precision') for r in rs]), True)} | "
                 f"{_fmt(_mean([r.get('grounded_citation_rate') for r in rs]), True, pct_digits=2)} | "
                 f"{_fmt(_mean([r['citation_validity'] for r in rs]), True)} | "
                 f"{_fmt(_mean([r['localization'] for r in rs]), True)} | "
                 f"{_fmt(_mean([r['evidence_recall'] for r in rs]), True)} | "
                 f"{_fmt(_mean([r.get('recommendation') for r in rs]))} | "
                 f"{sum(1 for r in rs if r.get('critical_error'))} |")

    L.append("\n## Cost per task (mean, with median / max latency)\n")
    L.append("A mean is unavailable (–) when any expected slot lacks that measurement. Settled costs "
             "exclude unresolved reservations; the accounting table includes earlier failed attempts.\n")
    L.append("| system | steps | model calls | tool calls | input tokens | cached | output tokens | settled $ per task | "
             "latency s (mean / median / max) |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for sy in systems:
        rs = by_sys[sy]
        lat = [r["latency_s"] for r in rs if r.get("latency_s") is not None]
        L.append(f"| {sy} | {_fmt(_measured_mean(rs, 'steps'), digits=1)} | "
                 f"{_fmt(_measured_mean(rs, 'model_calls'), digits=1)} | "
                 f"{_fmt(_measured_mean(rs, 'tool_calls'), digits=1)} | "
                 f"{_fmt(_measured_mean(rs, 'input_tokens'), digits=0)} | {_fmt(_measured_mean(rs, 'cached_tokens'), digits=0)} | "
                 f"{_fmt(_measured_mean(rs, 'output_tokens'), digits=0)} | {_fmt(_measured_mean(rs, 'cost_usd'), digits=4)} | "
                 f"{_fmt(_measured_mean(rs, 'latency_s'), digits=1)} / {_fmt(statistics.median(lat) if lat else None, digits=1)} / {_fmt(max(lat) if lat else None, digits=1)} |")
    L.append("\n## Recorded accounting (all attempts)\n")
    L.append("Known settled charges and reservation amounts recorded at attempt time are separate. "
             "Reservations may later be reconciled; the shared ledger is authoritative. Missing accounting "
             "is unknown, never free. Totals exclude missing charges.\n")
    L.append("| system | attempts | known settled $ | unknown spend attempts | recorded reserved $ | unknown reservation status |")
    L.append("|---|---|---|---|---|---|")
    for label, path, cost_field in (("runs", out / 'runs.jsonl', 'cost_usd'),
                                    ("judge", out / 'judgments.jsonl', 'judge_cost_usd')):
        attempts = _read(path)
        for sy in systems:
            recorded = [r for r in attempts if r['system'] == sy]
            costs = [r[cost_field] for r in recorded if r.get(cost_field) is not None]
            reserves = [r['reserved_usd'] for r in recorded if r.get('reserved_usd') is not None]
            L.append(f"| {sy} {label} | {len(recorded)} | {_fmt(sum(costs) if costs else None, digits=6)} | "
                     f"{len(recorded) - len(costs)} | {_fmt(sum(reserves) if reserves else None, digits=6)} | "
                     f"{len(recorded) - len(reserves)} |")
    L.append("")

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
            cells.append(f"{_fmt(_pass_rate(rs), True)} / {_fmt(_mean([r.get('coverage') for r in rs]), True)}")
        n = len({r["task_id"] for r in rows if r["category"] == c})
        L.append(f"| {c} | {n} | " + " | ".join(cells) + " |")

    L.append("\n## Run-to-run spread (pass rate per repetition)\n")
    L.append("| system | " + " | ".join(f"run {k}" for k in sorted({r['run'] for r in rows})) + " |")
    L.append("|---|" + "---|" * len({r['run'] for r in rows}))
    for sy in systems:
        cells = [_fmt(_pass_rate([r for r in by_sys[sy] if r["run"] == k]), True)
                 for k in sorted({r["run"] for r in rows})]
        L.append(f"| {sy} | " + " | ".join(cells) + " |")

    L.append("\n## Repeated-run reliability (pass^k)\n")
    L.append("For each fully graded task with n repeated runs and c passes, estimate the probability of "
             "k independent successes by C(c,k)/C(n,k), then average tasks equally. This assumes independent "
             "runs under unchanged conditions; it is not pass@k (at least one success). Tasks with missing "
             "verdicts or fewer than k runs are excluded. With three runs, pass^3 is only an all-three-pass "
             "frequency and has substantial sampling uncertainty.\n")
    L.append("| system | k | eligible tasks | pass^k |")
    L.append("|---|---|---|---|")
    for sy, rs in by_sys.items():
        for k in range(1, max(r["run"] for r in rows) + 1):
            estimates = []
            for tid in sorted({r["task_id"] for r in rs}):
                task_rows = [r for r in rs if r["task_id"] == tid]
                if len(task_rows) >= k and _pass_rate(task_rows) is not None:
                    c = sum(r["pass"] for r in task_rows)
                    estimates.append(pass_estimators(len(task_rows), c, k)[1])
            L.append(f"| {sy} | {k} | {len(estimates)} | {_fmt(_mean(estimates), True)} |")

    if "agent" in by_sys:
        L.append("\n## Paired comparison to agent\n")
        L.append("Pair by task and repetition, using only slots with verdicts in both systems; average "
                 "differences within each task, then across tasks. Positive success differences favor the "
                 "variant. Incomplete pairs are excluded, so these are descriptive comparisons, not proof "
                 "of a population improvement. Compare with the repetition table above; no winner is "
                 "selected automatically.\n")
        L.append("| system | paired tasks | paired slots | success difference (pp) | settled cost difference ($/task) |")
        L.append("|---|---|---|---|---|")
        baseline = {(r["task_id"], r["run"]): r for r in by_sys["agent"]}
        for sy, rs in by_sys.items():
            if sy == "agent":
                continue
            pairs = [(r, baseline[(r["task_id"], r["run"])]) for r in rs
                     if (r["task_id"], r["run"]) in baseline
                     and _pass_rate([r, baseline[(r["task_id"], r["run"])]]) is not None]
            task_deltas, cost_deltas = [], []
            for tid in sorted({r["task_id"] for r, b in pairs}):
                matched = [(r, b) for r, b in pairs if r["task_id"] == tid]
                task_deltas.append(_mean([r["pass"] - b["pass"] for r, b in matched]))
                costs = [r["cost_usd"] - b["cost_usd"] for r, b in matched
                         if r["cost_usd"] is not None and b["cost_usd"] is not None]
                cost_deltas.append(_mean(costs) if len(costs) == len(matched) else None)
            delta = _mean(task_deltas)
            L.append(f"| {sy} | {len(task_deltas)} | {len(pairs)} | "
                     f"{_fmt(100 * delta if delta is not None else None)} | {_fmt(_mean(cost_deltas) if all(c is not None for c in cost_deltas) else None, digits=5)} |")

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
            cells.append(f"{p}/{len(rs)}, {_fmt(cov, True)}" + (" (ungraded)" if _pass_rate(rs) is None else ""))
            csv_row[f"{sy}_passes"] = p
            csv_row[f"{sy}_runs"] = len(rs)
            csv_row[f"{sy}_coverage"] = round(cov, 3) if cov is not None else ""
            csv_row[f"{sy}_pass_rate"] = _pass_rate(rs)
            for field in ("cost_usd", "steps", "model_calls", "tool_calls", "input_tokens", "cached_tokens",
                          "output_tokens", "latency_s"):
                value = _measured_mean(rs, field)
                csv_row[f"{sy}_{field}"] = round(value, 5) if value is not None else ""
        L.append(f"| {tid} | {cat} | " + " | ".join(cells) + " |")
        table.append(csv_row)

    with (out / "per_task.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(table[0]))
        w.writeheader()
        w.writerows(table)

    text = "\n".join(L) + "\n"
    (out / "summary.md").write_text(text, encoding="utf-8")
    return text
