from concurrent.futures import ProcessPoolExecutor
from types import SimpleNamespace as NS
from unittest.mock import Mock
import sqlite3

import pytest
from companion.budget import BudgetError, Ledger, SCALE, usage_cost
from companion import llm
from companion.config import Settings


def usage(**kw):
    return dict(input_tokens=1000,cached_tokens=200,cache_write_tokens=300,
                output_tokens=100,reasoning_tokens=50,**kw)


def response():
    return NS(id='resp_test',output=[],service_tier='default',usage=NS(
        input_tokens=1000,output_tokens=100,total_tokens=1100,
        input_tokens_details=NS(cached_tokens=200,cache_write_tokens=300,
            cache_write_tokens_details=NS(ttl_30m_tokens=300,ttl_12h_tokens=0)),
        output_tokens_details=NS(reasoning_tokens=50)))


def _reserve(path):
    try:
        Ledger(path).reserve('gpt-6-luna',4096)
        return True
    except BudgetError:
        return False


def test_atomic_multiprocess_reservations(tmp_path):
    path=tmp_path/'parallel.db'; ledger=Ledger(path); ledger.initialize('199.4')
    with ProcessPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(_reserve,[str(path)]*12))
    assert sum(results)==2  # each reserves $0.265572, only two fit
    assert ledger.status()['available_usd'] >= 0


def test_usage_subsets_and_long_context():
    assert usage_cost('gpt-6-luna',usage()) == 139500
    u=usage(); u.update(input_tokens=300000)
    assert usage_cost('gpt-6-luna',u) == 60054000
    u['reasoning_tokens']=101
    with pytest.raises(BudgetError): usage_cost('gpt-6-luna',u)


def test_settle_idempotent_and_conflict():
    ledger=Ledger(); r=ledger.reserve('gpt-6-luna',4096)
    ledger.settle(r,usage()); ledger.settle(r,usage())
    assert ledger.status()['spent_usd']==0.0001395
    assert ledger.status()['reserved_usd']==0
    other=usage(); other['input_tokens']+=1
    with pytest.raises(BudgetError): ledger.settle(r,other)


def test_unknown_price_missing_usage_and_negative():
    ledger=Ledger()
    with pytest.raises(BudgetError): ledger.reserve('unknown',4096)
    r=ledger.reserve('gpt-6-luna',4096)
    with pytest.raises(BudgetError): ledger.settle(r,None)
    with pytest.raises(BudgetError): ledger.reconcile(r,'-1','invoice')
    assert ledger.status()['reserved_usd']>0


def test_no_reset_no_missing_auto_create(tmp_path):
    path=tmp_path/'budget.db'; ledger=Ledger(path)
    with pytest.raises(sqlite3.OperationalError): ledger.status()
    assert not path.exists()
    ledger.initialize('0')
    with pytest.raises(FileExistsError): ledger.initialize('0')


def test_uncertain_call_retained_across_restart_and_reconciliation():
    ledger=Ledger(); r=ledger.reserve('gpt-6-luna',4096); ledger.uncertain(r)
    assert Ledger().status()['reserved_usd']>0
    ledger.reconcile(r,'0.02','provider invoice reference 123')
    assert ledger.status()['spent_usd']==0.02
    assert ledger.status()['reserved_usd']==0
    with pytest.raises(BudgetError): ledger.reconcile(r,'0','duplicate')


def test_launch_cap(monkeypatch):
    monkeypatch.setenv('COMPANION_LAUNCH_BUDGET_USD','0.3')
    ledger=Ledger(); ledger.reserve('gpt-6-luna',4096,'launch')
    with pytest.raises(BudgetError): ledger.reserve('gpt-6-luna',4096,'launch')
    ledger.reserve('gpt-6-luna',4096,'different-launch')


def test_success_recorded_before_output_parsing(monkeypatch):
    client=Mock(); resp=response(); resp.output=[None]
    client.responses.create.return_value=resp
    monkeypatch.setattr(llm,'get_client',lambda s:client)
    with pytest.raises(AttributeError): llm.call_model(Settings(),'x',[])
    assert Ledger().status()['spent_usd']==0.0001395
    client.close.assert_called_once()


