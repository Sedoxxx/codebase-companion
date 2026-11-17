"""Frozen evaluation: supervised live attempts and separate offline artifact operations."""
import json
import shutil
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from contextvars import ContextVar
from pathlib import Path

from .agent import DEFAULT_USER_REPLY
from .budget import current_launch_id, launch_scope
from .config import Settings
from .experiment import ensure_config, experiment_config, experiment_lock, canonical_hash
from .llm import budget_diagnostics
from .metrics import compute_metrics
from .report import _latest, write_report
from .tasks import load_tasks
from .tools import Snapshot
from .trace import load_trace
from .worker import run_cancellable

_lock = threading.Lock()
_execution = ContextVar('evaluation_execution', default=(None, {}))


def _append(path, row):
    with _lock, path.open('a', encoding='utf-8') as f:
        f.write(json.dumps(row, ensure_ascii=False) + '\n')


def _read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()] if path.exists() else []


def _one_run(out, settings, system, task, k):
    trace_path = out / 'traces' / system / f"{task['id']}__r{k}_{uuid.uuid4().hex}.jsonl"
    cancelled, snapshots = _execution.get()
    snapshot = snapshots.get(task['repo']) or Snapshot.load(task['repo'])
    events = []
    try:
        # Only ticket/source and the predeclared clarification enter the agent child.
        result, tracer = run_cancellable(system, task['ticket'], task['repo'], settings, trace_path,
            user_reply=task.get('clarification') or DEFAULT_USER_REPLY,
            task_id=task['id'], cancel_event=cancelled, _snapshot=snapshot)
        events = tracer.events
        metrics = compute_metrics(task, result, events, snapshot)
        reason = result.get('stop_reason')
        error = reason if reason in {'api_error', 'wall_time', 'cancelled', 'worker_error'} else None
        retryable = reason in {'cancelled', 'worker_error'} or any(e.get('retryable') for e in events if e.get('action') == 'api_error_stop')
    except Exception as e:
        # Persist a safe error kind; exception text may contain private source or SDK data.
        result, metrics, error, retryable = {}, {}, type(e).__name__, False
        if trace_path.exists():
            events = load_trace(trace_path, allow_partial=True)
    diagnostics = budget_diagnostics(events)
    if diagnostics['settled_cost_usd'] is not None:
        metrics['cost_usd'] = diagnostics['settled_cost_usd']
    return dict(system=system, variant=system, task_id=task['id'], run=k, repo=task['repo'],
        category=task['category'], trace=trace_path.relative_to(out).as_posix(), error=error,
        retryable=retryable, answer=result.get('answer', ''), execution_mode='live-agent',
        **metrics, **({'escalation': result['escalation']} if 'escalation' in result else {}), **diagnostics)


def _bounded(jobs, function, workers, cancelled):
    """Submit at most workers jobs; cancellation leaves unstarted slots for resume."""
    iterator = iter(jobs)
    pool = ThreadPoolExecutor(max_workers=workers)
    pending = set()
    try:
        while True:
            while len(pending) < workers and not cancelled.is_set():
                try:
                    job = next(iterator)
                except StopIteration:
                    break
                pending.add(pool.submit(function, job))
            if not pending:
                break
            try:
                complete, pending = wait(pending, timeout=.05, return_when=FIRST_COMPLETED)
            except KeyboardInterrupt:
                cancelled.set()
                continue
            for future in complete:
                yield future.result()
    finally:
        # Supervisors observe this signal, retain partial traces, and reap children.
        if pending:
            cancelled.set()
        pool.shutdown(wait=True, cancel_futures=True)


def evaluate(out: Path, settings: Settings, systems: list[str], runs=1, task_set='eval',
             workers=4, only=None, judge=True, *, mode='live', cancel_event=None,
             allow_holdout=False, release_dir=None, judge_kind="legacy"):
    """Explicit Python live entrypoint; CLI additionally requires --live.

    mode='judge' grades saved successful attempts without rerunning agents.
    Offline replay/rescore and ingestion never call this function.
    """
    from .runner import SYSTEMS
    if type(runs) is not int or type(workers) is not int or runs < 1 or not 1 <= workers <= 32:
        raise ValueError('runs must be positive; workers must be between 1 and 32')
    if not systems or len(set(systems)) != len(systems) or any(s not in SYSTEMS for s in systems):
        raise ValueError('systems must be known, nonempty and unique')
    if judge_kind not in {'legacy','contract'} or judge_kind=='contract' and not task_set.startswith('contract-'):
        raise ValueError('contract grading requires a contract task split')
    if mode not in {'live', 'judge'}:
        raise ValueError('use replay/rescore/ingestion for offline work')
    if release_dir is not None and not task_set.startswith('contract-'):
        raise ValueError('release_dir requires a contract split')
    settings.__post_init__()
    cancelled = cancel_event if cancel_event is not None else threading.Event()
    with experiment_lock(out):
        _evaluate(out, settings, systems, runs, task_set, workers, only, judge, mode, cancelled, allow_holdout, release_dir, judge_kind)


