"""
Flask backend — REST API for the RAG assistant.

Endpoints:
  POST /api/chat       → Ask a question, get a grounded answer + sources
  POST /api/reindex    → Trigger incremental re-indexing of docs folder
  GET  /api/status     → Health check + indexing stats
  GET  /api/sources    → List all indexed files

Run with:
  python -m backend.main
  — or —
  flask --app backend.main run --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import mimetypes
import threading
from pathlib import Path
from typing import List

from flask import Flask, Response, jsonify, request, send_file, stream_with_context
from flask_cors import CORS

from backend.chat_store import delete_session, list_sessions, upsert_session
from backend.language import get_language_validation_error
from backend.llm import generate_answer, stream_answer
from backend.search import SearchResult, collection_info, semantic_search
from ingestion.config import settings
from ingestion.file_tracker import get_all_indexed, get_errors, get_stats
from ingestion.indexer import run_incremental_index
from ingestion.index_control import get_progress, request_cancel, clear_cancel
from ingestion.logging_setup import get_logger, setup_logging
from ingestion.ollama_client import check_ollama_health

setup_logging()
api_log = get_logger("api")

_ok, _health_msg = check_ollama_health()
if _ok:
    api_log.info(_health_msg)
else:
    api_log.warning(_health_msg)


# ─────────────────────────────────────────────────────────────────────────────
# App setup
# ─────────────────────────────────────────────────────────────────────────────

app = Flask(__name__)

# Allow the React frontend (localhost:5173) to call the API
CORS(app, origins=["http://localhost:5173", "http://127.0.0.1:5173"])

# Indexing state (shared between endpoint and background thread)
_indexing_state: dict = {"running": False, "last_result": None, "cancel_requested": False}
_index_lock = threading.Lock()


# ─────────────────────────────────────────────────────────────────────────────
# Background indexing helper
# ─────────────────────────────────────────────────────────────────────────────

def _run_index_bg(force_all: bool) -> None:
    """Runs in a background thread — calls the synchronous indexer."""
    with _index_lock:
        _indexing_state["running"] = True
        _indexing_state["cancel_requested"] = False
    clear_cancel()
    try:
        result = run_incremental_index(force_all=force_all)
        _indexing_state["last_result"] = result
        if result.get("cancelled"):
            api_log.warning("Background indexing cancelled: {}", result)
        else:
            api_log.success("Background indexing finished: {}", result)
    except Exception as e:
        api_log.exception("Background indexing error: {}", e)
        _indexing_state["last_result"] = {"error": str(e)}
    finally:
        with _index_lock:
            _indexing_state["running"] = False
            _indexing_state["cancel_requested"] = False


# ─────────────────────────────────────────────────────────────────────────────
# Helper: build source info dict from SearchResult
# ─────────────────────────────────────────────────────────────────────────────

def _source_to_dict(r: SearchResult) -> dict:
    return {
        "filename": r.filename,
        "source": r.source,
        "chunk_index": r.chunk_index,
        "total_chunks": r.total_chunks,
        "score": r.score,
        "page_number": r.page_number,   # "N" or "N-M" for PDFs; None for other files
        "snippet": r.text[:200] + ("…" if len(r.text) > 200 else ""),
    }


def _resolve_doc_path(rel_path: str) -> Path | None:
    """Resolve a relative docs path safely (blocks path traversal)."""
    if not rel_path or rel_path.startswith(("/", "\\")) or ".." in Path(rel_path).parts:
        return None

    docs_root = settings.docs_dir.resolve()
    target = (docs_root / rel_path).resolve()
    try:
        target.relative_to(docs_root)
    except ValueError:
        return None

    if not target.is_file():
        return None
    return target


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/api/chat")
def chat():
    """
    Ask a question. The answer is grounded entirely in the indexed documents.
    Returns the answer text and a list of source document references.

    Body (JSON):
      question  str   — the user's question (required)
      top_k     int   — number of chunks to retrieve (optional)
      stream    bool  — stream tokens instead of waiting for full answer (optional)
    """
    data = request.get_json(silent=True) or {}

    question: str = (data.get("question") or "").strip()
    if not question:
        return jsonify({"error": "Question cannot be empty."}), 400
    if len(question) > 2000:
        return jsonify({"error": "Question exceeds 2000 characters."}), 400

    if lang_error := get_language_validation_error(question):
        return jsonify({"error": lang_error}), 400

    top_k = data.get("top_k")
    if top_k is not None:
        try:
            top_k = int(top_k)
            if not (1 <= top_k <= 20):
                return jsonify({"error": "top_k must be between 1 and 20."}), 400
        except (TypeError, ValueError):
            return jsonify({"error": "top_k must be an integer."}), 400

    do_stream: bool = bool(data.get("stream", False))

    api_log.info(
        "POST /api/chat | q_len={} | top_k={} | stream={}",
        len(question),
        top_k,
        do_stream,
    )

    # Semantic search (blocking — runs in the request thread)
    results: List[SearchResult] = semantic_search(question, top_k=top_k)
    api_log.debug(
        "Search returned {} chunks (top score: {})",
        len(results),
        results[0].score if results else "N/A",
    )

    if do_stream:
        # Streaming response — yields raw text tokens for real-time display
        token_iter, _ = stream_answer(question, results)

        @stream_with_context
        def _generate():
            for token in token_iter:
                yield token

        return Response(_generate(), mimetype="text/plain")

    # Non-streaming (default)
    answer, used_sources = generate_answer(question, results)
    api_log.info(
        "Chat complete | answer_len={} | sources={}",
        len(answer),
        len(used_sources),
    )

    return jsonify({
        "answer": answer,
        "sources": [_source_to_dict(r) for r in used_sources],
        "chunks_found": len(results),
    })


@app.post("/api/reindex")
def reindex():
    """
    Trigger a document re-index. Runs in a background thread so the API
    stays responsive. Use GET /api/status to check progress.

    Body (JSON):
      force_all  bool — re-index ALL files (True) or only new/changed (False)
    """
    if _indexing_state["running"]:
        return jsonify({
            "status": "already_running",
            "message": "Indexing is already in progress. Check /api/status for updates.",
        })

    data = request.get_json(silent=True) or {}
    force_all: bool = bool(data.get("force_all", False))

    t = threading.Thread(target=_run_index_bg, args=(force_all,), daemon=True)
    t.start()

    mode = "full re-index" if force_all else "incremental index"
    api_log.info("POST /api/reindex | mode={}", mode)

    return jsonify({
        "status": "started",
        "message": f"Started {mode}. Use GET /api/status to monitor progress.",
    })


@app.post("/api/reindex/stop")
def stop_reindex():
    """Request cancellation of the current indexing job (stops after current file)."""
    if not _indexing_state["running"]:
        return jsonify({
            "status": "not_running",
            "message": "No indexing job is currently running.",
        })

    if _indexing_state.get("cancel_requested"):
        return jsonify({
            "status": "already_requested",
            "message": "Stop already requested. Indexing will halt after the current file.",
        })

    request_cancel()
    _indexing_state["cancel_requested"] = True
    api_log.info("POST /api/reindex/stop | stop requested")

    return jsonify({
        "status": "stopping",
        "message": "Stop requested. Indexing will halt after the current file finishes.",
    })


@app.get("/api/status")
def status():
    """Health check and indexing statistics."""
    qdrant_info = collection_info()
    index_stats = get_stats()

    return jsonify({
        "api": "ok",
        "ollama_url": settings.ollama_base_url,
        "embed_backend": settings.embed_backend,
        "qdrant": qdrant_info,
        "indexing": {
            **index_stats,
            "recent_errors": get_errors(limit=20),
            "last_result": _indexing_state.get("last_result"),
            "progress": get_progress() if _indexing_state["running"] else None,
        },
        "indexing_running": _indexing_state["running"],
        "indexing_cancel_requested": _indexing_state.get("cancel_requested", False),
    })


@app.get("/api/sources")
def list_sources():
    """Return a list of tracked files. Optional query: ?status=error|ok"""
    status_filter = request.args.get("status")
    if status_filter and status_filter not in ("ok", "error", "skipped"):
        return jsonify({"error": "status must be one of: ok, error, skipped"}), 400
    files = get_all_indexed(status=status_filter)
    return jsonify({"total": len(files), "files": files})


@app.get("/api/documents/<path:filepath>")
def get_document(filepath: str):
    """Serve a document file from docs_dir (for in-app PDF preview)."""
    target = _resolve_doc_path(filepath)
    if target is None:
        return jsonify({"error": "Document not found."}), 404

    mime, _ = mimetypes.guess_type(str(target))
    return send_file(
        target,
        mimetype=mime or "application/octet-stream",
        as_attachment=False,
        download_name=target.name,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Chat history (SQLite — syncs across browsers)
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/chat/sessions")
def chat_list_sessions():
    """Return all saved chat sessions, newest first by created_at."""
    sessions = list_sessions()
    return jsonify({"total": len(sessions), "sessions": sessions})


@app.put("/api/chat/sessions/<session_id>")
def chat_upsert_session(session_id: str):
    """Create or update a chat session."""
    data = request.get_json(silent=True) or {}
    if data.get("id") and data["id"] != session_id:
        return jsonify({"error": "Session id in body must match URL."}), 400

    data["id"] = session_id
    try:
        saved = upsert_session(data)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    api_log.debug("Saved chat session {}", session_id)
    return jsonify(saved)


@app.delete("/api/chat/sessions/<session_id>")
def chat_delete_session(session_id: str):
    """Delete a chat session."""
    deleted = delete_session(session_id)
    if not deleted:
        return jsonify({"error": "Session not found."}), 404
    api_log.debug("Deleted chat session {}", session_id)
    return jsonify({"status": "deleted", "id": session_id})


@app.get("/")
def root():
    return jsonify({
        "message": "Biosafety & Company RAG Assistant API",
        "chat": "POST /api/chat",
        "reindex": "POST /api/reindex",
        "reindex_stop": "POST /api/reindex/stop",
        "status": "GET /api/status",
        "sources": "GET /api/sources",
        "documents": "GET /api/documents/<path>",
        "chat_sessions": "GET /api/chat/sessions",
        "chat_session": "PUT /api/chat/sessions/<id>",
        "chat_delete": "DELETE /api/chat/sessions/<id>",
    })


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    api_log.info("Starting Flask API on 0.0.0.0:8000")
    app.run(host="0.0.0.0", port=8000, debug=False)
