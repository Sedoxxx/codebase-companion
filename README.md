# Codebase Companion

A read-only agent that helps a developer investigate a ticket in an existing Python
codebase. It searches and reads a frozen repository snapshot, follows the calls and
settings that matter, and answers with an explanation, the relevant code, suggested
change locations and open questions. Every claim cites `path:start-end`.

- **M1** (plan): [docs/M1.md](docs/M1.md)
- **M2** (working agent, tracing, first evaluation, failure analysis): [docs/M2.md](docs/M2.md)
- **M3** (three variants, side-by-side comparison, judge agreement, rational winner): [docs/M3.md](docs/M3.md),
  results in [results/m3-eval/](results/m3-eval/summary.md)
- **Try it yourself:** [docs/TRY_AGENT.md](docs/TRY_AGENT.md)
- **Review fixes and deterministic rescore:** [docs/M2-rescore.md](docs/M2-rescore.md)

![architecture](docs/architecture-m2.png)

## How it works (short)

One ReAct loop ([companion/agent.py](companion/agent.py)): the model (`gpt-6-luna`) picks
one tool per step (`list_files`, `search`, `read_lines`, `check_citations`, `ask_user`) and
decides when to stop by calling `finish`. Code only enforces budgets, turns tool errors
into observations, checks citations before the answer is delivered, and writes a JSONL
trace of every step. Details and results are in [docs/M2.md](docs/M2.md).

## Setup

Requires Python 3.11+ and an OpenAI API key.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pip install -e . --no-deps
cp .env.example .env             # Windows: copy .env.example .env
```

Then put your key into `.env`:

```
OPENAI_API_KEY=sk-...
```

`.env` is git-ignored. The key is only read from the environment (the code also looks
for a `.env` in the current directory or its parents).

## Run the agent

One documented entry point: `python -m companion` (same as the `companion` command).

```bash
# a task from the frozen eval sample (scripted developer replies)
python -m companion run R05

# your own question on one of the two snapshots (requests, flask)
python -m companion ask "How does requests decide when to strip the Authorization header?" --repo requests

# the two baselines on the same task
python -m companion run R05 --system retrieval
python -m companion run R05 --system closed_book

# M3: independent mechanisms over the same loop
python -m companion run R05 --variant clarify
python -m companion run F05 --variant callers
python -m companion run R01 --variant verify

# read a trace step by step
python -m companion show results/m2-eval/traces/agent/R05__r1.jsonl
```

Expected output of `run` (shortened):

```
## Current behavior

Requests’ default session does **not** retry failed connections: it mounts ordinary `HTTPAdapter()`
instances for HTTP and HTTPS, and the adapter’s default retry policy is `Retry(0, read=False)` (zero
retries). ... [src/requests/sessions.py:446-449] [src/requests/adapters.py:175-183] [src/requests/adapters.py:202-212]
...
## Suggested change locations
...
## Open questions and limits
...

