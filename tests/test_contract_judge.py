"""Deterministic isolated judge validation; no real API calls."""
import copy
import json
from types import SimpleNamespace

import pytest

from companion import contract_judge as judge
from companion.config import Settings


TASK = dict(ticket='ticket',expected_decision='answer',required_steps=['step'],
    checklist=[dict(id='fact',fact='private gold')],clarification='Use A')
LABELS = dict(decision='answer',items=[dict(id='fact',covered=True)],
    claim_support=['supported'],required_steps=['present'],decision_appropriate=True,
    targeted_clarification=None,critical_error=False,actionable_success=True)
EVENTS = [dict(action='budget_settled',cost_usd=.012)]


def fake(monkeypatch, labels):
    calls=[]
    def model(*args,**kwargs):
        calls.append((args,kwargs))
        return SimpleNamespace(text=json.dumps(labels),events=EVENTS,cost_usd=.012)
    monkeypatch.setattr(judge,'call_model',model)
    monkeypatch.setattr(judge,'_cited_code',lambda *a:'safe source')
    return calls


def test_valid_labels_private_payload_guarded_model_and_cost(monkeypatch):
    calls=fake(monkeypatch,LABELS)
    events=[]
    result=judge.judge_contract(TASK,'answer',None,Settings(),_event_sink=events.append)
    assert result['review_metrics']['actionable_success'] is True
    assert result['judge_cost_usd']==.012 and events==EVENTS
    assert calls[0][1]['model']=='gpt-6.1-sol'
    assert calls[0][1]['text_format']==judge.FORMAT
    assert 'private gold' not in json.dumps(result)
    assert result['checklist_labels'][0]['item_id_hash'] != 'fact'


@pytest.mark.parametrize('change',[
    dict(items=[dict(id='fact',covered=True),dict(id='fact',covered=True)]),
    dict(items=[dict(id='wrong',covered=True)]),dict(items=[dict(id='fact',covered='yes')]),
    dict(items=[dict(id='fact',covered=None)]),dict(claim_support=[]),
    dict(required_steps=[]),dict(claim_support=['unknown']),dict(critical_error=None),
    dict(decision='unknown'),dict(targeted_clarification=True),dict(extra='private'),
    dict(items=None),dict(decision=[]),dict(claim_support=None),
])
def test_invalid_or_conflicting_labels_preserve_settled_events(monkeypatch,change):
    fake(monkeypatch,{**copy.deepcopy(LABELS),**change})
    with pytest.raises((ValueError,TypeError)) as error:
        judge.judge_contract(TASK,'answer',None,Settings())
    assert error.value.events==EVENTS


def test_unknown_is_not_success_or_zero(monkeypatch):
    labels={**LABELS,'items':[dict(id='fact',covered=None)],'claim_support':['unknown'],
        'required_steps':['unknown'],'decision_appropriate':None,'critical_error':None,'actionable_success':None}
    fake(monkeypatch,labels)
    result=judge.judge_contract(TASK,'answer',None,Settings())
    assert result['checklist_coverage'] is None
    assert result['review_metrics']['semantic_claim_precision'] is None
    assert result['review_metrics']['actionable_success'] is None


def test_clarification_needs_observed_successful_reply(monkeypatch):
    calls=fake(monkeypatch,{**LABELS,'targeted_clarification':True})
    task={**TASK,'expected_decision':'clarify'}
    context=dict(asked_user=True,clarification=[dict(event='tool_call')])
    with pytest.raises(ValueError):
        judge.judge_contract(task,'answer',None,Settings(),context=context)
    assert json.loads(calls[-1][0][2][0]['content'])['developer_reply'] is None
    context['clarification'].append(dict(event='tool_result',observation='Developer reply: Use A',ok=True))
    result=judge.judge_contract(task,'answer',None,Settings(),context=context)
    assert result['review']['clarification_reply_available'] is True
    assert json.loads(calls[-1][0][2][0]['content'])['developer_reply']=='Use A'


def test_abstention_must_be_explicit(monkeypatch):
    fake(monkeypatch,LABELS)
    with pytest.raises(ValueError,match='abstention'):
        judge.judge_contract({**TASK,'expected_decision':'abstain'},'answer',None,Settings())


@pytest.mark.parametrize('targeted',[False,None])
def test_positive_clarification_rejects_untargeted_or_unknown_question(monkeypatch,targeted):
    fake(monkeypatch,{**LABELS,'targeted_clarification':targeted})
    context=dict(asked_user=True,clarification=[dict(event='tool_call'),
        dict(event='tool_result',observation='Developer reply: Use A',ok=True)])
    with pytest.raises(ValueError,match='targeted') as error:
        judge.judge_contract({**TASK,'expected_decision':'clarify'},'answer',None,Settings(),context=context)
    assert error.value.events==EVENTS


def test_positive_answer_task_rejects_wrong_actual_decision(monkeypatch):
    fake(monkeypatch,{**LABELS,'decision':'clarify'})
    with pytest.raises(ValueError,match='answer decision') as error:
        judge.judge_contract(TASK,'answer',None,Settings())
    assert error.value.events==EVENTS
