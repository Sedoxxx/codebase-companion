## Tools and decisions review: lecture-notes @ 73aebc0 (read-only)

**Scope.** I read `lecture_notes/agent.py`, `model.py`, `evaluation.py`, `trace.py`, `transcript.py` and `docs/M3_REPORT.md`. I parsed all 240 agent traces: 4 variants × 3 runs × 20 tasks, covering `m3_results`, `m3_passk_run2/3` and `m3_others_passk_run2/3`. The `*.judge.trace.jsonl` files were left out. I did not run Ollama, did not run the tests, and changed nothing in the repo.

**Scripts** (all read-only, in the scratchpad):
- `C:\Users\aymou\AppData\Local\Temp\claude\3b366b4c128c257d\9ae7bfa9-e314-44f1-a57b-ba8c915554a8\scratchpad\tool_audit.py`: calls per tool per variant and per run, error types, what the model does after each error, model errors, failure modes.
- `C:\Users\aymou\AppData\Local\Temp\claude\3b366b4c128c257d\9ae7bfa9-e314-44f1-a57b-ba8c915554a8\scratchpad\audit2.py`: claim_check gate, what happens after check_claims, misread verdicts, searches.
- `C:\Users\aymou\AppData\Local\Temp\claude\3b366b4c128c257d\9ae7bfa9-e314-44f1-a57b-ba8c915554a8\scratchpad\audit3.py`: determinism across runs, reasons for re-saves, check_claims numbers, model_error runs.
- `C:\Users\aymou\AppData\Local\Temp\claude\3b366b4c128c257d\9ae7bfa9-e314-44f1-a57b-ba8c915554a8\scratchpad\show.py`: prints a trace step by step.

Run any of them as `python -I <script> <repo_root>`.

**Notation.** "rN" is the run (r1 = `m3_results`, r2/r3 = the repeat folders), "sN" is the step. [F] means fact (counted or read). [J] means judgment.

**Headline.** The claim_check variant's failure is mostly caused by how the gate and the check tool are designed, not by the model rewriting notes (T11).

---

### A. Tools (question 1)

**T1. Minor. The schema and the runtime accept different arguments. [F] for the evidence, [J] for the impact.**
- Evidence [F]:
  - `agent.py:26-31`: all argument keys (`start`, `end`, `query`, `markdown`) sit in one shared `arguments` object. None of them is required, nothing ties keys to an action, there are no numeric bounds, and `additionalProperties` is false.
  - `agent.py:117-118`: the runtime demands the exact key set for each action.
  - So the schema allows things the runtime rejects, for example `finish` with `markdown`, `read_transcript` with `{}`, or `save_notes` with `query`.
  - The lean schema still offers `query` even though search is removed. You can see this in the `format` sent in `eval/m3_results/lean_loop/t09.trace.jsonl` seq 2.
  - `reason` has no length cap (`agent.py:24`).
  - Observed: 0 of 949 decisions had a wrong key set, and 0 had an action outside the enum.
- Why it matters [J]: the gap never fired with qwen3:4b, so it is latent today. The real cost of the loose schema shows up as wrong bound values (T3) and runaway `reason` text (T7).
- Fix [J]:
  - One `anyOf` branch per action, each with `action: {const}`, its own `required` keys and `additionalProperties: false`.
  - Build the schema from the task interval and the tool state (see T12).
  - Add `maxLength` on `reason`. Check that Ollama's grammar actually enforces these keywords; if it doesn't, enforce them in code.

**T2. Minor. The tool descriptions in the system prompt are incomplete and contradict the variants. [F] for the evidence, [J] for the impact.**
- Evidence [F]:
  - The tool list (`agent.py:44-47`) never mentions `check_claims`. Its only mention is "call check_claims() before finish" (`agent.py:69`), with nothing about what it returns. It returns no verdict (T5).
  - lean_loop gets the base prompt, which advertises `search_transcript` and says "you may revisit passages or search" (`agent.py:45,49`). The lean addendum then forbids both (`agent.py:62-65`).
  - The `read_transcript` description does not say that one call can return the whole interval, or that output is cut at about 18,000 characters with a `next_start` value (`agent.py:133-140`).
  - "Correct the arguments, try another tool or report the limit" (`agent.py:57`) asks for something no tool supports: `finish` requires a draft (`agent.py:167-168`).
