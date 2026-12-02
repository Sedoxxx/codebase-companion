"""Our own offline checks on the lecture-notes M3 artifacts (no model calls).

usage: python -X utf8 review/evidence/verify.py /path/to/lecture-notes
writes csv files next to this script and prints a short summary.

1. recompute the main-run table from the raw traces (not from results.json)
2. recompute pass^3 / pass@3 from the three runs
3. transcript-copy control: a heading plus the scoped asr scored by their own scorer
4. tool call counts, finish rejections and identical repeated saves from the traces
"""

import csv
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

repo = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(repo))
from lecture_notes.agent import validate_notes  # noqa: E402
from lecture_notes.evaluation import coverage, key_claim_score  # noqa: E402
from lecture_notes.transcript import load_transcript, render  # noqa: E402

out = Path(__file__).resolve().parent
VARIANTS = ("m2_loop", "lean_loop", "claim_check", "one_call_baseline")
spec = json.loads((repo / "eval/tasks.json").read_text(encoding="utf-8"))
tasks = {t["id"]: t for t in spec["tasks"]}
labels = json.loads((repo / "eval/key_claims.json").read_text(encoding="utf-8"))["tasks"]
transcript = load_transcript(repo / "eval" / spec["transcript"])


def events(path):
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def score(markdown, task, finished):
    cov = coverage(markdown, task["concepts"])["concept_coverage"] or 0
    key = key_claim_score(markdown, labels.get(task["id"]))["key_claim_score"]
    structure_ok = not validate_notes(markdown, task["start"], task["end"])["issues"]
    quality = key == 1 if key is not None else cov >= 0.75
    return finished and structure_ok and quality, structure_ok, cov, key


# 1 main run recomputed from traces
rows = []
for variant in VARIANTS:
    for tid, task in tasks.items():
        ev = events(repo / "eval/m3_results" / variant / f"{tid}.trace.jsonl")
        end = [e for e in ev if e["event"] == "run_end"][-1]
        responses = [e for e in ev if e["event"] == "model_response"]
        tokens = sum((e["response"].get("prompt_eval_count") or 0) + (e["response"].get("eval_count") or 0) for e in responses)
        finished = any(e["event"] == "final_answer" for e in ev)
        md_path = repo / "eval/m3_results" / variant / f"{tid}.md"
        markdown = md_path.read_text(encoding="utf-8") if md_path.exists() else ""
        ok, structure_ok, cov, key = score(markdown, task, finished)
        rows.append({"variant": variant, "task": tid, "finished": finished, "structure": structure_ok,
                     "m3_success": ok, "steps": end["steps"], "http_requests": len(
                         [e for e in ev if e["event"] == "model_request"]), "tokens": tokens,
                     "latency_s": end["latency_s"], "lexical": cov, "key": key})
with (out / "main_run_recomputed.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)

reported = {r["variant"] + r["id"]: r for r in json.loads((repo / "eval/m3_results/results.json").read_text(encoding="utf-8"))}
mismatch = [(r["variant"], r["task"]) for r in rows if reported[r["variant"] + r["task"]]["m3_success_proxy"] != r["m3_success"]
            or reported[r["variant"] + r["task"]]["tokens"] != r["tokens"]]
print("main run, recomputed from traces")
for v in VARIANTS:
    rs = [r for r in rows if r["variant"] == v]
    keys = [r["key"] for r in rs if r["key"] is not None]
    print(f"  {v:18} finish {sum(r['finished'] for r in rs):2}/20  structure {sum(r['structure'] for r in rs):2}/20  "
          f"m3 {sum(r['m3_success'] for r in rs):2}/20  key {statistics.mean(keys):.3f}  steps {statistics.mean(r['steps'] for r in rs):.2f}  "
          f"tokens {statistics.mean(r['tokens'] for r in rs):,.0f}  latency {statistics.mean(r['latency_s'] for r in rs):.2f}s")
print("  rows where results.json disagrees with the trace on success or tokens:", mismatch or "none")

# 2 pass^3 across three runs
runs = {"m2_loop": ["m3_results", "m3_passk_run2", "m3_passk_run3"]}
for v in ("lean_loop", "claim_check", "one_call_baseline"):
    runs[v] = ["m3_results", "m3_others_passk_run2", "m3_others_passk_run3"]
pk = []
for v, dirs in runs.items():
    per = defaultdict(list)
    for d in dirs:
        for r in json.loads((repo / "eval" / d / "results.json").read_text(encoding="utf-8")):
            if r["variant"] == v:
                per[r["id"]].append(bool(r["m3_success_proxy"]))
    totals = [sum(per[t][i] for t in per) for i in range(3)]
    strict = sum(all(x) for x in per.values())
    anyp = sum(any(x) for x in per.values())
    flips = sum(len(set(x)) > 1 for x in per.values())
    pk.append({"variant": v, "run1": totals[0], "run2": totals[1], "run3": totals[2], "pass^3": strict,
               "pass@3": anyp, "unstable_tasks": flips})
with (out / "pass_k_recomputed.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(pk[0]))
    w.writeheader()
    w.writerows(pk)
print("pass^3 recomputed:", [(p["variant"], p["run1"], p["run2"], p["run3"], p["pass^3"], p["pass@3"]) for p in pk])

# 3 transcript-copy control with their own scorer (no generation)
copy = []
for tid, task in tasks.items():
    segs = [s for s in transcript["segments"] if task["start"] <= s["start"] < task["end"]]
    markdown = "## Lecture notes\n\n" + render(segs).replace("–", "-")
    ok, structure_ok, cov, key = score(markdown, task, True)
    copy.append({"task": tid, "m3_success": ok, "structure": structure_ok, "lexical": round(cov, 3), "key": key})
with (out / "transcript_copy_control.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(copy[0]))
    w.writeheader()
    w.writerows(copy)
print(f"transcript copy control: m3 success {sum(c['m3_success'] for c in copy)}/20, failed "
      f"{[c['task'] for c in copy if not c['m3_success']]}")

# 4 tool use and loop failure modes in the main run
tool_rows = []
for v in VARIANTS[:3]:
    calls, errors, rejected_finish, repeated_saves, step_limit = Counter(), Counter(), 0, 0, 0
    for tid in tasks:
        ev = events(repo / "eval/m3_results" / v / f"{tid}.trace.jsonl")
        seen = set()
        for e in ev:
            if e["event"] == "tool_call":
                calls[e["action"]] += 1
                if e["action"] == "save_notes":
                    key = json.dumps(e["arguments"], sort_keys=True)
                    repeated_saves += key in seen
                    seen.add(key)
            if e["event"] == "observation" and "error" in e["result"]:
                errors[e["action"]] += 1
                rejected_finish += e["action"] == "finish"
        step_limit += [e for e in ev if e["event"] == "run_end"][-1]["status"] == "step_limit"
    tool_rows.append({"variant": v, **{f"calls_{k}": calls[k] for k in
                                       ("read_transcript", "search_transcript", "save_notes", "check_claims", "finish")},
                      "tool_errors": sum(errors.values()), "rejected_finish": rejected_finish,
                      "identical_repeated_saves": repeated_saves, "step_limit_runs": step_limit})
with (out / "tool_use_main_run.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(tool_rows[0]))
    w.writeheader()
    w.writerows(tool_rows)
for t in tool_rows:
    print("  tools", t)
