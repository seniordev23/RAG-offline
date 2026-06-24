"""
Document parser — converts any supported file type to plain text.

Supported: .pdf, .docx, .txt, .md, .xlsx, .html, .htm
Legacy .doc and .xls are detected and reported with clear errors.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from ingestion.logging_setup import get_logger

log = get_logger("indexing")


@dataclass
class ParseResult:
    """Outcome of parsing a single file."""
    text: Optional[str] = None
    error_detail: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.text is not None and bool(self.text.strip())


# ─────────────────────────────────────────────────────────────────────────────
# PDF — try each engine until non-empty text is extracted
# ─────────────────────────────────────────────────────────────────────────────

def _parse_pdf_plumber(path: Path) -> tuple[str, Optional[str]]:
    try:
        import pdfplumber  # type: ignore

        pages: list[str] = []
        with pdfplumber.open(str(path)) as pdf:
            for i, page in enumerate(pdf.pages):
                text = page.extract_text(x_tolerance=3, y_tolerance=3)
                if text:
                    pages.append(f"[Page {i + 1}]\n{text}")
        return "\n\n".join(pages), None
    except Exception as e:
        return "", f"pdfplumber: {e}"


def _parse_pdf_pypdf2(path: Path) -> tuple[str, Optional[str]]:
    try:
        import PyPDF2  # type: ignore

        pages: list[str] = []
        with open(path, "rb") as f:
            reader = PyPDF2.PdfReader(f)
            if reader.is_encrypted:
                try:
                    reader.decrypt("")
                except Exception:
                    return "", "pypdf2: encrypted PDF (password required)"
            for i, page in enumerate(reader.pages):
                text = page.extract_text() or ""
                if text.strip():
                    pages.append(f"[Page {i + 1}]\n{text}")
        return "\n\n".join(pages), None
    except Exception as e:
        return "", f"pypdf2: {e}"


def _parse_pdf_pymupdf(path: Path) -> tuple[str, Optional[str]]:
    try:
        import fitz  # type: ignore  # pymupdf

        pages: list[str] = []
        with fitz.open(str(path)) as doc:
            if doc.is_encrypted and not doc.authenticate(""):
                return "", "pymupdf: encrypted PDF (password required)"
            for i, page in enumerate(doc):
                text = page.get_text("text") or ""
                if text.strip():
                    pages.append(f"[Page {i + 1}]\n{text}")
        return "\n\n".join(pages), None
    except Exception as e:
        return "", f"pymupdf: {e}"


def _parse_pdf(path: Path) -> ParseResult:
    """Try pdfplumber, PyPDF2, then PyMuPDF until non-empty text is found."""
    engines: list[tuple[str, Callable[[Path], tuple[str, Optional[str]]]]] = [
        ("pdfplumber", _parse_pdf_plumber),
        ("pypdf2", _parse_pdf_pypdf2),
        ("pymupdf", _parse_pdf_pymupdf),
    ]
    errors: list[str] = []

    for name, engine in engines:
        text, err = engine(path)
        if text.strip():
            if name != "pdfplumber":
                log.info("PDF {}: extracted text via {}", path.name, name)
            return ParseResult(text=text)
        if err:
            errors.append(err)
            log.debug("PDF {}: {} failed — {}", path.name, name, err)
        else:
            errors.append(f"{name}: returned empty text")

    detail = "; ".join(errors) if errors else "all parsers returned empty text"
    return ParseResult(
        error_detail=f"parse_failed: pdfplumber+pypdf2+pymupdf failed ({detail})",
    )


# ─────────────────────────────────────────────────────────────────────────────
# DOCX
# ─────────────────────────────────────────────────────────────────────────────

def _parse_docx(path: Path) -> ParseResult:
    try:
        from docx import Document  # type: ignore

        doc = Document(str(path))
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]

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
        text = "\n\n".join(all_parts)
        if not text.strip():
            return ParseResult(error_detail="parse_failed: docx file contains no text")
        return ParseResult(text=text)
    except Exception as e:
        log.error("Failed to parse DOCX {}: {}", path, e)
        return ParseResult(error_detail=f"parse_failed: docx error ({e})")


# ─────────────────────────────────────────────────────────────────────────────
# Excel (.xlsx only)
# ─────────────────────────────────────────────────────────────────────────────

def _parse_xlsx(path: Path) -> ParseResult:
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
        text = "\n\n".join(sheets)
        if not text.strip():
            return ParseResult(error_detail="parse_failed: xlsx file contains no data")
        return ParseResult(text=text)
    except Exception as e:
        log.error("Failed to parse XLSX {}: {}", path, e)
        return ParseResult(error_detail=f"parse_failed: xlsx error ({e})")


# ─────────────────────────────────────────────────────────────────────────────
# HTML
# ─────────────────────────────────────────────────────────────────────────────

def _parse_html(path: Path) -> ParseResult:
    try:
        from bs4 import BeautifulSoup  # type: ignore
        import chardet  # type: ignore

        raw = path.read_bytes()
        detected = chardet.detect(raw)
        encoding = detected.get("encoding") or "utf-8"
        html = raw.decode(encoding, errors="replace")
        soup = BeautifulSoup(html, "lxml")

        for tag in soup(["script", "style", "nav", "footer", "header"]):
            tag.decompose()

        text = soup.get_text(separator="\n", strip=True)
        if not text.strip():
            return ParseResult(error_detail="parse_failed: html file contains no text")
        return ParseResult(text=text)
    except Exception as e:
        log.error("Failed to parse HTML {}: {}", path, e)
        return ParseResult(error_detail=f"parse_failed: html error ({e})")


# ─────────────────────────────────────────────────────────────────────────────
# Plain text / Markdown
# ─────────────────────────────────────────────────────────────────────────────

def _parse_text(path: Path) -> ParseResult:
    try:
        import chardet  # type: ignore

        raw = path.read_bytes()
        detected = chardet.detect(raw)
        encoding = detected.get("encoding") or "utf-8"
        text = raw.decode(encoding, errors="replace")
        if not text.strip():
            return ParseResult(error_detail="parse_failed: text file is empty")
        return ParseResult(text=text)
    except Exception as e:
        log.error("Failed to parse text file {}: {}", path, e)
        return ParseResult(error_detail=f"parse_failed: text error ({e})")


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def _normalize_text(text: str) -> str:
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def parse_file(path: Path) -> ParseResult:
    """
    Parse a document file and return text plus optional error detail.
    """
    suffix = path.suffix.lower()

    if suffix == ".doc":
        return ParseResult(
            error_detail="parse_failed: legacy .doc not supported (convert to .docx)",
        )
    if suffix == ".xls":
        return ParseResult(
            error_detail="parse_failed: legacy .xls not supported (convert to .xlsx)",
        )

    dispatch = {
        ".pdf":  _parse_pdf,
        ".docx": _parse_docx,
        ".xlsx": _parse_xlsx,
        ".html": _parse_html,
        ".htm":  _parse_html,
        ".txt":  _parse_text,
        ".md":   _parse_text,
    }

    parser_fn = dispatch.get(suffix)
    if parser_fn is None:
        log.debug("Unsupported file type: {}", path)
        return ParseResult(error_detail=f"parse_failed: unsupported file type {suffix}")

    log.debug("Parsing {} ({})", path.name, suffix)
    result = parser_fn(path)

    if result.ok:
        return ParseResult(text=_normalize_text(result.text))  # type: ignore[arg-type]

    log.warning("Empty content after parsing: {}", path)
    if result.error_detail:
        return result
    return ParseResult(error_detail="parse_failed: no extractable text")
