"""验证真实入口的隔离与正常退出，避免只覆盖内存内 API。"""
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

import pytest


@pytest.mark.skipif(os.name == "nt", reason="SIGINT 退出行为需在 POSIX 上验证")
def test_standalone_sigint_is_clean_and_database_isolated(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    config = tmp_path / "config.yaml"
    config.write_text(f"app:\n  port: {port}\n  database: production.sqlite3\n"
                      "  server_url: http://unreachable.invalid\n", encoding="utf-8")
    root = Path(__file__).resolve().parents[1]
    process = subprocess.Popen([sys.executable, "-m", "flows.standalone", "--config-file", str(config)],
                               cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    output = ""
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                with urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as response:
                    assert response.status == 200
                break
            except URLError:
                if time.monotonic() > deadline or process.poll() is not None:
                    raise AssertionError("开发入口未能启动") from None
                time.sleep(0.05)
        assert (tmp_path / "data" / "standalone.sqlite3").exists()
        assert not (tmp_path / "production.sqlite3").exists()
        process.send_signal(signal.SIGINT)
        output, _ = process.communicate(timeout=10)
        assert process.returncode == 0, output
        assert "Traceback" not in output
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=5)
