"""Supervised investigation process; the parent alone owns the trace file."""
import multiprocessing as mp
import time
from pathlib import Path

from .agent import DEFAULT_USER_REPLY
from .config import Settings
from .privacy import DEFAULT_POLICY
from .runner import SYSTEMS
from .trace import Tracer


def _investigate(connection, stopped, request):
    from .llm import cancellation_scope
    from .budget import launch_scope
    launch_id = request.pop("_launch_id")
    judgment = request.pop("_judgment", None)
    judge_kind = request.pop("_judge_kind", "legacy")
    judge_context = request.pop("_judge_context", None)
    from .runner import run_system
    def ask(question):
        connection.send(('question', DEFAULT_POLICY.sanitize_text(question)))
        while not stopped.is_set():
            if connection.poll(0.05):
                return connection.recv()
        return DEFAULT_USER_REPLY
    forwarded = []
    def judge_event(event):
        forwarded.append(event)
        connection.send(('event', {'event': 'controller', **DEFAULT_POLICY.sanitize_value(event)}))
    try:
        with launch_scope(launch_id), cancellation_scope(stopped):
            if judgment is None:
                result, _ = run_system(**request, ask_user=ask, trace_path=None,
                    _event_sink=lambda record: connection.send(('event', record)))
            else:
                from .judge import judge_answer
                from .tools import Snapshot
                task, answer = judgment
                snapshot = request.get("_snapshot") or Snapshot.load(task["repo"])
                if judge_kind == "contract":
                    from .contract_judge import judge_contract
                    result = {**judge_contract(task, answer, snapshot, request["settings"],
                        context=judge_context, _event_sink=judge_event), "error": None}
                else:
                    result = {**judge_answer(task, answer, snapshot, request["settings"],
                        _event_sink=judge_event), "error": None}
        connection.send(('result', DEFAULT_POLICY.sanitize_value(result)))
    except Exception as error:
        # Never persist arbitrary exception strings, tracebacks or request data.
        for event in getattr(error, 'events', []):
            if event in forwarded:
                continue
            connection.send(('event', {'event':'controller', **DEFAULT_POLICY.sanitize_value(event)}))
        connection.send(('error', type(error).__name__))
    finally:
        connection.close()


def _partial(tracer, reason, started):
    calls = [e for e in tracer.events if e['event'] == 'model_call']
    finals = [e for e in tracer.events if e['event'] == 'final']
    totals = {'model_calls': len(calls),
              'tool_calls': sum(e['event'] == 'tool_call' for e in tracer.events),
              'steps': max((e.get('step', 0) for e in tracer.events), default=0),
              'latency_s': round(time.monotonic() - started, 3)}
    for key in ('input_tokens', 'cached_tokens', 'output_tokens', 'reasoning_tokens'):
        totals[key] = sum((e.get('usage') or {}).get(key, 0) or 0 for e in calls)
    totals['cost_usd'] = sum(e.get('cost_usd', 0) or 0 for e in calls)
    return {'answer': finals[-1].get('answer', '') if finals else '',
            'status': 'partial', 'stop_reason': reason,
            'evidence': [v for e in tracer.events if e['event'] == 'tool_result' for v in e.get('evidence', [])],
            'totals': totals, 'usage_complete': False, 'retryable': False}


