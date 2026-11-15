# Optional model escalation (issue #14)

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

## Trial

See the end of this file (added after the trial).
