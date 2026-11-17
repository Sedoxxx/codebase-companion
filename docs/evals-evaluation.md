# Evaluation execution modes

The existing `companion.evaluate.evaluate` evaluator owns the frozen task, attempt,
retry and experiment-fingerprint contracts. It now runs each agent and each judge
inside the existing supervised spawn worker. No target repository code or tests
are executed. This infrastructure change has only offline fixture validation;
it does not supply new live quality measurements.

## Offline operations

`python -m companion replay --source results/my-run --out results/my-replay`
copies saved attempts/traces/judgments and rebuilds their report. It creates an
`offline-replay` provenance sidecar and makes zero model calls. It does not claim a
new run or new outcome. `rescore --source ... --out ...` recomputes deterministic
metrics into a new directory, preserving original traces, failed rows and judges.
Both commands require a fresh destination outside their source. Existing metadata
warehouse ingestion remains a separate offline `companion.evals.ingest` API;
see [the schema and ingestion guide](evals-schema.md). None of these operations needs an API key.

## Live execution

The CLI requires `eval --live`. Declare the question, selected task IDs, model,
judge choice and spend cap before dispatch. Follow [BUDGET.md](BUDGET.md), including
ledger status before and after work. Existing commands must add the new `--live`
flag; calling the Python `evaluate(...)` function is itself an explicit live entry.

```sh
# One declared development task, agent only (paid):
python -m companion eval --live --tasks dev --only D01 --systems agent --workers 1 --no-judge --out results/dev-smoke
# Resume only missing judgments, without rerunning successful agents (paid):
python -m companion eval --live --mode judge --tasks dev --only D01 --systems agent --workers 1 --out results/dev-smoke
```

Identical settings/source/task fingerprints are required on resume. Judge-only
mode still requires the original selection/settings. Every judge attempt gets its
own trace and refers to its agent attempt ID. Missing/failed judgments remain
ungraded. In-flight or interrupted requests retain ledger reservations, including
when termination prevents final usage from reaching the parent trace. The ledger
is authoritative; attempt diagnostics are never a current balance.

One coordinator launch ID is carried into every concurrent agent and judge child.
All use the existing absolute ledger and the same default $10 launch ceiling;
spawning workers cannot create independent $10 allocations. No pricing model or
accounting rate changes are introduced. Concurrency is bounded to 1–32 workers;
only that many jobs are submitted at once. Each child has the existing configured
wall/call/output/context limits. `--timeout` sets its supervisor deadline. A
programmatic cancellation event, or Ctrl-C while waiting, stops dispatching new
slots, preserves partial attempts and terminates/reaps children that ignore
cooperative cancellation. Unstarted slots remain eligible for resume. Retries keep
new unique attempt IDs and `retry_of`; successful recorded attempts are immutable.
Traces left by coordinator death before a row was appended are indexed as
`coordinator_interrupted`, with known costs retained, before a retry. Their final
outcome is conservatively unknown, even if their trace happens to contain a final.

Provider errors persist only safe kinds, not arbitrary exception/source text.
Sampling seeds do not make provider responses deterministic; `execution.jsonl`
records that limitation and the execution mode. Live mode describes dispatch
semantics, not proof that a particular mocked test used a provider.

## Repository-held-out release

`--tasks contract-dev` uses `load_contract` and its verified snapshots, keeping the
30-task/four-repository release separate from frozen M3. The fingerprint includes
task content, split, settings, verified snapshot revisions and source/data hashes.
`--tasks contract-holdout --allow-holdout` explicitly unlocks the frozen holdout;
lock the configuration through #32 before the one-shot #15 measurement. Never use
holdout labels to tune. Agent requests contain only ticket, source, ID and the
predeclared clarification reply; gold checklist/required-step labels enter the
separate judge child and parent deterministic metrics only. Offline rescoring uses
the source experiment's contract split and does not rerun agents or judges.

## Validation

Tests use spawned fixture workers and isolated temporary ledgers: shared ceiling
across concurrent agent/judge children, provider-budget failure, judge cancellation
and child cleanup, retry/skip behavior, coordinator-trace recovery, contract-source
routing without gold, denied holdout access, and offline replay without dispatch.
Existing supervisor tests cover hard hangs, deadlines, crashes and SDK backoff.
No paid requests were used for these checks. Process termination cannot guarantee
provider-side cancellation; uncertain billing must be reconciled with evidence.

Judge supervisors persist a metadata-only start record before spawning, including
the agent attempt, distinct judgment attempt, retry parent, experiment fingerprint
and launch ID. Successful responses stream sanitized budget events before grading
returns. On restart, unindexed judge traces become interrupted judgment rows before
any retry is scheduled. Settled charges remain attached to the original judgment;
missing measurements and in-flight reservations remain unknown and stay in the
shared ledger. Recovery never turns an interrupted grade into a successful label.