---
status=complete  stop_reason=finish
model calls=9  tool calls=8  tokens in/out=24089/1116  cost=$0.0013  time=21.61s
trace: results/runs/20261025-181500_agent_R05.jsonl
```

(This is run 2 of R05 from the committed evaluation, `results/m2-eval/traces/agent/R05__r2.jsonl`.)

To investigate this repository's tracked working-tree text:

```bash
python -m companion ask "How does evaluation resume safely?" --repo-path .
```

Eligible source excerpts are sent to the model API. The file policy and a manual
answer-validation checklist are in [docs/TRY_AGENT.md](docs/TRY_AGENT.md).

Each run writes a JSONL trace (one event per line: model call with its decision and
reason, tool call, observation, controller actions, citation gate, final answer, totals).
Exact numbers vary between runs because the model is not deterministic.

## Run the evaluation

M3 comparison (the committed results in `results/m3-eval/`): 24 frozen tasks × 4 variants × 3 runs,
same M2 judge. Paid commands need the budget ledger ([docs/BUDGET.md](docs/BUDGET.md)):

```bash
export COMPANION_BUDGET_DB=/absolute/path/to/private-budget.sqlite3   # same ledger for every process
python -m companion.budget status
# smoke check: one development task per variant (~$0.007 in total)
python -m companion run D01 --variant agent
python -m companion run D01 --variant clarify
python -m companion run D01 --variant callers
python -m companion run D01 --variant verify
# all agent runs first (288 runs, ~1.5 h with 4 workers, ~$0.63)
python -m companion eval --out results/my-m3 --systems agent clarify callers verify --runs 3 --workers 4 --no-judge
# then the judge in a resume pass; one Sol judge reservation fits under the $10 launch ceiling
python -m companion eval --out results/my-m3 --systems agent clarify callers verify --runs 3 --workers 1
python scripts/m3_analysis.py results/my-m3        # CIs, within vs between variant noise, mechanisms
python -m companion.budget status
```

Expected files: `config.json`, `runs.jsonl`, `judgments.jsonl`, `summary.md`, `per_task.csv`,
`analysis.md` and `traces/<variant>/*.jsonl`, with the variant name in every trace record. Exact
answers, scores and costs vary between runs.

M2 evaluation:

```bash
# everything: 24 tasks x 3 systems x 3 runs, then the LLM judge
# (took ~1.5 h with 6 workers; cost $0.26 for the runs + $2.05 for the judge)
python -m companion eval --out results/my-eval --runs 3 --workers 6

# a quick check: 2 tasks, agent only, 1 run, no judge (~1 min, < $0.01)
python -m companion eval --out results/quick --systems agent --only R01,F04 --no-judge

# rebuild the summary from an eval folder
python -m companion report --out results/m2-eval
```

The run writes `runs.jsonl`, `judgments.jsonl`, `summary.md`, `per_task.csv` and one trace
per run under `traces/<system>/`. The same command resumes compatible experiments. Configuration, task content,
source/data, and prompt fingerprints must match; use a new directory after changes.
Transient API failures can be retried on resume; permanent failures stay visible.
The committed M2 directory predates these fingerprints and is archival: do not resume
it with the updated runner. Use `rescore --source results/m2-eval --out results/my-rescore`
for an offline copy with updated deterministic metrics.
The committed results are in [results/m2-eval/](results/m2-eval/summary.md).

## Docker

```bash
docker build -t codebase-companion .
docker run --rm --env-file .env codebase-companion run R05
docker run --rm --env-file .env -v "$(pwd)/results:/app/results" codebase-companion eval --out results/docker-eval --only R01 --systems agent --no-judge
```

## Tests

```bash
pytest
```

The tests cover bounded tools, citation checks, task data, variant decisions, comparative
reporting and mocked API/accounting failures. They do not call the API.

## Repository layout

```
companion/           the agent package
  agent.py           ReAct loop, budgets, error handling, citation gate
  tools.py           read-only tools over a snapshot + JSON schemas
  baseline.py        Stage 0 baselines: one-stage retrieval and closed-book
  llm.py             OpenAI Responses API wrapper (retries, usage, cost)
  trace.py           JSONL tracer and pretty printer
  evaluate.py        eval runner (threads, resume)
  metrics.py         deterministic task- and path-level metrics
  judge.py           checklist-based LLM judge
  report.py          summary tables
  cli.py             entry point
data/
  snapshots/         frozen copies of requests 2.32.3 and flask 3.0.3 (see snapshots.json)
  tasks/             eval_tasks.json (24 frozen tasks), dev_tasks.json (3 tuning tasks)
results/m2-eval/     committed M2 evaluation: traces, scores, summary
docs/                M1–M3 reports, architecture figure, budget policy
tests/               unit tests (no API calls)
```

## Third-party code and data

- `data/snapshots/requests`: [psf/requests](https://github.com/psf/requests) v2.32.3, Apache-2.0 (license and NOTICE kept in the folder).
- `data/snapshots/flask`: [pallets/flask](https://github.com/pallets/flask) 3.0.3, BSD-3-Clause (license kept in the folder).
- Test certificates (`requests/tests/certs`) and a fixture `.env` were removed from the snapshots so no key material is committed.

## Contributing

All changes to `main` go through a pull request. Direct pushes, force pushes, and
protection bypass are prohibited; see [CONTRIBUTING.md](CONTRIBUTING.md) and
[AGENTS.md](AGENTS.md). Server-side enforcement must be configured by a repository
administrator.

## Team

- Mohamed Aymen Daassi <mdaassi@constructor.university>
- Danil Konev <dkonev@constructor.university>

### API spending budget

Live agent and judge requests now require a shared budget ledger. The allocation is
**$200 total**, with a default **$10 launch ceiling**. Before running paid commands,
follow [budget setup and reconciliation](docs/BUDGET.md), then check
`python -m companion.budget status`. Offline reports and tests require no API funds.
### Optional evaluation schema and synthetic fixtures

The offline `evals` extra provides versioned typed native-event contracts, a
transactional DuckDB bootstrap, privacy-first metadata adaptation and reproducible
5,000-attempt synthetic fixtures. See [schema, privacy and migration contract](docs/evals-schema.md).
These fixtures are explicitly synthetic and are not live-agent validation.

Investigations now use supervised processes for cancellation and hard wall-time
limits. Pass `--timeout SECONDS` to `ask` or `run`; Ctrl-C preserves a safe
partial trace. See [worker lifecycle, partial usage and embedding limits](docs/runtime-workers.md).
