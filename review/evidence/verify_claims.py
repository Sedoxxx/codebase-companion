"""Our spot checks of specific model findings, over all 240 agent traces (no model calls).

usage: python -X utf8 review/evidence/verify_claims.py /path/to/lecture-notes
"""

import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

repo = Path(sys.argv[1]).resolve()
spec = {t["id"]: t for t in json.loads((repo / "eval/tasks.json").read_text(encoding="utf-8"))["tasks"]}
RUNS = {"m2_loop": ["m3_results", "m3_passk_run2", "m3_passk_run3"]}
for v in ("lean_loop", "claim_check", "one_call_baseline"):
    RUNS[v] = ["m3_results", "m3_others_passk_run2", "m3_others_passk_run3"]


def traces(variant):
    for d in RUNS[variant]:
        for tid in spec:
            p = repo / "eval" / d / variant / f"{tid}.trace.jsonl"
            yield d, tid, [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


out = {}

# T3: every successful read covers the full interval; out-of-range end values
full = partial = 0
bad_bounds = []
for v in ("m2_loop", "lean_loop", "claim_check"):
    for d, tid, ev in traces(v):
        obs = {e["step"]: e for e in ev if e["event"] == "observation"}
        for e in ev:
            if e["event"] == "tool_call" and e["action"] == "read_transcript":
                ok = "error" not in obs[e["step"]]["result"]
                a = e["arguments"]
                if ok:
                    if a.get("start") == spec[tid]["start"] and a.get("end") == spec[tid]["end"]:
                        full += 1
                    else:
                        partial += 1
                elif a.get("end", 0) < spec[tid]["start"] or a.get("end", 0) > spec[tid]["end"]:
                    bad_bounds.append((v, d, tid, a.get("end"), spec[tid]["end"]))
out["T3 successful reads: full interval / sub-range"] = (full, partial)
out["T3 out-of-range end values"] = Counter((v, tid, b, t) for v, d, tid, b, t in bad_bounds)

# T7: output-limit model errors
length = Counter()
for v in ("m2_loop", "lean_loop", "claim_check"):
    for d, tid, ev in traces(v):
        for e in ev:
            if e["event"] == "model_response" and e["response"].get("done_reason") == "length":
                length[(v, tid)] += 1
out["T7 done_reason=length by (variant, task)"] = dict(length)

# T10: m2 finishes right after the first save without structural issues, content never revised after a clean save
after_clean = resave_after_clean = 0
for d, tid, ev in traces("m2_loop"):
    saves = [e for e in ev if e["event"] == "observation" and e["action"] == "save_notes"]
    clean = [s for s in saves if not s["result"].get("issues")]
    if clean:
        first_clean = clean[0]["step"]
        later_saves = [s for s in saves if s["step"] > first_clean]
        resave_after_clean += bool(later_saves)
        nxt = [e for e in ev if e["event"] == "tool_call" and e["step"] == first_clean + 1]
        after_clean += bool(nxt and nxt[0]["action"] == "finish")
out["T10 m2 runs: finish right after first clean save / re-saved after a clean save"] = (after_clean, resave_after_clean)

# T11: gate rejections on a draft byte-identical to one already checked
identical_rejected = 0
runs_hit = set()
for d, tid, ev in traces("claim_check"):
    checked = set()
    current = None
    for e in ev:
        if e["event"] == "tool_call" and e["action"] == "save_notes":
            current = hashlib.sha256(e["arguments"]["markdown"].strip().encode()).hexdigest()
        if e["event"] == "observation" and e["action"] == "check_claims" and "error" not in e["result"]:
            checked.add(current)
        if e["event"] == "observation" and e["action"] == "finish" and "has not passed" in e["result"].get("error", ""):
            if current in checked:
                identical_rejected += 1
                runs_hit.add((d, tid))
out["T11 gate rejections on an already-checked identical draft / runs"] = (identical_rejected, len(runs_hit))

# T13: baseline output identical across the 3 runs
same = 0
for tid in spec:
    texts = {(repo / "eval" / d / "one_call_baseline" / f"{tid}.md").read_text(encoding="utf-8") for d in RUNS["one_call_baseline"]}
    same += len(texts) == 1
out["T13 baseline tasks with byte-identical notes in all 3 runs"] = same

# T20: source_reads counts a search as a read
r = [x for x in json.loads((repo / "eval/m3_results/results.json").read_text(encoding="utf-8"))
     if x["variant"] == "m2_loop" and x["id"] == "t19"][0]
out["T20 m2 t19 source_reads"] = r["trajectory"]["source_reads"]

# C-claim: m2 'passed check_claims' style invented verdict before a rejected finish (claim_check, main run)
invented = []
for d, tid, ev in traces("claim_check"):
    if d != "m3_results":
        continue
    obs = {e["step"]: e for e in ev if e["event"] == "observation"}
    for e in ev:
        if e["event"] == "decision" and e["decision"].get("action") == "finish":
            reason = e["decision"].get("reason", "")
            if re.search(r"pass(ed|es) (the )?check_claims", reason, re.I) and "error" in obs[e["step"]]["result"]:
                invented.append((tid, e["step"]))
out["T16 main run: finish reason claims check passed but gate rejects (task, step)"] = invented

for k, v in out.items():
    print(f"{k}: {v}")
