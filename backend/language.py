"""Question validation shared by both chat response modes."""

from language import contains_korean


def get_language_validation_error(text: str) -> str | None:
    if contains_korean(text):
        return "Korean is not supported. Please ask in another language."
    return None
