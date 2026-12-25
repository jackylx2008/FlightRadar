"""已知同程 RT 日历的单次 HTTP 探针，不产生报价或自动重试。"""
import re
from datetime import date

import httpx

from flows.modules.diagnostics import classify_failure

TONGCHENG_CALENDAR_URL = "https://www.ly.com/miflightapi/ts/calendar"


def roundtrip_params(origin: str, destination: str, departure: date, returning: date) -> dict:
    """参数沿用归档参考项目；城市参数不代表已筛选具体机场。"""
    if not all(re.fullmatch(r"[A-Z]{3}", code) for code in (origin, destination)):
        raise ValueError("城市代码必须为三位大写字母")
    if origin == destination or returning <= departure:
        raise ValueError("需不同城市，且回程晚于出发日期")
    return {"D": origin, "A": destination, "DD": departure.isoformat(),
            "AD": returning.isoformat(), "TT": "RT", "ST": "1"}


def probe_roundtrip(client: httpx.Client, params: dict) -> dict:
    """仅保留公开诊断；HTTP 200 或空数据均不能确认为有效报价/无票。"""
    result = {"provider": "tongcheng", "endpoint": TONGCHENG_CALENDAR_URL,
              "method": "GET", "query": params, "scope": "city_calendar",
              "verified": False, "requests": 1}
    try:
        response = client.get(TONGCHENG_CALENDAR_URL, params=params)
        result["http_status"] = response.status_code
        if response.status_code in (401, 403, 432, 444):
            return result | {"state": "access_restricted"}
        if 300 <= response.status_code < 400:
            return result | {"state": "redirect_not_followed"}
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPError as exc:
        return result | {"state": classify_failure(exc)}
    except ValueError:
        return result | {"state": "invalid_response"}
    if not isinstance(payload, dict):
        return result | {"state": "invalid_response"}
    if str(payload.get("code")) in ("401", "403", "432", "444"):
        return result | {"state": "access_restricted"}
    if payload.get("success") is False or payload.get("result") is False:
        return result | {"state": "provider_error"}
    data = payload.get("data")
    rows = data.get("RD") if isinstance(data, dict) else None
    return result | {"state": "response_unverified",
                     "calendar_rows": len(rows) if isinstance(rows, list) else None}