- Fix [J]: generate the tool list for each variant from the same enum. Describe what `check_claims` returns. Remove search and revisit wording for lean. Either add a `give_up(reason)` action or remove "report the limit".

**T3. Major. `read_transcript` makes the model choose bounds that are fixed in practice, and typing those numbers is the main source of tool errors. [F] for the evidence, [J] for the impact.**
- Evidence [F]:
  - 178 of 178 successful reads covered exactly the full assigned interval (m2 60, lean 54, claim_check 64).
  - Not one run chose a sub-range.
  - No read was ever truncated. The largest interval needs 5,396 of the 18,000 accounted characters.
  - All 12 tool errors outside the claim_check gate on m2 and claim_check, and 3 of lean's, were mistyped end values. They come from 4 task–variant pairs, each repeated in all 3 runs:
    - t08 m2 and t08 claim_check: `end` 1.67917 instead of 1679.17 (`eval/m3_results/m2_loop/t08.trace.jsonl` s1).
    - t12 claim_check: 2.788 instead of 2788.0 (`eval/m3_results/claim_check/t12.trace.jsonl` s1).
    - t16 lean: 428.32 instead of 4286.32 (`eval/m3_results/lean_loop/t16.trace.jsonl` s1).
  - m2 and claim_check fixed the value on the next step 9 of 9 times.
  - lean t16 never recovered (0 of 3 runs). At s2 the model talked itself in circles in the `reason` field ("the user provided 4286.32 as the end") and hit the output limit, which killed the run.
  - The M3 report says "the predicted long-task risk appeared on t16" (`M3_REPORT.md:75`). The trace shows the run died at s2 from the mistyped bound and the runaway reason, before any notes were drafted.
- Why it matters [J]: the bounds decision adds a way to fail and no benefit. It cost lean 3 of its 12 non-finished runs, and it puts the report's t16 conclusion in doubt.
- Fix [J]:
  - Make `start` and `end` optional and default to the full interval.
  - For lean, have code do the read before the first model call. The read is fully determined anyway.
  - Echo the received values in the error message (see T6).

**T4. Minor. `search_transcript` is redundant as used and matches badly. [F] for the evidence, [J] for the impact.**
- Evidence [F]:
  - 62 searches in total (m2 36, claim_check 26).
  - All 62 came after a successful full-interval read, so the matching text was already in context.
  - 28 of 62 found nothing (14 in m2, 14 in claim_check).
  - 50 of 62 queries were multi-word phrases, and 33 of 62 were copied straight from the task wording, e.g. "Bayesian parameter estimation versus point estimate".
  - 30 of 60 m2 runs used search, and searches are 36 of m2's 230 calls (16%).
  - After an empty search, the model repeated the same query once: `eval/m3_results/m2_loop/t04.trace.jsonl` s2→s3, query "marginalization". The source contains no word starting with "margin".
  - That run's notes then include outside knowledge: `eval/m3_results/m2_loop/t04.md:17` says "not social marginalization".
- Fix [J]: only offer search when a read came back truncated, or match on individual words (any-term or fuzzy) instead of a literal phrase. Tell the model that a full read already covers the interval.

