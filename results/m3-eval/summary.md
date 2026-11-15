# Evaluation summary

Model: `gpt-6-luna` (reasoning effort `low`), judge: `gpt-6.1-sol`. Tasks: 24, runs per task: 3. Task file sha256: `4ee6c6e96dbe`.

Pass = judge coverage >= 0.75, localization = 1, no critical error, at least one citation and all citations valid.

## Completion and failures

| system | expected slots | completed | failed | not run | missing judgments |
|---|---|---|---|---|---|
| agent | 72 | 72 | 0 | 0 | 0 |
| callers | 72 | 72 | 0 | 0 | 0 |
| clarify | 72 | 72 | 0 | 0 | 0 |
| verify | 72 | 72 | 0 | 0 | 0 |

Pass rates are ungraded (–) until every included slot has a verdict; failed runs count as failures, unrun slots and missing judgments do not establish failure. Coverage/claim scores average available judgments only. Cost totals contain recorded spend only.

## Quality

| system | runs | pass rate | coverage | grounded claim precision | grounded citation rate | citation validity | localization | evidence recall | recommendation (0-2) | critical errors |
|---|---|---|---|---|---|---|---|---|---|---|
| agent | 72 | 81% | 84% | 90% | 100.00% | 100% | 100% | 89% | 1.79 | 4 |
| callers | 72 | 89% | 86% | 91% | 100.00% | 100% | 100% | 89% | 1.76 | 1 |
| clarify | 72 | 86% | 87% | 91% | 100.00% | 100% | 100% | 90% | 1.76 | 5 |
| verify | 72 | 83% | 81% | 94% | 100.00% | 100% | 100% | 90% | 1.67 | 2 |

## Cost per task (mean, with median / max latency)

A mean is unavailable (–) when any expected slot lacks that measurement. Settled costs exclude unresolved reservations; the accounting table includes earlier failed attempts.

| system | steps | model calls | tool calls | input tokens | cached | output tokens | settled $ per task | latency s (mean / median / max) |
|---|---|---|---|---|---|---|---|---|
| agent | 10.9 | 10.9 | 9.8 | 45447 | 37554 | 1412 | 0.0020 | 23.9 / 22.4 / 51.1 |
| callers | 10.6 | 10.6 | 9.5 | 44864 | 37014 | 1398 | 0.0020 | 22.1 / 20.2 / 48.4 |
| clarify | 12.8 | 12.8 | 11.8 | 54623 | 46228 | 1482 | 0.0022 | 25.0 / 24.2 / 70.3 |
| verify | 11.7 | 11.7 | 9.6 | 52564 | 43176 | 2174 | 0.0027 | 29.6 / 28.9 / 47.5 |

## Recorded accounting (all attempts)

Known settled charges and reservation amounts recorded at attempt time are separate. Reservations may later be reconciled; the shared ledger is authoritative. Missing accounting is unknown, never free. Totals exclude missing charges.

| system | attempts | known settled $ | unknown spend attempts | recorded reserved $ | unknown reservation status |
|---|---|---|---|---|---|
| agent runs | 72 | 0.147024 | 0 | 0 | 0 |
| callers runs | 72 | 0.145799 | 0 | 0.265572 | 0 |
| clarify runs | 72 | 0.160328 | 0 | 0.265572 | 0 |
| verify runs | 72 | 0.191949 | 0 | 0 | 0 |
| agent judge | 146 | 0.898912 | 74 | 0 | 74 |
| callers judge | 148 | 0.893230 | 76 | 0 | 76 |
| clarify judge | 148 | 0.905988 | 75 | 5.311440 | 75 |
| verify judge | 148 | 0.851723 | 76 | 0 | 76 |

## Path level

| system | retrieval recall | first gold hit (median step) | tool errors / run | empty results / run | repeated calls / run | forced finishes | nudges |
|---|---|---|---|---|---|---|---|
| agent | 91% | 1.00 | 0.12 | 0.60 | 0.00 | 0 | 1 |
| callers | 92% | 1.00 | 0.14 | 0.43 | 0.01 | 0 | 1 |
| clarify | 92% | 2.00 | 0.14 | 0.71 | 0.00 | 0 | 0 |
| verify | 91% | 1.00 | 0.10 | 0.44 | 0.00 | 0 | 2 |

## Behaviour checks

| system | asked on ambiguous tasks | asked on clear tasks | names missing dependency (out-of-snapshot) |
|---|---|---|---|
| agent | 3/6 | 0/66 | 9/9 |
| callers | 2/6 | 0/66 | 9/9 |
| clarify | 1/6 | 0/66 | 9/9 |
| verify | 2/6 | 0/66 | 9/9 |

## By category (pass rate / coverage)

| category | tasks | agent | callers | clarify | verify |
|---|---|---|---|---|---|
| ambiguous | 2 | 50% / 83% | 83% / 83% | 50% / 83% | 33% / 68% |
| change | 5 | 73% / 80% | 100% / 89% | 87% / 80% | 93% / 85% |
| distractor | 4 | 75% / 81% | 92% / 83% | 100% / 94% | 92% / 77% |
| explain | 1 | 100% / 75% | 100% / 75% | 100% / 75% | 100% / 75% |
| multi_hop | 10 | 87% / 86% | 80% / 84% | 83% / 87% | 80% / 83% |
| out_of_snapshot | 2 | 100% / 96% | 100% / 100% | 100% / 100% | 100% / 88% |

