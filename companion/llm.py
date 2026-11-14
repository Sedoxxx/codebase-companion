"""Thin wrapper around the OpenAI Responses API with retries and usage accounting."""

import json
import copy
import math
import os
import sqlite3
import random
import re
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

from .config import Settings
from .budget import BudgetError, Ledger, SCALE, report
from .privacy import DEFAULT_POLICY, sanitize_api_items

RETRYABLE = (RateLimitError, APITimeoutError, APIConnectionError, InternalServerError)


class LLMError(RuntimeError):
    """Expected API failure, with safe messages and controller events."""

    def __init__(self, message: str, *, retryable: bool = True, events: list | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.events = events if events is not None else []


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


def stop_reason(error: LLMError) -> str:
    if isinstance(error, InvestigationCancelled):
        return "cancelled"
    if isinstance(error, DeadlineExceeded):
        return "wall_time"
    return "api_error"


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
    if os.environ.get('OPENAI_BASE_URL', 'https://api.openai.com/v1').rstrip('/') != 'https://api.openai.com/v1':
        raise LLMError('Custom/regional endpoints require verified budget pricing', retryable=False)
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


def _usage_dict(usage, *, all_writes_30m=False) -> dict:
    if usage is None:
        raise BudgetError('missing usage; charge remains reserved')
    details = getattr(usage, 'input_tokens_details', None)
    output = getattr(usage, 'output_tokens_details', None)
    values = {
        'input_tokens': getattr(usage, 'input_tokens', None),
        'cached_tokens': getattr(details, 'cached_tokens', None),
        'cache_write_tokens': getattr(details, 'cache_write_tokens', None),
        'output_tokens': getattr(usage, 'output_tokens', None),
        'reasoning_tokens': getattr(output, 'reasoning_tokens', None),
    }
    total = getattr(usage, 'total_tokens', None)
    if any(type(v) is not int or v < 0 for v in values.values()):
        raise BudgetError('incomplete usage; charge remains reserved')
    if type(total) is not int or total != values['input_tokens'] + values['output_tokens']:
        raise BudgetError('inconsistent total usage; charge remains reserved')
    writes = getattr(details, 'cache_write_tokens_details', None)
    if writes is None:
        if values['cache_write_tokens'] and not all_writes_30m:
            raise BudgetError('unverified cache lifetime; charge remains reserved')
    else:
        if isinstance(writes, dict):
            short, long = writes.get('ttl_30m_tokens'), writes.get('ttl_12h_tokens')
        else:
            short = getattr(writes, 'ttl_30m_tokens', None)
            long = getattr(writes, 'ttl_12h_tokens', None)
        if (type(short) is not int or type(long) is not int
                or short != values['cache_write_tokens'] or long != 0):
            short_info = str(short) if type(short) is int and 0 <= short <= values['input_tokens'] else 'missing_or_invalid'
            long_info = str(long) if type(long) is int and 0 <= long <= values['input_tokens'] else 'missing_or_invalid'
            raise BudgetError(f'unverified cache lifetime (writes={values["cache_write_tokens"]}, '
                              f'30m={short_info}, 12h={long_info}); charge remains reserved')
    return values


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


def _api_error_message(error: OpenAIError) -> str:
    summary = f"{type(error).__name__} (status {getattr(error, 'status_code', None)})"
    body = getattr(error, 'body', None)
    if not isinstance(body, dict):
        return summary
    detail = body.get('error', body)
    message = detail.get('message') if isinstance(detail, dict) else None
    if not isinstance(message, str):
        return summary
    # Read only the provider's message, never the SDK's request/body representation.
    for name, value in os.environ.items():
        if len(value) >= 4 and re.search(r'KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|AUTH', name, re.I):
            message = message.replace(value, '[REDACTED]')
    message = DEFAULT_POLICY.sanitize_text(message)
    message = re.sub(r'\bBearer\s+[^\s\'\"<>,;]+', 'Bearer [REDACTED]', message, flags=re.I)
    message = re.sub(r'\bsk-[A-Za-z0-9_-]+', '[REDACTED]', message)
    message = re.sub(
        r'(\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|token|password|secret|authorization)'
        r'[\'\"]?\s*[:=]\s*)(?:\"[^\"]*\"|\'[^\']*\'|[^\s,;}]+)',
        r'\1[REDACTED]', message, flags=re.I)
    return f"{summary}: {' '.join(message.split())[:500]}"


def _record_uncertain(ledger: Ledger, reservation: str, events: list) -> None:
    ledger.uncertain(reservation)
    row = next((r for r in ledger.status()['unsettled'] if r['id'] == reservation), None)
    events.append({'action': 'budget_uncertain', 'reservation_id': reservation,
                   'reserved_usd': row['reserved_n'] / SCALE if row else None})


def budget_diagnostics(events: list[dict]) -> dict:
    settled = [e for e in events if e.get('action') == 'budget_settled']
    uncertain = {e['reservation_id']: e.get('reserved_usd') for e in events
                 if e.get('action') == 'budget_uncertain'}
    reserved = None
    if (settled or uncertain) and all(v is not None for v in uncertain.values()):
        reserved = sum(uncertain.values())
    return {'settled_cost_usd': sum(e['cost_usd'] for e in settled) if settled or uncertain else None,
            'reserved_usd': reserved,
            'uncertain_reservations': list(uncertain)}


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
        service_tier="default",
        prompt_cache_options={"ttl": "30m"},
        include=["reasoning.encrypted_content"],
    )
    if tools:
        kwargs.update(tools=tools, tool_choice=tool_choice, parallel_tool_calls=False)
    if text_format:
        kwargs["text"] = {"format": text_format}
    kwargs = copy.deepcopy(kwargs)

    events = []
    start = time.perf_counter()
    owned = False
    client = None
    ledger = None
    reservation = None
    try:
        if deadline is not None and time.perf_counter() >= deadline:
            raise DeadlineExceeded("investigation deadline reached", retryable=False)
        if kwargs.get('prompt_cache_options') != {'ttl': '30m'}:
            raise BudgetError('unverified request cache lifetime')
        pending = [kwargs]
        while pending:
            value = pending.pop()
            if isinstance(value, dict):
                if 'prompt_cache_breakpoint' in value:
                    breakpoint = value['prompt_cache_breakpoint']
                    if not isinstance(breakpoint, dict) or breakpoint.get('ttl', '30m') != '30m':
                        raise BudgetError('unverified request cache lifetime')
                pending.extend(value.values())
            elif isinstance(value, list):
                pending.extend(value)
            elif not isinstance(value, (str, int, float, bool, type(None))):
                raise BudgetError('unverified request cache lifetime')
        holder = _session_client.get()
        if holder is None:
            client, owned = get_client(settings), True
        else:
            if 'client' not in holder:
                holder['client'] = get_client(settings)
            client = holder['client']
        if any(t.get('type') != 'function' for t in kwargs.get('tools', [])):
            raise BudgetError('built-in paid tools are not covered by the budget policy')
        ledger = Ledger()
        report(ledger)
        for attempt in range(settings.api_retries + 1):
            _check_cancelled()
            remaining = deadline - time.perf_counter() if deadline is not None else settings.api_timeout_s
            if remaining <= 0:
                raise DeadlineExceeded("investigation deadline reached", retryable=False, events=events)
            reservation = ledger.reserve(model, settings.max_output_tokens)
            try:
                resp = client.responses.create(**kwargs, timeout=min(settings.api_timeout_s, remaining))
                if getattr(resp, 'service_tier', None) != 'default':
                    raise BudgetError('unverified response service tier; charge remains reserved')
                usage = _usage_dict(resp.usage, all_writes_30m=True)
                if usage['output_tokens'] > settings.max_output_tokens:
                    raise BudgetError('usage exceeds request limit; charge remains reserved')
                cost = ledger.settle(reservation, usage, getattr(resp, 'id', None))
                events.append({'action': 'budget_settled', 'reservation_id': reservation,
                               'usage': usage, 'cost_usd': cost,
                               'pricing_version': ledger.status(details=False)['pricing_version']})
                reservation = None
                report(ledger)
                break
            except APIError as e:
                # Timeouts/failed requests may have been billed. Never silently refund.
                _record_uncertain(ledger, reservation, events)
                report(ledger)
                reservation = None
                status = getattr(e, 'status_code', 0) or 0
                retryable = isinstance(e, RETRYABLE) or status in {408, 409} or status >= 500
                if getattr(e, 'code', None) in {'insufficient_quota', 'billing_hard_limit_reached'}:
                    retryable = False
                message = _api_error_message(e)
                if not retryable or attempt == settings.api_retries:
                    raise LLMError(message, retryable=retryable, events=events) from e
                wait = retry_delay(e, attempt)
                remaining = deadline - time.perf_counter() if deadline is not None else float('inf')
                if wait >= remaining:
                    raise DeadlineExceeded(f"deadline prevents another API retry: {message}", retryable=False,
                                           events=events) from e
                events.append({"action": "api_retry", "attempt": attempt + 1,
                               "error": message, "wait_s": wait})
                cancellation = _cancellation.get()
                if cancellation is None:
                    time.sleep(wait)
                elif cancellation.wait(wait):
                    _check_cancelled()
    except InvestigationCancelled as e:
        e.events = events
        raise
    except (BudgetError, sqlite3.Error, OSError) as e:
        raise LLMError(f'budget_stop: {type(e).__name__}: {e}', retryable=False, events=events) from e
    except OpenAIError as e:
        raise LLMError(_api_error_message(e), retryable=False, events=events) from e
    finally:
        try:
            if reservation is not None and ledger is not None:
                _record_uncertain(ledger, reservation, events)
                report(ledger)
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

    return LLMResponse(
        text="".join(text_parts).strip(),
        tool_calls=calls,
        output_items=items,
        usage=usage,
        cost_usd=cost,
        latency_s=round(latency, 3),
        retries=sum(e.get("action") == "api_retry" for e in events),
        events=events,
    )
