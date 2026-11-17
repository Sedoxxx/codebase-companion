"""Execute only the committed, source-reviewed issue15 protocol via guarded evaluator."""
import json, os, sys
from pathlib import Path
from companion.budget import Ledger, launch_scope
from companion.config import ROOT, Settings
from companion.evaluate import evaluate, _read_rows
from companion.experiment import canonical_hash, provenance
from companion.optimization import _environment

DEST=Path('/private/tmp/companion-issue15-live')
DB='/Users/danielkonev/Documents/ChatGPT/agen/work/private-api-budget.sqlite3'
def checked_protocol():
    path=ROOT/'results/heldout-v2-preregistration.json'
    protocol=json.loads(path.read_text())
    identity={k:v for k,v in protocol.items() if k!='sha256'}
    assert canonical_hash(identity)==protocol['sha256'], 'protocol modified'
    source=provenance()
    assert source['source_sha256']==protocol['source']['source_sha256'], 'source drift'
    assert source['data_sha256']==protocol['source']['data_sha256'], 'bundled data drift'
    assert _environment()==protocol['environment'], 'environment/index drift'
    selection=json.loads((ROOT/'results/development-selection/selection.json').read_text())
    assert canonical_hash({k:v for k,v in selection.items() if k!='sha256'})==selection['sha256'], 'selection modified'
    assert selection['sha256']==protocol['selection_sha256'], 'selection changed'
    assert selection['configuration']['settings']==protocol['settings'], 'settings changed'
    release=json.loads((ROOT/'evaluation/contract-v2/manifest.json').read_text())
    assert release['fingerprint']==protocol['release_fingerprint'], 'release changed'
    assert os.environ.get('COMPANION_BUDGET_DB')==DB, 'wrong budget ledger'
    assert os.environ.get('COMPANION_LAUNCH_BUDGET_USD','10')=='10', 'wrong ceiling'
    assert protocol['budget']['study_ceiling_usd']=='10', 'wrong study ceiling'
    return protocol

def status(stage):
    data=Ledger().status()
    (DEST/f'ledger-{stage}.json').write_text(json.dumps(data,indent=2)+'\n')
    print(json.dumps({'stage':stage,**{k:data[k] for k in ('spent_usd','reserved_usd','available_usd')},
        'study_launch':[r for r in data['launches'] if r['launch_id']=='issue15-heldout-v2']}),flush=True)
    return data

def verify_smoke(protocol):
    runs=_read_rows(DEST/'smoke/runs.jsonl');grades=_read_rows(DEST/'smoke/contract-judgments.jsonl')
    from companion.report import _latest
    latest_runs=_latest(runs)
    assert len(latest_runs)==4 and all(not r.get('error') for r in latest_runs.values()), 'smoke agent execution failed'
    for row in latest_runs.values():
        linked=[g for g in grades if all(g.get(k)==row.get(k) for k in ('system','task_id','run','attempt_id'))]
        assert linked and not linked[-1].get('error') and linked[-1].get('review'), 'smoke contract grading failed'
    print('All four frozen development smoke executions and contract judgments complete.',flush=True)

def main():
    stage=sys.argv[1]
    if stage not in {'smoke','holdout','judge'}: raise ValueError('unknown stage')
    protocol=checked_protocol();DEST.mkdir(exist_ok=True)
    claim=DEST/'study-claim.json'
    identity={'protocol_sha256':protocol['sha256'],'output':str(DEST),'launch_id':protocol['budget']['launch_id']}
    if claim.exists(): assert json.loads(claim.read_text())==identity, 'study/output identity changed'
    else:
        with claim.open('x') as f: json.dump(identity,f,indent=2)
    settings=Settings(**protocol['settings'])
    if stage!='smoke': verify_smoke(protocol)
    status('before-'+stage)
    try:
        with launch_scope(protocol['budget']['launch_id']):
            evaluate(DEST/('smoke' if stage=='smoke' else 'holdout'),settings,protocol['systems'],runs=1,
                task_set='contract-dev' if stage=='smoke' else 'contract-holdout',workers=1,
                only=protocol['development_smoke_task_ids'] if stage=='smoke' else protocol['holdout_task_ids'],
                judge=True,mode='judge' if stage=='judge' else 'live',
                allow_holdout=stage!='smoke',release_dir=ROOT/'evaluation/contract-v2',judge_kind='contract')
        if stage=='smoke': verify_smoke(protocol)
    finally: status('after-'+stage)

if __name__=='__main__': main()
