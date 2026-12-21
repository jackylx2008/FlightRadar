"""采集节点入口。

用途：经 HTTP 连接中心，发送心跳、领取日历任务并回传候选，不直接访问数据库。
配置：config.yaml 与 common.env；SERVER_URL、API_TOKEN 与中心一致，SERPAPI_KEY 在采集机配置。
参数：--config-file 可指定配置文件，默认 config.yaml；无必填参数。
示例：python -m flows.worker
输出：仅写 logs/worker.log，中心不可达时退避重连。
"""
import asyncio

from flows.modules.entry import context_for
from flows.workflows.worker import run_worker

if __name__ == "__main__":
    try:
        asyncio.run(run_worker(context_for("worker", __doc__)))
    except KeyboardInterrupt:
        pass
