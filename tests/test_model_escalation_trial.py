import importlib.util
import json
from pathlib import Path

from companion.config import Settings

spec = importlib.util.spec_from_file_location('trial', Path(__file__).parents[1] / 'scripts/trial_model_escalation.py')
trial = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trial)


def setup_trial(tmp_path, monkeypatch, *, complete=True):
    baseline = tmp_path / 'baseline'
    baseline.mkdir()
    config = {'fingerprint': trial.BASELINE, 'settings': Settings().to_dict(),
              'source_sha256': 'source', 'data_sha256': 'data'}
    (baseline / 'config.json').write_text(json.dumps(config))
    (baseline / 'runs.jsonl').write_text(''.join(json.dumps({'system': 'agent', 'task_id': task, 'error': None}) + '\n'
                                               for task in trial.TASKS))
    monkeypatch.setattr(trial, 'provenance', lambda: {'git_commit': trial.PIN, 'source_sha256': 'source', 'data_sha256': 'data'})
    calls = []

    class Ledger:
        def status(self):
            return {'spent_usd': .1 * len(calls), 'reserved_usd': 0, 'available_usd': 200 - .1 * len(calls),
                    'unsettled': [], 'launches': [{'launch_id': trial.LAUNCH_ID, 'spent_usd': .1 * len(calls)}] if calls else []}

    def evaluate(out, settings, **kwargs):
        assert settings.model == 'gpt-6.1-sol'
        assert kwargs['judge'] is False and kwargs['workers'] == 1
        calls.append(kwargs['only'])
        out.mkdir()
        (out / 'runs.jsonl').write_text(json.dumps({'status': 'complete' if complete else 'partial',
            'error': None, 'n_citations': 1, 'citation_validity': 1, 'localization': 1}) + '\n')

    monkeypatch.setattr(trial, 'Ledger', Ledger)
    monkeypatch.setattr(trial, 'evaluate', evaluate)
    return baseline, calls


def test_trial_reuses_same_launch_and_only_expands_after_complete_smoke(tmp_path, monkeypatch):
    baseline, calls = setup_trial(tmp_path, monkeypatch)
    trial.trial(baseline, tmp_path / 'out')
    assert calls == [['D01'], ['D02'], ['D03']]
    assert json.loads((tmp_path / 'out/study.json').read_text())['launch_id'] == trial.LAUNCH_ID


def test_incomplete_smoke_stops_before_difficult_tasks(tmp_path, monkeypatch):
    baseline, calls = setup_trial(tmp_path, monkeypatch, complete=False)
    trial.trial(baseline, tmp_path / 'out')
    assert calls == [['D01']]
    assert 'stopped_after_D01' in (tmp_path / 'out/decision.json').read_text()
