"""Read-only tools over a frozen repository snapshot.

Every tool either returns a text observation or raises ToolError. The agent
loop turns ToolError into an "ERROR: ..." observation so the model can recover
instead of the run crashing.
"""

import fnmatch
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from .citations import parse_citations
from .config import SNAPSHOT_DIR, Settings

TEXT_SUFFIXES = {".py", ".md", ".rst", ".txt", ".toml", ".cfg", ".ini", ".html", ".json", ".css", ".flaskenv"}


class ToolError(Exception):
    def __init__(self, message: str, kind: str = "tool_error"):
        super().__init__(message)
        self.kind = kind


@dataclass
class Snapshot:
    name: str
    root: Path
    commit: str
    tag: str
    _lines: dict = field(default_factory=dict, repr=False)

    @classmethod
    def load(cls, name: str) -> "Snapshot":
        meta = json.loads((SNAPSHOT_DIR / "snapshots.json").read_text(encoding="utf-8"))
        if name not in meta:
            raise ValueError(f"unknown snapshot {name!r}, available: {sorted(meta)}")
        m = meta[name]
        return cls(name=name, root=(SNAPSHOT_DIR / m["path"]).resolve(), commit=m["commit"], tag=m["tag"])

    @property
    def label(self) -> str:
        return f"{self.name}@{self.commit[:7]}"

    def files(self) -> list[str]:
        out = []
        for p in sorted(self.root.rglob("*")):
            if p.is_file() and not p.is_symlink() and (p.suffix in TEXT_SUFFIXES or p.name in {"LICENSE", "NOTICE"}):
                out.append(p.relative_to(self.root).as_posix())
        return out

    def resolve(self, rel_path: str) -> Path:
        """Map a repo-relative path to a file inside the snapshot, or raise."""
        rel_path = (rel_path or "").strip().replace("\\", "/")
        if rel_path.startswith("./"):
            rel_path = rel_path[2:]
        if not rel_path:
            raise ToolError("empty path", "bad_path")
        p = (self.root / rel_path)
        if p.is_symlink():
            raise ToolError(f"{rel_path} is a symlink, which is not allowed", "bad_path")
        p = p.resolve()
        if self.root not in p.parents:
            raise ToolError(f"{rel_path} is outside the snapshot", "bad_path")
        if not p.is_file():
            raise ToolError(f"file not found: {rel_path}. Use list_files to see valid paths.", "not_found")
        return p

    def lines(self, rel_path: str) -> list[str]:
        p = self.resolve(rel_path)
        key = p.relative_to(self.root).as_posix()
        if key not in self._lines:
            self._lines[key] = p.read_text(encoding="utf-8", errors="replace").splitlines()
        return self._lines[key]

    def check_ref(self, path: str, start: int, end: int) -> tuple[bool, str]:
        try:
            n = len(self.lines(path))
        except ToolError as e:
            return False, str(e)
        if start < 1 or end < start:
            return False, f"invalid range {start}-{end}"
        if end > n:
            return False, f"range ends at {end} but {path} has only {n} lines"
        return True, "ok"


# ---------------------------------------------------------------- tool functions
# Each returns (observation_text, evidence) where evidence is a list of
# (path, start, end) line ranges the model has now seen.

def list_files(snap: Snapshot, settings: Settings, pattern: str) -> tuple[str, list]:
    pattern = (pattern or "*").strip()
    files = snap.files()
    hits = [f for f in files if fnmatch.fnmatch(f, pattern) or fnmatch.fnmatch(f, f"*{pattern}*")]
    if not hits:
        return (f"No files match {pattern!r}. Try a broader pattern like '*.py' or 'src/*'."), []
    shown = hits[:100]
    rows = [f"{f} ({len(snap.lines(f))} lines)" for f in shown]
    more = f"\n... {len(hits) - len(shown)} more, narrow the pattern" if len(hits) > len(shown) else ""
    return f"{len(hits)} file(s) match {pattern!r}:\n" + "\n".join(rows) + more, []


