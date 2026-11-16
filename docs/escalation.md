# Optional model escalation (issue #14)

Related: #58 ran a separate stronger-model trial on D01–D03 ([model-escalation-results.md](model-escalation-results.md)) and reached the same decision (keep gpt-6-luna, no automatic escalation). This document adds the opt-in runtime path with logged per-run decisions and a trial on the hardest M3 tasks.

`agent_escalate` runs the normal M2 agent on `gpt-6-luna`. A deterministic rule then decides whether a
stronger model reruns the same ticket. It is opt in (`--system agent_escalate`) and is **not** an M3 variant.
The M3 comparison does not use it.

## Decision rule

The rule only uses signals the first run already produced, so deciding costs nothing.
Every decision is written to the trace as a `controller` event with `action: escalation_decision`, the
trigger, a plain-language reason, the first-run cost, the estimated escalation cost and the per-run budget.

| first run | decision | reason in the trace |
|---|---|---|
| stopped by `api_error`, `cancelled` or `wall_time` | no | infrastructure stop, a stronger model would not fix it |
| status `needs_clarification` | no | only the developer can answer the open question |
| `forced_finish:*` (a budget ran out) | escalate | a budget ran out before the agent chose to finish |
| status `partial` | escalate | the agent marked its own answer as partial |
| citation gate still `annotated` after the repair round | escalate | citations were still invalid after the repair round |
| no valid citation in the answer | escalate | the answer has no valid citation |
| anything else | no | the first answer passed every cheap check |

**Per-run budget.** Before escalating, the rule prices the first run's token counts at the stronger
model's rates and multiplies by 1.5, because the second run's size is unknown. If first cost plus that
estimate exceeds `--max-run-usd` (default $0.10), it does not escalate and logs why. An unknown first-run
cost also blocks escalation. Unknown is never treated as zero.

**Cost accounting.** Both runs go through the guarded `companion.llm.call_model` path and the shared
ledger, like every other request. The run row stores combined totals and keeps the first answer, status
and totals under `escalation`, so both outcomes can be scored.

```bash
python -m companion run F05 --system agent_escalate
python -m companion run F05 --system agent_escalate --escalation-model gpt-6.1-sol --max-run-usd 0.05
```

## Trial (declared on issue #14 before any paid call)

**Question:** does escalating weak first answers from `gpt-6-luna` to `gpt-6.1-sol` lower cost per
correct answer without lowering the pass rate (tolerance 0 pp)? Trial cap $2, same local ledger as the
M3 rerun, unchanged M2 judge.

1. **Free replay:** we applied the rule to the 71 judged baseline `agent` runs of the M3 comparison
   (`results/m3-eval`), using only their saved traces.
2. **Stronger model on the hardest development tasks:** the plain M2 agent with
   `--model gpt-6.1-sol` on F04, F05, F07, F10, R01 and F11, one run each ([results/escalation-trial/](../results/escalation-trial/summary.md)).
   We chose these as the lowest M2 agent pass rates, the M2 critical-error task R01, and F11, where the
   rule fired once.
3. **Live `agent_escalate`:** two runs on F05 and F11 ([results/escalation-live/](../results/escalation-live/summary.md)).

Full output: [results/escalation-trial/escalation_analysis.md](../results/escalation-trial/escalation_analysis.md).

| finding | number |
|---|---|
| baseline runs where the rule fires | 1/71 (F11 r1, `partial`) |
| baseline failures (judge) caught by the rule | **0/15** |
| `gpt-6.1-sol` on the six hard tasks | 6/6 pass, coverage 97%, 0 critical errors |
| cost per run, `gpt-6.1-sol` vs `gpt-6-luna` | $0.038–$0.059 vs ~$0.0019 (about 27×) |
| live `agent_escalate` (F05, F11) | both kept the first answer ("passed every cheap check"), both passed, $0.0022 each |

| policy (71 baseline runs) | pass rate | $ per task | $ per correct answer |
|---|---|---|---|
| `gpt-6-luna` only | 78.9% | $0.0019 | $0.0024 |
| luna, escalate on the cheap rule | 78.9% | $0.0024 | $0.0030 |

**Decision: routing stays off by default.**

- **Why the rule fails:** the baseline's failures are content errors (missed callers, wrong claims,
  no clarification), and none of them shows up as a partial status, a forced finish or a bad citation.
  So the rule only adds cost.
- **Why "always use the stronger model" is not the answer:** it passed all six hard tasks, but at
  about $0.05 per task. Even at a 100% pass rate that is about $0.05 per correct answer, roughly 20×
  the luna-only $0.0024.
- **Caveat:** the stronger model is also the judge here, so its 6/6 may be optimistic.

A useful router would need a trigger that sees content quality, for example the `verify` self-check
or a judge-like check, and that check costs money on every ticket. That is future work.

Spend for the whole trial (6 Sol runs, 2 live runs, 8 judgments) is in the ledger status reported on
issue #14.
