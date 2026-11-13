"""Deterministic lexical retrieval over allowed, frozen Snapshot text.

Each nonempty source line is a document. No imports, repository execution,
filesystem reads, persistent index, or model calls are performed here.
"""

import ast
import fnmatch
import math
import re
import time
from collections import Counter
from dataclasses import dataclass

_WORD = re.compile(r"[^\W\d]\w*|\d+", re.UNICODE)
_CAMEL = re.compile(r"[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|\d+")


@dataclass(frozen=True)
class Hit:
    snapshot: str
    path: str
    start: int
    end: int
    score: float
    kind: str = "lexical"


def tokens(text: str) -> list[str]:
    """Preserve whole identifiers and add snake/camel/acronym subwords."""
    result = []
    for word in _WORD.findall(text):
        pieces = [word.lower()]
        for part in word.split('_'):
            pieces.extend(x.lower() for x in _CAMEL.findall(part))
        # Don't count an unsplit identifier twice, but retain real occurrences.
        result.extend(dict.fromkeys(pieces))
    return result


def _check(deadline: float | None) -> None:
    if deadline is not None and time.perf_counter() >= deadline:
        raise TimeoutError("retrieval deadline exceeded")


def _paths(snapshot, path_filter: str | None, deadline: float | None):
    for path in sorted(snapshot.files()):
        _check(deadline)
        if not path_filter or fnmatch.fnmatch(path, path_filter) or fnmatch.fnmatch(path, f"*{path_filter}*"):
            yield path


def ranked_hits(snapshot, query: str, *, path_filter: str | None = None,
                limit: int = 20, deadline: float | None = None) -> list[Hit]:
    """BM25 (k1=1.2, b=.75), with bounded path and exact-identifier bonuses.

    Query terms are unique. Path bonus is at most .25 and exact full query
    identifier bonus at most .5. Neither can create a match without source terms.
    """
    terms = set(tokens(query))
    if not terms or limit < 1:
        return []
    # Two passes bound ranking memory to the result limit.
    document_count = 0
    total_length = 0
    df = Counter()
    for path in _paths(snapshot, path_filter, deadline):
        for text in snapshot.lines(path):
            _check(deadline)
            counts = Counter(tokens(text))
            if counts:
                document_count += 1
                total_length += sum(counts.values())
                df.update(counts.keys() & terms)
    if not document_count:
        return []
    avg = total_length / document_count
    query_words = set(_WORD.findall(query))
    ranked = []
    for path in _paths(snapshot, path_filter, deadline):
        path_bonus = .25 * len(set(tokens(path)) & terms) / len(terms)
        for line, text in enumerate(snapshot.lines(path), 1):
            _check(deadline)
            counts = Counter(tokens(text))
            overlap = counts.keys() & terms
            if not overlap:
                continue
            length = sum(counts.values())
            score = 0.0
            for term in sorted(overlap):
                idf = math.log(1 + (document_count - df[term] + .5) / (df[term] + .5))
                tf = counts[term]
                score += idf * tf * 2.2 / (tf + 1.2 * (.25 + .75 * length / avg))
            score += path_bonus
            if query_words:
                score += .5 * len(query_words & set(_WORD.findall(text))) / len(query_words)
            ranked.append(Hit(snapshot.commit, path, line, line, score))
            ranked.sort(key=lambda h: (-h.score, h.path, h.start, h.end))
            del ranked[limit:]
    return ranked



def symbol_hits(snapshot, symbol: str, *, path_filter: str | None = None,
                limit: int = 20, deadline: float | None = None) -> list[Hit]:
    """Case-sensitive exact Python definitions, then token references.

    A dotted name selects qualified definitions. References match the last name
    token and are explicitly labeled as references, not resolved call-graph edges.
    Unparseable Python degrades to textual references without execution.
    """
    if not symbol or any(not part.isidentifier() for part in symbol.split('.')) or limit < 1:
        return []
    leaf = symbol.split('.')[-1]
    definitions, references = [], []
    for path in _paths(snapshot, path_filter, deadline):
        lines = snapshot.lines(path)
        declared = set()
        if path.endswith('.py'):
            try:
                tree = ast.parse('\n'.join(lines))
            except (SyntaxError, ValueError, RecursionError, MemoryError):
                tree = None

            if tree is not None:
                pending = [(tree, '')]
                while pending:
                    _check(deadline)
                    node, prefix = pending.pop()
                    for child in ast.iter_child_nodes(node):
                        if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                            qualified = prefix + child.name
                            if symbol == qualified or ('.' not in symbol and symbol == child.name):
                                definitions.append(Hit(snapshot.commit, path, child.lineno, child.lineno, 1.0, 'definition'))
                                definitions.sort(key=lambda h: (h.path, h.start, h.end))
                                del definitions[limit:]
                                declared.add(child.lineno)
                            pending.append((child, qualified + '.'))
                        else:
                            pending.append((child, prefix))
        for line, text in enumerate(lines, 1):
            _check(deadline)
            if len(references) < limit and line not in declared and leaf in _WORD.findall(text):
                references.append(Hit(snapshot.commit, path, line, line, 0.0, 'reference'))
    _check(deadline)
    return sorted(definitions + references, key=lambda h: (-h.score, h.path, h.start, h.end))[:limit]
