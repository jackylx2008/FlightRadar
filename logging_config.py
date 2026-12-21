"""统一控制台与轮转文件日志，不记录外部请求 URL 和凭据。"""
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def setup_logger(entry: str, root: Path, log_level: str = "INFO") -> None:
    folder = root / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / f"{entry}.log", maxBytes=10 * 1024 * 1024,
                                  backupCount=5, encoding="utf-8")
    logging.basicConfig(level=log_level, handlers=[logging.StreamHandler(), handler],
                        format="%(asctime)s %(levelname)s %(name)s %(message)s", force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
