from unittest.mock import Mock

import httpx2 as httpx
import pytest
from openai import APIConnectionError, AuthenticationError, BadRequestError, RateLimitError

from companion import llm
from companion.config import Settings


def fake_client(monkeypatch, side_effect):
    client = Mock()
    client.responses.create.side_effect = side_effect
    monkeypatch.setattr(llm, 'get_client', lambda settings: client)
    return client


def test_deadline_stops_before_creating_client(monkeypatch):
    factory = Mock()
    monkeypatch.setattr(llm, 'get_client', factory)
    monkeypatch.setattr(llm.time, 'perf_counter', lambda: 10)
    with pytest.raises(llm.DeadlineExceeded):
        llm.call_model(Settings(), 't', [], deadline=9)
    factory.assert_not_called()


def test_retry_will_not_sleep_past_deadline(monkeypatch):
    client = fake_client(monkeypatch, APIConnectionError(request=httpx.Request('GET', 'https://example.org')))
    sleep = Mock()
    monkeypatch.setattr(llm.time, 'sleep', sleep)
    monkeypatch.setattr(llm.time, 'perf_counter', lambda: 0)
    with pytest.raises(llm.DeadlineExceeded):
        llm.call_model(Settings(), 't', [], deadline=1)
    assert client.responses.create.call_args.kwargs['timeout'] == 1
    sleep.assert_not_called()
    client.close.assert_called_once()


@pytest.mark.parametrize('error_cls,status', [(AuthenticationError, 401), (BadRequestError, 400)])
def test_permanent_api_errors_are_safe_typed_and_closed(monkeypatch, error_cls, status):
    response = httpx.Response(status, request=httpx.Request('POST', 'https://example.org'))
    client = fake_client(monkeypatch, error_cls('sensitive detail', response=response, body=None))
    with pytest.raises(llm.LLMError) as caught:
        llm.call_model(Settings(), 't', [])
    assert not caught.value.retryable
    assert 'sensitive' not in str(caught.value)
    assert client.responses.create.call_count == 1
    client.close.assert_called_once()


def test_session_reuses_client_and_closes_on_error(monkeypatch):
    from test_budget import response as budget_response
    response = budget_response()
    factory = Mock(return_value=Mock())
    factory.return_value.responses.create.return_value = response
    monkeypatch.setattr(llm, 'get_client', factory)
    with pytest.raises(RuntimeError):
        with llm.client_session(Settings()):
            llm.call_model(Settings(api_timeout_s=3), 't', [])
            llm.call_model(Settings(api_timeout_s=7), 't', [])
            assert [c.kwargs['timeout'] for c in factory.return_value.responses.create.call_args_list] == [3, 7]
            raise RuntimeError('caller failed')
    factory.assert_called_once()
    factory.return_value.close.assert_called_once()


def test_server_retry_after_beyond_deadline_is_not_retried_early(monkeypatch):
    response = httpx.Response(429, headers={'retry-after': '60'},
                              request=httpx.Request('POST', 'https://example.org'))
    client = fake_client(monkeypatch, RateLimitError('throttled', response=response, body=None))
    sleep = Mock()
    monkeypatch.setattr(llm.time, 'perf_counter', lambda: 0)
    monkeypatch.setattr(llm.time, 'sleep', sleep)
    with pytest.raises(llm.DeadlineExceeded):
        llm.call_model(Settings(), 't', [], deadline=30)
    sleep.assert_not_called()
    assert client.responses.create.call_count == 1


def test_quota_error_is_not_retried(monkeypatch):
    response = httpx.Response(429, request=httpx.Request('POST', 'https://example.org'))
    client = fake_client(monkeypatch, RateLimitError('quota', response=response,
                                                    body={'code': 'insufficient_quota'}))
    with pytest.raises(llm.LLMError) as caught:
        llm.call_model(Settings(), 't', [])
    assert not caught.value.retryable
    assert client.responses.create.call_count == 1


def test_bad_request_retains_sanitized_provider_message(monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', 'private-api-credential')
    response = httpx.Response(400, request=httpx.Request('POST', 'https://example.org'))
    error = BadRequestError('SDK request contains private source', response=response, body={
        'error': {'message': 'Unsupported parameter: temperature.\n'
                  'api_key="private-api-credential" password=super-secret '
                  'Authorization: Bearer unknown-bearer-token sk-another-secret'},
        'request': {'input': 'private source'},
    })
    fake_client(monkeypatch, error)
    with pytest.raises(llm.LLMError) as caught:
        llm.call_model(Settings(), 't', [])
    message = str(caught.value)
    assert 'BadRequestError (status 400): Unsupported parameter: temperature.' in message
    assert '[REDACTED]' in message
    uncertain = next(e for e in caught.value.events if e['action'] == 'budget_uncertain')
    assert uncertain['reserved_usd'] > 0
    assert llm.budget_diagnostics(caught.value.events)['settled_cost_usd'] == 0
    for secret in ('private-api-credential', 'super-secret', 'unknown-bearer-token',
                   'sk-another-secret', 'private source'):
        assert secret not in message


def test_retry_logs_bounded_sanitized_message(monkeypatch):
    from test_budget import response as budget_response

    response = httpx.Response(429, request=httpx.Request('POST', 'https://example.org'))
    error = RateLimitError('SDK detail', response=response,
                          body={'message': 'Rate limit exceeded. token="private token" ' + 'x' * 1000})
    fake_client(monkeypatch, [error, budget_response()])
    monkeypatch.setattr(llm.time, 'sleep', lambda wait: None)
    result = llm.call_model(Settings(), 't', [])
    retry = next(e for e in result.events if e['action'] == 'api_retry')
    assert retry['error'].startswith('RateLimitError (status 429): Rate limit exceeded.')
    assert 'private token' not in retry['error']
    assert len(retry['error']) <= 550
    diagnostics = llm.budget_diagnostics(result.events)
    assert diagnostics['reserved_usd'] > 0
    assert len(diagnostics['uncertain_reservations']) == 1
    assert diagnostics['settled_cost_usd'] == result.cost_usd


def test_usage_failure_keeps_finally_reservation_diagnostics(monkeypatch):
    from test_budget import response as budget_response

    response = budget_response()
    response.usage = None
    fake_client(monkeypatch, [response])
    with pytest.raises(llm.LLMError, match='missing usage') as caught:
        llm.call_model(Settings(), 't', [])
    diagnostics = llm.budget_diagnostics(caught.value.events)
    assert diagnostics['reserved_usd'] > 0
    assert len(diagnostics['uncertain_reservations']) == 1
