# Source and trace privacy controls (#7)

Source views apply `PrivacyPolicy` to local tracked files and bundled snapshots.
Dot paths, credential/private-key paths, symlinks and paths outside the snapshot
are excluded. Custom case-sensitive glob patterns match full POSIX relative
paths through `fnmatch`, without gitignore negation semantics:

```python
from companion.privacy import PrivacyPolicy
from companion.tools import Snapshot
snap = Snapshot.load('requests', policy=PrivacyPolicy(('tests/*', 'private/*')))
```

All retrieval/index consumers must use `snap.files()` and `snap.lines(path)`;
reading `snap.root` directly bypasses the sanitized view. Line numbers remain
unchanged after content redaction. Local snapshot hashes incorporate the policy
and sanitized content. Bundled commit labels identify the original checkout;
a future persistent index must additionally key by policy/version and must not
assume an original commit alone identifies a sanitized index.

Known hosted-key token formats, private-key blocks and credential assignments
are redacted before source caching. The shared hosted-request boundary also
redacts ticket, clarification, source, and echoed function-argument text.
Opaque encrypted reasoning and protocol IDs are preserved so conversations remain
valid. Detection is heuristic and does not identify every possible secret. Review
repository content and ignore rules before using a hosted provider. `store=False`
is requested, but does not assert zero provider retention.

`Tracer(path)` defaults to redacted retention: recursive text redaction applies
before both memory and JSONL storage. Files are created exclusively with mode
0600 where supported by the operating system. Existing trace files are never
overwritten. Programmatic callers may choose `Tracer(path, retention='metadata')`
for an allowlisted set of counters/status fields, or `retention='off'` to retain no
events and create no file. CLI currently keeps its existing redacted default.

There is no automatic expiration: retained traces remain until the user removes
them. Existing committed results are unchanged; redacting new traces does not
retroactively sanitize historical results or every evaluation artifact. Evaluation
result tables and returned answer text should be reviewed before publication.

Repository text cannot modify the caller-supplied privacy policy or add tools.
Offline fixtures exercise hostile instructions plus excluded-path access. These
checks establish deterministic boundaries, not universal resistance to semantic
prompt injection; the model can still be influenced within its allowed tools.

Validation uses synthetic credential markers and mocked API clients only.

Quoted assignment values are redacted as complete values, including spaces and
escaped quote characters. Metadata records identify their retention mode so the
standard `companion show` formatter can display counters without requiring hidden
payload fields.
