# Contract holdout diagnostics

Frozen development selection remains `agent`. Only ranked minus agent actionable success is primary.
Labels are LLM reviews; missing grades remain unknown. No human agreement is claimed.

| System | Reviewed / slots | Actionable (known mean) | Unknown success | Agent recorded USD | Contract judge recorded USD | Cost per correct USD |
|---|---:|---:|---:|---:|---:|---:|
| agent | 1 / 1 | 1.000 | 0 | 0.001462385 | 0.011046 | 0.012508385 |
| agent_hybrid | 1 / 1 | unknown | 1 | 0.00211551 | 0.012436 | undefined |
| agent_navigation | 1 / 1 | 1.000 | 0 | 0.00237918 | 0.014016 | 0.01639518 |
| agent_ranked | 1 / 1 | 1.000 | 0 | 0.002590435 | 0.0123535 | undefined |

Known cost subtotals include every recorded failed attempt and retry; unknown charges are not free.
Full per-metric coverage, clarification precision/recall, paired intervals and attempt-time cost uncertainty are in `contract-summary.json`.
Current balances come only from the shared ledger.

LLM labels are not human agreement or ground truth.
Cost includes all recorded retries/failures; missing and uncertain charges remain unknown.
Reservation fields are attempt-time diagnostics; consult the shared ledger for current balances.
Intervals condition on these tasks; six repositories do not establish broad repository generalization.
One repetition cannot measure repeated-run reliability. Only ranked minus agent actionable success is primary.