**T5. Major. `check_claims` is too coarse: it repeats the source, gives no verdict, and its numbers are mostly timestamp pieces. [F] for the evidence, [J] for the impact.**
- Evidence [F]:
  - `agent.py:159-166` returns the draft, the entire source and a list called `draft_numbers`. There is no pass or fail field.
  - In 133 of 133 calls, `source_evidence` was byte-identical to the earlier read.
  - The 133 observations add up to 632k characters of draft plus source.
  - The numbers regex (`agent.py:163`) also picks up citation timestamps: 1,429 of 2,000 `draft_numbers` tokens (71%) appear only inside `[HH:MM:SS]` citations. Example: `["00","06","07",...]` in `eval/m3_results/claim_check/t03.trace.jsonl` s4.
- Why it matters [J]: the model has nothing to act on. It invents verdicts (T16), checks over and over (T15), and fills its context (T8).
- Fix [J]:
  - Strip citations before pulling out numbers.
  - Have code return specific findings: numbers or formulas in the draft that aren't in the cited segment, citations that point to segments that don't exist, and an explicit `verdict` field.
  - Don't repeat the source; point back to the step where it was read.

### B. Errors (question 2)

**T6. Major. Every tool failure comes back as `{"error": msg, "recoverable": true}`, and the messages don't say what was received or what to do next. [F] for the evidence, [J] for the impact.**

All failure paths in `Tools.call`, how often each fired, and what the model did on the next step:

| Path (`agent.py` line) | Fired | What the model did next |
|---|---|---|
| Arguments not an object (110-111) | 0 | – |
| Action not available in the variant (115-116) | 0 | – |
| Wrong argument keys (117-118); message lists expected keys, not received | 0 | – |
| Bounds out of range (120-125); message doesn't echo the bad value | 12 | 9 fixed with the same tool; 3 (lean t16) hit the output limit and the run died |
| Lean reread or inexact bounds (126-127); one message for two different causes | 9 | 6 repeated the identical call, 3 ran out of steps |
| No speech in range (130-131); not an error, but still uses up lean's one read | 0 | – |
| Query invalid (143-144) | 0 | – |
| Markdown invalid (150-151) | 0 | – |
| Lean save limit (152-153) | 0 | – |
| OSError on write (155) | 0 | – |
| `check_claims` before any save (160-161) | 0 | – |
| `finish` with no draft (167-168) | 9 | 6 repeated the identical call, 3 ran out of steps |
| claim_check gate (169-170) | 140 | 118 called `check_claims`, 4 called `save_notes`, 5 repeated `finish` identically, 13 ran out of steps |

- `run()` turns ValueError, TypeError and OSError into these observations (`agent.py:243-246`). Any other exception from a tool ends the whole evaluation.
- The baseline calls `tools.call("save_notes")` outside the try block (`agent.py:232`). An over-long baseline answer would raise and crash `evaluate()`. This never happened.
- Fix [J]:
  - Include what was received: `got end=428.32`.
  - Split the lean message in two, and for the reread case say "already read at step N; next: save_notes".
  - Wrap the baseline save in the same error handling.

**T7. Major. Output-limit errors are never recovered: the `reason` field runs away, there is one retry and only at step 1, and the retry text gets copied back. [F] for the evidence, [J] for the impact.**
- Evidence [F]:
  - `done_reason=length` happened 11 times (lean 9, claim_check 2): lean t05 s2, t09 s1 and t16 s2 in every run, and claim_check t17 s3 in r2 and r3.
  - In all 11, generation stopped while still inside `"reason"`; the `action` key was never reached. Example: claim_check r2 t17 s3 contains "Wait, no: ...", running to 3,000 tokens.
  - Median `reason` length is 303 characters (m2), 517 (lean) and 347 (claim_check), with a maximum of 5,300. The prompt asks for "ONE short sentence" (`agent.py:42-43`). `think: False` is set at `model.py:30`.
  - A retry happens only when `step == 1` (`agent.py:220`). The 8 errors at later steps ended their runs at once.
  - The 3 retries at step 1 (lean t09, every run) got the message "Model call failed: ... shorten the response.. Return valid short JSON." (`agent.py:222`; note the double period).
  - The model copied that message word for word into `reason` and chose `finish` with no draft. It did this 3 times in a row (`eval/m3_results/lean_loop/t09.trace.jsonl` s2–s4, same in r2 and r3).
  - Recovered: 0 of 11.
  - Output-limit problems account for 9 of lean's 12 non-finished runs (t05, t09, t16) and 2 claim_check runs.
