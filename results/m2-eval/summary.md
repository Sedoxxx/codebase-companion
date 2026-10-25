# Evaluation summary

Model: `gpt-6-luna` (reasoning effort `low`), judge: `gpt-6.1-sol`. Tasks: 24, runs per task: 3. Task file sha256: `a8a11aaf690f`.

Pass = judge coverage >= 0.75, localization = 1, no critical error, at least one citation and all citations valid.

## Quality (mean over all runs)

| system | runs | pass rate | coverage | grounded claim precision | citation validity | localization | evidence recall | recommendation (0-2) | critical errors |
|---|---|---|---|---|---|---|---|---|---|
| agent | 72 | 82% | 85% | 92% | 100% | 100% | 89% | 1.69 | 3 |
| retrieval | 72 | 43% | 59% | 92% | 100% | 99% | 77% | 1.19 | 3 |
| closed_book | 72 | 4% | 54% | 13% | 36% | 28% | 16% | 1.26 | 11 |

## Cost per task (mean, with median / max latency)

| system | steps | model calls | tool calls | input tokens | cached | output tokens | $ per task | latency s (mean / median / max) |
|---|---|---|---|---|---|---|---|---|
| agent | 10.4 | 10.4 | 9.4 | 42539 | 34892 | 1316 | $0.0018 | 24.3 / 22.5 / 62.2 |
| retrieval | 3.0 | 2.0 | 4.0 | 5329 | 322 | 1104 | $0.0011 | 13.9 / 13.7 / 19.1 |
| closed_book | 1.0 | 1.0 | 0.0 | 258 | 0 | 1415 | $0.0007 | 16.5 / 16.2 / 22.8 |

Total spend: runs $0.256, judge $2.047.

## Path level

| system | retrieval recall | first gold hit (median step) | tool errors / run | empty results / run | repeated calls / run | forced finishes | nudges |
|---|---|---|---|---|---|---|---|
| agent | 90% | 1.00 | 0.00 | 0.69 | 0.00 | 0 | 1 |
| retrieval | 77% | 2.00 | 0.00 | 0.00 | 0.00 | 0 | 0 |
| closed_book | 0% | – | 0.00 | 0.00 | 0.00 | 0 | 0 |

## Behaviour checks

| system | asked on ambiguous tasks | asked on clear tasks | names missing dependency (out-of-snapshot) |
|---|---|---|---|
| agent | 1/6 | 0/66 | 9/9 |
| retrieval | 0/6 | 0/66 | 8/9 |
| closed_book | 0/6 | 0/66 | 9/9 |

## By category (pass rate / coverage)

| category | tasks | agent | retrieval | closed_book |
|---|---|---|---|---|
| ambiguous | 2 | 67% / 87% | 33% / 59% | 0% / 40% |
| change | 5 | 93% / 83% | 27% / 47% | 20% / 60% |
| distractor | 4 | 83% / 83% | 33% / 56% | 0% / 54% |
| explain | 1 | 100% / 75% | 100% / 75% | 0% / 33% |
| multi_hop | 10 | 73% / 85% | 43% / 64% | 0% / 54% |
| out_of_snapshot | 2 | 100% / 96% | 83% / 67% | 0% / 62% |

## Run-to-run spread (pass rate per repetition)

| system | run 1 | run 2 | run 3 |
|---|---|---|---|
| agent | 88% | 75% | 83% |
| retrieval | 50% | 42% | 38% |
| closed_book | 0% | 4% | 8% |

## Per task (passes / runs, mean coverage)

| task | category | agent | retrieval | closed_book |
|---|---|---|---|---|
| F01 | multi_hop | 3/3, 100% | 0/3, 53% | 0/3, 67% |
| F02 | multi_hop | 3/3, 100% | 1/3, 50% | 0/3, 67% |
| F03 | change | 3/3, 93% | 1/3, 60% | 2/3, 73% |
| F04 | distractor | 1/3, 58% | 0/3, 33% | 0/3, 33% |
| F05 | multi_hop | 0/3, 60% | 1/3, 60% | 0/3, 40% |
| F06 | change | 3/3, 83% | 0/3, 25% | 0/3, 42% |
| F07 | multi_hop | 1/3, 60% | 0/3, 53% | 0/3, 27% |
| F08 | explain | 3/3, 75% | 3/3, 75% | 0/3, 33% |
| F09 | multi_hop | 2/3, 80% | 0/3, 60% | 0/3, 47% |
| F10 | ambiguous | 1/3, 73% | 2/3, 73% | 0/3, 47% |
| F11 | out_of_snapshot | 3/3, 92% | 2/3, 58% | 0/3, 33% |
| F12 | distractor | 3/3, 92% | 1/3, 50% | 0/3, 42% |
| R01 | multi_hop | 2/3, 92% | 0/3, 33% | 0/3, 58% |
| R02 | multi_hop | 3/3, 92% | 3/3, 100% | 0/3, 50% |
| R03 | change | 2/3, 67% | 0/3, 25% | 0/3, 50% |
| R04 | multi_hop | 3/3, 100% | 3/3, 75% | 0/3, 83% |
| R05 | multi_hop | 3/3, 100% | 3/3, 83% | 0/3, 75% |
| R06 | multi_hop | 2/3, 67% | 2/3, 67% | 0/3, 25% |
| R07 | change | 3/3, 92% | 1/3, 50% | 0/3, 67% |
| R08 | change | 3/3, 80% | 2/3, 73% | 1/3, 67% |
| R09 | ambiguous | 3/3, 100% | 0/3, 44% | 0/3, 33% |
| R10 | out_of_snapshot | 3/3, 100% | 3/3, 75% | 0/3, 92% |
| R11 | distractor | 3/3, 92% | 1/3, 75% | 0/3, 42% |
| R12 | distractor | 3/3, 92% | 2/3, 67% | 0/3, 100% |
