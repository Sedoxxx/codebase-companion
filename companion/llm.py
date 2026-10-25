"""Thin wrapper around the OpenAI Responses API with retries and usage accounting."""

import json
import time
from dataclasses import dataclass, field

from dotenv import find_dotenv, load_dotenv
from openai import (
    APIConnectionError,
    APITimeoutError,
    InternalServerError,
    OpenAI,
    RateLimitError,
)

from .config import Settings, cost_usd

RETRYABLE = (RateLimitError, APITimeoutError, APIConnectionError, InternalServerError)


class LLMError(RuntimeError):
    """Raised when the API keeps failing after all retries."""


@dataclass
class ToolCall:
    call_id: str
    name: str
    arguments: str  # raw JSON string as returned by the model

    def parsed_args(self) -> dict:
        return json.loads(self.arguments or "{}")


@dataclass
class LLMResponse:
    text: str
    tool_calls: list[ToolCall]
    output_items: list[dict]  # items to append to the conversation as-is
    usage: dict
    cost_usd: float
    latency_s: float
    retries: int = 0
    events: list[dict] = field(default_factory=list)


_client = None


def get_client(settings: Settings) -> OpenAI:
    global _client
    if _client is None:
        # .env is searched from the current directory upwards
        load_dotenv(find_dotenv(usecwd=True))
        _client = OpenAI(timeout=settings.api_timeout_s, max_retries=0)
    return _client


def _usage_dict(usage) -> dict:
    if usage is None:
        return {"input_tokens": 0, "cached_tokens": 0, "output_tokens": 0, "reasoning_tokens": 0}
    in_details = getattr(usage, "input_tokens_details", None)
    out_details = getattr(usage, "output_tokens_details", None)
    return {
        "input_tokens": usage.input_tokens or 0,
        "cached_tokens": getattr(in_details, "cached_tokens", 0) or 0,
        "output_tokens": usage.output_tokens or 0,
        "reasoning_tokens": getattr(out_details, "reasoning_tokens", 0) or 0,
    }


def call_model(
    settings: Settings,
    instructions: str,
    input_items: list[dict],
    tools: list[dict] | None = None,
    tool_choice: str | dict = "auto",
    model: str | None = None,
    text_format: dict | None = None,
) -> LLMResponse:
    model = model or settings.model
    client = get_client(settings)
    kwargs = dict(
        model=model,
        instructions=instructions,
        input=input_items,
        reasoning={"effort": settings.reasoning_effort},
        store=False,
        include=["reasoning.encrypted_content"],
    )
    if tools:
        kwargs.update(tools=tools, tool_choice=tool_choice, parallel_tool_calls=False)
    if text_format:
        kwargs["text"] = {"format": text_format}

    events = []
    for attempt in range(settings.api_retries + 1):
        start = time.perf_counter()
        try:
            resp = client.responses.create(**kwargs)
            break
        except RETRYABLE as e:
            wait = 2 ** attempt * 2
            events.append({"action": "api_retry", "attempt": attempt + 1,
                           "error": f"{type(e).__name__}: {e}"[:300], "wait_s": wait})
            if attempt == settings.api_retries:
                raise LLMError(f"API failed after {attempt + 1} attempts: {e}") from e
            time.sleep(wait)
    latency = time.perf_counter() - start

    text_parts, calls, items = [], [], []
    for item in resp.output:
        d = item.model_dump(by_alias=True, exclude_none=True)
        if d.get("type") == "function_call":
            calls.append(ToolCall(d["call_id"], d["name"], d.get("arguments", "")))
            # keep only the fields the API accepts back as input
            d = {k: d[k] for k in ("type", "call_id", "name", "arguments") if k in d}
        elif d.get("type") == "message":
            for part in d.get("content", []):
                if part.get("type") == "output_text":
                    text_parts.append(part.get("text", ""))
            d = {"role": "assistant", "content": "".join(
                p.get("text", "") for p in d.get("content", []) if p.get("type") == "output_text")}
        elif d.get("type") == "reasoning":
            d = {k: d[k] for k in ("type", "id", "summary", "encrypted_content") if k in d}
        items.append(d)

    usage = _usage_dict(resp.usage)
    cost = cost_usd(model, usage["input_tokens"], usage["cached_tokens"], usage["output_tokens"])
    return LLMResponse(
        text="".join(text_parts).strip(),
        tool_calls=calls,
        output_items=items,
        usage=usage,
        cost_usd=cost,
        latency_s=round(latency, 3),
        retries=len(events),
        events=events,
    )
