import time
from pathlib import Path

import pytest

from companion.config import Settings
from companion.retrieval import ranked_hits, symbol_hits, tokens
from companion.tools import REPO_TOOLS, TOOL_SCHEMAS, Snapshot, ToolError, lookup_symbol, ranked_search, search


def snap(tmp_path, files):
    return Snapshot('toy', tmp_path, 'full-frozen-digest', 'fixture',
                    _lines={p: text.splitlines() for p, text in files.items()}, _files=tuple(sorted(files)))


def test_identifier_splitting():
    assert tokens('HTTPAdapter retry_count getResponse') == [
        'httpadapter', 'http', 'adapter', 'retry_count', 'retry', 'count', 'getresponse', 'get', 'response']


def test_ranked_concept_retrieval_and_literal_preserved(tmp_path):
    source = snap(tmp_path, {'retry.py': 'def configureRetry():\n    retry_count = 3\n', 'other.py': 'unrelated = 1'})
    obs, ev = ranked_search(source, Settings(), 'retry count')
    assert ev[0] == ('retry.py', 2, 2)
    assert 'full-frozen-digest' in obs
    assert search(source, Settings(), 'retry count')[1] == []


def test_deterministic_ties_filters_and_query_duplicates(tmp_path):
    source = snap(tmp_path, {'z.py': 'needle = 1', 'a.py': 'needle = 1'})
    expected = ranked_hits(source, 'needle')
    assert [h.path for h in expected] == ['a.py', 'z.py']
    assert ranked_hits(source, 'needle needle') == expected
    assert ranked_hits(source, 'needle') == expected
    assert [h.path for h in ranked_hits(source, 'needle', path_filter='z*')] == ['z.py']
    assert ranked_hits(source, 'needle', path_filter='missing') == []


def test_symbol_definitions_qualified_async_and_boundaries(tmp_path):
    source = snap(tmp_path, {'a.py': 'SessionStore = 1\nSession()\nclass Owner:\n    async def Session(self):\n        pass\n',
                             'b.py': 'def Session():\n    pass\n'})
    hits = symbol_hits(source, 'Session')
    assert [(h.path, h.start, h.kind) for h in hits] == [
        ('a.py', 4, 'definition'), ('b.py', 1, 'definition'), ('a.py', 2, 'reference')]
    qualified = symbol_hits(source, 'Owner.Session')
    assert qualified[0].start == 4 and qualified[0].kind == 'definition'
    assert all(h.kind == 'reference' for h in symbol_hits(source, 'session'))
    assert symbol_hits(source, 'SessionStore')[0].start == 1


def test_unparseable_source_degrades_to_explicit_references(tmp_path):
    source = snap(tmp_path, {'broken.py': 'def handler(:\n    handler()'})
    assert all(h.kind == 'reference' for h in symbol_hits(source, 'handler'))


def test_limits_no_match_and_bad_queries(tmp_path):
    source = snap(tmp_path, {'a.py': '\n'.join('needle' for _ in range(40))})
    assert len(ranked_hits(source, 'needle')) == 20
    assert len(symbol_hits(source, 'needle', limit=3)) == 3
    assert len(ranked_search(source, Settings(max_search_hits=2), 'needle')[1]) == 2
    assert ranked_search(source, Settings(), 'nonexistent')[1] == []
    assert lookup_symbol(source, Settings(), 'nonexistent')[1] == []
    for tool, query in [(ranked_search, ''), (lookup_symbol, ''), (lookup_symbol, 'foo bar')]:
        with pytest.raises(ToolError) as error:
            tool(source, Settings(), query)
        assert error.value.kind == 'bad_args'


def test_deadlines(tmp_path):
    source = snap(tmp_path, {'a.py': 'needle'})
    for function in (ranked_hits, symbol_hits):
        with pytest.raises(TimeoutError):
            function(source, 'needle', deadline=time.perf_counter() - 1)
    for function in (ranked_search, lookup_symbol):
        with pytest.raises(ToolError) as error:
            function(source, Settings(search_timeout_s=0), 'needle')
        assert error.value.kind == 'timeout'


def test_oversize_lines_are_not_evidence_and_budget_obeyed(tmp_path):
    source = snap(tmp_path, {'a.py': 'needle' + ' x' * 3000 + '\nneedle'})
    for function in (ranked_search, lookup_symbol):
        obs, ev = function(source, Settings(max_observation_chars=300), 'needle')
        assert len(obs) <= 300
        assert ('a.py', 1, 1) not in ev
        assert ('a.py', 2, 2) in ev
    obs, ev = ranked_search(source, Settings(max_observation_chars=10), 'needle')
    assert len(obs) <= 10 and not ev


