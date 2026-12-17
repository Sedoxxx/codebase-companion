# Telemetry for codebase-companion

I reran your code at commit `995e35e` unchanged: `eval --live` on the frozen 24-task M2 sample for `agent`, `callers`, `clarify` and `verify`, 3 times each, with `gpt-6-luna`, then your judge on the same output (your `gpt-6.1-sol` judge code, called through Codex CLI instead of the API, so pass rates can differ slightly from yours). Before the run, a separate script replaced some of your functions in memory (`worker._investigate` for the run itself, `call_model` for model calls, plus your tool calls and decisions) with versions that call your original code and also record what happened; because your agents run in worker processes, this was done inside each worker through the `_target=` argument of `run_cancellable`. Every model call, tool call, decision and judge call became one line in the files below, and all lines of one run share a `trace_id`.

## Files

- `traces_instructor_reruns.jsonl.gz`: 288 reruns (24 tasks × 4 systems × 3), with judge results.
- `traces_replays.jsonl.gz`: 40 replays, where the exact conversation from your replication run was cut at one decision point and sent to the model again 5 times.

## Viewing the traces in Phoenix

The traces are meant to be viewed in Phoenix, an open-source UI for OpenTelemetry traces of LLM apps. Install it with `pip install arize-phoenix`, start it with `phoenix serve` and open http://localhost:6006 in the browser. Phoenix receives spans over OTLP at http://localhost:6006/v1/traces: read each file line by line, turn each line into an OTLP span with the same ids, times and attributes, and post them there, one Phoenix project per file. Every run then appears as one trace: the `run` span carries the ticket, system and pass result, and under it you can step through each model call with its prompt, token counts and cost, each tool call and each decision in the order they happened.

## Example: recording your own model calls

Run this inside the worker process before the investigation starts; every model call is then written to `llm_calls.jsonl`. `agent.py` imports `call_model` by name, so it is replaced in both places.

```python
import json
from companion import llm, agent

original_call_model = llm.call_model

def call_model_logged(settings, instructions, input_items, **kwargs):
    response = original_call_model(settings, instructions, input_items, **kwargs)
    usage = response.usage or {}
    with open("llm_calls.jsonl", "a") as f:
        f.write(json.dumps({
            "model": settings.model,
            "input_tokens": usage.get("input_tokens", 0),
            "output_tokens": usage.get("output_tokens", 0),
            "cost_usd": float(response.cost_usd or 0),
        }) + "\n")
    return response

llm.call_model = call_model_logged
agent.call_model = call_model_logged
# now run the investigation (worker._investigate)
```
