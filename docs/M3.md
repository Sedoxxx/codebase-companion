# M3: hypotheses and implementation plan

Status: implementation and follow-up audit complete; 99 offline tests pass. Hypotheses were committed before M3 evaluation. Offline tests do not establish performance; no M3 winner has been measured.

The rubric inconsistently requests baseline + two and baseline + three variants. We implement baseline + three to satisfy the stricter comparison requirement. Infrastructure fixes apply equally and do not count as variants.

## Frozen hypotheses

Keep the M2 agent (`agent`), model, budgets, 24-task sample, snapshots, judge, rubric and pass rule unchanged. Compare three independent changes against that baseline, not cumulative bundles:

| variant | mechanism and source | prediction and trace decision | risk |
|---|---|---|---|
| `clarify` | L5 decision allocation: require a model ambiguity assessment before repository exploration; model chooses whether and what to ask | FC1/FC2, R09/F10: more `ask_user` before recommendations and fewer unjustified assumptions; measure ask rate on ambiguous and clear tasks | extra call on every task, unnecessary questions |
| `callers` | L4/L5 tool design: expose a bounded Python caller-search tool alongside existing tools | FC5, F05/F07: model retrieves upstream call sites before finishing; higher missed-item coverage and retrieval recall | lexical matches are candidates, not proof of runtime dispatch; more tool output |
| `verify` | L2/L3 self-check: intercept the first finish draft and return it for one explicit evidence/claim review before accepting a revised finish | FC3/FC4, R01/F09: fewer contradictory claims and critical errors, better grounded precision | extra call; self-review can retain errors or drift |

