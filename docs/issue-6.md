# Ranked lexical retrieval and exact symbols (#6)

The agent has two additive read-only tools, `ranked_search(query, path_filter)`
and `lookup_symbol(symbol, path_filter)`. Existing `search` remains a literal,
case-insensitive substring tool. Existing retrieval baseline behavior is unchanged.

Ranked retrieval treats each nonempty source line as a document. BM25 uses k1=1.2,
b=.75, unique query terms, and corpus document frequencies. Identifier tokenization
preserves full snake/camel identifiers and adds their subwords, including acronym
boundaries (`HTTPAdapter` adds `http` and `adapter`). The path overlap bonus is at
most .25 and the exact source identifier bonus at most .5. Path overlap alone does
not produce a hit. Order is score descending, then path and line ascending. Corpus
statistics use the path-filtered allowed file set. Scores express relevance, not
proof that a line supports an answer.

Exact lookup is case sensitive. Python class/function/async definitions are found
by parsing frozen text without importing it. Dotted names select qualified
definitions; textual references match the final identifier token and are labeled
as references, without claiming resolved call edges. Assignments, syntax errors
and non-Python files use textual references. At most 20 hits are returned, further
bounded by `max_search_hits`; `path_filter`, `search_timeout_s`, and observation
character limits apply. Oversized source lines are omitted rather than clipped
and falsely counted as observed evidence. No-match results return empty evidence.

Every structured hit stores the complete snapshot commit/content digest. Retrieval
reads only `Snapshot.files()` and `Snapshot.lines()` and rebuilds each call; it has
no path-keyed global cache, filesystem bypass, embeddings or persistent index.
Consequently index construction latency is currently part of every query. Source
privacy policy must be applied by Snapshot before these tools see source text.

## Validation and remaining acceptance

On Python 3.12, the focused command
`python -m pytest -q tests/test_retrieval.py tests/test_tools.py tests/test_safety.py tests/test_agent_loop.py`
passed 53 tests. The new tests cover identifier splitting, natural-language
multiword retrieval, exact and qualified definitions, deterministic ordering,
filters, malformed Python, source identity, allowed files, oversized evidence,
result limits, timeout behavior and additive strict tool registration.

Mocked agent dispatch tests verify evidence accounting and forced finish after a
one-tool budget for both new tools. The complete repository suite passed 76 tests
on Python 3.12. No paid inference was used. Offline regressions are not evidence
of improved answer quality.

Issue #6's empirical acceptance remains open: compare gold-span Recall@20, search
latency and end-to-end answer quality against literal retrieval on #4's frozen
development contract. The existing 3 development tasks and 24 evaluation tasks span
the same two repositories; they do not meet #4's requested repository-separated
contract. Do not tune against the evaluation answers. Freeze model, answer prompts,
budgets and development queries, record per-query results and source/task hashes,
state gold-span overlap rules, and report construction versus query latency before
selecting a default retrieval configuration. No new retrieval-quality or latency
measurement, hosted model experiment, or issue closure is claimed here.

Ranked search uses two passes over the frozen snapshot to keep query-ranking memory bounded by the result limit; source lines remain cached by Snapshot. The extra pass trades time for lower peak memory.

The default `agent` and evaluation systems retain their original six tool schemas. Use `--system agent_ranked` with `ask` or `run` to opt into ranked and exact-symbol tools. This optional system is not one of the preregistered M3 variants and has not been evaluated on M3.

The deadline is checked between files and syntax-tree nodes; Python's `ast.parse` call itself is synchronous and cannot be interrupted by this deadline. Large files are constrained by the snapshot file-size policy, but parsing may overrun the nominal search timeout.
