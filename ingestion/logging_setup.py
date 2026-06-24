"""
Central logging configuration for the RAG pipeline.

Writes to console plus rotating log files under logs/:
  - rag.log       — all messages
  - errors.log    — ERROR and above only
  - indexing.log  — indexing pipeline only
  - api.log       — HTTP API requests (chat, reindex, etc.)

Call setup_logging() once at process startup (backend or CLI indexer).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

from loguru import logger

from ingestion.config import settings

_initialized = False

# Plain format for log files (no ANSI codes)
_FILE_FORMAT = (
    "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {extra[component]: <10} | "
    "{name}:{function}:{line} | {message}"
)

_CONSOLE_FORMAT = (
    "<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | "
    "<cyan>{extra[component]: <10}</cyan> | <level>{message}</level>"
)


def _component_filter(component: str):
    def _filter(record) -> bool:
        return record["extra"].get("component") == component

    return _filter


def setup_logging(
    log_dir: Optional[Path] = None,
    level: Optional[str] = None,
    *,
    enable_console: bool = True,
) -> Path:
    """
    Configure loguru sinks. Safe to call multiple times — only runs once.

    Returns the resolved log directory path.
    """
    global _initialized
    if _initialized:
        return Path(log_dir or settings.log_dir)

    log_dir = Path(log_dir or settings.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)

    log_level = (level or settings.log_level).upper()
    rotation = settings.log_rotation
    retention = settings.log_retention

    logger.remove()
    logger.configure(extra={"component": "app"})

    if enable_console:
        logger.add(
            sys.stderr,
            level=log_level,
            format=_CONSOLE_FORMAT,
            colorize=True,
            enqueue=True,
        )

    logger.add(
        log_dir / "rag.log",
        level=log_level,
        format=_FILE_FORMAT,
        rotation=rotation,
        retention=retention,
        encoding="utf-8",
        enqueue=True,
    )

    logger.add(
        log_dir / "errors.log",
        level="ERROR",
        format=_FILE_FORMAT,
        rotation=rotation,
        retention=retention,
        encoding="utf-8",
        enqueue=True,
    )

    logger.add(
        log_dir / "indexing.log",
        level=log_level,
        format=_FILE_FORMAT,
        filter=_component_filter("indexing"),
        rotation=rotation,
        retention=retention,
        encoding="utf-8",
        enqueue=True,
    )

    logger.add(
        log_dir / "api.log",
        level=log_level,
        format=_FILE_FORMAT,
        filter=_component_filter("api"),
        rotation=rotation,
        retention=retention,
        encoding="utf-8",
        enqueue=True,
    )

    _initialized = True
    logger.bind(component="app").info(
        "Logging initialized | dir={} | level={} | rotation={} | retention={}",
        log_dir.resolve(),
        log_level,
        rotation,
        retention,
    )
    return log_dir


def get_logger(component: str = "app"):
    """Return a logger bound to a component (routes to component-specific files)."""
    return logger.bind(component=component)
