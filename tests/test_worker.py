"""Spawn real processes with offline stand-ins, never a hosted provider."""
import json
import multiprocessing as mp
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

import pytest

from companion import llm
from companion.config import Settings
from companion.trace import Tracer, load_trace
from companion.worker import run_cancellable


def _fake_worker(connection, stopped, request):
    tracer = Tracer(None, event_sink=lambda e: connection.send(('event', e)))
    tracer.log('tool_result', tool='read_lines', ok=True, observation='api_key=sk-syntheticCanary012345678901234',
               chars=10, evidence=[['file.py', 1, 2]])
    mode = request['ticket']
    if mode == 'hang':
        time.sleep(60)  # Deliberately ignores both cooperative event and SDK timeout.
    if mode == 'cooperative':
        connection.send(('question', 'ready'))
        stopped.wait(20)
        Path(request['repo_path']).write_text('closed')
        return
    if mode == 'crash':
        raise RuntimeError('private exception detail')
    if mode == 'question':
        connection.send(('question', 'Choose a branch?'))
        reply = connection.recv()
    else:
        reply = 'answer'
    tracer.log('final', answer=reply, status='answered', stop_reason='finish')
    totals = dict(model_calls=0, tool_calls=0, input_tokens=0, output_tokens=0,
                  cost_usd=0.0, latency_s=0)
    tracer.log('run_end', stop_reason='finish', totals=totals)
    connection.send(('result', dict(answer=reply, status='answered', stop_reason='finish', evidence=[], totals=totals)))
    connection.close()


def _run(path, mode, **kwargs):
    return run_cancellable('agent', mode, 'requests', Settings(max_wall_seconds=5 if mode == 'hang' else 10), path,
                           _target=_fake_worker, **kwargs)


def test_hung_process_deadline_preserves_partial_and_no_lingering_child(tmp_path):
    before = {p.pid for p in mp.active_children()}
    start = time.monotonic()
    result, tracer = _run(tmp_path / 'trace', 'hang', shutdown_grace_s=0.05)
    assert time.monotonic() - start < 10
    assert result['status'] == 'partial' and result['stop_reason'] == 'wall_time'
    assert result['evidence'] == [['file.py', 1, 2]]
    assert result['usage_complete'] is False
    assert load_trace(tmp_path / 'trace')[-1]['usage_complete'] is False
    assert 'syntheticCanary' not in (tmp_path / 'trace').read_text(encoding='utf-8')
    assert {p.pid for p in mp.active_children()} == before


def test_cancel_cooperatively_closes_resources_and_preserves_attempt(tmp_path):
    cancelled = threading.Event()
    marker = tmp_path / 'closed'
    result, _ = _run(tmp_path / 'trace', 'cooperative', cancel_event=cancelled,
                     on_question=lambda _: cancelled.set(), poll_reply=lambda: None,
                     repo_path=marker, shutdown_grace_s=1)
    assert result['stop_reason'] == 'cancelled'
    assert marker.read_text(encoding='utf-8') == 'closed'


def test_precancelled_attempt_does_not_spawn_or_erase_existing_output(tmp_path):
    cancelled = threading.Event()
    cancelled.set()
    result, _ = _run(tmp_path / 'trace', 'hang', cancel_event=cancelled)
    assert result['stop_reason'] == 'cancelled'
    original = (tmp_path / 'trace').read_bytes()
    with pytest.raises(FileExistsError):
        _run(tmp_path / 'trace', 'success')
    assert (tmp_path / 'trace').read_bytes() == original


def test_concurrent_claim_one_writer_and_independent_attempt_after_failure(tmp_path):
    path = tmp_path / 'same'
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(_run, path, 'success') for _ in range(2)]
        results = []
        errors = []
        for future in futures:
            try:
                results.append(future.result())
            except FileExistsError:
                errors.append('exclusive')
    assert len(results) == len(errors) == 1
    ids = {e['run_id'] for e in load_trace(path)}
    assert len(ids) == 1
    failed, _ = _run(tmp_path / 'failed', 'crash')
    assert failed['stop_reason'] == 'worker_error'
    resumed, _ = _run(tmp_path / 'resumed', 'success')
    assert resumed['answer'] == 'answer'
    assert ids.isdisjoint({e['run_id'] for e in load_trace(tmp_path / 'resumed')})
    assert 'private exception' not in (tmp_path / 'failed').read_text(encoding='utf-8')


