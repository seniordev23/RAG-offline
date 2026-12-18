"""
Indexer — orchestrates the full ingestion pipeline:

    Parse → Chunk → Embed → Upsert into Qdrant

Supports both full indexing and incremental (new/changed files only).
"""

from __future__ import annotations

import time
import uuid
from contextlib import ExitStack
from pathlib import Path
from typing import List, Optional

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

from ingestion import gpu_ocr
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
from ingestion.logging_setup import get_logger, setup_logging
from ingestion.ollama_client import check_ollama_health, unload_model

log = get_logger("indexing")

_EMBED_FAILURE = -1
_OTHER_FAILURE = -2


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
        log.info("Qdrant collection '{}' already exists", settings.qdrant_collection)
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
    log.success(
        "Created Qdrant collection '{}' (dim={}, quantized={})",
        settings.qdrant_collection,
        settings.embed_dim,
        settings.qdrant_quantization,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Per-file ingestion
# ─────────────────────────────────────────────────────────────────────────────

def _ingest_file(
    file_path: Path,
    docs_root: Path,
    client: QdrantClient,
    *,
    file_num: int = 0,
    file_total: int = 0,
) -> int:
    """
    Parse, chunk, embed, and upsert one file.

    Returns the number of chunks upserted, ``_EMBED_FAILURE`` on embed failure,
    or ``_OTHER_FAILURE`` on other failures.
    """
    rel_path = str(file_path.relative_to(docs_root))
    size = file_path.stat().st_size
    md5 = compute_md5(file_path)
    progress = f"[{file_num}/{file_total}]" if file_total else ""
    size_kb = size / 1024

    log.info(
        "{} START {} ({:.1f} KB)",
        progress,
        rel_path,
        size_kb,
    )
    t0 = time.perf_counter()

    # ── Parse ────────────────────────────────────────────────────────────────
    t_parse = time.perf_counter()
    parsed = parse_file(file_path)
    parse_s = time.perf_counter() - t_parse
    if not parsed.ok:
        msg = parsed.error_detail or "parse_failed: no extractable text"
        log.error(
            "{} FAILED {} | stage=parse | {:.2f}s | {}",
            progress,
            rel_path,
            parse_s,
            msg,
        )
        mark_error(rel_path, md5, size, msg)
        return _OTHER_FAILURE
    text = parsed.text
    chars = len(text)

    # ── Chunk ────────────────────────────────────────────────────────────────
    t_chunk = time.perf_counter()
    chunks: List[TextChunk] = chunk_text(
        text,
        source_path=file_path,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )
    chunk_s = time.perf_counter() - t_chunk
    if not chunks:
        log.error(
            "{} FAILED {} | stage=chunk | parse={:.2f}s chunk={:.2f}s | no_chunks",
            progress,
            rel_path,
            parse_s,
            chunk_s,
        )
        mark_error(rel_path, md5, size, "no_chunks: text parsed but chunker produced nothing")
        return _OTHER_FAILURE

    # ── Embed ────────────────────────────────────────────────────────────────
    t_embed = time.perf_counter()
    try:
        vectors = embed_chunks(chunks, source_name=file_path.name)
    except RuntimeError as e:
        embed_s = time.perf_counter() - t_embed
        log.error(
            "{} FAILED {} | stage=embed | parse={:.2f}s chunk={:.2f}s embed={:.2f}s | {}",
            progress,
            rel_path,
            parse_s,
            chunk_s,
            embed_s,
            e,
        )
        mark_error(rel_path, md5, size, str(e))
        return _EMBED_FAILURE
    embed_s = time.perf_counter() - t_embed

    if len(vectors) != len(chunks):
        log.error(
            "{} FAILED {} | stage=embed | vector_chunk_mismatch ({} vectors, {} chunks)",
            progress,
            rel_path,
            len(vectors),
            len(chunks),
        )
        mark_error(rel_path, md5, size, "vector_chunk_mismatch")
        return _EMBED_FAILURE

    for vector in vectors:
        if len(vector) != settings.embed_dim:
            log.error(
                "{} FAILED {} | stage=embed | vector_dim_mismatch: expected {}, got {}",
                progress,
                rel_path,
                settings.embed_dim,
                len(vector),
            )
            mark_error(
                rel_path,
                md5,
                size,
                f"vector_dim_mismatch: expected {settings.embed_dim}, got {len(vector)}",
            )
            return _EMBED_FAILURE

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
    t_upsert = time.perf_counter()
    try:
        for i in range(0, len(points), upsert_batch):
            batch = points[i : i + upsert_batch]
            client.upsert(
                collection_name=settings.qdrant_collection,
                points=batch,
                wait=True,
            )
    except Exception as e:
        upsert_s = time.perf_counter() - t_upsert
        log.error(
            "{} FAILED {} | stage=qdrant_upsert | {:.2f}s | {}",
            progress,
            rel_path,
            upsert_s,
            e,
        )
        mark_error(rel_path, md5, size, f"qdrant_upsert: {e}")
        return _OTHER_FAILURE
    upsert_s = time.perf_counter() - t_upsert

    # ── Track ────────────────────────────────────────────────────────────────
    mark_indexed(rel_path, md5, size, len(chunks))
    total_s = time.perf_counter() - t0
    log.success(
        "{} OK {} | {} chunks, {} chars | parse={:.2f}s chunk={:.2f}s "
        "embed={:.2f}s upsert={:.2f}s total={:.2f}s",
        progress,
        rel_path,
        len(chunks),
        chars,
        parse_s,
        chunk_s,
        embed_s,
        upsert_s,
        total_s,
    )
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
        log.error("docs_dir does not exist: {}", docs_root)
        return {"error": f"docs_dir not found: {docs_root}"}

    if settings.embed_backend == "ollama":
        ok, health_msg = check_ollama_health()
        if not ok:
            log.error("Aborting index — {}", health_msg)
            return {"error": health_msg}
        log.info(health_msg)
        unload_model(settings.llm_model)

    if settings.embed_batch_size > 8:
        log.warning(
            "batch_size={} is high for 8GB VRAM — consider EMBED_BATCH_SIZE=8 in .env",
            settings.embed_batch_size,
        )

    mode = "force-all" if force_all else "incremental"
    log.info(
        "=== Indexing run started | mode={} | docs_dir={} ===",
        mode,
        docs_root.resolve(),
    )
    log.info(
        "Config: backend={} | embed_model={} | batch_size={} | chunk_size={} | overlap={} | "
        "qdrant={}:{} | collection={}",
        settings.embed_backend,
        settings.embed_model,
        settings.embed_batch_size,
        settings.chunk_size,
        settings.chunk_overlap,
        settings.qdrant_host,
        settings.qdrant_port,
        settings.qdrant_collection,
    )

    client = get_qdrant_client()
    ensure_collection(client)

    if force_all:
        # Collect all supported files
        ext_set = {e.lower() for e in settings.supported_extensions}
        files_to_index = [
            p for p in docs_root.rglob("*")
            if p.is_file() and p.suffix.lower() in ext_set
        ]
        log.info("Force re-index: {} total files found", len(files_to_index))
    else:
        files_to_index = list_new_or_changed_files(docs_root, settings.supported_extensions)
        log.info("Incremental index: {} new/changed files", len(files_to_index))

    if not files_to_index:
        log.success("Nothing to index — all files are up to date")
        return {**get_stats(), "indexed_now": 0, "errors_now": 0}

    if settings.embed_backend == "local":
        from ingestion.local_embeddings import model_path, server_path, shutdown

        model_path()  # Validate the offline model before spending time on OCR.
        server_path()

    clear_cancel()
    reset_progress()
    set_progress(total=len(files_to_index), processed=0)

    indexed_now = 0
    errors_now = 0
    cancelled = False
    stopped_reason: str | None = None
    consecutive_embed_failures = 0
    run_started = time.perf_counter()
    total_files = len(files_to_index)

    with ExitStack() as cleanup, tqdm(total=total_files, unit="file", desc="Indexing") as pbar:
        cleanup.callback(gpu_ocr.get_engine.cache_clear)
        if settings.embed_backend == "local":
            cleanup.callback(shutdown)
        for i, file_path in enumerate(files_to_index):
            if is_cancelled():
                cancelled = True
                log.warning(
                    "Indexing cancelled after {} of {} files ({} ok, {} errors)",
                    i,
                    total_files,
                    indexed_now,
                    errors_now,
                )
                break

            set_progress(total=total_files, processed=i, current_file=file_path.name)
            pbar.set_postfix(file=file_path.name[:40])
            try:
                result = _ingest_file(
                    file_path,
                    docs_root,
                    client,
                    file_num=i + 1,
                    file_total=total_files,
                )
                if result >= 0:
                    indexed_now += 1
                    consecutive_embed_failures = 0
                elif result == _EMBED_FAILURE:
                    errors_now += 1
                    consecutive_embed_failures += 1
                    if consecutive_embed_failures >= 3:
                        stopped_reason = "embedding_unhealthy"
                        log.error(
                            "Stopped indexing after {} consecutive embedding failures.",
                            consecutive_embed_failures,
                        )
                        break
                else:
                    errors_now += 1
                    consecutive_embed_failures = 0
            except Exception as e:
                log.exception(
                    "Unexpected error indexing {}: {}",
                    file_path,
                    e,
                )
                rel_path = str(file_path.relative_to(docs_root))
                size = file_path.stat().st_size
                md5 = compute_md5(file_path)
                mark_error(rel_path, md5, size, f"unexpected_error: {e}")
                errors_now += 1
                consecutive_embed_failures = 0
            pbar.update(1)

    set_progress(total=total_files, processed=total_files, current_file=None)
    run_elapsed = time.perf_counter() - run_started

    stats = get_stats()
    if stopped_reason == "embedding_unhealthy":
        log.warning(
            "=== Indexing halted (embedding failures) | {} ok, {} errors | {:.1f}s elapsed | "
            "db: {} files, {} chunks ===",
            indexed_now,
            errors_now,
            run_elapsed,
            stats.get("total_files", 0),
            stats.get("total_chunks", 0),
        )
    elif cancelled:
        log.warning(
            "=== Indexing stopped | {} ok, {} errors | {:.1f}s elapsed | "
            "db: {} files, {} chunks ===",
            indexed_now,
            errors_now,
            run_elapsed,
            stats.get("total_files", 0),
            stats.get("total_chunks", 0),
        )
    else:
        log.success(
            "=== Indexing complete | {} ok, {} errors | {:.1f}s elapsed | "
            "db: {} files ({} ok, {} err), {} chunks ===",
            indexed_now,
            errors_now,
            run_elapsed,
            stats.get("total_files", 0),
            stats.get("ok_files", 0),
            stats.get("error_files", 0),
            stats.get("total_chunks", 0),
        )
    return {
        **stats,
        "indexed_now": indexed_now,
        "errors_now": errors_now,
        "cancelled": cancelled,
        "stopped_reason": stopped_reason,
    }


# ─────────────────────────────────────────────────────────────────────────────
# CLI entry point
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    setup_logging()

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