def _evaluate(out, settings, systems, runs, task_set, workers, only, judge, mode, cancelled, allow_holdout, release_dir, judge_kind):
    snapshots = {}
    if task_set.startswith('contract-'):
        from .evaluation_contract import load_contract, RELEASE_DIR
        split = task_set.removeprefix('contract-')
        release_path = Path(release_dir) if release_dir is not None else RELEASE_DIR
        tasks, snapshots = load_contract(split, allow_holdout=allow_holdout, release_dir=release_path)
        release_fingerprint = json.loads((release_path / 'manifest.json').read_text(encoding='utf-8'))['fingerprint']
    else:
        tasks = load_tasks(task_set)
    if only:
        if set(only) - {t['id'] for t in tasks}:
            raise ValueError('unknown task IDs')
        tasks = [t for t in tasks if t['id'] in only]
    if not tasks:
        raise ValueError('no tasks selected')
    if snapshots:
        # Reuse the legacy fingerprint, replacing only its task-file identity.
        from .experiment import provenance
        config = {'schema_version': 3, 'settings': settings.to_dict(), 'systems': sorted(systems),
            'runs': runs, 'task_set': task_set, 'task_ids': sorted(t['id'] for t in tasks),
            'release_fingerprint': release_fingerprint, 'contract_release_path': str(release_path.resolve()),
            'task_file_sha256': canonical_hash(tasks), 'task_categories': {t['id']: t['category'] for t in tasks},
            'snapshots': {name: {'commit': s.commit, 'tag': s.tag} for name, s in snapshots.items()},
            **provenance()}
        config['fingerprint'] = canonical_hash({k:v for k,v in config.items() if k not in {'git_commit', 'contract_release_path'}})
    else:
        config = experiment_config(settings, systems, runs, task_set, tasks)
    ensure_config(out, config)
    _append(out / 'execution.jsonl', {'mode': mode, 'launch_id': current_launch_id(),
        'provider_deterministic': False, 'judge_kind':judge_kind, 'cancelled_before_start': cancelled.is_set()})
    judge_file = 'contract-judgments.jsonl' if judge_kind=='contract' else 'judgments.jsonl'
    judge_directory = 'contract-judge-traces' if judge_kind=='contract' else 'judge-traces'
    runs_path, judg_path = out / 'runs.jsonl', out / judge_file
    _recover_attempts(out, config, tasks)
    _recover_judgments(out, config, judge_file=judge_file, judge_directory=judge_directory)
    previous = _latest(_read_rows(runs_path))
    done = {key for key,row in previous.items() if not row.get('error') or not row.get('retryable', True)}
    jobs = [(s,t,k) for k in range(1,runs+1) for t in tasks for s in systems if (s,t['id'],k) not in done]
    launch_id = current_launch_id()
    def execute(job):
        token = _execution.set((cancelled, snapshots))
        try:
            with launch_scope(launch_id):
                return _one_run(out, settings, *job)
        finally:
            _execution.reset(token)
    if mode == 'live':
        for row in _bounded(jobs, execute, workers, cancelled):
            key = (row['system'], row['task_id'], row['run'])
            prior = previous.get(key)
            row.update(source_sha256=config['source_sha256'], experiment_fingerprint=config['fingerprint'],
                git_commit=config['git_commit'], attempt_id=Path(row['trace']).stem,
                retry_of=prior.get('attempt_id') if prior else None)
            _append(runs_path, row)
            previous[key] = row
    if judge or mode == 'judge':
        by_id = {t['id']:t for t in tasks}
        judged = {(r['system'],r['task_id'],r['run'],r.get('attempt_id')) for r in _latest(_read_rows(judg_path)).values() if not r.get('error')}
        todo = [r for r in _latest(_read_rows(runs_path)).values() if not r.get('error') and r['task_id'] in by_id and r['system'] in systems and (r['system'],r['task_id'],r['run'],r.get('attempt_id')) not in judged]
        def grade(row):
            key = {k:row.get(k) for k in ('system','variant','task_id','run','attempt_id')}
            task = by_id[row['task_id']]
            judgment_id = uuid.uuid4().hex
            trace = out / judge_directory / f'{judgment_id}.jsonl'
            previous_judges = [j for j in _read_rows(judg_path) if
                all(j.get(k) == key.get(k) for k in ('system', 'task_id', 'run', 'attempt_id'))]
            metadata = {**key, 'judgment_attempt_id': judgment_id,
                'retry_of_judgment': previous_judges[-1].get('judgment_attempt_id') if previous_judges else None,
                'experiment_fingerprint': config['fingerprint'], 'judge_kind':judge_kind}
            agent_events = load_trace(out / row['trace'], allow_partial=True) if judge_kind=='contract' else []
            context = {'asked_user':row.get('asked_user',False),
                'clarification':[{'event':e['event'],'tool':e.get('tool'),
                    'question':(e.get('args') or {}).get('question'), 'observation':e.get('observation'), 'ok':e.get('ok')}
                    for e in agent_events if e.get('tool')=='ask_user'],
                'deterministic':{k:row.get(k) for k in ('n_citations','citation_validity','localization','grounded_citation_rate','status','stop_reason')}}
            with launch_scope(launch_id):
                result, tracer = run_cancellable(row['system'], '', row['repo'], settings, trace,
                    cancel_event=cancelled, _snapshot=snapshots.get(row['repo']), _judgment=(task,row['answer']), _judgment_metadata=metadata, _judge_kind=judge_kind, _judge_context=context)
            if result.get('error') is None and ('review' if judge_kind=='contract' else 'coverage') in result:
                return {**metadata, **result, 'execution_mode':'live-judge', 'trace':trace.relative_to(out).as_posix()}
            diagnostics = budget_diagnostics(tracer.events)
            return {**metadata, 'error':result.get('stop_reason','worker_error'),
                'judge_cost_usd':diagnostics.pop('settled_cost_usd'), **diagnostics,
                'execution_mode':'live-judge', 'trace':trace.relative_to(out).as_posix()}
        for row in _bounded(todo, grade, workers, cancelled):
            _append(judg_path, row)
    print(write_report(out, locked=True))
    if judge_kind == 'contract':
        from .contract_report import write_report as write_contract_report
        print(write_contract_report(out))


