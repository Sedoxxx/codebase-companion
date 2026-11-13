"""Import native evaluation manifests and traces into the optional warehouse."""
import json
import math
import re
from pathlib import Path

from .adapter import canonical_argument_hash
from .ingest import ingest_trace, reject_line
from .migrations import migrate
from .schema import Attempt, Experiment, Outcome

_IDENTIFIER = re.compile(r'^[A-Za-z0-9_.-]{1,160}$')


def _identity(value):
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError('invalid artifact identity')
    return value


def _rows(path):
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding='utf-8').splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            rows.append((None, line, 'malformed_json'))
            continue
        rows.append((row if isinstance(row, dict) else None, line, 'invalid_event'))
    return rows


def _store(connection, table, model):
    data = model.model_dump(mode='json')
    old = connection.execute(f'SELECT to_json("{table}") FROM "{table}" WHERE id = ?', [data['id']]).fetchone()
    if old:
        return 'duplicates' if json.loads(old[0]) == data else 'conflicts'
    values = [json.dumps(v) if isinstance(v, (list, dict)) else v for v in data.values()]
    connection.execute(f'INSERT INTO "{table}" VALUES ({", ".join("?" for _ in values)})', values)
    return 'inserted'


def ingest_experiment(connection, folder: Path) -> dict:
    """Import a native evaluator folder; incomplete rows are reported and skipped."""
    migrate(connection)
    config = json.loads((folder / 'config.json').read_text(encoding='utf-8'))
    if not isinstance(config, dict):
        raise ValueError('config must be an object')
    fingerprint = config.get('fingerprint')
    experiment_id = canonical_argument_hash(config)
    settings = config.get('settings') if isinstance(config.get('settings'), dict) else {}
    record = Experiment(id=experiment_id, code_sha=config.get('git_commit'),
                        source_hash=config.get('source_sha256'), config_hash=fingerprint,
                        task_hash=config.get('task_file_sha256'), split=config.get('task_set'),
                        model=settings.get('model'))
    counts = dict(inserted=0, duplicates=0, conflicts=0, rejected=0, missing_traces=0,
                  orphan_results=0, missing_final=0)
    runs = _rows(folder / 'runs.jsonl')
    judges = _rows(folder / 'judgments.jsonl')
    by_key, attempts = {}, {}
    connection.execute('BEGIN TRANSACTION')
    try:
        outcome = _store(connection, 'experiment', record)
        counts[outcome] += 1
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
            attempt = Attempt(id=attempt_id, experiment_id=experiment_id, task_id=task,
                              repetition_id=f'{system}:{repetition}', attempt_number=len(prior) + 1,
                              retry_of=prior[-1] if prior else None,
                              status='failed' if run.get('error') else 'completed')
            state = _store(connection, 'attempt', attempt)
            counts[state] += 1
            if state == 'conflicts':
                continue
            attempts[attempt_id] = run
            by_key.setdefault(key, []).append(attempt_id)
            if path.is_file():
                # Each complete trace is imported after the manifest transaction.
                attempts[attempt_id] = (run, path)
            else:
                counts['missing_traces'] += 1
        for index, (judgment, line, reason) in enumerate(judges, 1):
            if judgment is None:
                reject_line(connection, line, index, folder / 'judgments.jsonl', reason)
                counts['rejected'] += 1
                continue
            key = (judgment.get('system'), judgment.get('task_id'), judgment.get('run'))
            candidates = by_key.get(key, [])
            external_id = judgment.get('attempt_id')
            if external_id is not None:
                match = canonical_argument_hash([experiment_id, external_id])
                candidates = [match] if match in candidates else []
            if not candidates:
                reject_line(connection, line, index, folder / 'judgments.jsonl')
                counts['rejected'] += 1
                continue
            attempt_id = candidates[-1]
            coverage = judgment.get('coverage')
            if type(coverage) not in (int, float) or not math.isfinite(coverage) or not 0 <= coverage <= 1:
                reject_line(connection, line, index, folder / 'judgments.jsonl')
                counts['rejected'] += 1
                continue
            result = Outcome(id=canonical_argument_hash([attempt_id, 'judgment']), attempt_id=attempt_id,
                             checklist_coverage=float(coverage), provenance='llm_judge')
            counts[_store(connection, 'outcome', result)] += 1
        connection.execute('CREATE OR REPLACE VIEW latest_attempt AS '
                           'SELECT * FROM attempt QUALIFY row_number() OVER '
                           '(PARTITION BY experiment_id, task_id, repetition_id ORDER BY attempt_number DESC) = 1')
        connection.execute('COMMIT')
    except BaseException:
        connection.execute('ROLLBACK')
        raise
    for attempt_id, value in attempts.items():
        if isinstance(value, tuple):
            _, path = value
            event_counts = ingest_trace(connection, path, attempt_id=attempt_id)
            for key in ('inserted', 'duplicates', 'conflicts', 'rejected', 'orphan_results', 'missing_final'):
                counts[key] += event_counts[key]
    return counts


def export_events_parquet(connection, path: Path) -> None:
    """Export the sanitized metadata-only event table without replacing files."""
    if path.exists():
        raise FileExistsError('destination already exists')
    connection.execute('COPY (SELECT * FROM native_event) TO ? (FORMAT PARQUET)', [str(path)])
