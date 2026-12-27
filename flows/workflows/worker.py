"""采集节点：独立心跳、领取任务、预算预留和幂等回传。"""
import asyncio

import httpx

from flows.modules.channels import calendar_queries
from flows.modules.diagnostics import ChannelError, classify_failure
from logging_config import get_logger


async def run_worker(context):
    settings = context.settings
    logger = get_logger(__name__)
    headers = {"Authorization": f"Bearer {settings.api_token}"} if settings.api_token else {}
    node = {"node_id": settings.node_id, "channels": list(calendar_queries)}
    async with httpx.AsyncClient(base_url=settings.server_url, headers=headers, timeout=20) as server:
        async with httpx.AsyncClient(timeout=90) as external:
            async def heartbeat():
                while True:
                    try:
                        response = await server.post("/api/nodes/heartbeat", json=node)
                        response.raise_for_status()
                    except httpx.HTTPError:
                        logger.warning("中心心跳失败，将重连")
                    await asyncio.sleep(settings.heartbeat_seconds)

            pulse = asyncio.create_task(heartbeat())
            pending = None
            backoff = 1
            try:
                while True:
                    try:
                        if not calendar_queries:
                            await asyncio.sleep(settings.heartbeat_seconds)
                            continue
                        if pending:
                            task_id, result = pending
                            response = await server.post(f"/api/tasks/{task_id}/result", json=result)
                            if response.status_code == 409:
                                logger.warning("回传租约已失效，任务交由中心重新调度")
                            else:
                                response.raise_for_status()
                            pending = None
                            await asyncio.sleep(settings.query_delay_seconds)
                        response = await server.post("/api/tasks/claim", json=node)
                        response.raise_for_status()
                        task = response.json()["task"]
                        if task:
                            result = {"node_id": settings.node_id, "lease": task["lease"], "quotes": []}
                            try:
                                reserve = await server.post("/api/usage/reserve", json={})
                                if reserve.status_code == 429:
                                    raise ChannelError("budget_exhausted")
                                reserve.raise_for_status()
                                payload = task["payload"]
                                quotes = await calendar_queries[payload["channel"]](external, payload)
                                result["quotes"] = [q.model_dump(mode="json") for q in quotes]
                            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                                # 不存储外部异常正文，避免 URL 中的 API Key 泄露。
                                logger.warning("查询失败：%s", type(exc).__name__)
                                result["error"] = classify_failure(exc)
                            pending = (task["id"], result)
                        else:
                            await asyncio.sleep(settings.heartbeat_seconds)
                        backoff = 1
                    except httpx.HTTPError:
                        logger.warning("中心连接失败，%s 秒后重连", backoff)
                        await asyncio.sleep(backoff)
                        backoff = min(backoff * 2, 60)
            finally:
                pulse.cancel()
                try:
                    await pulse
                except asyncio.CancelledError:
                    pass
