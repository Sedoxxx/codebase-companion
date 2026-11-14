"""Load the separate repository-held-out release without changing M3 tasks."""
import hashlib
import json
from pathlib import Path

from .config import ROOT
from .experiment import canonical_hash, tree_hash
from .tasks import resolve_symbol
from .tools import Snapshot

RELEASE_DIR = ROOT / 'evaluation' / 'contract-v1'


def load_contract(split='dev', *, release_dir=RELEASE_DIR, allow_holdout=False):
    if split not in {'dev', 'holdout'} or split == 'holdout' and not allow_holdout:
        raise ValueError('holdout access requires an explicit allow_holdout=True')
    release_dir = Path(release_dir)
    manifest = json.loads((release_dir / 'manifest.json').read_text(encoding='utf-8'))
    identity = {key: manifest[key] for key in ('schema_version', 'repositories', 'task_files', 'metric_contract_sha256')}
    if identity['schema_version'] != 1 or canonical_hash(identity) != manifest['fingerprint']:
        raise ValueError('unsupported or modified evaluation release')
    if hashlib.sha256((release_dir / 'metric_contract.json').read_bytes()).hexdigest() != manifest['metric_contract_sha256']:
        raise ValueError('metric definitions changed after release freeze')
    repositories = manifest['repositories']
    snapshots = {}
    for name, metadata in repositories.items():
        if metadata['split'] not in {'dev', 'holdout'}:
            raise ValueError('invalid repository split')
        if 'bundled' in metadata:
            snapshot = Snapshot.load(metadata['bundled'])
            if snapshot.commit != metadata['commit']:
                raise ValueError('bundled snapshot revision changed')
        else:
            path = (release_dir / metadata['path']).resolve()
            if release_dir.resolve() not in path.parents:
                raise ValueError('snapshot path outside release')
            snapshot = Snapshot(name, path, metadata['commit'], metadata['tag'])
            files = {p.relative_to(path).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in sorted(path.rglob('*')) if p.is_file()}
            if files != metadata['files']:
                raise ValueError('snapshot file hashes changed')
        if tree_hash(snapshot.root) != metadata['tree_sha256']:
            raise ValueError('snapshot content changed')
        snapshots[name] = snapshot
    tasks, ids, split_repositories = {}, set(), {}
    for partition in ('dev', 'holdout'):
        filename = f'{partition}_tasks.jsonl'
        content = (release_dir / filename).read_bytes()
        if hashlib.sha256(content).hexdigest() != manifest['task_files'][filename]:
            raise ValueError('task file changed after release freeze')
        tasks[partition] = [json.loads(line) for line in content.decode('utf-8').splitlines() if line.strip()]
        split_repositories[partition] = set()
        for task in tasks[partition]:
            if task['id'] in ids or task['split'] != partition:
                raise ValueError('duplicate task or incorrect split')
            ids.add(task['id'])
            repo = task['repo']
            if repo not in repositories or repositories[repo]['split'] != partition:
                raise ValueError('repository crosses the development/holdout boundary')
            split_repositories[partition].add(repo)
            if task['expected_decision'] not in {'answer', 'clarify', 'abstain'}:
                raise ValueError('invalid expected decision')
            if task['category'] == 'ambiguous' and task['expected_decision'] != 'clarify':
                raise ValueError('ambiguous task requires clarification')
            if task['category'] == 'unanswerable' and (task['expected_decision'] != 'abstain' or not task.get('scope_limit')):
                raise ValueError('unanswerable task requires an explicit scope boundary')
            if not isinstance(task['required_steps'], list) or not all(isinstance(step, str) for step in task['required_steps']):
                raise ValueError('required steps must be separate review labels')
    if manifest['n_tasks'] != len(ids) or len(ids) < 30 or len(set.union(*split_repositories.values())) < 4 or split_repositories['dev'] & split_repositories['holdout']:
        raise ValueError('release requires 30 tasks and four repository-disjoint sources')
    for task in tasks[split]:
        snapshot = snapshots[task['repo']]
        for item in task['checklist']:
            if item.get('symbol'):
                item['span'] = list(resolve_symbol(snapshot, item['symbol']))
            elif item.get('lines'):
                item['span'] = [item['path'], *item['lines']]
            else:
                item['span'] = None
            if item['span'] and not snapshot.check_ref(*item['span'])[0]:
                raise ValueError('invalid checklist source span')
    return tasks[split], {name: snapshots[name] for name in split_repositories[split]}
