# Development comparison and promotion

`python -m companion.optimization` adds a protocol around the existing evaluator,
contract review metrics and task-cluster paired bootstrap. It does not introduce a
second runner, provider, price table or automatic model selection. Install the
optional analytics dependencies with `pip install -e '.[evals]'`.

Supported independent systems are `agent`, `agent_ranked`, `agent_hybrid`,
`agent_hybrid_rerank`, `agent_memory` and `agent_escalate`. Their existing runtime
limits/settings remain in force; mechanisms are not stacked. Hybrid execution still
requires its pinned local model/index setup. Failure or missing dependencies remain
recorded failures, not evidence that hybrid retrieval was measured successfully.

## Preregister before dispatch

```sh
python -m companion.optimization plan results/my-development-study \
  --question 'Does ranked retrieval improve actionable success without raising cost?' \
  --primary agent_ranked --budget-usd 1
```

The immutable plan binds the verified development release, task IDs, repeats,
source/data hashes, runtime package versions and hybrid-index hashes, each system/settings configuration hash, the one primary
comparison, metric, 10,000 task-cluster resamples, minimum five tasks, and quality
and total-cost tolerances. Tolerances default to zero. All other comparisons are
exploratory and cannot promote a configuration. The metric is the contract's
`actionable_success`, not historical M2 pass. Source changes require a fresh
preregistration before new execution. If #15 adds reviewed contract grading before
any holdout call, regenerate the protocol against that integrated source, preserve
the original baseline-retention decision/provenance and unchanged selected system
and settings, and record that no holdout was exposed. This is never permission to
reselect after holdout. Account for any earlier development spend in the same
shared ledger/cap; a replacement protocol cannot replenish funds. Repository-relative release paths allow the
same frozen plan to be read from another checkout.

Paid execution is opt-in and follows [BUDGET.md](BUDGET.md): declare the question,
task count and cap; inspect the one shared ledger; start with a bounded smoke test
before expanding. The wrapper requires the exported process ceiling to be at or
below the plan's cap, which cannot exceed $10. Every resumed development and
holdout process uses the same study launch identity and ledger. Changing the output
folder cannot replenish that ceiling. The cap covers both phases, including judge
calls if they are present in imported native artifacts; the default runner does not
request unnecessary legacy LLM judgments.

```sh
export COMPANION_LAUNCH_BUDGET_USD=1
python -m companion.optimization run results/my-development-study --live
```

This is a potentially paid command. The example is a protocol, not an executed
experiment. The wrapper delegates to `companion.evaluate.evaluate`, with verified
contract-dev sources, bounded workers, explicit task selection and no gold in agent
requests. It records ledger status before and after execution, including failures.
Use the Python API to select a smaller declared task subset/repeat count and pass
a cancellation event. The wrapper does not authorize a full sweep on its own.

## Compare, then lock

Supply independent contract review labels keyed by native `attempt_id`. The review
schema is the existing `companion.evals.metrics.review_metrics` schema. Every label
must name its actual provenance (`human`, `llm_judge`, or `synthetic`). Missing
reviews are unknown; a valid citation or legacy judge pass cannot substitute for
semantic/actionable success. Synthetic cohorts cannot establish promotion.

```sh
python -m companion.optimization compare results/my-development-study --reviews local-reviews.json
python -m companion.optimization lock results/my-development-study --reviews local-reviews.json
```

`comparison.md` and its JSON companion show paired deltas/intervals, per-task
regressions, and full recorded agent/judge spend across all failed attempts and
retries. Quality uses independent first attempts only; retries are not repeats.
Costs are explicitly recorded runtime settlement measurements, not an independent
invoice or price recomputation. Uncertain or missing costs keep totals unknown;
known subtotals never imply that unknown requests were free. Use the separate
pricing pipeline for independent usage-based recomputation.

The primary candidate can promote only with complete paired reviewed outcomes,
at least the declared task count, a lower paired confidence bound no worse than
the quality tolerance, no increase in reviewed critical errors, and total cohort
cost within its tolerance. Equal quality and equal cost retain the simpler
baseline. Inconclusive or incompatible evidence retains `agent`, with an explicit
insufficient-evidence reason. This does not establish that the baseline is better.

The exclusive `selection.json` binds configuration, plan and evidence hashes.
`reviews.json` preserves labels separately; locked selection refuses later tuning.
The committed `results/development-selection` example conservatively retains the
baseline with zero new model calls because compatible, fully reviewed development
comparisons have not been supplied. It is not a measured winner.

## One holdout claim

After selection, `claim_holdout(study, destination, release_dir=...)` binds one
immutable holdout release and output directory. `run_holdout(..., live=True)`
delegates to the shared evaluator using the frozen system/settings. A separate
release extension can add held-out data without rewriting `contract-v1` or changing
the execution configuration. Source/data drift and changed development evidence
fail closed. Identical claims can resume the same output; a different release,
output, configuration or renewed development tuning is rejected. Never repeatedly
tune against held-out outcomes, copy a study to reset this policy, or use a fresh
ledger. A new study is appropriate only before holdout exposure and with a new
predeclared question, not to obtain more budget or retune after holdout results.

Tests use offline fixtures for promotion, planted regressions, unknown costs,
synthetic rejection, retry accounting, split/cohort mismatch, source drift, opt-in
and one-shot holdout locking. No new paid calls or human evidence are claimed.

Offline contract rescoring checks the experiment's recorded release fingerprint
before writing results. Legacy contract experiments must instead match their
recorded selected-task hash and snapshot identities; missing identity fails closed.
A byte-identical release copy is portable, while a newly sealed changed release
requires a separate experiment rather than rewriting old metrics.
