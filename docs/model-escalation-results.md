# Stronger-model development result

Keep the default Luna model and leave automatic escalation off. Sol passed all
three independently source-audited development answers, but cost per correct answer
was about **8.65 times** the baseline, failing the [predeclared cost gate](model-escalation-trial.md).
This is three familiar tasks and one repetition, not evidence about general quality
or a production routing policy.

The trial reused the existing Luna baseline from the [memory study](evidence-memory-dev-results.md),
without rerunning it. Candidate and baseline used source commit
`0ecba9cfa59b6aed6740a575eeb0d716dacb1724`, identical task/snapshot/prompt/settings
hashes, except actor model: `gpt-6.1-sol` replaced `gpt-6-luna`. Both used low
reasoning effort and the original investigation limits. The [study record](../results/model-escalation-dev/study.json)
pins the baseline fingerprint and script hash; per-task configs and
[exact answers/metrics](../results/model-escalation-dev/answers-and-metrics.jsonl)
retain the actual fingerprints and original trace SHA-256 values. No prompts or
raw source observations are published, and no paid model judge was requested.

| Task | Luna input | Sol input | Luna settled cost | Sol settled cost | Agent-assessed M2 pass, Luna / Sol |
|---|---:|---:|---:|---:|---|
| D01 | 23,429 | 40,147 | $0.001433155 | $0.032665600 | yes / yes |
| D02 | 15,491 | 37,697 | $0.001285825 | $0.037070200 | no / yes |
| D03 | 73,007 | 131,100 | $0.002497690 | $0.065576000 | no / yes |
| Total | 111,927 | 208,944 | $0.005216670 | $0.135311800 | 1/3 / 3/3 |

Cost per correct answer is total executed cohort cost divided by successful answers:
$0.005216670 for Luna versus $0.045103933 for Sol. There were no failed candidate
attempts or unresolved candidate charges. Even before quality assessment, the
candidate's best possible three successes could not meet the cost gate. Its total
cost was 25.94 times the baseline; higher usage and different model prices both
contribute, so this comparison does not isolate a single cause. Sol used 40 model
calls, 37 tool calls, 208,944 input tokens (180,083 cached), 4,757 output tokens,
and 136.82 seconds summed investigation latency. These single-run latencies are
not a controlled performance benchmark.

## Independent source assessment

A separate coding agent audited the existing checklist and cited source against
original observed spans. This is agent assessment, not human annotation, human
agreement or a new automated M2-judge run. It found full checklist coverage,
recommendation score 2, localization 1, valid fully observed citations and no
identified critical error for all three candidate answers. The source assessment
is recorded [separately](../results/model-escalation-dev/source-assessment.json);
no exhaustive numerical claim-precision score is asserted.

D02 correctly states that file execution is inside `from_pyfile`'s `OSError`
handler, and that the app's config root can be instance-relative
(`config.py:210-219`, `sansio/app.py:482-496`). D03 preserves registered-handler
handling when HTTP exceptions are trapped (`app.py:764-772`), traces code/scope/MRO
handler precedence and marks Werkzeug internals as outside the captured source.
These correct qualifications address the two previously identified baseline
critical errors. D01 correctly qualifies per-request overrides, `None` header
removal and already prepared requests. No baseline-covered necessary checklist
fact or recommendation was lost in these three pairs, but the improvement may
reflect run-to-run variation; it does not establish a reliable escalation trigger.

## Runtime and accounting

The existing evaluator ran serially in one process, first D01, then D02 and D03
after the smoke's completion and accounting checks. The launch
`61a61fc3bb9a42cfabf5dd6ea60e7bba` settled **$0.1353118 across 40 guarded calls**,
with zero reserved. It stayed under the operational $1 study threshold; the shared
$200 allocation and default $10 process ceiling were unchanged. Recorded runtime
pricing is `2026-10-27-standard-30m-149847ab8ae4`; charges are controller estimates,
not an invoice. The [accounting snapshot](../results/model-escalation-dev/accounting.json)
is historical and includes concurrent M3 usage; global differences are not assigned
to this study.

Existing runtime `Settings` already bound model/tool calls, repository context and
wall time, with explicit stop reasons. Guarded `call_model` already records usage,
cache reads/writes, pricing versions and settled charges, and stops before an
unsupported model or insufficient reservation dispatches. The ordinary single-run
CLI shares the launch ceiling; evaluation workers share one process ceiling, not
a separate dollar budget per task. The manual `--model` option remains available,
but automatic escalation was not enabled. The unreferenced old `config.PRICES` and
`config.cost_usd` helper were removed because they duplicated pricing and returned
zero for unknown models; the guarded controller remains the pricing authority.
