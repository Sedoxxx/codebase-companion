import hashlib
import json

from companion.citations import check_answer
from companion.evaluation_contract import RELEASE_DIR
from companion.experiment import canonical_hash
from companion.tools import Snapshot


def test_preserved_execution_artifacts_have_matching_hashes_and_fingerprints():
    root = RELEASE_DIR / 'completion_evidence'
    for relative, expected in json.loads((root / 'artifact_hashes.json').read_text(encoding='utf-8')).items():
        assert hashlib.sha256((root / relative).read_bytes()).hexdigest() == expected
    saved = root / 'saved_task'
    config = json.loads((saved / 'config.json').read_text(encoding='utf-8'))
    result, = [json.loads(line) for line in (saved / 'runs.jsonl').read_text(encoding='utf-8').splitlines()]
    assert result['task_id'] == 'D01' and result['error'] is None
    assert result['experiment_fingerprint'] == config['fingerprint']
    assert result['source_sha256'] == config['source_sha256']
    assert (saved / result['trace']).is_file()
    judgment, = [json.loads(line) for line in (saved / 'judgments.jsonl').read_text(encoding='utf-8').splitlines()]
    assert judgment['attempt_id'] == result['attempt_id']
    assert result['grounded_citation_rate'] == 1 and judgment['grounded_claim_precision'] < 1
    fresh = json.loads((root / 'fresh_local/config.json').read_text(encoding='utf-8'))
    assert canonical_hash({key: value for key, value in fresh.items() if key != 'fingerprint'}) == fresh['fingerprint']
    assert fresh['judge'] is False and fresh['paid_question_count'] == 1


def test_fresh_answer_evidence_and_later_source_review_are_separate():
    fresh = RELEASE_DIR / 'completion_evidence/fresh_local'
    result = json.loads((fresh / 'result.json').read_text(encoding='utf-8'))
    gate = check_answer(Snapshot.load('requests'), result['answer'], result['evidence'])
    assert gate['valid'] and not gate['invalid'] and not gate['unobserved']
    accounting = json.loads((fresh / 'accounting_snapshot.json').read_text(encoding='utf-8'))
    assert accounting['launch']['calls'] == result['totals']['model_calls']
    assert accounting['launch']['reserved_usd'] == 0
    review = json.loads((RELEASE_DIR / 'source_review.json').read_text(encoding='utf-8'))
    manifest = json.loads((RELEASE_DIR / 'manifest.json').read_text(encoding='utf-8'))
    assert review['release_fingerprint'] == manifest['fingerprint']
    assert review['human_judge_agreement'] is False
    assert manifest['review_status'] == 'pending_independent_source_review'


def test_published_traces_omit_prompt_and_source_payloads():
    root = RELEASE_DIR / 'completion_evidence'
    publication = json.loads((root / 'trace_publication.json').read_text(encoding='utf-8'))
    for trace in publication['traces']:
        path = root / trace['path']
        assert hashlib.sha256(path.read_bytes()).hexdigest() == trace['published_sha256']
        assert trace['original_sha256'] != trace['published_sha256']
        rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        assert len(rows) == trace['events']
        assert all(not set(publication['removed_fields']) & row.keys() for row in rows)
        assert any(row.get('event') == 'tool_result' and row.get('evidence') for row in rows)
