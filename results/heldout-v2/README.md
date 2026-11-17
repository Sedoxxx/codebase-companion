# Held-out investigation comparison v2

The frozen `agent` default is retained. The primary ranked-minus-agent difference is -2.86 percentage points (task-bootstrap 95% interval -14.29 to +8.57), on 35 adjudicated task pairs. Twenty-five pairs have an unknown outcome on at least one side. Missingness is not assumed random, so this interval describes the adjudicated subset and does not establish a whole-cohort improvement. Hybrid and navigation comparisons are exploratory. No holdout-based tuning or selection occurred.

## Executed sample

All 240 agent slots completed without runtime errors: 60 repository-held-out tasks × four independent systems × one repetition. The release has six holdout repositories and 12 ambiguous/unanswerable tasks; development Requests/Flask repositories are disjoint. Code ran at `3589ac3d7976cbc6290a8448f3be9201f31bc938`, after independent code approval of the unchanged runtime at `8f00a22`. Source release fingerprint is `cac870d725e1dd1787f6e37ce8ca6f7a724096a4a6a3213edf84c292eaabeeba`.

Four development smoke agents and their contract judgments preceded holdout. Each holdout answer received one contract-grade attempt. One declared repair pass retried only the 28 invalid grades with identical answers, rubric and settings; valid grades, valid unknowns and agents were never rerun. All 268 holdout grade attempts remain in the bundle. Latest grades pass validation for 226 slots; 14 remain invalid. Another 62 valid judgments leave actionable success unknown. These 76 unknown outcomes are neither passes nor failures. Labels are model judgments; human agreement has not been measured.

| System | Judged correct | Judged incorrect | Unknown | Total | Mean recorded latency (s) | Coarse retrieval recall |
|---|---:|---:|---:|---:|---:|---:|
| agent | 21 | 23 | 16 | 60 | 20.65 | 0.992 |
| agent_ranked | 18 | 23 | 19 | 60 | 19.87 | 0.947 |
| agent_hybrid | 26 | 18 | 16 | 60 | 27.54 | 0.992 |
| agent_navigation | 14 | 21 | 25 | 60 | 20.74 | 0.986 |

Retrieval recall measures any observed overlap with a gold checklist span. It does not prove retrieval of the relevant fact or semantic support. Citation validity, fully observed citation ranges, claim support, recommendation completeness and targeted clarification are separate metrics. Semantic precision conditions on adjudicated claims, with unknown claims excluded; per-judgment claim coverage is retained. Recorded agent latency includes the agent loop and local embedding work; local index construction is separate.

| System | Targeted clarification precision | Targeted clarification recall | Required clarification tasks |
|---|---:|---:|---:|
| agent | 0.667 | 0.333 | 6 |
| agent_ranked | undefined | 0.000 | 6 |
| agent_hybrid | 1.000 | 0.167 | 6 |
| agent_navigation | 0.667 | 0.333 | 6 |

Full metric coverage, model-judged critical errors, per-task outcomes, cost-per-correct definitions and paired intervals are in [contract-summary.json](contract-summary.json). Every system has unknown actionable outcomes, so full-cohort cost per correct investigation is undefined. Hybrid/navigation additionally retain uncertain agent charges. Known subtotals and denominators remain visible; incomplete measurements are never replaced with zero.

## Accounting snapshot

The one shared `issue15-heldout-v2` launch covers smoke, holdout, all agent API retries, contract judges and the single grade repair pass. The declared $10 study/default process ceiling was unchanged.

| Scope | Settled USD | Reserved USD | Available USD |
|---|---:|---:|---:|
| Study, 2023 requests | 3.177116225 | 0.796716000 | — |
| Shared $200 ledger at completion | 7.556132570 | 7.170444000 | 185.273423430 |

Three new uncertain Luna requests retain their full $0.265572 reservation each; older unresolved reservations remain untouched. No uncertain charge was reconciled without billing evidence. These are completion-time local ledger snapshots, not a current provider invoice or account balance. Local CPU/electricity cost was not measured. [accounting-snapshots.json](accounting-snapshots.json) records all stage boundaries. Rates were checked against [official pricing](https://developers.openai.com/api/docs/pricing) and the Luna/Sol model pages on 17 November 2026; the supported guard pricing did not change.

## Provenance and offline reproduction

The committed [preregistration](../heldout-v2-preregistration.json) was sealed before any paid call. Its `not_started` field describes the time of preregistration; current execution evidence is separate. The original selection/settings, 30-task v1 release and M3 artifacts are preserved. All new source facts, scope labels, pinned commits/licenses and source bytes received independent agent review, recorded in [source_review.json](../../evaluation/contract-v2/source_review.json).

From the reviewed checkout with the optional evaluation dependencies installed, this command was executed offline and reproduced the published report identically:

```sh
python -m companion.contract_report results/heldout-v2 --release-dir evaluation/contract-v2
```

[offline-verification.json](offline-verification.json) records the canonical report hash, unchanged runtime, publication hashes and eight verified source-bound local indexes. [runtime-packages.json](runtime-packages.json) and [index-build.json](index-build.json) record versions/setup. The 948 chunks include reused development indexes; summed measured index operations took 82.65 seconds, excluding model initialization and earlier construction of reused indexes. This is a setup observation on this machine, not a startup benchmark. The embedding model/revision, truncation and chunks match the protocol.

Published traces are metadata projections. They exclude source-bearing prompts, tool observations/arguments, free-text model payloads and private SDK data. Original/published SHA-256 mappings are in [publication.json](publication.json). Complete private originals are retained unchanged in a local archive with SHA-256 `e0319125ece9a2d648b662747f6ce3b35a203482819d40ce9f154c157541c40e`. Projections cannot reconstruct every model input or clarification transcript. Scripts marked `as-executed` preserve original local paths; the offline report command above is the verified portable entrypoint.

The contract report reads the separate contract judgments directly. Import of schema-3/contract-label artifacts into the delivery dashboard remains an integration task for #34; no warehouse/dashboard ingestion of these results is claimed.

## Limits

These are authored public-library tickets, with 15 reused v1 holdout tasks and 45 new tasks. Training-set overlap is unknown, and repository separation cannot establish model unfamiliarity. Six repositories and one repetition limit generalization and repeated-run reliability. Grade rejection and valid uncertainty are substantial measurement limitations. No human agreement, developer pilot improvement or measured winning configuration is claimed. The conservative development-selected agent remains the default.
