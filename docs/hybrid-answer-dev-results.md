# Hybrid search: development answer comparison

The optional hybrid modes cost more and used more input tokens than the default agent across this small paired comparison; retain the default agent. Results from three familiar-repository tickets and one repetition are descriptive, not evidence of general performance.

The nine runs used the preregistered [plan](hybrid-answer-dev-plan.md), D01–D03, one worker, `gpt-6-luna` with low reasoning effort, and no paid judge. The configuration identifies commit `a643d81704d2c45608676e8c30932645860e25df` and source hash `35df4215379d91eb3693f85e5f960b7f3cbe8434b0816d0d6348d75d32d89330`. The [configuration](../results/hybrid-answer-dev/config.json) and [answers and metrics](../results/hybrid-answer-dev/answers-and-metrics.jsonl) preserve exact recorded outputs and trace hashes without raw traces or prompts. All nine finished with complete status and no run errors.

| System | Input tokens | Output tokens | Settled agent cost | Model calls | Sum of run latency |
|---|---:|---:|---:|---:|---:|
| agent | 117,843 | 3,842 | $0.005524645 | 32 | 67.24 s |
| agent_hybrid | 207,804 | 3,719 | $0.007199735 | 30 | 68.29 s |
| agent_hybrid_rerank | 237,295 | 4,074 | $0.007458600 | 36 | 65.74 s |

These are single-run latencies with local CPU model loading and warm caches, not a controlled latency benchmark. Hybrid search was called once in each of the three hybrid runs and once in two reranked runs. The D02 reranked run never called it, so that answer cannot measure the rerank mechanism. All nine answers had nonempty, valid citations according to deterministic metrics; citation validity does not establish semantic correctness.

The study launch settled $0.02018298 for 98 calls, with no unresolved reservation for that launch, and did not call a judge. Its completion-time global ledger snapshot was $0.685366565 spent, $1.593432 reserved and $197.721201435 available; it included a concurrent M3 run and is not a current balance or a bill. Costs exclude hardware and electricity.

## Independent source assessment

An independent coding agent assessed the answers against the task checklists and cited source; these are not human labels, a paid judge result, or a measure of human agreement. Every answer covered the checklist's core facts, localized the relevant code, and received recommendation 2/2. The auditor checked that each citation was valid and its full span observed in that run.

| Task | Checklist facts, agent / hybrid / rerank | Critical error, agent / hybrid / rerank | M2 pass, agent / hybrid / rerank |
|---|---|---|---|
| D01 | 3/3 / 3/3 / 3/3 | no / no / no | yes / yes / yes |
| D02 | 2/2 / 2/2 / 2/2 | yes / no / yes | no / yes / no |
| D03 | 3/3 / 3/3 / 3/3 | no / no / no | yes / yes / yes |

For D02, the baseline and reranked answers incorrectly say execution errors cannot be caught by the `OSError` handler. The executed code is inside that handler's `try` block, so an `OSError` it raises can be caught and, for the specified errno values with `silent=True`, suppressed (`src/flask/config.py:207-219`). The hybrid answer avoids that blanket claim. The D03 baseline's description of trapping as propagation is overbroad: a trapped exception can still reach a registered handler (`src/flask/app.py:764-772`); the auditor did not classify that qualified answer as a critical error. These findings show why valid citations alone are insufficient. No exhaustive unsupported-claim count or precision estimate was produced.

The D02 baseline and hybrid answers also describe the application config root without the `instance_relative_config` exception (`src/flask/sansio/app.py:482-496`); the auditor treated this as an omitted qualification, not a critical error in the ordinary case. The D01 hybrid answer claims that changing `__version__` affects more than this header, which its cited lines do not establish. These agent assessments are fallible and are not ground truth.

The paired checklist, critical-error and recommendation nonregression gates were met in this sample. The hybrid answer avoided one baseline error, but one run per task cannot establish that the search tool caused the difference or that it generalizes. The reranked D02 answer did not exercise hybrid search. In light of the increased tokens and cost, the default agent remains the provisional choice.
