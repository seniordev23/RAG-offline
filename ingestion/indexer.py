"""
Indexer — orchestrates the full ingestion pipeline:

    Parse → Chunk → Embed → Upsert into Qdrant

Supports both full indexing and incremental (new/changed files only).
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import List, Optional

from loguru import logger
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    PointStruct,
    ScalarQuantization,
    ScalarQuantizationConfig,
    ScalarType,
    VectorParams,
)
from tqdm import tqdm

from ingestion.chunker import TextChunk, chunk_text
from ingestion.config import settings
from ingestion.embedder import embed_chunks
from ingestion.file_tracker import (
    compute_md5,
    get_stats,
    list_new_or_changed_files,
    mark_error,
    mark_indexed,
)
from ingestion.parser import parse_file
from ingestion.index_control import (
    clear_cancel,
    get_progress,
    is_cancelled,
    reset_progress,
    set_progress,
)


# ─────────────────────────────────────────────────────────────────────────────
# Qdrant helpers
# ─────────────────────────────────────────────────────────────────────────────

def get_qdrant_client() -> QdrantClient:
    return QdrantClient(
        host=settings.qdrant_host,
        port=settings.qdrant_port,
        check_compatibility=False,
    )


def ensure_collection(client: QdrantClient) -> None:
    """Create the Qdrant collection if it doesn't already exist."""
    existing = [c.name for c in client.get_collections().collections]
    if settings.qdrant_collection in existing:
        logger.info(f"Collection '{settings.qdrant_collection}' already exists.")
        return

    quantization_config = None
    if settings.qdrant_quantization:
        quantization_config = ScalarQuantization(
            scalar=ScalarQuantizationConfig(
                type=ScalarType.INT8,
                quantile=0.99,
                always_ram=False,  # keep quantized vectors on disk → saves RAM
            )
        )

    client.create_collection(
        collection_name=settings.qdrant_collection,
        vectors_config=VectorParams(
            size=settings.embed_dim,
            distance=Distance.COSINE,
        ),
        quantization_config=quantization_config,
    )
    logger.success(
        f"Created Qdrant collection '{settings.qdrant_collection}' "
        f"(dim={settings.embed_dim}, quantized={settings.qdrant_quantization})"
    )


# ─────────────────────────────────────────────────────────────────────────────
# Per-file ingestion
# ─────────────────────────────────────────────────────────────────────────────

