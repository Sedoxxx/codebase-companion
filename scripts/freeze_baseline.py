"""Write an offline baseline manifest; never call a model or overwrite a manifest."""

import argparse
import hashlib
import importlib.metadata
import json
import subprocess
from pathlib import Path

from companion.config import ROOT, Settings, TASK_DIR
from companion.experiment import provenance
from companion.prompts import AGENT_SYSTEM, PROMPT_VERSION
from companion.evaluation_contract import RELEASE_DIR, load_contract


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    load_contract()
    release = json.loads((RELEASE_DIR / 'manifest.json').read_text(encoding='utf-8'))
    root = ROOT
    task_sets = {}
    for path in sorted(TASK_DIR.glob('*_tasks.json')):
        raw = path.read_bytes()
        tasks = json.loads(raw)
        task_sets[path.name] = {
            'sha256': hashlib.sha256(raw).hexdigest(),
            'count': len(tasks),
            'repositories': sorted({t['repo'] for t in tasks}),
            'ids': [t['id'] for t in tasks],
        }
    manifest = {
        'schema_version': 1,
        'kind': 'offline_configuration_capture',
        'provenance': provenance(),
        'working_tree_status': subprocess.run(
            ['git', 'status', '--porcelain'], cwd=root, check=True,
            capture_output=True, text=True).stdout.splitlines(),
        'prompt_version': PROMPT_VERSION,
        'system_prompt_sha256': hashlib.sha256(AGENT_SYSTEM.encode()).hexdigest(),
        'settings': Settings().to_dict(),
        'packages': {name: importlib.metadata.version(name)
                     for name in ('openai', 'python-dotenv', 'pytest')},
        'task_sets': task_sets,
        'evaluation_contract': {key: release[key] for key in
                                ('release', 'fingerprint', 'review_status', 'n_tasks')},
        'fresh_model_investigation_run': False,
        'limitations': [
            'Configuration capture is not a model reproduction.',
            'Legacy dev/eval share repositories and are not repository-held-out.',
            'The separate contract release has not yet been evaluated live.',
            'Independent source review status is recorded, not implied by validation.',
        ],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open('x', encoding='utf-8') as stream:
        json.dump(manifest, stream, indent=2)
        stream.write('\n')
    print(args.out)


if __name__ == '__main__':
    main()
