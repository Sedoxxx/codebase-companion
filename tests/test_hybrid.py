import sqlite3
from contextlib import closing

import pytest

from companion.hybrid import hybrid_hits, lexical_rerank
from companion.index import update_index
from companion.tools import Snapshot, ToolError
from test_agent_loop import run


def test_fusion_reranking_and_snapshot_identity(tmp_path):
    from subprocess import run
    run(['git', '-C', str(tmp_path), 'init', '-b', 'main'], check=True, capture_output=True)
    (tmp_path / 'a.py').write_text('alpha\nalpha\n')
    (tmp_path / 'b.py').write_text('beta\n')
    run(['git', '-C', str(tmp_path), 'add', '.'], check=True)
    snapshot = Snapshot.from_path(tmp_path)
    db = sqlite3.connect(':memory:')
    update_index(db, snapshot, lambda t: [1, 0] if 'alpha' in t else [0, 1],
                 model_revision='fake', chunk_lines=2)
    hits = hybrid_hits(db, snapshot, 'alpha', [0, 1], model_revision='fake', limit=2, candidates=2)
    assert [h.path for h in hits] == ['a.py', 'b.py']
    seen = []
    def rerank(pairs):
        seen.extend(pairs)
        return [0.0, 1.0]
    reordered = hybrid_hits(db, snapshot, 'alpha', [0, 1], model_revision='fake',
                            limit=1, candidates=2, rerank=rerank)
    assert reordered[0].path == 'b.py' and len(seen) == 2
    with pytest.raises(ValueError, match='reranker'):
        hybrid_hits(db, snapshot, 'alpha', [0, 1], model_revision='fake', limit=1,
                    candidates=2, rerank=lambda pairs: [float('nan'), 0.0])
    (tmp_path / 'a.py').write_text('modified\n')
    with pytest.raises(ValueError, match='snapshot'):
        hybrid_hits(db, Snapshot.from_path(tmp_path), 'alpha', [0, 1], model_revision='fake')


def test_lexical_reranker_uses_distinct_query_token_fraction():
    assert lexical_rerank([('alpha alpha beta', 'alpha'), ('alpha beta', 'alpha beta')]) == [0.5, 1.0]


@pytest.mark.parametrize('variant,rerank', [('agent_hybrid', False), ('agent_hybrid_rerank', True)])
def test_opt_in_agent_routes_search_and_observed_evidence(run, monkeypatch, variant, rerank):
    from companion import agent
    from test_agent_loop import GOOD_ANSWER, call, events_of, reply
    calls = []
    def fake(snapshot, settings, query, *, rerank):
        calls.append((query, rerank))
        return 'src/requests/hooks.py:12: HOOKS', [('src/requests/hooks.py', 12, 12)]
    monkeypatch.setitem(agent.REPO_TOOLS, 'hybrid_search', fake)
    result, events, _ = run([
        reply(call('hybrid_search', query='hooks')),
        reply(call('finish', answer=GOOD_ANSWER, status='complete')),
    ], variant=variant)
    assert calls == [('hooks', rerank)]
    assert events_of(events, 'tool_result')[0]['evidence'] == [['src/requests/hooks.py', 12, 12]]
    assert result['status'] == 'complete'


def test_default_agent_cannot_call_hybrid_search(run):
    from test_agent_loop import call, events_of, reply
    _, events, _ = run([
        reply(call('hybrid_search', query='hooks')),
        reply(call('finish', answer='Unknown.', status='partial')),
    ])
    assert events_of(events, 'tool_result')[0]['error_kind'] == 'unavailable_tool'


def test_tool_reads_prebuilt_index_and_only_reports_complete_lines(tmp_path, monkeypatch):
    from subprocess import run as command
    from companion import hybrid
    from companion.config import Settings
    command(['git', '-C', str(tmp_path), 'init', '-b', 'main'], check=True, capture_output=True)
    (tmp_path / 'a.py').write_text('alpha\nsecond line\n')
    command(['git', '-C', str(tmp_path), 'add', '.'], check=True)
    snapshot = Snapshot.from_path(tmp_path)
    dbpath = tmp_path / f'hybrid-{snapshot.name}-{hybrid.MODEL_REVISION.replace(":", "-")}.sqlite3'
    with closing(sqlite3.connect(dbpath)) as db, db:
        update_index(db, snapshot, lambda text: [1, 0], model_revision=hybrid.MODEL_REVISION)
    class Vector:
        def tolist(self):
            return [1, 0]
    class FakeModel:
        def encode(self, query):
            assert query.startswith(hybrid.PREFIX)
            return Vector()
    monkeypatch.setenv('COMPANION_HYBRID_INDEX_DIR', str(tmp_path))
    monkeypatch.setattr(hybrid, '_embedding_model', lambda: FakeModel())
    observation, evidence = hybrid.hybrid_search(snapshot, Settings(max_observation_chars=20), 'alpha')
    assert observation == 'a.py:1: alpha'
    assert evidence == [('a.py', 1, 1)]
    dbpath.unlink()
    with pytest.raises(ToolError, match='no prebuilt hybrid index'):
        hybrid.hybrid_search(snapshot, Settings(), 'alpha')


def test_concurrent_index_publication_keeps_one_consistent_snapshot(tmp_path, monkeypatch):
    from subprocess import run as command
    from companion import hybrid
    root = tmp_path / 'repo'
    root.mkdir()
    command(['git', '-C', str(root), 'init', '-b', 'main'], check=True, capture_output=True)
    (root / 'a.py').write_text('alpha\n')
    command(['git', '-C', str(root), 'add', '.'], check=True)
    old = Snapshot.from_path(root)
    dbpath = tmp_path / 'index.sqlite3'
    reader = sqlite3.connect(dbpath)
    reader.execute('PRAGMA journal_mode=WAL')
    update_index(reader, old, lambda text: [1, 0], model_revision='fake')
    original = hybrid.ranked_hits
    def publish(snapshot, query, **kwargs):
        (root / 'a.py').write_text('new content\n')
        (root / 'b.py').write_text('beta\n')
        command(['git', '-C', str(root), 'add', '.'], check=True)
        with sqlite3.connect(dbpath) as writer:
            update_index(writer, Snapshot.from_path(root), lambda text: [1, 0], model_revision='fake')
        return original(snapshot, query, **kwargs)
    monkeypatch.setattr(hybrid, 'ranked_hits', publish)
    hits = hybrid_hits(reader, old, 'alpha', [1, 0], model_revision='fake', limit=1, candidates=2)
    assert [h.path for h in hits] == ['a.py']
    assert hits[0].snapshot != reader.execute('SELECT snapshot_id FROM index_metadata').fetchone()[0]
    assert not reader.in_transaction