- Fix [J]:
  - Cap `reason` (schema `maxLength` if Ollama enforces it, otherwise move `reason` after `arguments` or drop it).
  - Allow one retry at any step, from a per-run retry budget.
  - Use a retry message that can't be copied as a reason, e.g. "Previous output was cut off. Output only the next action JSON; reason ≤ 15 words."
  - Don't offer `finish` before a draft exists (T12).

**T8. Minor. The 48,000-character context guard ends the run even when a finished, checked draft exists, and leaves little room for output. [F] for the evidence, [J] for the impact.**
- Evidence [F]:
  - `model.py:24-25` raises before any request is sent. At steps after the first, `run()` sets `model_error` and stops (`agent.py:224-225`).
  - It fired twice: claim_check t16 in r2 and r3, at s9 (rebuilt context about 50.5k characters), after `check_claims` had been called 5 times in a row (s4–s8).
  - In both runs the gate was already satisfied from s4, so `finish` would have been accepted.
  - The largest request observed was 43,267 characters = 13,339 prompt tokens (`eval/m3_results/claim_check/t19.trace.jsonl` s8). With `num_ctx` 16,384 and `num_predict` 3,000 (`model.py:32`), that leaves 45 tokens of slack.
- Judgment [J]: at the observed rate of about 3.2 characters per token, a 48,000-character prompt is about 14.8k tokens, so the guard can let through requests that have no room left for a full answer.
- Fix [J]:
  - Shrink old observations (replace earlier read and check payloads with a stub) instead of failing.
  - Set the guard in tokens: `num_ctx − num_predict`.
  - If the gate is satisfied when the guard fires, return the draft with its own status.

**T9. Minor. Model errors leave no explanation in the trace. [F] for the evidence, [J] for the impact.**
- Evidence [F]:
  - The `ModelError` for the output limit is raised inside the `try` (`model.py:46`) but isn't in the except tuple (`model.py:48`), so no `model_error` event is written.
  - The context guard raises before the `model_request` event (`model.py:24` vs `model.py:35`).
  - `run()` doesn't record the exception text after step 1 (`agent.py:224`).
  - 0 `model_error` events across all 240 traces, against 10 runs that ended with status `model_error`.
  - The two guard failures show up only as a missing `model_request` at s9.
- Fix [J]: emit a `model_error` event with the reason in `run()`'s except branch for every step.

### C. Decisions (question 3)

**Who decides what [F]:**
- Task and interval: evaluation code (`evaluation.py:190-191`).
- Read bounds and number of reads: the model, except lean, where code forces exactly the full interval (`agent.py:126`).
- Whether to search, the note content and when to call `finish`: the model.
- Step cap: code. 10 is hard-coded for every variant (`evaluation.py:191`); lean is capped at 4 (`agent.py:193`).
- Finish gate: code. A draft must exist, and for claim_check `checked_save == save_count`.
- Structure validation: code, but advisory only. `finish` never looks at the issues list (`agent.py:167-171`).
- Claim verification: handed to the model; code computes no verdict.
- Retries: code, step 1 only.
- Output and context budgets: code.

**T10. Major. In the selected `m2_loop`, the decision to finish is effectively made by the structure checker. The loop never revises content. [F] for the evidence, [J] for the impact.**
- Evidence [F]:
  - Successful reads per m2 run: exactly 1 in 60 of 60.
  - Saves: 49 runs saved once, 11 saved twice.
  - All 11 second saves fixed a "Missing [HH:MM:SS] source citations" issue. Zero re-saves followed a clean save.
  - Every m2 run called `finish` right after its first issue-free save.
  - Structure feedback works: 24 of 24 saves with issues (all variants) were fixed by the next save.
  - All 6 m2 M3 failures follow this pattern. Example: `eval/m3_results/m2_loop/t19.trace.jsonl` s4 fixes only citations, then s5 finishes. `results.json` flags the forbidden "50%" in key claim `rare_disease_posterior`. Same pattern: `eval/m3_passk_run2/m2_loop/t17.trace.jsonl` finishes at s4 with 3 key claims missing.
