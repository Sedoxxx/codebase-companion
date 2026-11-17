# Local evaluation dashboard

Install `pip install '.[dashboard]'`, then ingest native artifacts into a DuckDB warehouse with the existing ingestion commands. Serve it with:

```sh
python -m companion.evals.dashboard --root /absolute/local/evaluation-data
```

Open http://127.0.0.1:8501 and select `evaluation.duckdb` (or another `.duckdb` file within that root). The wrapper always binds `127.0.0.1`, disables usage telemetry, and has no provider calls or credentials. It supports the agent's Python 3.11+ range through a separate optional extra. Never expose the server through a public proxy.

The six pages are overview, spend, quality-cost, metadata diagnostics/trace, comparisons, and privacy/data completeness. Every page receives the same filtered cohort: real/synthetic, UTC start date, commit, configuration, system, model, repository, split, category, rubric, and pricing version. Empty dimension selection means all values. Real attempts are selected initially when present; synthetic-only warehouses are clearly labeled. Repository and category are currently unknown because the warehouse schema does not retain these task dimensions. Unknown values remain selectable; no ticket/ID heuristic invents them.

There is no persistent UI data cache. Each rerun reads one read-only DuckDB transaction; a content revision includes database and WAL bytes, so same-size updates invalidate the displayed revision. Concurrent writer locks can temporarily make the warehouse unavailable; the UI reports that state and a rerun retries. The dashboard neither migrates nor recomputes accounting tables. For large warehouses, full revision hashing and loading are intentionally conservative and may be slow.

`cohort_summary` is the shared page summary: attempt count includes retries; the success fraction divides known boolean `task_success` labels by scored attempts, never by unknown labels. This exploratory attempt-weighted view is not the task-weighted comparison. Latest failed judgments suppress stale grades through `stored_judgment_outcome`. Comparisons reuse `outcome_rows` and `paired_comparison` with task-cluster bootstrap (10,000 resamples), independent first attempts, missing-pair exclusion, source/provenance isolation and explicit exploratory status. Fewer than five tasks or no grades triggers an insufficient-data alert. Repeated holdout exploration is not a configuration promotion procedure.

Spend reuses `price_call` and `summarize_calls` with versioned local prices. Completed observed-call subtotals are recomputed, not read from trace-reported dollar fields. Request completeness is not certified by the current telemetry: complete totals, failed-attempt totals and cost per success stay unknown. The quality-cost plot labels its x-axis as an incomplete known agent-call subtotal, so it is not a frontier. It uses stable SHA-derived configuration colors. The authoritative shared budget ledger remains the source for current reservations and balance.

Diagnostics reuse `trace_diagnostics`; repeated calls are candidates, not proof of waste. The timeline renders only event type, sequence and observed timestamp; no raw answers, prompts, source, arguments, retained payloads or rejection text enter UI frames. Missing timing and safety telemetry stay unknown. Metadata labels are sanitized and escaped. Paths must resolve to existing `.duckdb` files within the configured root, including symlink checks. SQL is fixed with parameterized attempt IDs; no SQL or target-repository execution is accepted from UI text.

Validation is offline. Synthetic fixtures verify UI plumbing and metric/filter consistency; they do not establish live-agent quality or human agreement.

Observed checks for this change: full suite with optional dashboard dependencies, 342 passed; final focused dashboard suite, six passed, including all six pages and configuration-filter switching through Streamlit AppTest and payload exclusion. The actual launcher bound `127.0.0.1:8533`; `GET /_stcore/health` returned `ok`, then the server stopped cleanly. These are UI and offline fixture checks, not a new live evaluation.

Comparisons can select configurations or native systems. Native system comparisons
require one experiment (use the Experiment filter) and reuse the shared adapter
that separates the system from its independent-repeat identity. Configuration
comparisons require one experiment and one system per configuration; separate
replications sharing a configuration hash are never silently pooled. Judge pricing
uses its own model identity; missing judge provider provenance stays unknown.
