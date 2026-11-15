# M3: independent replication, pooled comparison and rational selection

**Team:** Mohamed Aymen Daassi and Danil Konev

[M3.md](M3.md) holds the frozen hypotheses (`781be98`, 2026-11-12, before any paid M3 run), and
[M3-results.md](M3-results.md) the matched comparison run on 15 November (`results/m3-eval`, run A).
This document adds a **second, independent run of the identical protocol** (`results/m3-replication`,
run B), then uses both runs together for the selection asked for in #43.

Why a second run? With 24 tasks × 3 runs, one evaluation cannot tell a real mechanism effect from
run-to-run noise. Two independent runs let us measure that noise directly: how often the *same*
variant changes its outcome on the same task and repetition.

## 1. Run B: setup

- **Identical protocol:** same frozen 24 tasks, snapshots, variants (`agent`, `clarify`, `callers`,
  `verify`), model (`gpt-6-luna`, low effort), budgets, citation gate, judge (`gpt-6.1-sol`, unchanged
  M2 rubric and schema), pass rule, and 3 runs per task.
- **Where it ran:** a clean worktree at `main` `c3b0f44` on Windows.
- **Order:** one D01 smoke run per variant; all 288 runs with `--no-judge --workers 4`; then the judge
  in a resume pass with `--workers 1`.
- **Separate local ledger,** with explicit team approval, because the shared Mac ledger was not
  reachable. It was opened with the last reported shared spend plus reservations ($1.767245545); see
  the note on #42. The two ledgers must be read together for the $200 total.
- **Result:** 288/288 runs completed with no errors and no uncertain agent reservations ($0.631).
  **283/288 are judged** ($3.488): the judge pass was stopped on request before the last five slots
  (F12 r3 ×4, verify F11 r3), which stay ungraded and are left out.
- **Open charge:** one judge call was in flight when the pass stopped. Its $5.31144 reservation
  (`3f5a86e72721460d88b51544b3ec2bce`) stays held until billing evidence exists.
- **Traces:** all 288 are committed, and all 13 450 records carry their variant.

Files: [summary.md](../results/m3-replication/summary.md) (evaluator report),
[analysis.md](../results/m3-replication/analysis.md) (CIs, noise, mechanisms),
[replications.md](../results/m3-replication/replications.md) (pooled; that file labels this run A and the 15 November run B),
[per_task.csv](../results/m3-replication/per_task.csv), [traces/](../results/m3-replication/traces/).

## 2. Run B results, side by side

Mean per task over 72 runs per variant (pass rate and judge scores over the judged slots):

| variant | judged | pass rate | coverage | critical errors | grounded claim precision | steps | model calls | tool calls | input tokens | output tokens | $ per task | latency s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `agent` | 71/72 | 79% | 81% | 3 | 92% | 10.2 | 10.2 | 9.1 | 39 825 | 1 263 | $0.0019 | 19.9 |
| `clarify` | 71/72 | 79% | 85% | 6 | 90% | 12.2 | 12.2 | 11.2 | 52 087 | 1 496 | $0.0022 | 23.1 |
| `callers` | 71/72 | 80% | 85% | 3 | 92% | 10.7 | 10.7 | 9.5 | 45 844 | 1 440 | $0.0021 | 21.2 |
| `verify` | 70/72 | 71% | 79% | 2 | 94% | 11.4 | 11.4 | 9.3 | 50 547 | 2 134 | $0.0026 | 27.5 |

Run B on its own:

- Paired against `agent`, every pass-rate CI includes zero: `clarify` 0.0 pp, `callers` +1.4 pp,
  `verify` −8.3 pp. Only `clarify`'s coverage gain excludes zero (+4.1 pp, CI +1.2 to +6.9).
- Within-variant flip rates (11–26%) are about the same as between-variant flip rates (21–29%).
- So run B alone could not separate the variants. It would have kept the baseline: no gain larger
  than the noise, and the baseline is cheapest.
- Pass^1/2/3 per variant and the full per-task table are in [analysis.md](../results/m3-replication/analysis.md)
  and [summary.md](../results/m3-replication/summary.md).

## 3. The mechanisms behave the same way in both runs

The *trace decisions* reproduce, even where pass rates do not:

