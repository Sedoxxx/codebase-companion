"""Parsing and checking of `path:start-end` citations in answers."""

import re
from dataclasses import dataclass

# matches src/requests/sessions.py:120-145, sessions.py:L120-L145, app.py:42
CITATION_RE = re.compile(
    r"(?P<path>[A-Za-z0-9_][A-Za-z0-9_./-]*\.[A-Za-z0-9]+):L?(?P<start>\d+)(?:\s*[-–]\s*L?(?P<end>\d+))?"
)


@dataclass(frozen=True)
class Citation:
    path: str
    start: int
    end: int

    def __str__(self) -> str:
        return f"{self.path}:{self.start}-{self.end}"

    def overlaps(self, path: str, start: int, end: int, tolerance: int = 0) -> bool:
        return self.path == path and self.start <= end + tolerance and start - tolerance <= self.end


def parse_citations(text: str) -> list[Citation]:
    out, seen = [], set()
    for m in CITATION_RE.finditer(text or ""):
        start = int(m.group("start"))
        end = int(m.group("end") or start)
        c = Citation(m.group("path"), start, end)
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def fully_observed(c: Citation, evidence: list[tuple[str, int, int]]) -> bool:
    """Require the union of observed intervals to cover every cited line."""
    cursor = c.start
    for start, end in sorted((s, e) for p, s, e in evidence if p == c.path):
        if start > cursor:
            break
        cursor = max(cursor, end + 1)
        if cursor > c.end:
            return True
    return False


def annotate_citations(answer: str, gate: dict) -> str:
    """Annotate original spellings, including L prefixes and single-line references."""
    invalid = {g['citation'] for g in gate['invalid']}
    unobserved = set(gate['unobserved'])

    def replace(match):
        start = int(match.group('start'))
        c = Citation(match.group('path'), start, int(match.group('end') or start))
        label = 'invalid citation' if str(c) in invalid else 'unobserved citation' if str(c) in unobserved else None
        return match.group(0) + (f' [{label}]' if label else '')

    return CITATION_RE.sub(replace, answer)


def check_answer(snapshot, answer: str, evidence: list[tuple[str, int, int]]) -> dict:
    """Validate every citation and check whether its lines were actually observed."""
    cites = parse_citations(answer)
    invalid, unobserved, valid = [], [], []
    for c in cites:
        ok, why = snapshot.check_ref(c.path, c.start, c.end)
        if not ok:
            invalid.append({"citation": str(c), "why": why})
            continue
        valid.append(str(c))
        if not fully_observed(c, evidence):
            unobserved.append(str(c))
    return {
        "n_citations": len(cites),
        "valid": valid,
        "invalid": invalid,
        "unobserved": unobserved,
    }
