"""M3 analysis on top of summary.md: uncertainty, run-to-run noise and the targeted mechanisms.

usage: python scripts/m3_analysis.py results/m3-eval

writes analysis.md and analysis.json next to the results. it only reads saved rows,
judgments and traces, so it makes no api calls.
"""

import json
import math
import random
import statistics
import sys
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from companion.report import merged_rows  # noqa: E402
from companion.trace import load_trace  # noqa: E402

BASE = "agent"
ORDER = ("agent", "clarify", "callers", "verify")
# checklist items each hypothesis aims at, from the m2 failure cases fc1-fc5
CALLER_ITEMS = {("F05", "e"), ("F07", "e")}
VERIFY_TASKS = ("R01", "F09")
AMBIGUOUS = ("R09", "F10")


def _mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def _pct(v, digits=0):
    return "–" if v is None else f"{100 * v:.{digits}f}%"


def _num(v, digits=2):
    return "–" if v is None else f"{v:.{digits}f}"


def bootstrap_ci(values, n=10_000, seed=0):
    # percentile bootstrap over tasks, tasks are the unit that was sampled
    if not values:
        return None, None
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choices(values, k=len(values))) for _ in range(n))
    return means[int(0.025 * n)], means[int(0.975 * n) - 1]


def graded(rows):
    # a crashed run counts as a fail like in the report, a slot that never ran is left out
    return [r for r in rows if r.get("pass") is not None and r.get("error") != "not_run"]


def system_table(by_sys):
    out = {}
    for sy, rs in by_sys.items():
        g = graded(rs)
        ran = [r for r in rs if r.get("error") != "not_run"]
        cost = [r["cost_usd"] for r in ran if r.get("cost_usd") is not None]
        passes = sum(r["pass"] for r in g)
        out[sy] = {
            "runs": len(rs), "graded": len(g),
            "pass_rate": _mean([r["pass"] for r in g]),
            "coverage": _mean([r.get("coverage") for r in g]),
            "critical_errors": sum(1 for r in g if r.get("critical_error")),
            "grounded_precision": _mean([r.get("grounded_claim_precision") for r in g]),
            "cost_per_task": _mean(cost),
            # unknown costs are not treated as zero, so any missing cost leaves this unknown
            "cost_per_pass": sum(cost) / passes if passes and len(cost) == len(ran) else None,
            "latency": _mean([r.get("latency_s") for r in rs]),
            "model_calls": _mean([r.get("model_calls") for r in rs]),
            "tool_calls": _mean([r.get("tool_calls") for r in rs]),
            "input_tokens": _mean([r.get("input_tokens") for r in rs]),
            "output_tokens": _mean([r.get("output_tokens") for r in rs]),
        }
    return out


def paired(by_sys):
    base = {(r["task_id"], r["run"]): r for r in graded(by_sys[BASE])}
    out = {}
    for sy, rs in by_sys.items():
        if sy == BASE:
            continue
        per_task_pass, per_task_cov = {}, {}
        for r in graded(rs):
            b = base.get((r["task_id"], r["run"]))
            if b is None:
                continue
            per_task_pass.setdefault(r["task_id"], []).append(r["pass"] - b["pass"])
            if r.get("coverage") is not None and b.get("coverage") is not None:
                per_task_cov.setdefault(r["task_id"], []).append(r["coverage"] - b["coverage"])
        dp = [statistics.fmean(v) for v in per_task_pass.values()]
        dc = [statistics.fmean(v) for v in per_task_cov.values()]
        out[sy] = {
            "tasks": len(dp), "pass_diff": _mean(dp), "pass_ci": bootstrap_ci(dp),
            "coverage_diff": _mean(dc), "coverage_ci": bootstrap_ci(dc),
            "task_wins": sum(d > 0 for d in dp), "task_losses": sum(d < 0 for d in dp),
            "task_ties": sum(d == 0 for d in dp),
        }
    return out


def noise(by_sys):
    """how often an outcome flips between two runs of one system vs between two systems."""
    table = {sy: {(r["task_id"], r["run"]): r["pass"] for r in graded(rs)} for sy, rs in by_sys.items()}
    runs = sorted({k[1] for t in table.values() for k in t})
    within = {}
    for sy, t in table.items():
        flips = [t[(task, a)] != t[(task, b)] for a, b in combinations(runs, 2)
                 for task in {k[0] for k in t} if (task, a) in t and (task, b) in t]
        within[sy] = _mean(flips)
    between = {}
    for a, b in combinations(table, 2):
        flips = [table[a][k] != table[b][k] for k in table[a] if k in table[b]]
        between[f"{a} vs {b}"] = _mean(flips)
    per_rep = {sy: [_mean([v for (task, k), v in t.items() if k == run]) for run in runs] for sy, t in table.items()}
    return within, between, per_rep


