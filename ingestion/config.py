"""
Central configuration for the RAG pipeline.
All tuneable knobs live here — edit this file to change behaviour.
"""

import os

from pathlib import Path
from pydantic_settings import BaseSettings
from pydantic import Field

# Ensure local services (Qdrant, Ollama) are never routed through a system proxy.
# httpx respects NO_PROXY automatically; this must be set before any client is created.
_no_proxy = "localhost,127.0.0.1,::1"
os.environ.setdefault("NO_PROXY", _no_proxy)
os.environ.setdefault("no_proxy", _no_proxy)


class Settings(BaseSettings):
    # ── Paths ─────────────────────────────────────────────────────────────
    # Root folder that contains your 2 TB of documents.
    # Can be overridden via the .env file: DOCS_DIR=D:/my_docs
    docs_dir: Path = Field(default=Path("docs"), description="Root documents folder")

    # Where SQLite tracks which files have been indexed
    tracker_db: Path = Field(
        default=Path("ingestion/tracker.db"), description="SQLite file-tracker DB"
    )

    # Where SQLite stores chat history (syncs across browsers)
    chat_db: Path = Field(
        default=Path("ingestion/chat_history.db"), description="SQLite chat history DB"
    )

    # ── Qdrant ────────────────────────────────────────────────────────────
    qdrant_host: str = Field(default="localhost")
    qdrant_port: int = Field(default=6333)
    qdrant_collection: str = Field(default="rag_documents")
    # int8 quantization cuts storage & RAM by ~4× with minimal quality loss
    qdrant_quantization: bool = Field(default=True)

    # ── Ollama ────────────────────────────────────────────────────────────
    ollama_base_url: str = Field(default="http://localhost:11434")
    embed_model: str = Field(default="nomic-embed-text")
    llm_model: str = Field(default="qwen2.5:7b")

    # ── Embedding dimensions (nomic-embed-text = 768, bge-m3 = 1024) ─────
    # nomic-embed-text is English-only. For documents in other languages use a
    # multilingual model: EMBED_MODEL=bge-m3, EMBED_DIM=1024, then full re-index.
    embed_dim: int = Field(default=768)

    # ── Chunking ──────────────────────────────────────────────────────────
    chunk_size: int = Field(default=512)   # tokens
    chunk_overlap: int = Field(default=64) # tokens

    # ── Retrieval ─────────────────────────────────────────────────────────
    top_k: int = Field(default=6)           # number of chunks to retrieve
    score_threshold: float = Field(default=0.30)  # min cosine similarity

    # ── LLM generation ────────────────────────────────────────────────────
    llm_temperature: float = Field(default=0.1)
    llm_max_tokens: int = Field(default=1024)

    # ── Supported file extensions ─────────────────────────────────────────
    supported_extensions: list[str] = Field(
        default=[".pdf", ".docx", ".doc", ".txt", ".md", ".xlsx", ".xls", ".html", ".htm"]
    )

    # ── OCR for scanned PDFs (Tesseract, offline) ─────────────────────────
    ocr_enabled: bool = Field(default=True)
    # Empty = auto-detect (PATH, then C:\Program Files\Tesseract-OCR\tesseract.exe)
    tesseract_cmd: str = Field(default="")
    # "auto" = detect each page's script (Latin, Cyrillic, Arabic, Han, ...) and
    # pick matching language packs. Or a fixed Tesseract list, e.g. "eng+deu+fra".
    ocr_languages: str = Field(default="auto")
    # Languages tried for Latin-script pages in auto mode
    ocr_latin_languages: str = Field(default="eng+fra+deu+spa+ita+por+nld")
    # When script detection fails (pages with little text), these scripts are
    # tried after Latin and the most confident OCR result is kept.
    ocr_fallback_scripts: str = Field(default="Cyrillic,Arabic,Han,Greek,Devanagari")
    ocr_dpi: int = Field(default=300)
    # A PDF page with fewer text-layer characters than this is treated as scanned
    ocr_min_page_chars: int = Field(default=30)
    ocr_timeout_s: int = Field(default=180)  # per page

    # ── Ingestion batch size ──────────────────────────────────────────────
    embed_batch_size: int = Field(default=8)  # chunks per Ollama request (lower = safer on 8GB VRAM)

    # ── Logging ───────────────────────────────────────────────────────────
    log_dir: Path = Field(default=Path("logs"), description="Directory for log files")
    log_level: str = Field(default="INFO", description="Console and file log level")
    log_rotation: str = Field(default="10 MB", description="Rotate log files at this size")
    log_retention: str = Field(default="30 days", description="Keep rotated logs for this long")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
