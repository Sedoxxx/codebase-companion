"""Import native evaluation manifests and traces into the optional warehouse."""
import hashlib
import json
import math
import re
from pathlib import Path

from companion.experiment import canonical_hash

from .adapter import adapt_line, canonical_argument_hash
from .ingest import assert_trace_prefix, ingest_trace_batch, reject_line, store
from .migrations import migrate
from .schema import Attempt, Experiment, IngestionReject, Outcome

_IDENTIFIER = re.compile(r'^[A-Za-z0-9_.-]{1,160}$')


def _identity(value):
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError('invalid artifact identity')
    return value


def _rows(path):
    if not path.exists():
        return [], None
    content = path.read_bytes()
    rows = []
    for line in content.decode('utf-8').splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            rows.append((None, line, 'malformed_json'))
            continue
        rows.append((row if isinstance(row, dict) else None, line, 'invalid_event'))
    return rows, content


def _mismatched_trace(content, expected):
    for number, line in enumerate(content.decode('utf-8').splitlines(), 1):
        event = adapt_line(line, line_number=number)
        if isinstance(event, IngestionReject) or event.event != 'run_start':
            continue
        if any(event.metadata.get(key) is not None and event.metadata[key] != value
               for key, value in expected.items() if value is not None):
            return number, line
    return None


def _config_metadata(config, settings):
    fields = {'model', 'judge_model', 'reasoning_effort', 'max_tool_calls', 'max_model_calls',
              'max_repo_tokens', 'max_wall_seconds', 'no_progress_limit', 'max_read_lines',
              'max_search_hits', 'search_timeout_s', 'max_gate_repairs', 'api_retries',
              'api_timeout_s', 'max_output_tokens', 'max_observation_chars', 'max_file_bytes'}
    clean = {}
    for key in fields & settings.keys():
        value = settings[key]
        if isinstance(value, str):
            clean[key] = _identity(value)
        elif type(value) in (int, float) and math.isfinite(value):
            clean[key] = value
        else:
            raise ValueError('invalid setting')
    systems = config.get('systems')
    if systems is not None:
        if not isinstance(systems, list):
            raise ValueError('invalid systems')
        systems = [_identity(value) for value in systems]
    tasks = config.get('task_ids')
    if tasks is not None:
        if not isinstance(tasks, list):
            raise ValueError('invalid task IDs')
        tasks = [_identity(value) for value in tasks]
    runs = config.get('runs')
    if runs is not None and (type(runs) is not int or runs < 1):
        raise ValueError('invalid run count')
    prompt = config.get('prompt_version')
    return {'settings': clean, 'systems': systems, 'task_ids': tasks, 'runs': runs,
            'prompt_version': _identity(prompt) if prompt is not None else None}


def _judgment_metadata(judgment):
    failed = bool(judgment.get('error'))
    coverage = judgment.get('coverage')
    if coverage is not None and (type(coverage) not in (int, float) or not math.isfinite(coverage)
                                 or not 0 <= coverage <= 1):
        raise ValueError('invalid coverage')
    if not failed and coverage is None:
        raise ValueError('missing coverage')
    recommendation = judgment.get('recommendation')
    if recommendation is not None and (type(recommendation) is not int or recommendation not in (0, 1, 2)):
        raise ValueError('invalid recommendation')
    critical = judgment.get('critical_error')
    if critical is not None and type(critical) is not bool:
        raise ValueError('invalid critical error')
    total, unsupported = judgment.get('claims_total'), judgment.get('claims_unsupported')
    if any(value is not None and (type(value) is not int or value < 0) for value in (total, unsupported)):
        raise ValueError('invalid claim counts')
    if total is not None and unsupported is not None and unsupported > total:
        raise ValueError('invalid claim counts')
    items = judgment.get('items')
    checklist = None
    if items is not None:
        if not isinstance(items, list):
            raise ValueError('invalid checklist')
        checklist = []
        seen = set()
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get('id'), str) or type(item.get('covered')) is not bool:
                raise ValueError('invalid checklist item')
            item_id = canonical_argument_hash(item['id'])
            if item_id in seen:
                raise ValueError('duplicate checklist item')
            seen.add(item_id)
            checklist.append({'id_hash': item_id, 'covered': item['covered']})
    precision = judgment.get('grounded_claim_precision')
    if precision is not None and (type(precision) not in (int, float) or not math.isfinite(precision)
                                  or not 0 <= precision <= 1):
        raise ValueError('invalid grounded claim precision')
    model = judgment.get('judge_model')
    if model is not None:
        model = _identity(model)
    reported_cost = judgment.get('judge_cost_usd')
    if reported_cost is not None and (type(reported_cost) not in (int, float)
                                      or not math.isfinite(reported_cost) or reported_cost < 0):
        raise ValueError('invalid reported cost')
    return ('failed' if failed else 'graded'), {
        'coverage': coverage, 'recommendation': recommendation, 'critical_error': critical,
        'claims_total': total, 'claims_unsupported': unsupported, 'items': checklist,
        'grounded_claim_precision': precision, 'judge_model': model, 'reported_judge_cost_usd': reported_cost,
    }


