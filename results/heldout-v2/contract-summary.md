# Contract holdout diagnostics

Frozen development selection remains `agent`. Only ranked minus agent actionable success is primary.
Labels are LLM reviews; missing grades remain unknown. No human agreement is claimed.

| System | Reviewed / slots | Actionable (known mean) | Unknown success | Agent recorded USD | Contract judge recorded USD | Cost per correct USD |
|---|---:|---:|---:|---:|---:|---:|
| agent | 56 / 60 | 0.477 | 16 | 0.0986230449999999998 | 0.6700612 | undefined |
| agent_hybrid | 58 / 60 | 0.591 | 16 | 0.1155144199999999997 | 0.6846846 | undefined |
| agent_navigation | 54 / 60 | 0.400 | 25 | 0.0961452900000000005 | 0.7178668 | undefined |
| agent_ranked | 58 / 60 | 0.439 | 19 | 0.0869930600000000001 | 0.6488288 | undefined |

Known cost subtotals include every recorded failed attempt and retry; unknown charges are not free.
Full per-metric coverage, clarification precision/recall, paired intervals and attempt-time cost uncertainty are in `contract-summary.json`.
Current balances come only from the shared ledger.

LLM labels are not human agreement or ground truth.
Cost includes all recorded retries/failures; missing and uncertain charges remain unknown.
Reservation fields are attempt-time diagnostics; consult the shared ledger for current balances.
Intervals condition on these tasks; six repositories do not establish broad repository generalization.
One repetition cannot measure repeated-run reliability. Only ranked minus agent actionable success is primary.
