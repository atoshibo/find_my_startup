from __future__ import annotations

from typing import Optional


PLACEHOLDER_TOKENS = ("your_", "placeholder", "changeme", "example")


def clean_api_key(raw_value: Optional[str]) -> Optional[str]:
    """
    Normalize API key strings by stripping whitespace and discarding obvious placeholders.
    Returns None when the provided value should be treated as “unset”.
    """
    if not raw_value:
        return None

    cleaned = raw_value.strip()
    if not cleaned:
        return None

    lowered = cleaned.lower()
    if any(token in lowered for token in PLACEHOLDER_TOKENS):
        return None

    return cleaned

