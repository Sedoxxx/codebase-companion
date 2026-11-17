# Preregistered development comparison

Question: Do bounded retrieval, memory or escalation variants improve actionable success without increasing complete investigation cost on the repository-disjoint development release?
Plan: `6fe34ced0f45f6d960d69b24927e3149d0ac76b3fab956845fd192bbd4a660c8`; split: dev; metric: actionable success; synthetic: False.
One primary comparison; all remaining candidates are exploratory. Missing labels/costs are unknown.

| candidate | paired tasks | quality delta | 95% interval | decision |
|---|---|---|---|---|
| agent_ranked | 0 | None | None | insufficient_evidence |
| agent_hybrid | 0 | None | None | insufficient_evidence |
| agent_hybrid_rerank | 0 | None | None | insufficient_evidence |
| agent_memory | 0 | None | None | insufficient_evidence |
| agent_escalate | 0 | None | None | insufficient_evidence |

## Full recorded attempt spend

| system | known agent USD | known judge USD | known failed agent USD | known failed judge USD | unknown agent/judge attempts |
|---|---|---|---|---|---|
| agent | 0 | 0 | 0 | 0 | 0/0 |
| agent_ranked | 0 | 0 | 0 | 0 | 0/0 |
| agent_hybrid | 0 | 0 | 0 | 0 | 0/0 |
| agent_hybrid_rerank | 0 | 0 | 0 | 0 | 0/0 |
| agent_memory | 0 | 0 | 0 | 0 | 0/0 |
| agent_escalate | 0 | 0 | 0 | 0 | 0/0 |

Per-task paired regressions (hashed task identifiers):

Selected: **agent** (insufficient_evidence). Retaining the baseline is not evidence of superiority.
No human agreement or live quality is inferred from missing labels or synthetic fixtures.
Known costs include every recorded retry/failure; unknown costs and uncertain reservations are not free. Ledger status is authoritative.
