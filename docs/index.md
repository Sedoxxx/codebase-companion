# Snapshot index (#9)

`companion.index.update_index(connection, snapshot, embed, model_revision=...)`
accepts an existing SQLite connection, a privacy-filtered `Snapshot`, and a trusted
local text-to-vector function. No provider integration or API request is included.
Callers own model loading and must use an immutable model/tokenizer revision that
fully identifies their embedding configuration. A changed embedding configuration
requires a new revision; reusing a name for different weights invalidates the cache.

Each active chunk stores the captured content identity, relative path, sanitized
file-line JSON SHA-256 (`blob_hash`, not a Git object ID), overlapping qualified Python
symbols, line range, chunk-text SHA-256, chunker revision and model revision.
`retrieval.definitions` supplies the same static definitions used by symbol lookup;
unparseable Python and other text have no inferred symbols. The fixed line chunker
is `lines-v1:<line count>`. Original line numbers are preserved, including skipped
blank chunks. No raw source text is persisted by this module.

The snapshot ID hashes sorted paths and sanitized file hashes rather than trusting
a branch name or HEAD: tracked dirty text, renames and deletions change identity.
`Snapshot.from_path` freezes eligible tracked working-tree text; existing privacy
exclusions and secret redaction apply before embedding. A second redaction pass at
the index boundary protects cached Snapshot text too. Untracked files stay excluded.

One `BEGIN IMMEDIATE` transaction publishes metadata, active files and chunks
atomically. Embedding failures or interruptions roll back publication and newly
cached vectors. SQLite serializes writers; readers see the previous committed
snapshot until publication completes. Reuse the same database across branch
switches. Unchanged files reuse their chunk metadata; changed files are rechunked.
Vector cache keys are sanitized chunk-text hash plus model revision, so a rename or
line shift can reuse embeddings while receiving new paths/line ranges. Deleted
files lose their active chunks; their content-addressed vectors remain reusable.
Changing the chunk size rechunks files, and changing the model revision cannot
reuse vectors from another model.

`exact_hits(connection, query_vector, model_revision=..., limit=20)` performs exact
local cosine scoring and returns the existing `retrieval.Hit` type. Query vectors
must use the active model revision and dimensions. Ties sort by path/range; zero
vectors score zero. No approximate index is introduced. Results identify the active
captured snapshot; verify that identity before using their ranges with another
checkout. This module does not silently wire new retrieval into the M3 baseline.

Offline tests use clearly fictitious deterministic vectors to verify persistence,
cache reuse, dirty edits, branch switches, renames, deletions, revised line ranges,
privacy and rollback/reader atomicity. They establish index mechanics, not semantic
retrieval quality or the effectiveness of any embedding model. Hybrid retrieval and
model-specific measurements remain #8.
