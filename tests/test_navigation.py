import json
import time

import pytest

from companion.config import Settings
from companion.navigation import navigation_hits
from companion.tools import BASE_TOOL_SCHEMAS, Snapshot, ToolError, navigate_symbol, search


def snapshot(tmp_path, files):
    return Snapshot('navigation-fixture', tmp_path, 'fixture-digest', 'synthetic',
                    _lines={path: text.splitlines() for path, text in files.items()}, _files=tuple(sorted(files)))


CASES = [
    ('import_alias', 'compute', {'service.py': 'def compute():\n    return 1\n',
       'api.py': 'from service import compute as calculate\ndef endpoint():\n    return calculate()\n',
       'tests/test_api.py': 'from api import endpoint as run\ndef test_result():\n    assert run() == 1\n'},
     {('service.py', 1), ('api.py', 3), ('tests/test_api.py', 3)}),
    ('relative_module_alias', 'execute', {'pkg/worker.py': 'def execute():\n    return 2\n',
       'pkg/api.py': 'from . import worker as w\ndef endpoint():\n    return w.execute()\n',
       'tests/test_api.py': 'from pkg.api import endpoint as run\ndef test_result():\n    assert run() == 2\n'},
     {('pkg/worker.py', 1), ('pkg/api.py', 3), ('tests/test_api.py', 3)}),
    ('direct_reference_control', 'compute', {'service.py': 'def compute():\n    return 1\n',
       'tests/test_service.py': 'from service import compute\ndef test_result():\n    assert compute() == 1\n'},
     {('service.py', 1), ('tests/test_service.py', 3)}),
]


@pytest.mark.parametrize('name,symbol,files,gold', CASES)
def test_multifile_evidence_comparison(tmp_path, name, symbol, files, gold):
    source = snapshot(tmp_path, files)
    _, lexical = search(source, Settings(), symbol)
    _, observed = navigate_symbol(source, Settings(), symbol, 2)
    lexical_lines = {(path, line) for path, start, end in lexical for line in range(start, end + 1)}
    navigation_lines = {(path, line) for path, start, end in observed for line in range(start, end + 1)}
    assert gold <= navigation_lines
    if name != 'direct_reference_control':
        assert len(gold & navigation_lines) > len(gold & lexical_lines)
    else:
        assert gold <= lexical_lines


def test_depth_bounds_labels_and_whole_line_evidence(tmp_path):
    _, symbol, files, _ = CASES[0]
    source = snapshot(tmp_path, files)
    shallow = navigation_hits(source, symbol, depth=0)
    assert not any(hit.path.startswith('tests/') for hit in shallow)
    once = navigation_hits(source, symbol, depth=1)
    assert any(hit.path == 'api.py' and hit.start == 3 for hit in once)
    assert not any(hit.path.startswith('tests/') for hit in once)
    twice = navigation_hits(source, symbol, depth=2)
    assert any(hit.kind == 'related_test_candidate' for hit in twice)
    assert len(navigation_hits(source, symbol, depth=2, limit=2)) == 2
    observation, evidence = navigate_symbol(source, Settings(), symbol, 2)
    assert 'Uncertain edges' in observation and 'no runtime dispatch' in observation
    assert all(start == end and f'{path}:{start}:' in observation for path, start, end in evidence)
    observation, evidence = navigate_symbol(source, Settings(max_observation_chars=10), symbol, 2)
    assert len(observation) <= 10 and not evidence
    with pytest.raises(ToolError) as error:
        navigate_symbol(source, Settings(search_timeout_s=0), symbol, 1)
    assert error.value.kind == 'timeout'
    for depth in (-1, 3, True):
        with pytest.raises(ToolError):
            navigate_symbol(source, Settings(), symbol, depth)


def test_no_execution_unparseable_or_excluded_files(tmp_path):
    source = snapshot(tmp_path, {'service.py': 'raise RuntimeError("never execute")\ndef compute(): pass',
                                'src.py': 'from service import compute as run\nrun()',
                                'broken.py': 'from service import compute as run\ndef broken(:'})
    (tmp_path / 'excluded.py').write_text('from service import compute as leak\nleak()')
    hits = navigation_hits(source, 'compute', depth=2)
    assert any(hit.path == 'src.py' and hit.start == 2 for hit in hits)
    assert all(hit.path != 'excluded.py' for hit in hits)
    with pytest.raises(TimeoutError):
        navigation_hits(source, 'compute', deadline=time.perf_counter() - 1)


def test_opt_in_agent_dispatch_preserves_default_and_ranked_schemas(tmp_path, monkeypatch):
    from companion import agent
    from companion.llm import LLMResponse, ToolCall
    from companion.trace import Tracer
    source = snapshot(tmp_path, CASES[0][2])
    for variant in ('agent', 'agent_ranked', 'agent_navigation'):
        seen = []
        calls = [ToolCall('finish', 'finish', json.dumps({'answer': '', 'status': 'partial', 'reason': 'done'}))]
        if variant == 'agent_navigation':
            calls.insert(0, ToolCall('navigate', 'navigate_symbol', json.dumps({'symbol': 'compute', 'depth': 2, 'reason': 'inspect aliases'})))
        def model(*args, **kwargs):
            seen.append([schema['name'] for schema in kwargs['tools']])
            call = calls.pop(0)
            return LLMResponse('', [call], [], {'input_tokens': 1, 'cached_tokens': 0,
                'output_tokens': 1, 'reasoning_tokens': 0}, 0.0, 0.0)
        monkeypatch.setattr(agent, 'call_model', model)
        tracer = Tracer(None)
        result = agent.run_agent('Find upstream callers', source, Settings(), tracer,
                                 variant=variant, ranked_tools=variant == 'agent_ranked')
        assert ('navigate_symbol' in seen[0]) == (variant == 'agent_navigation')
        if variant == 'agent':
            assert seen[0] == [schema['name'] for schema in BASE_TOOL_SCHEMAS]
        if variant == 'agent_navigation':
            assert ('api.py', 3, 3) in result['evidence']


@pytest.mark.parametrize('task_id,symbol,expected', [
    ('R08', 'dispatch_hook', [(2, 5, 2, 4), (2, 5, 2, 6)]),
    ('F05', '_find_error_handler', [(3, 5, 3, 4), (3, 5, 3, 4)]),
])
def test_frozen_multifile_task_evidence_comparison(task_id, symbol, expected):
    from companion.tasks import get_task
    task = get_task(task_id)
    source = Snapshot.load(task['repo'])
    spans = [item['span'] for item in task['checklist'] if item.get('span')]
    gold = {(path, line) for path, start, end in spans for line in range(start, end + 1)}
    measured = []
    for _, evidence in (search(source, Settings(), symbol), navigate_symbol(source, Settings(), symbol, 2)):
        observed = {(path, line) for path, start, end in evidence for line in range(start, end + 1)}
        overlap = sum(any(path == found and start <= line <= end for found, line in observed)
                      for path, start, end in spans)
        measured.append((overlap, len(spans), len(gold & observed), len(observed)))
    assert measured == expected