def test_missing_usage_retains_hold_and_stops(monkeypatch):
    client=Mock(); resp=response(); resp.usage=None
    client.responses.create.return_value=resp
    monkeypatch.setattr(llm,'get_client',lambda s:client)
    with pytest.raises(llm.LLMError,match='budget_stop'): llm.call_model(Settings(),'x',[])
    assert Ledger().status()['reserved_usd']>0
    assert client.responses.create.call_count==1


def test_exhausted_budget_never_dispatches(monkeypatch):
    monkeypatch.setenv('COMPANION_LAUNCH_BUDGET_USD','0.01')
    client=Mock(); monkeypatch.setattr(llm,'get_client',lambda s:client)
    with pytest.raises(llm.LLMError,match='budget_stop'): llm.call_model(Settings(),'x',[])
    client.responses.create.assert_not_called()


def test_agent_and_judge_share_global_ledger(monkeypatch):
    client=Mock(); client.responses.create.side_effect=[response(),response()]
    monkeypatch.setattr(llm,'get_client',lambda s:client)
    for model in ['gpt-6-luna','gpt-6.1-sol']:
        llm.call_model(Settings(),'x',[],model=model)
    assert Ledger().status()['spent_usd'] == (139500+2770000)/SCALE
    assert len(Ledger().status()['launches'])==1


def test_retry_keeps_uncertain_attempt_and_counts_success(monkeypatch):
    import httpx2 as httpx
    from openai import APIConnectionError
    client=Mock()
    client.responses.create.side_effect=[
        APIConnectionError(request=httpx.Request('POST','https://example.org')),response()]
    monkeypatch.setattr(llm,'get_client',lambda s:client)
    monkeypatch.setattr(llm.time,'sleep',lambda seconds:None)
    result=llm.call_model(Settings(),'secret prompt never stored',[])
    assert result.retries==1
    status=Ledger().status()
    assert status['spent_usd']==0.0001395
    assert status['reserved_usd']==0.265572
    assert status['launches'][0]['calls']==2
    with Ledger().connect() as db:
        assert 'secret prompt' not in str(db.execute('SELECT * FROM calls').fetchall())


def test_unknown_price_blocks_before_api(monkeypatch):
    client=Mock(); monkeypatch.setattr(llm,'get_client',lambda s:client)
    with pytest.raises(llm.LLMError,match='verified budget pricing'):
        llm.call_model(Settings(),'x',[],model='unpriced-model')
    client.responses.create.assert_not_called()


def test_unknown_tier_and_missing_write_usage_do_not_become_zero(monkeypatch):
    client=Mock(); monkeypatch.setattr(llm,'get_client',lambda s:client)
    for mode in ('tier','usage'):
        resp=response()
        if mode=='tier': resp.service_tier='priority'
        else: del resp.usage.input_tokens_details.cache_write_tokens
        client.responses.create.return_value=resp
        with pytest.raises(llm.LLMError,match='budget_stop'):
            llm.call_model(Settings(),'x',[])
    status=Ledger().status()
    assert status['spent_usd']==0
    assert status['reserved_usd']==2*0.265572


def test_sdk_usage_without_optional_cache_lifetime_settles(monkeypatch):
    from openai.types.responses.response_usage import ResponseUsage

    resp = response()
    resp.usage = ResponseUsage.model_validate({
        'input_tokens': 1000, 'output_tokens': 100, 'total_tokens': 1100,
        'input_tokens_details': {'cached_tokens': 200, 'cache_write_tokens': 300},
        'output_tokens_details': {'reasoning_tokens': 50},
    })
    client = Mock()
    client.responses.create.return_value = resp
    monkeypatch.setattr(llm, 'get_client', lambda s: client)
    llm.call_model(Settings(), 'x', [])
    assert client.responses.create.call_args.kwargs['prompt_cache_options'] == {'ttl': '30m'}
    assert Ledger().status()['spent_usd'] == 0.0001395
    assert Ledger().status()['reserved_usd'] == 0
    with pytest.raises(BudgetError, match='cache lifetime'):
        llm._usage_dict(resp.usage)


