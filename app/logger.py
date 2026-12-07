from __future__ import annotations

import logging
import sys
import threading
from collections import deque
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_DIR = BASE_DIR / "logs"
LOG_FILE = LOG_DIR / "douyin-fire.log"


class RingBufferHandler(logging.Handler):
    """Thread-safe in-memory ring buffer for recent log entries."""

    def __init__(self, maxlen: int = 500) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self._records: deque[dict[str, Any]] = deque(maxlen=maxlen)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
        except Exception:
            msg = record.getMessage()
        entry = {
            "timestamp": datetime.fromtimestamp(record.created).strftime("%Y-%m-%d %H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "formatted": msg,
        }
        with self._lock:
            self._records.append(entry)

    def recent(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._records)
        if limit <= 0:
            return items
        return items[-limit:]


_ring_handler: RingBufferHandler | None = None
_configured = False
_setup_lock = threading.Lock()


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    global _ring_handler, _configured
    with _setup_lock:
        logger = logging.getLogger("douyin_fire")
        if _configured:
            return logger

        LOG_DIR.mkdir(parents=True, exist_ok=True)
        logger.setLevel(level)
        logger.propagate = False

        formatter = logging.Formatter(
            fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

        file_handler = RotatingFileHandler(
            LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)

        _ring_handler = RingBufferHandler(maxlen=500)
        _ring_handler.setFormatter(formatter)

        logger.addHandler(file_handler)
        if sys.stderr is not None:
            console_handler = logging.StreamHandler()
            console_handler.setFormatter(formatter)
            logger.addHandler(console_handler)
        logger.addHandler(_ring_handler)
        _configured = True
        return logger


def get_logger(name: str = "douyin_fire") -> logging.Logger:
    setup_logging()
    return logging.getLogger(name)


def get_recent_logs(limit: int = 200) -> list[dict[str, Any]]:
    setup_logging()
    if _ring_handler is None:
        return []
    return _ring_handler.recent(limit=limit)
