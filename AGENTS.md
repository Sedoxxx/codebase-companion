# Repository rules for coding agents

- Never push directly to `main`, including fast-forward pushes, force pushes, and `--force-with-lease`.
- Never rewrite or delete `main`, or bypass branch protections or required checks.
- Make changes on a separate branch and submit a pull request targeting `main`. Changes reach `main` only by merging that pull request after the required review and checks.
- Obtain explicit user authorization before pushing a branch, opening a pull request, or merging it. A request to edit or review code does not itself authorize publication.

## API spending policy — shared USD 200 budget

- The total budget is **$200 for new API usage from ledger activation**, shared by agent calls, judges, retries, evaluations and optimization experiments. It is not $200 per agent, worktree, run or model. Historical spend must be supplied as opening spend if it belongs to this budget.
- Before any paid run, use `python -m companion.budget status`. All processes/worktrees must use the **same absolute `COMPANION_BUDGET_DB`**. A missing ledger is a stop condition, never permission to create a fresh budget.
- Use only the guarded `companion.llm.call_model` path for paid requests. Do not call provider SDKs directly, use unguarded old checkouts, reset/delete the ledger, change its path, increase a limit or release uncertain reservations to bypass the budget.
- The wrapper reserves funds transactionally before every request and records usage/cost immediately after every response, including judge calls. The CLI defaults to a **$10 per-process launch ceiling**, within the shared $200. Changing it requires explicit user approval. Concurrent evaluation threads share that ceiling.
- Prefer saved traces, offline rescoring, deterministic tests and mocked API fixtures. First run one small development-task smoke test; expand only to answer a stated evaluation question. Use the cheapest already-validated model, bounded context/output/calls, resume completed work, and skip LLM judging when deterministic checks suffice. Do not rerun whole sweeps or escalate models without a measured reason and a predeclared spend cap.
- After API use, run `python -m companion.budget status` and report this launch's spend plus global spent/reserved/available amounts. Never hand-edit a remaining balance into this file: the ledger is authoritative and updates after each request.
- Missing usage, unknown pricing, timeout or interrupted work is **not free**. Reservations remain counted until provider billing evidence is available. Use the documented `reconcile` command only with that evidence; never guess zero.
- No paid API calls in tests or CI. Never commit keys, source-bearing prompts or the ledger. See [docs/BUDGET.md](docs/BUDGET.md) for initialization, limits, pricing and reconciliation.

## Project index

Codebase Companion investigates Python tickets using read-only frozen snapshots and returns evidence-backed change advice. M3 compares the M2 loop with three independent mechanisms; see [docs/M3.md](docs/M3.md) for hypotheses and evaluation gates.

