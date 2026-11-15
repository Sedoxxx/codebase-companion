"""Transactional metadata-only ingestion of native JSONL traces."""
import hashlib
import json
from pathlib import Path

from pydantic import ValidationError

from .adapter import adapt_line, canonical_argument_hash
from .migrations import migrate
from .schema import Evidence, IngestionReject, ModelCall, ToolCall, Usage


def store(connection, table, model):
    data = model.model_dump(mode='json')
    old = connection.execute(f'SELECT to_json("{table}") FROM "{table}" WHERE id = ?', [data['id']]).fetchone()
    if old:
        return 'duplicates' if json.loads(old[0]) == data else 'conflicts'
    values = [json.dumps(v) if isinstance(v, (list, dict)) else v for v in data.values()]
    connection.execute(f'INSERT INTO "{table}" VALUES ({", ".join("?" for _ in values)})', values)
    return 'inserted'


def normalize_event(event):
    metadata = event.metadata
    record_id = canonical_argument_hash([event.event_id, event.event])
    if event.event == 'model_call' and type(metadata.get('model_call')) is int:
        raw = metadata.get('usage') or {}
        fields = {'input_total': raw.get('input_tokens'), 'cached_input': raw.get('cached_tokens'),
                  'output_total': raw.get('output_tokens'), 'reasoning_output': raw.get('reasoning_tokens'),
                  'cache_write': raw.get('cache_write_tokens')}
        observed = any(value is not None for value in fields.values())
        complete = fields['input_total'] is not None and fields['output_total'] is not None
        usage = Usage(**fields, provenance='synthetic' if observed and event.synthetic else
                      'observed' if observed else 'unknown',
                      completeness='complete' if complete else 'partial' if observed else 'unknown',
                      synthetic=event.synthetic)
        return [('model_call', ModelCall(id=record_id, attempt_id=event.attempt_id,
                 ordinal=metadata['model_call'], duration_s=metadata.get('latency_s'), usage=usage,
                 unknown_reason='TTFT not present in native events', synthetic=event.synthetic))]
    if event.event == 'tool_call' and isinstance(metadata.get('tool'), str):
        return [('tool_call', ToolCall(id=record_id, attempt_id=event.attempt_id,
                 tool=metadata['tool'], argument_hash=metadata.get('argument_hash'),
                 unknown_reason='parent model call and duration not recorded', synthetic=event.synthetic))]
    if event.event == 'tool_result':
        return [('evidence', Evidence(id=canonical_argument_hash([record_id, index]),
                 attempt_id=event.attempt_id, start_line=span.get('start_line', span.get('start')),
                 end_line=span.get('end_line', span.get('end')), fully_observed=span.get('fully_observed'),
                 truncated=span.get('truncated'), synthetic=event.synthetic))
                for index, span in enumerate(metadata.get('evidence', []))]
    return []


def record_reject(connection, reject: IngestionReject, artifact: Path) -> None:
    source_hash = hashlib.sha256((str(artifact.resolve()) + '\0' + reject.source_hash).encode()).hexdigest()
    existing = connection.execute(
        'SELECT 1 FROM ingestion_reject WHERE source_hash = ? AND line = ? AND reason = ?',
        [source_hash, reject.line, reject.reason]).fetchone()
    if not existing:
        connection.execute('INSERT INTO ingestion_reject VALUES (?, ?, ?, ?, ?)',
                           [reject.schema_version, reject.synthetic, source_hash, reject.line, reject.reason])


def reject_line(connection, line: str, number: int, artifact: Path, reason: str = 'invalid_event') -> None:
    record_reject(connection, IngestionReject(source_hash=hashlib.sha256(line.encode()).hexdigest(),
                                              line=number, reason=reason), artifact)


def assert_trace_prefix(connection, attempt_id: str, content: bytes, *,
                        event_attempt_id: str | None = None, manifest: bool = False) -> None:
    previous = connection.execute('SELECT size_bytes, content_hash FROM trace_artifact WHERE attempt_id = ?',
                                  [attempt_id]).fetchone()
    if previous:
        length, expected = previous
        if len(content) < length or hashlib.sha256(content[:length]).hexdigest() != expected:
            raise ValueError('trace artifact changed; previously imported data was not modified')
        prefix, suffix = content[:length], content[length:]
        if suffix and prefix and not prefix.endswith(b'\n') and not suffix.startswith((b'\n', b'\r\n')):
            previous_line = prefix.rsplit(b'\n', 1)[-1].decode('utf-8')
            if manifest:
                try:
                    accepted = isinstance(json.loads(previous_line), dict)
                except ValueError:
                    accepted = False
            else:
                accepted = not isinstance(adapt_line(previous_line, line_number=1), IngestionReject)
            if accepted:
                raise ValueError('cannot extend a previously accepted artifact line')
    elif connection.execute('SELECT 1 FROM native_event WHERE attempt_id = ? LIMIT 1',
                            [event_attempt_id or attempt_id]).fetchone():
        raise ValueError('cannot verify a trace imported before artifact tracking; use a new warehouse')


