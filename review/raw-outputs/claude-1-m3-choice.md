# raw output: claude code, prompt 1 (m3 choice)

prompt: [../prompts/claude-1-m3-choice.md](../prompts/claude-1-m3-choice.md). Below is the agent's final report, unedited. The helper scripts it mentions were written in a temporary scratch folder; the parts of them that matter are re-implemented in `../evidence/verify.py`, so the paths quoted below are not in this repo.

---

Review of the lecture-notes M3 winner choice (commit 73aebc0)

The bookkeeping holds up. The argument for the winner does not.

All repo paths below are relative to `C:\Users\aymou\Documents\iu-study\constructor\F26\DevelopmentEcosystem\lecture-notes`. My read-only scripts are in `C:\Users\aymou\AppData\Local\Temp\claude\3b366b4c128c257d\9ae7bfa9-e314-44f1-a57b-ba8c915554a8\scratchpad\review\`:
- `recompute.py` and `agg.py`: rebuild every metric from the trace files.
- `shortcut.py`: scores a copied transcript with their scorer.
- `kc_probe.py`: re-scores key claims with timestamps removed.
- `fixed.py`: sensitivity check with the scorer fixed.

I did not change their repo; `git status` is clean. One ignored folder, `local_lecture_notes.egg-info/`, appeared at 22:12:09. I never installed anything, so another process made it (another agent was writing to the same scratchpad at 22:12:07).

**What holds up (fact):**
- I recomputed all 240 runs from the raw traces. All 80 per-task cells in the M3_REPORT table match exactly on success, calls, tokens and latency.
- All run-1 totals match: finish, structure, M3 success, key claims, lexical, steps, tokens in and out, latency, judge score and clarity.
- The repeat-run rows and the pass^3 / pass@3 table match.
- Failed runs are counted in the cost and success averages. Only the judge average drops the 4 lean_loop tasks with no draft, and the report says so (M3_REPORT.md:40-41).
- The pre-registration commit (1d8c7ef, 19:25:01Z) comes 3.5 minutes before the first trace (19:28:36Z).
- The label hash recorded in `configuration.json` (e5bcaab…) matches the committed `eval/key_claims.json`.

## Findings

**C1. Critical, fact. The success metric cannot tell the winner apart from a copied transcript.**
- Evidence: `shortcut.py` builds "# Notes" followed by the raw transcript text (`render(segments)`) for each task, with no model call, and scores it with their own functions (`evaluation.py:36-69`, `agent.py:76-92`, success rule at `evaluation.py:205-210`). Result:
  - M3 success 18/20, the same as m2_loop.
  - M2 success 20/20.
  - Lexical 97.5%.
  - Key claims 79.2%, higher than m2_loop's 66.7%.
  - It fails the same two tasks as the winner, t03 and t19.
  - The structure check only needs 80 characters, one heading and one in-range timestamp.
- Why it matters: the number that picks the winner measures copying, not note-making. 16 of 20 tasks are scored only by "3 of 4 concept words appear" (`evaluation.py:207-208`), and those concept lists are still marked "Coding-agent authored … not independently human verified" (`eval/tasks.json:5`). This is the exact weakness the M2 feedback raised (`M2_feedback.md:11,17`).
- Fix: add the copied transcript as a floor row in the table. Fail notes that are near-copies (length ratio or word overlap with the transcript). Extend human-checked key claims to all 20 tasks.

**C2. Critical, fact. The key-claim scorer reads timestamps as numbers, in both directions.**
- Evidence (cause): `normalize()` (`evaluation.py:31-33`) strips `%` and `:`. So "17%" becomes "17", "50%" becomes "50", "1%" and "~1%" become "1", and "[01:17:16]" becomes "01 17 16".
- Test 1: a deliberately wrong t17 note ("Initial posterior is 70%", cited at [01:17:16]) scores 1.0.
- Test 2: a fully correct t19 note cited at [02:01:50] scores 0.667, because the forbidden phrase "50%" matches the timestamp.
- In the real runs, t17: every t17 draft from every variant in every run states 70% as the first posterior, which is exactly the mishearing the M2 reviewer flagged.
  - lean_loop and the baseline pass t17 only because of a [01:17:xx] citation; with citations removed their score drops to 0.667 in all runs.
  - m2_loop run 1 passes because of a confused aside, "(from 17% to 67%? This is confusing)", while it also says "Initial Posterior (70%)" (`eval/m3_results/m2_loop/t17.md` lines 27, 31, 35).
- In the real runs, t19: claim_check's run-1 draft fails only because [02:01:50] matched "50%"; with citations removed it scores 1.0.
- Why it matters: the outcomes on the labelled tasks t03, t17 and t19, and m2_loop's "unstable" tasks, are scorer artifacts. t19 is close to unpassable for any note that cites the segment starting at 02:01:50, which falls inside the label's own evidence interval (`key_claims.json:97`). The "verified" labels were never tested against the scorer.
- Fix: strip citations before matching, keep `%` as part of the number, and match numbers with regex. Give each check one correct and one wrong reference note as a unit test. Then re-score.

**C3. Critical, fact plus judgment. Their own pre-registered main metric ranks the winner last, and the selection argument quietly switches metrics.**
- Evidence:
  - Pre-registration: "The primary comparison is key-claim quality subject to cost. Lexical coverage is a secondary continuity metric" (`git show 1d8c7ef:M3.md`, lines 157-158).
  - Key claims for m2_loop are 66.7% in all three runs (recomputed). lean_loop gets 91.7 / 79.2 / 91.7, the baseline 79.2 in every run.
  - With the scorer fixed (citations removed): m2_loop 0.667, baseline 0.708, lean_loop 0.833 / 0.708 / 0.833.
  - The "Rational selection" section (M3_REPORT.md:117-124) never mentions the key-claim column. It selects on M3 success, which for 16 tasks is the secondary lexical metric.
- Why it matters: the grade is for rationality against your own stated measure. The written argument does not follow that measure.
- Fix: argue from the primary metric (after fixing C2), or openly redefine the measure and explain why.

**C4. Critical, fact. The whole m2_loop vs baseline success gap is citation formatting.**
- Evidence:
  - In run 1, m2_loop passes and the baseline fails only on t11 and t20. Paired exact test p = 0.5; the 3-run per-task sign test gives p = 0.625.
  - Baseline t03 and t11 write citations in round brackets, "(00:06:07–00:08:35)", instead of square ones (`one_call_baseline/t03.md:1`, `t11.md:1`). t20 has no citations at all.
  - The loops get validator feedback after each save (`agent.py:158`). The baseline's save result is never checked (`agent.py:232`).
  - Their own M2 report says these format failures "are not evidence that those five baseline answers were factually wrong" (`docs/M2_REPORT.md:127-129`).
- Why it matters: the "quality" advantage claimed over the baseline is a format repair that a code check could do for zero model calls.
- Fix: add a code check plus one repair call to the baseline, or accept both bracket styles, then re-compare with a paired test.

**C5. Major, fact. The judge is the same model, has no human agreement check, and gets most of the verdicts I read wrong.**
- Evidence (setup): every judge request uses `qwen3:4b` with the same options and seed as the generator (`evaluation.py:72-95`). M3 reports no agreement with human labels, although the assignment requires it (`M3.md:46`).
- I read 7 judge traces and agree with one:
  - m2_loop t19 (`m3_results/m2_loop/t19.judge.trace.jsonl`, seq 3), disagree. The judge accepts "PPV is 5%" via 0.0099/0.0198 = 0.05 (it is 0.5). Its "quote" is the notes' own sentence, not the transcript. It accepts "the student miscalculated the PPV as 1%", while the lecture's answer is about 1% (`M2_REPORT.md:156`).
  - m2_loop t17, disagree. It accepts "initial posterior 70%" while its own evidence quotes "only 17%".
  - lean_loop t17, disagree. It accepts "increased 4× (from 70% to 67%)".
  - baseline t01, disagree. 3 of its 4 "unsupported" marks target things the note does not say: the note says marginal of Y, the judge claims it said X.
  - baseline t20, disagree. It accepts e^{-λ/b} labelled "rate b" while quoting "exponent minus B lambda".
  - baseline t19, disagree. It accepts 5%.
  - lean_loop t03, agree. It correctly flags the "product rule reduces variance" claim.
- "Highest faithfulness" depends on how you average. Per note, m2_loop has 94.2%. Pooled over claims, claim_check has fewer unsupported claims (8 of 151) than m2_loop (9 of 152).
- Their M2 report already said high judge scores are not proof (`M2_REPORT.md:140-147`).
- Fix: hand-label about 40 claims and report agreement, use a different and stronger judge, or drop the judge from the selection.

**C6. Major, fact. pass^3 does not measure run-to-run variance, and the "variants differ more than runs" claim is false for the decision that matters.**
- Evidence:
  - The baseline's 20 notes are byte-identical across all three runs (1,681 tokens every run), so its pass^3 is just its single-run result.
  - m2_loop runs 2 and 3 are byte-identical on 18 of 20 tasks. claim_check runs 2 and 3 are identical on 8 of 20.
  - Run 1 differs from both repeats on every task for m2_loop and claim_check. The divergence happens on identical requests (for example m2_loop t02, call 1).
  - Run 1 had the judge and all 4 variants interleaved. The repeats had no judge, and the other variants' repeats ran about 40 minutes later.
  - m2_loop's "unstable" tasks t03 and t17 flip because of the C2 artifacts. Its run-1 t03 note is correct but lacks the words "conditional" and "n variables".
  - The m2_loop vs baseline gap is 2 tasks per run, the same size as m2_loop's own 2 flipping tasks. The sentence at M3_REPORT.md:109-111 gives no numbers or test. Only claim_check is significantly worse (p = 0.0001).
- Fix: run 5 or more seeds (or the deployment sampling settings) for every variant under the same conditions in shuffled order. Report paired tests or confidence intervals.

**C7. Major, fact. The claim_check hypothesis was never tested because of a gate bug.**
- Evidence:
  - The gate is keyed on the save count (`agent.py:162,169-170`).
  - 133 `check_claims` calls in total: 118 came right after a rejected finish, only 2 followed a save on the model's own initiative.
  - After a check the model re-saved 78 times and finished 26 times. Of 86 back-to-back save pairs, 34 are byte-identical (median similarity 0.993). Each no-op re-save cancels the check. Finish was rejected 140 times.
  - Typical run-1 sequence (t03, seq 5 to 50): read, save, finish rejected, check, save, finish rejected, check, save, finish rejected, check, step limit.
  - The step cap stayed at 10 (`evaluation.py:191`, `agent.py:193`).
  - `check_claims` re-inserts the whole transcript interval every time (`agent.py:165`). t16 in runs 2 and 3 hit the 48,000-character guard (`model.py:24-25`); the next request was about 50.5k characters. The trace has no event for this: it reports 9 model calls but only 8 requests.
  - Ignoring the finish flag, the drafts are as good as m2_loop's: structure 20/20, draft-quality success 18/20.
- "claim_check rejected its hypothesis" (M3_REPORT.md:77-78) is not supported. M1's own failure map predicted this loop: "detect unchanged outputs" (`M1.md:55`).
- Fix: key the gate on a hash of the draft content, run the check from code after each save, return only numbers or a diff, raise the step cap, then rerun.

**C8. Major, fact. lean_loop bundles about 7 changes, and its failures are not the mechanism it was meant to test.**
- Differences from m2_loop:
  1. Search removed from the allowed actions (`agent.py:17-18`).
  2. One read only, with arguments that must equal the interval exactly as floats (`agent.py:126-127`).
  3. At most 2 saves (`agent.py:152-153`).
  4. Step cap 4 instead of 10 (`agent.py:193`).
  5. A prompt addendum (`agent.py:61-66`).
  6. The base prompt still lists `search_transcript` and says "you may revisit passages or search" (`agent.py:46-49`), which contradicts the addendum.
  7. The retry after a failed first call uses up 1 of the 4 steps (`agent.py:220-223`).
- The failures are identical in all 3 runs:
  - t05: a 3000-token runaway inside the reason field (seq 8).
  - t06: the same full read issued again three times and rejected (seq 11, 16, 21).
  - t09: a runaway on the first call, a retry, then "finish" three times without ever reading (seq 3, 4, 8, 13, 18).
  - t16: a typo, `end=428.32` instead of 4286.32 (seq 5), then a runaway (seq 8).
- Over 60 runs, lean_loop has 9 runaways and m2_loop has 0. All variants lost the reason-length limit in this commit (the 240-character cap was removed; `git diff 039c2b6 1d8c7ef`). That change enabled the runaways.
- The report says "The predicted long-task risk appeared on t16" (M3_REPORT.md:75). The trace shows a typo plus a runaway. The long tasks t08 and t20 passed in every run.
- So the actual hypothesis, that one full read is enough, is supported by the 16 drafts it produced, which have the best key-claim scores. The "plan-and-execute" label is also wrong: there is no planning step, only the same action loop (`agent.py:212-254`).
- Fix: accept the interval with a tolerance (or have code do the read), allow a retry at any step, cap the reason field, fix the prompt, then rerun.

**C9. Major, fact. lean_loop's cost numbers are cherry-picked, and the latency result is hidden.**
- Evidence:
  - "saves about one quarter of calls/tokens" (M3_REPORT.md:120) compares against m2_loop's most expensive run (run 1: 4.15 calls, 7,092 tokens).
  - Over 3 runs: m2_loop 3.83 calls and 6,342 tokens vs lean_loop 3.15 calls and 5,508 tokens, so 18% fewer calls and 13% fewer tokens.
  - lean_loop takes 9.28 / 9.72 / 9.56 s per task, vs m2_loop at 8.10 (excluding the cold start) / 7.19 / 7.31 s. lean_loop is about 26% slower, and its output tokens are higher (1,374 vs 1,136).
  - The pre-registered latency hypothesis is refuted, and the report does not say so.
- Fix: report means and spreads over 3 runs, and report the latency result.

**C10. Major, judgment backed by facts. The variant set cannot answer the question that decides the winner.**
- Evidence:
  - The M2 feedback asked whether the loop earns its cost on full lectures (`M2_feedback.md:23`). M1 justified an agent because lectures are too big for one prompt (`M1.md:20-21`).
  - Every task is 70 to 650 seconds of audio. The baseline's largest prompt is 1,651 tokens.
  - m2_loop read the full interval in 60 of 60 runs, so its searches are redundant: 36 searches, 14 with no hits.
  - The main real error is mis-transcribed numbers (70% instead of 17% in every t17 draft). No variant uses the existing `--context` glossary feature, and the eval never passes context (`agent.py:199-200`, `evaluation.py:190-191`).
- Fix: add long-interval tasks and a context-engineering variant, for example supplying the course notes as context.

**C11. Minor, fact. The baseline changes the prompt as well as the loop.**
- Evidence: the baseline system prompt (`agent.py:206-210`) drops the SYSTEM rules on student questions, useful structure and per-bullet citations.
- Why it matters: the m2_loop vs baseline comparison mixes the effect of the loop with the effect of the prompt.
- Fix: give the baseline the same SYSTEM text.

**C12. Minor, fact. Tracing and run-identity gaps.**
- The context-budget error is raised before anything is logged (`model.py:24-25`).
- The save observation contains the output path, which includes the run folder and variant name (`agent.py:158`). The prompts therefore differ across runs; m2_loop t03 run 2 vs run 3 diverges on the request.
- Fix: log the error before raising it, and replace the path with a fixed placeholder.

## Reported vs recomputed (run 1, from `*.trace.jsonl`)

Format: success; model calls; tokens; latency. Every cell matched to within 0.01 s. All 80 cells were checked; these are the tasks chosen on purpose.

| Task (why chosen) | Variant | Reported | Recomputed | What the trace and note show |
|---|---|---|---|---|
| t01 (first task, cold load) | m2_loop | ✓;4;4,624;59.04 | ✓;4;4,624;59.04 | 59 s is the model loading |
| | lean_loop | ✓;3;3,368;4.01 | same | |
| | claim_check | ✓;9;20,532;10.50 | same | finish rejected twice |
| | baseline | ✓;1;1,154;3.83 | same | |
| t03 (variants disagree) | m2_loop | ✗;3;3,692;5.55 | same | correct note; lexical false negative |
| | lean_loop | ✓;3;4,175;6.37 | same | passes despite a wrong "reduces variance" claim |
| | claim_check | ✗;10;35,753;19.26 | same | step limit; draft key claims 1.0 |
| | baseline | ✗;1;1,155;3.85 | same | round-bracket citations; key claims 0.5 |
| t09 (random) | m2_loop | ✓;4;6,045;6.28 | same | |
| | lean_loop | ✗;4;5,167;20.00 | same | runaway, then 3 finishes with no draft |
| | claim_check | ✗;10;40,097;20.16 | same | |
| | baseline | ✓;1;1,364;3.88 | same | |
| t11 (baseline-only fail) | m2_loop | ✓;3;4,683;6.02 | same | |
| | lean_loop | ✓;3;4,915;6.23 | same | |
| | claim_check | ✗;10;43,846;23.89 | same | |
| | baseline | ✗;1;1,597;4.10 | same | fails only on round brackets |
| t16 (long; most claim_check tokens) | m2_loop | ✓;4;11,057;14.98 | same | |
| | lean_loop | ✗;2;4,416;20.54 | same | end=428.32 typo, then runaway |
| | claim_check | ✗;10;60,314;27.56 | same | |
| | baseline | ✓;1;2,845;9.17 | same | |
| t17 (labelled; m2_loop flips) | m2_loop | ✓;4;9,374;9.58 | same | states 70% as the first posterior |
| | lean_loop | ✓;3;7,157;9.70 | same | passes only via a [01:17:xx] citation |
| | claim_check | ✗;10;49,813;21.59 | same | also says 70% |
| | baseline | ✓;1;3,108;10.26 | same | passes only via a citation |
| t19 (worst; slowest claim_check) | m2_loop | ✗;5;11,364;14.17 | same | wrongly says the lecture's answer is 5% |
| | lean_loop | ✗;3;6,021;9.13 | same | says about 1% (correct); fails on wording and "50" |
| | claim_check | ✗;8;58,903;38.40 | same | finished; fails only because [02:01:50] matched "50%" |
| | baseline | ✗;1;1,985;6.24 | same | says 5% and flags it as unclear |
| t20 (longest interval) | m2_loop | ✓;4;8,307;6.55 | same | |
| | lean_loop | ✓;3;6,825;7.97 | same | |
| | claim_check | ✗;10;55,633;25.74 | same | |
| | baseline | ✗;1;2,399;5.27 | same | no citations |

Totals, all matching the report:
- Run 1: m2_loop 18/20, 4.15 calls, 7,092 tokens, 10.65 s. lean_loop 15/20, 3.15, 5,455, 9.28 s. claim_check 4/20, 9.65, 38,942, 21.43 s. Baseline 16/20, 1, 1,681, 5.48 s.
- m2_loop repeats: 3.65 calls, 5,923 tokens, 7.19 s; and 3.70, 6,012, 7.31 s.
- pass^3 / pass@3: m2_loop 17/19, lean_loop 14/15, claim_check 1/13, baseline 16/16.

## My verdict on the winner

I would not confirm m2_loop on this evidence. The report's argument rests on four pillars, and none holds:
- M3 success: tied by a copied transcript (C1).
- Judge faithfulness: unvalidated, and wrong in most traces I read (C5).
- pass^3: does not measure variance (C6).
- The win over the baseline: citation format (C4).

What the evidence actually supports:
- claim_check, as built, is worse (p = 0.0001), but that comes from the gate bug (C7).
- lean_loop, as built, fails to finish 4 of 20 tasks in every run, from harness brittleness (C8).
- m2_loop and the baseline cannot be separated on content quality (p = 0.5).

On the team's own measure (quality first, then cost), the tie goes to cost. That favours the **one_call_baseline**: it wins their pre-registered primary metric (79.2 vs 66.7), finishes 60/60, and uses 3.8x fewer tokens and about 1.4x less warm latency. It needs a free code check for citation format.

If the team insists that the raw output must pass the structure check, m2_loop is the only configuration that does so in 60 of 60 runs. Then it is defensible, but the honest reason is that "save_notes feedback fixes citation format", not grounding.

**Confidence:**
- About 55% that the baseline, or baseline plus a validator, is the more rational pick.
- About 15% that the report's argument as written is sound.
- High confidence (about 85%) that the evidence is not enough for any choice between m2_loop and the baseline until C1, C2 and C7 are fixed and rerun.

## What I could not check

- I did not run the model. So I could not rerun claim_check or lean_loop with the bugs fixed, or score the copied transcript with the judge. My view that the judge would rate a verbatim copy as fully supported is a judgment.
- I could not listen to the audio. My calls on whether claims are right use the transcript text in the traces, their M2 report's arithmetic (`M2_REPORT.md:151-156`) and the label descriptions.
- I read 7 of the 76 judge traces and about 12 of the 236 drafts, not all of them.
- The cause of the run-1 vs repeat differences (I suspect GPU or prompt-cache state) is unproven.
- I could not verify the "human-verified 2026-11-18" claim beyond the text in the label file.
- I did not watch the demo video or reproduce A100 latency.
- Outside the scope you set: all M3 commits are dated 18.11.2026, after the deadline of 16.11.2026 stated in `M3.md:2`. They may have had an extension.
