# Cancellable investigations (#13)

`companion ask` and `companion run` now run in a supervised **spawn process**. The parent owns the exclusive trace
file and accepts redacted events as they arrive. A second writer fails before
starting a worker. This avoids a forcibly stopped child leaving a half-written
JSONL line in the parent trace. Each attempt has a fresh run ID; resume does not
append to or overwrite an earlier trace.

```sh
python -m companion ask 'Where is the request hook dispatched?' --timeout 60
python -m companion run R01 --timeout 60
```

These are live commands, not offline validation examples: configure approved
credentials and shared budget controls before running them. This change makes
no provider calls in tests and does not authorize bypassing the project's budget
policy or unmerged spending guard. The independent pipeline milestone gate in
#25 remains unchanged.

The finite positive deadline includes process startup, snapshot loading, user
clarification, API waits and tools. Existing model/tool/context limits and bounded
SDK request timeouts still apply inside the child. Ctrl-C or a caller-supplied
`threading.Event` requests cancellation. API dispatch checks the cooperative event;
retry backoff wakes immediately when it is set. Normal exit and cooperative
cancellation close the lazily shared SDK client through `client_session`.

If the SDK ignores its timeout or another operation hangs, the parent waits up to
one second for cooperative shutdown, then terminates the process, with a kill
fallback. Shutdown adds at most the configured grace plus two half-second join
windows under normal OS scheduling. A process that cannot be reaped raises an
error; it is not reported as safely stopped. Force termination releases OS handles
but cannot guarantee SDK `close()` or arbitrary Python `finally` blocks ran.
Provider work may continue remotely, and in-flight charges remain unknown.
Never release an unsettled budget reservation merely because a worker stopped.

## Partial results and retries

A stopped worker returns `status=partial`, with `stop_reason=cancelled`, `wall_time`
or `worker_error`. Already received evidence and any finalized answer are preserved.
Trace controller/final/run_end records mark the interruption; no complete answer
is fabricated from partial model prose. Totals include **observed completed calls
only**, with `usage_complete=False`; zero observed usage is not a zero-charge
claim. CLI output prints this distinction. Direct embedders must preserve this marker before interpreting observed totals
as total spend. The existing evaluator remains unchanged in this PR.

Transient/permanent SDK failure classification stays in `llm.call_model`: bounded
transient failures can be retried; authentication, bad requests and quota failures
are permanent. Supervisor failures/cancellation are not automatically retried.
Existing evaluator resume retries previously recorded transient failures into new
UUID trace paths and preserves the earlier rows. An explicit new investigation can
restart after cancellation without touching the stopped attempt.

The existing evaluator and its judge stage retain their synchronous/threaded
runner and existing SDK deadlines. Supervising those stages belongs to #31 and
must coordinate with the shared launch ledger in #35: spawning a new process per
evaluation task would otherwise reset its per-launch budget identity. This PR
supervises one investigation per `ask`/`run` command; it does not change evaluation
concurrency, retry policy or launch accounting. No target-repository code or tests
are executed.

## Embedding and UI

`companion.worker.run_cancellable` returns the same result/Tracer pair as the
synchronous runner, plus interruption metadata where relevant. A custom UI can
provide nonblocking `on_question(text)`, `poll_reply()` and `on_event(record)` callbacks.
The event callback receives sanitized records after parent trace retention; the reply callback
returns None until a reply is ready. The event loop continues checking cancellation
and the deadline while waiting. Without UI callbacks the worker uses the supplied
trusted scripted reply. The CLI uses terminal polling rather than a background
input thread, so cancellation does not leave a reader consuming a later attempt's
input. POSIX terminal input and Windows console polling have separate paths.
These callbacks are trusted application code and must not block the supervisor.

`runner.run_system` remains the synchronous compatibility API for direct embedders;
it does not provide process containment by itself. Use the supervised wrapper when
requiring a hard deadline. Applications calling it must use Python's standard
`if __name__ == '__main__'` guard so spawn cannot recursively start investigations.
SDK/session state is created within each child, not inherited across fork.

## Offline validation

`tests/test_worker.py` starts real spawned processes with synthetic targets for
hung calls, cooperative shutdown, cancellation while awaiting clarification,
concurrent exclusive output claims, crash recovery and independent attempt IDs.
Mocked SDK tests verify cancellation before dispatch and during retry backoff,
and client closure. A real worker is also exercised with an unknown snapshot,
which fails before client creation. Existing authentication/permanent/transient
and evaluator-resume regression tests remain in the full suite. No live agent,
provider shutdown, Windows console, or provider invoice validation is claimed.

`companion show` uses a live-reader snapshot that skips only an unfinished last
JSONL line while an investigation writes it. Malformed newline-terminated records
still raise an error. Programmatic readers may request the same behavior with
`load_trace(path, allow_partial=True)`; strict loading remains the default.

Observed locally on 2026-10-27 (Python 3.12, isolated temporary environment):
full offline suite **105 passed**; the final UTF-8 live-reader refinement also
passed its focused regression. The CLI's pre-dispatch deadline smoke returned a
partial result with unknown in-flight usage. A built/installed wheel imported
existing task/snapshot resources and ran the same offline CLI deadline smoke
outside the checkout. No hosted requests were made. Remote CI is tracked in the PR.