Lecture identifiers are from the supplied M3 criteria, not independently verified slide citations. Architecture references: ReAct (Yao et al., https://arxiv.org/abs/2210.03629); Reflexion (Shinn et al., https://arxiv.org/abs/2303.11366) motivates verbal feedback, although this variant uses a single within-run review and no episodic memory. No third-party implementation is copied.

## Independent implementation tasks

1. **Variants and entry point:** extend the existing loop/tools/runner with the three mechanisms, a `--variant` flag, and variant identity on every trace record. Reuse current accounting, citation gate and limits. Add focused mocked mechanism tests.
2. **API failure diagnostics:** retain bounded sanitized provider messages for terminal errors and retries; keep credentials and request bodies out of traces. Add regression tests. Shared infrastructure, not a variant.
3. **Comparative reporting:** reuse the evaluator and M2 scoring; include all variants in reports, per-task costs, repeated-run reliability (`pass^k`) and paired comparisons/spread. Do not invent scores, human labels or a winner.
4. **Integration and handoff:** review independent diffs, run offline tests, update compact agent docs and reproducible commands. Verify frozen task/snapshot/judge files are untouched. Keep hypotheses committed before results.

## Evaluation protocol (not yet executed)

First: one development task for each variant using the guarded budget path. Then a separately declared bounded comparison: 24 frozen M2 tasks × 4 variants × 3 repetitions = 288 agent runs plus the same M2 judge for successful answers. Read `docs/BUDGET.md`, inspect the single shared ledger before/after, and retain the default $10 launch ceiling. A full batch requires a stated question, task count and spend cap; the implementation task itself uses no paid calls.

Question: does each mechanism improve its targeted M2 failure without unacceptable quality/cost regressions? Preserve M2's task pass definition (coverage ≥ .75, localization, valid nonempty citations, no critical error) and judge. Compare paired tasks, per-repetition variation, calls, tokens, money and latency. New unfamiliar-repository tasks belong in a separately labeled generalization study, never in the frozen M2 headline sample. Famous-library memorization remains a limitation.

Selection starts from M1: correct localized evidence, grounded explanations and actionable recommendations under bounded time/cost, with no critical errors. Report quality dimensions separately rather than inventing a new post-hoc scalar. Prefer a variant only when its quality/cost tradeoff serves those goals and its improvement exceeds plausible run-to-run variation. Otherwise retain the baseline provisionally. Human judge agreement must be measured from new manually labeled answers; M2 agreement is historical, not M3 validation.

The final submission still requires real comparative results, per-task breakdown, winner argument, winner pass^k, new human agreement review, and committed evaluation traces. Only commits merged to main before 2026-11-16 23:59 meet the supplied deadline rule; repository policy requires explicit authorization to push, open a PR or merge.

## Reproduce

Use the README setup and activate `.venv`. The normal `OPENAI_API_KEY` goes in ignored `.env`; `.env.example` contains placeholders only. This workspace's ledger already exists: do not run `budget init`.

```sh
export COMPANION_BUDGET_DB=/Users/danielkonev/Documents/ChatGPT/agen/work/private-api-budget.sqlite3
python -m companion.budget status
python -m companion run D01 --variant agent
python -m companion run D01 --variant clarify
python -m companion run D01 --variant callers
python -m companion run D01 --variant verify
python -m companion.budget status
```

Expected shape: answer, status/stop reason, calls/tokens/cost/latency and a unique JSONL trace path. Clarify begins with an assessment; callers exposes caller candidates; verify records a draft/review transition. Exact answers and costs are not predetermined.

After smoke results and current endpoint/pricing compatibility are checked, the planned comparison command is:

```sh
# 288 agent runs; same M2 judge, default $10 process ceiling, one shared ledger.
python -m companion eval --out results/m3-eval --systems agent clarify callers verify --tasks eval --runs 3 --workers 2
python -m companion.budget status
python -m companion report --out results/m3-eval
```

Expected files: `config.json`, `runs.jsonl`, `judgments.jsonl`, `summary.md`, `per_task.csv` and `traces/<variant>/*.jsonl`. Every new trace record identifies its variant. Reports include quality, costs, task breakdown, repeated-run spread and reliability; ungraded slots stay visible. Preserve all attempts and reservations, including failures. Report ledger spend after the run rather than treating report totals as the billing balance.

Offline checks use `python -m pytest -q`; they test mechanisms and accounting with fake model responses and temporary ledgers, never model quality. The hypotheses commit is `781be98`; no paid M3 evaluation preceded it.

## Implementation validation

All 90 tests passed using the pinned `requirements-dev.txt` in a fresh temporary environment; `pip check` and `git diff --check` passed. A mocked D01 evaluation ran all four variants through the real runner/evaluator/report path, produced four traces, and verified variant identity on every record. It used no API or judge and establishes plumbing only. The frozen tasks, snapshots, M2 judge instructions/schema/scoring and deterministic metrics are unchanged; judge metadata now preserves attempt accounting. The existing virtual environment stalled while reading installed pytest files; rebuilding from the pinned requirements resolved validation without changing dependencies.

Caller search deliberately reuses bounded literal search for `symbol(` in Python files; it can return definitions or comments and miss whitespace, aliases and dynamic dispatch. The model must read enclosing code to establish a caller. Verification requests one self-check, which may still preserve an incorrect claim. API errors retain a bounded sanitized provider message rather than the SDK request representation.

## GitHub tracking

[Private project board](https://github.com/users/kondaevnil/projects/2); milestone: M3 · Agent variants and comparison. Existing roadmap issues stay separate from the frozen M3 experiment.

- [[M3] Implement and validate three independent agent variants](https://github.com/Sedoxxx/codebase-companion/issues/38)
- [[M3] Retain sanitized API failure messages and uncertain-cost diagnostics](https://github.com/Sedoxxx/codebase-companion/issues/39)
- [[M3] Report comparative quality, costs, paired outcomes and pass^k](https://github.com/Sedoxxx/codebase-companion/issues/40)
- [[M3] Integrate variants and document reproducible offline validation](https://github.com/Sedoxxx/codebase-companion/issues/41)
- [[M3] Run guarded smoke checks and frozen-sample comparison](https://github.com/Sedoxxx/codebase-companion/issues/42)
- [[M3] Review judge agreement and document rational winner selection](https://github.com/Sedoxxx/codebase-companion/issues/43)

Two implementation agents audited separate scopes: variants and phase completion (#38), and failure diagnostics/comparison accounting (#39–#40). Root integrates and validates #41. Local commits do not satisfy the board's Done rule: cards remain open until linked PR/checks and acceptance evidence exist. #42–#43 require live results and new human labels, respectively; neither is inferred from offline tests.

## Two-agent follow-up validation (13 November 2026)

Agent 1 fixed clarify runs that could report complete when a hard budget skipped the assessment or requested question; these now stay partial and identify the unfinished phase. Verify traces distinguish requested, completed and incomplete reviews. Agent 2 preserved uncertain reservation IDs/amounts through retries, usage failures, evaluator crashes and ungradable judge responses, and removed invented zero costs from reports. The existing ledger, retry policy, pricing and judge scoring are unchanged.

The complete offline suite passed: **99 tests**, plus `git diff --check`. Missing measurement means and paired cost deltas are unavailable; a separate all-attempt table reports known settled charges and reservation snapshots. Those snapshots may be reconciled later, so the authoritative ledger remains the source for current spend/reserved/available. No paid calls were made. All 34 planned GitHub issues are present on the existing private board (35 cards including the existing budget PR); M3 is tracked in #38–#43.

## Integration with current main

The M3 implementation now shares main's privacy sanitization, cancellable worker, shared budget controller and optional `agent_ranked` / `agent_contract` modes. The four M3 systems still use the original default agent prompt and six base tool schemas, plus each variant's own mechanism. Default evaluation remains the three M2 systems; the M3 command explicitly selects all four variants. Every new trace event records its system.

For `run` tasks without scripted clarification, the integrated M3 CLI sends `DEFAULT_USER_REPLY` for the baseline and variants; main’s prior CLI sent a generic “No preference” reply. The M2 evaluator already used `DEFAULT_USER_REPLY`, and the M3 comparison uses that same evaluator path. This is a CLI behavior change, not exact CLI baseline preservation.

Privacy and cancellation are shared infrastructure changes since the historical M2 run. Rerun the baseline alongside all variants for a matched M3 comparison; historical M2 values are context, not a substitute for that matched baseline. M3 paid smoke checks, comparison, judge review and winner selection remain unperformed.

Integration validation: **179 offline tests passed**. A mocked D01 comparison exercised all four M3 systems through the integrated evaluator and generated one correctly tagged trace per system; no judge or paid API call was used. This checks plumbing, not agent quality.