def _recover_attempts(out, config, tasks):
    """Index a trace left by coordinator death before its terminal row was appended."""
    indexed = {row.get('trace') for row in _read_rows(out / 'runs.jsonl')}
    by_id = {task['id']:task for task in tasks}
    for path in sorted((out / 'traces').glob('*/*.jsonl')):
        relative = path.relative_to(out).as_posix()
        if relative in indexed or path.parent.name not in config['systems']:
            continue
        try:
            task_id, repetition = path.stem.rsplit('__r', 1)
            repeat = int(repetition.split('_', 1)[0])
            task = by_id[task_id]
            events = load_trace(path, allow_partial=True)
        except (ValueError, KeyError):
            continue  # Foreign files are not invented attempts.
        if not 1 <= repeat <= config['runs']:
            continue
        diagnostics = budget_diagnostics(events)
        row = dict(system=path.parent.name, variant=path.parent.name, task_id=task_id,
            run=repeat, repo=task['repo'], category=task['category'], trace=relative,
            attempt_id=path.stem, error='coordinator_interrupted', retryable=True,
            answer='', execution_mode='live-agent', source_sha256=config['source_sha256'],
            experiment_fingerprint=config['fingerprint'], git_commit=config['git_commit'], **diagnostics)
        if diagnostics['settled_cost_usd'] is not None:
            row['cost_usd'] = diagnostics['settled_cost_usd']
        _append(out / 'runs.jsonl', row)


def _recover_judgments(out, config, *, judge_file='judgments.jsonl', judge_directory='judge-traces'):
    """Preserve predispatch-linked judge traces before scheduling any retry."""
    indexed = {row.get('trace') for row in _read_rows(out / judge_file)}
    agents = {(r.get('system'), r.get('task_id'), r.get('run'), r.get('attempt_id'))
              for r in _read_rows(out / 'runs.jsonl')}
    for path in sorted((out / judge_directory).glob('*.jsonl')):
        relative = path.relative_to(out).as_posix()
        if relative in indexed:
            continue
        events = load_trace(path, allow_partial=True)
        start = next((e for e in events if e.get('action') == 'judge_start'), None)
        if not start or start.get('experiment_fingerprint') != config['fingerprint']:
            continue
        keys = ('system', 'task_id', 'run', 'attempt_id')
        if tuple(start.get(k) for k in keys) not in agents:
            continue
        diagnostics = budget_diagnostics(events)
        row = {k: start.get(k) for k in (*keys, 'variant', 'judgment_attempt_id',
                'retry_of_judgment', 'experiment_fingerprint', 'launch_id', 'judge_kind')}
        row.update(error='coordinator_interrupted', execution_mode='live-judge', trace=relative,
                   judge_cost_usd=diagnostics.pop('settled_cost_usd'), **diagnostics)
        _append(out / judge_file, row)