@pytest.mark.parametrize('details,valid', [
    ({'ttl_30m_tokens': 300, 'ttl_12h_tokens': 0}, True),
    ({'ttl_30m_tokens': 299, 'ttl_12h_tokens': 1}, False),
    ({'ttl_30m_tokens': 300}, False),
    ({'ttl_30m_tokens': 300, 'ttl_12h_tokens': False}, False),
    ({'ttl_30m_tokens': 'secret-token', 'ttl_12h_tokens': 0}, False),
])
def test_sdk_cache_lifetime_detail_dict(monkeypatch, details, valid):
    from openai.types.responses.response_usage import ResponseUsage

    resp = response()
    resp.usage = ResponseUsage.model_validate({
        'input_tokens': 1000, 'output_tokens': 100, 'total_tokens': 1100,
        'input_tokens_details': {'cached_tokens': 200, 'cache_write_tokens': 300,
                                 'cache_write_tokens_details': details},
        'output_tokens_details': {'reasoning_tokens': 50},
    })
    assert isinstance(resp.usage.input_tokens_details.cache_write_tokens_details, dict)
    client = Mock()
    client.responses.create.return_value = resp
    monkeypatch.setattr(llm, 'get_client', lambda s: client)
    if valid:
        llm.call_model(Settings(), 'x', [])
        assert Ledger().status()['spent_usd'] == 0.0001395
        assert Ledger().status()['reserved_usd'] == 0
    else:
        with pytest.raises(llm.LLMError, match='cache lifetime') as error:
            llm.call_model(Settings(), 'x', [])
        assert 'secret-token' not in str(error.value)
        assert 'writes=300' in str(error.value)
        assert Ledger().status()['reserved_usd'] > 0


@pytest.mark.parametrize('writes,short,long', [(300, 299, 1), (0, 0, 1), (0, False, 0)])
def test_present_cache_lifetime_must_match_even_for_zero_writes(monkeypatch, writes, short, long):
    client = Mock()
    resp = response()
    resp.usage.input_tokens_details.cache_write_tokens = writes
    resp.usage.input_tokens_details.cache_write_tokens_details = NS(
        ttl_30m_tokens=short, ttl_12h_tokens=long)
    client.responses.create.return_value = resp
    monkeypatch.setattr(llm, 'get_client', lambda s: client)
    with pytest.raises(llm.LLMError, match='cache lifetime'):
        llm.call_model(Settings(), 'x', [])
    assert Ledger().status()['reserved_usd'] > 0


@pytest.mark.parametrize('breakpoint', [{'ttl': '12h'}, {'ttl': 'invalid'}, None])
def test_non_30m_cache_breakpoint_rejected_before_reservation_and_dispatch(monkeypatch, breakpoint):
    get_client = Mock()
    monkeypatch.setattr(llm, 'get_client', get_client)
    items = [{'role': 'user', 'content': [{'type': 'input_text', 'text': 'x',
                                           'prompt_cache_breakpoint': breakpoint}]}]
    with pytest.raises(llm.LLMError, match='cache lifetime'):
        llm.call_model(Settings(), 'x', items)
    get_client.assert_not_called()
    assert Ledger().status()['reserved_usd'] == 0


@pytest.mark.parametrize('breakpoint', [{}, {'ttl': '30m'}])
def test_30m_cache_breakpoint_allows_optional_lifetime_omission(monkeypatch, breakpoint):
    client = Mock()
    resp = response()
    del resp.usage.input_tokens_details.cache_write_tokens_details
    client.responses.create.return_value = resp
    monkeypatch.setattr(llm, 'get_client', lambda s: client)
    items = [{'role': 'user', 'content': [{'type': 'input_text', 'text': 'x',
                                           'prompt_cache_breakpoint': breakpoint}]}]
    llm.call_model(Settings(), 'x', items)
    assert Ledger().status()['spent_usd'] == 0.0001395


def test_paid_tool_guard_uses_the_copied_request(monkeypatch):
    tools = [{'type': 'web_search'}]
    client = Mock()
    def initialize(_):
        tools[0]['type'] = 'function'
        return client
    monkeypatch.setattr(llm, 'get_client', initialize)
    with pytest.raises(llm.LLMError, match='built-in paid tools'):
        llm.call_model(Settings(), 'x', [], tools=tools)
    client.responses.create.assert_not_called()
    assert Ledger().status()['reserved_usd'] == 0
    assert Ledger().status()['spent_usd'] == 0
