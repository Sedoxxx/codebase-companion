"""Read-only tools over a frozen repository snapshot.

Every tool either returns a text observation or raises ToolError. The agent
loop turns ToolError into an "ERROR: ..." observation so the model can recover
instead of the run crashing.
"""

import fnmatch
import json
import hashlib
import subprocess
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

from .citations import parse_citations
from .config import SNAPSHOT_DIR, Settings
from .privacy import PrivacyPolicy

TEXT_SUFFIXES = {".py", ".md", ".rst", ".txt", ".toml", ".cfg", ".ini", ".html", ".json", ".css", ".flaskenv", ".yaml", ".yml"}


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
    _files: tuple[str, ...] | None = field(default=None, repr=False)
    max_file_bytes: int = 2_000_000
    policy: PrivacyPolicy = field(default_factory=PrivacyPolicy, repr=False)

    @classmethod
    def from_path(cls, root: Path, *, max_file_bytes: int = 2_000_000, policy: PrivacyPolicy | None = None) -> "Snapshot":
        """Freeze tracked working-tree text in memory; never execute repository code."""
        root = root.resolve()
        top = subprocess.run(['git', '-C', str(root), 'rev-parse', '--show-toplevel'],
                             capture_output=True, text=True, check=True).stdout.strip()
        if Path(top).resolve() != root:
            raise ValueError('--repo-path must point to the Git repository root')
        raw = subprocess.run(['git', '-C', str(root), 'ls-files', '-z'],
                             capture_output=True, check=True).stdout
        snapshot = cls(root.name, root, '', 'local working tree', max_file_bytes=max_file_bytes, policy=policy or PrivacyPolicy())
        digest = hashlib.sha256(repr(snapshot.policy).encode())
        for name in sorted(set(raw.decode().split('\0')) - {''}):
            path = Path(name)
            if not snapshot.policy.allows_path(name):
                continue
            if (path.suffix not in TEXT_SUFFIXES or name.startswith(('results/', 'data/snapshots/')) or
                    any(part.startswith('.') or part.lower() in {'credentials', 'secrets'} for part in path.parts) or
                    any(word in path.stem.lower() for word in ('credential', 'secret', 'private_key'))):
                continue
            try:
                resolved = snapshot.resolve(name)
                if resolved.stat().st_size > snapshot.max_file_bytes:
                    continue
                text = snapshot.policy.sanitize_text(resolved.read_text(encoding='utf-8'))
            except (ToolError, OSError, UnicodeError):
                continue
            snapshot._lines[name] = text.splitlines()
            digest.update(name.encode() + b'\0' + text.encode() + b'\0')
        snapshot._files = tuple(sorted(snapshot._lines))
        snapshot.commit = digest.hexdigest()
        return snapshot

    @classmethod
    def load(cls, name: str, *, policy: PrivacyPolicy | None = None) -> "Snapshot":
        meta = json.loads((SNAPSHOT_DIR / "snapshots.json").read_text(encoding="utf-8"))
        if name not in meta:
            raise ValueError(f"unknown snapshot {name!r}, available: {sorted(meta)}")
        m = meta[name]
        return cls(name=name, root=(SNAPSHOT_DIR / m["path"]).resolve(), commit=m["commit"], tag=m["tag"], policy=policy or PrivacyPolicy())

    @property
    def label(self) -> str:
        return f"{self.name}@{self.commit[:7]}"

    def files(self) -> list[str]:
        if self._files is None:
            out = []
            for p in sorted(self.root.rglob("*")):
                if p.is_file() and not p.is_symlink() and (p.suffix in TEXT_SUFFIXES or p.name in {"LICENSE", "NOTICE"}):
                    try:
                        self.resolve(p.relative_to(self.root).as_posix())
                    except ToolError:
                        continue
                    out.append(p.relative_to(self.root).as_posix())
            self._files = tuple(out)
        return list(self._files)

    def resolve(self, rel_path: str) -> Path:
        """Map a repo-relative path to a file inside the snapshot, or raise."""
        rel_path = (rel_path or "").strip().replace("\\", "/")
        if rel_path.startswith("./"):
            rel_path = rel_path[2:]
        if not rel_path:
            raise ToolError("empty path", "bad_path")
        if Path(rel_path).is_absolute() or ".." in Path(rel_path).parts:
            raise ToolError("path is outside the snapshot", "bad_path")
        if not self.policy.allows_path(rel_path):
            raise ToolError("path excluded by privacy policy", "excluded_path")
        p = (self.root / rel_path)
        if p.is_symlink() or any(parent.is_symlink() for parent in p.parents if parent != self.root):
            raise ToolError(f"{rel_path} is a symlink, which is not allowed", "bad_path")
        p = p.resolve()
        if self.root not in p.parents:
            raise ToolError(f"{rel_path} is outside the snapshot", "bad_path")
        if self._files is not None and p.relative_to(self.root).as_posix() not in self._files:
            raise ToolError("path is not in this snapshot's allowed file set", "bad_path")
        if not p.is_file():
            raise ToolError(f"file not found: {rel_path}. Use list_files to see valid paths.", "not_found")
        return p

    def lines(self, rel_path: str) -> list[str]:
        key = str(rel_path).removeprefix('./').replace('\\', '/')
        if Path(key).is_absolute() or ".." in Path(key).parts:
            raise ToolError("path is outside the snapshot", "bad_path")
        if not self.policy.allows_path(key):
            raise ToolError("path excluded by privacy policy", "excluded_path")
        if key in self._lines:
            return self._lines[key]
        p = self.resolve(rel_path)
        key = p.relative_to(self.root).as_posix()
        if key not in self._lines:
            try:
                if p.stat().st_size > self.max_file_bytes:
                    raise ToolError("file exceeds snapshot size limit", "too_large")
                self._lines[key] = self.policy.sanitize_text(p.read_text(encoding="utf-8", errors="replace")).splitlines()
            except OSError as e:
                raise ToolError(f"cannot read {rel_path}: {type(e).__name__}", "read_error") from e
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
    return (f"{len(hits)} file(s) match {pattern!r}:\n" + "\n".join(rows) + more)[:settings.max_observation_chars], []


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
    header = f"{total} match(es) for {query!r}:\n"
    selected, evidence = [], []
    used = len(header)
    for (f, i, text), row in zip(hits, rows):
        if used + len(row) + 1 > settings.max_observation_chars:
            break
        selected.append(row)
        used += len(row) + 1
        if len(snap.lines(f)[i - 1].strip()) <= 160:
            evidence.append((f, i, i))
    result = header + "\n".join(selected)
    return (result + more)[:settings.max_observation_chars], evidence


