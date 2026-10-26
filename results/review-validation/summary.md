# Evaluation summary

Model: `gpt-6-luna` (reasoning effort `low`), judge: `gpt-6.1-sol`. Tasks: 1, runs per task: 1. Task file sha256: `4ee6c6e96dbe`.

Pass = judge coverage >= 0.75, localization = 1, no critical error, at least one citation and all citations valid.

## Completion and failures

| system | expected slots | completed | failed | not run | missing judgments |
|---|---|---|---|---|---|
| agent | 1 | 1 | 0 | 0 | 0 |

Pass rate counts failed/unrun slots as failures. Coverage/claim scores average available judgments only. Missing judgments remain ungraded; cost totals contain recorded spend only.

## Quality

| system | runs | pass rate | coverage | grounded claim precision | grounded citation rate | citation validity | localization | evidence recall | recommendation (0-2) | critical errors |
|---|---|---|---|---|---|---|---|---|---|---|
| agent | 1 | 100% | 75% | 92% | 100.00% | 100% | 100% | 50% | 1.00 | 0 |

## Cost per task (mean, with median / max latency)

| system | steps | model calls | tool calls | input tokens | cached | output tokens | $ per task | latency s (mean / median / max) |
|---|---|---|---|---|---|---|---|---|
| agent | 13.0 | 13.0 | 12.0 | 47718 | 40463 | 1373 | $0.0018 | 26.4 / 26.4 / 26.4 |

Total spend: runs $0.002, judge $0.009.

## Path level

| system | retrieval recall | first gold hit (median step) | tool errors / run | empty results / run | repeated calls / run | forced finishes | nudges |
|---|---|---|---|---|---|---|---|
| agent | 50% | 1 | 0.00 | 1.00 | 0.00 | 0 | 0 |

## Behaviour checks

| system | asked on ambiguous tasks | asked on clear tasks | names missing dependency (out-of-snapshot) |
|---|---|---|---|
| agent | 0/0 | 0/1 | 0/0 |

## By category (pass rate / coverage)

| category | tasks | agent |
|---|---|---|
| multi_hop | 1 | 100% / 75% |

## Run-to-run spread (pass rate per repetition)

| system | run 1 |
|---|---|
| agent | 100% |

## Per task (passes / runs, mean coverage)

| task | category | agent |
|---|---|---|
| R05 | multi_hop | 1/1, 75% |
