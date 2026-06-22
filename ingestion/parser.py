"""
Document parser — converts any supported file type to plain text.

Supported: .pdf, .docx, .doc, .txt, .md, .xlsx, .xls, .html, .htm
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from loguru import logger


# ─────────────────────────────────────────────────────────────────────────────
# PDF
# ─────────────────────────────────────────────────────────────────────────────

def _parse_pdf(path: Path) -> str:
    """Extract text from a PDF using pdfplumber (handles tables/columns well)."""
    try:
        import pdfplumber  # type: ignore

        pages: list[str] = []
        with pdfplumber.open(str(path)) as pdf:
            for i, page in enumerate(pdf.pages):
                text = page.extract_text(x_tolerance=3, y_tolerance=3)
                if text:
                    pages.append(f"[Page {i + 1}]\n{text}")
        return "\n\n".join(pages)
    except Exception as e:
        logger.warning(f"pdfplumber failed for {path}: {e}. Falling back to PyPDF2.")
        return _parse_pdf_fallback(path)


def _parse_pdf_fallback(path: Path) -> str:
    """Fallback PDF parser using PyPDF2."""
    try:
        import PyPDF2  # type: ignore

        pages: list[str] = []
        with open(path, "rb") as f:
            reader = PyPDF2.PdfReader(f)
            for i, page in enumerate(reader.pages):
                text = page.extract_text() or ""
                if text.strip():
                    pages.append(f"[Page {i + 1}]\n{text}")
        return "\n\n".join(pages)
    except Exception as e:
        logger.error(f"PyPDF2 also failed for {path}: {e}")
        return ""


# ─────────────────────────────────────────────────────────────────────────────
# DOCX / DOC
# ─────────────────────────────────────────────────────────────────────────────

def _parse_docx(path: Path) -> str:
    """Extract text from .docx files."""
    try:
        from docx import Document  # type: ignore

        doc = Document(str(path))
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]

        # Also extract tables
        table_texts: list[str] = []
        for table in doc.tables:
            rows = []
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                rows.append(" | ".join(cells))
            table_texts.append("\n".join(rows))

        all_parts = paragraphs
        if table_texts:
            all_parts += ["[TABLE]\n" + t for t in table_texts]
        return "\n\n".join(all_parts)
    except Exception as e:
        logger.error(f"Failed to parse DOCX {path}: {e}")
        return ""


# ─────────────────────────────────────────────────────────────────────────────
# Excel
# ─────────────────────────────────────────────────────────────────────────────

def _parse_xlsx(path: Path) -> str:
    """Extract text from .xlsx / .xls files, sheet by sheet."""
    try:
        import openpyxl  # type: ignore

        wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        sheets: list[str] = []
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows: list[str] = []
            for row in ws.iter_rows(values_only=True):
                cells = [str(c) if c is not None else "" for c in row]
                row_text = " | ".join(cells).strip()
                if row_text.replace("|", "").strip():
                    rows.append(row_text)
            if rows:
                sheets.append(f"[Sheet: {sheet_name}]\n" + "\n".join(rows))
        wb.close()
        return "\n\n".join(sheets)
    except Exception as e:
        logger.error(f"Failed to parse XLSX {path}: {e}")
        return ""


# ─────────────────────────────────────────────────────────────────────────────
# HTML
# ─────────────────────────────────────────────────────────────────────────────

def _parse_html(path: Path) -> str:
    """Strip HTML tags, extract visible text."""
    try:
        from bs4 import BeautifulSoup  # type: ignore
        import chardet  # type: ignore

        raw = path.read_bytes()
        detected = chardet.detect(raw)
        encoding = detected.get("encoding") or "utf-8"
        html = raw.decode(encoding, errors="replace")
        soup = BeautifulSoup(html, "lxml")

        # Remove script/style noise
        for tag in soup(["script", "style", "nav", "footer", "header"]):
            tag.decompose()

        return soup.get_text(separator="\n", strip=True)
    except Exception as e:
        logger.error(f"Failed to parse HTML {path}: {e}")
        return ""


# ─────────────────────────────────────────────────────────────────────────────
# Plain text / Markdown
# ─────────────────────────────────────────────────────────────────────────────

def _parse_text(path: Path) -> str:
    """Read plain text or markdown file, auto-detect encoding."""
    try:
        import chardet  # type: ignore

        raw = path.read_bytes()
        detected = chardet.detect(raw)
        encoding = detected.get("encoding") or "utf-8"
        return raw.decode(encoding, errors="replace")
    except Exception as e:
        logger.error(f"Failed to parse text file {path}: {e}")
        return ""


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def parse_file(path: Path) -> Optional[str]:
    """
    Parse a document file and return its plain-text content.

    Returns None if the file type is unsupported or parsing completely failed.
    """
    suffix = path.suffix.lower()

    dispatch = {
        ".pdf":  _parse_pdf,
        ".docx": _parse_docx,
        ".doc":  _parse_docx,
        ".xlsx": _parse_xlsx,
        ".xls":  _parse_xlsx,
        ".html": _parse_html,
        ".htm":  _parse_html,
        ".txt":  _parse_text,
        ".md":   _parse_text,
    }

    parser_fn = dispatch.get(suffix)
    if parser_fn is None:
        logger.debug(f"Unsupported file type: {path}")
        return None

    logger.debug(f"Parsing {path.name} ({suffix})")
    text = parser_fn(path)

    if not text or not text.strip():
        logger.warning(f"Empty content after parsing: {path}")
        return None

    # Normalise whitespace: collapse 3+ blank lines to 2
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