def run_cancellable(system: str, ticket: str, repo: str, settings: Settings,
                    trace_path: Path | None, *, task_id=None, repo_path=None,
                    cancel_event=None, user_reply=DEFAULT_USER_REPLY,
                    on_question=None, poll_reply=None, on_event=None, shutdown_grace_s=1.0,
                    _target=None, _snapshot=None, _judgment=None, _judgment_metadata=None, _judge_kind="legacy", _judge_context=None):
    """Run in a spawn worker. UI callbacks must be nonblocking; no target code runs.

    `on_question(text)` displays a prompt; `poll_reply()` returns None until a
    response is available. `on_event(record)` receives sanitized trace progress.
    Without UI callbacks, use the trusted scripted reply.
    The cancellation event belongs to the caller and need not be multiprocessing.
    `_target` is a private deterministic test seam, never supplied by repository text.
    """
    settings.__post_init__()
    if _judge_kind not in {'legacy', 'contract'}:
        raise ValueError('unknown judge kind')
    if system not in SYSTEMS:
        raise ValueError('unknown investigation system')
    if not 0 <= shutdown_grace_s <= 10:
        raise ValueError('shutdown grace must be between 0 and 10 seconds')
    context = mp.get_context('spawn')
    connection, child = context.Pipe(duplex=True)
    stopped = context.Event()
    tracer = Tracer(trace_path, variant=system)  # Exclusive claim BEFORE spawning any paid work.
    from .budget import current_launch_id
    if _judgment_metadata is not None:
        tracer.log('controller', action='judge_start', launch_id=current_launch_id(), **_judgment_metadata)
    request = dict(system=system, ticket=ticket, repo=repo, settings=settings,
                   task_id=task_id, repo_path=repo_path, _snapshot=_snapshot,
                   _launch_id=current_launch_id(), _judgment=_judgment,
                   _judge_kind=_judge_kind, _judge_context=_judge_context)
    process = context.Process(target=_target or _investigate, args=(child, stopped, request))
    started = time.monotonic()
    deadline = started + settings.max_wall_seconds
    result = None
    reason = None
    waiting = False
    started_process = False
    try:
        if cancel_event is not None and cancel_event.is_set():
            reason = 'cancelled'
        else:
            process.start()
            started_process = True
            child.close()
        while reason is None and result is None:
            try:
                if cancel_event is not None and cancel_event.is_set():
                    reason = 'cancelled'
                    break
                if time.monotonic() >= deadline:
                    reason = 'wall_time'
                    break
                if waiting and poll_reply is not None:
                    reply = poll_reply()
                    if reply is not None:
                        connection.send(str(reply))
                        waiting = False
                if connection.poll(0.02):
                    kind, payload = connection.recv()
                    if kind == 'event':
                        # Child records are already redacted; parent repeats the boundary.
                        data = {k: v for k, v in payload.items() if k not in {'event', 'seq', 'ts', 'run_id', 'retention'}}
                        record = tracer.log(payload['event'], **data)
                        if on_event is not None:
                            on_event(record)
                    elif kind == 'question':
                        if on_question is not None and poll_reply is not None:
                            on_question(payload)
                            waiting = True
                        else:
                            connection.send(user_reply)
                    elif kind == 'result':
                        result = payload
                    elif kind == 'error':
                        tracer.log('controller', action='worker_error', error_kind=payload, retryable=False)
                        reason = 'worker_error'
                elif not process.is_alive():
                    reason = 'worker_error'
            except KeyboardInterrupt:
                reason = 'cancelled'
            except (EOFError, BrokenPipeError, ConnectionResetError):
                reason = 'worker_error'
        if reason is not None:
            result = _partial(tracer, reason, started)
            tracer.log('controller', action='worker_stop', stop_reason=reason, retryable=False,
                       usage_complete=False)
            tracer.log('final', answer=result['answer'], status='partial', stop_reason=reason)
            tracer.log('run_end', stop_reason=reason, totals=result['totals'], usage_complete=False)
        return result, tracer
    finally:
        stopped.set()
        if started_process:
            # Cooperative cancellation closes the SDK client via client_session.
            # SDKs that ignore their timeout are contained by process termination.
            process.join(shutdown_grace_s)
            if process.is_alive():
                process.terminate()
                process.join(0.5)
            if process.is_alive():
                process.kill()
                process.join(0.5)
            if process.is_alive():
                raise RuntimeError('investigation worker did not stop')
            process.close()
        connection.close()
        child.close()
