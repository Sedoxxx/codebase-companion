# Evaluation summary

Model: `gpt-6-luna` (reasoning effort `low`), judge: `gpt-6.1-sol`. Tasks: 24, runs per task: 3. Task file sha256: `4ee6c6e96dbe`.

Pass = judge coverage >= 0.75, localization = 1, no critical error, at least one citation and all citations valid.

## Completion and failures

| system | expected slots | completed | failed | not run | missing judgments |
|---|---|---|---|---|---|
| agent | 72 | 72 | 0 | 0 | 1 |
| callers | 72 | 72 | 0 | 0 | 1 |
| clarify | 72 | 72 | 0 | 0 | 1 |
| verify | 72 | 72 | 0 | 0 | 2 |

Pass rates are ungraded (–) until every included slot has a verdict; failed runs count as failures, unrun slots and missing judgments do not establish failure. Coverage/claim scores average available judgments only. Cost totals contain recorded spend only.

## Quality

| system | runs | pass rate | coverage | grounded claim precision | grounded citation rate | citation validity | localization | evidence recall | recommendation (0-2) | critical errors |
|---|---|---|---|---|---|---|---|---|---|---|
| agent | 72 | – | 81% | 92% | 100.00% | 100% | 100% | 90% | 1.66 | 3 |
| callers | 72 | – | 85% | 92% | 100.00% | 100% | 100% | 90% | 1.70 | 3 |
| clarify | 72 | – | 85% | 90% | 100.00% | 100% | 100% | 90% | 1.68 | 6 |
| verify | 72 | – | 79% | 94% | 99.91% | 100% | 100% | 88% | 1.70 | 2 |

## Cost per task (mean, with median / max latency)

A mean is unavailable (–) when any expected slot lacks that measurement. Settled costs exclude unresolved reservations; the accounting table includes earlier failed attempts.

| system | steps | model calls | tool calls | input tokens | cached | output tokens | settled $ per task | latency s (mean / median / max) |
|---|---|---|---|---|---|---|---|---|
| agent | 10.2 | 10.2 | 9.1 | 39825 | 32316 | 1263 | 0.0019 | 19.9 / 19.7 / 32.0 |
| callers | 10.7 | 10.7 | 9.5 | 45844 | 37762 | 1440 | 0.0021 | 21.2 / 20.8 / 39.2 |
| clarify | 12.2 | 12.2 | 11.2 | 52087 | 43747 | 1496 | 0.0022 | 23.1 / 22.6 / 40.0 |
| verify | 11.4 | 11.4 | 9.3 | 50547 | 41333 | 2134 | 0.0026 | 27.5 / 27.0 / 44.2 |

## Recorded accounting (all attempts)

Known settled charges and reservation amounts recorded at attempt time are separate. Reservations may later be reconciled; the shared ledger is authoritative. Missing accounting is unknown, never free. Totals exclude missing charges.

| system | attempts | known settled $ | unknown spend attempts | recorded reserved $ | unknown reservation status |
|---|---|---|---|---|---|
| agent runs | 72 | 0.134504 | 0 | 0 | 0 |
| callers runs | 72 | 0.149935 | 0 | 0 | 0 |
| clarify runs | 72 | 0.158571 | 0 | 0 | 0 |
| verify runs | 72 | 0.187701 | 0 | 0 | 0 |
| agent judge | 71 | 0.867889 | 0 | 0 | 0 |
| callers judge | 71 | 0.895848 | 0 | 0 | 0 |
| clarify judge | 71 | 0.899008 | 0 | 0 | 0 |
| verify judge | 70 | 0.825393 | 0 | 0 | 0 |

## Path level

| system | retrieval recall | first gold hit (median step) | tool errors / run | empty results / run | repeated calls / run | forced finishes | nudges |
|---|---|---|---|---|---|---|---|
| agent | 91% | 1.00 | 0.03 | 0.51 | 0.00 | 0 | 1 |
| callers | 92% | 1.00 | 0.01 | 0.43 | 0.00 | 0 | 1 |
| clarify | 93% | 2.00 | 0.00 | 0.75 | 0.00 | 0 | 0 |
| verify | 91% | 1.00 | 0.00 | 0.43 | 0.00 | 0 | 5 |

## Behaviour checks

| system | asked on ambiguous tasks | asked on clear tasks | names missing dependency (out-of-snapshot) |
|---|---|---|---|
| agent | 2/6 | 0/66 | 9/9 |
| callers | 3/6 | 0/66 | 9/9 |
| clarify | 1/6 | 0/66 | 9/9 |
| verify | 3/6 | 0/66 | 9/9 |

## By category (pass rate / coverage)

| category | tasks | agent | callers | clarify | verify |
|---|---|---|---|---|---|
| ambiguous | 2 | 33% / 74% | 17% / 71% | 67% / 83% | 33% / 73% |
| change | 5 | 87% / 78% | 87% / 82% | 80% / 80% | 87% / 83% |
| distractor | 4 | – / 82% | – / 77% | – / 89% | – / 64% |
| explain | 1 | 100% / 75% | 100% / 75% | 100% / 75% | 100% / 75% |
| multi_hop | 10 | 73% / 80% | 90% / 89% | 70% / 84% | 73% / 84% |
| out_of_snapshot | 2 | 100% / 100% | 100% / 100% | 100% / 100% | – / 90% |