def _retrieval_tool(snap: Snapshot, settings: Settings, query: str, path_filter: str | None,
                    *, exact: bool = False) -> tuple[str, list]:
    from .retrieval import ranked_hits, symbol_hits

    query = (query or "").strip()
    if not query:
        raise ToolError("query must not be empty", "bad_args")
    if exact and any(not part.isidentifier() for part in query.split('.')):
        raise ToolError("symbol must be an identifier or qualified Python name", "bad_args")
    deadline = time.perf_counter() + settings.search_timeout_s
    try:
        hits = (symbol_hits if exact else ranked_hits)(
            snap, query, path_filter=path_filter,
            limit=min(20, settings.max_search_hits), deadline=deadline)
    except TimeoutError as e:
        raise ToolError("retrieval timed out; use a narrower path_filter", "timeout") from e
    header = f"{'Exact-symbol' if exact else 'Ranked lexical'} results for {query!r} (snapshot {snap.commit}):\n"
    return _format_hits(snap, settings, hits, header)


def _format_hits(snap, settings, hits, header):
    if len(header) > settings.max_observation_chars:
        return "Query too long for observation budget."[:settings.max_observation_chars], []
    if not hits:
        return (header + "No matches. Try a different identifier or literal search.")[:settings.max_observation_chars], []
    rows, evidence = [], []
    used = len(header)
    for hit in hits:
        # Whole source lines only: a clipped prefix must never become evidence.
        text = snap.lines(hit.path)[hit.start - 1]
        row = f"{hit.path}:{hit.start}: [{hit.kind}; {hit.score:.6f}] {text}"
        if used + len(row) + 1 > settings.max_observation_chars:
            continue
        rows.append(row)
        evidence.append((hit.path, hit.start, hit.end))
        used += len(row) + 1
    if not rows:
        return (header + "Matching source lines exceed observation budget; use read_lines with a larger budget.")[:settings.max_observation_chars], []
    return header + "\n".join(rows), evidence


def ranked_search(snap: Snapshot, settings: Settings, query: str, path_filter: str | None = None) -> tuple[str, list]:
    """Rank source lines by identifier-aware BM25; preserve literal search separately."""
    return _retrieval_tool(snap, settings, query, path_filter)


def lookup_symbol(snap: Snapshot, settings: Settings, symbol: str, path_filter: str | None = None) -> tuple[str, list]:
    """Find exact definitions then bounded textual references without executing code."""
    return _retrieval_tool(snap, settings, symbol, path_filter, exact=True)


