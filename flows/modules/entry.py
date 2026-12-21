"""入口共享配置和服务生命周期。"""
import argparse
import asyncio

import uvicorn

from flows.modules.config_loader import load_context
from flows.web.app import create_app
from flows.workflows.worker import run_worker
from logging_config import setup_logger


def context_for(entry, description):
    parser = argparse.ArgumentParser(description=description, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config-file", default="config.yaml", help="配置文件路径")
    args = parser.parse_args()
    context = load_context(args.config_file)
    setup_logger(entry, context.root, context.settings.log_level)
    return context


def server_config(context):
    return uvicorn.Config(create_app(context), host=context.settings.host, port=context.settings.port,
                          log_config=None, access_log=False)


async def standalone(context):
    # 固定独立库和本机地址，避免误连正式数据库或正式中心。
    context.settings.database = context.root / "data" / "standalone.sqlite3"
    context.settings.host = "127.0.0.1"
    context.settings.server_url = f"http://127.0.0.1:{context.settings.port}"
    context.settings.notification_dry_run = True
    server = uvicorn.Server(server_config(context))
    service = asyncio.create_task(server.serve())
    worker = None
    try:
        while not server.started:
            if service.done():
                await service
                return
            await asyncio.sleep(0.05)
        worker = asyncio.create_task(run_worker(context))
        await service
    finally:
        server.should_exit = True
        if worker:
            worker.cancel()
            try:
                await worker
            except asyncio.CancelledError:
                pass
        if not service.done():
            await service
