"""
Embedder — converts text chunks into vector embeddings via Ollama.

Uses the nomic-embed-text model (768-dim, fast on GPU).
Batches requests to avoid GPU memory spikes.
"""

from __future__ import annotations

import time
from typing import List

import httpx
from loguru import logger

from ingestion.config import settings
from ingestion.chunker import TextChunk
from ingestion.logging_setup import get_logger
from ingestion.ollama_client import post_json, reset_ollama_client

log = get_logger("indexing")

_CONNECTION_ERRORS = (
    httpx.ConnectError,
    httpx.RemoteProtocolError,
    httpx.ReadError,
    httpx.WriteError,
    ConnectionError,
    ConnectionResetError,
    OSError,
)


def _is_connection_error(exc: BaseException) -> bool:
    if isinstance(exc, _CONNECTION_ERRORS):
        return True
    if isinstance(exc, OSError) and getattr(exc, "winerror", None) == 10054:
        return True
    cause = exc.__cause__
    return isinstance(cause, _CONNECTION_ERRORS) or (
        isinstance(cause, OSError) and getattr(cause, "winerror", None) == 10054
    )


# ─────────────────────────────────────────────────────────────────────────────
# Low-level Ollama embedding call
# ─────────────────────────────────────────────────────────────────────────────

def _embed_texts(texts: List[str], retries: int = 3) -> List[List[float]]:
    """
    Call Ollama's /api/embed endpoint for a list of texts.
    Returns a list of float vectors (one per text).
    """
    payload = {
        "model": settings.embed_model,
        "input": texts,
        "keep_alive": "10m",
    }

    max_attempts = retries
    attempt = 0
    while attempt < max_attempts:
        attempt += 1
        try:
            data = post_json("/api/embed", payload, timeout=120.0)
            embeddings = data.get("embeddings") or data.get("embedding")
            if embeddings is None:
                raise ValueError(f"Unexpected Ollama response: {data}")
            if not embeddings:
                raise ValueError("Ollama returned empty embeddings list")
            if isinstance(embeddings[0], float):
                embeddings = [embeddings]
            if len(embeddings) != len(texts):
                raise ValueError(
                    f"Ollama returned {len(embeddings)} embeddings for {len(texts)} inputs"
                )
            return embeddings
        except _CONNECTION_ERRORS as e:
            log.error(
                "Ollama connection error (attempt {}/{}): {}: {}",
                attempt,
                max_attempts,
                type(e).__name__,
                e,
            )
            reset_ollama_client()
            max_attempts = min(max_attempts, 2)
        except httpx.HTTPStatusError as e:
            logger.error("HTTP error from Ollama (attempt {}): {}", attempt, e)
        except Exception as e:
            if _is_connection_error(e):
                log.error(
                    "Ollama connection error (attempt {}/{}): {}: {}",
                    attempt,
                    max_attempts,
                    type(e).__name__,
                    e,
                )
                reset_ollama_client()
                max_attempts = min(max_attempts, 2)
            else:
                logger.error(
                    "Embedding error (attempt {}): {}: {}",
                    attempt,
                    type(e).__name__,
                    e,
                )

        if attempt < max_attempts:
            wait = 4 * (2 ** (attempt - 1))
            log.info("Retrying embedding in {}s …", wait)
            time.sleep(wait)

    raise RuntimeError(f"Embedding failed after {max_attempts} attempts.")


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def embed_chunks(
    chunks: List[TextChunk],
    *,
    source_name: str | None = None,
) -> List[List[float]]:
    """
    Embed a list of TextChunk objects in batches.

    Returns a parallel list of embedding vectors.
    Each vector has ``settings.embed_dim`` dimensions.
    """
    if not chunks:
        return []

    texts = [c.text for c in chunks]
    batch_size = settings.embed_batch_size
    all_vectors: List[List[float]] = []

    total_batches = (len(texts) + batch_size - 1) // batch_size
    label = source_name or "chunks"
    log.info(
        "Embedding {} | {} chunks in {} batch(es) (batch_size={})",
        label,
        len(texts),
        total_batches,
        batch_size,
    )

    for batch_num in range(total_batches):
        start = batch_num * batch_size
        end = min(start + batch_size, len(texts))
        batch = texts[start:end]
        t0 = time.perf_counter()

        vectors = _embed_texts(batch)
        elapsed = time.perf_counter() - t0

        if len(vectors) != len(batch):
            raise RuntimeError(
                f"Embedding batch size mismatch: expected {len(batch)}, got {len(vectors)}"
            )
        log.debug(
            "Embedded batch {}/{} for {} | {} chunks in {:.2f}s",
            batch_num + 1,
            total_batches,
            label,
            len(batch),
            elapsed,
        )
        all_vectors.extend(vectors)

    return all_vectors


def embed_query(query: str) -> List[float]:
    """Embed a single query string. Used at search time."""
    vectors = _embed_texts([query])
    return vectors[0]