## Run-to-run spread (pass rate per repetition)

| system | run 1 | run 2 | run 3 |
|---|---|---|---|
| agent | 88% | 83% | 71% |
| callers | 88% | 96% | 83% |
| clarify | 83% | 88% | 88% |
| verify | 79% | 83% | 88% |

## Repeated-run reliability (pass^k)

For each fully graded task with n repeated runs and c passes, estimate the probability of k independent successes by C(c,k)/C(n,k), then average tasks equally. This assumes independent runs under unchanged conditions; it is not pass@k (at least one success). Tasks with missing verdicts or fewer than k runs are excluded. With three runs, pass^3 is only an all-three-pass frequency and has substantial sampling uncertainty.

| system | k | eligible tasks | pass^k |
|---|---|---|---|
| agent | 1 | 24 | 81% |
| agent | 2 | 24 | 67% |
| agent | 3 | 24 | 58% |
| callers | 1 | 24 | 89% |
| callers | 2 | 24 | 83% |
| callers | 3 | 24 | 79% |
| clarify | 1 | 24 | 86% |
| clarify | 2 | 24 | 76% |
| clarify | 3 | 24 | 71% |
| verify | 1 | 24 | 83% |
| verify | 2 | 24 | 74% |
| verify | 3 | 24 | 67% |

## Paired comparison to agent

Pair by task and repetition, using only slots with verdicts in both systems; average differences within each task, then across tasks. Positive success differences favor the variant. Incomplete pairs are excluded, so these are descriptive comparisons, not proof of a population improvement. Compare with the repetition table above; no winner is selected automatically.

| system | paired tasks | paired slots | success difference (pp) | settled cost difference ($/task) |
|---|---|---|---|---|
| callers | 24 | 72 | 8.33 | -0.00002 |
| clarify | 24 | 72 | 5.56 | 0.00018 |
| verify | 24 | 72 | 2.78 | 0.00062 |

## Per task (passes / runs, mean coverage)

| task | category | agent | callers | clarify | verify |
|---|---|---|---|---|---|
| F01 | multi_hop | 3/3, 87% | 3/3, 93% | 3/3, 93% | 3/3, 93% |
| F02 | multi_hop | 3/3, 100% | 3/3, 100% | 3/3, 100% | 3/3, 100% |
| F03 | change | 3/3, 100% | 3/3, 93% | 2/3, 73% | 2/3, 73% |
| F04 | distractor | 1/3, 58% | 2/3, 67% | 3/3, 83% | 2/3, 67% |
| F05 | multi_hop | 3/3, 80% | 2/3, 67% | 1/3, 60% | 1/3, 67% |
| F06 | change | 3/3, 83% | 3/3, 100% | 3/3, 75% | 3/3, 92% |
| F07 | multi_hop | 3/3, 80% | 0/3, 60% | 1/3, 67% | 3/3, 80% |
| F08 | explain | 3/3, 75% | 3/3, 75% | 3/3, 75% | 3/3, 75% |
| F09 | multi_hop | 1/3, 60% | 1/3, 53% | 3/3, 80% | 1/3, 53% |
| F10 | ambiguous | 1/3, 67% | 2/3, 67% | 1/3, 67% | 0/3, 47% |
| F11 | out_of_snapshot | 3/3, 92% | 3/3, 100% | 3/3, 100% | 3/3, 75% |
| F12 | distractor | 3/3, 92% | 3/3, 83% | 3/3, 92% | 3/3, 75% |
| R01 | multi_hop | 2/3, 100% | 3/3, 92% | 2/3, 92% | 2/3, 75% |
| R02 | multi_hop | 3/3, 100% | 3/3, 100% | 3/3, 100% | 3/3, 100% |
| R03 | change | 1/3, 58% | 3/3, 75% | 2/3, 67% | 3/3, 75% |
| R04 | multi_hop | 3/3, 100% | 3/3, 100% | 3/3, 100% | 3/3, 100% |
| R05 | multi_hop | 3/3, 92% | 3/3, 100% | 3/3, 100% | 3/3, 92% |
| R06 | multi_hop | 2/3, 67% | 3/3, 75% | 3/3, 75% | 2/3, 67% |
| R07 | change | 2/3, 67% | 3/3, 75% | 3/3, 92% | 3/3, 92% |
| R08 | change | 2/3, 93% | 3/3, 100% | 3/3, 93% | 3/3, 93% |
| R09 | ambiguous | 2/3, 100% | 3/3, 100% | 2/3, 100% | 2/3, 89% |
| R10 | out_of_snapshot | 3/3, 100% | 3/3, 100% | 3/3, 100% | 3/3, 100% |
| R11 | distractor | 2/3, 83% | 3/3, 92% | 3/3, 100% | 3/3, 83% |
| R12 | distractor | 3/3, 92% | 3/3, 92% | 3/3, 100% | 3/3, 83% |
