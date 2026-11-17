"""Publish private experiment measurements with metadata-only trace projections."""
import hashlib,json,platform,shutil,re
from pathlib import Path
from importlib.metadata import version
from companion.privacy import DEFAULT_POLICY
from companion.config import ROOT

SOURCE=Path('/private/tmp/companion-issue15-live')
SAFE_SCALARS={'seq','ts','run_id','event','variant','step','tool','ok','error_kind','chars','new_evidence',
 'new_lines','no_progress_streak','model_call','input_items','cost_usd','latency_s','status','stop_reason',
 'action','reservation_id','launch_id','pricing_version','system','task_id','run','attempt_id',
 'judgment_attempt_id','retry_of_judgment','experiment_fingerprint','judge_kind','retryable',
 'usage_complete','usage_missing','budget_usd','reserved_usd','call_id','model','attempt',
 'input_tokens','cached_tokens','cache_write_tokens','output_tokens','reasoning_tokens'}
SAFE_NUMERIC={'usage','totals'}
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def numeric(value):
 if isinstance(value,dict):return {k:numeric(v) for k,v in value.items() if isinstance(v,(int,float,bool,dict)) or v is None}
 return value

def publish(stage,destination):
 source=SOURCE/stage
 if destination.exists():raise FileExistsError(destination)
 destination.mkdir(parents=True)
 entries=[]
 for name in ('config.json','runs.jsonl','contract-judgments.jsonl','judgments.jsonl','execution.jsonl',
              'summary.md','per_task.csv','contract-summary.json','contract-summary.md'):
  original=source/name
  if not original.exists():continue
  target=destination/name
  if original.suffix=='.jsonl':
   rows=[DEFAULT_POLICY.sanitize_value(json.loads(line)) for line in original.read_text().splitlines() if line.strip()]
   target.write_text(''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in rows))
  else:shutil.copy2(original,target)
  entries.append({'path':name,'original_sha256':digest(original),'published_sha256':digest(target)})
 for folder in ('traces','contract-judge-traces','judge-traces'):
  for original in sorted((source/folder).rglob('*.jsonl')):
   relative=original.relative_to(source);target=destination/relative;target.parent.mkdir(parents=True,exist_ok=True)
   records=[]
   for line in original.read_text().splitlines():
    if not line.strip():continue
    event=json.loads(line);projected={k:v for k,v in event.items() if k in SAFE_SCALARS and (v is None or isinstance(v,(int,float,bool)) or isinstance(v,str) and re.fullmatch(r'[A-Za-z0-9_.:/#-]{1,120}',v))}
    for key in SAFE_NUMERIC:
     if isinstance(event.get(key),dict):projected[key]=numeric(event[key])
    if isinstance(event.get('evidence'),list):
     projected['evidence']=[v for v in event['evidence'] if isinstance(v,(list,tuple)) and len(v)==3
         and isinstance(v[0],str) and type(v[1]) is int and type(v[2]) is int]
    projected['retention']='metadata'
    records.append(DEFAULT_POLICY.sanitize_value(projected))
   target.write_text(''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in records))
   entries.append({'path':relative.as_posix(),'original_sha256':digest(original),'published_sha256':digest(target),
                   'records':len(records),'projection':'metadata_only'})
 (destination/'publication.json').write_text(json.dumps({'stage':stage,'source':'private original experiment retained unchanged',
   'policy':'No source-bearing prompts, observations, model text, tool arguments or private SDK payloads in published traces. Published JSONL rows receive existing secret sanitization. Original/published hashes record any transformation.',
   'limitations':'Metadata projections cannot reconstruct all model inputs or clarification transcripts. Original measurements and labels are retained; use private originals for exact replay.',
   'artifacts':entries},indent=2)+'\n')
 return entries

def main():
 publish('smoke',ROOT/'results/heldout-v2-smoke')
 result=ROOT/'results/heldout-v2';publish('holdout',result)
 statuses={p.stem:json.loads(p.read_text()) for p in SOURCE.glob('ledger-*.json')}
 (result/'accounting-snapshots.json').write_text(json.dumps(statuses,indent=2)+'\n')
 shutil.copy2('/private/tmp/companion-issue15-index-build.json',result/'index-build.json')
 shutil.copy2('/private/tmp/companion15-index-build.py',result/'index-build-as-executed.py')
 shutil.copy2('/private/tmp/run-companion15-study.py',result/'study-runner-as-executed.py')
 (result/'runtime-packages.json').write_text(json.dumps({'platform':platform.platform(),'python':platform.python_version(),
   'packages':{name:version(name) for name in ('openai','pydantic','duckdb','torch','sentence-transformers')},
   'embedding_threads':4,'embedding_batch_size':4,'embedding_max_tokens':512,
   'embedding_dimensions':768,'chunk_lines':40,'provider_inference_only_budget':True,
   'local_compute_electricity_cost':'not measured'},indent=2)+'\n')
 forbidden={'ticket','messages','prompt','system_prompt','args','observation','text','answer','decisions','redacted_payload'}
 for root in (ROOT/'results/heldout-v2-smoke',result):
  for folder in ('traces','contract-judge-traces','judge-traces'):
   for path in (root/folder).rglob('*.jsonl'):
    for line in path.read_text().splitlines():
     row=json.loads(line)
     assert not forbidden.intersection(row), (path,forbidden.intersection(row))
 print('Published metadata trace projections; private originals untouched.')
if __name__=='__main__':main()
