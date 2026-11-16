"""Should agent_escalate route weak first answers to a stronger model?

usage: python scripts/escalation_analysis.py results/m3-eval results/escalation-trial

1. replays the escalation rule on the saved baseline agent runs (no api calls) and
   checks whether it fires on the answers the judge failed
2. reads the stronger-model runs on the same tasks and estimates pass rate and cost
   per correct answer with and without routing
routing is only recommended when cost per correct answer goes down and the pass rate
does not drop by more than the declared tolerance.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from companion import escalation  # noqa: E402
from companion.config import Settings  # noqa: E402
from companion.report import merged_rows  # noqa: E402
from companion.tools import Snapshot  # noqa: E402
from companion.trace import load_trace  # noqa: E402

TOLERANCE_PP = 0.0  # declared before the trial: routing may not lower the pass rate at all


def _mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def replay(m3: Path) -> list[dict]:
    rows = [r for r in merged_rows(m3) if r["system"] == "agent" and r.get("pass") is not None
            and r.get("error") != "not_run"]
    snaps, out = {}, []
    for r in rows:
        events = load_trace(m3 / r["trace"])
        end = [e for e in events if e["event"] == "run_end"]
        final = [e for e in events if e["event"] == "final"]
        if not end or not final:
            continue
        result = {"answer": final[-1]["answer"], "status": final[-1]["status"], "stop_reason": final[-1]["stop_reason"],
                  "totals": end[-1]["totals"]}
        snap = snaps.setdefault(r["repo"], Snapshot.load(r["repo"]))
        d = escalation.decide(result, events, snap, Settings())
        out.append({"task_id": r["task_id"], "run": r["run"], "pass": bool(r["pass"]), "cost": r["cost_usd"],
                    "trigger": d["trigger"], "escalate": d["escalate"], "reason": d["reason"],
                    "estimated_extra_usd": d["estimated_cost_usd"]})
    return out


def analyse(m3: Path, trial: Path) -> str:
    runs = replay(m3)
    n = len(runs)
    fired = [r for r in runs if r["trigger"]]
    failed = [r for r in runs if not r["pass"]]
    caught = [r for r in fired if not r["pass"]]
    luna_pass = _mean([r["pass"] for r in runs])
    luna_cost = _mean([r["cost"] for r in runs])

    strong = [r for r in merged_rows(trial) if r.get("pass") is not None and r.get("error") != "not_run"]
    strong_by_task = {}
    for r in strong:
        strong_by_task.setdefault(r["task_id"], []).append(r)
    strong_model = json.loads((trial / "config.json").read_text(encoding="utf-8"))["settings"]["model"]

    L = ["# Escalation analysis (issue #14)\n",
         f"Baseline: {n} graded `agent` runs from `{m3.as_posix()}` (gpt-6-luna). Stronger model: `{strong_model}` "
         f"runs from `{trial.as_posix()}`. Declared tolerance: routing may lower the pass rate by at most "
         f"{100 * TOLERANCE_PP:.0f} pp.\n",
         "## Does the cheap rule fire on the failures?\n",
         "| | count |", "|---|---|",
         f"| runs where a trigger fired | {len(fired)}/{n} |",
         f"| failed runs (judge) | {len(failed)}/{n} |",
         f"| failed runs caught by a trigger (recall) | {len(caught)}/{len(failed)} |",
         f"| triggered runs that had failed (precision) | {len(caught)}/{len(fired)} |", ""]
    triggers = {}
    for r in fired:
        triggers.setdefault(r["trigger"], []).append(r)
    if triggers:
        L.append("| trigger | runs | failed among them |")
        L.append("|---|---|---|")
        for t, rs in sorted(triggers.items()):
            L.append(f"| {t} | {len(rs)} | {sum(not r['pass'] for r in rs)} |")

    L.append("\n## Stronger model on the same tasks\n")
    L.append("| task | gpt-6-luna passes (M3 agent) | stronger model passes | luna $ / run | stronger $ / run |")
    L.append("|---|---|---|---|---|")
    for tid, rs in sorted(strong_by_task.items()):
        luna = [r for r in runs if r["task_id"] == tid]
        L.append(f"| {tid} | {sum(r['pass'] for r in luna)}/{len(luna)} | {sum(r['pass'] for r in rs)}/{len(rs)} | "
                 f"${_mean([r['cost'] for r in luna]):.4f} | ${_mean([r['cost_usd'] for r in rs]):.4f} |")

    # expected routed outcome: a triggered run is replaced by the stronger model's
    # measured pass rate and cost on that task; untested tasks fall back to its mean
    strong_pass_all = _mean([r["pass"] for r in strong])
    strong_cost_all = _mean([r["cost_usd"] for r in strong])
    routed_pass, routed_cost = [], []
    for r in runs:
        if r["escalate"]:
            rs = strong_by_task.get(r["task_id"])
            routed_pass.append(_mean([x["pass"] for x in rs]) if rs else strong_pass_all)
            routed_cost.append(r["cost"] + (_mean([x["cost_usd"] for x in rs]) if rs else strong_cost_all))
        else:
            routed_pass.append(float(r["pass"]))
            routed_cost.append(r["cost"])
    rp, rc = _mean(routed_pass), _mean(routed_cost)
    luna_cpc = luna_cost / luna_pass if luna_pass else None
    routed_cpc = rc / rp if rp else None
    enable = (routed_cpc is not None and luna_cpc is not None and routed_cpc < luna_cpc
              and rp >= luna_pass - TOLERANCE_PP and len(fired) > 0)

    L.append(f"\n## Expected effect of routing on the {n} graded baseline runs\n")
    L.append("| policy | pass rate | $ per task | $ per correct answer |")
    L.append("|---|---|---|---|")
    L.append(f"| gpt-6-luna only | {100 * luna_pass:.1f}% | ${luna_cost:.4f} | ${luna_cpc:.4f} |")
    L.append(f"| luna, escalate on trigger | {100 * rp:.1f}% | ${rc:.4f} | "
             f"{'–' if routed_cpc is None else f'${routed_cpc:.4f}'} |")
    L.append(f"\n**Decision: {'enable' if enable else 'keep routing off'}.** "
             + ("Routing lowers cost per correct answer within the tolerance."
                if enable else
                "Routing does not lower cost per correct answer within the declared tolerance, "
                "so `agent_escalate` stays opt-in and off by default."))
    text = "\n".join(L) + "\n"
    (trial / "escalation_analysis.md").write_text(text, encoding="utf-8")
    (trial / "escalation_replay.json").write_text(json.dumps({"runs": runs, "enable": enable, "luna_pass": luna_pass,
                                                              "routed_pass": rp, "luna_cpc": luna_cpc,
                                                              "routed_cpc": routed_cpc}, indent=2), encoding="utf-8")
    return text


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(analyse(Path(sys.argv[1]), Path(sys.argv[2])))
