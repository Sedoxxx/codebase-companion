"""Structured JSONL trace: one JSON object per line, one line per event."""

import json
import os
import time
import uuid
from pathlib import Path

from .privacy import DEFAULT_POLICY


class Tracer:
    def __init__(self, path: Path | None, run_id: str | None = None, *, variant: str = "agent", retention: str = "redacted", event_sink=None):
        if retention not in {"redacted", "metadata", "off"}:
            raise ValueError("unknown trace retention mode")
        self.event_sink = event_sink
        self.retention = retention
        self.path = Path(path) if path and retention != "off" else None
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self.variant = variant
        self.seq = 0
        self.events: list[dict] = []
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # Explicit paths are exclusive too: never silently erase an earlier attempt.
            with os.fdopen(os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8"):
                pass

    def log(self, event: str, **data) -> dict:
        self.seq += 1
        rec = {"seq": self.seq, "ts": round(time.time(), 3), "run_id": self.run_id, "event": event, "retention": self.retention, **data, "variant": self.variant}
        if self.retention == "off":
            return {k: rec[k] for k in ("seq", "ts", "run_id", "event", "variant")}
        rec = DEFAULT_POLICY.sanitize_value(rec)
        if self.retention == "metadata":
            rec = {k: v for k, v in rec.items() if k in {"seq", "ts", "run_id", "event", "variant", "retention", "step", "tool", "ok", "error_kind", "chars", "new_evidence", "new_lines", "no_progress_streak", "model_call", "input_items", "usage", "cost_usd", "latency_s", "status", "stop_reason", "totals"}}
        self.events.append(rec)
        if self.event_sink is not None:
            self.event_sink(rec)
        if self.path:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec


def load_trace(path: Path, *, allow_partial: bool = False) -> list[dict]:
    """Read a snapshot; live readers may ignore an unfinished final JSONL line.

    Malformed newline-terminated records still fail instead of hiding corruption.
    """
    lines = Path(path).read_bytes().splitlines(keepends=True)
    if allow_partial and lines and not lines[-1].endswith(b'\n'):
        lines.pop()
    return [json.loads(line) for line in lines if line.strip()]


def format_trace(events: list[dict], full: bool = False) -> str:
    """Human-readable view of a trace, used by `companion show`."""
    out = []
    for e in events:
        kind = e["event"]
        if e.get("retention") == "metadata":
            details = {k: v for k, v in e.items() if k not in {"event", "retention"}}
            out.append(f"[{kind}] (metadata) {json.dumps(details, ensure_ascii=False)}")
            continue
        if kind == "run_start":
            out.append(f"== run {e['run_id']}  system={e['system']}  task={e.get('task_id')}  "
                       f"snapshot={e['snapshot']}  model={e['model']}")
            out.append(f"ticket: {e['ticket']}")
        elif kind == "model_call":
            u = e["usage"]
            out.append(f"\n[step {e['step']}] model call #{e['model_call']}  "
                       f"in={u['input_tokens']} (cached {u['cached_tokens']}) out={u['output_tokens']}  "
                       f"{e['latency_s']}s  ${e['cost_usd']:.5f}")
            for d in e.get("decisions", []):
                out.append(f"  decision: {d['tool']}({_short(d['args'], full)})")
                if d.get("reason"):
                    out.append(f"    reason: {d['reason']}")
            if e.get("text"):
                out.append(f"  text: {_short(e['text'], full)}")
        elif kind == "tool_result":
            status = "ok" if e["ok"] else f"ERROR[{e['error_kind']}]"
            out.append(f"  -> {e['tool']} {status}, {e['chars']} chars, new_evidence={e['new_evidence']}")
            out.append("     " + _short(e["observation"], full).replace("\n", "\n     "))
        elif kind in ("controller", "gate"):
            details = {k: v for k, v in e.items() if k not in ("seq", "ts", "run_id", "event")}
            out.append(f"  [{kind}] {json.dumps(details, ensure_ascii=False)}")
        elif kind == "final":
            out.append(f"\n== final (status={e['status']}, stop_reason={e['stop_reason']})\n{e['answer']}")
        elif kind == "run_end":
            t = e["totals"]
            out.append(f"\n== end: {t['model_calls']} model calls, {t['tool_calls']} tool calls, "
                       f"{t['input_tokens']}+{t['output_tokens']} tokens, ${t['cost_usd']:.4f}, {t['latency_s']}s")
    return "\n".join(out)


def _short(value, full: bool, limit: int = 300) -> str:
    s = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return s if full or len(s) <= limit else s[:limit] + " ..."
