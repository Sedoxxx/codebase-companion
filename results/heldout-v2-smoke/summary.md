# Evaluation summary

Model: `gpt-6-luna` (reasoning effort `low`), judge: `gpt-6.1-sol`. Tasks: 1, runs per task: 1. Task file sha256: `32b461322c56`.

Pass = judge coverage >= 0.75, localization = 1, no critical error, at least one citation and all citations valid.

## Completion and failures

| system | expected slots | completed | failed | not run | missing judgments |
|---|---|---|---|---|---|
| agent | 1 | 1 | 0 | 0 | 1 |
| agent_hybrid | 1 | 1 | 0 | 0 | 1 |
| agent_navigation | 1 | 1 | 0 | 0 | 1 |
| agent_ranked | 1 | 1 | 0 | 0 | 1 |

Pass rates are ungraded (–) until every included slot has a verdict; failed runs count as failures, unrun slots and missing judgments do not establish failure. Coverage/claim scores average available judgments only. Cost totals contain recorded spend only.

## Quality

| system | runs | pass rate | coverage | grounded claim precision | grounded citation rate | citation validity | localization | evidence recall | recommendation (0-2) | critical errors |
|---|---|---|---|---|---|---|---|---|---|---|
| agent | 1 | – | – | – | 100.00% | 100% | 100% | 100% | – | 0 |
| agent_hybrid | 1 | – | – | – | 100.00% | 100% | 100% | 100% | – | 0 |
| agent_navigation | 1 | – | – | – | 100.00% | 100% | 100% | 100% | – | 0 |
| agent_ranked | 1 | – | – | – | 100.00% | 100% | 100% | 100% | – | 0 |

## Cost per task (mean, with median / max latency)

A mean is unavailable (–) when any expected slot lacks that measurement. Settled costs exclude unresolved reservations; the accounting table includes earlier failed attempts.

| system | steps | model calls | tool calls | input tokens | cached | output tokens | settled $ per task | latency s (mean / median / max) |
|---|---|---|---|---|---|---|---|---|
| agent | 8.0 | 8.0 | 7.0 | 26460 | 20381 | 1045 | 0.0015 | 44.2 / 44.2 / 44.2 |
| agent_hybrid | 7.0 | 7.0 | 6.0 | 42430 | 33181 | 1305 | 0.0021 | 30.4 / 30.4 / 30.4 |
| agent_navigation | 12.0 | 12.0 | 11.0 | 55814 | 47443 | 1769 | 0.0024 | 28.5 / 28.5 / 28.5 |
| agent_ranked | 13.0 | 13.0 | 11.0 | 78392 | 71866 | 2114 | 0.0026 | 61.0 / 61.0 / 61.0 |

## Recorded accounting (all attempts)

Known settled charges and reservation amounts recorded at attempt time are separate. Reservations may later be reconciled; the shared ledger is authoritative. Missing accounting is unknown, never free. Totals exclude missing charges.

| system | attempts | known settled $ | unknown spend attempts | recorded reserved $ | unknown reservation status |
|---|---|---|---|---|---|
| agent runs | 1 | 0.001462 | 0 | 0 | 0 |
| agent_hybrid runs | 1 | 0.002116 | 0 | 0 | 0 |
| agent_navigation runs | 1 | 0.002379 | 0 | 0 | 0 |
| agent_ranked runs | 1 | 0.002590 | 0 | 0.265572 | 0 |
| agent judge | 0 | – | 0 | – | 0 |
| agent_hybrid judge | 0 | – | 0 | – | 0 |
| agent_navigation judge | 0 | – | 0 | – | 0 |
| agent_ranked judge | 0 | – | 0 | – | 0 |

## Path level

| system | retrieval recall | first gold hit (median step) | tool errors / run | empty results / run | repeated calls / run | forced finishes | nudges |
|---|---|---|---|---|---|---|---|
| agent | 100% | 1 | 0.00 | 0.00 | 0.00 | 0 | 0 |
| agent_hybrid | 100% | 1 | 0.00 | 0.00 | 0.00 | 0 | 0 |
| agent_navigation | 100% | 1 | 0.00 | 0.00 | 0.00 | 0 | 0 |
| agent_ranked | 100% | 1 | 0.00 | 0.00 | 0.00 | 0 | 0 |

## Behaviour checks

| system | asked on ambiguous tasks | asked on clear tasks | names missing dependency (out-of-snapshot) |
|---|---|---|---|
| agent | 0/0 | 0/1 | 0/0 |
| agent_hybrid | 0/0 | 0/1 | 0/0 |
| agent_navigation | 0/0 | 0/1 | 0/0 |
| agent_ranked | 0/0 | 0/1 | 0/0 |

## By category (pass rate / coverage)

| category | tasks | agent | agent_hybrid | agent_navigation | agent_ranked |
|---|---|---|---|---|---|
| multi_hop | 1 | – / – | – / – | – / – | – / – |

## Run-to-run spread (pass rate per repetition)

| system | run 1 |
|---|---|
| agent | – |
| agent_hybrid | – |
| agent_navigation | – |
| agent_ranked | – |

## Repeated-run reliability (pass^k)

For each fully graded task with n repeated runs and c passes, estimate the probability of k independent successes by C(c,k)/C(n,k), then average tasks equally. This assumes independent runs under unchanged conditions; it is not pass@k (at least one success). Tasks with missing verdicts or fewer than k runs are excluded. With three runs, pass^3 is only an all-three-pass frequency and has substantial sampling uncertainty.

| system | k | eligible tasks | pass^k |
|---|---|---|---|
| agent | 1 | 0 | – |
| agent_hybrid | 1 | 0 | – |
| agent_navigation | 1 | 0 | – |
| agent_ranked | 1 | 0 | – |

## Paired comparison to agent

Pair by task and repetition, using only slots with verdicts in both systems; average differences within each task, then across tasks. Positive success differences favor the variant. Incomplete pairs are excluded, so these are descriptive comparisons, not proof of a population improvement. Compare with the repetition table above; no winner is selected automatically.

| system | paired tasks | paired slots | success difference (pp) | settled cost difference ($/task) |
|---|---|---|---|---|
| agent_hybrid | 0 | 0 | – | – |
| agent_navigation | 0 | 0 | – | – |
| agent_ranked | 0 | 0 | – | – |

## Per task (passes / runs, mean coverage)

| task | category | agent | agent_hybrid | agent_navigation | agent_ranked |
|---|---|---|---|---|---|
| C-R01 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
