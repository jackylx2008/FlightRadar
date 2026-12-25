import json
from datetime import date, timedelta

import httpx
import pytest

from flows.modules.config_loader import load_context
from flows.modules.travelpayouts_probe import cache_params, probe_cache
from flows.workflows.interface_probe import run_cache_probe


def query():
    return cache_params("BJS", "TYO", date(2027, 2, 1), date(2027, 2, 8))


@pytest.mark.parametrize("token", ["", "  ", "token\nsecret", "令牌"])
def test_missing_or_invalid_token_never_makes_a_request(token):
    def unexpected(request):
        pytest.fail("无效令牌不能发请求")

    with httpx.Client(transport=httpx.MockTransport(unexpected)) as client:
        result = probe_cache(client, query(), token)
    assert result["requests"] == 0
    assert result["state"] in ("missing_token", "invalid_token_format")


@pytest.mark.parametrize("status,body,expected", [
    (401, '{"error":"secret-token"}', "provider_auth"),
    (403, 'secret-token', "provider_access"),
    (429, 'secret-token', "provider_rate_limit"),
    (302, '', "redirect_not_followed"),
    (200, '{"success":false,"error":"secret-token"}', "provider_error"),
    (200, '{"success":true,"data":{}}', "invalid_response"),
    (200, '{"success":true,"data":[]}', "cache_empty"),
    (200, '<html>secret-token</html>', "invalid_response"),
])
def test_credentials_and_provider_errors_stay_out_of_reports(status, body, expected):
    calls = []

    def respond(request):
        calls.append(request)
        assert request.headers["X-Access-Token"] == "secret-token"
        assert "secret-token" not in str(request.url)
        assert request.url.params["one_way"] == "false"
        assert request.url.params["return_at"] == "2027-02-08"
        return httpx.Response(status, text=body)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = probe_cache(client, query(), "secret-token")
    assert len(calls) == 1
    assert result["state"] == expected
    assert result["verified"] is False
    assert "secret-token" not in json.dumps(result)


def test_only_exact_roundtrips_count_and_none_become_quotes():
    row = dict(origin="BJS", destination="TYO", departure_at="2027-02-01T10:00:00+08:00",
               return_at="2027-02-08T12:00:00+09:00", price=1000, link="private-link")
    rows = [row, row | {"return_at": "2027-02-09"}, row | {"destination": "OSA"},
            row | {"return_at": ""}, "malformed-row"]
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"success": True, "data": rows}))
    with httpx.Client(transport=transport) as client:
        result = probe_cache(client, query(), "secret-token")
    assert result["matching_roundtrips"] == 1
    assert result["returned_rows"] == 5
    assert result["verified"] is False
    assert "price" not in result and "private-link" not in json.dumps(result)


def test_missing_token_workflow_writes_only_diagnostic(context, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("缺少令牌不能联网")

    monkeypatch.setattr(httpx.Client, "get", unexpected)
    departure = date.today() + timedelta(days=20)
    result, path = run_cache_probe(context, "BJS", "TYO", departure, departure + timedelta(days=7))
    assert result["state"] == "missing_token"
    assert path.parent == context.root / "output" / "interface-probes"
    assert json.loads(path.read_text())["requests"] == 0
    assert not context.settings.database.exists()


def test_token_uses_config_expansion_and_is_hidden_in_settings_repr(tmp_path, monkeypatch):
    monkeypatch.setenv("TRAVELPAYOUTS_TOKEN", "secret-token")
    config = tmp_path / "config.yaml"
    config.write_text('app:\n  database: data/test.sqlite3\n  travelpayouts_token: ${TRAVELPAYOUTS_TOKEN:-}\n')
    context = load_context(config)
    assert context.settings.travelpayouts_token == "secret-token"
    assert "secret-token" not in repr(context.settings)