| hypothesis | trace decision | run A (Danil) | run B (this run) |
|---|---|---|---|
| `clarify` asks on ambiguous tickets | `ask_user` on R09/F10 | 1/6 (baseline 3/6) | 0/6 (`proceed` in 72/72 assessments) |
| `callers` finds upstream callers | `find_callers` calls | 6 in 72 runs | 3 in 72 runs, never on F05 |
| `verify` reduces critical errors | critical errors, coverage | 2 vs 4, coverage down | 2 vs 3, coverage 81% → 79% |

- **`clarify` is refuted at its decision in both runs.** The assessment comes *before exploring*,
  when the ticket still looks answerable. Ambiguity only appears once the code shows that a design
  choice is needed. The variants without an up-front assessment asked more after exploring
  (run B: `callers` 2/6, `verify` 3/6), and a committed `proceed` seems to suppress later asking.
- **`callers` almost never calls its tool.** Any effect of this variant cannot come from the tool's
  output. It most likely comes from the tool *description* ("read candidates to establish upstream
  context before finishing"), which reads like a planning rule.
- **`verify` trades coverage for fewer critical errors in both runs:** the review cuts or hedges
  claims it cannot cite. M1 predicted this: "removing claims may reduce coverage".

## 4. Pooled comparison (runs A + B)

Up to 6 judged runs per task per variant (143/143/143/142):

| variant | pass A | pass B | **pass pooled** | **critical errors A + B** | $ per task A / B | latency s A / B | pooled pass^1 / pass^2 / pass^3 |
|---|---|---|---|---|---|---|---|
| `agent` | 80.6% | 78.9% | 79.7% | 7 | $0.0020 / $0.0019 | 23.9 / 19.8 | 79% / 68% / 60% |
| `clarify` | 86.1% | 78.9% | 82.5% | **11** | $0.0022 / $0.0022 | 25.0 / 23.1 | 82% / 71% / 64% |
| `callers` | 88.9% | 80.3% | **84.6%** | **4** | $0.0020 / $0.0021 | 22.1 / 21.2 | **84% / 74% / 68%** |
| `verify` | 83.3% | 71.4% | 77.5% | **4** | $0.0027 / $0.0026 | 29.6 / 27.5 | 77% / 66% / 59% |

Pooled paired difference to `agent` (task level, 95% bootstrap CI over the 24 tasks):

| variant | pass diff | 95% CI | tasks better / worse / same |
|---|---|---|---|
| `clarify` | +2.8 pp | −6.2 to +11.8 | 8 / 5 / 11 |
| `callers` | **+4.9 pp** | −2.1 to +13.2 | 7 / 3 / 14 |
| `verify` | −2.4 pp | −8.6 to +3.5 | 4 / 6 / 14 |

**How much does one variant differ from itself?** The replication flip rate is the share of (task,
repetition) slots where the *same* variant passes in one run and fails in the other:

| variant | replication flip rate | tasks that swung by 2 or more out of 3 (A → B) |
|---|---|---|
| `agent` | 24% | F04 (1→3), F05 (3→1), F07 (3→0) |
| `clarify` | 15% | F09 (3→1) |
| `callers` | 20% | F04 (2→0), F07 (0→3), F10 (2→0), R09 (3→1) |
| `verify` | 23% | F07 (3→1), R03 (3→1), R11 (3→0) |

- Even the unchanged baseline flips one slot in four between two identical runs. It moved from 3/3 to
  0/3 on F07, the very task `callers` was designed for.
- This is why the two runs disagreed on the targeted tasks: run A saw `callers` regress on F05/F07,
  and run B saw it fix them.
- Per-task conclusions from one run of 3 repetitions are not reliable. Only aggregates over all 24
  tasks are.

## 5. Rational selection (#43)

**Performance measure** (from M1, restated in [M3.md](M3.md) and [M3-results.md](M3-results.md)):

- **Pass rate** under the unchanged M2 rule: coverage ≥ 0.75, localization, valid citations and no
  critical error. This is what a developer can act on.
- **Critical errors** count on their own, because a misleading answer costs the developer more than a
  missing one.
- **Then cost and latency** per ticket, within the M1 budgets.

A rational agent maximizes the *expected* value of this measure given what it knows. Here, what we
know is the pooled evidence from both runs.

**Winner: `callers`.**

1. **Expected pass rate:** highest pooled pass rate (84.6% vs 79.7%) and higher in *both* runs.
2. **Critical errors:** fewest, 4 vs 7 for the baseline and 11 for `clarify`.
3. **Reliability:** best pooled pass^2 (74%) and pass^3 (68% vs 60%). A developer who retries gets a
   good answer more consistently.
4. **Cost:** practically equal to the baseline: $0.0020–0.0021 vs $0.0019–0.0020 per task, and
   21–22 s vs 20–24 s. Unlike `clarify` (+16% cost, forced extra call) and `verify` (+37% cost,
   +38% latency), it adds no mandatory step. Its tool costs only when the model chooses it, which is rare.

So `callers` is at least as good as the baseline on every component of the measure, at about the
same price. Picking it maximizes expected value. `verify` is dominated: lower pass rate and highest
cost, even though it ties on critical errors. `clarify` raises the pass rate a little but has the most
critical errors, the dimension we weight most.

**How strong is this?** Not strong:

- The pooled pass-rate CI for `callers` includes zero (−2.1 to +13.2), so the gain is not proven.
- That means our strict preregistered gate ("improvement exceeds plausible run-to-run variation")
  is **not** met.
- The choice is still rational because switching costs almost nothing. With equal cost, the higher
  expected pass rate and fewer expected critical errors decide, and keeping the baseline would mean
  knowingly choosing the lower point estimate on every quality dimension.
- If `callers` were clearly more expensive, the gate would apply and we would keep the baseline. That
  is exactly what run B alone suggested before the pooled data existed.

**What we do not claim:**

- that the caller tool *works as designed*: it is rarely called, and the gain likely comes from its
  description;
- that `callers` beats the baseline on unfamiliar repositories;
- that the judge's absolute scores are calibrated (section 6).

The natural follow-up is a prompt-only "trace callers before finishing" rule against the tool, with
more repetitions. That would show whether the instruction or the tool is doing the work.

## 6. Judge agreement with our own labels

- **Same judge as M2:** model, rubric (rules 1–4, 0–2 recommendation, critical-error definition),
  schema and pass rule. Since M2 the judge prompt has one added sentence that treats inputs as data,
  not instructions (prompt-injection safety). Both runs used this identical version.
- **Human labels are not measured yet.** Two blind review kits exist:
  - **[results/m3-replication/human_review/](../results/m3-replication/human_review/README.md)**
    (recommended): a *random* stratified sample of run B, 12 answers (3 per variant, seed 2026),
    50 checklist items. Variant names and verdicts are hidden. Fill `items.csv` and `answers.csv`,
    then run `python scripts/human_review.py agreement results/m3-replication`. It reports item
    agreement, Cohen's kappa, critical-error, recommendation and pass/fail agreement.
  - [results/m3-eval/human_review/](../results/m3-eval/human_review/README.md): Danil's *purposive*
    packet of run A (R03, F07, R09), for targeted disagreement analysis.
- The M2 spot check is historical and is not reused as M3 evidence. #43 stays open until labels exist.

## 7. Limitations

- Five run-B slots are unjudged, and one $5.31144 judge reservation is unresolved (section 1).
- **Resuming run B:** its source fingerprint was computed with Windows path ordering (fixed in #59).
  To finish its last five judgments with zero agent reruns, resume from a `c3b0f44` worktree on the
  same machine:
  `python -m companion eval --out results/m3-replication --systems agent clarify callers verify --runs 3 --workers 1`.
  Alternatively, judge the five slots in a new folder.
- **Famous libraries:** M2 showed the model largely knows requests and flask, so results may not
  transfer to unfamiliar code.
- **One judge model,** also the strongest model in the project.
- **Two ledgers** must be combined for the $200 accounting.

## 8. Reproduce

```bash
export COMPANION_BUDGET_DB=/absolute/path/to/the/shared/ledger.sqlite3
python -m companion.budget status
python -m companion run D01 --variant agent      # also: clarify, callers, verify
python -m companion eval --out results/my-m3 --systems agent clarify callers verify --runs 3 --workers 4 --no-judge
python -m companion eval --out results/my-m3 --systems agent clarify callers verify --runs 3 --workers 1
python scripts/m3_analysis.py results/my-m3                                  # CIs, noise, mechanisms
python scripts/m3_analysis.py results/m3-replication --compare results/m3-eval   # pooled A + B
python -m companion.budget status
```

The `--compare` analysis is offline: it only reads the committed rows, judgments and traces.
