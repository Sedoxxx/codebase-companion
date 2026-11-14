# Evaluation schema and native ingestion (#26–#27)

This optional offline package defines the first agent-evals milestone from #25.
It consumes existing native event vocabulary and #22's merged privacy policy.
It imports native experiment artifacts into a metadata-only warehouse. It does
not run agents, calculate prices, judge answers, or validate live-agent quality;
those remain separate issues.
The runtime agent and its default trace retention behavior are unchanged.

## Install and reproduce

```sh
python -m pip install '.[evals]'
python -m pytest -q tests/test_evals_schema.py
python -m companion.evals.fixtures /tmp/companion-synthetic-v1
```

The destination must not exist. Default generation writes 5,000 deterministic
attempts (seed 26), three configurations and two fictitious models with explicitly
fictitious prices in `manifest.json`. Every generated record is synthetic.
Files request mode 0600, and no credentials or hosted requests are needed.
The generator intentionally includes one duplicate event, partial evidence ranges,
unknown usage, retries, missing finals, ambiguous and unanswerable tickets, six-call
read loops, and malformed/unsupported native-event lines. Retries preserve the
parent's task, configuration and independent repetition ID. They are not extra
independent repeats. A synthetic regression affects config-2 on task indices divisible
by five: recommendation completeness falls from 1 to 0; semantic claim support
stays at 0.8 as a null control. These planted labels are not human judgments.
Output order and bytes are reproducible for the same seed, count and package.

## Typed contracts and DDL

`companion.evals.schema` uses Pydantic v2 with forbidden extra fields, strict
input types and finite numbers. Nullable means unknown, not zero. In particular,
missing usage/TTFT/timing, unjudged task success and uncomputed prices stay null.
Cached input and reasoning output are subsets of their respective totals; no
billing calculation is implemented. Complete usage requires input/output totals.
Evidence rejects inverted ranges and contradictory fully-observed/truncated flags.
Costs use decimal strings to avoid an implied floating-point monetary contract.

Tables are `experiment`, `attempt`, `model_call`, `tool_call`, `evidence`, `outcome`,
`judge_call`, `ingestion_reject` and `native_event`. Experiment records preserve
code/source/prompt/config/task/snapshot fingerprints, split, model/provider,
system, pricing/rubric versions and seed. Attempt records distinguish retries
from independent repetitions. Judge calls have their own usage and link to an
outcome. Tool calls and evidence carry provenance and nullable legacy observations.
Recommendation completeness, semantic support, citation observation, clarification,
and legacy success remain separate outcome fields.

Inspect the exact DuckDB DDL without creating a database:

```sh
python -c 'from companion.evals.migrations import DDL_V1; print(DDL_V1)'
```

`migrate(connection)` bootstraps or upgrades tables and version/checksum records in
a single DuckDB transaction. Reapplying migrations is a no-op. An unknown version,
changed checksum or pre-existing conflicting table aborts without partial creation.
Models provide application-level validation; SQL columns provide storage types
and primary keys, not the whole model contract. Structured fields use JSON.
No import of DuckDB occurs in the agent runtime. The optional extra is installed
in the Python 3.12 CI job; the agent retains its Python 3.11/3.12/3.14 CI matrix.

Version 2 adds `evidence_origin` and `trace_artifact`; version 3 adds
`experiment_config`, `judgment_attempt` and `latest_judgment`. Existing migration checksums remain
unchanged. Future changes must add ordered migrations rather than edit a deployed
definition or clear its checksum. Legacy native traces have
no pipeline schema version and are handled by the v1 adapter; a native explicit
version other than 1 is rejected. Existing experiment `config.json` schema v2 is
a different contract and is not a native event or a pipeline database version.
The ingestion functions below enforce idempotency, referential reconciliation
and source conflict detection; schema creation alone does not import artifacts.

## Privacy and adapter boundary

`adapt_native` and `adapt_line` return typed records. Native `run_id` is a fallback
attempt identity; a caller-supplied attempt ID (for example the evaluator's trace
filename ID) wins, then explicit `attempt_id`. Retry IDs and experiment fingerprints
are retained when supplied; never infer them from timestamps. Event IDs are
SHA-256 of canonical redacted `[attempt_id, seq]`. Duplicate IDs are deliberate
identities, not proof of equal content: ingestion detects conflicting payloads.
Parent model/tool links, TTFT and duration absent from native events remain unknown
with reasons; the adapter does not guess them from adjacency or elapsed run time.
Native usage values and hashed unknown provider-field names are kept separately without
inventing normalized billable usage or recomputed cost.