def ingest_trace(connection, path: Path, *, attempt_id: str | None = None) -> dict:
    """Import one trace atomically; repeat imports are idempotent."""
    migrate(connection)
    connection.execute('BEGIN TRANSACTION')
    try:
        counts = ingest_trace_batch(connection, path, attempt_id=attempt_id)
        connection.execute('COMMIT')
        return counts
    except BaseException:
        connection.execute('ROLLBACK')
        raise


def ingest_trace_batch(connection, path: Path, *, attempt_id: str | None = None,
                       expected_hash: str | None = None) -> dict:
    content = path.read_bytes()
    if expected_hash is not None and hashlib.sha256(content).hexdigest() != expected_hash:
        raise ValueError('trace artifact changed after manifest validation')
    lines = content.decode('utf-8').splitlines()
    identity = attempt_id
    if identity is None:
        for number, line in enumerate(lines, 1):
            candidate = adapt_line(line, line_number=number)
            if not isinstance(candidate, IngestionReject):
                identity = candidate.attempt_id
                break
    tracking_id = attempt_id or canonical_argument_hash(str(path.resolve()))
    if identity is None:
        identity = tracking_id
    counts = {'inserted': 0, 'duplicates': 0, 'conflicts': 0, 'rejected': 0,
              'orphan_results': 0, 'missing_final': 0}
    pending_tools = []
    saw_final = False
    assert_trace_prefix(connection, tracking_id, content, event_attempt_id=identity)
    for number, line in enumerate(lines, 1):
        event = adapt_line(line, line_number=number, attempt_id=attempt_id)
        if isinstance(event, IngestionReject):
            record_reject(connection, event, path)
            counts['rejected'] += 1
            continue
        if event.attempt_id != identity:
            reject_line(connection, line, number, path)
            counts['rejected'] += 1
            continue
        if event.event == 'tool_call':
            pending_tools.append(event.metadata.get('tool'))
        elif event.event == 'tool_result':
            tool = event.metadata.get('tool')
            if tool not in pending_tools:
                counts['orphan_results'] += 1
                reject_line(connection, line, number, path)
                continue
            pending_tools.remove(tool)
        elif event.event == 'final':
            saw_final = True
        data = event.model_dump(mode='json')
        old = connection.execute('SELECT to_json(native_event) FROM native_event WHERE event_id = ?',
                                 [event.event_id]).fetchone()
        if old:
            previous = json.loads(old[0])
            if previous != data:
                enrichable = {'accounting_action', 'reservation_ref', 'accounting_pricing_version',
                              'accounting_reserved_usd', 'accounting_reported_usd', 'diagnostics'}
                old_metadata = previous.pop('metadata')
                new_metadata = data['metadata']
                old_core = {k: v for k, v in old_metadata.items() if k not in enrichable}
                new_core = {k: v for k, v in new_metadata.items() if k not in enrichable}
                changed = any(new_metadata.get(k) != v for k, v in old_metadata.items() if k in enrichable)
                if previous != {k: v for k, v in data.items() if k != 'metadata'} or old_core != new_core or changed:
                    counts['conflicts'] += 1
                    continue
                # The unchanged artifact prefix proves the old metadata can be enriched safely.
                connection.execute('UPDATE native_event SET metadata = ? WHERE event_id = ?',
                                   [json.dumps(new_metadata), event.event_id])
            counts['duplicates'] += 1
        else:
            connection.execute('INSERT INTO native_event VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                [event.schema_version, event.synthetic, event.attempt_id, event.event_id, event.seq,
                 event.ts, event.event, json.dumps(event.metadata), json.dumps(event.legacy_fields),
                 json.dumps(event.redacted_payload) if event.redacted_payload is not None else None])
            counts['inserted'] += 1
        try:
            records = normalize_event(event)
        except ValidationError:
            reject_line(connection, line, number, path)
            counts['rejected'] += 1
            continue
        for index, (table, record) in enumerate(records):
            if store(connection, table, record) == 'conflicts':
                counts['conflicts'] += 1
                continue
            if table == 'evidence':
                hashes = event.metadata.get('evidence_path_hashes', [])
                path_hash = hashes[index] if index < len(hashes) else None
                origin = (event.event_id, path_hash)
                old_origin = connection.execute(
                    'SELECT native_event_id, path_hash FROM evidence_origin WHERE evidence_id = ?',
                    [record.id]).fetchone()
                if old_origin and old_origin != origin:
                    counts['conflicts'] += 1
                elif not old_origin:
                    connection.execute('INSERT INTO evidence_origin VALUES (?, ?, ?)',
                                       [record.id, *origin])
    counts['missing_final'] = int(not saw_final)
    connection.execute('INSERT OR REPLACE INTO trace_artifact VALUES (?, ?, ?)',
                       [tracking_id, len(content), hashlib.sha256(content).hexdigest()])
    return counts
