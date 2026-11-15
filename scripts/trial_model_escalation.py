"""One guarded three-task development trial using the existing evaluator."""
import argparse
import hashlib
import json
from decimal import Decimal
from pathlib import Path

from companion.budget import LAUNCH_ID, Ledger
from companion.config import Settings
from companion.evaluate import _read_rows, evaluate
from companion.experiment import provenance

PIN = '0ecba9cfa59b6aed6740a575eeb0d716dacb1724'
BASELINE = '0f25b2dc66ed40c9e10cd95be3bfafefc04e51b50adc0db0d48b22526f056161'
TASKS = ['D01', 'D02', 'D03']
STUDY_CAP = Decimal('1.00')


def trial(baseline, out):
    baseline_config = json.loads((baseline / 'config.json').read_text())
    if baseline_config['fingerprint'] != BASELINE:
        raise ValueError('baseline fingerprint changed')
    rows = [row for row in _read_rows(baseline / 'runs.jsonl') if row['system'] == 'agent']
    if len(rows) != 3 or sorted(row['task_id'] for row in rows) != TASKS or any(row.get('error') for row in rows):
        raise ValueError('expected the original three baseline agent attempts')
    current = provenance()
    if current['git_commit'] != PIN or any(current[key] != baseline_config[key] for key in ('source_sha256', 'data_sha256')):
        raise ValueError('candidate must use the pinned baseline source/data')
    settings = Settings(model='gpt-6.1-sol')
    comparison = settings.to_dict()
    comparison['model'] = 'gpt-6-luna'
    if comparison != baseline_config['settings']:
        raise ValueError('candidate differs from baseline beyond actor model')
    out.mkdir(parents=True, exist_ok=False)
    ledger = Ledger()
    before = ledger.status()
    study = {'kind': 'development_stronger_model_trial', 'source': current,
             'baseline_fingerprint': BASELINE, 'baseline_runs_sha256': hashlib.sha256((baseline / 'runs.jsonl').read_bytes()).hexdigest(),
             'actor': settings.model, 'task_ids': TASKS, 'judge': False, 'workers': 1,
             'settings': settings.to_dict(), 'launch_id': LAUNCH_ID,
             'operational_settled_cap_usd': str(STUDY_CAP), 'guarded_launch_ceiling': 'unchanged default $10',
             'script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    (out / 'study.json').write_text(json.dumps(study, indent=2) + '\n')
    (out / 'ledger_before.json').write_text(json.dumps(before, indent=2) + '\n')
    decision = 'all_three_complete; independent assessment still required; routing remains off'
    try:
        for task_id in TASKS:
            evaluate(out / task_id, settings, systems=['agent'], runs=1, task_set='dev',
                     only=[task_id], workers=1, judge=False)
            recorded = _read_rows(out / task_id / 'runs.jsonl')
            status = ledger.status()
            own = next((row for row in status['launches'] if row['launch_id'] == LAUNCH_ID), None)
            held = any(row['launch_id'] == LAUNCH_ID for row in status['unsettled'])
            good = (len(recorded) == 1 and not recorded[0].get('error') and recorded[0].get('status') == 'complete'
                    and recorded[0].get('n_citations', 0) > 0 and recorded[0].get('citation_validity') == 1
                    and recorded[0].get('localization') == 1)
            if not good or held or own is None or Decimal(str(own['spent_usd'])) >= STUDY_CAP:
                decision = f'stopped_after_{task_id}: incomplete evidence, accounting or study cap; routing remains off'
                break
    finally:
        status = ledger.status()
        (out / 'ledger_after.json').write_text(json.dumps(status, indent=2) + '\n')
        (out / 'decision.json').write_text(json.dumps({'decision': decision, 'launch_id': LAUNCH_ID}, indent=2) + '\n')
        print(json.dumps({'decision': decision, 'launch': next((row for row in status['launches'] if row['launch_id'] == LAUNCH_ID), None),
                          'global_snapshot': {key: status[key] for key in ('spent_usd', 'reserved_usd', 'available_usd')}}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True, help='new directory; three fixed paid tasks, no judge')
    args = parser.parse_args()
    trial(args.baseline, args.out)


if __name__ == '__main__':
    main()
