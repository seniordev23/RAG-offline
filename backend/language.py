"""
English-only validation for chat questions.

Rejects non-Latin scripts immediately and uses langdetect on longer Latin text.
"""

from __future__ import annotations

import re

from langdetect import LangDetectException, detect

NON_ENGLISH_SCRIPT_RE = re.compile(
    r"[\u0370-\u03FF"  # Greek
    r"\u0400-\u04FF"  # Cyrillic
    r"\u0590-\u05FF"  # Hebrew
    r"\u0600-\u06FF"  # Arabic
    r"\u0900-\u097F"  # Devanagari
    r"\u0E00-\u0E7F"  # Thai
    r"\u1100-\u11FF"  # Hangul Jamo
    r"\u3040-\u309F"  # Hiragana
    r"\u30A0-\u30FF"  # Katakana
    r"\u4E00-\u9FFF"  # CJK Unified
    r"\uAC00-\uD7AF"  # Hangul Syllables
    r"]"
)

ENGLISH_ONLY_MESSAGE = (
    "Please ask your question in English only. "
    "This assistant accepts English questions and responds in English."
)

_MIN_DETECT_ALPHA = 12


def get_english_validation_error(text: str) -> str | None:
    """Return an error message if *text* is not English, else None."""
    stripped = (text or "").strip()
    if not stripped:
        return None

    if NON_ENGLISH_SCRIPT_RE.search(stripped):
        return ENGLISH_ONLY_MESSAGE

    alpha_count = sum(1 for c in stripped if c.isalpha())
    if alpha_count < _MIN_DETECT_ALPHA:
        return None

    try:
        if detect(stripped) != "en":
            return ENGLISH_ONLY_MESSAGE
    except LangDetectException:
        return None

    return None