The adapter sanitizes through `companion.privacy.DEFAULT_POLICY` **before**
validation/serialization. Its default output is metadata-only: tickets, source,
answers, arguments, explanations, nested unknown values and evidence paths are
not retained. Numeric range/truncation provenance and redacted path hashes remain.
Unknown legacy field names are represented by unsalted hashes; their values are absent by default. Low-entropy names can still be guessed.
Explicit trusted local `retain_text=True` preserves a redacted copy including
unknown legacy values. This opt-in is not permission to publish private source.
Typed record constructors validate structure; they are not themselves a privacy
boundary. Persist imported native text only through the adapter.

Canonical argument hashes are SHA-256 over UTF-8 JSON with sorted keys, compact
separators and no NaN, after recursive redaction. Key order does not affect identity.
Different secrets intentionally collapse to the same redacted identity; hashes
must not be used to prove original argument equality. No salt is used: low-entropy
metadata can be guessed. This is a deduplication aid, not encryption.

`adapt_line` rejects contain only a fixed reason enum, source-line SHA-256 and
line number (plus schema/synthetic markers). They never contain the raw line or
validation exception, even on malformed JSON, secret canaries or future versions.
The raw source hash supports auditing, not secret recovery protection. Callers
must not log the original line or caught exception elsewhere. Secret detection
inherits #22's documented heuristic limits; metadata mode minimizes retained text
but cannot promise that arbitrary identifiers contain no sensitive information.
No retrospective redaction of historical artifacts is claimed.

## Observed validation (2026-10-27)

On Python 3.12, the full offline repository suite passed **91 tests**, including
15 evaluation contract cases. The default generator was actually run: 5,000
attempts, 5,000 outcomes, three experiments and 33,574 event rows (including one
duplicate), plus three malformed native lines. A built wheel was installed into
a temporary target and imported from outside the checkout: existing task/snapshot
resources and evaluation schema/DuckDB bootstrap worked. `git diff --check` passed.
No provider requests were made. This records local execution; remote CI is
reported separately in the PR.

## Native artifact ingestion (#27)

`companion.evals.ingest.ingest_trace(connection, path)` imports a trace through the
existing metadata-only adapter in a DuckDB transaction. `ingest_experiment` in
`companion.evals.import_experiment` imports config, runs and judgment metadata,
preserves retries and exposes `latest_attempt`; legacy attempt identity includes the relative
trace path so different systems can use the same basename. A manifest and its trace
batches commit as one transaction; interrupted imports can be resumed. Use one
writer connection per warehouse; DuckDB rejects competing process writers. Calls return counts for duplicates, conflicts,
invalid rows, missing traces, orphan tool results and missing finals. File paths
outside the experiment are refused. `export_events_parquet(connection, path)` exports
the metadata-only event table and refuses to overwrite an existing destination.

Missing event fields remain unknown. Invalid manifest rows and orphan tool results are persisted as deduplicated
rejects with only a hash of artifact identity and source-line hash, line number
and fixed reason; no raw path, row or exception is stored. Artifact identity uses
the resolved local path, so moving an artifact creates a new reject identity.
Hashes of low-entropy content and predictable paths may still be guessed. Native
events are retained in the warehouse; model-call usage, tool calls and
observed evidence ranges are also normalized when their recorded values are valid.
Tool parentage, evidence path and unrecorded timings stay null; no adjacency is
inferred. `evidence_origin` links each normalized range to its source event and
nullable hashed path, distinguishing equal ranges in different files without
storing their paths. Invalid normalized records leave the native event intact and produce a safe
reject. Recorded run-start system, task ID and fingerprint are checked against the
manifest when present. Mismatched traces are not imported or judged; missing identity
fields remain unverified. Allowed operational settings, systems and task IDs are stored in
`experiment_config`; arbitrary extra settings are omitted. Judgment attempts retain observed numeric rubric scores,
critical-error flags and hashed checklist IDs, excluding answer text and notes.
All recorded attempts remain visible; `latest_judgment` exposes failure or invalid
status rather than silently reusing a previous grade. Judgment line position is
part of identity because the native format has no unique judge-call ID. Reported
judge costs are provider-reported values, not recomputed charges.

Versioned config fingerprints are recomputed before ingestion. Legacy configs
without fingerprints remain unverified. `trace_artifact` records each accepted
trace and manifest prefix length and SHA-256; reimports fail if that prefix changes or disappears. A trace
may be extended only without changing already accepted lines; a newly appended
run-start that conflicts with the manifest aborts the entire transaction. Warehouses with
previously ingested but untracked traces cannot establish their provenance and
require a new warehouse. Raw judgment text is intentionally omitted; missing
usage and legacy identity fields remain unknown. Imported artifacts are not new
live evaluation evidence.

Validation after integration with M3 main: **204 offline tests passed** on Python
3.12. These tests use temporary warehouses and mocked providers; no API calls were
made. Native judge artifacts do not contain complete usage, so judgment metadata
does not invent normalized billable judge-call records.
