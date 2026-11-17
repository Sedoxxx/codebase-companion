"""Seal versioned issue #15 preregistration before any paid development smoke/holdout."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from companion.config import ROOT
from companion.experiment import canonical_hash, provenance
from companion.evaluation_contract import load_contract
from companion.optimization import _environment


def freeze(destination, *, index_dir):
    import os
    selection=json.loads((ROOT/'results/development-selection/selection.json').read_text())
    release=ROOT/'evaluation/contract-v2'
    manifest=json.loads((release/'manifest.json').read_text())
    audit=json.loads((release/'source_review.json').read_text())
    if selection['selected']!='agent' or audit['status']!='approved' or audit['release_fingerprint']!=manifest['fingerprint']:
        raise ValueError('frozen baseline selection and approved source release required')
    dev,_=load_contract('dev',release_dir=release)
    holdout,_=load_contract('holdout',release_dir=release,allow_holdout=True)
    if len(holdout)!=60 or len({t['repo'] for t in holdout})!=6:
        raise ValueError('expected fixed 60-task six-repository release')
    index_dir=Path(index_dir).resolve()
    if not index_dir.is_dir() or not list(index_dir.glob('*.sqlite3')):
        raise ValueError('built hybrid index directory required')
    os.environ['COMPANION_HYBRID_INDEX_DIR']=str(index_dir)
    identity=dict(schema_version=1,protocol='heldout-ablation-v2',
        question='Do fixed ranked, hybrid and navigation retrieval improve actionable source investigation over agent on repository-held-out tasks?',
        selection_sha256=selection['sha256'],selected_system='agent',selection_basis=selection['selection_basis'],
        settings=selection['configuration']['settings'],systems=['agent','agent_ranked','agent_hybrid','agent_navigation'],
        source=provenance(),environment=_environment(),release_fingerprint=manifest['fingerprint'],
        source_review_sha256=hashlib.sha256((release/'source_review.json').read_bytes()).hexdigest(),
        holdout_task_ids=[t['id'] for t in holdout],runs=1,agent_slots=240,
        development_smoke_task_ids=[dev[0]['id']],development_smoke_slots=4,
        primary=dict(candidate='agent_ranked',baseline='agent',metric='actionable_success',
            quality_tolerance=0,critical_errors_must_not_increase=True),
        secondary=['agent_hybrid minus agent','agent_navigation minus agent'],
        statistics=dict(seed=26,resamples=10000,method='task-cluster paired percentile bootstrap',
            role='one primary; all other comparisons exploratory',missing='unknown; report denominators'),
        grading=dict(kind='contract',rubric_version='contract-review-v1',
            source_correctness_review_is_not_quality_labels=True,human_agreement_observed=False),
        budget=dict(study_ceiling_usd='10',default_process_ceiling_usd='10',workers=1,
            db='/Users/danielkonev/Documents/ChatGPT/agen/work/private-api-budget.sqlite3',
            launch_id='issue15-heldout-v2',includes='development smoke, holdout agents, all retries and contract judges',
            prior_charges='preserved; never reset ledger or launch identity',
            max_judge_request_reservation_usd='5.31144'),
        stop_policy='Stop on smoke failure, budget exhaustion or incompatible provenance; preserve charges and unknown reservations.',
        exposure_policy='No holdout tuning, reprompting, ranking changes or successful-agent reruns; resume only incomplete slots under identical fingerprints.',
        decision_policy='Keep original conservative agent selection. Report holdout evidence without selecting or retuning on holdout.',
        historical_protocol='The earlier zero-call development selection used a 1 USD example cap; this version declares a 10 USD study cap before paid calls without resetting prior charges.',
        live_evaluation='not_started')
    result={**identity,'sha256':canonical_hash(identity)}
    with Path(destination).open('x',encoding='utf-8') as stream:
        json.dump(result,stream,indent=2,allow_nan=False);stream.write('\n')
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--index-dir',type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(freeze(args.out,index_dir=args.index_dir),indent=2))
