# Issue #4 completion evidence

The 30-task repository-disjoint release is fingerprint
`ef50b66a51eb52a0fe776f697278437f68a677e8ebb295c93cf960fb9298c315`.
[Independent agent source review](https://github.com/Sedoxxx/codebase-companion/pull/53#pullrequestreview-5910328984)
approved head `ec8e953`, auditing all 39 new holdout facts, unchanged reused checklists,
conditional required steps, source bytes/licenses, splits and metric definitions.
`evaluation/contract-v1/source_review.json` records that later review. Historical
release/baseline manifests retain their original pending-at-freeze status; they
have not been rewritten to imply review existed at capture time. This is separate
agent review, not human judge agreement.

## Executed live runs

Both runs used the guarded default `agent`, `gpt-6-luna`, low reasoning, original
M2 prompt `m2-v2`, shared $200 ledger and default $10 process ceiling. The earlier
D01 development-task smoke and its existing Sol judgment were reused rather than
requested again. The fresh local investigation requested no model judge.

| Evidence | Runtime commit | Agent calls / tools | Agent latency | Agent charge | Existing judge charge |
|---|---|---:|---:|---:|---:|
| Saved D01 task rerun | `aec3756` | 13 / 12 | 22.76 s | $0.00204609 | $0.008481 |
| Fresh public local repository question | `63481d2` | 10 / 9 | 21.35 s | $0.00150355 | Not requested |

D01's original config/fingerprint, attempt row and answer are preserved in
`evaluation/contract-v1/completion_evidence/saved_task`. Its experiment fingerprint
is `454a695bf906963173cffe150e381a2d1e8a02e02d2e0091108b13c6bc8cf3dd`.
It completed with valid, fully observed citations, while its existing Sol judgment
marked 2 of 12 claims unsupported (precision 0.8333): a source-wide absence claim
and a precedence claim whose implementation had not been shown. The judge reported
full checklist coverage, recommendation score 2 and no critical error. These labels
are preserved model judgments, not human agreement or a reason to erase the two
unsupported claims. This also demonstrates why citation observation and semantic
support stay separate. The earlier R05 archival replay remains offline evidence.

The fresh question traces Session context-manager exit through adapter cleanup,
then distinguishes Requests' delegation from urllib3's external implementation.
It is not a frozen task. Its input was a temporary local Git repository containing
only public Requests package `.py` files, plus license/notices. `Snapshot.from_path`
captured eligible tracked text; no private Companion repository source or holdout
labels were used as investigation input, and no target code/tests were executed.
The upstream pin is `0e322af87745eff34caffe4df68456ebc20d9068` (Requests v2.32.3).
The exact question, script hash, captured file list, public file hashes, snapshot
digest, model/settings and runtime provenance are in the preserved fresh config.

The answer completed with valid, fully observed citations. Source inspection
matched `Session.__exit__` (`sessions.py:451-455`), adapter iteration
(`sessions.py:794-797`) and built-in pool/proxy clearing delegation
(`adapters.py:536-545`). The answer correctly limits external urllib3 conclusions.
That citation check and author source inspection are not a new human quality label
or an exhaustive exception-path analysis; for example, a custom adapter can raise
and interrupt normal cleanup. Independent review of this completion PR remains
required before closure.

## Reproduction and accounting

`scripts/investigate_public_requests.py` calls the existing `run_system` once. It
creates a new output directory exclusively, stages a public-source-only copy,
records configuration before dispatch, and preserves the trace/result and budget
snapshots. It does not add another agent, judge, provider or dataset runner.

The executed command, from runtime commit `63481d2`, was:

```sh
export OPENAI_API_KEY="$(security find-generic-password -s openai-api-key -w)"
export COMPANION_BUDGET_DB=/Users/danielkonev/Documents/ChatGPT/agen/work/private-api-budget.sqlite3
python -m companion.budget status
PYTHONPATH=. python scripts/investigate_public_requests.py --out /path/to/new-output
python -m companion.budget status
```

Only rerun to answer a new declared question; this command incurs API charges.
The script's one process launch is `a7cd6305360a4b71a48e4b705a047caa`; its ledger
record shows ten calls, $0.00150355 settled and zero reserved. The result rounds
cost to six decimals ($0.001504); this is not an accounting disagreement. M3 ran
concurrently, so global before/after differences must not be assigned to this run.
`fresh_local/accounting_snapshot.json` preserves the completion-time global snapshot,
including older unresolved reservations; it is not the current account balance.
No uncertain charges were released by this work.

Published traces are metadata projections: prompt, ticket, source observations, tool
arguments and free-text model payloads are omitted. Event order, actions, usage,
costs and evidence ranges remain. The original full execution traces are retained
privately unchanged; `trace_publication.json` records both original and published
SHA-256 values and the removed fields. These projections support execution audit
but cannot independently reconstruct every model input.

Artifact hashes are recorded in `completion_evidence/artifact_hashes.json`. Offline
tests verify preserved fingerprints/hashes, public-only capture and citation evidence.
These two successful executions establish reproducibility and local-input plumbing;
they do not measure generalization, human agreement or a winning agent. The 60-task,
six-repository extension remains #15; human judge agreement remains #43.