- Why it matters [J]: the loop's measurable advantage over the baseline is structural repair. The "review your draft against the source" step in the prompt is never carried out.
- Fix [J]: either enforce structure in code (let `finish` reject when there are issues; it costs nothing because the model already complies) and present m2 honestly as "baseline + structural repair", or give the loop a real content signal (T5's code-side checks) to revise against.

**T11. Critical. The claim_check finish gate counts saves instead of comparing content, and its message suggests a pass/fail verdict that doesn't exist. This, not real revision, is what drives claim_check's failures. [F] for the evidence, [J] for the impact.**
- Evidence [F]:
  - The gate compares save counts (`agent.py:162,169`). Its message says "has not passed check_claims" (`agent.py:170`).
  - 140 gate rejections in total.
  - 135 of them came immediately after a `save_notes`.
  - 56 of 60 runs tried `finish` before ever calling `check_claims`, ignoring `agent.py:69`.
  - After a successful `check_claims` (133 calls), the next action was:
    - `finish`: 26, all accepted.
    - re-save with changed text: 47.
    - re-save with byte-identical text: 31. This resets the gate with no real change.
    - `check_claims` again: 13.
    - the run had ended: 16.
  - 31 rejections hit a draft byte-identical to one that had already gone through `check_claims`. This happened in 26 runs: 14 ended at the step limit, 12 finished later anyway.
  - 16 of the 32 non-finished claim_check runs that had a draft ended with the gate satisfied: last action `check_claims`, 14 at the step limit and 2 through the context guard.
  - Examples:
    - `eval/m3_results/claim_check/t01.trace.jsonl` s5 check, s6 identical re-save, s7 rejected.
    - `eval/m3_results/claim_check/t03.trace.jsonl` s6 and s9 rejected, s10 check, then the step limit.
- Judgment [J]:
  - If the gate compared content, those 14 step-limit runs would have finished: at least 40 of 60 instead of 26 of 60. This is a counterfactual for finish status only, not for M3 success.
  - The report's "Revisions repeatedly invalidated checks until the cap" (`M3_REPORT.md:77`) overstates real revision. Its conclusion that the hypothesis was "rejected" is confounded by the gate mechanism.
- Fix [J]:
  - Key the gate on a hash of the draft content.
  - Return the gate state explicitly ("draft checked at step N; unchanged; finish allowed").
  - When the model calls `check_claims` again on an unchanged, already-checked draft, either finish automatically or reject the call.
  - Rename the message so it doesn't use "passed" unless there really is a verdict.

**T12. Major. The action enum ignores tool state, so the model can always pick actions that are certain to fail. [F] for the evidence, [J] for the impact.**
- Evidence [F]:
  - `action_schema(variant)` is rebuilt at every step (`agent.py:216`) but depends only on the variant.
  - Calls that were certain to fail: 9 lean rereads after the single read, 9 `finish` calls with no draft, and 140 gated finishes in claim_check.
  - lean t06 printed the same 466-character output, byte for byte, at s1 through s4, including s2, which came right after a successful read (`eval/m3_results/lean_loop/t06.trace.jsonl`).
- Fix [J]:
  - Build the enum from state: drop `read_transcript` after lean's read; drop `finish` until a draft exists; in claim_check, offer only `check_claims` or `save_notes` until the current draft has been checked.
  - This would have prevented all 158 calls listed above.
- Something hard-coded that the model should decide [J]: the only code rule I found that overrides a reasonable outcome is the save-count gate (T11). Everything else points the other way: decisions now left to the model (bounds, reason length, verdicts) should move into code.

### D. Failure modes (question 4)

All counts below are over 3 runs. "Unique" means distinct task/variant pairs.

**T13. Minor. Runs are not independent repeats, so raw counts over-count. [F] for the evidence, [J] for the impact.**
- Evidence [F]:
  - lean's action-plus-bounds sequence is identical across all 3 runs for 20 of 20 tasks. The figure is 8 of 20 for m2 and 3 of 20 for claim_check.
  - The baseline's outputs are identical for 20 of 20.
  - m2 t02's step-1 prompt is identical in r1 and r2, yet the step-1 outputs differ.
- Why it matters [J]: lean's 12 failures are 4 deterministic failures, each repeated 3 times. pass^3 says nothing new for lean or the baseline.

**T14. Major. Repeated identical calls. [F]**
- 34 consecutive identical calls: lean 15, claim_check 18, m2 1.
- Separately, 31 identical re-saves after `check_claims` in claim_check.
- Examples:
  - `eval/m3_results/lean_loop/t06.trace.jsonl` s2–s4: forbidden reread, ×3.
  - `eval/m3_others_passk_run3/claim_check/t07.trace.jsonl` s5–s10: `finish` ×6.
  - `eval/m3_others_passk_run2/claim_check/t08.trace.jsonl` s5–s9: `check_claims` ×5.
  - `eval/m3_results/m2_loop/t04.trace.jsonl` s2–s3: the same empty search twice.
- Fix [J]: T12, plus code that spots the same call repeated and changes the observation (e.g. "identical to step N; choose a different action").

**T15. Major. Ignoring observations. [F] for the evidence, [J] for the impact.**
- lean t06: the read result was ignored at s2 (3 of 3 runs).
- lean t09: "No saved notes…" was ignored 3 times per run (3 of 3 runs): `eval/m3_others_passk_run2/lean_loop/t09.trace.jsonl` s2–s4.
- claim_check r3 t07: the gate error was ignored 5 times (s6–s10).
- The `save_notes` warning "citations do NOT prove factual grounding" is contradicted by `finish` reasons that claim grounding or verification, by strict keyword match:
  - m2: 3 of 60, e.g. `eval/m3_results/m2_loop/t14.trace.jsonl` s3 "factually accurate".
  - lean: 2 of 48.
  - claim_check: 67 of 135.

**T16. Major. The model reports check results the observations don't contain. [F] for the evidence, keyword-based counts.**
- **Says it passed when it was not checked.** `finish` reasons right after a `save_notes` claim "passed check_claims" or "check_claims returned no issues", and the gate then rejects:
  - `eval/m3_results/claim_check/t03.trace.jsonl` s6 and s9.
  - `eval/m3_results/claim_check/t01.trace.jsonl` s7.
- **Says it failed when the observation has no verdict.** In 81 of the 117 steps that followed a successful check, the reason says the draft "has not passed":
  - `eval/m3_others_passk_run2/claim_check/t08.trace.jsonl` s6–s9, where the gate was actually satisfied.
  - `eval/m3_others_passk_run2/claim_check/t16.trace.jsonl` s5–s8.
- Fix [J]: T5 (a real verdict) and T11 (clear gate wording).

**T17. Major. Hitting the step limit, or stopping too late. [F]**
- 36 of 180 agent runs hit the step limit: claim_check 30, lean 6, m2 0.
- 14 of the claim_check ones ended with a checked draft (T11), e.g. `eval/m3_results/claim_check/t06.trace.jsonl` s10 and `eval/m3_others_passk_run2/claim_check/t14.trace.jsonl` s10.
- The lean ones are t06 and t09, all 3 runs each.

**T18. Major. Wrong tool or finishing too early. [F] for the evidence, [J] for the framing.**
- claim_check called `finish` before any check in 56 of 60 runs:
  - `eval/m3_results/claim_check/t01.trace.jsonl` s4.
  - `eval/m3_others_passk_run2/claim_check/t16.trace.jsonl` s3.
- lean called `finish` with no draft 9 times (t09 s2–s4 in every run).
- [J] m2 stopped right after the first clean save in 60 of 60 runs (T10): `eval/m3_results/m2_loop/t19.trace.jsonl` s5 and `eval/m3_results/m2_loop/t03.trace.jsonl` s3.

**T19. Major. Runaway output and argument-typing errors.**
- See T7: 11 output-limit hits, 4 unique, e.g. `eval/m3_results/lean_loop/t05.trace.jsonl` s2 and `eval/m3_others_passk_run2/claim_check/t17.trace.jsonl` s3.
- See T3: 12 out-of-range reads, 4 unique.

**T20. Minor. The evaluation's trajectory metric counts searches as reads. [F]**
- `evaluation.py:196-197` counts `search_transcript` in `source_reads`.
- Example: `eval/m3_results/results.json` m2 t19 shows `source_reads: 2` for 1 read plus 1 empty search.
- Fix: count reads only, and report searches separately.

**T21. Minor. Hidden problems that never triggered. [F] from the code, 0 occurrences.**
- In lean, a truncated read would leave the rest of the interval unreachable: truncation at `agent.py:136-140`, single read enforced at `agent.py:126-127`.
- An empty-range read uses up lean's one read: the counter increments at `agent.py:128` before the empty check at `agent.py:130`.

---

### Tool call counts (all 3 runs, 60 runs per variant)

| Variant | read_transcript (ok / err) | search_transcript (0 matches) | save_notes (with issues) | check_claims | finish (ok / err) | Total decisions | Model calls with no decision |
|---|---|---|---|---|---|---|---|
| m2_loop | 63 (60 / 3) | 36 (14) | 71 (11) | not offered | 60 (60 / 0) | 230 | 0 |
| lean_loop | 66 (54 / 12) | not offered | 57 (9) | not offered | 57 (48 / 9) | 180 | 9 (output limit) |
| claim_check | 70 (64 / 6) | 26 (14) | 144 (4; 34 identical to the previous save) | 133 (0 err) | 166 (26 / 140) | 539 | 2 (output limit) |
| one_call_baseline | none; code saves once per run (60) | – | – | – | – | 0 | 0 |

- Per run (r1 / r2 / r3):
  - m2: read 21/21/21, search 18/9/9, save 24/23/24, finish 20/20/20.
  - lean: read 22/22/22, save 19/19/19, finish 19/19/19.
  - claim_check: read 24/23/23, search 10/8/8, save 58/43/43, check 44/48/41, finish 57/51/58.
- Never called: only tools the variant doesn't offer (check_claims in m2 and lean, search in lean). Every offered tool was called in every run.
- Called wrongly:
  - Wrong keys: 0.
  - Actions outside the enum: 0.
  - Out-of-range bounds: 12.
  - Forbidden calls: 9 lean rereads, 9 `finish` with no draft, 140 gated `finish`.

### What I could not check
- Whether Ollama's grammar enforces `maxLength`, numeric `minimum`/`maximum` or `anyOf` (I did not run Ollama). The fixes in T1, T3 and T7 assume it does, or fall back to code.
- Whether Ollama silently truncated any prompt. No prompt went above 13,339 tokens, and I had no server logs.
- Whether claim_check's 47 changed re-saves actually made the notes more accurate. That needs human labels; I only had lexical and judge metrics.
- Why the runs differ at temperature 0 with seed 42 (presumably GPU nondeterminism; not verified).
- The T11 counterfactual (40 of 60 finished) is a simulation over the traces, not a rerun.
- The reason-text classifications (T15, T16) are keyword regexes. I spot-checked examples, but the counts are approximate.
- Not audited: the M2 traces in `eval/results`, the judge traces, and the repo's tests (not run).
