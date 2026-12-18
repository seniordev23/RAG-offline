"""
Offline GPU OCR for scanned PDF pages with Tesseract fallback.

PyMuPDF renders pages. In auto mode Tesseract OSD helps route pages to
RapidOCR or the installed Tesseract language packs.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from typing import Optional

from ingestion import gpu_ocr
from ingestion.config import settings
from ingestion.logging_setup import get_logger

log = get_logger("indexing")

_WINDOWS_DEFAULT_PATHS = (
    Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
)

_CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

# Tesseract OSD script name -> language packs to use (filtered by what is installed).
# "eng" is appended for non-Latin scripts because scans often mix in English.
_SCRIPT_LANGS: dict[str, list[str]] = {
    "Arabic":     ["ara", "fas", "urd"],
    "Armenian":   ["hye"],
    "Bengali":    ["ben", "asm"],
    "Cyrillic":   ["rus", "ukr", "bul", "srp"],
    "Devanagari": ["hin", "mar", "nep"],
    "Ethiopic":   ["amh"],
    "Georgian":   ["kat"],
    "Greek":      ["ell"],
    "Gujarati":   ["guj"],
    "Gurmukhi":   ["pan"],
    "Han":        ["chi_sim", "chi_tra"],
    "Hebrew":     ["heb"],
    "Japanese":   ["jpn"],
    "Kannada":    ["kan"],
    "Katakana":   ["jpn"],
    "Hiragana":   ["jpn"],
    "Khmer":      ["khm"],
    "Lao":        ["lao"],
    "Malayalam":  ["mal"],
    "Myanmar":    ["mya"],
    "Oriya":      ["ori"],
    "Sinhala":    ["sin"],
    "Tamil":      ["tam"],
    "Telugu":     ["tel"],
    "Thai":       ["tha"],
    "Tibetan":    ["bod"],
}


# ─────────────────────────────────────────────────────────────────────────────
# Tesseract discovery
# ─────────────────────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def tesseract_cmd() -> Optional[str]:
    """Return the tesseract executable path, or None if not installed."""
    configured = (settings.tesseract_cmd or "").strip()
    if configured:
        return configured if Path(configured).is_file() else None
    found = shutil.which("tesseract")
    if found:
        return found
    if sys.platform == "win32":
        for p in _WINDOWS_DEFAULT_PATHS:
            if p.is_file():
                return str(p)
    return None


def _run(args: list[str], image_png: bytes) -> tuple[int, str, str]:
    cmd = tesseract_cmd()
    assert cmd is not None
    proc = subprocess.run(
        [cmd, "stdin", "stdout", *args],
        input=image_png,
        capture_output=True,
        timeout=settings.ocr_timeout_s,
        creationflags=_CREATE_NO_WINDOW,
    )
    return (
        proc.returncode,
        proc.stdout.decode("utf-8", errors="replace"),
        proc.stderr.decode("utf-8", errors="replace"),
    )


@lru_cache(maxsize=1)
def installed_languages() -> frozenset[str]:
    cmd = tesseract_cmd()
    if not cmd:
        return frozenset()
    try:
        proc = subprocess.run(
            [cmd, "--list-langs"],
            capture_output=True,
            timeout=30,
            creationflags=_CREATE_NO_WINDOW,
        )
        lines = proc.stdout.decode("utf-8", errors="replace").splitlines()
        # First line is a header: 'List of available languages in "...":'
        langs = {ln.strip().replace("\\", "/") for ln in lines[1:] if ln.strip()}
        return frozenset(langs)
    except Exception as e:
        log.warning("OCR: could not list Tesseract languages: {}", e)
        return frozenset()


def _filter_installed(langs: list[str]) -> list[str]:
    available = installed_languages()
    out: list[str] = []
    for lang in langs:
        if lang.split("/")[-1].lower() in {"kor", "kor_vert", "korean", "hangul", "hangul_vert"}:
            continue
        if lang in available and lang not in out:
            out.append(lang)
    return out


@lru_cache(maxsize=1)
def _latin_langs() -> str:
    wanted = [l for l in settings.ocr_latin_languages.split("+") if l.strip()]
    langs = _filter_installed([l.strip() for l in wanted]) or _filter_installed(["eng"])
    return "+".join(langs) or "eng"


@lru_cache(maxsize=1)
def _fixed_langs() -> str:
    """Languages from OCR_LANGUAGES when it is not 'auto' (missing ones dropped)."""
    wanted = [l.strip() for l in settings.ocr_languages.split("+") if l.strip()]
    langs = _filter_installed(wanted)
    missing = [l for l in wanted if l not in langs]
    if missing:
        log.warning("OCR: language packs not installed, skipping: {}", ", ".join(missing))
    return "+".join(langs) or "eng"


@lru_cache(maxsize=64)
def _langs_for_script(script: str) -> str:
    if script in ("Latin", "", "Common"):
        return _latin_langs()
    langs = _filter_installed(_SCRIPT_LANGS.get(script, []))
    if not langs:
        # Generic script model, e.g. script/Cyrillic
        langs = _filter_installed([f"script/{script}"])
    if not langs:
        log.debug("OCR: no language pack for script {}, using Latin set", script)
        return _latin_langs()
    if "eng" in installed_languages():
        langs.append("eng")
    return "+".join(langs)


def ocr_available() -> tuple[bool, str]:
    """(available, reason) — reason explains why OCR cannot run."""
    if not settings.ocr_enabled:
        return False, "OCR disabled (OCR_ENABLED=false)"
    if not tesseract_cmd() and gpu_ocr.get_engine() is None:
        return False, "GPU OCR unavailable and Tesseract not found (install it or set TESSERACT_CMD)"
    return True, ""


# ─────────────────────────────────────────────────────────────────────────────
# Page OCR
# ─────────────────────────────────────────────────────────────────────────────

_SCRIPT_RE = re.compile(r"^Script:\s*(\S+)", re.MULTILINE)
_SCRIPT_CONF_RE = re.compile(r"^Script confidence:\s*([\d.]+)", re.MULTILINE)


def _detect_script(image_png: bytes) -> str:
    """Return the dominant script on the page via Tesseract OSD ('' if unknown)."""
    if "osd" not in installed_languages():
        return ""
    try:
        code, out, err = _run(["--psm", "0", "-l", "osd", "--dpi", str(settings.ocr_dpi)], image_png)
    except subprocess.TimeoutExpired:
        return ""
    text = out + "\n" + err  # OSD info may land on either stream
    m = _SCRIPT_RE.search(text)
    if not m:
        return ""
    conf = _SCRIPT_CONF_RE.search(text)
    if conf and float(conf.group(1)) < 0.5:
        return ""
    return m.group(1)


def _ocr_with_confidence(image_png: bytes, langs: str, psm: str) -> tuple[str, float]:
    """OCR via TSV output; returns (text, mean word confidence 0-100)."""
    code, out, _ = _run(
        ["-l", langs, "--psm", psm, "--dpi", str(settings.ocr_dpi), "tsv"], image_png
    )
    if code != 0:
        return "", 0.0
    lines: dict[tuple[int, int, int], list[str]] = {}
    confs: list[float] = []
    for row in out.splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12 or cols[0] != "5":  # level 5 = word
            continue
        word = cols[11].strip()
        try:
            conf = float(cols[10])
        except ValueError:
            continue
        if not word or conf < 0:
            continue
        confs.append(conf)
        key = (int(cols[2]), int(cols[3]), int(cols[4]))  # block, paragraph, line
        lines.setdefault(key, []).append(word)
    text_lines: list[str] = []
    prev_par: Optional[tuple[int, int]] = None
    for key in sorted(lines):
        if prev_par is not None and key[:2] != prev_par:
            text_lines.append("")
        text_lines.append(" ".join(lines[key]))
        prev_par = key[:2]
    mean = sum(confs) / len(confs) if confs else 0.0
    return "\n".join(text_lines), mean


def _ocr_unknown_script(image_png: bytes, psm: str) -> tuple[str, str, str]:
    """
    OSD could not decide (usually a page with little text): OCR with candidate
    script language sets and keep the most confident result.
    Returns (text, script, langs).
    """
    candidates = ["Latin"] + [
        s.strip() for s in settings.ocr_fallback_scripts.split(",") if s.strip()
    ]
    best = ("", "", "", -1.0)
    tried: set[str] = set()
    for script in candidates:
        if script in {"Korean", "Hangul"}:
            continue
        langs = _langs_for_script(script)
        if langs in tried:
            continue
        tried.add(langs)
        text, conf = _ocr_with_confidence(image_png, langs, psm)
        if conf > best[3]:
            best = (text, script, langs, conf)
        if conf >= 85:  # clearly right — stop early
            break
    return best[0], best[1], best[2]


def ocr_image(image_png: bytes) -> tuple[str, Optional[str]]:
    """OCR one rendered page. Returns (text, error)."""
    psm = "1" if "osd" in installed_languages() else "3"  # 1 = auto-rotate pages

    if settings.ocr_languages.strip().lower() == "auto":
        script = _detect_script(image_png)
        if not script:
            try:
                text, script, langs = _ocr_unknown_script(image_png, psm)
            except subprocess.TimeoutExpired:
                return "", f"tesseract timed out after {settings.ocr_timeout_s}s"
            log.debug("OCR page (fallback): script={} langs={} chars={}", script, langs, len(text))
            return text, None
        if script in {"Korean", "Hangul"}:
            return "", "unsupported_language: Korean"
        langs = _langs_for_script(script)
    else:
        script, langs = "", _fixed_langs()

    try:
        code, out, err = _run(["-l", langs, "--psm", psm, "--dpi", str(settings.ocr_dpi)], image_png)
    except subprocess.TimeoutExpired:
        return "", f"tesseract timed out after {settings.ocr_timeout_s}s"
    if code != 0:
        return "", f"tesseract exit {code}: {err.strip()[:200]}"
    log.debug("OCR page: script={} langs={} chars={}", script or "-", langs, len(out.strip()))
    return out, None


def _gpu_page(engine, page) -> tuple[str, Optional[str]]:
    import fitz

    png = page.get_pixmap(dpi=settings.ocr_gpu_dpi, colorspace=fitz.csGRAY).tobytes("png")
    if settings.ocr_languages.strip().lower() == "auto":
        script = _detect_script(png)
        if script in {"Korean", "Hangul"}:
            return "", "unsupported_language: Korean"
        if script not in {"", "Han", "Latin", "Japanese", "Hiragana", "Katakana"} and tesseract_cmd():
            return "", None
    return gpu_ocr.recognize(engine, png), None


def ocr_pdf_pages(path: Path, page_indexes: list[int]) -> tuple[dict[int, str], list[str]]:
    """
    OCR the given 0-based pages of a PDF.

    Returns ({page_index: text}, errors).
    """
    import fitz  # type: ignore  # pymupdf

    results: dict[int, str] = {}
    errors: list[str] = []
    # Explicit Tesseract language packs must still be honored.
    auto = settings.ocr_languages.strip().lower() == "auto"
    engine = gpu_ocr.get_engine() if auto or not tesseract_cmd() else None
    gpu_pages = 0
    zoom = settings.ocr_dpi / 72.0
    with fitz.open(str(path)) as doc:
        if doc.is_encrypted and not doc.authenticate(""):
            return {}, ["ocr: encrypted PDF (password required)"]
        for idx in page_indexes:
            if idx >= doc.page_count:
                continue
            try:
                page = doc[idx]
                if engine is not None:
                    try:
                        text, err = _gpu_page(engine, page)
                        if err:
                            errors.append(f"page {idx + 1}: {err}")
                            continue
                        if text:
                            results[idx] = text
                            gpu_pages += 1
                            continue
                    except Exception as exc:
                        log.warning("GPU OCR failed on page {}, using Tesseract: {}", idx + 1, exc)
                        engine = None
                        gpu_ocr.get_engine.cache_clear()
                if not tesseract_cmd():
                    errors.append(f"page {idx + 1}: no usable GPU result and Tesseract unavailable")
                    continue
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csGRAY)
                text, err = ocr_image(pix.tobytes("png"))
            except Exception as e:
                text, err = "", f"ocr page {idx + 1}: {e}"
            if err:
                errors.append(f"page {idx + 1}: {err}")
            if text.strip():
                results[idx] = text
    log.info("OCR {}: {} GPU pages, {} Tesseract pages", path.name, gpu_pages, len(results) - gpu_pages)
    return results, errors


def pdf_page_count(path: Path) -> int:
    import fitz  # type: ignore

    with fitz.open(str(path)) as doc:
        return doc.page_count
