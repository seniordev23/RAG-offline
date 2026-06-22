"""
Text chunker — splits a document's plain text into token-bounded chunks.

Uses LangChain's RecursiveCharacterTextSplitter with tiktoken for accurate
token counting (GPT-2 tokeniser, compatible with nomic-embed-text).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from langchain_text_splitters import RecursiveCharacterTextSplitter
from loguru import logger


@dataclass
class TextChunk:
    """A single chunk of text extracted from a document."""
    text: str
    source_path: str          # relative path string (for display)
    chunk_index: int          # 0-based position within the document
    total_chunks: int         # total number of chunks for this document
    page_number: Optional[str] = None   # e.g. "5" or "5-7" for PDF chunks; None for others
    metadata: dict = field(default_factory=dict)


def _extract_page_numbers(text: str) -> Optional[str]:
    """
    Scan text for [Page N] markers inserted by the PDF parser.

    Returns:
      - "N"   if only one page is referenced
      - "N-M" if the chunk spans multiple pages
      - None  for non-PDF content (no markers found)
    """
    pages = [int(m) for m in re.findall(r'\[Page (\d+)\]', text)]
    if not pages:
        return None
    if len(set(pages)) == 1:
        return str(pages[0])
    return f"{min(pages)}-{max(pages)}"


def chunk_text(
    text: str,
    source_path: Path,
    chunk_size: int = 512,
    chunk_overlap: int = 64,
) -> List[TextChunk]:
    """
    Split ``text`` into overlapping chunks and return a list of TextChunk objects.

    Parameters
    ----------
    text:         Full document text (already extracted by parser.py).
    source_path:  Original file path (stored as metadata for citations).
    chunk_size:   Maximum number of tokens per chunk.
    chunk_overlap: Token overlap between adjacent chunks (context continuity).
    """
    if not text or not text.strip():
        return []

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        length_function=_token_len,
        separators=[
            "\n\n",   # paragraph boundary  (highest priority)
            "\n",     # line boundary
            ". ",     # sentence boundary
            " ",      # word boundary
            "",       # character boundary  (last resort)
        ],
        is_separator_regex=False,
    )

    raw_chunks: list[str] = splitter.split_text(text)
    total = len(raw_chunks)

    if total == 0:
        logger.warning(f"No chunks produced for: {source_path}")
        return []

    logger.debug(f"  → {total} chunks from {source_path.name}")

    chunks: List[TextChunk] = []
    rel_path = str(source_path)

    for i, chunk_text_str in enumerate(raw_chunks):
        if not chunk_text_str.strip():
            continue

        page_number = _extract_page_numbers(chunk_text_str)

        chunks.append(
            TextChunk(
                text=chunk_text_str,
                source_path=rel_path,
                chunk_index=i,
                total_chunks=total,
                page_number=page_number,
                metadata={
                    "source": rel_path,
                    "filename": source_path.name,
                    "chunk_index": i,
                    "total_chunks": total,
                    "page_number": page_number,
                },
            )
        )

    return chunks


# ─────────────────────────────────────────────────────────────────────────────
# Token counting helper
# ─────────────────────────────────────────────────────────────────────────────

_tokenizer = None  # lazy-loaded


def _get_tokenizer():
    global _tokenizer
    if _tokenizer is None:
        try:
            import tiktoken  # type: ignore
            _tokenizer = tiktoken.get_encoding("cl100k_base")
        except Exception:
            _tokenizer = "fallback"
    return _tokenizer


def _token_len(text: str) -> int:
    """Count tokens in ``text``. Falls back to word count if tiktoken unavailable."""
    tok = _get_tokenizer()
    if tok == "fallback":
        return len(text.split())
    return len(tok.encode(text, disallowed_special=()))
