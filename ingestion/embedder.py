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


# ─────────────────────────────────────────────────────────────────────────────
# Low-level Ollama embedding call
# ─────────────────────────────────────────────────────────────────────────────

def _embed_texts(texts: List[str], retries: int = 3) -> List[List[float]]:
    """
    Call Ollama's /api/embed endpoint for a list of texts.
    Returns a list of float vectors (one per text).
    """
    url = f"{settings.ollama_base_url}/api/embed"
    payload = {
        "model": settings.embed_model,
        "input": texts,
    }

    for attempt in range(1, retries + 1):
        try:
            with httpx.Client(timeout=120.0) as client:
                response = client.post(url, json=payload)
                response.raise_for_status()
                data = response.json()
                # Ollama returns {"embeddings": [[...], [...]]}
                embeddings = data.get("embeddings") or data.get("embedding")
                if embeddings is None:
                    raise ValueError(f"Unexpected Ollama response: {data}")
                # Single-text requests may return a flat list
                if isinstance(embeddings[0], float):
                    embeddings = [embeddings]
                return embeddings
        except httpx.HTTPStatusError as e:
            logger.error(f"HTTP error from Ollama (attempt {attempt}): {e}")
        except httpx.ConnectError:
            logger.error(
                f"Cannot connect to Ollama at {settings.ollama_base_url}. "
                "Is Ollama running?  Run: ollama serve"
            )
        except Exception as e:
            logger.error(f"Embedding error (attempt {attempt}): {e}")

        if attempt < retries:
            wait = 2 ** attempt
            logger.info(f"Retrying in {wait}s …")
            time.sleep(wait)

    raise RuntimeError(f"Embedding failed after {retries} attempts.")


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def embed_chunks(chunks: List[TextChunk]) -> List[List[float]]:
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
    logger.debug(
        f"Embedding {len(texts)} chunks in {total_batches} batch(es) "
        f"(batch_size={batch_size})"
    )

    for batch_num in range(total_batches):
        start = batch_num * batch_size
        end = min(start + batch_size, len(texts))
        batch = texts[start:end]

        vectors = _embed_texts(batch)
        all_vectors.extend(vectors)

    return all_vectors


def embed_query(query: str) -> List[float]:
    """Embed a single query string. Used at search time."""
    vectors = _embed_texts([query])
    return vectors[0]
