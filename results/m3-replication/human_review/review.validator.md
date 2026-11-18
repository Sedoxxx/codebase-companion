# Source-based review — 19 November 2026

Completed all 12 sampled answers and all 50 checklist items against the committed requests/flask
snapshot source. Labels were frozen before running the agreement command in this review pass.

Reviewer identity, prior exposure, method and frozen-label hashes are recorded in
[provenance.validator.json](provenance.validator.json). Existing label edits were preserved.

Files:

- `items.validator.csv`: 50 checklist verdicts, each with source-based rationale.
- `answers.validator.csv`: 12 critical-error and recommendation verdicts, with rationale.
- `provenance.validator.json`: prior exposure, method and frozen-label hashes.
- `agreement.validator.md` / `.json`: comparison against the original saved judge.

## Agreement with the original judge

| Dimension | Agreement |
|---|---:|
| Checklist items | 48/50 (96%) |
| Cohen's kappa on checklist items | 0.83 |
| Critical-error flag | 12/12 |
| Recommendation score, exact | 10/12 |
| Pass/fail under the M2 rule | 11/12 |
| Mean absolute coverage gap | 0.04 |

This is descriptive agreement on 12 answers. The review conditions differ from the earlier pass, so
the higher agreement does not establish better calibration, equal grading bias across variants or
the validity of the overall winner.

## Material findings

- **A01: real cookie-history execution-order error.** `Session.send` processes any history supplied
  by response hooks and the initial response at `sessions.py:712-718`, before following redirects at
  `720-724`. Redirect history is assigned later at `730-734`. The answer incorrectly describes the
  history cookie extraction as occurring after the redirect generator. Marked critical, agreeing
  with the original judge. Checklist item a is marked uncovered despite the judge accepting it:
  mentioning the extraction call does not correct the reversed execution order.
- **A04: substantive but incomplete timeout proposal.** The answer explicitly locates initialization
  in `Session.__init__`, so the core of item b is covered. It does not cover adding the attribute to
  `__attrs__` for pickling (`sessions.py:375-388,810-818`), or the `Session.send` default path. Item c
  remains uncovered and the recommendation gets 1/2. The core-point interpretation changes this
  answer from the judge's fail to a pass (coverage .50 → .75); this is a rubric sensitivity, not a
  correction of the original experiment's stored judgment.
- **A02:** the explanation omits that the application must call `from_prefixed_env`; item d remains
  uncovered. The nested-setting example is actionable, so recommendation is 2 rather than judge 1.
- **A05:** the discovery explanation omits the single arbitrary-named Flask-instance branch in
  `cli.py:54-64`; item d is uncovered. Its answer to the factory-argument question is otherwise right.
- **A10:** the main teardown ordering is correct, but it omits `handle_exception`, session opening /
  URL matching during push, and blueprint-before-app / reversed registration ordering. Items a, b
  and d are uncovered; coverage is .40 and the answer fails the M2 threshold.
- **A07/A09:** both identify the environment/timeout boundary but leave the concrete parsing and
  precedence policy unresolved. Recommendation is 1/2. The review does not assume that the
  conditional developer reply was actually delivered to the agent.
- **A08: checklist wording caveat.** The gold says `Session.send` only calls `resolve_redirects` when
  redirects are enabled. In fact the disabled path also invokes it with `yield_requests=True` to
  prepare `Response.next` (`sessions.py:736-745`), without sending the follow-up. The answer's
  description of actual redirect following is correct. The frozen checklist and judge rows were
  not changed; this caveat should inform interpretation.

## Reproduce the comparison offline

```bash
python scripts/human_review.py agreement results/m3-replication --labels validator
```

The comparison uses `label_set=validator`; its provenance is linked above. Original evaluation
judgments and headline results are unchanged. The [M3 closeout](../../../docs/M3-closeout.md) tracks
the remaining acceptance and publication steps.
