# M3 matched comparison, 15 November 2026

All **288 investigations and 288 successful judgments** completed: the same 24 frozen M2 tickets, four independent systems, three repetitions. The unchanged M2 Luna agent and Sol judge ran at `aec37565b9df2b26ef7434da79f95af238779ffa`. The hypotheses preceded evaluation (`781be98`). No task, gold fact, snapshot, prompt, judge rubric or pass rule was tuned for these results. Historical M2 results are context; the rerun baseline is the matched comparator.

The original configuration fingerprint is `3ad42136766ed59cbdbe0af654d44bdc9ff28b9fedadb525b96d40a8fca05730`. [Generated report](../results/m3-eval/summary.md) contains the complete quality/cost table, categories, repetition spread, paired differences, reliability and per-task breakdown; [CSV](../results/m3-eval/per_task.csv) supplies the task-level data. The preserved config, 288 run rows and 590 judge-attempt rows retain execution provenance and failures. Missing grades were resumed; successful agents and judgments were not rerun.

| System | M2 pass | Critical errors | Claim precision | Recommendation (0–2) | Agent $/task | Mean runtime s | pass^3 |
|---|---:|---:|---:|---:|---:|---:|---:|
| agent | 58/72 (80.6%) | 4 | 90% | 1.79 | 0.0020 | 23.9 | 14/24 (58.3%) |
| clarify | 62/72 (86.1%) | 5 | 91% | 1.76 | 0.0022 | 25.0 | 17/24 (70.8%) |
| callers | 64/72 (88.9%) | 1 | 91% | 1.76 | 0.0020 | 22.1 | 19/24 (79.2%) |
| verify | 60/72 (83.3%) | 2 | 94% | 1.67 | 0.0027 | 29.6 | 16/24 (66.7%) |

Agent costs are known settled execution charges, excluding judging and unresolved reservations. They must not be read as total study cost. Citation validity and full-range observation were 100% for every system; this does not establish semantic claim support. Model-judged precision and critical errors remain fallible labels. With three repetitions, pass^3 is an all-three-success frequency over 24 tasks, not pass@3 or a precise population probability.

## Did the mechanisms address their predicted failures?

`clarify` performed all 72 required ticket assessments. It asked on only 1/6 ambiguous attempts, versus 3/6 for the baseline, and neither asked on clear tickets. Its ambiguous-task pass rate stayed 50%, with more critical errors overall. The proposed improvement in clarification behavior was not observed, despite a higher aggregate pass rate.

`callers` called `find_callers` only six times across 72 runs. The targeted F05/F07 tickets regressed: F05 passed 2/3 versus baseline 3/3; F07 passed 0/3 versus 3/3. F05 never invoked caller search; F07 invoked it once. Aggregate gains occurred elsewhere, especially change/distractor tickets. The observed overall improvement cannot be attributed confidently to successful caller retrieval. Caller matches remain lexical candidates, not a call graph.

`verify` requested and completed all 72 draft reviews. Claim precision increased and critical errors fell, consistent with part of the hypothesis. Coverage and recommendation scores fell, and cost/runtime increased. Self-review therefore presents a measured tradeoff rather than a general improvement.

[Mechanism event counts](../results/m3-eval/mechanism_counts.json) are derived from preserved trace metadata, not new model judgments. These are post-evaluation interpretations of the preregistered predictions; no prompts or policies were changed in response.

## Initial selection and later pooled analysis (#43)

M1 prioritizes correct, localized, evidence-supported and actionable advice, appropriate clarification, explicit uncertainty, and bounded cost/time. On the unchanged legacy pass measure, `callers` is the strongest provisional candidate: +8.33 percentage points, fewer critical errors, slightly lower settled agent cost, and higher all-three-run reliability. Its target-task failures and slightly lower recommendation score matter to that performance measure and must remain visible.

The baseline's repetition success rates ranged from 70.8% to 87.5%; callers ranged from 83.3% to 95.8%. The mean improvement is smaller than the baseline's own repetition range. These descriptive ranges are not a paired statistical significance test. Twenty-four familiar-library tasks, few repositories and three repetitions do not establish general superiority or out-of-distribution performance. No new scalar utility or post-hoc threshold was invented to force a winner.

Human agreement has **not** been measured. A [12-answer review packet](../results/m3-eval/human_review/README.md) and blank 72-cell label template cover change advice, a caller-search failure and ambiguity. This is a post-evaluation diagnostic sample, not a representative random sample. Its blinded presentation, source-checking instructions and separate predictions support actual human review; blank templates and agent assessments are not human labels. Keep #43 open until those labels, disagreements and a justified selection are recorded. This PR changes no default system.