def mechanisms(out_dir, by_sys):
    res = {}
    for sy, rs in by_sys.items():
        m = {"assess_ask": 0, "assess_proceed": 0, "assess_ask_ambiguous": 0, "assessed_ambiguous": 0,
             "ask_user_ambiguous": 0, "ask_user_clear": 0, "needs_clarification_ambiguous": 0,
             "runs_ambiguous": 0, "runs_clear": 0, "find_callers_runs": 0, "find_callers_calls": 0,
             "review_requested": 0, "review_completed": 0, "review_incomplete": 0, "review_changed": 0}
        for r in rs:
            if r.get("error") or not r.get("trace"):
                continue
            events = load_trace(out_dir / r["trace"])
            ambiguous = r["task_id"] in AMBIGUOUS
            m["runs_ambiguous" if ambiguous else "runs_clear"] += 1
            calls = [e for e in events if e["event"] == "tool_call"]
            asked = any(e.get("tool") == "ask_user" for e in calls)
            m["ask_user_ambiguous" if ambiguous else "ask_user_clear"] += asked
            if ambiguous and r.get("status") == "needs_clarification":
                m["needs_clarification_ambiguous"] += 1
            n_callers = sum(1 for e in calls if e.get("tool") == "find_callers")
            m["find_callers_calls"] += n_callers
            m["find_callers_runs"] += n_callers > 0
            draft = None
            for e in events:
                if e["event"] != "controller":
                    continue
                if e.get("action") == "ticket_assessed":
                    key = "assess_ask" if e.get("decision") == "ask" else "assess_proceed"
                    m[key] += 1
                    if ambiguous:
                        m["assessed_ambiguous"] += 1
                        m["assess_ask_ambiguous"] += e.get("decision") == "ask"
                elif e.get("action") == "claim_review_requested":
                    m["review_requested"] += 1
                    draft = e.get("draft")
                elif e.get("action") == "claim_review_completed":
                    m["review_completed"] += 1
                elif e.get("action") == "claim_review_incomplete":
                    m["review_incomplete"] += 1
            if draft is not None and draft.strip() != (r.get("answer") or "").strip():
                m["review_changed"] += 1
        g = graded(rs)
        caller_items = [i["covered"] for r in g for i in r.get("items") or [] if (r["task_id"], i["id"]) in CALLER_ITEMS]
        m["caller_item_coverage"] = _mean(caller_items)
        m["caller_items_graded"] = len(caller_items)
        m["verify_task_critical"] = sum(1 for r in g if r["task_id"] in VERIFY_TASKS and r.get("critical_error"))
        m["verify_task_runs"] = sum(1 for r in g if r["task_id"] in VERIFY_TASKS)
        amb = [r for r in g if r["task_id"] in AMBIGUOUS]
        m["ambiguous_pass"] = _mean([r["pass"] for r in amb])
        res[sy] = m
    return res


