"""
Chat history store — SQLite persistence for chat sessions.

Enables chat history to sync across browsers/machines via the backend API.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator, List, Optional

from ingestion.config import settings

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS chat_sessions (
    id            TEXT PRIMARY KEY,
    title         TEXT    NOT NULL DEFAULT 'New chat',
    created_at    TEXT    NOT NULL,
    updated_at    TEXT    NOT NULL,
    messages_json TEXT    NOT NULL DEFAULT '[]'
);
"""

_CREATE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_chat_created_at ON chat_sessions(created_at DESC);
"""

MAX_SESSIONS = 50


@contextmanager
def _get_conn() -> Generator[sqlite3.Connection, None, None]:
    db_path: Path = settings.chat_db
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(_CREATE_TABLE + _CREATE_INDEX)
        conn.commit()
        yield conn
    finally:
        conn.close()


def _row_to_session(row: sqlite3.Row) -> dict[str, Any]:
    messages = json.loads(row["messages_json"] or "[]")
    return {
        "id": row["id"],
        "title": row["title"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "messages": messages if isinstance(messages, list) else [],
    }


def list_sessions() -> List[dict[str, Any]]:
    """Return all sessions sorted by created_at descending (newest first)."""
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT id, title, created_at, updated_at, messages_json "
            "FROM chat_sessions ORDER BY created_at DESC LIMIT ?",
            (MAX_SESSIONS,),
        ).fetchall()
    return [_row_to_session(r) for r in rows]


def get_session(session_id: str) -> Optional[dict[str, Any]]:
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT id, title, created_at, updated_at, messages_json "
            "FROM chat_sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
    return _row_to_session(row) if row else None


def upsert_session(session: dict[str, Any]) -> dict[str, Any]:
    """Insert or update a chat session."""
    session_id = session.get("id")
    if not session_id:
        raise ValueError("session id is required")

    title = session.get("title") or "New chat"
    created_at = session.get("createdAt") or session.get("updatedAt")
    updated_at = session.get("updatedAt") or created_at
    messages = session.get("messages") or []

    if not created_at:
        from datetime import datetime, timezone
        created_at = datetime.now(timezone.utc).isoformat()
    if not updated_at:
        updated_at = created_at

    with _get_conn() as conn:
        conn.execute(
            """
            INSERT INTO chat_sessions (id, title, created_at, updated_at, messages_json)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                title         = excluded.title,
                created_at    = excluded.created_at,
                updated_at    = excluded.updated_at,
                messages_json = excluded.messages_json
            """,
            (session_id, title, created_at, updated_at, json.dumps(messages)),
        )
        conn.commit()
        _trim_old_sessions(conn)

    return {
        "id": session_id,
        "title": title,
        "createdAt": created_at,
        "updatedAt": updated_at,
        "messages": messages,
    }


def delete_session(session_id: str) -> bool:
    with _get_conn() as conn:
        cur = conn.execute("DELETE FROM chat_sessions WHERE id = ?", (session_id,))
        conn.commit()
        return cur.rowcount > 0


def _trim_old_sessions(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        DELETE FROM chat_sessions
        WHERE id NOT IN (
            SELECT id FROM chat_sessions
            ORDER BY created_at DESC
            LIMIT ?
        )
        """,
        (MAX_SESSIONS,),
    )
    conn.commit()
