"""
Search — semantic retrieval from Qdrant.

Embeds the user query and fetches the top-K most relevant document chunks.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List

from loguru import logger
from qdrant_client import QdrantClient

from language import contains_korean
from ingestion.chunker import _extract_page_numbers
from ingestion.config import settings
from ingestion.embedder import embed_query


# ─────────────────────────────────────────────────────────────────────────────
# Result model
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class SearchResult:
    """A single retrieved chunk with its relevance score and source metadata."""
    text: str
    source: str        # relative file path
    filename: str
    chunk_index: int
    total_chunks: int
    score: float       # cosine similarity (0–1)
    page_number: str | None = None   # "N" or "N-M" for PDFs; None for other file types


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def semantic_search(
    query: str,
    top_k: int | None = None,
    score_threshold: float | None = None,
) -> List[SearchResult]:
    """
    Embed ``query`` and retrieve the most relevant document chunks from Qdrant.

    Parameters
    ----------
    query:           The user's natural-language question.
    top_k:           Number of results to return (defaults to settings.top_k).
    score_threshold: Minimum cosine similarity (defaults to settings.score_threshold).
                     Results below this threshold are discarded.

    Returns a list of SearchResult sorted by descending score.
    """
    top_k = top_k or settings.top_k
    score_threshold = score_threshold if score_threshold is not None else settings.score_threshold

    if not query.strip():
        return []

    # Embed the query using the same model used during indexing
    query_vector = embed_query(query)

    client = QdrantClient(
        host=settings.qdrant_host,
        port=settings.qdrant_port,
        check_compatibility=False,
    )

    # Check collection exists
    existing = [c.name for c in client.get_collections().collections]
    if settings.qdrant_collection not in existing:
        logger.warning(
            f"Collection '{settings.qdrant_collection}' not found. "
            "Run the indexer first."
        )
        return []

    response = client.query_points(
        collection_name=settings.qdrant_collection,
        query=query_vector,
        limit=top_k,
        score_threshold=score_threshold,
        with_payload=True,
    )
    hits = response.points

    results: List[SearchResult] = []
    for hit in hits:
        payload = hit.payload or {}
        # Older collections may still contain Korean excerpts.
        if contains_korean(payload.get("text", "")):
            continue
        results.append(
            SearchResult(
                text=payload.get("text", ""),
                source=payload.get("source", "unknown"),
                filename=payload.get("filename", "unknown"),
                chunk_index=payload.get("chunk_index", 0),
                total_chunks=payload.get("total_chunks", 1),
                score=round(float(hit.score), 4),
                page_number=(
                    payload.get("page_number")
                    # Fallback for data indexed before page_number was added:
                    # extract [Page N] markers directly from the stored text
                    or _extract_page_numbers(payload.get("text", ""))
                ),
            )
        )

    logger.debug(f"Query: '{query[:60]}' → {len(results)} results (top score: {results[0].score if results else 'N/A'})")
    return results


def collection_info() -> dict:
    """Return info about the Qdrant collection (for status endpoint)."""
    try:
        client = QdrantClient(
            host=settings.qdrant_host,
            port=settings.qdrant_port,
            check_compatibility=False,
        )
        info = client.get_collection(settings.qdrant_collection)
        return {
            "points_count": info.points_count,
            "indexed_vectors_count": info.indexed_vectors_count,
            "segments_count": info.segments_count,
            "status": str(info.status),
        }
    except Exception as e:
        return {"error": str(e)}
