"""浏览器管理 API 与中心调度生命周期。"""
import asyncio
import json
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field

from flows.modules.config_loader import Context
from flows.modules.models import Model, Quote, Strategy
from flows.modules.storage import Store
from flows.workflows.results import complete
from logging_config import get_logger


class Node(Model):
    node_id: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")
    channels: list[str] = Field(default=[], max_length=10)


class Result(Model):
    node_id: str
    lease: str
    quotes: list[Quote] = Field(default=[], max_length=100)
    error: str | None = Field(default=None, max_length=500)


def create_app(context: Context):
    settings = context.settings
    if settings.host not in ("127.0.0.1", "localhost", "::1") and not settings.api_token:
        raise ValueError("非本机监听必须配置 API_TOKEN")
    store = Store(settings.database)
    logger = get_logger(__name__)

    async def scheduler():
        while True:
            try:
                store.reap(settings)
                for strategy in store.strategies():
                    store.enqueue(strategy["id"], settings)
            except Exception as exc:
                logger.error("调度失败：%s", type(exc).__name__)
            await asyncio.sleep(settings.scheduler_seconds)

    @asynccontextmanager
    async def lifespan(app):
        job = asyncio.create_task(scheduler())
        yield
        job.cancel()
        try:
            await job
        except asyncio.CancelledError:
            pass

    app = FastAPI(title="FlightRadar", lifespan=lifespan)
    app.state.store = store

    def auth(request: Request):
        if settings.api_token and not secrets.compare_digest(
                request.headers.get("authorization", ""), f"Bearer {settings.api_token}"):
            raise HTTPException(401, "请填写访问令牌")
        # 写 API 只接受 JSON 请求，防止匿名本机模式下跨站表单写入。
        if request.method == "POST" and "application/json" not in request.headers.get("content-type", ""):
            raise HTTPException(415, "请求必须使用 application/json")

    protected = [Depends(auth)]

    @app.get("/health")
    def health():
        return {"status": "ok", "version": "0.1.0"}

    @app.get("/api/strategies", dependencies=protected)
    def strategies():
        return store.strategies()

    @app.post("/api/strategies", dependencies=protected)
    def save(body: Strategy):
        return {"id": store.save_strategy(body)}

    @app.put("/api/strategies/{strategy_id}", dependencies=protected)
    def update(strategy_id: str, body: Strategy):
        if not any(s["id"] == strategy_id for s in store.strategies()):
            raise HTTPException(404, "策略不存在")
        return {"id": store.save_strategy(body, strategy_id)}

    @app.post("/api/strategies/{strategy_id}/run", dependencies=protected)
    def run(strategy_id: str):
        if not settings.serpapi_enabled:
            return {"task_ids": [], "message": "公开接口调研中，自动采集尚未接通"}
        try:
            return {"task_ids": store.enqueue(strategy_id, settings, manual=True)}
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get("/api/status", dependencies=protected)
    def status():
        result = store.snapshot(settings.offline_seconds)
        result["channels"] = [{"name": "serpapi", "capability": "往返日历候选",
                               "enabled": settings.serpapi_enabled,
                               "verification": "已按用户要求停用；历史适配器仅保留源码"}]
        online_nodes = [node for node in result["nodes"] if node["online"]]
        capable = [node for node in online_nodes if "serpapi" in json.loads(node["channels"])]
        if not settings.serpapi_enabled:
            capable = []
            collection = {"state": "research", "message": "SerpApi 已停用。公开接口调研中，自动采集尚未接通"}
        elif capable:
            collection = {"state": "ready", "message": "采集节点已就绪，可查询往返日历候选"}
        elif online_nodes:
            collection = {"state": "missing_key", "message": "采集节点在线，但未配置 SERPAPI_KEY；查询任务将等待"}
        else:
            collection = {"state": "offline", "message": "没有在线采集节点，请启动 Mac mini 采集服务"}
        result["collection"] = collection
        for task in result["tasks"]:
            if task["state"] == "queued":
                task["waiting_reason"] = "等待节点领取" if capable else collection["message"]
        result["budget"] = settings.monthly_request_budget
        result["notification_dry_run"] = settings.notification_dry_run
        return result

    @app.post("/api/nodes/heartbeat", dependencies=protected)
    def heartbeat(body: Node):
        store.heartbeat(body.node_id, body.channels)
        return {"ok": True}

    @app.post("/api/tasks/claim", dependencies=protected)
    def claim(body: Node):
        return {"task": store.claim(body.node_id, settings)}

    @app.post("/api/usage/reserve", dependencies=protected)
    def reserve():
        if not store.reserve_request(settings.monthly_request_budget):
            raise HTTPException(429, "本月请求预算已用尽")
        return {"reserved": True}

    @app.post("/api/tasks/{task_id}/retry", dependencies=protected)
    def retry(task_id: str):
        try:
            return store.retry_task(task_id, settings)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/tasks/{task_id}/result", dependencies=protected)
    def result(task_id: str, body: Result):
        try:
            return complete(store, task_id, body.node_id, body.lease,
                            [q.model_dump(mode="json") for q in body.quotes], body.error, settings)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    static = Path(__file__).parent / "static"
    app.mount("/static", StaticFiles(directory=static), name="static")

    @app.get("/")
    def home():
        return FileResponse(static / "index.html")

    return app
