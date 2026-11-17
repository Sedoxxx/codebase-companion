# Evaluation summary

Model: `gpt-6-luna` (reasoning effort `low`), judge: `gpt-6.1-sol`. Tasks: 2, runs per task: 1. Task file sha256: `4ee6c6e96dbe`.

Pass = judge coverage >= 0.75, localization = 1, no critical error, at least one citation and all citations valid.

## Completion and failures

| system | expected slots | completed | failed | not run | missing judgments |
|---|---|---|---|---|---|
| agent_escalate | 2 | 2 | 0 | 0 | 0 |

Pass rates are ungraded (–) until every included slot has a verdict; failed runs count as failures, unrun slots and missing judgments do not establish failure. Coverage/claim scores average available judgments only. Cost totals contain recorded spend only.

## Quality

| system | runs | pass rate | coverage | grounded claim precision | grounded citation rate | citation validity | localization | evidence recall | recommendation (0-2) | critical errors |
|---|---|---|---|---|---|---|---|---|---|---|
| agent_escalate | 2 | 100% | 90% | 96% | 100.00% | 100% | 100% | 90% | 2.00 | 0 |

## Cost per task (mean, with median / max latency)

A mean is unavailable (–) when any expected slot lacks that measurement. Settled costs exclude unresolved reservations; the accounting table includes earlier failed attempts.

| system | steps | model calls | tool calls | input tokens | cached | output tokens | settled $ per task | latency s (mean / median / max) |
|---|---|---|---|---|---|---|---|---|
| agent_escalate | 14.0 | 14.0 | 12.5 | 52396 | 44721 | 1649 | 0.0022 | 25.3 / 25.3 / 25.4 |

## Recorded accounting (all attempts)

Known settled charges and reservation amounts recorded at attempt time are separate. Reservations may later be reconciled; the shared ledger is authoritative. Missing accounting is unknown, never free. Totals exclude missing charges.

| system | attempts | known settled $ | unknown spend attempts | recorded reserved $ | unknown reservation status |
|---|---|---|---|---|---|
| agent_escalate runs | 2 | 0.004415 | 0 | 0 | 0 |
| agent_escalate judge | 2 | 0.024034 | 0 | 0 | 0 |

## Path level

| system | retrieval recall | first gold hit (median step) | tool errors / run | empty results / run | repeated calls / run | forced finishes | nudges |
|---|---|---|---|---|---|---|---|
| agent_escalate | 100% | 1.00 | 0.00 | 3.00 | 0.00 | 0 | 0 |

## Behaviour checks

| system | asked on ambiguous tasks | asked on clear tasks | names missing dependency (out-of-snapshot) |
|---|---|---|---|
| agent_escalate | 0/0 | 0/2 | 1/1 |

## By category (pass rate / coverage)

| category | tasks | agent_escalate |
|---|---|---|
| multi_hop | 1 | 100% / 80% |
| out_of_snapshot | 1 | 100% / 100% |

## Run-to-run spread (pass rate per repetition)

| system | run 1 |
|---|---|
| agent_escalate | 100% |

## Repeated-run reliability (pass^k)

For each fully graded task with n repeated runs and c passes, estimate the probability of k independent successes by C(c,k)/C(n,k), then average tasks equally. This assumes independent runs under unchanged conditions; it is not pass@k (at least one success). Tasks with missing verdicts or fewer than k runs are excluded. With three runs, pass^3 is only an all-three-pass frequency and has substantial sampling uncertainty.

| system | k | eligible tasks | pass^k |
|---|---|---|---|
| agent_escalate | 1 | 2 | 100% |

## Per task (passes / runs, mean coverage)

| task | category | agent_escalate |
|---|---|---|
| F05 | multi_hop | 1/1, 80% |
| F11 | out_of_snapshot | 1/1, 100% |
