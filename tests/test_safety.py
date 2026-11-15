import subprocess

import pytest

from companion import agent
from companion.citations import annotate_citations, check_answer, fully_observed, parse_citations
from companion.config import Settings
from companion.tools import Snapshot, ToolError, read_lines, search
from companion.trace import Tracer


def test_full_observation_requires_gap_free_union():
    c = parse_citations('src/x.py:10-20')[0]
    assert not fully_observed(c, [('src/x.py', 10, 10)])
    assert not fully_observed(c, [('src/x.py', 10, 14), ('src/x.py', 16, 20)])
    assert fully_observed(c, [('src/x.py', 15, 20), ('src/x.py', 10, 14)])


@pytest.mark.parametrize('citation', ['x.py:L900', 'x.py:900', 'x.py:L900–L901', 'x.py:900-901'])
def test_annotation_keeps_original_citation_spelling(citation):
    gate = {'invalid': [{'citation': str(parse_citations(citation)[0])}], 'unobserved': []}
    assert annotate_citations(citation, gate) == citation + ' [invalid citation]'


def test_tracer_refuses_to_overwrite(tmp_path):
    path = tmp_path / 'trace.jsonl'
    Tracer(path).log('first')
    before = path.read_bytes()
    with pytest.raises(FileExistsError):
        Tracer(path)
    assert path.read_bytes() == before


def test_agent_deadline_does_not_make_final_api_call(monkeypatch):
    ticks = iter([0, 2, 2])
    monkeypatch.setattr(agent.time, 'perf_counter', lambda: next(ticks))
    def unexpected(*a, **k):
        pytest.fail('no API call is allowed after deadline')
    monkeypatch.setattr(agent, 'call_model', unexpected)
    tracer = Tracer(None)
    result = agent.run_agent('t', Snapshot.load('requests'), Settings(max_wall_seconds=1), tracer)
    assert result['stop_reason'] == 'wall_time' and result['status'] == 'partial'
    assert tracer.events[-1]['event'] == 'run_end'


def test_search_truncation_is_not_full_line_evidence(tmp_path):
    (tmp_path / 'x.py').write_text('needle ' + 'x' * 1000)
    snap = Snapshot('t', tmp_path, 'c', 't')
    obs, evidence = search(snap, Settings(), 'needle')
    assert 'needle' in obs and evidence == []
    assert check_answer(snap, 'x.py:1', evidence)['unobserved'] == ['x.py:1-1']


def test_read_limits_complete_lines_and_rejects_huge_line(tmp_path):
    (tmp_path / 'x.py').write_text('short\n' + 'x' * 1000)
    snap = Snapshot('t', tmp_path, 'c', 't')
    settings = Settings(max_observation_chars=300)
    obs, ev = read_lines(snap, settings, 'x.py', 1, 2)
    assert len(obs) <= 300 and ev == [('x.py', 1, 1)]
    with pytest.raises(ToolError, match='observation budget'):
        read_lines(snap, settings, 'x.py', 2, 2)


def test_local_repository_freezes_tracked_text_and_excludes_secret_paths(tmp_path):
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    for name, body in [('app.py', 'VALUE = 1\n'), ('untracked.py', 'not included'),
                       ('.env', 'PRIVATE=fixture'), ('credentials.json', '{"fixture":"secret"}')]:
        (tmp_path / name).write_text(body)
    subprocess.run(['git', '-C', str(tmp_path), 'add', 'app.py', '.env', 'credentials.json'], check=True)
    snap = Snapshot.from_path(tmp_path)
    assert snap.files() == ['app.py']
    (tmp_path / 'app.py').write_text('VALUE = 2\n')
    assert snap.lines('app.py') == ['VALUE = 1']
    with pytest.raises(ToolError):
        snap.lines('untracked.py')
    with pytest.raises(ToolError):
        snap.lines('.env')


def test_parent_symlinks_are_rejected(tmp_path):
    target = tmp_path / 'actual'
    target.mkdir()
    (target / 'x.py').write_text('fixture')
    try:
        (tmp_path / 'link').symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip('creating symlinks needs extra rights on this os')
    snap = Snapshot('t', tmp_path, 'c', 't')
    with pytest.raises(ToolError, match='symlink'):
        snap.lines('link/x.py')