def test_question_roundtrip_without_blocking_callback(tmp_path):
    questions = []
    result, _ = _run(tmp_path / 'trace', 'question', on_question=questions.append,
                     poll_reply=lambda: 'chosen branch')
    assert questions == ['Choose a branch?'] and result['answer'] == 'chosen branch'


def test_unanswered_question_can_be_cancelled(tmp_path):
    cancelled = threading.Event()
    def question(_):
        cancelled.set()
    result, _ = _run(tmp_path / 'trace', 'question', cancel_event=cancelled,
                     on_question=question, poll_reply=lambda: None)
    assert result['stop_reason'] == 'cancelled'


def test_cancellation_before_dispatch_and_during_backoff_closes_client(monkeypatch):
    import httpx2 as httpx
    from openai import RateLimitError
    cancelled = threading.Event()
    factory = Mock()
    monkeypatch.setattr(llm, 'get_client', factory)
    cancelled.set()
    with llm.cancellation_scope(cancelled), pytest.raises(llm.InvestigationCancelled):
        llm.call_model(Settings(), 'ticket', [])
    factory.assert_not_called()
    cancelled.clear()
    client = Mock()
    factory.return_value = client
    response = httpx.Response(429, request=httpx.Request('POST', 'https://example.org'))
    client.responses.create.side_effect = RateLimitError('private detail', response=response, body=None)
    monkeypatch.setattr(llm, 'retry_delay', lambda *_: 30)
    timer = threading.Timer(0.05, cancelled.set)
    timer.start()
    try:
        with llm.cancellation_scope(cancelled), llm.client_session(Settings()), pytest.raises(llm.InvestigationCancelled) as caught:
            llm.call_model(Settings(), 'ticket', [])
    finally:
        timer.cancel()
        timer.join()
    assert client.responses.create.call_count == 1
    assert any(e.get("action") == "api_retry" for e in caught.value.events)
    client.close.assert_called_once()


@pytest.mark.parametrize('value', [float('nan'), float('inf'), 0, -1])
def test_nonfinite_deadline_cannot_disable_supervisor(value):
    with pytest.raises(ValueError):
        Settings(max_wall_seconds=value)


def test_real_worker_snapshot_failure_is_safe_and_precedes_sdk(tmp_path):
    result, tracer = run_cancellable('agent', 'offline', 'unknown-snapshot',
        Settings(max_wall_seconds=20), tmp_path / 'trace')
    assert result['stop_reason'] == 'worker_error'
    assert any(e.get('error_kind') == 'ValueError' for e in tracer.events)


def test_keyboard_interrupt_returns_safe_partial_instead_of_abandoning_child(tmp_path):
    def interrupt(_):
        raise KeyboardInterrupt
    result, _ = _run(tmp_path / 'trace', 'question', on_question=interrupt,
                     poll_reply=lambda: None)
    assert result['stop_reason'] == 'cancelled'
    assert load_trace(tmp_path / 'trace')[-1]['event'] == 'run_end'


def test_live_trace_reader_ignores_only_an_unfinished_tail(tmp_path):
    path = tmp_path / 'trace'
    path.write_text('{"event":"first"}\n{"event":')
    assert load_trace(path, allow_partial=True) == [{'event': 'first'}]
    with pytest.raises(json.JSONDecodeError):
        load_trace(path)
    with path.open('a') as f:
        f.write('"second"}\n')
    assert [e['event'] for e in load_trace(path, allow_partial=True)] == ['first', 'second']
    good = path.read_bytes()
    path.write_bytes(good + b'\xc3')
    assert len(load_trace(path, allow_partial=True)) == 2
    path.write_bytes(good)
    with path.open('a') as f:
        f.write('not json\n')
    with pytest.raises(json.JSONDecodeError):
        load_trace(path, allow_partial=True)


def test_progress_callback_receives_sanitized_events(tmp_path):
    progress = []
    result, tracer = _run(tmp_path / 'trace', 'success', on_event=progress.append)
    assert result['answer'] == 'answer'
    assert progress == tracer.events
    assert 'syntheticCanary' not in str(progress)
    assert progress[0]['event'] == 'tool_result'
