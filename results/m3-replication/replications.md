# Two independent M3 replications

A = `results/m3-replication`, B = `results/m3-eval`. Same frozen tasks, variants, model, judge and pass rule, run on different machines with separate ledgers. Pooled = both, up to 6 judged runs per task.

## Pass rate, critical errors and cost

| variant | pass A | pass B | **pass pooled** | critical errors A + B | $ per task A / B | latency s A / B |
|---|---|---|---|---|---|---|
| agent | 78.9% (71) | 80.6% (72) | **79.7%** (143) | 7 | $0.0019 / $0.0020 | 19.8 / 23.9 |
| clarify | 78.9% (71) | 86.1% (72) | **82.5%** (143) | 11 | $0.0022 / $0.0022 | 23.1 / 25.0 |
| callers | 80.3% (71) | 88.9% (72) | **84.6%** (143) | 4 | $0.0021 / $0.0020 | 21.2 / 22.1 |
| verify | 71.4% (70) | 83.3% (72) | **77.5%** (142) | 4 | $0.0026 / $0.0027 | 27.5 / 29.6 |

## Pooled paired difference to `agent` (task level, 95% bootstrap CI over tasks)

| variant | pass diff (pp) | 95% CI | tasks better / worse / same |
|---|---|---|---|
| clarify | +2.8 | -6.2 to +11.8 | 8 / 5 / 11 |
| callers | +4.9 | -2.1 to +13.2 | 7 / 3 / 14 |
| verify | -2.4 | -8.6 to +3.5 | 4 / 6 / 14 |

## How much does one variant differ from itself between the two replications?

Replication flip rate = share of (task, repetition) slots where the same variant passes in one replication and fails in the other. Task swing = tasks whose pass count moved by 2 or more out of 3.

| variant | replication flip rate | tasks with a swing of 2+ out of 3 |
|---|---|---|
| agent | 24% | F04 (3→1), F05 (1→3), F07 (0→3) |
| clarify | 15% | F09 (1→3) |
| callers | 20% | F04 (0→2), F07 (3→0), F10 (0→2), R09 (1→3) |
| verify | 23% | F07 (1→3), R03 (1→3), R11 (0→3) |

## Pooled pass^k (C(c,k)/C(n,k) per task, tasks with 6 judged runs)

| variant | tasks | pass^1 | pass^2 | pass^3 |
|---|---|---|---|---|
| agent | 23 | 79% | 68% | 60% |
| clarify | 23 | 82% | 71% | 64% |
| callers | 23 | 84% | 74% | 68% |
| verify | 22 | 77% | 66% | 59% |

## Per task, pooled passes out of judged runs

| task | agent | clarify | callers | verify |
|---|---|---|---|---|
| F01 | 6/6 | 6/6 | 6/6 | 6/6 |
| F02 | 6/6 | 6/6 | 6/6 | 6/6 |
| F03 | 6/6 | 3/6 | 5/6 | 5/6 |
| F04 | 4/6 | 6/6 | 2/6 | 4/6 |
| F05 | 4/6 | 2/6 | 5/6 | 3/6 |
| F06 | 6/6 | 5/6 | 6/6 | 6/6 |
| F07 | 3/6 | 2/6 | 3/6 | 4/6 |
| F08 | 6/6 | 6/6 | 6/6 | 6/6 |
| F09 | 1/6 | 4/6 | 2/6 | 1/6 |
| F10 | 1/6 | 2/6 | 2/6 | 0/6 |
| F11 | 6/6 | 6/6 | 6/6 | 5/5 |
| F12 | 5/5 | 5/5 | 5/5 | 3/5 |
| R01 | 5/6 | 3/6 | 6/6 | 5/6 |
| R02 | 6/6 | 6/6 | 6/6 | 6/6 |
| R03 | 2/6 | 5/6 | 6/6 | 4/6 |
| R04 | 6/6 | 6/6 | 6/6 | 6/6 |
| R05 | 6/6 | 6/6 | 6/6 | 6/6 |
| R06 | 5/6 | 5/6 | 5/6 | 3/6 |
| R07 | 5/6 | 6/6 | 6/6 | 6/6 |
| R08 | 5/6 | 6/6 | 5/6 | 6/6 |
| R09 | 4/6 | 5/6 | 4/6 | 4/6 |
| R10 | 6/6 | 6/6 | 6/6 | 6/6 |
| R11 | 4/6 | 5/6 | 6/6 | 3/6 |
| R12 | 6/6 | 6/6 | 5/6 | 6/6 |
