# Evaluation summary

Model: `gpt-6-luna` (reasoning effort `low`), judge: `gpt-6.1-sol`. Tasks: 60, runs per task: 1. Task file sha256: `ca3db9a0bd17`.

Pass = judge coverage >= 0.75, localization = 1, no critical error, at least one citation and all citations valid.

## Completion and failures

| system | expected slots | completed | failed | not run | missing judgments |
|---|---|---|---|---|---|
| agent | 60 | 60 | 0 | 0 | 60 |
| agent_hybrid | 60 | 60 | 0 | 0 | 60 |
| agent_navigation | 60 | 60 | 0 | 0 | 60 |
| agent_ranked | 60 | 60 | 0 | 0 | 60 |

Pass rates are ungraded (–) until every included slot has a verdict; failed runs count as failures, unrun slots and missing judgments do not establish failure. Coverage/claim scores average available judgments only. Cost totals contain recorded spend only.

## Quality

| system | runs | pass rate | coverage | grounded claim precision | grounded citation rate | citation validity | localization | evidence recall | recommendation (0-2) | critical errors |
|---|---|---|---|---|---|---|---|---|---|---|
| agent | 60 | – | – | – | 98.33% | 98% | 95% | 95% | – | 0 |
| agent_hybrid | 60 | – | – | – | 100.00% | 100% | 97% | 97% | – | 0 |
| agent_navigation | 60 | – | – | – | 100.00% | 100% | 97% | 96% | – | 0 |
| agent_ranked | 60 | – | – | – | 98.33% | 98% | 95% | 91% | – | 0 |

## Cost per task (mean, with median / max latency)

A mean is unavailable (–) when any expected slot lacks that measurement. Settled costs exclude unresolved reservations; the accounting table includes earlier failed attempts.

| system | steps | model calls | tool calls | input tokens | cached | output tokens | settled $ per task | latency s (mean / median / max) |
|---|---|---|---|---|---|---|---|---|
| agent | 7.7 | 7.7 | 6.5 | 27576 | 20494 | 1161 | 0.0016 | 20.6 / 18.7 / 61.3 |
| agent_hybrid | 6.3 | 6.3 | 5.3 | 35059 | 25999 | 1114 | 0.0019 | 27.5 / 26.7 / 55.1 |
| agent_navigation | 7.7 | 7.7 | 6.6 | 26491 | 19574 | 1135 | 0.0016 | 20.7 / 19.4 / 44.4 |
| agent_ranked | 6.8 | 6.8 | 5.8 | 25173 | 19225 | 1035 | 0.0014 | 19.9 / 18.4 / 102.4 |

## Recorded accounting (all attempts)

Known settled charges and reservation amounts recorded at attempt time are separate. Reservations may later be reconciled; the shared ledger is authoritative. Missing accounting is unknown, never free. Totals exclude missing charges.

| system | attempts | known settled $ | unknown spend attempts | recorded reserved $ | unknown reservation status |
|---|---|---|---|---|---|
| agent runs | 60 | 0.098623 | 0 | 0 | 0 |
| agent_hybrid runs | 60 | 0.115514 | 0 | 0.265572 | 0 |
| agent_navigation runs | 60 | 0.096145 | 0 | 0.265572 | 0 |
| agent_ranked runs | 60 | 0.086993 | 0 | 0 | 0 |
| agent judge | 0 | – | 0 | – | 0 |
| agent_hybrid judge | 0 | – | 0 | – | 0 |
| agent_navigation judge | 0 | – | 0 | – | 0 |
| agent_ranked judge | 0 | – | 0 | – | 0 |

## Path level

| system | retrieval recall | first gold hit (median step) | tool errors / run | empty results / run | repeated calls / run | forced finishes | nudges |
|---|---|---|---|---|---|---|---|
| agent | 99% | 1.00 | 0.00 | 0.57 | 0.00 | 0 | 4 |
| agent_hybrid | 99% | 1.00 | 0.02 | 0.40 | 0.00 | 0 | 2 |
| agent_navigation | 99% | 1.00 | 0.00 | 0.65 | 0.00 | 0 | 1 |
| agent_ranked | 95% | 1.00 | 0.02 | 0.23 | 0.00 | 0 | 0 |

## Behaviour checks

| system | asked on ambiguous tasks | asked on clear tasks | names missing dependency (out-of-snapshot) |
|---|---|---|---|
| agent | 2/6 | 1/54 | 0/0 |
| agent_hybrid | 1/6 | 0/54 | 0/0 |
| agent_navigation | 2/6 | 1/54 | 0/0 |
| agent_ranked | 0/6 | 0/54 | 0/0 |

## By category (pass rate / coverage)

| category | tasks | agent | agent_hybrid | agent_navigation | agent_ranked |
|---|---|---|---|---|---|
| ambiguous | 6 | – / – | – / – | – / – | – / – |
| behavior | 4 | – / – | – / – | – / – | – / – |
| change | 13 | – / – | – / – | – / – | – / – |
| multi_hop | 31 | – / – | – / – | – / – | – / – |
| unanswerable | 6 | – / – | – / – | – / – | – / – |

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
| C-M01 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| C-M02 | behavior | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| C-M03 | change | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| C-M04 | behavior | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| C-M05 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| C-M06 | ambiguous | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| C-M07 | unanswerable | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| C-P01 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| C-P02 | behavior | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| C-P03 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| C-P04 | behavior | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| C-P05 | change | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| C-P06 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| C-P07 | ambiguous | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| C-P08 | unanswerable | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-B01 | change | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-B02 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-B03 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-B04 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-B05 | change | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-B06 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-B07 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-B08 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-B09 | change | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-B10 | ambiguous | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-B11 | unanswerable | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-CT01 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-CT02 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-CT03 | change | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-CT04 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-CT05 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-CT06 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-CT07 | change | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-CT08 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-CT09 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-CT10 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-CT11 | ambiguous | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-CT12 | unanswerable | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-I01 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-I02 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-I03 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-I04 | change | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-I05 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-I06 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-I07 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-I08 | change | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-I09 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-I10 | ambiguous | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-I11 | unanswerable | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-S01 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-S02 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-S03 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-S04 | change | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-S05 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-S06 | multi_hop | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-S07 | change | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-S08 | change | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-S09 | change | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-S10 | ambiguous | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
| V2-S11 | unanswerable | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) | 0/1, – (ungraded) |
