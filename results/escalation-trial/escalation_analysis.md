# Escalation analysis (issue #14)

Baseline: 71 graded `agent` runs from `results/m3-eval` (gpt-6-luna). Stronger model: `gpt-6.1-sol` runs from `results/escalation-trial`. Declared tolerance: routing may lower the pass rate by at most 0 pp.

## Does the cheap rule fire on the failures?

| | count |
|---|---|
| runs where a trigger fired | 1/71 |
| failed runs (judge) | 15/71 |
| failed runs caught by a trigger (recall) | 0/15 |
| triggered runs that had failed (precision) | 0/1 |

| trigger | runs | failed among them |
|---|---|---|
| partial | 1 | 0 |

## Stronger model on the same tasks

| task | gpt-6-luna passes (M3 agent) | stronger model passes | luna $ / run | stronger $ / run |
|---|---|---|---|---|
| F04 | 3/3 | 1/1 | $0.0017 | $0.0465 |
| F05 | 1/3 | 1/1 | $0.0018 | $0.0592 |
| F07 | 0/3 | 1/1 | $0.0015 | $0.0492 |
| F10 | 0/3 | 1/1 | $0.0017 | $0.0522 |
| F11 | 3/3 | 1/1 | $0.0020 | $0.0383 |
| R01 | 3/3 | 1/1 | $0.0018 | $0.0521 |

## Expected effect of routing on the 71 graded baseline runs

| policy | pass rate | $ per task | $ per correct answer |
|---|---|---|---|
| gpt-6-luna only | 78.9% | $0.0019 | $0.0024 |
| luna, escalate on trigger | 78.9% | $0.0024 | $0.0030 |

**Decision: keep routing off.** Routing does not lower cost per correct answer within the declared tolerance, so `agent_escalate` stays opt-in and off by default.
