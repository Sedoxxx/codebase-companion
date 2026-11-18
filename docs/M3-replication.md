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
  **288/288 are judged** ($3.542): the judge pass was stopped once on request at 283 and later resumed
  for the last five slots (F12 r3 ×4, verify F11 r3, $0.054) with zero agent reruns.
- **Open charge:** one judge call was in flight when the pass was stopped. Its $5.31144 reservation
  (`3f5a86e72721460d88b51544b3ec2bce`) stays held until billing evidence exists.
- **Traces:** all 288 are committed, and all 13 450 records carry their variant.

Files: [summary.md](../results/m3-replication/summary.md) (evaluator report),
[analysis.md](../results/m3-replication/analysis.md) (CIs, noise, mechanisms),
[replications.md](../results/m3-replication/replications.md) (pooled; that file labels this run A and the 15 November run B),
[per_task.csv](../results/m3-replication/per_task.csv), [traces/](../results/m3-replication/traces/).

## 2. Run B results, side by side

Mean per task over 72 runs per variant, all judged:

| variant | judged | pass rate | coverage | critical errors | grounded claim precision | steps | model calls | tool calls | input tokens | output tokens | $ per task | latency s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `agent` | 72/72 | 79% | 81% | 3 | 92% | 10.2 | 10.2 | 9.1 | 39 825 | 1 263 | $0.0019 | 19.9 |
| `clarify` | 72/72 | 79% | 85% | 6 | 91% | 12.2 | 12.2 | 11.2 | 52 087 | 1 496 | $0.0022 | 23.1 |
| `callers` | 72/72 | 81% | 85% | 3 | 92% | 10.7 | 10.7 | 9.5 | 45 844 | 1 440 | $0.0021 | 21.2 |
| `verify` | 72/72 | 72% | 80% | 2 | 94% | 11.4 | 11.4 | 9.3 | 50 547 | 2 134 | $0.0026 | 27.5 |

Run B on its own:

- Paired against `agent`, every pass-rate CI includes zero: `clarify` 0.0 pp, `callers` +1.4 pp,
  `verify` −6.9 pp. Only `clarify`'s coverage gain excludes zero (+3.9 pp, CI +1.2 to +6.6).
- Within-variant flip rates (11–25%) are about the same as between-variant flip rates (21–28%).
- Run B pass^1/2/3: `agent` 79/74/71%, `clarify` 79/67/62%, `callers` 81/72/67%, `verify` 72/62/58%.
- So run B alone could not separate the variants. It would have kept the baseline: no gain larger
  than the noise, and the baseline is cheapest.
- The full per-task table is in [summary.md](../results/m3-replication/summary.md).

## 3. The mechanisms behave the same way in both runs

The *trace decisions* reproduce, even where pass rates do not:

| hypothesis | trace decision | run A (Danil) | run B (this run) |
|---|---|---|---|
| `clarify` asks on ambiguous tickets | `ask_user` on R09/F10 | 1/6 (baseline 3/6) | 0/6 (`proceed` in 72/72 assessments) |
| `callers` finds upstream callers | `find_callers` calls | 6 in 72 runs | 3 in 72 runs, never on F05 |
| `verify` reduces critical errors | critical errors, coverage | 2 vs 4, coverage down | 2 vs 3, coverage 81% → 80% |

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

6 judged runs per task per variant (144 each):

| variant | pass A | pass B | **pass pooled** | **critical errors A + B** | $ per task A / B | latency s A / B | pooled pass^1 / pass^2 / pass^3 |
|---|---|---|---|---|---|---|---|
| `agent` | 80.6% | 79.2% | 79.9% | 7 | $0.0020 / $0.0019 | 23.9 / 19.9 | 80% / 69% / 62% |
| `clarify` | 86.1% | 79.2% | 82.6% | **11** | $0.0022 / $0.0022 | 25.0 / 23.1 | 83% / 72% / 66% |
| `callers` | 88.9% | 80.6% | **84.7%** | **4** | $0.0020 / $0.0021 | 22.1 / 21.2 | **85% / 76% / 70%** |
| `verify` | 83.3% | 72.2% | 77.8% | **4** | $0.0027 / $0.0026 | 29.6 / 27.5 | 78% / 66% / 59% |

Pooled paired difference to `agent` (task level, 95% bootstrap CI over the 24 tasks):

| variant | pass diff | 95% CI | tasks better / worse / same |
|---|---|---|---|
| `clarify` | +2.8 pp | −6.2 to +11.8 | 8 / 5 / 11 |
| `callers` | **+4.9 pp** | −2.1 to +13.2 | 7 / 3 / 14 |
| `verify` | −2.1 pp | −8.3 to +3.5 | 4 / 6 / 14 |

**How much does one variant differ from itself?** The replication flip rate is the share of (task,
repetition) slots where the *same* variant passes in one run and fails in the other:

| variant | replication flip rate | tasks that swung by 2 or more out of 3 (A → B) |
|---|---|---|
| `agent` | 24% | F04 (1→3), F05 (3→1), F07 (3→0) |
| `clarify` | 15% | F09 (3→1) |
| `callers` | 19% | F04 (2→0), F07 (0→3), F10 (2→0), R09 (3→1) |
| `verify` | 22% | F07 (3→1), F12 (3→1), R03 (3→1), R11 (3→0) |

