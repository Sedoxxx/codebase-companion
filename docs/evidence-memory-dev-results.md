# Evidence-memory development comparison

The optional memory mode did not reduce input tokens or cost in this small paired study. Retain the default agent. The result is descriptive: three development tasks, one run per system and no paid judge do not establish a general effect.

The study used D01–D03 from the pinned development set, `gpt-6-luna` with low reasoning effort, one repetition and one worker, at commit `0ecba9cfa59b6aed6740a575eeb0d716dacb1724`. The [predeclared plan](../results/evidence-memory-dev/plan.md), [experiment configuration](../results/evidence-memory-dev/config.json), and [answers and metrics](../results/evidence-memory-dev/answers-and-metrics.jsonl) are preserved without prompts or raw traces; trace SHA-256 values identify the original local traces. The experiment fingerprint is `0f25b2dc66ed40c9e10cd95be3bfafefc04e51b50adc0db0d48b22526f056161`. These development results are separate from the frozen M3 evaluation.

| Task | Baseline input tokens | Memory input tokens | Baseline cost | Memory cost |
|---|---:|---:|---:|---:|
| D01 | 23,429 | 40,898 | $0.001433155 | $0.001706075 |
| D02 | 15,491 | 32,744 | $0.001285825 | $0.001696430 |
| D03 | 73,007 | 75,971 | $0.002497690 | $0.002676050 |
| Total | 111,927 | 149,613 | $0.005216670 | $0.006078555 |

Memory used 37,686 more input tokens (+33.7%) and $0.000861885 more (+16.5%). Cached input was 91,392 versus 128,933 tokens; output was 3,713 versus 4,414 tokens; model calls were 34 versus 37. All six runs finished with complete status and no recorded run errors. Each memory run called `update_memory` once; none recorded an identical observation being suppressed, so this sample does not test whether duplicate suppression improves cost or preserves evidence when actually triggered. Costs are settled estimates under the shared ledger's pricing, not invoices. The launch settled $0.011295225 across 71 calls with no unresolved reservation for this launch; no judge calls were made.

## Source-audited assessment

Assessment is by coding agents checking the provided answers and source, not human annotation or a measurement of human agreement. All six answers cover the respective checklist facts and have valid citations according to deterministic metrics. However, both D02 answers state too broadly that errors from compiling or executing the file are not caught by the `OSError` handler. The execution occurs inside that handler's `try` block: an `OSError` raised by executed code can be caught, including suppression for the listed errno values when `silent=True` (`src/flask/config.py:207-219`). This illustrates why citation validity and checklist coverage alone do not establish semantic correctness. An independent coding agent also identified a D03 baseline claim that `TRAP_HTTP_EXCEPTIONS` causes an unconditional re-raise; `handle_user_exception` can still invoke a registered handler (`src/flask/app.py:764-772`). The memory answer correctly treats handlers as a possible exception to the usual path.

| Task | Checklist covered, baseline / memory | Recommendation, baseline / memory | Critical error, baseline / memory | M2 pass, baseline / memory |
|---|---|---|---|---|
| D01 | 3/3 / 3/3 | 2 / 2 | no / no | yes / yes |
| D02 | 2/2 / 2/2 | 2 / 2 | yes / yes | no / no |
| D03 | 3/3 / 3/3 | 2 / 2 | yes / no | no / yes |

The independent agent checked cited spans against the snapshot and found all citations valid and observed in each corresponding trace. The two statements identified above are unsupported or contradicted despite otherwise valid citations; no exhaustive numerical unsupported-claim count is claimed. No checklist item, necessary supporting span, or recommendation score was lost in the memory answers, and memory introduced no critical error in these pairs. This is an assessment of these answers only, not proof that compaction preserves evidence generally; no duplicate suppression occurred in this sample. The recommendation scores use the existing 0–2 rubric and the pass column applies the existing M2 rule to the agent-assessed labels, not an automated judge verdict.
