"""
Shared Ollama HTTP client — serializes all requests behind one lock.

Prevents indexing (embed) and chat (embed + LLM) from hitting Ollama
simultaneously, which can exhaust VRAM on 8 GB GPUs and trigger
llama-server worker leaks.
"""

from __future__ import annotations

import threading
from typing import Any, Iterator

import httpx
from loguru import logger

from ingestion.config import settings

_lock = threading.Lock()
_client: httpx.Client | None = None


def _get_client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(
            base_url=settings.ollama_base_url,
            timeout=httpx.Timeout(180.0, connect=10.0),
        )
    return _client


def reset_ollama_client() -> None:
    """Close and discard the shared client (call after connection resets)."""
    global _client
    with _lock:
        if _client is not None:
            _client.close()
            _client = None


def post_json(path: str, payload: dict, *, timeout: float = 120.0) -> dict[str, Any]:
    """POST JSON to an Ollama API path; returns parsed response body."""
    with _lock:
        response = _get_client().post(path, json=payload, timeout=timeout)
        response.raise_for_status()
        return response.json()


def stream_post(path: str, payload: dict, *, timeout: float = 180.0) -> Iterator[str]:
    """Stream newline-delimited JSON responses from an Ollama API path."""
    with _lock:
        with _get_client().stream("POST", path, json=payload, timeout=timeout) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if line:
                    yield line


def unload_model(model: str) -> None:
    """Unload a model from VRAM (keep_alive=0). Frees memory before indexing."""
    try:
        post_json(
            "/api/generate",
            {"model": model, "prompt": "", "keep_alive": 0},
            timeout=30.0,
        )
        logger.info("Unloaded Ollama model: {}", model)
    except Exception as e:
        logger.warning("Could not unload model {}: {}", model, e)


def check_ollama_health(*, timeout: float = 5.0) -> tuple[bool, str]:
    """
    Ping Ollama /api/tags. Returns (ok, message).
    Safe to call before indexing or at backend startup.
    """
    try:
        with _lock:
            response = _get_client().get("/api/tags", timeout=timeout)
            response.raise_for_status()
            data = response.json()
            models = data.get("models") or []
            names = [m.get("name", "?") for m in models[:5]]
            suffix = f" (+{len(models) - 5} more)" if len(models) > 5 else ""
            return True, f"Ollama OK — {len(models)} model(s): {', '.join(names)}{suffix}"
    except httpx.ConnectError:
        return False, (
            f"Cannot connect to Ollama at {settings.ollama_base_url}. "
            "Run: ollama serve"
        )
    except httpx.TimeoutException:
        return False, (
            f"Ollama at {settings.ollama_base_url} did not respond within {timeout}s. "
            "It may be hung — restart with: taskkill /F /IM ollama.exe /IM llama-server.exe && ollama serve"
        )
    except Exception as e:
        return False, f"Ollama health check failed: {e}"