- Even the unchanged baseline flips one slot in four between two identical runs. It moved from 3/3 to
  0/3 on F07, the very task `callers` was designed for.
- This is why the two runs disagreed on the targeted tasks: run A saw `callers` regress on F05/F07,
  and run B saw it fix them.
- Per-task conclusions from one run of 3 repetitions are not reliable. Only aggregates over all 24
  tasks are.

### Baseline comparison

| system | source | pass rate | $ per task | latency s |
|---|---|---|---|---|
| `callers` (winner) | M3, runs A + B | 84.7% | ~$0.0021 | ~22 |
| `agent` (M2 agent, rerun) | M3, runs A + B | 79.9% | ~$0.0020 | ~22 |
| `agent` (M2 run) | M2, historical | 82% | $0.0018 | 24.3 |
| Stage 0 one-stage retrieval | M2, historical | 43% | $0.0011 | 13.9 |
| Stage 0 closed-book | M2, historical | 4% | $0.0007 | 16.5 |

All rows use the same 24 tasks, judge rubric and pass rule. The Stage 0 rows were judged in M2,
before the one-sentence prompt-injection addition to the judge prompt.

- The loop still clearly beats both Stage 0 baselines.
- The M3 rerun of the M2 agent sits within the M2 run-to-run spread (M2 repetitions: 88 / 75 / 83%).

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

1. **Expected pass rate:** highest pooled pass rate (84.7% vs 79.9%) and higher in *both* runs.
2. **Critical errors:** fewest, 4 vs 7 for the baseline and 11 for `clarify`.
3. **Reliability:** best pooled pass^2 (76%) and pass^3 (70% vs 62%). A developer who retries gets a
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

### Sample and labels

- **Sample:** [results/m3-replication/human_review/](../results/m3-replication/human_review/README.md)
  is a random stratified sample of run B: 12 answers (3 per variant, seed 2026), 50 checklist items.
  It was drawn before any judge output was inspected, and variant names and verdicts are hidden.
- **Who labeled (provenance):** the labels were produced blind by an AI assistant from the blind
  sheet and the snapshot source, before `key.json` or the judgments were opened. They are stored
  separately (`items.assistant.csv`, `answers.assistant.csv`) and are **not** human labels.
- **Human review pending (#43):** the human label files `items.csv` / `answers.csv` stay blank. A team
  member should run `python scripts/human_review.py review results/m3-replication` for resumable blind
  entry, then `python scripts/human_review.py agreement results/m3-replication`. The latter validates
  sample completeness before reporting human agreement. See the review packet README for the rubric
  and provenance requirements. Assistant agreement does not complete #43's human-review criterion.

Command and full output:
`python scripts/human_review.py agreement results/m3-replication --labels assistant`
([agreement.assistant.md](../results/m3-replication/human_review/agreement.assistant.md)).

### Agreement

| measure | judge vs assistant labels |
|---|---|
| checklist items | **45/50 (90%)** |
| Cohen's kappa on items | 0.49 |
| critical-error flag | 11/12 |
| recommendation score (0–2), exact | 11/12 |
| task pass / fail (M2 rule) | 8/12 |
| mean absolute coverage gap | 0.10 |

**What the disagreements are:**

- **4 of 5 item disagreements:** the judge was stricter. It required every detail of a checklist
  fact, where the labels accepted the core point: `__attrs__` for pickling (A04), "a single Flask
  instance" (A05), `handle_exception` and blueprint teardown order (A10).
- **1 item:** the labels were stricter (A09 a).
- **The only critical-error disagreement (A01, `clarify` R11) is a labeling miss, not a judge error.**
  After unblinding we checked the judge's reason against `sessions.py:712-724`: `Session.send`
  extracts `r.history` cookies *before* `resolve_redirects` runs. The answer's claim of a post-redirect
  history sweep is therefore wrong, as the judge said.
- **Kappa is only moderate although raw agreement is 90%,** because 46 of 50 items are "covered". At
  that prevalence a few disagreements weigh heavily on kappa.
- **Pass/fail agrees on 8/12:** the item-level strictness pushes three answers just under the 0.75
  coverage line (A04, A09, A10), and A01 fails on the critical flag.

**Consequence for the comparison:**

- This small assistant-labeled sample does not establish equal judge bias across variants. Absolute
  scores and the ranking may be sensitive to grading decisions; the 8/12 pass/fail agreement makes
  that uncertainty material.
- The observed disagreements involve `agent` (A04, A10), `verify` (A05, A09) and `clarify` (A01),
  but none involves `callers`. That observation does not establish that the selection is unaffected
  across the full evaluation sample.
- A **human** label pass is still required by #43. Until it exists, we do not claim a human agreement
  rate or completed calibration. The M2 spot check is historical and is not reused as M3 evidence.
- Danil's purposive packet in [results/m3-eval/human_review/](../results/m3-eval/human_review/README.md)
  remains available for targeted analysis.

## 7. Limitations

- One $5.31144 judge reservation is unresolved (section 1).
- **Famous libraries:** M2 showed the model largely knows requests and flask, so results may not
  transfer to unfamiliar code.
- **One judge model,** also the strongest model in the project.
- **Two ledgers** must be combined for the $200 accounting.
- **Agreement labels are assistant labels,** not human ones (section 6); 12 answers is a small sample.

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