- `companion/agent.py`: shared loop, budgets and citation gate; `prompts.py`/`tools.py`: instructions and bounded snapshot tools. Optional `agent_memory` details: [docs/evidence-memory.md](docs/evidence-memory.md).
- `companion/runner.py` → `agent.py` or `baseline.py` → guarded `llm.py` → `trace.py`; `cli.py` exposes `python -m companion`.
- `companion/evaluate.py`: explicit live evaluation, offline replay/rescore and held-out contract loading ([docs/evals-evaluation.md](docs/evals-evaluation.md)); frozen tasks → runner → `metrics.py` and `judge.py` → `report.py`; `experiment.py` fingerprints source/data and locks resume directories.
- `data/`: frozen M2 tasks and licensed snapshots. Never tune gold or replace tasks to improve M3 headline results.
- `results/m2-eval/`: archival results; never resume or overwrite. `results/m3-eval/`: completed matched comparison; preserve its attempts/provenance. Results and trace-publication policy: [docs/M3-results.md](docs/M3-results.md). Selection and source-reviewed calibration are documented; follow-up publication remains #43. See [docs/M3-closeout.md](docs/M3-closeout.md) for the requester-approved review scope. `python scripts/human_review.py review results/m3-replication` collects resumable blind labels offline; `agreement` rejects incomplete or mismatched samples. Never substitute assistant labels for human review.
- `companion/navigation.py`: bounded uncertain local import/alias candidates; [docs/navigation.md](docs/navigation.md).
- `companion/index.py`: optional offline SQLite snapshot/chunk/vector persistence; invariants in [docs/index.md](docs/index.md).
- `companion/hybrid.py`: optional local chunk fusion and bounded reranking; [docs/hybrid-retrieval.md](docs/hybrid-retrieval.md).
- `companion/evaluation_contract.py` and `evaluation/contract-v1/`: separate repository-held-out release; [docs/evaluation-contract-w1.md](docs/evaluation-contract-w1.md). Never tune on holdout labels.
- `tests/`: mocked model behavior and temporary ledgers only. `docs/`: milestone reports and budget instructions.
- `companion/evals/metrics.py`: contract review dimensions, metadata-only diagnostics and overlap-safe timing; [docs/evals-metrics.md](docs/evals-metrics.md). Missing review/timing remains unknown.
- `companion/optimization.py`: preregistered development comparison, conservative selection and one-shot holdout claim; [docs/development-promotion.md](docs/development-promotion.md). No synthetic promotions or holdout retuning.
- `companion/evals/statistics.py`: paired task bootstrap, repeat reliability and independent-label calibration; [docs/evals-statistics.md](docs/evals-statistics.md).
- `companion/evals/pricing.py`: independent offline cost recomputation; see [docs/evals-pricing.md](docs/evals-pricing.md) for historical pricing, NULL semantics and ledger limits.

Activate `.venv`; install with `pip install -r requirements-dev.txt` and `pip install -e . --no-deps`. Run `python -m pytest -q`; no separate lint/build check is configured. CLI help: `python -m companion --help`. Offline report: `python -m companion report --out <folder>`.

M3 variants are independent, not stacked: `agent`, `clarify`, `callers`, `verify`; ask/run accept `--variant`, evaluation selects them with `--systems`. All use the same guarded model, scoring, limits and citation gate. Caller matches are lexical candidates, not a resolved call graph. Incomplete required clarification phases stay partial. Verification distinguishes requested/completed/incomplete review, not proof of correctness. API diagnostics retain sanitized provider messages, never full SDK request/body representations.

Hypotheses must be committed before paid evaluation. Fingerprints reject resuming after code/data/settings changes: use a new output folder. Missing judgments are ungraded; never claim a measured winner or human agreement from mocked tests. Paid processes in this workspace must set `COMPANION_BUDGET_DB=/Users/danielkonev/Documents/ChatGPT/agen/work/private-api-budget.sqlite3`; never initialize a second real ledger.

Reports distinguish known settled cost, missing measurements and unresolved reservation snapshots across all attempts. `reserved_usd`/`uncertain_reservations` in evaluation/judge rows describe attempt-time diagnostics; use the shared ledger for current accounting, never sum report reservations into a current balance.

Main also offers optional `agent_ranked`, `agent_contract`, `agent_memory` and `agent_navigation` systems; none is a preregistered M3 variant. CLI investigations use cancellable workers; sanitized `on_event` callbacks expose progress.
Final CLI source links address the current checkout, which may change after capture.
Trace records are sanitized and tagged by system. Match the M3 baseline and variants on the integrated source because privacy and cancellation changed since historical M2.
Optional `companion.evals` uses metadata-only privacy by default; `ingest_trace`
and `ingest_experiment` import native artifacts in resumable transactions.
Judgments keep numeric scores and hashed checklist IDs; text is omitted. Use
`latest_judgment` to distinguish failed/invalid retries from graded results.
Artifact prefixes are immutable; old untracked traces require a new warehouse.

Model escalation stays manual: the fixed-development trial failed the cost gate; [docs/model-escalation-results.md](docs/model-escalation-results.md). Runtime prices come only from the guarded budget controller; unknown models fail closed.
