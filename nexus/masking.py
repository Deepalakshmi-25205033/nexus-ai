"""Mask secrets and personal data before display, storage, or model calls."""

import re
from typing import Dict, Tuple


MaskResult = Tuple[str, Dict[str, int]]

_PATTERNS = (
    (
        "secret",
        re.compile(
            r"(?i)\b(api[_-]?key|password|passwd|secret|token|authorization)\b\s*[:=]\s*\S+"
        ),
        "[REDACTED_SECRET]",
    ),
    (
        "secret",
        re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]+"),
        "Bearer [REDACTED_SECRET]",
    ),
    (
        "secret",
        re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}\b"),
        "[REDACTED_SECRET]",
    ),
    (
        "secret",
        re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"),
        "[REDACTED_SECRET]",
    ),
    (
        "secret",
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        "[REDACTED_SECRET]",
    ),
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    (
        "phone",
        re.compile(r"\+\d{1,3}[\s.-]\d{3}[\s.-]\d{3}[\s.-]\d{4}\b"),
        "[REDACTED_PHONE]",
    ),
    (
        "phone",
        re.compile(r"\b\d{3}-\d{3}-\d{4}\b"),
        "[REDACTED_PHONE]",
    ),
    (
        "name",
        re.compile(
            r"(?i)\b(?:contact_name|operator_name|employee_name|user_name)\s*[:=]\s*"
            r"[A-Za-z]+(?:\s+[A-Za-z]+){0,2}"
        ),
        "[REDACTED_NAME]",
    ),
)


def empty_counts():
    return {"secret": 0, "email": 0, "phone": 0, "name": 0}


def merge_counts(*maps):
    merged = empty_counts()
    for item in maps:
        for key, value in item.items():
            merged[key] = merged.get(key, 0) + int(value)
    return merged


def mask_text(value):
    """Replace secrets and personal data. Operational words are left intact."""
    text = "" if value is None else str(value)
    counts = empty_counts()
    for category, pattern, replacement in _PATTERNS:
        text, found = pattern.subn(replacement, text)
        counts[category] += found
    return text, counts


def mask_mapping(value):
    """Mask every string in a nested dict or list."""
    counts = empty_counts()

    def _walk(node):
        nonlocal counts
        if isinstance(node, dict):
            masked = {}
            for key, item in node.items():
                masked[key] = _walk(item)
            return masked
        if isinstance(node, list):
            return [_walk(item) for item in node]
        if isinstance(node, str):
            masked, found = mask_text(node)
            counts = merge_counts(counts, found)
            return masked
        return node

    return _walk(value), counts