def ingest_experiment(connection, folder: Path) -> dict:
    """Import a native evaluator folder; incomplete rows are reported and skipped."""
    migrate(connection)
    config = json.loads((folder / 'config.json').read_text(encoding='utf-8'))
    if not isinstance(config, dict):
        raise ValueError('config must be an object')
    version = config.get('schema_version', 1)
    if type(version) is not int or version not in (1, 2):
        raise ValueError('unsupported experiment schema version')
    fingerprint = config.get('fingerprint')
    if config.get('schema_version') == 2:
        identity_fields = ('settings', 'systems', 'runs', 'task_set', 'task_ids', 'task_file_sha256',
                           'prompt_version', 'source_sha256', 'data_sha256')
        if 'system_prompt_versions' in config:
            identity_fields += ('system_prompt_versions',)
        if any(field not in config for field in identity_fields) or fingerprint != canonical_hash(
                {field: config[field] for field in identity_fields}):
            raise ValueError('experiment fingerprint does not match configuration')
    experiment_id = canonical_argument_hash(config)
    settings = config.get('settings') if isinstance(config.get('settings'), dict) else {}
    metadata = _config_metadata(config, settings)
    values = {key: _identity(config[key]) if config.get(key) is not None else None for key in
              ('git_commit', 'source_sha256', 'task_file_sha256', 'task_set')}
    record = Experiment(id=experiment_id, code_sha=values['git_commit'],
                        source_hash=values['source_sha256'], config_hash=_identity(fingerprint) if fingerprint else None,
                        task_hash=values['task_file_sha256'], split=values['task_set'],
                        model=metadata['settings'].get('model'))
    counts = dict(inserted=0, duplicates=0, conflicts=0, rejected=0, missing_traces=0,
                  orphan_results=0, missing_final=0, mismatched_traces=0)
    runs, runs_content = _rows(folder / 'runs.jsonl')
    judges, judges_content = _rows(folder / 'judgments.jsonl')
    manifests = [(canonical_argument_hash([experiment_id, name]), content) for name, content in
                 (('runs.jsonl', runs_content), ('judgments.jsonl', judges_content))]
    by_key, attempts, invalid_attempts = {}, {}, set()
    connection.execute('BEGIN TRANSACTION')
    try:
        for artifact_id, content in manifests:
            if content is None:
                if connection.execute('SELECT 1 FROM trace_artifact WHERE attempt_id = ?', [artifact_id]).fetchone():
                    raise ValueError('previously imported manifest is missing; data was not modified')
            else:
                assert_trace_prefix(connection, artifact_id, content, manifest=True)
        outcome = store(connection, 'experiment', record)
        counts[outcome] += 1
        old = connection.execute('SELECT metadata FROM experiment_config WHERE experiment_id = ?',
                                 [experiment_id]).fetchone()
        if old:
            counts['duplicates' if json.loads(old[0]) == metadata else 'conflicts'] += 1
        else:
            connection.execute('INSERT INTO experiment_config VALUES (?, ?)', [experiment_id, json.dumps(metadata)])
            counts['inserted'] += 1
        for index, (run, line, reason) in enumerate(runs, 1):
            if run is None or fingerprint is not None and run.get('experiment_fingerprint') != fingerprint:
                reject_line(connection, line, index, folder / 'runs.jsonl', reason)
                counts['rejected'] += 1
                continue
            try:
                system, task = _identity(run.get('system')), _identity(run.get('task_id'))
                repetition = run.get('run')
                if type(repetition) is not int or repetition < 1:
                    raise ValueError('invalid repetition')
                trace = run.get('trace')
                if not isinstance(trace, str):
                    raise ValueError('invalid trace')
                path = (folder / trace).resolve()
                if folder.resolve() not in path.parents:
                    raise ValueError('invalid trace path')
                external_id = run.get('attempt_id')
                if external_id is not None:
                    external_id = _identity(external_id)
                else:
                    external_id = path.relative_to(folder.resolve()).as_posix()
            except (ValueError, TypeError):
                reject_line(connection, line, index, folder / 'runs.jsonl')
                counts['rejected'] += 1
                continue
            key = (system, task, repetition)
            attempt_id = canonical_argument_hash([experiment_id, external_id])
            if attempt_id in attempts:
                previous = attempts[attempt_id]
                previous = previous[0] if isinstance(previous, tuple) else previous
                counts['duplicates' if previous == run else 'conflicts'] += 1
                continue
            prior = by_key.get(key, [])
            content = path.read_bytes() if path.is_file() else None
            if content is not None:
                assert_trace_prefix(connection, attempt_id, content)
            elif connection.execute('SELECT 1 FROM trace_artifact WHERE attempt_id = ?', [attempt_id]).fetchone():
                raise ValueError('previously imported trace is missing; data was not modified')
            mismatch = _mismatched_trace(content, {'system': system, 'task_id': task,
                                                   'fingerprint': fingerprint}) if content is not None else None
            if mismatch and connection.execute('SELECT 1 FROM trace_artifact WHERE attempt_id = ?',
                                               [attempt_id]).fetchone():
                raise ValueError('previously imported trace now conflicts with the manifest; data was not modified')
            attempt = Attempt(id=attempt_id, experiment_id=experiment_id, task_id=task,
                              repetition_id=f'{system}:{repetition}', attempt_number=len(prior) + 1,
                              retry_of=prior[-1] if prior else None,
                              status='trace_mismatch' if mismatch else 'failed' if run.get('error') else 'completed')
            state = store(connection, 'attempt', attempt)
            counts[state] += 1
            if state == 'conflicts':
                continue
            attempts[attempt_id] = run
            by_key.setdefault(key, []).append(attempt_id)
            if mismatch:
                number, bad_line = mismatch
                reject_line(connection, bad_line, number, path)
                counts['mismatched_traces'] += 1
                invalid_attempts.add(attempt_id)
            elif content is not None:
                # Bind trace ingestion to the bytes validated in the manifest.
                attempts[attempt_id] = (run, path, hashlib.sha256(content).hexdigest())
            else:
                counts['missing_traces'] += 1
        for index, (judgment, line, reason) in enumerate(judges, 1):
            if judgment is None:
                reject_line(connection, line, index, folder / 'judgments.jsonl', reason)
                counts['rejected'] += 1
                continue
            try:
                system, task = _identity(judgment.get('system')), _identity(judgment.get('task_id'))
                repetition = judgment.get('run')
                if type(repetition) is not int or repetition < 1:
                    raise ValueError('invalid repetition')
                external_id = judgment.get('attempt_id')
                if external_id is not None:
                    external_id = _identity(external_id)
            except ValueError:
                reject_line(connection, line, index, folder / 'judgments.jsonl')
                counts['rejected'] += 1
                continue
            key = (system, task, repetition)
            candidates = by_key.get(key, [])
            if external_id is not None:
                match = canonical_argument_hash([experiment_id, external_id])
                candidates = [match] if match in candidates else []
            candidates = [candidate for candidate in candidates if candidate not in invalid_attempts]
            if not candidates:
                reject_line(connection, line, index, folder / 'judgments.jsonl')
                counts['rejected'] += 1
                continue
            attempt_id = candidates[-1]
            try:
                status, metadata = _judgment_metadata(judgment)
            except ValueError:
                reject_line(connection, line, index, folder / 'judgments.jsonl')
                counts['rejected'] += 1
                status, metadata = 'invalid', {}
            judgment_id = canonical_argument_hash([experiment_id, attempt_id, 'judgment', index])
            previous = connection.execute('SELECT attempt_id, source_line, status, metadata FROM judgment_attempt '
                                          'WHERE id = ?', [judgment_id]).fetchone()
            if previous:
                same = (previous[:3] == (attempt_id, index, status) and json.loads(previous[3]) == metadata)
                counts['duplicates' if same else 'conflicts'] += 1
                if not same:
                    continue
            else:
                connection.execute('INSERT INTO judgment_attempt VALUES (?, ?, ?, ?, ?)',
                                   [judgment_id, attempt_id, index, status, json.dumps(metadata)])
                counts['inserted'] += 1
            if status == 'graded':
                result = Outcome(id=judgment_id, attempt_id=attempt_id,
                                 checklist_coverage=float(metadata['coverage']), provenance='llm_judge')
                counts[store(connection, 'outcome', result)] += 1
        connection.execute('CREATE OR REPLACE VIEW latest_attempt AS '
                           'SELECT * FROM attempt QUALIFY row_number() OVER '
                           '(PARTITION BY experiment_id, task_id, repetition_id ORDER BY attempt_number DESC) = 1')
        for attempt_id, value in attempts.items():
            if isinstance(value, tuple):
                _, path, digest = value
                event_counts = ingest_trace_batch(connection, path, attempt_id=attempt_id, expected_hash=digest)
                for key in ('inserted', 'duplicates', 'conflicts', 'rejected', 'orphan_results', 'missing_final'):
                    counts[key] += event_counts[key]
        for artifact_id, content in manifests:
            if content is not None:
                connection.execute('INSERT OR REPLACE INTO trace_artifact VALUES (?, ?, ?)',
                                   [artifact_id, len(content), hashlib.sha256(content).hexdigest()])
        connection.execute('COMMIT')
    except BaseException:
        connection.execute('ROLLBACK')
        raise
    return counts


def export_events_parquet(connection, path: Path) -> None:
    """Export the sanitized metadata-only event table without replacing files."""
    if path.exists():
        raise FileExistsError('destination already exists')
    connection.execute('COPY (SELECT * FROM native_event) TO ? (FORMAT PARQUET)', [str(path)])
