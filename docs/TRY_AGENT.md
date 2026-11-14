# Try the agent and check its answer

Start at the repository root with Python 3.11 or newer:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip install -e . --no-deps
```

On Windows use `.venv\Scripts\activate`. Store your API key in the ignored `.env`
file (`OPENAI_API_KEY=...`); do not paste it into a ticket, trace, or Git commit.
Live commands below contact the model API and incur usage charges. Offline commands
do not need a key. Prices printed by the application are estimates from its price table.

## Configure the shared budget before live work

This workspace already has one ledger. Do not initialize a second one:

```bash
export COMPANION_BUDGET_DB=/Users/danielkonev/Documents/ChatGPT/agen/work/private-api-budget.sqlite3
python -m companion.budget status
```

For another installation, follow [BUDGET.md](BUDGET.md) to configure its authorized
ledger first. Live commands retain the default $10 process ceiling. Before any
batch, declare the question, task count and spend cap; run one development-task
smoke first. Run `python -m companion.budget status` again after live work and
report observed spend plus unresolved reservations. A cancelled run is not free.

## First inspect Ayman's saved experiment, without an API call

```bash
python -m companion show results/m2-eval/traces/agent/R05__r2.jsonl
python -m companion show results/m2-eval/traces/agent/R05__r2.jsonl --full
```

R05 asks about Requests retry configuration. The saved answer says that default
sessions mount `HTTPAdapter()` instances, the adapter initializes zero retries,
and its send path delegates retry behavior to urllib3. Check those claims against:

- `data/snapshots/requests/src/requests/sessions.py:446-449`: default adapters.
- `data/snapshots/requests/src/requests/adapters.py:202-212`: retry initialization.
- `data/snapshots/requests/src/requests/adapters.py:666-700`: delegation and error translation.

This answer identifies the right configuration points and states that urllib3's
implementation is outside the snapshot. Its summary of error translation is not
exhaustive: inspect the exception branches before using it as an implementation plan.
The saved R05 run-2 answer has fully observed citations under the strict metric.
That verifies what it read, not whether every conclusion follows from the cited code.

## Reproduce a live run of that task

Start with one development-task smoke before the evaluation task:

```bash
python -m companion run D01
python -m companion.budget status
```

Then reproduce one task under the same default process ceiling:

```bash
python -m companion run R05
python -m companion eval --out results/r05-reproduction --systems agent --only R05 --runs 1 --workers 1 --no-judge
```

The first command prints progress on stderr: the snapshot identity, tool name,
step number and new source lines. Ctrl-C cancels the supervised worker and returns
a partial result with the trace preserved. The final output includes the answer,
status/stop reason, observed source ranges, local file links and explicit unknowns.
No source excerpts are printed as progress. The answer's citations still need your
review: reading a range does not establish that a claim follows from it.

The first command prints an answer and its trace path. The second saves deterministic
metrics and a report for one fresh run. They are separate model runs and may differ.
To collect a model judgment too, repeat the exact second command without `--no-judge`;
the completed investigation is reused and only its missing judgment is requested.
Do not reuse the output directory after changing model, task selection, prompts,
budgets, or source. The runner now rejects incompatible resumes.

## Ask about this repository

```bash
python -m companion ask "How does evaluation decide which runs to skip on resume, and what prevents results from different models being mixed?" --repo-path .
```

`--repo-path` takes the root of a local Git repository. It freezes eligible tracked
working-tree text in memory; it neither executes repository code nor writes source
files. It includes local edits to tracked files. Untracked files, hidden paths,
common credential/secret filenames, symlinks, oversized files, saved results, and
the bundled upstream snapshots are excluded. This is an explicit file selection
policy, not a guarantee that arbitrary tracked source contains no sensitive data.
Source excerpts selected during the investigation are sent to the configured model.
The trace identifies the exact captured content with a digest. Local file links
open the current checkout; if you edit it after capture, its lines may differ from
the frozen investigation. Use the trace snapshot digest when comparing evidence.

For this question, look for these points in the answer:

1. `experiment.py` constructs an identity from settings, task content/selection,
   prompt version, and source/data hashes, then validates it before writing results.
2. `evaluate.py` reuses completed slots and retries transient failures; permanent
   failures remain visible rather than disappearing from the report.
3. Each attempt gets its own trace and provenance. The experiment directory has an
   OS lock, so two evaluator processes cannot write it simultaneously.
4. It should distinguish the original M2 archival configuration from new evaluations:
   the former has no fingerprint and must not be resumed with the new runner.

Check each cited range in your checkout. Follow one call chain yourself. Treat
an answer as useful only if it names the right functions, explains the conditions,
and separates observed behavior from proposals or uncertainty. `status=partial`
or a marked citation is a reason to inspect missing evidence, not to assume correctness.
When attached to a terminal the agent can ask a clarification question. Time spent
waiting for your reply counts against its investigation budget.

## Repeat the deterministic M2 rescore, without an API call

```bash
python -m companion rescore --source results/m2-eval --out results/my-m2-rescore
```

The destination must be new and outside the source directory. Original traces and
judgments are preserved; deterministic metrics are recomputed in the copy. This
does not regenerate model answers or validate the model judge's semantic conclusions.
See [M2-rescore.md](M2-rescore.md) for the measured comparison.

## Unfamiliar-user check (not yet performed)

Ask one person unfamiliar with this code to follow this guide from a clean checkout
and investigate the repository question above without developer intervention.
Record the tested commit, setup/clarification steps they completed, any blocking
confusion, and whether they could open and verify cited source ranges. Do not put
credentials or private source in that record. Offline CLI tests cover mechanics;
they are not evidence that a human completed this usability check. Issue #12 stays
open until this observed acceptance evidence exists.
