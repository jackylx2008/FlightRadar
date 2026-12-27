import httpx
import pytest
from fastapi.testclient import TestClient

from flows.modules.diagnostics import ChannelError, classify_failure, public_error
from flows.web.app import create_app
from flows.workflows.results import complete


@pytest.mark.parametrize('status,expected', [(401, 'provider_auth'), (403, 'provider_access'),
                                           (429, 'provider_rate_limit'), (502, 'provider_unavailable')])
def test_provider_errors_never_expose_credentials(status, expected):
    request = httpx.Request('GET', 'https://example.invalid/search?api_key=private-test-key')
    response = httpx.Response(status, request=request)
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        code = classify_failure(exc)
    assert code == expected
    assert 'private-test-key' not in public_error(code)
    assert 'private-test-key' not in public_error('private-test-key')


def test_timeout_and_budget_classification():
    assert classify_failure(httpx.ReadTimeout('private-test-key')) == 'query_timeout'
    assert classify_failure(ChannelError('budget_exhausted')) == 'budget_exhausted'
    assert classify_failure(ValueError('raw provider response')) == 'invalid_response'


def test_unsupported_node_has_actionable_wait_reason(context, strategy):
    app = create_app(context)
    store = app.state.store
    sid = store.save_strategy(strategy)
    store.enqueue(sid, context.settings)
    store.heartbeat('unsupported', [])
    with TestClient(app) as client:
        client.headers['Authorization'] = 'Bearer test-token'
        data = client.get('/api/status').json()
        assert data['collection']['state'] == 'unavailable'
        assert '不支持当前渠道' in data['tasks'][0]['waiting_reason']
        assert data['tasks'][0]['query']['origin'] == 'PEK'
        assert 'strategy' not in data['tasks'][0]
        store.heartbeat('configured-node', ['sample'])
        assert client.get('/api/status').json()['collection']['state'] == 'ready'


def test_retry_is_single_and_old_lease_invalid(store, strategy, context):
    sid = store.save_strategy(strategy)
    store.enqueue(sid, context.settings)
    store.heartbeat('node-a', ['sample'])
    task = store.claim('node-a', context.settings)
    complete(store, task['id'], 'node-a', task['lease'], [], 'budget_exhausted', context.settings)
    assert '预算已用尽' in store.snapshot(60)['tasks'][0]['error']
    assert store.retry_task(task['id'], context.settings)['state'] == 'queued'
    with pytest.raises(ValueError, match='只能重试'):
        store.retry_task(task['id'], context.settings)
    with pytest.raises(ValueError, match='租约'):
        complete(store, task['id'], 'node-a', task['lease'], [], None, context.settings)
    replacement = store.claim('node-a', context.settings)
    assert replacement['lease'] != task['lease']


def test_retry_rejects_changed_strategy(store, strategy, context):
    sid = store.save_strategy(strategy)
    store.enqueue(sid, context.settings)
    store.heartbeat('node-a', ['sample'])
    task = store.claim('node-a', context.settings)
    complete(store, task['id'], 'node-a', task['lease'], [], 'provider_auth', context.settings)
    strategy.enabled = False
    store.save_strategy(strategy, sid)
    with pytest.raises(ValueError, match='策略已更新或暂停'):
        store.retry_task(task['id'], context.settings)


def test_retry_api_auth_and_invalid_task(context):
    with TestClient(create_app(context)) as client:
        assert client.post('/api/tasks/missing/retry', json={}).status_code == 401
        client.headers['Authorization'] = 'Bearer test-token'
        assert client.post('/api/tasks/missing/retry', json={}).status_code == 409


def test_discontinued_channel_never_queues_or_claims(context, strategy):
    from flows.modules.channels import calendar_queries
    calendar_queries.clear()
    app = create_app(context)
    store = app.state.store
    sid = store.save_strategy(strategy)
    store.heartbeat('old-worker', ['sample'])
    assert store.enqueue(sid, context.settings, manual=True) == []
    assert store.claim('old-worker', context.settings) is None
    with TestClient(app) as client:
        client.headers['Authorization'] = 'Bearer test-token'
        response = client.get('/api/status').json()
        assert response['collection']['state'] == 'research'
        assert response['channels'] == []
        assert '公开接口调研中' in response['collection']['message']
        result = client.post(f'/api/strategies/{sid}/run', json={}).json()
        assert result['task_ids'] == []
        assert '尚未接通' in result['message']


def test_removed_channel_cannot_retry(store, strategy, context, monkeypatch):
    from flows.modules.channels import calendar_queries

    sid = store.save_strategy(strategy)
    store.enqueue(sid, context.settings)
    store.heartbeat('node', ['sample'])
    task = store.claim('node', context.settings)
    complete(store, task['id'], 'node', task['lease'], [], 'query_timeout', context.settings)
    monkeypatch.delitem(calendar_queries, 'sample')
    with pytest.raises(ValueError, match='渠道不可用'):
        store.retry_task(task['id'], context.settings)