def navigate_symbol(snap: Snapshot, settings: Settings, symbol: str, depth: int) -> tuple[str, list]:
    from .navigation import navigation_hits

    try:
        hits = navigation_hits(snap, symbol, depth=depth, limit=min(30, settings.max_search_hits),
                               deadline=time.perf_counter() + settings.search_timeout_s)
    except ValueError as error:
        raise ToolError(str(error), 'bad_args') from error
    except TimeoutError as error:
        raise ToolError('navigation timed out', 'timeout') from error
    header = (f"Static local import/alias candidates for {symbol!r}, depth={depth} "
              f"(snapshot {snap.commit}). Uncertain edges: no runtime dispatch or scope resolution.\n")
    return _format_hits(snap, settings, hits, header)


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
    # Keep complete lines only, so evidence cannot include unseen trailing text.
    rows, used = [], len(path) + 200
    actual_end = start - 1
    for i in range(start, end + 1):
        row = f"{i:>5}| {lines[i - 1]}"
        if used + len(row) + 1 > settings.max_observation_chars:
            break
        rows.append(row)
        actual_end, used = i, used + len(row) + 1
    if not rows:
        raise ToolError("line exceeds remaining observation budget", "too_large")
    if actual_end < end:
        note += "\n[truncated to observation character limit]"
    body = "\n".join(rows)
    return f"{path} lines {start}-{actual_end} of {n}:\n{body}{note}", [(path, start, actual_end)]


def find_callers(snap: Snapshot, settings: Settings, symbol: str) -> tuple[str, list]:
    if not symbol.isidentifier():
        raise ToolError("symbol must be a bare Python identifier", "bad_args")
    header = ("Lexical call candidates (not a runtime call graph; definitions may also match). "
              "Read enclosing code to identify the caller and dispatch conditions.\n")
    if len(header) >= settings.max_observation_chars:
        raise ToolError("remaining observation budget is too small", "too_large")
    obs, evidence = search(snap, replace(settings, max_observation_chars=settings.max_observation_chars - len(header)),
                           f"{symbol}(", "*.py")
    return header + obs, evidence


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

BASE_TOOL_SCHEMAS = TOOL_SCHEMAS.copy()
CONTRACT_TOOL_SCHEMAS = BASE_TOOL_SCHEMAS[:-2] + [
    _fn("ask_user", "Ask at most one targeted question per investigation, only when its reply changes the recommendation.",
        {"question": {"type": "string"}, "reason": REASON}),
    _fn("finish", "Deliver the final answer and stop the investigation.",
        {"answer": {"type": "string", "description": "Final answer in the required markdown format with citations."},
         "status": {"type": "string", "enum": ["complete", "partial", "needs_clarification"],
                    "description": "complete: answerable; partial: insufficient evidence; needs_clarification: an unresolved requirement changes the recommendation."},
         "reason": REASON}),
]

TOOL_SCHEMAS += [
    _fn("ranked_search", "Rank source lines with identifier-aware BM25 and bounded path boosts (max 20). Literal search remains available.",
        {"query": {"type": "string"}, "path_filter": {"type": ["string", "null"]}, "reason": REASON}),
    _fn("lookup_symbol", "Find case-sensitive Python definitions and textual references for an exact identifier or qualified name (max 20). References are not resolved call edges.",
        {"symbol": {"type": "string"}, "path_filter": {"type": ["string", "null"]}, "reason": REASON}),
]

VARIANT_TOOL_SCHEMAS = [
    _fn("assess_ticket", "Before exploring, decide whether a missing requirement changes your recommendation. "
        "Choose ask with one concrete question, or proceed with an empty question. Never infer ambiguity from task IDs.",
        {"decision": {"type": "string", "enum": ["ask", "proceed"]}, "question": {"type": "string"}, "reason": REASON}),
    _fn("find_callers", "Find bounded lexical call candidates for a bare Python symbol in .py files. "
        "Results can include definitions; not a complete call graph (aliases and dynamic calls may be missed). "
        "Read candidates to establish upstream context before finishing.",
        {"symbol": {"type": "string"}, "reason": REASON}),
]
TOOL_SCHEMAS.extend(VARIANT_TOOL_SCHEMAS)
TOOL_SCHEMAS.append(_fn('navigate_symbol',
    'Find bounded local imports, definitions, alias references and related tests. '
    'Candidates are uncertain, not a complete call graph. depth is 0, 1 or 2; max 30 results.',
    {'symbol': {'type': 'string'}, 'depth': {'type': 'integer', 'enum': [0, 1, 2]}, 'reason': REASON}))
TOOL_SCHEMAS.append(_fn("update_memory", "Replace the task's open questions and source-linked claims. Each claim must include observed citations.",
    {"open_questions": {"type": "array", "items": {"type": "string"}},
     "claims": {"type": "array", "items": {"type": "string"}}, "reason": REASON}))
TOOL_SCHEMAS.append(_fn('hybrid_search', 'Search indexed source chunks using lexical and semantic ranks. Read returned source lines as evidence.',
                        {'query': {'type': 'string'}, 'reason': REASON}))

REPO_TOOLS = {"list_files": list_files, "search": search, "read_lines": read_lines, "check_citations": check_citations,
              "ranked_search": ranked_search, "lookup_symbol": lookup_symbol}

REPO_TOOLS["find_callers"] = find_callers

REPO_TOOLS["navigate_symbol"] = navigate_symbol

from .hybrid import hybrid_search
REPO_TOOLS['hybrid_search'] = hybrid_search
