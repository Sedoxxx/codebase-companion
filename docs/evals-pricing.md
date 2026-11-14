# Offline evaluation pricing (#28)

`companion.evals.pricing` independently recomputes text/custom-tool costs from normalized warehouse usage. It does not make API requests or alter the guarded runtime ledger. Money is `Decimal`; each call is rounded up to nano-USD, matching `companion.budget.usage_cost`.

`companion/evals/pricing.yaml` is JSON-formatted YAML 1.2, so the core package needs no YAML dependency. It records USD standard global 30-minute cache rates verified on **2026-10-27**, their source, the corresponding guarded-runtime price version, token bounds, and long-context multipliers. Its historical effective start date is unknown and stored as null. It is not a claim about current prices. `load_pricing` hashes the canonical sorted, compact UTF-8 JSON content; the hash changes with any metadata or rate change. Select a snapshot justified for the run; do not apply the historical table to another period without evidence.

```python
from companion.evals.pricing import load_pricing, price_call, recompute_warehouse

table, price_hash = load_pricing()
result = price_call('gpt-6-luna', 'openai', {
    'input_total': 1000, 'cached_input': 200, 'cache_write': 300,
    'output_total': 100, 'reasoning_output': 30,
}, table, price_hash, reported_cost='0.00014')
# With an existing writable DuckDB connection after evals.migrations.migrate:
# counts = recompute_warehouse(connection, table, {('agent', call_id): '0.00014'})
```

`price_call` returns the table hash, recomputed USD, optional recomputed-minus-reported difference, and an unknown reason. Cached reads and cache writes are disjoint input subsets; reasoning tokens are included in output. Missing fields, unknown provider/model, inconsistent subset counts, and synthetic/real mismatch leave cost null. Observed cache writes use the documented 1.25 input multiplier; long-context rates apply above 272,000 input tokens. A reported amount is comparison evidence, never a substitute for missing usage. Inputs to `reported_costs` must be independently observed numeric costs keyed by `(role, call_id)`; absence stays null. Do not use a reservation as a settled charge.

`recompute_warehouse` reads normalized `model_call` / `judge_call`, their attempts and experiment metadata. An experiment provider describes the agent, not necessarily the judge: judge provider stays unknown unless separately supplied in the `providers` mapping as `(role, call_id): provider` with independent provenance. Explicit providers conflicting with experiment provenance are rejected. Synthetic flags on a call and its experiment must agree; missing or inconsistent flags remain unpriced. It transactionally stores immutable versioned rows in a separate `eval_price_reconciliation` table, including differences from explicitly supplied reported amounts. Repeating the same calculation is idempotent; conflicting input under the same call and price hash rolls back. Source `model_call` and `judge_call` rows remain untouched, so native re-ingestion remains idempotent. The table retains hashed usage identity, not raw source text; unsalted hashes can still be guessed and are not encryption.

`summarize_calls` takes one recomputed row for every executed attempt call and one final success label per investigation. Include failed retries in the selected cohort, and pass completeness separately for agent and judge. It reports priced-call counts and `observed_call_pricing_coverage` over the calls actually supplied, known settled totals, failed-attempt costs, unique success count and cost per success. Zero successes, ungraded outcomes, unpriced calls or incomplete collection make affected totals/ratios undefined rather than zero. Agent and judge amounts remain separate, and a combined value is available only when both roles are complete. For example, native M2 artifacts commonly omit judge usage and provider provenance: those costs must remain unknown, even if a legacy reported judge cost exists. No call-count absence establishes that no charge occurred.

`reconcile_attribution` accepts explicitly supplied nonoverlapping `Decimal` buckets for model, prompt and estimated tools. It labels tool attribution as estimated and retains any unassigned residual; missing values produce an unknown residual and allocations above the total are rejected. Aggregate cached tokens alone cannot prove per-tool cost.

The included synthetic fixture prices in `companion.evals.fixtures` are fictitious. Synthetic and real price tables cannot price each other's records. Offline checks do not verify provider billing, change the $200 shared allocation, release reservations or validate live agent quality. The runtime ledger and provider billing remain authoritative for actual spending.

## Native telemetry and completeness

The native adapter retains only fixed `budget_settled` / `budget_uncertain` actions, hashed reservation references, bounded metadata values and observed cost/price-version fields. It never retains raw reservation identifiers. Reimport of an unchanged artifact safely enriches earlier adapter metadata; conflicting artifact bytes remain rejected. `recompute_warehouse` stores each controller request in `eval_request_accounting`, with unknown charges for unsettled reservations and a model-call link only when the step/sequence match is unambiguous. A settlement and its linked model call describe the same request: never sum both. Request rows are trace events, not a unique ledger: repeated hashed reservation references must not be counted twice. Reservations are amounts held at attempt time, not charges; consult the shared ledger for current state.

Older traces may lack budget controller records; model calls then remain the only observed calls. Native judgment artifacts also omit billable judge usage and request-level events. Consequently the importer alone cannot prove that normalized calls cover all provider requests. `observed_call_pricing_coverage` only measures the rows supplied. Keep a role's `complete` flag false unless independent evidence establishes completeness, and include each unresolved or unmatched retry as a separate unknown-cost call. A `model_call`'s recorded trace cost is compared automatically when present; externally supplied reported values require independent call linkage. The shared runtime ledger tracks unresolved reservations, but its records alone do not establish per-investigation or agent/judge attribution.
