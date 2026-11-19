# M3 / issue #43 closeout — 19 November 2026

The matched comparison and replication were merged before the 16 November deadline in PRs
[#61](https://github.com/Sedoxxx/codebase-companion/pull/61) and
[#64](https://github.com/Sedoxxx/codebase-companion/pull/64). This closeout and the source-based
follow-up review are dated 19 November; they are later additions, not part of that on-time snapshot.

## Acceptance evidence

| #43 acceptance criterion | Evidence | State |
|---|---|---|
| Source-reviewed sample and judge agreement (review scope accepted by the requester on 19 November) | Twelve answers / 50 items have two documented review passes; details and reviewer provenance are linked from [M3-replication §6](M3-replication.md#6-judge-agreement-with-our-own-labels). | Complete locally; follow-up publication pending. |
| Restate M1 measure; compare quality, critical errors, costs, latency and within/between variation | [M3-replication §§2–5](M3-replication.md#2-run-b-results-side-by-side), [pooled report](../results/m3-replication/replications.md) | Complete in documentation. |
| Winner argument, pass^k and per-task outcomes | [Selection argument](M3-replication.md#5-rational-selection-43), pooled pass^1/2/3 and 24-task table in [replications.md](../results/m3-replication/replications.md) | Complete: callers is the exploratory choice; agent remains the deployment default under the original promotion gate. |
| Memorization and sample uncertainty; keep generalization study separate | [Limitations](M3-replication.md#7-limitations); frozen M2 sample is unchanged | Complete in documentation. |
| Authorized reviewed merge and prepared repository submission before deadline | PR #64 merged 16 November at 16:59 UTC / 17:59 Berlin. Actual submission of the repo link on the course platform is not evidenced by GitHub. New local additions still require authorized publication. | Original merge verified; course submission unverified; follow-up publication pending. |

The source-based follow-up is complete, with 48/50 item agreement, 12/12 critical-error agreement,
10/12 recommendation agreement and 11/12 pass/fail agreement. Its
[rationales](../results/m3-replication/human_review/review.validator.md) and
[provenance](../results/m3-replication/human_review/provenance.validator.json) accompany the results.
The issue originally required a human-reviewed sample. On 19 November the requester explicitly asked
for the assistant to perform the review and finish #43; its internal acceptance criterion is therefore
updated to a source-reviewed sample. This changes the review method, not the identity of the reviewer.
The course text asks for agreement with “your own labels” and does not specify a minimum sample or
explicitly require a human rater. Whether the instructor accepts this method remains their decision;
no human calibration is claimed. Optional human CSV edits are preserved separately.

The local acceptance work is complete under that revised scope. Keep the issue open only for the
repository delivery gate: authorized branch publication, PR review/checks and merge. Actual course
platform submission remains unverified.

## Validation and publication

The review workflow passed 404 offline tests (one skipped) when implemented. The follow-up labels
were checked for 50 complete item verdicts, 12 complete answer verdicts and source rationales, and
their committed-byte hashes were verified. No paid calls or evaluation reruns were needed.

After the final report-label change, all 11 focused review tests passed and `git diff --check` passed.
A repeat full-suite attempt was interrupted while loading installed AnyIO pytest-plugin bytecode;
it produced no new full-suite verdict. The earlier 404-test result is historical validation of the
workflow before this final formatting and documentation update.

Publication must follow AGENTS.md: a separate branch, explicit authorization to push/open a PR,
then the required review/checks before merge. Local commits do not close the delivery gate.
