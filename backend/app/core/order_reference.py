import re

_ORD_EXTRACT_RE = re.compile(r"\bORD-\d+\b", re.IGNORECASE)
_VALID_EXPLICIT_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{1,63}$")


def normalize_order_reference(value: str | None) -> str | None:
    """
    Validate and normalize an explicitly supplied order reference.
    Blank/whitespace values collapse to None so message extraction can run as fallback.
    """
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if not _VALID_EXPLICIT_REF_RE.match(cleaned):
        raise ValueError(
            "Order reference must be 2-64 characters and contain only letters, digits, hyphens, underscores, or periods."
        )
    if _ORD_EXTRACT_RE.fullmatch(cleaned):
        return cleaned.upper()
    return cleaned.upper()


def extract_order_reference(*texts: str | None) -> str | None:
    """
    Extract an order reference matching ORD-<digits> (case-insensitive) from customer text
    and normalize it to uppercase. Returns None when no matching reference is present.
    """
    for text in texts:
        if not text:
            continue
        match = _ORD_EXTRACT_RE.search(text)
        if match:
            return match.group(0).upper()
    return None
