"""配置加载、环境覆盖及路径解析。"""
import os
import platform
import re
from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field


class Settings(BaseModel):
    host: str = "127.0.0.1"
    port: int = Field(default=8765, ge=1, le=65535)
    database: Path
    log_level: str = "INFO"
    server_url: str = "http://127.0.0.1:8765"
    node_id: str = "mac-worker"
    heartbeat_seconds: int = Field(default=15, ge=1)
    query_delay_seconds: int = Field(default=5, ge=1)
    offline_seconds: int = Field(default=60, ge=2)
    lease_seconds: int = Field(default=180, ge=10)
    task_ttl_seconds: int = Field(default=3600, ge=60)
    verification_max_age_seconds: int = Field(default=1800, ge=60)
    max_attempts: int = Field(default=3, ge=1, le=10)
    scheduler_seconds: int = Field(default=5, ge=1)
    monthly_request_budget: int = Field(default=200, ge=0)
    api_token: str = ""
    serpapi_enabled: bool = False
    serpapi_key: str = ""
    travelpayouts_token: str = Field(default="", repr=False)
    feishu_webhook: str = ""
    notification_dry_run: bool = True


@dataclass(frozen=True)
class Context:
    root: Path
    settings: Settings


def load_context(config_file: str | Path = "config.yaml") -> Context:
    path = Path(config_file).expanduser().resolve()
    load_dotenv(path.parent / "common.env", override=False)
    env = dict(os.environ)
    suffix = {"Windows": "WINDOWS", "Darwin": "MACOS", "Linux": "LINUX"}[platform.system()]
    env.setdefault("CLOUDSTATION_ROOT", env.get(f"CLOUDSTATION_ROOT_{suffix}", ""))

    def expand(match):
        key, default = match.group(1), match.group(2)
        if key in env:
            return env[key]
        if default is not None:
            return default
        raise ValueError(f"缺少环境变量 {key}")

    # YAML 解析之后再展开，防止冒号、引号或反斜杠改变 YAML 结构。
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))["app"]
    values = {key: re.sub(r"\$\{(\w+)(?::-([^}]*))?\}", expand, val) if isinstance(val, str) else val
              for key, val in raw.items()}
    db = Path(values["database"]).expanduser()
    values["database"] = db if db.is_absolute() else path.parent / db
    return Context(path.parent, Settings(**values))
