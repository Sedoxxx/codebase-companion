# Repository-held-out ablation v2 (#15)

This protocol extends the separate evaluation release to 60 held-out tasks on six
repositories: pathspec, frontmatter, cachetools, blinker, python-slugify and
itsdangerous. Twelve tasks (20%) require clarification or scope-limited abstention.
Development remains the 15 Requests/Flask tasks; the previous contract-v1 and M3
artifacts are preserved. The first 15 holdout tasks are byte-identical v1 reuse;
45 new tasks received independent agent source review followed by a different fixer.
Source review is neither human agreement nor measured model quality.

The original development selection remains `agent`, selected conservatively for
insufficient evidence. Copy every setting in
`results/development-selection/selection.json` unchanged: Luna low, Sol contract
judge, 20 tools, 24 model calls, 12,000 repository tokens, 600 seconds, three API
retries and 4,096 output tokens. Compare `agent`, `agent_ranked`, `agent_hybrid`
and `agent_navigation` under those settings, one repetition each (240 agent slots).
Do not stack mechanisms or tune against held-out outcomes.

The primary comparison is ranked minus agent on actionable success: zero quality
tolerance and no increase in reviewed critical errors. Hybrid and navigation are
secondary exploratory comparisons. These results describe evidence, and do not
change the locked selection. Use task-cluster paired percentile bootstrap
(seed 26, 10,000 resamples); disclose incomplete pairs and unknown labels. Report
semantic precision, recommendation completeness, citation validity, fully observed
citations, retrieval recall, targeted clarification precision/recall, latency and
all-attempt cost with coverage and intervals. One repetition cannot establish
repeated-run reliability, and six repositories limit generalization.

`companion.contract_judge` is separate from legacy M2 grading and uses the same
guarded `call_model`, supervised worker, cancellation, durable accounting events,
orphan recovery and linked retry history. Gold reaches only that isolated judge.
Its labels are validated by shared `review_metrics`; missing evidence stays unknown.
A successful clarification answer needs a successful observed scripted reply;
a guessed policy cannot pass. Invalid judge output retains its charges. Existing
legacy grading remains unchanged; this study does not request legacy judgments.

Before **any** paid smoke or holdout, after independent code review, create an
exclusive versioned preregistration with:

```sh
python scripts/freeze_holdout_study.py --out results/heldout-v2-preregistration.json \
  --index-dir /private/tmp/companion-issue15-indexes
```

This binds the final source hash, source-reviewed release fingerprint, original
selection/settings, package versions and offline index hashes. Commit it before
paid calls. If code changes during review, seal only the final reviewed source.
The earlier zero-call selection's $1 example cap is historical. The v2 study cap
is **$10 total**, including four development smoke agents, their contract judges,
240 holdout agents, contract judges and every failed attempt/retry. Keep workers
at one. The $5.31144 maximum Sol request reservation must fit inside remaining
launch/global availability; a reservation rejection is a stop, not permission to
raise the cap. Use one `launch_scope('issue15-heldout-v2')` across smoke and holdout,
the default $10 process ceiling, and the sole existing absolute database:

`/Users/danielkonev/Documents/ChatGPT/agen/work/private-api-budget.sqlite3`

Read `docs/BUDGET.md`; record ledger status before and after each paid stage.
Never reset the ledger or launch identity, release uncertain reservations without
billing evidence, or count interrupted calls as free. Build indexes offline with
the pinned CodeRankEmbed configuration, and retain its setup cost/time separately.

Run the single preregistered development task across all four systems with the
contract rubric before holdout. Stop if smoke execution, grading, budget or source
identity fails. Then use the existing `evaluate` entrypoint with
`task_set='contract-holdout'`, `release_dir='evaluation/contract-v2'`,
`allow_holdout=True`, `judge_kind='contract'`, `workers=1`, and frozen settings.
Successful agent slots are never rerun. Judge-only resumption grades saved answers;
failed/incomplete slots can resume only under identical source/data/settings.
Preserve every attempt and judge retry; do not use a fresh output as a budget or
holdout-tuning reset. Budget exhaustion is a reportable incomplete study.

Contract evaluation additionally writes `contract-summary.json` and
`contract-summary.md`; legacy `summary.md` retains its original meaning and does
not substitute for contract success. To rebuild diagnostics offline:

```sh
python -m companion.contract_report results/heldout-v2
```

Quality uses first agent attempts and the latest linked contract judgment;
retries are not independent repetitions. Agent, contract judge and any preexisting
legacy judge spend includes every recorded failure/retry. Unknown costs or
reservations prevent a complete total, while known subtotals remain visible.
Attempt-time reservations are diagnostics; only the shared ledger establishes a
current balance. No model gain, human agreement or completed paid evaluation is
claimed by this implementation. Keep the PR as `Refs #15` until real results and
accounting evidence exist.

Cost per correct investigation divides all recorded agent, contract-judge and
legacy-judge charges (including failed attempts and retries) by correct first
agent attempts. It is undefined when any outcome or cost is missing/uncertain,
or when there are zero successes. The JSON records numerator, denominator and
coverage separately; a known subtotal is never substituted for the complete cost.