An [independent replication](M3-replication.md) of the identical protocol (another 288 runs) pools both runs for the #43 selection. It measures how often the same variant flips between two identical runs (15 to 24% of slots) and selects `callers` as an exploratory candidate: highest pooled pass rate, joint-fewest critical errors and best pass^3, with 5% higher settled agent execution cost. The gain remains inside the noise; the preregistered promotion rule retains `agent` as the deployment default. The same document preserves both source-based review passes and their provenance. The [19 November closeout](M3-closeout.md) distinguishes the completed analysis from the revised review scope and pending publication.

## Accounting and interrupted work

| Comparison launch | Known settled USD | Unresolved USD | Purpose |
|---|---:|---:|---|
| `104c71a874d2478a9bd6d0a9c1502f9d` | 0.656209045 | 0.531144 | 288 agents and first successful judge |
| `2f139a7bfb0641ebbbe8e8ed01fb95fd` | 3.355579500 | 5.311440 | Sequential judge resume |
| `79be645a8fed4447a2c9db1b14042960` | 0.183167500 | 0 | Final 15 judgments |
| Total | **4.194956045** | **5.842584** | Comparison only |

The first two-worker judge phase could not reserve two maximum Sol requests within the default $10 process ceiling. It graded one answer and retained pre-dispatch refusals. A sequential resume later encountered a failed provider request whose maximum reservation remained held, blocking its last 15 grades. The user approved a $16 total comparison cap; a fresh sequential launch completed only those missing grades. The $200 shared allocation, $10 process ceiling, pricing and accounting rules were unchanged. No reservation was released without billing evidence. Known comparison charges plus its held maximum total $10.037540045, below that approved cap.

All 302 unsuccessful judge-attempt rows remain. Of these, 301 have no recorded settled charge and were refused before API dispatch; the other carries the uncertain dispatched call. The unchanged generated report conservatively marks missing per-attempt cost diagnostics unknown. The authoritative ledger, rather than adding report reservation snapshots, determines current spending. Two earlier connection failures during agent calls also retain their reservations despite successful retries.

Development smoke artifacts are under `results/m3-eval/development_smokes`, separate from the 288-run comparison. Successful baseline/variant smokes settled $0.015655545, including the one existing baseline judge. Earlier failed development calls settled $0.0001112 and retain $0.531144. They were not erased or included as independent benchmark repetitions.

The final-judge completion-time global ledger snapshot was $4.276370145 spent, $6.373728 reserved, $189.349901855 available; it includes other experiments and a concurrently running development study. It is historical, not a provider invoice or this comparison's cost. A later all-work snapshot is recorded separately in the artifacts. Current balances always come from `python -m companion.budget status` with the shared absolute ledger.

A workspace filesystem stall before final dispatch was cancelled with no new API calls. The last 15 judgments ran from a materialized local checkout with an independently checked identical commit, source/data hashes and experiment fingerprint, using byte-identical prior config/run/judgment files. The new judge rows were appended back after verifying the complete old-byte prefix. This is a relocated resume, not a changed experiment.

Runtime is the runner's recorded elapsed time. Batch wall time also contains pauses, retries and serial judging; some trace wall-clock gaps exceed the recorded per-run runtime. No cause is inferred or unobserved gaps assigned to idle work. Neither runtime figures nor known charges make failed calls free.

## Traces and reproduction

All 288 comparison traces and six development-smoke traces are published as metadata projections. Every record keeps its variant, identity/order, actions, tool names, usage, accounting, evidence ranges and gate/status metadata; sanitized provider errors remain. Prompt bodies, source observations, tool arguments and free-text model payloads are omitted under AGENTS.md. The unchanged full originals remain private. `trace_publication.json` records original and projection SHA-256 values, event counts, allowed keys and removed fields. Projections support audit but cannot reconstruct every model input. Answers and judgments are separate preserved artifacts, not hidden prompt exports.

Use the setup in README and the original [M3 commands](M3.md), checking out runtime `aec3756` before a fingerprinted resume. Do not initialize a new ledger, run paid tests, or resume the archival M2 directory. To rescore/report the committed output without API calls:

```sh
python -m companion report --out results/m3-eval
```

For a new paid comparison, declare its question and cap, use a new output directory, and explicitly select `--systems agent clarify callers verify --tasks eval --runs 3 --workers 1`. One worker permits the conservative judge reservation under the default ceiling. A run can still stop on uncertain charges; preserve them and reconcile only from billing evidence. Repeating all successful runs is unnecessary for reproducing the current report.
