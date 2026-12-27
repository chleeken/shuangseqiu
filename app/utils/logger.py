# app/utils/logger.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from queue import Queue
from typing import Callable

from config import LOG_DIR


class LogBus:
    """线程安全日志总线：后台线程 -> 队列 -> 主线程刷新。"""

    def __init__(self, queue: Queue | None = None):
        self.queue = queue or Queue()
        self._file_logger = self._build_file_logger()

    def _build_file_logger(self) -> logging.Logger:
        logger = logging.getLogger("ssq_tool")
        logger.setLevel(logging.INFO)
        logger.handlers.clear()
        log_file = LOG_DIR / f"ssq_{datetime.now():%Y%m%d}.log"
        handler = logging.FileHandler(log_file, encoding="utf-8")
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        )
        logger.addHandler(handler)
        return logger

    def _emit(self, level: str, msg: str) -> None:
        self.queue.put(("log", level, msg, datetime.now().strftime("%H:%M:%S")))
        getattr(self._file_logger, level.lower(), self._file_logger.info)(msg)

    def info(self, msg: str) -> None:
        self._emit("INFO", msg)

    def warning(self, msg: str) -> None:
        self._emit("WARNING", msg)

    def error(self, msg: str) -> None:
        self._emit("ERROR", msg)
