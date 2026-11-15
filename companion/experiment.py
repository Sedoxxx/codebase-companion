"""Experiment identity and an OS lock shared by evaluator processes."""

import hashlib
import json
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path

from .config import DATA_DIR, ROOT, TASK_DIR, Settings
from .prompts import CONTRACT_PROMPT_VERSION, MEMORY_PROMPT_VERSION, PROMPT_VERSION


def canonical_hash(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=False).encode()).hexdigest()


def tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    # sort by posix parts, windows paths compare case-insensitively otherwise
    for path in sorted(root.rglob('*'), key=lambda p: p.relative_to(root).parts):
        if not path.is_file() or '__pycache__' in path.parts or path.suffix == '.pyc':
            continue
        digest.update(path.relative_to(root).as_posix().encode() + b'\0')
        digest.update(path.read_bytes().replace(b'\r\n', b'\n') + b'\0')
    return digest.hexdigest()


def provenance() -> dict:
    try:
        commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, check=True,
                                capture_output=True, text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    return {'git_commit': commit, 'source_sha256': tree_hash(Path(__file__).parent),
            'data_sha256': tree_hash(DATA_DIR)}


def experiment_config(settings: Settings, systems: list[str], runs: int, task_set: str,
                      tasks: list[dict]) -> dict:
    source = provenance()
    identity = {'settings': settings.to_dict(), 'systems': sorted(systems), 'runs': runs,
                'task_set': task_set, 'task_ids': sorted(t['id'] for t in tasks),
                'task_file_sha256': canonical_hash(json.loads(
                    (TASK_DIR / f'{task_set}_tasks.json').read_text(encoding='utf-8'))),
                'prompt_version': PROMPT_VERSION,
                'source_sha256': source['source_sha256'], 'data_sha256': source['data_sha256']}
    prompt_versions = {}
    if 'agent_contract' in systems:
        prompt_versions['agent_contract'] = CONTRACT_PROMPT_VERSION
    if 'agent_memory' in systems:
        prompt_versions['agent_memory'] = MEMORY_PROMPT_VERSION
    if prompt_versions:
        identity['system_prompt_versions'] = prompt_versions
    return {**identity, 'schema_version': 2, 'fingerprint': canonical_hash(identity),
            'n_tasks': len(tasks), 'task_categories': {t['id']: t['category'] for t in tasks},
            'git_commit': source['git_commit']}


def ensure_config(out: Path, config: dict) -> None:
    path = out / 'config.json'
    if path.exists():
        old = json.loads(path.read_text(encoding='utf-8'))
        if old.get('fingerprint') != config['fingerprint']:
            raise ValueError('experiment configuration/source changed or legacy config has no fingerprint; '
                             'choose a new --out directory (existing results were not modified)')
        return
    if any((out / name).exists() for name in ('runs.jsonl', 'judgments.jsonl')):
        raise ValueError('results exist without configuration; choose a new --out directory')
    with path.open('x', encoding='utf-8') as f:
        json.dump(config, f, indent=2)


@contextmanager
def experiment_lock(out: Path):
    """The OS releases this lock on exit/crash; the lock file may safely remain."""
    out.mkdir(parents=True, exist_ok=True)
    with (out / '.evaluation.lock').open('a+b') as f:
        f.seek(0, os.SEEK_END)
        if f.tell() == 0:
            f.write(b'0')
            f.flush()
        f.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            raise RuntimeError(f'another evaluator/report process is using {out}') from e
        try:
            yield
        finally:
            if os.name == 'nt':
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
