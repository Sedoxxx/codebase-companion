# Shared API budget

The project has one **USD 200** budget. This implementation starts a new accounting period when initialized; it does not know the OpenAI account's historical balance. Agent, baseline, judge and retry requests all pass through `companion.llm.call_model` and share one SQLite ledger. No paid request is made without an existing ledger and sufficient funds.

## Set up once

Choose an absolute path outside source snapshots, shared by every local process/worktree:

```sh
export COMPANION_BUDGET_DB=/absolute/shared/private-budget.sqlite3
python -m companion.budget init --opening-spend 0
python -m companion.budget status
```

Use `0` only for a new $200 allocation. Otherwise enter verified historical spend from the same allocation. Initialization refuses to overwrite an existing file. Store the same environment setting in each worktree's local `.env` or export it in their common launch environment. A missing file, missing variable, invalid price or database error blocks paid dispatch. Never create separate ledgers for the same allocation.

The default per-process launch limit is $10, shared by evaluation threads and their judges. Only with user approval, set `COMPANION_LAUNCH_BUDGET_USD` before starting the process. It cannot exceed $200. Restarting a process starts a new launch, **not** a new global budget. The ordinary agent tool/model/context/wall-time limits still apply.

## Accounting

Before dispatch, a SQLite write transaction checks both ceilings and reserves the maximum modeled request cost: the model's full context at long-context cache-write rates plus requested maximum output. This is intentionally conservative; a request can be rejected near the limit even if its expected cost is small. Reservation is about $0.265572 for Luna or $5.31144 for Sol at 4,096 maximum output tokens. It is released down to the calculated charge after a response, not spent upfront.

The ledger records request/launch IDs, model, pricing version, usage, response ID, timestamps, charges and reservations. It stores no request prompts, source text or API keys. Integer nano-USD arithmetic rounds each charge upwards. Console output updates spent, reserved and available funds after calls; `status` includes per-launch totals and unsettled IDs.

Rates verified on 2026-10-27 cover **gpt-6-luna and gpt-6.1-sol**, Standard processing on the global endpoint, text and custom function tools, 30-minute caching. Calls force Standard and 30m cache policy. Other models, paid built-in tools and custom/regional endpoints are blocked until their pricing is explicitly supported. This narrows prior unrestricted model overrides deliberately.

Usage separates ordinary input, cached reads and cache writes. Cache writes replace ordinary input billing for those tokens, rather than being added twice. Reasoning is already included in output. Requests above 272,000 input tokens apply the documented long-context multipliers. Missing cache-write accounting, inconsistent usage or an unexpected service tier stops the run with the reservation retained. Legacy saved reports are not rewritten.

The wrapper checks the outgoing request for cache breakpoints before reserving funds and rejects any lifetime other than 30 minutes. With that request policy verified, an aggregate cache-write count can be priced when the optional lifetime breakdown is omitted. If the breakdown is present, it must match the aggregate and report zero 12-hour writes. Missing aggregate usage or inconsistent breakdowns retain the reservation. Existing uncertain reservations are unaffected.

Sources: [pricing](https://developers.openai.com/api/docs/pricing), [cache usage](https://developers.openai.com/api/docs/guides/prompt-caching), [Luna bounds](https://developers.openai.com/api/docs/models/gpt-6-luna), [Sol bounds](https://developers.openai.com/api/docs/models/gpt-6.1-sol). Review rates before changing models, tiers, cache settings or providers. Calculated cost is not a verified invoice; taxes, external usage and billing changes require account reconciliation.

## Uncertain requests and recovery

Timeouts, failed requests, missing usage and crashes retain their full reservation, including retries. There is no automatic reservation expiry. `pending` after a crash is treated just like money in flight. Do not assume an API error means no charge.

After checking the provider's billing records and ensuring the original worker has stopped, settle one unresolved ID:

```sh
python -m companion.budget reconcile CALL_ID --usd 0.0123 --evidence 'billing-export-2026-10-27-row-42'
python -m companion.budget status
```

Only unresolved requests can be reconciled; an audit row preserves the amount and evidence reference. Enter no secrets in that reference. A zero amount requires evidence of no charge. Back up the ledger while workers are stopped. Never reset it as a recovery shortcut.

## Limits of enforcement

This is a local controller, not a provider-side account spending cap or a distributed service. Separate computers must route spending through a common controller; independent SQLite copies do not share a budget. Unguarded old worktrees and other programs are not intercepted. Local files can be tampered with by their owner; AGENTS.md prohibits bypass. Keep account-level controls and invoice reconciliation alongside this ledger. An unexpected provider charge can only be detected after it occurs; the guard relies on verified request bounds and rates.

## Economical workflow

1. Check status; state the question and planned task count/model/judge choice.
2. Use offline replay/rescoring or mocked tests whenever they answer the question.
3. Run one development-task smoke check before a bounded batch. Resume existing results.
4. Stop when the question is answered; avoid repeated full sweeps and unnecessary judging.
5. Report launch spend, global spend, unresolved reserves and available funds from status.

Tests use isolated temporary ledgers and mocked responses; they never spend real API funds.
