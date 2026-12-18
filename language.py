"""Shared language policy for ingestion, retrieval and chat."""

import re

# Korean syllables, jamo, tone marks, enclosed and halfwidth forms.
_KOREAN = re.compile(
    r"[\u1100-\u11ff\u302e-\u302f\u3131-\u318e\u3200-\u321e\u3260-\u327e"
    r"\ua960-\ua97c\uac00-\ud7a3\ud7b0-\ud7c6\ud7cb-\ud7fb\uffa0-\uffdc]"
)


def contains_korean(text: str) -> bool:
    return bool(_KOREAN.search(text))


def without_korean_lines(text: str) -> str:
    if not contains_korean(text):
        return text
    return "\n".join(line for line in text.splitlines() if not contains_korean(line))
