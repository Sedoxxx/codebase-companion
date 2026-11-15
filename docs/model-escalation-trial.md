# Stronger-model development trial (#14)

This plan precedes new measurements. Test whether stronger-model investigation can
improve cost per correct answer on fixed D01–D03 without losing baseline-supported
facts, lowering recommendation completeness, or adding critical errors. D02 and
D03 previously exposed incorrect execution-error and exception-trap statements;
D01 is a control. These familiar development tasks are not held-out validation.

Reuse the existing Luna `agent` answers from `work/evidence-memory-dev-20261115`,
fingerprint `0f25b2dc66ed40c9e10cd95be3bfafefc04e51b50adc0db0d48b22526f056161`.
Their independently source-audited result was 1/3 M2 passes, $0.005216670 settled
agent cost. Baseline commit is `0ecba9cfa59b6aed6740a575eeb0d716dacb1724`.
The candidate uses exactly that source, data, task, prompt and settings capture,
changing only the actor from Luna to the already supported `gpt-6.1-sol`.
No baseline rerun, paid judge, prompt tuning or automatic escalation is planned.

`scripts/trial_model_escalation.py` calls the existing evaluator three times in one
process and shared launch: D01 smoke, then D02 and D03. A partial/error result,
invalid citation/localization, unresolved own reservation or reaching $1 settled
study spend stops expansion. The default guarded $10 process ceiling and shared
$200 ledger remain unchanged. The $1 study threshold is operational and checked
between tasks; the controller's conservative request reservation remains $5.31144.
The coordinator must monitor within-task spend and preserve uncertain charges.

Before dispatch, verify the pinned runtime imports its own `companion`, read
`docs/BUDGET.md`, inspect the sole ledger and record script SHA-256. Set the key
through the user-approved Keychain command without printing it. From the pinned
checkout, use its module path and the script's absolute path:

```sh
PYTHONPATH=. python /path/to/feature/scripts/trial_model_escalation.py \
  --baseline /path/to/work/evidence-memory-dev-20261115 \
  --out /path/to/new-output
```

After the completed study, independently source-audit checklist coverage, evidence,
critical errors and recommendation 0–2 for each answer. These are agent assessments,
not human agreement. Retain every failed attempt, usage and settled charge; unknown
cost or quality prevents promotion. Compare total candidate cost per correct answer
with the baseline's $0.005216670, requiring all per-task quality tolerances above.
Zero correct answers means undefined cost per correct answer. Report individual
regressions and the three-task, single-repetition uncertainty. If the stronger model
does not satisfy both quality and cost criteria, retain Luna and leave routing off.