def test_snapshot_content_not_disk_and_no_cross_snapshot_cache(tmp_path):
    (tmp_path / 'a.py').write_text('def diskOnly(): pass')
    first = snap(tmp_path, {'a.py': 'def firstName(): pass'})
    second = snap(tmp_path, {'a.py': '\n\ndef secondName(): pass'})
    assert symbol_hits(first, 'firstName')[0].start == 1
    assert symbol_hits(second, 'secondName')[0].start == 3
    assert not symbol_hits(second, 'firstName')
    assert not symbol_hits(first, 'diskOnly')
    assert ranked_hits(first, 'firstName')[0].snapshot == first.commit


def test_allowed_file_set_is_only_source(tmp_path):
    (tmp_path / 'private.py').write_text('forbiddenSentinel')
    source = snap(tmp_path, {'public.py': 'allowedIdentifier'})
    assert not ranked_hits(source, 'forbiddenSentinel')
    assert not symbol_hits(source, 'forbiddenSentinel')


def test_additive_tool_registration():
    for name in ('search', 'ranked_search', 'lookup_symbol'):
        assert name in REPO_TOOLS
        schema = next(s for s in TOOL_SCHEMAS if s['name'] == name)
        assert schema['strict']
        assert set(schema['parameters']['required']) == set(schema['parameters']['properties'])
        assert schema['parameters']['additionalProperties'] is False


@pytest.mark.parametrize('tool,args', [('ranked_search', {'query': 'needle'}),
                                       ('lookup_symbol', {'symbol': 'needle'})])
def test_agent_dispatch_tracks_evidence_and_budget(tmp_path, monkeypatch, tool, args):
    import json
    from companion import agent
    from companion.llm import LLMResponse, ToolCall
    from companion.trace import Tracer

    source = snap(tmp_path, {'a.py': 'def needle(): pass'})
    calls = [ToolCall('retrieve', tool, json.dumps({**args, 'path_filter': None, 'reason': 'find definition'})),
             ToolCall('finish', 'finish', json.dumps({'answer': 'See `a.py:1-1`.',
                                                    'status': 'partial', 'reason': 'budget'}))]
    choices = []

    def model(*unused, **kwargs):
        choices.append(kwargs['tool_choice'])
        call = calls.pop(0)
        return LLMResponse('', [call], [{'type': 'function_call', 'call_id': call.call_id,
                                        'name': call.name, 'arguments': call.arguments}],
                           {'input_tokens': 1, 'cached_tokens': 0, 'output_tokens': 1, 'reasoning_tokens': 0},
                           0.0, 0.0)

    monkeypatch.setattr(agent, 'call_model', model)
    tracer = Tracer(None)
    result = agent.run_agent('Find needle', source, Settings(max_tool_calls=1), tracer, ranked_tools=True)
    assert result['evidence'] == [('a.py', 1, 1)]
    assert result['totals']['tool_calls'] == 1
    assert choices[-1] == {'type': 'function', 'name': 'finish'}
    assert any(e.get('tool') == tool and e.get('ok') for e in tracer.events)


def test_baseline_keeps_original_tool_schemas(tmp_path, monkeypatch):
    import json
    from companion import agent
    from companion.llm import LLMResponse, ToolCall
    from companion.trace import Tracer

    seen = []
    call = ToolCall('finish', 'finish', json.dumps({'answer': '', 'status': 'partial', 'reason': 'done'}))
    def model(*args, **kwargs):
        seen.extend(kwargs['tools'])
        return LLMResponse('', [call], [],
            {'input_tokens': 1, 'cached_tokens': 0, 'output_tokens': 1, 'reasoning_tokens': 0}, 0.0, 0.0)
    monkeypatch.setattr(agent, 'call_model', model)
    agent.run_agent('ticket', snap(tmp_path, {'a.py': 'x = 1'}), Settings(), Tracer(None))
    assert [schema['name'] for schema in seen] == [
        'list_files', 'search', 'read_lines', 'check_citations', 'ask_user', 'finish']


def test_symbol_limit_preserves_earliest_definitions_and_references(tmp_path):
    source = snap(tmp_path, {'a.py': '\n'.join(f'def target(): pass\ntarget()' for _ in range(30))})
    definitions = symbol_hits(source, 'target', limit=3)
    assert [(h.start, h.kind) for h in definitions] == [(1, 'definition'), (3, 'definition'), (5, 'definition')]
    references = symbol_hits(source, 'target', path_filter='a.py', limit=35)
    assert [h.start for h in references if h.kind == 'reference'] == [2, 4, 6, 8, 10]
