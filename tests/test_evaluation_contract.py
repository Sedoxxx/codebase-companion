import hashlib
import json
import os
import shutil
import subprocess
import sys

import pytest

from companion.config import ROOT
from companion.evaluation_contract import RELEASE_DIR, load_contract
from companion.experiment import canonical_hash
from companion.tasks import load_tasks
from companion.tools import Snapshot


def test_release_source_spans_decisions_and_repository_separation():
    dev, dev_snapshots = load_contract()
    holdout, holdout_snapshots = load_contract('holdout', allow_holdout=True)
    assert len(dev) == len(holdout) == 15
    assert not dev_snapshots.keys() & holdout_snapshots.keys()
    assert set(dev_snapshots) | set(holdout_snapshots) == {'requests', 'flask', 'pathspec', 'frontmatter'}
    assert len({task['id'] for task in dev + holdout}) == 30
    assert any(task['expected_decision'] == 'clarify' for task in dev)
    assert {'clarify', 'abstain', 'answer'} <= {task['expected_decision'] for task in holdout}
    assert all(task['checklist'] and task['review_rationale'] for task in dev + holdout)
    for task in dev + holdout:
        source = {**dev_snapshots, **holdout_snapshots}[task['repo']]
        assert any(item.get('span') for item in task['checklist'])
        assert all(item.get('span') is None or source.check_ref(*item['span'])[0] for item in task['checklist'])
    with pytest.raises(ValueError, match='explicit'):
        load_contract('holdout')


def test_legacy_task_and_snapshot_bytes_unchanged():
    historical = {'eval': 'fda7a9f6771fa1b2542e8038d6aac2537303d0dfede805246038c4967532e4fd',
                  'dev': 'c42c3199a2a5d0ae1a6c9a55e5f336d453468263dd37228d43bce7d1a66d3462'}
    for split, digest in historical.items():
        assert hashlib.sha256((ROOT / 'data/tasks' / f'{split}_tasks.json').read_bytes()).hexdigest() == digest
    originals = {task['id']: task for task in load_tasks()}
    dev, _ = load_contract()
    for task in dev:
        original = originals[task['origin_task_id']]
        assert task['ticket'] == original['ticket'] and task['checklist'] == original['checklist']


def test_hash_and_split_tampering_fail_closed(tmp_path):
    release = tmp_path / 'release'
    shutil.copytree(RELEASE_DIR, release)
    path = release / 'dev_tasks.jsonl'
    good = path.read_bytes()
    path.write_bytes(good + b'\n')
    with pytest.raises(ValueError, match='task file changed'):
        load_contract(release_dir=release)
    path.write_bytes(good)
    source = release / 'snapshots/frontmatter/frontmatter/util.py'
    source.write_text(source.read_text(encoding='utf-8') + '\n', encoding='utf-8')
    with pytest.raises(ValueError, match='snapshot file hashes'):
        load_contract(release_dir=release)
    shutil.copyfile(RELEASE_DIR / 'snapshots/frontmatter/frontmatter/util.py', source)
    manifest_path = release / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    manifest['repositories']['frontmatter']['split'] = 'dev'
    identity = {key: manifest[key] for key in ('schema_version', 'repositories', 'task_files', 'metric_contract_sha256')}
    manifest['fingerprint'] = canonical_hash(identity)
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='boundary'):
        load_contract(release_dir=release)


def test_gold_jsonl_is_not_an_agent_snapshot_input():
    source = Snapshot.from_path(ROOT)
    assert 'evaluation/contract-v1/manifest.json' in source.files()
    assert not any(path.endswith('_tasks.jsonl') for path in source.files())
    metrics = json.loads((RELEASE_DIR / 'metric_contract.json').read_text(encoding='utf-8'))
    assert {'semantic_claim_precision', 'recommendation_completeness', 'clarification_precision',
            'clarification_recall', 'latency', 'usage', 'cost', 'legacy_m2_pass'} <= metrics['metrics'].keys()


def test_freeze_manifest_exclusive_and_no_credentials(tmp_path):
    destination = tmp_path / 'manifest.json'
    environment = {**os.environ, 'PYTHONPATH': str(ROOT), 'OPENAI_API_KEY': 'synthetic-private-canary'}
    command = [sys.executable, str(ROOT / 'scripts/freeze_baseline.py'), '--out', str(destination)]
    subprocess.run(command, cwd=ROOT, env=environment, check=True, capture_output=True)
    raw = destination.read_text(encoding='utf-8')
    result = json.loads(raw)
    assert result['fresh_model_investigation_run'] is False
    assert result['evaluation_contract']['n_tasks'] == 30
    assert 'synthetic-private-canary' not in raw
    assert result['provenance']['git_commit']
    assert subprocess.run(command, cwd=ROOT, env=environment, capture_output=True).returncode != 0
    assert destination.read_text(encoding='utf-8') == raw
