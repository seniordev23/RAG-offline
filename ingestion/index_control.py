"""
Cooperative controls for long-running indexing jobs (cancel, progress).
"""

from __future__ import annotations

import threading

_cancel_event = threading.Event()
_lock = threading.Lock()
_progress: dict = {
    "total": 0,
    "processed": 0,
    "current_file": None,
}


def clear_cancel() -> None:
    _cancel_event.clear()


def request_cancel() -> None:
    _cancel_event.set()


def is_cancelled() -> bool:
    return _cancel_event.is_set()


def reset_progress() -> None:
    with _lock:
        _progress["total"] = 0
        _progress["processed"] = 0
        _progress["current_file"] = None


def set_progress(total: int, processed: int, current_file: str | None = None) -> None:
    with _lock:
        _progress["total"] = total
        _progress["processed"] = processed
        _progress["current_file"] = current_file


def get_progress() -> dict:
    with _lock:
        return dict(_progress)
