"""
File tracker — SQLite database that records which files have been indexed.

Detects new and changed files by comparing MD5 hash + file size.
Allows incremental re-indexing without touching already-indexed files.
"""

from __future__ import annotations

import hashlib
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Generator, List, Optional

from ingestion.config import settings
from ingestion.logging_setup import get_logger

log = get_logger("indexing")


# ─────────────────────────────────────────────────────────────────────────────
# Schema
# ─────────────────────────────────────────────────────────────────────────────

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS indexed_files (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    filepath      TEXT    NOT NULL UNIQUE,   -- relative path from docs root
    md5_hash      TEXT    NOT NULL,
    file_size     INTEGER NOT NULL,
    indexed_at    TEXT    NOT NULL DEFAULT (datetime('now')),
    chunk_count   INTEGER NOT NULL DEFAULT 0,
    status        TEXT    NOT NULL DEFAULT 'ok',  -- 'ok' | 'error' | 'skipped'
    error_message TEXT                             -- set when status='error'
);
"""

_CREATE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_filepath ON indexed_files(filepath);
"""


# ─────────────────────────────────────────────────────────────────────────────
# Connection helper
# ─────────────────────────────────────────────────────────────────────────────

@contextmanager
def _get_conn() -> Generator[sqlite3.Connection, None, None]:
    db_path: Path = settings.tracker_db
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute(_CREATE_TABLE)
        conn.execute(_CREATE_INDEX)
        cols = {row[1] for row in conn.execute("PRAGMA table_info(indexed_files)")}
        if "error_message" not in cols:
            conn.execute("ALTER TABLE indexed_files ADD COLUMN error_message TEXT")
        conn.commit()
        yield conn
    finally:
        conn.close()


# ─────────────────────────────────────────────────────────────────────────────
# Hash utility
# ─────────────────────────────────────────────────────────────────────────────

def compute_md5(path: Path, block_size: int = 65536) -> str:
    """Compute MD5 hash of a file efficiently (streaming read)."""
    hasher = hashlib.md5()
    with open(path, "rb") as f:
        while chunk := f.read(block_size):
            hasher.update(chunk)
    return hasher.hexdigest()


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def is_indexed(filepath: str, md5_hash: str, file_size: int) -> bool:
    """
    Return True if this exact version of the file is already indexed.
    A file is considered unchanged if its md5_hash AND file_size match.
    """
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT md5_hash, file_size, status FROM indexed_files WHERE filepath = ?",
            (filepath,),
        ).fetchone()
    if row is None:
        return False
    return row["md5_hash"] == md5_hash and row["file_size"] == file_size and row["status"] == "ok"


def mark_indexed(filepath: str, md5_hash: str, file_size: int, chunk_count: int) -> None:
    """Insert or update the record for a successfully indexed file."""
    with _get_conn() as conn:
        conn.execute(
            """
            INSERT INTO indexed_files (filepath, md5_hash, file_size, chunk_count, status, error_message)
            VALUES (?, ?, ?, ?, 'ok', NULL)
            ON CONFLICT(filepath) DO UPDATE SET
                md5_hash      = excluded.md5_hash,
                file_size     = excluded.file_size,
                chunk_count   = excluded.chunk_count,
                indexed_at    = datetime('now'),
                status        = 'ok',
                error_message = NULL
            """,
            (filepath, md5_hash, file_size, chunk_count),
        )
        conn.commit()
    log.debug("Tracked: {} ({} chunks)", filepath, chunk_count)


def mark_error(filepath: str, md5_hash: str, file_size: int, error: str) -> None:
    """Record that a file failed to index."""
    with _get_conn() as conn:
        conn.execute(
            """
            INSERT INTO indexed_files (filepath, md5_hash, file_size, chunk_count, status, error_message)
            VALUES (?, ?, ?, 0, 'error', ?)
            ON CONFLICT(filepath) DO UPDATE SET
                md5_hash      = excluded.md5_hash,
                file_size     = excluded.file_size,
                indexed_at    = datetime('now'),
                status        = 'error',
                error_message = excluded.error_message
            """,
            (filepath, md5_hash, file_size, error),
        )
        conn.commit()
    log.warning("Tracker: error recorded for {} — {}", filepath, error)


def get_all_indexed(status: Optional[str] = None) -> List[dict]:
    """Return tracked records as a list of dicts (for status display)."""
    with _get_conn() as conn:
        if status:
            rows = conn.execute(
                "SELECT filepath, md5_hash, file_size, indexed_at, chunk_count, status, error_message "
                "FROM indexed_files WHERE status = ? ORDER BY indexed_at DESC",
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT filepath, md5_hash, file_size, indexed_at, chunk_count, status, error_message "
                "FROM indexed_files ORDER BY indexed_at DESC"
            ).fetchall()
    return [dict(r) for r in rows]


def get_errors(limit: int = 20) -> List[dict]:
    """Return the most recent failed indexing records."""
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT filepath, md5_hash, file_size, indexed_at, chunk_count, status, error_message "
            "FROM indexed_files WHERE status = 'error' ORDER BY indexed_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_stats() -> dict:
    """Return aggregate indexing statistics."""
    with _get_conn() as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*)                              AS total_files,
                SUM(CASE WHEN status='ok' THEN 1 END) AS ok_files,
                SUM(CASE WHEN status='error' THEN 1 END) AS error_files,
                SUM(chunk_count)                      AS total_chunks
            FROM indexed_files
            """
        ).fetchone()
    return dict(row) if row else {}


def delete_record(filepath: str) -> None:
    """Remove a file's tracking record (forces re-index on next run)."""
    with _get_conn() as conn:
        conn.execute("DELETE FROM indexed_files WHERE filepath = ?", (filepath,))
        conn.commit()


def get_record(filepath: str) -> Optional[dict]:
    """Return the tracker record for a file path, if any."""
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT md5_hash, file_size, status, error_message FROM indexed_files WHERE filepath = ?",
            (filepath,),
        ).fetchone()
    return dict(row) if row else None


def is_permanent_error(error_message: Optional[str]) -> bool:
    """True for parse failures that are unlikely to succeed without file changes."""
    if not error_message:
        return False
    return error_message.startswith("parse_failed:")


def should_skip_permanent_error(filepath: str, md5_hash: str, file_size: int) -> bool:
    """Skip unchanged files that already failed with a permanent parse error."""
    record = get_record(filepath)
    if record is None or record["status"] != "error":
        return False
    if record["md5_hash"] != md5_hash or record["file_size"] != file_size:
        return False
    return is_permanent_error(record.get("error_message"))


def list_new_or_changed_files(docs_root: Path, supported_extensions: List[str]) -> List[Path]:
    """
    Walk docs_root and return files that are new or have changed since last index.
    """
    new_or_changed: List[Path] = []
    ext_set = {e.lower() for e in supported_extensions}

    for file_path in docs_root.rglob("*"):
        if not file_path.is_file():
            continue
        if file_path.suffix.lower() not in ext_set:
            continue

        rel = str(file_path.relative_to(docs_root))
        size = file_path.stat().st_size
        md5 = compute_md5(file_path)

        if not is_indexed(rel, md5, size):
            if should_skip_permanent_error(rel, md5, size):
                log.debug("Skipping permanent error (unchanged): {}", rel)
                continue
            new_or_changed.append(file_path)

    return new_or_changed