def search(snap: Snapshot, settings: Settings, query: str, path_filter: str | None = None) -> tuple[str, list]:
    query = (query or "").strip()
    if not query:
        raise ToolError("query must not be empty", "bad_args")
    needle = query.lower()
    files = snap.files()
    if path_filter:
        files = [f for f in files if fnmatch.fnmatch(f, path_filter) or fnmatch.fnmatch(f, f"*{path_filter}*")]
        if not files:
            return f"No files match path_filter {path_filter!r}, so nothing was searched.", []
    start = time.perf_counter()
    hits = []
    total = 0
    for f in files:
        if time.perf_counter() - start > settings.search_timeout_s:
            raise ToolError(f"search timed out after {settings.search_timeout_s}s; use a path_filter", "timeout")
        for i, line in enumerate(snap.lines(f), 1):
            if needle in line.lower():
                total += 1
                if len(hits) < settings.max_search_hits:
                    hits.append((f, i, line.strip()[:160]))
    if not hits:
        where = f" in files matching {path_filter!r}" if path_filter else ""
        return (f"No matches for {query!r}{where}. Search is a case-insensitive literal substring; "
                "try a shorter identifier or a different word."), []
    rows = [f"{f}:{i}: {text}" for f, i, text in hits]
    more = f"\n... {total - len(hits)} more matches not shown, refine the query or path_filter" if total > len(hits) else ""
    evidence = [(f, i, i) for f, i, _ in hits]
    return f"{total} match(es) for {query!r}:\n" + "\n".join(rows) + more, evidence


def read_lines(snap: Snapshot, settings: Settings, path: str, start: int, end: int) -> tuple[str, list]:
    lines = snap.lines(path)
    n = len(lines)
    try:
        start, end = int(start), int(end)
    except (TypeError, ValueError):
        raise ToolError("start and end must be integers", "bad_args")
    if start < 1:
        start = 1
    if start > n:
        raise ToolError(f"start={start} is past the end of {path} ({n} lines)", "bad_range")
    note = ""
    if end < start:
        raise ToolError(f"end ({end}) is before start ({start})", "bad_range")
    if end - start + 1 > settings.max_read_lines:
        end = start + settings.max_read_lines - 1
        note = f"\n[truncated to {settings.max_read_lines} lines per call]"
    end = min(end, n)
    body = "\n".join(f"{i:>5}| {lines[i - 1]}" for i in range(start, end + 1))
    return f"{path} lines {start}-{end} of {n}:\n{body}{note}", [(path, start, end)]


def check_citations(snap: Snapshot, settings: Settings, references: list[str]) -> tuple[str, list]:
    if not references:
        raise ToolError("references must be a non-empty list like ['src/x.py:10-20']", "bad_args")
    rows = []
    for ref in references:
        parsed = parse_citations(ref)
        if not parsed:
            rows.append(f"{ref}: INVALID (expected format path/to/file.py:START-END)")
            continue
        c = parsed[0]
        ok, why = snap.check_ref(c.path, c.start, c.end)
        rows.append(f"{ref}: {'valid' if ok else 'INVALID (' + why + ')'}")
    return "\n".join(rows), []


# ---------------------------------------------------------------- schemas
def _fn(name: str, description: str, props: dict) -> dict:
    return {
        "type": "function",
        "name": name,
        "description": description,
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": props,
            "required": list(props),
            "additionalProperties": False,
        },
    }


REASON = {"type": "string", "description": "One sentence: which open question this action answers and why."}

TOOL_SCHEMAS = [
    _fn("list_files", "List snapshot files whose repo-relative path matches a glob pattern (e.g. 'src/requests/*.py').",
        {"pattern": {"type": "string"}, "reason": REASON}),
    _fn("search", "Case-insensitive literal text search. Returns path:line: text for each hit (max 30).",
        {"query": {"type": "string"},
         "path_filter": {"type": ["string", "null"], "description": "Optional glob to restrict files, or null."},
         "reason": REASON}),
    _fn("read_lines", "Read a numbered excerpt of a file (at most 200 lines per call).",
        {"path": {"type": "string"}, "start": {"type": "integer"}, "end": {"type": "integer"}, "reason": REASON}),
    _fn("check_citations", "Check that citations like 'src/x.py:10-20' point to existing files and line ranges.",
        {"references": {"type": "array", "items": {"type": "string"}}, "reason": REASON}),
    _fn("ask_user", "Ask the developer one question when a missing requirement would change the recommendation.",
        {"question": {"type": "string"}, "reason": REASON}),
    _fn("finish", "Deliver the final answer and stop the investigation.",
        {"answer": {"type": "string", "description": "Final answer in the required markdown format with citations."},
         "status": {"type": "string", "enum": ["complete", "partial", "needs_clarification"]},
         "reason": {"type": "string", "description": "Why you are stopping now."}}),
]

REPO_TOOLS = {"list_files": list_files, "search": search, "read_lines": read_lines, "check_citations": check_citations}
