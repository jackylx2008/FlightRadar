from datetime import date

import httpx
import pytest

from flows.modules.interface_probe import probe_roundtrip, roundtrip_params


def params():
    return roundtrip_params("BJS", "TYO", date(2027, 2, 1), date(2027, 2, 8))


@pytest.mark.parametrize("status,body,state", [
    (444, "非法链接", "access_restricted"),
    (403, "private-cookie", "access_restricted"),
    (429, "private-cookie", "provider_rate_limit"),
    (302, "private-cookie", "redirect_not_followed"),
    (200, '<html>login</html>', "invalid_response"),
    (200, '[]', "invalid_response"),
    (200, '{"code":444}', "access_restricted"),
    (200, '{"success":false}', "provider_error"),
    (200, '{}', "response_unverified"),
    (200, '{"data":{"RD":[]}}', "response_unverified"),
    (200, '{"data":{"RD":[{"TP":1999}]}}', "response_unverified"),
])
def test_probe_never_promotes_responses_to_verified_prices(status, body, state):
    calls = []

    def respond(request):
        calls.append(request)
        assert request.url.params["TT"] == "RT"
        assert request.url.params["AD"] == "2027-02-08"
        assert "cookie" not in request.headers
        return httpx.Response(status, text=body)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = probe_roundtrip(client, params())
    assert len(calls) == 1
    assert result["state"] == state
    assert result["verified"] is False
    assert "price" not in result
    assert "private-cookie" not in str(result)


def test_probe_timeout_does_not_expose_exception_or_retry():
    def respond(request):
        raise httpx.ReadTimeout("secret-url-or-token")

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = probe_roundtrip(client, params())
    assert result["state"] == "query_timeout"
    assert "secret" not in str(result)


def test_probe_rejects_one_way_and_invalid_codes():
    with pytest.raises(ValueError):
        roundtrip_params("BJS", "TYO", date(2027, 2, 8), date(2027, 2, 1))
    with pytest.raises(ValueError):
        roundtrip_params("BJS?", "TYO", date(2027, 2, 1), date(2027, 2, 8))
