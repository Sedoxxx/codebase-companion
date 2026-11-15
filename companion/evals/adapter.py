"""Pure native-event adapter, with privacy before validation and serialization."""
import hashlib
import json
import math
import re

from pydantic import ValidationError

from companion.privacy import DEFAULT_POLICY
from .schema import IngestionReject, NativeEvent

# No arbitrary nested native dictionaries reach default metadata storage.
_SCALARS = {
    'task_id': str, 'system': str, 'model': str, 'snapshot': str,
    'attempt_id': str, 'retry_of': str, 'experiment_id': str,
    'fingerprint': str, 'config_hash': str, 'source_hash': str,
    'task_hash': str, 'prompt_hash': str, 'snapshot_hash': str,
    'repetition_id': str, 'attempt_number': int,
    'step': int, 'model_call': int, 'input_items': int, 'tool': str,
    'ok': bool, 'chars': int, 'new_lines': int, 'new_evidence': bool,
    'no_progress_streak': int, 'latency_s': (int, float),
    'status': str, 'stop_reason': str, 'error_kind': str,
    'parent_model_call_id': str, 'tool_call_id': str,
}
_USAGE = {'input_tokens', 'cached_tokens', 'output_tokens', 'reasoning_tokens', 'cache_write_tokens'}
_RESERVED = {'seq', 'ts', 'event', 'run_id', 'schema_version', 'synthetic'}


def finite_number(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def canonical_argument_hash(args) -> str:
    """SHA-256 over canonical JSON of redacted arguments, never original secrets."""
    clean = DEFAULT_POLICY.sanitize_value(args)
    return hashlib.sha256(json.dumps(clean, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def adapt_native(raw: dict, *, attempt_id: str | None = None, retain_text: bool = False) -> NativeEvent:
    clean = DEFAULT_POLICY.sanitize_value(raw)
    if not isinstance(clean, dict):
        raise ValueError('native event must be an object')
    if clean.get('schema_version', 1) != 1:
        raise ValueError('unsupported native event version')
    identity = attempt_id or clean.get('attempt_id') or clean.get('run_id')
    if not isinstance(identity, str) or not identity:
        raise ValueError('missing attempt identity')
    identity = DEFAULT_POLICY.sanitize_text(identity)
    metadata = {k: v for k, v in clean.items() if k in _SCALARS and type(v) in (
        _SCALARS[k] if isinstance(_SCALARS[k], tuple) else (_SCALARS[k],))}
    if isinstance(clean.get('usage'), dict):
        metadata['usage'] = {k: v for k, v in clean['usage'].items()
                             if k in _USAGE and (v is None or type(v) is int and v >= 0)}
        metadata['usage_unknown_fields'] = sorted(canonical_argument_hash(k) for k in set(clean['usage']) - _USAGE)
    metadata['unknown_legacy'] = {k: 'not instrumented in native event' for k in
        ('parent_model_call_id', 'duration_s', 'ttft_s') if k not in clean}
    if clean.get('usage') is None:
        metadata['usage_unknown_reason'] = 'native usage absent'
    # Only fixed accounting actions and bounded numeric values survive the privacy boundary.
    action = clean.get('action')
    if clean.get('event') == 'controller' and isinstance(action, str) and action in {'budget_settled', 'budget_uncertain'}:
        metadata['accounting_action'] = action
        reservation = clean.get('reservation_id')
        if isinstance(reservation, str) and 0 < len(reservation) <= 160:
            metadata['reservation_ref'] = canonical_argument_hash(reservation)
        version = clean.get('pricing_version')
        if isinstance(version, str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', version):
            metadata['accounting_pricing_version'] = version
        reserved = clean.get('reserved_usd')
        if (type(reserved) is int or type(reserved) is float and math.isfinite(reserved)) and reserved >= 0:
            metadata['accounting_reserved_usd'] = str(reserved)
    if clean.get('event') == 'model_call' or metadata.get('accounting_action') == 'budget_settled':
        reported = clean.get('cost_usd')
        if (type(reported) is int or type(reported) is float and math.isfinite(reported)) and reported >= 0:
            metadata['accounting_reported_usd'] = str(reported)
    diagnostic = {}
    if clean.get('event') == 'controller' and isinstance(action, str) and action in {
            'api_retry', 'api_error_stop', 'cancelled_stop', 'worker_error', 'worker_stop',
            'force_finish', 'no_progress_reassess', 'context_overflow', 'context_compacted',
            'context_reused', 'memory_updated', 'user_wait', 'idle_interval'}:
        diagnostic['action'] = clean['action']
    if isinstance(clean.get('why'), str) and clean['why'] in {'tool_budget', 'model_budget', 'context_budget', 'tool_call_budget', 'model_call_budget',
            'model_call_budget_hard', 'repo_text_budget', 'wall_time', 'no_progress'}:
        diagnostic['why'] = clean['why']
    for key in ('repeated', 'usage_complete', 'context_events_complete'):
        if type(clean.get(key)) is bool:
            diagnostic[key] = clean[key]
    for key in ('started_at', 'ended_at', 'duration_s'):
        value = clean.get(key)
        if finite_number(value) and (key != 'duration_s' or value >= 0):
            diagnostic[key] = value
    if type(clean.get('context_tokens')) is int and clean['context_tokens'] >= 0:
        diagnostic['context_tokens'] = clean['context_tokens']
    if diagnostic:
        metadata['diagnostics'] = diagnostic
    if 'args' in clean:
        metadata['argument_hash'] = canonical_argument_hash(clean['args'])
    # Preserve evidence provenance, omit source-bearing paths by default.
    if isinstance(clean.get('evidence'), list):
        evidence = [dict(path=e[0], start=e[1], end=e[2])
                    if isinstance(e, (list, tuple)) and len(e) == 3 else e
                    for e in clean['evidence']]
        metadata['evidence'] = [{k: e[k] for k in ('start', 'end', 'start_line', 'end_line',
            'fully_observed', 'truncated') if k in e and (type(e[k]) in (int, bool) or e[k] is None)}
            for e in evidence if isinstance(e, dict)]
        metadata['evidence_path_hashes'] = [canonical_argument_hash(e['path']) if isinstance(e.get('path'), str) else None
            for e in evidence if isinstance(e, dict)]
    seq = clean.get('seq')
    return NativeEvent.model_validate({
        'attempt_id': identity, 'event_id': canonical_argument_hash([identity, seq]),
        'seq': seq, 'ts': clean.get('ts'), 'event': clean.get('event'),
        'synthetic': clean.get('synthetic', False), 'metadata': metadata,
        'legacy_fields': sorted(canonical_argument_hash(k) for k in set(clean) - _RESERVED - set(_SCALARS)),
        'redacted_payload': clean if retain_text else None,
    })


def adapt_line(line: str, *, line_number: int, attempt_id: str | None = None,
               retain_text: bool = False) -> NativeEvent | IngestionReject:
    """Never include input, exception messages or Pydantic errors in rejects."""
    source_hash = hashlib.sha256(line.encode()).hexdigest()
    try:
        raw = json.loads(line, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except (ValueError, RecursionError):
        return IngestionReject(source_hash=source_hash, line=line_number, reason='malformed_json')
    if isinstance(raw, dict) and raw.get('schema_version', 1) != 1:
        return IngestionReject(source_hash=source_hash, line=line_number, reason='unsupported_version')
    try:
        return adapt_native(raw, attempt_id=attempt_id, retain_text=retain_text)
    except (ValueError, TypeError, ValidationError, RecursionError):
        return IngestionReject(source_hash=source_hash, line=line_number, reason='invalid_event')
