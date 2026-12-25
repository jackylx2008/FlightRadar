"""参考项目既有 Aviasales 往返缓存接口的独立 HTTP 诊断。"""
from datetime import date, datetime

import httpx

from flows.modules.diagnostics import classify_failure
from flows.modules.interface_probe import roundtrip_params

PRICES_URL = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates"


def cache_params(origin: str, destination: str, departure: date, returning: date) -> dict:
    roundtrip_params(origin, destination, departure, returning)
    return {"origin": origin, "destination": destination, "departure_at": departure.isoformat(),
            "return_at": returning.isoformat(), "one_way": "false", "currency": "cny",
            "unique": "false", "sorting": "price", "direct": "false", "limit": 5, "page": 1}


def _matches(row, params):
    if not isinstance(row, dict):
        return False
    if row.get("origin") != params["origin"] or row.get("destination") != params["destination"]:
        return False
    try:
        departure = datetime.fromisoformat(row["departure_at"]).date().isoformat()
        returning = datetime.fromisoformat(row["return_at"]).date().isoformat()
    except (KeyError, TypeError, ValueError):
        return False
    return departure == params["departure_at"] and returning == params["return_at"]


def probe_cache(client: httpx.Client, params: dict, token: str) -> dict:
    """仅输出响应及匹配数量，不保存供应商原文、密钥、票价或预订链接。"""
    result = {"provider": "travelpayouts", "endpoint": PRICES_URL, "method": "GET",
              "query": params, "scope": "city_roundtrip_cache", "verified": False, "requests": 0}
    token = token.strip()
    if not token:
        return result | {"state": "missing_token"}
    if any(character.isspace() for character in token) or not token.isascii():
        return result | {"state": "invalid_token_format"}
    result["requests"] = 1
    try:
        # 官方支持请求头认证；令牌不进入 URL 和报告。
        response = client.get(PRICES_URL, params=params, headers={"X-Access-Token": token})
        result["http_status"] = response.status_code
        if 300 <= response.status_code < 400:
            return result | {"state": "redirect_not_followed"}
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPError as exc:
        return result | {"state": classify_failure(exc)}
    except ValueError:
        return result | {"state": "invalid_response"}
    if not isinstance(payload, dict) or payload.get("success") is not True:
        return result | {"state": "provider_error"}
    rows = payload.get("data")
    if not isinstance(rows, list):
        return result | {"state": "invalid_response"}
    matches = sum(_matches(row, params) for row in rows)
    return result | {"state": "cache_response" if rows else "cache_empty",
                     "returned_rows": len(rows), "matching_roundtrips": matches}
