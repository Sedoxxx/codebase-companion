"""Local privacy policy. Repository content cannot change these controls."""
import fnmatch
import json
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

REDACTED = '[REDACTED]'
_KEYS = re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----', re.S)
_TOKENS = re.compile(r'\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[A-Z0-9]{16})\b')
_ASSIGN = re.compile(r'''(?im)(\b(?:api[_-]?key|access[_-]?token|auth[_-]?token|password|passwd|client[_-]?secret)\b["']?\s*[:=]\s*)(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s"',;#]+)''')

@dataclass(frozen=True)
class PrivacyPolicy:
    ignore_patterns: tuple[str, ...] = ()

    def allows_path(self, relative_path: str) -> bool:
        p = PurePosixPath(relative_path.replace('\\', '/'))
        if p.is_absolute() or '..' in p.parts:
            return False
        if any(x.startswith('.') or x.lower() in {'credentials', 'secrets'} for x in p.parts):
            return False
        if any(x in p.stem.lower() for x in ('credential', 'secret', 'private_key')):
            return False
        if p.name.lower() in {'id_rsa', 'id_dsa', 'id_ed25519'} or p.suffix.lower() in {'.pem', '.key', '.p12', '.pfx'}:
            return False
        return not any(fnmatch.fnmatchcase(p.as_posix(), pat) for pat in self.ignore_patterns)

    def sanitize_text(self, text: str) -> str:
        text = _KEYS.sub(lambda m: REDACTED + '\n' * m.group().count('\n'), text)
        text = _TOKENS.sub(REDACTED, text)
        def redact_assignment(match):
            value = match[0][len(match[1]):]
            quote = value[0] if value.startswith(('"', "'")) else ''
            return match[1] + quote + REDACTED + '\n' * value.count('\n') + quote
        return _ASSIGN.sub(redact_assignment, text)

    def sanitize_value(self, value):
        if isinstance(value, str):
            return self.sanitize_text(value)
        if isinstance(value, dict):
            return {self.sanitize_text(str(k)): (REDACTED if re.fullmatch(r"(?i)(?:api[_-]?key|access[_-]?token|auth[_-]?token|password|passwd|client[_-]?secret)", str(k)) else self.sanitize_value(v)) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.sanitize_value(v) for v in value]
        return value

DEFAULT_POLICY = PrivacyPolicy()

def sanitize_api_items(items: list[dict]) -> list[dict]:
    """Redact text carriers without changing protocol IDs or encrypted reasoning."""
    def clean(value):
        if isinstance(value, list):
            return [clean(v) for v in value]
        if not isinstance(value, dict):
            return value
        out = dict(value)
        for key in ('text', 'output'):
            if isinstance(out.get(key), str):
                out[key] = DEFAULT_POLICY.sanitize_text(out[key])
        if isinstance(out.get('content'), str):
            out['content'] = DEFAULT_POLICY.sanitize_text(out['content'])
        elif isinstance(out.get('content'), list):
            out['content'] = clean(out['content'])
        if isinstance(out.get('arguments'), str):
            try:
                out['arguments'] = json.dumps(DEFAULT_POLICY.sanitize_value(json.loads(out['arguments'])))
            except (ValueError, TypeError):
                out['arguments'] = DEFAULT_POLICY.sanitize_text(out['arguments'])
        return out
    return clean(items)
