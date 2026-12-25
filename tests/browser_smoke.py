"""隔离的真实浏览器冒烟验证；需安装 browser extra 和 Chromium。

运行：python tests/browser_smoke.py（先安装项目为 editable）。
创建临时数据库及本机临时端口，不连接渠道或通知服务。
"""
import os
import socket
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

from flows.modules.config_loader import Context, Settings
from flows.web.app import create_app


def main():
    with tempfile.TemporaryDirectory() as folder, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        context = Context(Path(folder), Settings(database=Path(folder) / "browser.sqlite3", serpapi_enabled=True))
        server = uvicorn.Server(uvicorn.Config(create_app(context), log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                if time.monotonic() > deadline:
                    raise TimeoutError("测试 HTTP 服务未就绪")
                time.sleep(0.05)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel=os.environ.get("BROWSER_CHANNEL") or None)
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{port}")
                expect(page.locator("#strategy-count")).to_have_text("0")
                page.locator('[name="name"]').fill('测试航线 <script>alert(1)</script>')
                page.get_by_role("button", name="保存策略", exact=True).click()
                expect(page.locator("#strategy-count")).to_have_text("1")
                expect(page.locator("#strategies")).to_contain_text('<script>alert(1)</script>')
                assert page.locator("#strategies script").count() == 0
                page.get_by_role("button", name="编辑", exact=True).click()
                page.locator('[name="target_price"]').fill("2300")
                page.get_by_role("button", name="保存策略", exact=True).click()
                page.get_by_role("button", name="暂停", exact=True).click()
                expect(page.locator("#strategies .pill")).to_have_text("已暂停")
                page.get_by_role("button", name="恢复", exact=True).click()
                expect(page.locator("#strategies .pill")).to_have_text("监控中")
                page.get_by_role("button", name="立即查询", exact=True).click()
                expect(page.locator("#tasks")).to_contain_text("等待可用节点")
                page.reload()
                expect(page.locator("#strategy-count")).to_have_text("1")
                context.settings.serpapi_enabled = False
                page.reload()
                expect(page.locator("#collection-info")).to_contain_text("公开接口调研中")
                page.get_by_role("button", name="立即查询", exact=True).click()
                expect(page.locator("#message")).to_contain_text("自动采集尚未接通")
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                assert not errors, errors
                browser.close()
                print("Chromium: 策略保存、编辑、暂停、恢复、查询、持久化、文本转义和移动端检查通过")
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            if thread.is_alive():
                raise TimeoutError("测试 HTTP 服务未退出")


if __name__ == "__main__":
    main()