def _ingest_file(
    file_path: Path,
    docs_root: Path,
    client: QdrantClient,
) -> int:
    """
    Parse, chunk, embed, and upsert one file.

    Returns the number of chunks upserted, or -1 on failure.
    """
    rel_path = str(file_path.relative_to(docs_root))
    size = file_path.stat().st_size
    md5 = compute_md5(file_path)

    # ── Parse ────────────────────────────────────────────────────────────────
    text = parse_file(file_path)
    if text is None:
        suffix = file_path.suffix.lower()
        if suffix == ".pdf":
            msg = "parse_failed: no extractable text (empty or scanned PDF?)"
        else:
            msg = "parse_failed: no extractable text"
        mark_error(rel_path, md5, size, msg)
        return -1

    # ── Chunk ────────────────────────────────────────────────────────────────
    chunks: List[TextChunk] = chunk_text(
        text,
        source_path=file_path,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )
    if not chunks:
        mark_error(rel_path, md5, size, "no_chunks: text parsed but chunker produced nothing")
        return -1

    # ── Embed ────────────────────────────────────────────────────────────────
    try:
        vectors = embed_chunks(chunks)
    except RuntimeError as e:
        mark_error(rel_path, md5, size, str(e))
        return -1

    if len(vectors) != len(chunks):
        mark_error(rel_path, md5, size, "vector_chunk_mismatch")
        return -1

    # ── Build Qdrant points ───────────────────────────────────────────────────
    points: List[PointStruct] = []
    for chunk, vector in zip(chunks, vectors):
        payload = {
            "text": chunk.text,
            "source": rel_path,
            "filename": file_path.name,
            "chunk_index": chunk.chunk_index,
            "total_chunks": chunk.total_chunks,
            "page_number": chunk.page_number,   # None for non-PDFs, "N" or "N-M" for PDFs
        }
        points.append(
            PointStruct(
                id=str(uuid.uuid4()),
                vector=vector,
                payload=payload,
            )
        )

    # ── Upsert in batches ────────────────────────────────────────────────────
    upsert_batch = 256
    for i in range(0, len(points), upsert_batch):
        batch = points[i : i + upsert_batch]
        client.upsert(
            collection_name=settings.qdrant_collection,
            points=batch,
            wait=True,
        )

    # ── Track ────────────────────────────────────────────────────────────────
    mark_indexed(rel_path, md5, size, len(chunks))
    return len(chunks)


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def run_incremental_index(
    docs_root: Optional[Path] = None,
    force_all: bool = False,
) -> dict:
    """
    Scan docs_root for new/changed files and index only those.

    Parameters
    ----------
    docs_root:  Folder to scan.  Defaults to settings.docs_dir.
    force_all:  If True, re-index ALL files regardless of tracker state.

    Returns a summary dict with counts.
    """
    if docs_root is None:
        docs_root = settings.docs_dir

    docs_root = Path(docs_root)
    if not docs_root.exists():
        logger.error(f"docs_dir does not exist: {docs_root}")
        return {"error": f"docs_dir not found: {docs_root}"}

    logger.info(f"Scanning for documents in: {docs_root}")

    client = get_qdrant_client()
    ensure_collection(client)

    if force_all:
        # Collect all supported files
        ext_set = {e.lower() for e in settings.supported_extensions}
        files_to_index = [
            p for p in docs_root.rglob("*")
            if p.is_file() and p.suffix.lower() in ext_set
        ]
        logger.info(f"Force re-index: {len(files_to_index)} total files found.")
    else:
        files_to_index = list_new_or_changed_files(docs_root, settings.supported_extensions)
        logger.info(f"Incremental index: {len(files_to_index)} new/changed files.")

    if not files_to_index:
        logger.success("Nothing to index — all files are up to date.")
        return {**get_stats(), "indexed_now": 0, "errors_now": 0}

    clear_cancel()
    reset_progress()
    set_progress(total=len(files_to_index), processed=0)

    indexed_now = 0
    errors_now = 0
    cancelled = False

    with tqdm(total=len(files_to_index), unit="file", desc="Indexing") as pbar:
        for i, file_path in enumerate(files_to_index):
            if is_cancelled():
                cancelled = True
                logger.warning(
                    f"Indexing cancelled after {indexed_now + errors_now} of "
                    f"{len(files_to_index)} files."
                )
                break

            set_progress(total=len(files_to_index), processed=i, current_file=file_path.name)
            pbar.set_postfix(file=file_path.name[:40])
            try:
                result = _ingest_file(file_path, docs_root, client)
                if result >= 0:
                    indexed_now += 1
                else:
                    errors_now += 1
            except Exception as e:
                logger.exception(f"Unexpected error indexing {file_path}: {e}")
                rel_path = str(file_path.relative_to(docs_root))
                size = file_path.stat().st_size
                md5 = compute_md5(file_path)
                mark_error(rel_path, md5, size, f"unexpected_error: {e}")
                errors_now += 1
            pbar.update(1)

    set_progress(total=len(files_to_index), processed=len(files_to_index), current_file=None)

    stats = get_stats()
    if cancelled:
        logger.warning(
            f"Indexing stopped — {indexed_now} files indexed, "
            f"{errors_now} errors before cancel."
        )
    else:
        logger.success(
            f"Indexing complete — {indexed_now} files indexed, "
            f"{errors_now} errors, {stats.get('total_chunks', 0)} total chunks in DB."
        )
    return {
        **stats,
        "indexed_now": indexed_now,
        "errors_now": errors_now,
        "cancelled": cancelled,
    }


# ─────────────────────────────────────────────────────────────────────────────
# CLI entry point
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="RAG Document Indexer")
    parser.add_argument(
        "--docs-dir",
        type=Path,
        default=None,
        help="Path to documents folder (overrides settings.docs_dir)",
    )
    parser.add_argument(
        "--force-all",
        action="store_true",
        help="Re-index ALL files, even those already indexed",
    )
    args = parser.parse_args()

    result = run_incremental_index(docs_root=args.docs_dir, force_all=args.force_all)
    print(result)
