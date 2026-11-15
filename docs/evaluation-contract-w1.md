# Repository-held-out evaluation contract (#4)

`evaluation/contract-v1` is a separate 30-task release. It does not replace or alter
M3's frozen 24 evaluation tasks, three development tasks, snapshots, judge or prompts.
The release manifest pins commits, source/license provenance, content hashes,
repository splits and task-file hashes. Its fingerprint excludes mutable review
status; review evidence must identify that fingerprint and the reviewed code head.

Development has 15 explicitly reused Requests/Flask tasks. Holdout has 15 authored
investigation tickets over package-only pathspec/frontmatter snapshots. These
repositories are disjoint across splits. Both partitions include ambiguous cases;
holdout also includes questions unanswerable from the captured repository scope.
`required_steps` names actionable change/caller requirements separately from behavior
checklists. For ambiguous tasks those steps are conditional on the supplied reply;
without a reply they are ungraded, while the targeted clarification is reviewed
separately. `expected_decision` distinguishes answer, clarify and abstain before an
unsupported recommendation.

The new packages are smaller public libraries, not evidence of unfamiliarity to a
model or absence from pretraining. Half the tickets reuse M2, tickets are authored
rather than production incidents, repositories are few, and snapshots exclude
upstream tests/docs/dependency implementations. Report these limitations with results.
Pathspec source remains MPL-2.0; frontmatter source remains MIT. Full upstream
licenses and original file notices are retained. The surrounding project license
does not relicense these unmodified snapshot files.

## Load and validate without a model

From the installed editable source checkout:

```sh
python -c "from companion.evaluation_contract import load_contract; t,s=load_contract(); print(len(t), sorted(s))"
python -c "from companion.evaluation_contract import load_contract; t,s=load_contract('holdout', allow_holdout=True); print(len(t), sorted(s))"
python -m pytest -q tests/test_evaluation_contract.py
```

`load_contract` reuses `tasks.resolve_symbol`, `Snapshot` and `check_ref`; it validates
hashes, all task identities and repository separation before resolving source spans
for the selected partition. A snapshot or task change fails closed until a separately
reviewed release is frozen. It returns existing task dictionaries and Snapshot objects,
not a second runner. A future evaluator extension (#31) must pass only the ticket
and source to the existing agent; checklist/required-step/decision labels are grader
inputs. This PR does not add new live evaluation commands.

Holdout access is explicit. Gold records use JSONL, which the current local-repository
Snapshot capture does not index. Do not copy holdout facts into prompts, tool descriptions,
retrieval tests used to tune ranking, or development answer examples. Independent
source review is allowed before freeze; no source correctness review is human judge
agreement or measured model quality. Published gold is an access convention, not
cryptographic secrecy. No prompt/retriever changes were made while authoring this release.

## Freeze and reproduce

The old c2e9554 provenance scaffold and external baseline/manifest.json record the
historical a3e0a5c configuration; they are not fresh model evidence. Reuse the same
source/data provenance and prompt/settings capture through:

```sh
python scripts/freeze_baseline.py --out /tmp/companion-baseline-manifest.json
python scripts/reproduce_m2.py --out /tmp/companion-m2-rescore
```

Destinations must be new. The manifest captures commit/dirty state, source/data,
prompt/settings, installed dependencies, legacy task hashes and contract fingerprint
without environment values or credentials. Rescoring reuses archived answers and
judgments; it cannot reproduce the model's original stochastic response. Neither
command calls an API. Keep old outputs immutable and new outputs separate.

A fresh saved-task run and local-repository investigation still require the guarded
shared-budget protocol, recorded commands/configuration/traces and actual observed
results. No new live investigation is claimed by the dataset or mocked tests.

## Separate metrics

`evaluation/contract-v1/metric_contract.json` defines claim-level support,
required-step recommendation completeness, appropriate clarification precision/recall,
reviewed actionable success, latency, usage and cost, with denominators and unknowns.
It reuses deterministic citation metrics and existing runtime/pricing contracts;
valid/observed citations never imply semantic support. The original pass metric stays
`legacy_m2_pass`. Missing review labels remain ungraded, and metrics not applicable
to a task remain undefined rather than becoming a perfect score.

Independent source review and real reproduction evidence are release gates. The
frozen manifest records pending review at creation; later reviewed execution and
source evidence is linked in [issue-4-completion.md](issue-4-completion.md) rather
than rewriting that history. W4's 60-task/six-repository extension remains #15.

Observed offline validation after integration with `aec3756`: **280 tests passed**.
`baseline_manifest.json` captures clean source commit `18ac1bc`, including unchanged
M3 data hash and separate contract fingerprint. `offline_reproduction.json` records
an executed 216-attempt archival rescore and the preserved R05 saved answer hash;
legacy passes were 59/72 agent, 31/72 retrieval and 3/72 closed-book. These are
recomputed historical results, not 216 new runs. No provider calls were made by
this implementation work. Subsequent independent source review and actual live
execution are recorded separately in [issue-4-completion.md](issue-4-completion.md).
