"""
Document parser — converts any supported file type to plain text.

Supported: .pdf (including scanned PDFs via Tesseract OCR), .docx, .txt, .md,
.xlsx, .html, .htm
Legacy .doc and .xls are detected and reported with clear errors.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from language import without_korean_lines
from ingestion.config import settings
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

# Each engine returns (one text per page — "" for empty pages, error).

def _parse_pdf_plumber(path: Path) -> tuple[list[str], Optional[str]]:
    try:
        import pdfplumber  # type: ignore

        with pdfplumber.open(str(path)) as pdf:
            pages = [
                page.extract_text(x_tolerance=3, y_tolerance=3) or ""
                for page in pdf.pages
            ]
        return pages, None
    except Exception as e:
        return [], f"pdfplumber: {e}"


def _parse_pdf_pypdf2(path: Path) -> tuple[list[str], Optional[str]]:
    try:
        import PyPDF2  # type: ignore

        with open(path, "rb") as f:
            reader = PyPDF2.PdfReader(f)
            if reader.is_encrypted:
                try:
                    reader.decrypt("")
                except Exception:
                    return [], "pypdf2: encrypted PDF (password required)"
            pages = [page.extract_text() or "" for page in reader.pages]
        return pages, None
    except Exception as e:
        return [], f"pypdf2: {e}"


def _parse_pdf_pymupdf(path: Path) -> tuple[list[str], Optional[str]]:
    try:
        import fitz  # type: ignore  # pymupdf

        with fitz.open(str(path)) as doc:
            if doc.is_encrypted and not doc.authenticate(""):
                return [], "pymupdf: encrypted PDF (password required)"
            pages = [page.get_text("text") or "" for page in doc]
        return pages, None
    except Exception as e:
        return [], f"pymupdf: {e}"


def _ocr_sparse_pages(path: Path, pages: list[str], errors: list[str]) -> list[str]:
    """OCR pages whose text layer is missing or too short (scanned pages)."""
    from ingestion import ocr

    if not pages:
        try:
            pages = [""] * ocr.pdf_page_count(path)
        except Exception as e:
            errors.append(f"ocr: cannot open PDF ({e})")
            return pages

    min_chars = settings.ocr_min_page_chars
    sparse = [i for i, t in enumerate(pages) if len(t.strip()) < min_chars]
    if not sparse:
        return pages
    available, reason = ocr.ocr_available()
    if not available:
        if not any(t.strip() for t in pages):
            errors.append(f"scanned PDF but {reason}")
        else:
            log.warning("PDF {}: {} page(s) look scanned but {}", path.name, len(sparse), reason)
        return pages

    log.info("PDF {}: running OCR on {} of {} page(s)", path.name, len(sparse), len(pages))
    ocr_texts, ocr_errors = ocr.ocr_pdf_pages(path, sparse)
    for err in ocr_errors:
        log.warning("PDF {}: OCR {}", path.name, err)
    if ocr_errors and not ocr_texts:
        errors.append("ocr: " + "; ".join(ocr_errors[:3]))

    merged = list(pages)
    for idx, text in ocr_texts.items():
        if len(text.strip()) > len(merged[idx].strip()):
            merged[idx] = text
    return merged


def _parse_pdf(path: Path) -> ParseResult:
    """
    Extract the text layer with pdfplumber, PyPDF2, then PyMuPDF (first engine
    that yields any text wins), then OCR any scanned / text-less pages.
    """
    engines: list[tuple[str, Callable[[Path], tuple[list[str], Optional[str]]]]] = [
        ("pdfplumber", _parse_pdf_plumber),
        ("pypdf2", _parse_pdf_pypdf2),
        ("pymupdf", _parse_pdf_pymupdf),
    ]
    errors: list[str] = []
    pages: list[str] = []

    for name, engine in engines:
        engine_pages, err = engine(path)
        if any(t.strip() for t in engine_pages):
            if name != "pdfplumber":
                log.info("PDF {}: extracted text via {}", path.name, name)
            pages = engine_pages
            break
        if err:
            errors.append(err)
            log.debug("PDF {}: {} failed — {}", path.name, name, err)
        else:
            errors.append(f"{name}: returned empty text")
        if engine_pages and not pages:
            pages = engine_pages  # keep page count for OCR

    pages = [without_korean_lines(t) for t in _ocr_sparse_pages(path, pages, errors)]

    text = "\n\n".join(
        f"[Page {i + 1}]\n{t.strip()}" for i, t in enumerate(pages) if t.strip()
    )
    if text:
        return ParseResult(text=text)

    detail = "; ".join(errors) if errors else "all parsers returned empty text"
    return ParseResult(
        error_detail=f"parse_failed: no text from text layer or OCR ({detail})",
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

def _decode_text(raw: bytes) -> str:
    # Short UTF-8 samples can confuse statistical encoding detection.
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        import chardet

        return raw.decode(chardet.detect(raw)["encoding"] or "utf-8", errors="replace")


def _parse_html(path: Path) -> ParseResult:
    try:
        from bs4 import BeautifulSoup  # type: ignore
        html = _decode_text(path.read_bytes())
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
        text = _decode_text(path.read_bytes())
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
        text = without_korean_lines(result.text or "")
        if not text.strip():
            return ParseResult(error_detail="unsupported_language: Korean")
        return ParseResult(text=_normalize_text(text))

    log.warning("Empty content after parsing: {}", path)
    if result.error_detail:
        return result
    return ParseResult(error_detail="parse_failed: no extractable text")
