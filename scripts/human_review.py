"""Blind human review of judged answers and judge agreement.

usage:
    python scripts/human_review.py sample results/m3-eval --per-system 3
    # fill items.csv and answers.csv in results/m3-eval/human_review
    python scripts/human_review.py agreement results/m3-eval

sample picks judged answers stratified by system, hides the system name and the
judge verdicts, and writes a sheet to read plus two csv files to fill in.
agreement compares the filled labels with the judge on the same rubric.
"""

import argparse
import csv
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from companion.report import PASS_COVERAGE, merged_rows  # noqa: E402
from companion.tasks import load_tasks  # noqa: E402

REVIEW_DIR = "human_review"


def _yes(value: str) -> bool | None:
    v = (value or "").strip().lower()
    if v in {"1", "y", "yes", "true"}:
        return True
    if v in {"0", "n", "no", "false"}:
        return False
    return None


def sample(out: Path, per_system: int, seed: int) -> Path:
    # labels do not depend on the judge, so sampling only needs finished runs
    rows = [r for r in merged_rows(out) if not r.get("error") and r.get("answer")]
    tasks = {t["id"]: t for t in load_tasks("eval")}
    rng = random.Random(seed)
    picked, used_tasks = [], set()
    for system in sorted({r["system"] for r in rows}):
        pool = [r for r in rows if r["system"] == system]
        rng.shuffle(pool)
        # prefer tasks not used yet so the sample covers more tickets
        pool.sort(key=lambda r: r["task_id"] in used_tasks)
        for r in pool[:per_system]:
            picked.append(r)
            used_tasks.add(r["task_id"])
    rng.shuffle(picked)

    review = out / REVIEW_DIR
    review.mkdir(exist_ok=True)
    key, sheet, items = {}, [], []
    sheet.append("# Human review sheet\n")
    sheet.append("Read each answer and fill `items.csv` (one row per checklist item) and `answers.csv` "
                 "(one row per answer). Do not open `key.json` or the judgments before you finish.\n")
    for n, r in enumerate(picked, 1):
        sid = f"A{n:02d}"
        task = tasks[r["task_id"]]
        key[sid] = {"system": r["system"], "task_id": r["task_id"], "run": r["run"], "attempt_id": r.get("attempt_id")}
        sheet.append(f"\n---\n\n## {sid} ({task['repo']})\n")
        sheet.append(f"**Ticket:** {task['ticket']}\n")
        if task.get("clarification"):
            sheet.append(f"**Developer reply if the agent asked:** {task['clarification']}\n")
        sheet.append("**Checklist:**\n")
        for item in task["checklist"]:
            where = f" (gold: `{item['span'][0]}:{item['span'][1]}-{item['span'][2]}`)" if item.get("span") else ""
            sheet.append(f"- [{item['id']}] {item['fact']}{where}")
            items.append({"sample_id": sid, "item": item["id"], "fact": item["fact"], "covered": "", "note": ""})
        sheet.append("\n**Answer:**\n")
        sheet.append("\n".join("> " + line for line in (r["answer"] or "(empty answer)").splitlines()))
    (review / "sheet.md").write_text("\n".join(sheet) + "\n", encoding="utf-8")
    (review / "key.json").write_text(json.dumps(key, indent=2), encoding="utf-8")
    with (review / "items.csv").open("x", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["sample_id", "item", "fact", "covered", "note"])
        w.writeheader()
        w.writerows(items)
    with (review / "answers.csv").open("x", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["sample_id", "critical_error", "recommendation", "note"])
        w.writeheader()
        w.writerows({"sample_id": sid, "critical_error": "", "recommendation": "", "note": ""} for sid in key)
    (review / "protocol.json").write_text(json.dumps({"seed": seed, "per_system": per_system,
                                                       "n_answers": len(key), "n_items": len(items)}, indent=2),
                                          encoding="utf-8")
    return review


def _kappa(pairs: list[tuple[bool, bool]]) -> float | None:
    # cohen's kappa for two raters and two labels
    n = len(pairs)
    if not n:
        return None
    observed = sum(a == b for a, b in pairs) / n
    p_a = sum(a for a, _ in pairs) / n
    p_b = sum(b for _, b in pairs) / n
    expected = p_a * p_b + (1 - p_a) * (1 - p_b)
    return None if expected == 1 else (observed - expected) / (1 - expected)


