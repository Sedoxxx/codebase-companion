# Task-scoped evidence memory (#11)

`--system agent_memory` enables an optional investigation mode. It is not a preregistered M3 variant and does not change the default agent, M3 systems or default evaluation sample. The existing task-level `evidence` spans and citation gate remain the source of truth for what was observed.

The model may call `update_memory` with replacement lists of open questions and claims. Each claim must contain at least one valid citation whose entire range was observed in this run; an invalid or unseen citation rejects the whole update. This check establishes a link to observed source, not that the prose is semantically supported. The model decides when a question is resolved; the controller does not infer resolution from reading a file. `memory_updated` controller events retain the current lists, and the result includes those lists and inspected spans for the current task only. Normal trace privacy and retention controls apply.

Exact repeated successful `search` and `read_lines` calls do not execute again in this mode. The response refers to the previous observation, which stays in the model history; inspected spans and citation eligibility remain available. Different or partially overlapping ranges still execute. Errors are not cached. These are immutable snapshot observations, not cross-run memory. The model may still choose to make a repeated call, which counts against the tool-call limit.

```sh
python -m companion run D01 --system agent_memory
python -m companion ask 'How is retry behavior configured?' --repo requests --system agent_memory
```

`agent_memory` has its own prompt version in traces and experiment fingerprints. `python -m pytest -q tests/test_evidence_memory.py` uses mocked responses and does not call a provider. It verifies the mechanics, not whether a model asks useful questions, improves actionability, reduces billed input tokens or avoids losing necessary evidence. A paired fixed-task live evaluation and manual actionability review remain open; use the shared budget and M3 separation rules before any paid experiment.