def replay(source: Path, destination: Path):
    """Copy saved attempts and rebuild their report; no agent/judge or new outcomes."""
    if source.resolve() == destination.resolve() or source.resolve() in destination.resolve().parents:
        raise ValueError('replay destination must be outside source')
    with experiment_lock(source):
        if destination.exists():
            raise FileExistsError('choose a new replay directory')
        shutil.copytree(source, destination, ignore=shutil.ignore_patterns('.evaluation.lock'))
    with experiment_lock(destination):
        (destination / 'replay.json').write_text(json.dumps({'mode':'offline-replay',
            'source':str(source.resolve()), 'new_model_runs':0}), encoding='utf-8')
        return write_report(destination, locked=True)


def rescore(out: Path, destination: Path) -> str:
    """Rescore an archival experiment into a new directory, preserving the originals."""
    if out.resolve() == destination.resolve() or out.resolve() in destination.resolve().parents:
        raise ValueError('rescore destination must be outside the source experiment')
    with experiment_lock(out):
        if destination.exists():
            raise FileExistsError('rescore destination already exists; choose a new directory')
        shutil.copytree(out, destination, ignore=shutil.ignore_patterns('.evaluation.lock'))
    with experiment_lock(destination):
        _rescore(destination)
        return write_report(destination, locked=True)


def _rescore(out: Path) -> None:
    """Recompute deterministic metrics from saved traces (e.g. after fixing a metric)."""
    config = json.loads((out / 'config.json').read_text(encoding='utf-8')) if (out / 'config.json').exists() else {}
    snapshots = {}
    if config.get('task_set', '').startswith('contract-'):
        from .evaluation_contract import load_contract, RELEASE_DIR
        release_path = Path(config['contract_release_path']) if config.get('contract_release_path') else RELEASE_DIR
        loaded, snapshots = load_contract(config['task_set'].removeprefix('contract-'),
                                          allow_holdout=True, release_dir=release_path)
        release_fingerprint = json.loads((release_path / 'manifest.json').read_text(encoding='utf-8'))['fingerprint']
        if config.get('release_fingerprint'):
            if config['release_fingerprint'] != release_fingerprint:
                raise ValueError('rescore release differs from the recorded experiment')
        else:
            # Older contract configurations pinned selected tasks and snapshots,
            # rather than the complete release. Require both identities.
            selected = [task for task in loaded if task['id'] in config.get('task_ids', [])]
            identities = {name: {'commit': snapshot.commit, 'tag': snapshot.tag}
                          for name, snapshot in snapshots.items()}
            if (not selected or len(selected) != len(config.get('task_ids', []))
                    or canonical_hash(selected) != config.get('task_file_sha256')
                    or identities != config.get('snapshots')):
                raise ValueError('legacy rescore task/snapshot identity is missing or changed')
    else:
        loaded = load_tasks('eval') + load_tasks('dev')
    tasks = {t['id']:t for t in loaded}
    rows = _read_rows(out / "runs.jsonl")
    new_rows = []
    for r in rows:
        if r.get("error"):
            new_rows.append(r)
            continue
        events = load_trace(out / r["trace"])
        final = next(e for e in events if e["event"] == "final")
        end = next(e for e in events if e["event"] == "run_end")
        task = tasks[r["task_id"]]
        snapshot = snapshots.get(task['repo']) or Snapshot.load(task['repo'])
        # Legacy search traces marked a whole line seen even when only its prefix was shown.
        # Remove that evidence; a later read_lines can still supply complete coverage.
        for e in events:
            if e.get('event') == 'tool_result' and e.get('tool') == 'search':
                e['evidence'] = [ev for ev in e.get('evidence', [])
                                 if len(snapshot.lines(ev[0])[ev[1] - 1].strip()) <= 160]
        evidence = [ev for e in events if e["event"] == "tool_result" for ev in e.get("evidence", [])]
        result = {"answer": final["answer"], "status": final["status"], "stop_reason": final["stop_reason"],
                  "evidence": evidence, "totals": end["totals"]}
        r.update(compute_metrics(task, result, events, snapshot))
        new_rows.append(r)
    target = out / "runs.rescored.tmp"
    target.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in new_rows),
                                    encoding="utf-8")
    target.replace(out / "runs.jsonl")
    from .experiment import provenance
    (out / 'rescore.json').write_text(json.dumps({
        'mode': 'offline-rescore',
        'method': 'full interval coverage; truncated legacy search lines excluded',
        'source': provenance(), 'preserves_original_traces_and_judgments': True,
    }, indent=2), encoding='utf-8')
