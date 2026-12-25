"""隔离执行接口核实并保存诊断，不连接中心数据库、任务或通知。"""
import json
from datetime import date, datetime, timezone

import httpx

from flows.modules.config_loader import Context
from flows.modules.interface_probe import probe_roundtrip, roundtrip_params
from flows.modules.travelpayouts_probe import cache_params, probe_cache
from logging_config import get_logger


def run_probe(context: Context, origin: str, destination: str, departure: date, returning: date):
    params = roundtrip_params(origin, destination, departure, returning)
    if departure <= date.today():
        raise ValueError("接口验证出发日期必须晚于今天")
    # 不加载浏览器 cookie，不跟随登录跳转，不重试或构造签名。
    with httpx.Client(timeout=20, follow_redirects=False,
                      headers={"Accept": "application/json"}) as client:
        report = probe_roundtrip(client, params)
    return _save_report(context, report)


def run_cache_probe(context: Context, origin: str, destination: str, departure: date, returning: date):
    params = cache_params(origin, destination, departure, returning)
    if departure <= date.today():
        raise ValueError("接口验证出发日期必须晚于今天")
    with httpx.Client(timeout=20, follow_redirects=False,
                      headers={"Accept": "application/json"}) as client:
        report = probe_cache(client, params, context.settings.travelpayouts_token)
    return _save_report(context, report)


def _save_report(context: Context, report: dict):
    now = datetime.now(timezone.utc)
    report["checked_at"] = now.isoformat()
    folder = context.root / "output" / "interface-probes"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{report['provider']}-{now.strftime('%Y%m%dT%H%M%S%fZ')}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    get_logger(__name__).info("%s HTTP 验证：%s；报告：%s", report["provider"], report["state"], path)
    return report, path