def agreement(out: Path, label_set: str = "") -> str:
    # labels picks a second label set, e.g. "assistant" reads items.assistant.csv
    tag = f".{label_set}" if label_set else ""
    who = label_set or "human"
    review = out / REVIEW_DIR
    key = json.loads((review / "key.json").read_text(encoding="utf-8"))
    rows = {(r["system"], r["task_id"], r["run"]): r for r in merged_rows(out)}
    with (review / f"items{tag}.csv").open(encoding="utf-8") as f:
        human_items = list(csv.DictReader(f))
    with (review / f"answers{tag}.csv").open(encoding="utf-8") as f:
        human_answers = {a["sample_id"]: a for a in csv.DictReader(f)}

    item_pairs, disagreements, per_answer = [], [], []
    for sid, k in key.items():
        r = rows[(k["system"], k["task_id"], k["run"])]
        if r.get("coverage") is None:
            raise SystemExit(f"{sid}: no valid judgment yet for {k['system']} {k['task_id']} r{k['run']}")
        judge_items = {i["id"]: i["covered"] for i in r.get("items") or []}
        labels = [h for h in human_items if h["sample_id"] == sid]
        human_cov = [_yes(h["covered"]) for h in labels]
        if any(v is None for v in human_cov):
            raise SystemExit(f"{sid}: every item needs covered = yes or no")
        for h, v in zip(labels, human_cov):
            item_pairs.append((v, judge_items[h["item"]]))
            if v != judge_items[h["item"]]:
                disagreements.append(f"{sid} item {h['item']} ({k['system']} {k['task_id']} r{k['run']}): "
                                     f"{who}={'yes' if v else 'no'}, judge={'yes' if judge_items[h['item']] else 'no'}"
                                     + (f", note: {h['note']}" if h.get("note") else ""))
        a = human_answers[sid]
        human_crit = _yes(a["critical_error"])
        human_rec = int(a["recommendation"]) if a["recommendation"].strip() else None
        if human_crit is None or human_rec not in (0, 1, 2):
            raise SystemExit(f"{sid}: answers.csv needs critical_error yes/no and recommendation 0-2")
        human_coverage = sum(human_cov) / len(human_cov)
        # same pass rule as the report, with the human verdicts in place of the judge ones
        human_pass = (human_coverage >= PASS_COVERAGE and r["localization"] == 1 and not human_crit
                      and r["n_citations"] > 0 and r["citation_validity"] == 1.0)
        per_answer.append({"sample_id": sid, **k, "human_coverage": human_coverage, "judge_coverage": r["coverage"],
                           "human_critical": human_crit, "judge_critical": r["critical_error"],
                           "human_recommendation": human_rec, "judge_recommendation": r["recommendation"],
                           "human_pass": human_pass, "judge_pass": r["pass"]})

    n_items = len(item_pairs)
    item_agree = sum(a == b for a, b in item_pairs) / n_items
    human_stricter = sum(1 for h, j in item_pairs if j and not h)
    judge_stricter = sum(1 for h, j in item_pairs if h and not j)
    crit_agree = sum(p["human_critical"] == p["judge_critical"] for p in per_answer)
    rec_agree = sum(p["human_recommendation"] == p["judge_recommendation"] for p in per_answer)
    pass_agree = sum(p["human_pass"] == p["judge_pass"] for p in per_answer)
    cov_gap = sum(abs(p["human_coverage"] - p["judge_coverage"]) for p in per_answer) / len(per_answer)
    kappa = _kappa(item_pairs)
    n = len(per_answer)

    lines = [f"# Judge agreement with {who} labels\n",
             f"{n} answers, {n_items} checklist items, labelled blind (system names and judge verdicts hidden).\n",
             "| measure | agreement |", "|---|---|",
             f"| checklist items | {sum(a == b for a, b in item_pairs)}/{n_items} ({item_agree:.0%}) |",
             f"| cohen's kappa on items | {kappa:.2f} |" if kappa is not None else "| cohen's kappa on items | undefined |",
             f"| critical error flag | {crit_agree}/{n} |",
             f"| recommendation score 0-2 | {rec_agree}/{n} exact |",
             f"| task pass / fail | {pass_agree}/{n} |",
             f"| mean absolute coverage gap | {cov_gap:.2f} |",
             f"\nOn items where they differ, the judge was stricter {judge_stricter} times and the "
             f"{who} labels were stricter {human_stricter} times.\n"]
    if disagreements:
        lines.append("## Item disagreements\n")
        lines += [f"- {d}" for d in disagreements]
    lines.append("\n## Per answer\n")
    lines.append("| sample | system | task | run | coverage human / judge | critical human / judge | "
                 "recommendation human / judge | pass human / judge |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for p in per_answer:
        lines.append(f"| {p['sample_id']} | {p['system']} | {p['task_id']} | {p['run']} | "
                     f"{p['human_coverage']:.2f} / {p['judge_coverage']:.2f} | {p['human_critical']} / {p['judge_critical']} | "
                     f"{p['human_recommendation']} / {p['judge_recommendation']} | {p['human_pass']} / {p['judge_pass']} |")
    text = "\n".join(lines) + "\n"
    (review / f"agreement{tag}.md").write_text(text, encoding="utf-8")
    (review / f"agreement{tag}.json").write_text(json.dumps({
        "n_answers": n, "n_items": n_items, "item_agreement": item_agree, "item_kappa": kappa,
        "critical_agreement": crit_agree / n, "recommendation_agreement": rec_agree / n,
        "pass_agreement": pass_agree / n, "mean_abs_coverage_gap": cov_gap,
        "judge_stricter_items": judge_stricter, "human_stricter_items": human_stricter,
        "per_answer": per_answer}, indent=2, default=str), encoding="utf-8")
    return text


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("sample")
    s.add_argument("out", type=Path)
    s.add_argument("--per-system", type=int, default=3)
    s.add_argument("--seed", type=int, default=2026)
    a = sub.add_parser("agreement")
    a.add_argument("out", type=Path)
    a.add_argument("--labels", default="", help="label set suffix, e.g. assistant")
    args = p.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.command == "sample":
        print(f"wrote {sample(args.out, args.per_system, args.seed)}")
    else:
        print(agreement(args.out, args.labels))


if __name__ == "__main__":
    main()
