"""Our checks of the claude M3-choice findings (C2, C3, C4, C6, C9), no model calls.

usage: python -X utf8 review/evidence/verify_m3_choice.py /path/to/lecture-notes
"""

import json
import sys
from pathlib import Path

repo = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(repo))
from lecture_notes.evaluation import key_claim_score  # noqa: E402

labels = json.loads((repo / "eval/key_claims.json").read_text(encoding="utf-8"))["tasks"]
RUNS = {"m2_loop": ["m3_results", "m3_passk_run2", "m3_passk_run3"]}
for v in ("lean_loop", "claim_check", "one_call_baseline"):
    RUNS[v] = ["m3_results", "m3_others_passk_run2", "m3_others_passk_run3"]


def results(d, v):
    return [r for r in json.loads((repo / "eval" / d / "results.json").read_text(encoding="utf-8")) if r["variant"] == v]


# C2: the scorer reads timestamps as numbers
wrong_t17 = "# Notes\n\n- [01:17:16] The initial posterior is 70%. A tenfold prior gives 67%, about 4 times higher.\n"
right_t19 = ("# Notes\n\n- [02:00:08] A 99% true negative rate means a 1% false positive rate.\n"
             "- [02:01:50] Because the disease is rare, the posterior is about 1%.\n")
right_t19_no_ts = right_t19.replace("[02:01:50]", "[02:02:10]")
print("C2 wrong t17 note (70%, cites 01:17:16):", key_claim_score(wrong_t17, labels["t17"])["key_claim_score"])
print("C2 correct t19 note citing 02:01:50:", key_claim_score(right_t19, labels["t19"])["key_claim_score"])
print("C2 same t19 note citing 02:02:10:", key_claim_score(right_t19_no_ts, labels["t19"])["key_claim_score"])

# C3: key-claim score per variant per run (the pre-registered primary metric)
for v, dirs in RUNS.items():
    row = []
    for d in dirs:
        s = [r["key_claim_score"] for r in results(d, v) if r["id"] in labels]
        row.append(round(100 * sum(x or 0 for x in s) / len(s), 1))
    print("C3 key claims %", v, row)

# C4: the m2_loop vs baseline gap in run 1
m2 = {r["id"]: r["m3_success_proxy"] for r in results("m3_results", "m2_loop")}
bl = {r["id"]: r["m3_success_proxy"] for r in results("m3_results", "one_call_baseline")}
print("C4 run 1: m2 pass / baseline fail:", [t for t in m2 if m2[t] and not bl[t]],
      "| baseline pass / m2 fail:", [t for t in m2 if bl[t] and not m2[t]])
for t in ("t03", "t11", "t20"):
    first = (repo / "eval/m3_results/one_call_baseline" / f"{t}.md").read_text(encoding="utf-8").splitlines()[0]
    print("C4 baseline", t, "first line:", first[:70])

# C6: repeat runs byte-identical
for v, (a, b) in (("m2_loop", RUNS["m2_loop"][1:]), ("claim_check", RUNS["claim_check"][1:])):
    same = sum((repo / "eval" / a / v / f"{t}.md").exists() and (repo / "eval" / b / v / f"{t}.md").exists()
               and (repo / "eval" / a / v / f"{t}.md").read_bytes() == (repo / "eval" / b / v / f"{t}.md").read_bytes()
               for t in m2)
    print("C6", v, "run 2 vs run 3 byte-identical notes:", same, "/ 20")

# C9: cost and latency over the 3 runs
for v in ("m2_loop", "lean_loop"):
    calls, toks, lat, lat_warm = [], [], [], []
    for d in RUNS[v]:
        rs = results(d, v)
        calls += [r["model_calls"] for r in rs]
        toks += [r["tokens"] for r in rs]
        lat += [r["latency_s"] for r in rs]
        lat_warm += [r["latency_s"] for r in rs if not (d == "m3_results" and r["id"] == "t01")]
    n = len(calls)
    print(f"C9 {v} over 3 runs: calls {sum(calls)/n:.2f}, tokens {sum(toks)/n:.0f}, "
          f"latency {sum(lat)/n:.2f} s, latency without the run-1 cold start {sum(lat_warm)/len(lat_warm):.2f} s")
