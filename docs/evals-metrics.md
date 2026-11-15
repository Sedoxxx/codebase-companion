# Quality and trace diagnostics (#29)

`companion.evals.metrics` implements the separate #4 contract under metric version
`contract-v1.diagnostics-v1`. It makes no agent/judge/provider calls and does not
change M3's evaluator, judge, task data, prompts or archival metrics.

`quality_metrics(task, result, events, snapshot, review=..., legacy_judgment=...)`
reuses `companion.metrics.compute_metrics` and citation checks for the original
deterministic dimensions. `fully_observed_citations` names the existing interval-union
observation rate explicitly. A valid reference can be partially observed or support
an incorrect claim. Neither citation dimension supplies a semantic label.

`review_metrics` accepts explicit `human`, `llm_judge` or `synthetic` provenance:
`claim_support` is a list of supported/unsupported/unknown labels; `required_steps`
is one present/missing/unknown label per task step. Semantic precision excludes
unknown claims from its denominator and reports unknowns/coverage separately.
Recommendation completeness stays undefined when steps are unreviewed, not applicable,
or conditional clarification has no known reply. For ambiguous tasks, set the
explicit nullable `clarification_reply_available` review field rather than inferring
that a scripted reply resolved the requirement. Decision, targeted-question,
critical-error and actionable-success labels are independently nullable booleans.
Positive success contradicting incomplete/negative review evidence is rejected.
No absent judge result becomes a zero score or a passing answer.

The old judge's coverage, claim counts/precision and 0–2 recommendation score stay
in `legacy_judge`; they are not converted into step-level contract labels. The
unchanged `report.passed` supplies `legacy_m2_pass` only when its required judgment
fields are known. A failed judge remains ungraded. `clarification_summary` reports
reviewed precision/recall with denominators, unscored cases and unexpected questions;
an incomplete collection cannot establish absence of questions or a full precision.

## Metadata-only warehouse path

`warehouse_metrics(connection, attempt_id, task=..., review=...)` consumes existing
native-event/Outcome records and the explicit `latest_judgment` view. A latest failed
or invalid judgment does not reuse an older grade. Typed stored outcomes retain
their provenance and synthetic flag; they are not silently relabeled as a human
contract review. Metadata-only source storage cannot recompute answer citations,
so citation values stay unknown unless recorded in an outcome, and
`citations_recomputed=False` remains explicit. Both raw and warehouse paths call
the same review/diagnostic/failure functions; no dashboard-local metric is needed.

## Diagnostics and estimates

`trace_diagnostics` accepts one attempt's raw or adapted events. Exact duplicate
identities are deduplicated; conflicting identities and mixed attempts are refused.
Structural completeness requires contiguous sequence numbers and start/final/end
records. Counts describe observed events, not missing history.

Repeated canonical-redacted argument hashes (or explicit runtime repeat flags),
previously declared source-range coverage on the same hashed path, repeated tool
errors, and periodic sequences of 1–6 calls are candidates. Sequence windows need
at least six actions and two repetitions. Redaction can collapse distinct original
arguments, and declared legacy ranges may be truncated: no candidate proves waste,
full observation, or a runtime failure. `repeat_reviews` labels candidate call IDs
justified/unjustified/unknown. Justified calls remain visible and are excluded from
candidate cost estimates. Optional `estimated_tool_costs` use the existing Decimal
attribution validator, never reservations or inferred model costs. Candidate spend
is explicitly estimated over repeated tool calls only; missing allocations or
incomplete traces leave it unknown. Model/prompt/context residuals stay unassigned.

Per-model-call input tokens are recorded separately from observed cumulative input;
neither is unique source-context size. Complete billed input additionally requires
an independently supplied `requests_complete=True`, a complete trace, known usage
and no observed retry/uncertain-usage records. This assertion is not established by
importing a file. Source-chunk repeated-context tokens remain unknown without
message/chunk lifecycle instrumentation. Fixed overflow/compaction/reuse/memory
markers are retained when actually recorded. No marker does not mean zero events;
zero compactions require complete declared context instrumentation.

Timing uses explicit start/end or duration metadata; native model-call/tool-result
timestamps end their recorded durations, while tool-call timestamps begin them.
Controller user/idle intervals require explicit timing. No tool/user duration is
inferred from adjacent events. Intervals are clipped to known run bounds and the
clipped count is reported. Busy time is the union of model/tool/user intervals,
with model/tool overlap separate. Only explicitly observed idle intervals count
as idle; uncovered wall time is unknown, not idle. Missing timings stay null.

Failure precedence is API error, timeout, budget exhaustion, loop stop, tool error,
invalid citation, unsupported claim, incomplete recommendation, clarification
failure, unresolved, unknown. Provenance and secondary labels remain visible.
Recovered tool/API events and successful forced finishes are not terminal failures;
periodic candidates alone do not produce a loop failure. Legacy model judgments
are labeled as such; conflicting positive review is flagged, not used to hide
observed negative evidence. A complete trace without review remains ungraded.
The primary diagnostic label is not itself an actionable-success decision.

The adapter preserves only fixed diagnostic enums, booleans, numeric timings and
counts, never action text, memory claims or reasons. Reingesting unchanged tracked
bytes can add previously omitted diagnostic/accounting fields; existing values
cannot be overwritten. The existing schema/migration checksums remain unchanged.
Offline tests cover partial citations, valid-but-unsupported claims, missing next
steps, justified rereads, loops, retry/context unknowns, overlap timing, incomplete
traces and failed-latest-judge behavior. Synthetic fixtures establish mechanics,
not live quality or provider billing.
