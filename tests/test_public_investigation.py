import importlib.util
import json
from types import SimpleNamespace

import pytest

from companion.config import ROOT
from companion.tasks import load_tasks
from companion.trace import Tracer


def script():
    spec = importlib.util.spec_from_file_location('public_investigation', ROOT / 'scripts/investigate_public_requests.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_public_capture_has_only_public_package_source_and_matches_snapshot(tmp_path):
    module = script()
    original, frozen, hashes = module._public_copy(tmp_path)
    assert frozen.files() == sorted(set(hashes) - {'LICENSE', 'NOTICE'})
    assert 'src/requests/sessions.py' in hashes and 'LICENSE' in hashes
    assert all(path.startswith('src/requests/') or path in {'LICENSE', 'NOTICE'} for path in hashes)
    assert frozen.lines('src/requests/sessions.py') == original.lines('src/requests/sessions.py')
    assert all(module.QUESTION != task['ticket'] for split in ('dev', 'eval') for task in load_tasks(split))


def test_invocation_reuses_guarded_runner_preserves_exclusive_artifacts(tmp_path, monkeypatch):
    module = script()
    status = {'spent_usd': 0, 'reserved_usd': 0, 'available_usd': 200, 'launches': []}
    ledger = SimpleNamespace(status=lambda: status)
    monkeypatch.setattr(module, 'Ledger', lambda: ledger)
    calls = []
    def run(system, question, repo, settings, trace, *, repo_path):
        calls.append((system, question, repo, repo_path))
        assert (repo_path / '.git').is_dir()
        tracer = Tracer(trace)
        tracer.log('run_start', snapshot='offline-fixture')
        return {'answer': 'Offline fixture.', 'status': 'partial', 'stop_reason': 'fixture', 'totals': {}}, tracer
    monkeypatch.setattr(module, 'run_system', run)
    destination = tmp_path / 'run'
    module.investigate(destination)
    config = json.loads((destination / 'config.json').read_text(encoding='utf-8'))
    assert len(calls) == config['paid_question_count'] == 1
    assert config['judge'] is False
    assert config['upstream']['commit'] == '0e322af87745eff34caffe4df68456ebc20d9068'
    assert (destination / 'ledger_after.json').exists()
    assert not calls[0][3].exists()
    before = (destination / 'result.json').read_bytes()
    with pytest.raises(FileExistsError):
        module.investigate(destination)
    assert (destination / 'result.json').read_bytes() == before
