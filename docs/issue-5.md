# Answer contract v1 (issue #5)

The opt-in `agent_contract` mode requests one of three answerability decisions in the answer and maps
its existing finish status to an additive result and final-trace field:

| finish.status | result.answerability |
| --- | --- |
| complete | answerable |
| needs_clarification | needs_clarification |
| partial | insufficient_evidence |

Existing status values and finish payloads remain compatible. Infrastructure
fallbacks remain partial. Prompt version is `w1-answer-contract-v1`.

The prompt requires concrete caller/configuration/change steps, including setup
and registration, plus current behavior, cited evidence and unresolved assumptions.
A clarification must identify a missing requirement that changes the recommendation.
The runtime invokes the developer callback at most once per investigation. Empty,
whitespace-only, absent, or default no-information replies do not count as evidence;
a later complete finish is downgraded to needs_clarification and annotated. A useful
reply permits a complete finish. Other status and citation downgrades still apply.

Citation checks establish path/range validity and whether lines were observed.
They do not establish semantic support or completeness. The R05 paired regression
candidates in `tests/test_answer_contract.py` illustrate this: both have valid,
observed citations, but only one explains mounting the custom HTTPAdapter and using
the configured Session. This is a disclosed historical regression, not new holdout
evidence. The existing frozen R05 checklist already requires Session.mount.

Validation performed on 2026-10-27:

```
python -m pytest -q tests/test_answer_contract.py tests/test_agent_loop.py tests/test_tools.py tests/test_safety.py
47 passed in 0.85s
```

Tests use scripted model responses and make no API calls. They verify callback
bounds, state/status handling, citation behavior and preservation of a supplied
complete R05 answer. They do not prove that the model asks relevant questions or
produces semantically complete recommendations. The model's answerability decision
is expressed through status; runtime does not independently classify semantics or
verify that all prose sections are complete. A hosted development evaluation and
manual semantic review remain necessary for those acceptance criteria. Baseline
protocol/versioning and metric changes belong to issue #4; historical artifacts are
unchanged. No new held-out scores or claims of quality improvement are made.

## Usage

Use `--system agent_contract` with `run`, `ask`, or explicitly in `eval` to enable this answer contract. The default `agent`, ranked mode, M2 baselines and default evaluation retain their original prompts, schemas and clarification behavior. This optional mode is distinct from the preregistered M3 variants. The trace records the selected system and its prompt version.
