import json, sqlite3, time, hashlib, shutil
from pathlib import Path
import torch
from sentence_transformers import SentenceTransformer
from companion.hybrid import MODEL, REVISION, MODEL_REVISION
from companion.evaluation_contract import load_contract
from companion.index import update_index, _snapshot_files
release=Path('/private/tmp/companion-issue15/evaluation/contract-v2')
_, snapshots=load_contract('holdout', release_dir=release, allow_holdout=True)
_, development=load_contract('dev', release_dir=release)
snapshots.update(development)
directory=Path('/private/tmp/companion-issue15-indexes')
directory.mkdir(exist_ok=True)
torch.set_num_threads(4)
model=SentenceTransformer(MODEL, revision=REVISION, trust_remote_code=True, device='cpu', local_files_only=True)
model.max_seq_length=512
report=[]
for name,snapshot in sorted(snapshots.items()):
    target=directory/f'hybrid-{name}-{MODEL_REVISION.replace(":","-")}.sqlite3'
    old=Path('/private/tmp')/target.name
    if not target.exists() and old.exists(): shutil.copy2(old,target)
    with sqlite3.connect(target) as db:
        wanted=(_snapshot_files(snapshot)[1],MODEL_REVISION,40)
        try: existing=db.execute('SELECT snapshot_id,model_revision,chunk_lines FROM index_metadata').fetchone()
        except sqlite3.OperationalError: existing=None
        started=time.perf_counter()
        if existing==wanted:
            stats={'snapshot_id':existing[0], 'reused_index':True}
        else:
            texts=[]
            for path in sorted(snapshot.files()):
                captured=snapshot.lines(path)
                lines=snapshot.policy.sanitize_text('\n'.join(captured)).split('\n') if captured else []
                texts.extend('\n'.join(lines[i:i+40]) for i in range(0,len(lines),40))
            texts=list(dict.fromkeys(t for t in texts if t.strip()))
            vectors=model.encode(texts,batch_size=4,show_progress_bar=False)
            embeddings=dict(zip(texts,vectors))
            stats=update_index(db,snapshot,lambda text:embeddings[text].tolist(),model_revision=MODEL_REVISION,chunk_lines=40)
        count=db.execute('SELECT count(*) FROM chunk').fetchone()[0]
    row={'repository':name,'snapshot_id':wanted[0],'index_seconds':time.perf_counter()-started,'chunks':count,'stats':stats,'sha256':hashlib.sha256(target.read_bytes()).hexdigest()}
    report.append(row)
    Path('/private/tmp/companion-issue15-index-build.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(row),flush=True)
