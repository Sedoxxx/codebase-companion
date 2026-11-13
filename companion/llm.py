"""Thin wrapper around the OpenAI Responses API with retries and usage accounting."""

import json
import math
import random
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from dataclasses import dataclass, field
from contextlib import contextmanager
from contextvars import ContextVar

from dotenv import find_dotenv, load_dotenv
from openai import (
    APIError,
    OpenAIError,
    APIConnectionError,
    APITimeoutError,
    InternalServerError,
    OpenAI,
    RateLimitError,
)

from .config import Settings, cost_usd
from .privacy import DEFAULT_POLICY, sanitize_api_items

RETRYABLE = (RateLimitError, APITimeoutError, APIConnectionError, InternalServerError)


class LLMError(RuntimeError):
    """Expected API failure, with safe messages and controller events."""

    def __init__(self, message: str, *, retryable: bool = True, events: list | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.events = events or []


class DeadlineExceeded(LLMError):
    pass


class InvestigationCancelled(LLMError):
    pass


_cancellation: ContextVar = ContextVar("investigation_cancellation", default=None)


@contextmanager
def cancellation_scope(event):
    token = _cancellation.set(event)
    try:
        yield
    finally:
        _cancellation.reset(token)


def _check_cancelled():
    event = _cancellation.get()
    if event is not None and event.is_set():
        raise InvestigationCancelled("investigation cancelled", retryable=False)


class ToolArgumentsError(ValueError):
    pass


@dataclass
class ToolCall:
    call_id: str
    name: str
    arguments: str  # raw JSON string as returned by the model

    def parsed_args(self) -> dict:
        try:
            args = json.loads(self.arguments or "{}")
        except (json.JSONDecodeError, TypeError) as e:
            raise ToolArgumentsError("arguments must be a JSON object") from e
        if not isinstance(args, dict):
            raise ToolArgumentsError("arguments must be a JSON object")
        from .tools import TOOL_SCHEMAS
        schema = next((s['parameters'] for s in TOOL_SCHEMAS if s['name'] == self.name), None)
        if schema:
            props = schema['properties']
            if set(args) - set(props) or set(schema['required']) - set(args):
                raise ToolArgumentsError("unexpected or missing tool arguments")
            for key, value in args.items():
                spec = props[key]
                types = spec['type'] if isinstance(spec['type'], list) else [spec['type']]
                valid = any((t == 'null' and value is None) or
                            (t == 'string' and isinstance(value, str)) or
                            (t == 'integer' and type(value) is int) or
                            (t == 'array' and isinstance(value, list) and
                             all(isinstance(x, str) for x in value)) for t in types)
                if not valid or ('enum' in spec and value not in spec['enum']):
                    raise ToolArgumentsError(f"invalid value for {key}")
        return args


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


_session_client: ContextVar = ContextVar("model_client", default=None)


def get_client(settings: Settings) -> OpenAI:
    load_dotenv(find_dotenv(usecwd=True))
    return OpenAI(timeout=settings.api_timeout_s, max_retries=0)


@contextmanager
def client_session(settings: Settings):
    """Reuse one lazily created client per investigation/worker, then close it."""
    holder = {}
    token = _session_client.set(holder)
    try:
        yield
    finally:
        _session_client.reset(token)
        if holder.get('client') is not None:
            holder['client'].close()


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


def retry_delay(error: APIError, attempt: int) -> float:
    """Respect server delay, otherwise use exponential backoff with jitter."""
    headers = getattr(getattr(error, 'response', None), 'headers', {})
    raw = headers.get('retry-after')
    if raw is not None:
        try:
            value = float(raw)
        except ValueError:
            try:
                value = (parsedate_to_datetime(raw) - datetime.now(timezone.utc)).total_seconds()
            except (ValueError, TypeError, OverflowError):
                value = -1
        if math.isfinite(value) and value >= 0:
            return value
    return min(30, 2 ** attempt * 2) * random.uniform(0.5, 1.0)


def call_model(
    settings: Settings,
    instructions: str,
    input_items: list[dict],
    tools: list[dict] | None = None,
    tool_choice: str | dict = "auto",
    model: str | None = None,
    text_format: dict | None = None,
    deadline: float | None = None,
) -> LLMResponse:
    _check_cancelled()
    model = model or settings.model
    kwargs = dict(
        max_output_tokens=settings.max_output_tokens,
        model=model,
        instructions=DEFAULT_POLICY.sanitize_text(instructions),
        input=sanitize_api_items(input_items),
        reasoning={"effort": settings.reasoning_effort},
        store=False,
        include=["reasoning.encrypted_content"],
    )
    if tools:
        kwargs.update(tools=tools, tool_choice=tool_choice, parallel_tool_calls=False)
    if text_format:
        kwargs["text"] = {"format": text_format}

    events = []
    start = time.perf_counter()
    owned = False
    client = None
    try:
        if deadline is not None and time.perf_counter() >= deadline:
            raise DeadlineExceeded("investigation deadline reached", retryable=False)
        holder = _session_client.get()
        if holder is None:
            client, owned = get_client(settings), True
        else:
            if 'client' not in holder:
                holder['client'] = get_client(settings)
            client = holder['client']
        for attempt in range(settings.api_retries + 1):
            _check_cancelled()
            remaining = deadline - time.perf_counter() if deadline is not None else settings.api_timeout_s
            if remaining <= 0:
                raise DeadlineExceeded("investigation deadline reached", retryable=False, events=events)
            try:
                resp = client.responses.create(**kwargs, timeout=min(settings.api_timeout_s, remaining))
                break
            except APIError as e:
                status = getattr(e, 'status_code', 0) or 0
                retryable = isinstance(e, RETRYABLE) or status in {408, 409} or status >= 500
                if getattr(e, 'code', None) in {'insufficient_quota', 'billing_hard_limit_reached'}:
                    retryable = False
                # SDK exception strings may contain request data or credentials; do not log them.
                message = f"{type(e).__name__} (status {getattr(e, 'status_code', None)})"
                if not retryable or attempt == settings.api_retries:
                    raise LLMError(message, retryable=retryable, events=events) from e
                wait = retry_delay(e, attempt)
                remaining = deadline - time.perf_counter() if deadline is not None else float('inf')
                if wait >= remaining:
                    raise DeadlineExceeded("deadline prevents another API retry", retryable=False,
                                           events=events) from e
                events.append({"action": "api_retry", "attempt": attempt + 1,
                               "error": message, "wait_s": wait})
                cancellation = _cancellation.get()
                if cancellation is None:
                    time.sleep(wait)
                elif cancellation.wait(wait):
                    _check_cancelled()
    except OpenAIError as e:
        raise LLMError(type(e).__name__, retryable=False, events=events) from e
    finally:
        if owned and client is not None:
            client.close()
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
