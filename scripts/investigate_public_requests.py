"""One bounded live investigation of a tracked copy of public Requests source."""
import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from companion.budget import LAUNCH_ID, Ledger
from companion.config import Settings
from companion.experiment import canonical_hash, provenance
from companion.prompts import AGENT_SYSTEM, PROMPT_VERSION
from companion.runner import run_system
from companion.tools import Snapshot

QUESTION = ('When a Requests Session is used as a context manager, how does leaving the '
            'with block close its mounted adapters and their connection pools? Trace the '
            'local call chain and distinguish what this source proves from external '
            'urllib3 behavior. Do not propose code changes.')


def _public_copy(root):
    source = Snapshot.load('requests')
    hashes = {}
    for name in source.files():
        if name not in {'LICENSE', 'NOTICE'} and not (name.startswith('src/requests/') and name.endswith('.py')):
            continue
        path = source.resolve(name)
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        hashes[name] = hashlib.sha256(target.read_bytes()).hexdigest()
    subprocess.run(['git', 'init', '-q', str(root)], check=True)
    subprocess.run(['git', '-C', str(root), 'add', '--force', '--all'], check=True)
    return source, Snapshot.from_path(root), hashes


def investigate(out):
    out.mkdir(parents=True, exist_ok=False)
    ledger = Ledger()
    before = ledger.status()
    (out / 'ledger_before.json').write_text(json.dumps(before, indent=2) + '\n')
    settings = Settings()
    try:
        with tempfile.TemporaryDirectory(prefix='companion-public-requests-') as directory:
            root = Path(directory)
            source, captured, hashes = _public_copy(root)
            config = {'kind': 'fresh_local_repository_investigation', 'schema_version': 1,
                      'question': QUESTION, 'system': 'agent', 'settings': settings.to_dict(),
                      'provenance': provenance(), 'prompt_version': PROMPT_VERSION,
                      'prompt_sha256': hashlib.sha256(AGENT_SYSTEM.encode()).hexdigest(),
                      'script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                      'source_capture': 'tracked temporary copy of public package source; no target code executed',
                      'upstream': {'url': 'https://github.com/psf/requests', 'commit': source.commit, 'tag': source.tag},
                      'public_file_sha256': hashes, 'captured_files': captured.files(),
                      'snapshot_digest': captured.commit,
                      'paid_question_count': 1, 'judge': False, 'launch_id': LAUNCH_ID}
            config['fingerprint'] = canonical_hash(config)
            (out / 'config.json').write_text(json.dumps(config, indent=2) + '\n')
            result, _ = run_system('agent', QUESTION, 'requests', settings, out / 'trace.jsonl', repo_path=root)
            (out / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
            (out / 'answer.md').write_text(result['answer'] + '\n')
            print(json.dumps({'status': result['status'], 'stop_reason': result['stop_reason'],
                              'totals': result['totals'], 'launch_id': LAUNCH_ID}))
    finally:
        after = ledger.status()
        (out / 'ledger_after.json').write_text(json.dumps(after, indent=2) + '\n')
        launch = next((row for row in after['launches'] if row['launch_id'] == LAUNCH_ID), None)
        print(json.dumps({'launch': launch, 'global_snapshot': {key: after[key] for key in
                          ('spent_usd', 'reserved_usd', 'available_usd')}}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True, help='new output directory; one paid question, no judge')
    investigate(parser.parse_args().out)


if __name__ == '__main__':
    main()