def analyse(out_dir: Path) -> str:
    rows = merged_rows(out_dir)
    systems = [s for s in ORDER if any(r["system"] == s for r in rows)]
    by_sys = {s: [r for r in rows if r["system"] == s] for s in systems}
    st, pr, mech = system_table(by_sys), paired(by_sys), mechanisms(out_dir, by_sys)
    within, between, per_rep = noise(by_sys)

    L = ["# M3 analysis\n", "Generated by `scripts/m3_analysis.py` from the saved rows, judgments and traces.\n"]
    L.append("## Quality and cost per variant\n")
    L.append("| variant | graded / runs | pass rate | coverage | critical errors | grounded claim precision | "
             "$ per task | $ per passing answer | latency s | model calls | tool calls | input tokens | output tokens |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for sy in systems:
        s = st[sy]
        L.append(f"| {sy} | {s['graded']}/{s['runs']} | {_pct(s['pass_rate'])} | {_pct(s['coverage'])} | "
                 f"{s['critical_errors']} | {_pct(s['grounded_precision'])} | ${_num(s['cost_per_task'], 4)} | "
                 f"${_num(s['cost_per_pass'], 4)} | {_num(s['latency'], 1)} | {_num(s['model_calls'], 1)} | "
                 f"{_num(s['tool_calls'], 1)} | {_num(s['input_tokens'], 0)} | {_num(s['output_tokens'], 0)} |")

    L.append("\n## Paired difference to the M2 agent (task level, 95% bootstrap CI over tasks)\n")
    L.append("| variant | tasks | pass rate diff (pp) | 95% CI | coverage diff (pp) | 95% CI | tasks better / worse / same |")
    L.append("|---|---|---|---|---|---|---|")
    for sy, p in pr.items():
        def ci(c):
            return "–" if c[0] is None else f"{100 * c[0]:+.1f} to {100 * c[1]:+.1f}"
        L.append(f"| {sy} | {p['tasks']} | {_num(None if p['pass_diff'] is None else 100 * p['pass_diff'], 1)} | "
                 f"{ci(p['pass_ci'])} | {_num(None if p['coverage_diff'] is None else 100 * p['coverage_diff'], 1)} | "
                 f"{ci(p['coverage_ci'])} | {p['task_wins']} / {p['task_losses']} / {p['task_ties']} |")

    L.append("\n## Do the variants differ more than one variant differs from itself?\n")
    L.append("Flip rate = share of (task, repetition) slots where pass/fail differs. *Within* compares two "
             "repetitions of the same variant; *between* compares two variants on the same task and repetition.\n")
    L.append("| variant | within-variant flip rate | pass rate per repetition |")
    L.append("|---|---|---|")
    for sy in systems:
        L.append(f"| {sy} | {_pct(within[sy])} | {' / '.join(_pct(v) for v in per_rep[sy])} |")
    L.append("\n| pair | between-variant flip rate |")
    L.append("|---|---|")
    for pair, v in between.items():
        L.append(f"| {pair} | {_pct(v)} |")

    L.append("\n## Targeted mechanisms (trace decisions)\n")
    L.append("| variant | ambiguous runs: assessed ask / assessed | ambiguous runs: ask_user | clear runs: ask_user | "
             "ambiguous: needs_clarification | ambiguous pass rate |")
    L.append("|---|---|---|---|---|---|")
    for sy in systems:
        m = mech[sy]
        L.append(f"| {sy} | {m['assess_ask_ambiguous']} / {m['assessed_ambiguous']} | "
                 f"{m['ask_user_ambiguous']}/{m['runs_ambiguous']} | {m['ask_user_clear']}/{m['runs_clear']} | "
                 f"{m['needs_clarification_ambiguous']}/{m['runs_ambiguous']} | {_pct(m['ambiguous_pass'])} |")
    L.append("\n| variant | runs using find_callers | find_callers calls | caller items F05e + F07e covered | "
             "reviews requested / completed / incomplete | reviews that changed the answer | critical errors on R01 + F09 |")
    L.append("|---|---|---|---|---|---|---|")
    for sy in systems:
        m = mech[sy]
        L.append(f"| {sy} | {m['find_callers_runs']} | {m['find_callers_calls']} | "
                 f"{_pct(m['caller_item_coverage'])} ({m['caller_items_graded']} graded) | "
                 f"{m['review_requested']} / {m['review_completed']} / {m['review_incomplete']} | "
                 f"{m['review_changed']} | {m['verify_task_critical']}/{m['verify_task_runs']} |")

    text = "\n".join(L) + "\n"
    (out_dir / "analysis.md").write_text(text, encoding="utf-8")
    (out_dir / "analysis.json").write_text(json.dumps({"systems": st, "paired": pr, "within_flip": within,
                                                       "between_flip": between, "per_repetition": per_rep,
                                                       "mechanisms": mech}, indent=2), encoding="utf-8")
    return text


def _slots(out_dir):
    rows = merged_rows(out_dir)
    return {(r["system"], r["task_id"], r["run"]): r for r in graded(rows)}


def compare(a_dir: Path, b_dir: Path) -> str:
    """two independent replications of the same protocol: pooled numbers and replication noise."""
    a, b = _slots(a_dir), _slots(b_dir)
    systems = [s for s in ORDER if any(k[0] == s for k in a) and any(k[0] == s for k in b)]
    tasks = sorted({k[1] for k in a} | {k[1] for k in b})
    pooled = {}
    for sy in systems:
        rows = [r for k, r in a.items() if k[0] == sy] + [r for k, r in b.items() if k[0] == sy]
        pooled[sy] = rows

    def rate(rows):
        return _mean([r["pass"] for r in rows])

    L = [f"# Two independent M3 replications\n",
         f"A = `{a_dir.as_posix()}`, B = `{b_dir.as_posix()}`. Same frozen tasks, variants, model, judge and pass "
         "rule, run on different machines with separate ledgers. Pooled = both, up to 6 judged runs per task.\n",
         "## Pass rate, critical errors and cost\n",
         "| variant | pass A | pass B | **pass pooled** | critical errors A + B | $ per task A / B | latency s A / B |",
         "|---|---|---|---|---|---|---|"]
    for sy in systems:
        ra = [r for k, r in a.items() if k[0] == sy]
        rb = [r for k, r in b.items() if k[0] == sy]
        crit = sum(1 for r in ra if r.get("critical_error")) + sum(1 for r in rb if r.get("critical_error"))
        L.append(f"| {sy} | {_pct(rate(ra), 1)} ({len(ra)}) | {_pct(rate(rb), 1)} ({len(rb)}) | "
                 f"**{_pct(rate(pooled[sy]), 1)}** ({len(pooled[sy])}) | {crit} | "
                 f"${_num(_mean([r.get('cost_usd') for r in ra]), 4)} / ${_num(_mean([r.get('cost_usd') for r in rb]), 4)} | "
                 f"{_num(_mean([r.get('latency_s') for r in ra]), 1)} / {_num(_mean([r.get('latency_s') for r in rb]), 1)} |")

    L.append("\n## Pooled paired difference to `agent` (task level, 95% bootstrap CI over tasks)\n")
    L.append("| variant | pass diff (pp) | 95% CI | tasks better / worse / same |")
    L.append("|---|---|---|---|")
    result = {"pooled_pass": {sy: rate(pooled[sy]) for sy in systems}, "paired": {}}
    for sy in systems:
        if sy == BASE:
            continue
        diffs = []
        for t in tasks:
            d = [src[(sy, t, k)]["pass"] - src[(BASE, t, k)]["pass"] for src in (a, b) for k in (1, 2, 3)
                 if (sy, t, k) in src and (BASE, t, k) in src]
            if d:
                diffs.append(statistics.fmean(d))
        lo, hi = bootstrap_ci(diffs)
        result["paired"][sy] = {"diff": _mean(diffs), "ci": [lo, hi]}
        L.append(f"| {sy} | {100 * _mean(diffs):+.1f} | {100 * lo:+.1f} to {100 * hi:+.1f} | "
                 f"{sum(x > 0 for x in diffs)} / {sum(x < 0 for x in diffs)} / {sum(x == 0 for x in diffs)} |")

    L.append("\n## How much does one variant differ from itself between the two replications?\n")
    L.append("Replication flip rate = share of (task, repetition) slots where the same variant passes in one "
             "replication and fails in the other. Task swing = tasks whose pass count moved by 2 or more out of 3.\n")
    L.append("| variant | replication flip rate | tasks with a swing of 2+ out of 3 |")
    L.append("|---|---|---|")
    result["replication_flip"] = {}
    for sy in systems:
        flips = [a[(sy, t, k)]["pass"] != b[(sy, t, k)]["pass"] for t in tasks for k in (1, 2, 3)
                 if (sy, t, k) in a and (sy, t, k) in b]
        swings = []
        for t in tasks:
            pa = [a[(sy, t, k)]["pass"] for k in (1, 2, 3) if (sy, t, k) in a]
            pb = [b[(sy, t, k)]["pass"] for k in (1, 2, 3) if (sy, t, k) in b]
            if len(pa) == 3 and len(pb) == 3 and abs(sum(pa) - sum(pb)) >= 2:
                swings.append(f"{t} ({sum(pa)}→{sum(pb)})")
        result["replication_flip"][sy] = _mean(flips)
        L.append(f"| {sy} | {_pct(_mean(flips))} | {', '.join(swings) or '–'} |")

    L.append("\n## Pooled pass^k (C(c,k)/C(n,k) per task, tasks with 6 judged runs)\n")
    L.append("| variant | tasks | pass^1 | pass^2 | pass^3 |")
    L.append("|---|---|---|---|---|")
    result["pooled_pass_k"] = {}
    for sy in systems:
        per_task = {}
        for r in pooled[sy]:
            per_task.setdefault(r["task_id"], []).append(r["pass"])
        full = [v for v in per_task.values() if len(v) == 6]
        ks = [_mean([math.comb(sum(v), k) / math.comb(6, k) for v in full]) for k in (1, 2, 3)]
        result["pooled_pass_k"][sy] = ks
        L.append(f"| {sy} | {len(full)} | " + " | ".join(_pct(x) for x in ks) + " |")

    L.append("\n## Per task, pooled passes out of judged runs\n")
    L.append("| task | " + " | ".join(systems) + " |")
    L.append("|---|" + "---|" * len(systems))
    for t in tasks:
        cells = []
        for sy in systems:
            v = [r["pass"] for r in pooled[sy] if r["task_id"] == t]
            cells.append(f"{sum(v)}/{len(v)}")
        L.append(f"| {t} | " + " | ".join(cells) + " |")
    text = "\n".join(L) + "\n"
    (a_dir / "replications.md").write_text(text, encoding="utf-8")
    (a_dir / "replications.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return text


if __name__ == "__main__":
    import argparse
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?", default="results/m3-eval", type=Path)
    ap.add_argument("--compare", type=Path, help="second replication of the same protocol")
    args = ap.parse_args()
    print(compare(args.out, args.compare) if args.compare else analyse(args.out))