## Run-to-run spread (pass rate per repetition)

| system | run 1 | run 2 | run 3 |
|---|---|---|---|
| agent | 75% | 88% | – |
| callers | 88% | 79% | – |
| clarify | 83% | 75% | – |
| verify | 75% | 67% | – |

## Repeated-run reliability (pass^k)

For each fully graded task with n repeated runs and c passes, estimate the probability of k independent successes by C(c,k)/C(n,k), then average tasks equally. This assumes independent runs under unchanged conditions; it is not pass@k (at least one success). Tasks with missing verdicts or fewer than k runs are excluded. With three runs, pass^3 is only an all-three-pass frequency and has substantial sampling uncertainty.

| system | k | eligible tasks | pass^k |
|---|---|---|---|
| agent | 1 | 23 | 78% |
| agent | 2 | 23 | 72% |
| agent | 3 | 23 | 70% |
| callers | 1 | 23 | 80% |
| callers | 2 | 23 | 71% |
| callers | 3 | 23 | 65% |
| clarify | 1 | 23 | 78% |
| clarify | 2 | 23 | 65% |
| clarify | 3 | 23 | 61% |
| verify | 1 | 22 | 73% |
| verify | 2 | 22 | 64% |
| verify | 3 | 22 | 59% |

## Paired comparison to agent

Pair by task and repetition, using only slots with verdicts in both systems; average differences within each task, then across tasks. Positive success differences favor the variant. Incomplete pairs are excluded, so these are descriptive comparisons, not proof of a population improvement. Compare with the repetition table above; no winner is selected automatically.

| system | paired tasks | paired slots | success difference (pp) | settled cost difference ($/task) |
|---|---|---|---|---|
| callers | 24 | 71 | 1.39 | 0.00021 |
| clarify | 24 | 71 | 0.00 | 0.00034 |
| verify | 24 | 70 | -8.33 | 0.00074 |

## Per task (passes / runs, mean coverage)

| task | category | agent | callers | clarify | verify |
|---|---|---|---|---|---|
| F01 | multi_hop | 3/3, 93% | 3/3, 100% | 3/3, 100% | 3/3, 100% |
| F02 | multi_hop | 3/3, 100% | 3/3, 100% | 3/3, 100% | 3/3, 100% |
| F03 | change | 3/3, 87% | 2/3, 80% | 1/3, 73% | 3/3, 80% |
| F04 | distractor | 3/3, 75% | 0/3, 50% | 3/3, 75% | 2/3, 75% |
| F05 | multi_hop | 1/3, 60% | 3/3, 80% | 1/3, 60% | 2/3, 73% |
| F06 | change | 3/3, 75% | 3/3, 83% | 2/3, 75% | 3/3, 92% |
| F07 | multi_hop | 0/3, 60% | 3/3, 87% | 1/3, 73% | 1/3, 67% |
| F08 | explain | 3/3, 75% | 3/3, 75% | 3/3, 75% | 3/3, 75% |
| F09 | multi_hop | 0/3, 47% | 1/3, 67% | 1/3, 60% | 0/3, 53% |
| F10 | ambiguous | 0/3, 60% | 0/3, 53% | 1/3, 67% | 0/3, 47% |
| F11 | out_of_snapshot | 3/3, 100% | 3/3, 100% | 3/3, 100% | 2/3, 75% (ungraded) |
| F12 | distractor | 2/3, 88% (ungraded) | 2/3, 88% (ungraded) | 2/3, 100% (ungraded) | 0/3, 50% (ungraded) |
| R01 | multi_hop | 3/3, 75% | 3/3, 100% | 1/3, 83% | 3/3, 92% |
| R02 | multi_hop | 3/3, 100% | 3/3, 100% | 3/3, 100% | 3/3, 100% |
| R03 | change | 1/3, 58% | 3/3, 75% | 3/3, 75% | 1/3, 58% |
| R04 | multi_hop | 3/3, 100% | 3/3, 100% | 3/3, 100% | 3/3, 100% |
| R05 | multi_hop | 3/3, 92% | 3/3, 92% | 3/3, 100% | 3/3, 92% |
| R06 | multi_hop | 3/3, 75% | 2/3, 67% | 2/3, 67% | 1/3, 58% |
| R07 | change | 3/3, 83% | 3/3, 83% | 3/3, 83% | 3/3, 83% |
| R08 | change | 3/3, 87% | 2/3, 87% | 3/3, 93% | 3/3, 100% |
| R09 | ambiguous | 2/3, 89% | 1/3, 89% | 3/3, 100% | 2/3, 100% |
| R10 | out_of_snapshot | 3/3, 100% | 3/3, 100% | 3/3, 100% | 3/3, 100% |
| R11 | distractor | 2/3, 83% | 3/3, 92% | 2/3, 92% | 0/3, 50% |
| R12 | distractor | 3/3, 83% | 2/3, 83% | 3/3, 92% | 3/3, 75% |
