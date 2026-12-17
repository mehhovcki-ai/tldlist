"""Input normalization and validation."""

from __future__ import annotations

import re

from ._exceptions import InvalidInputError

_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def _to_ascii(label: str) -> str:
    """Convert a single IDN label to its xn-- ASCII form when needed."""
    if label.isascii():
        return label
    try:
        return label.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise InvalidInputError(f"Invalid internationalized label: {label!r}") from exc


def _check_label(label: str) -> None:
    if not label or len(label) > 63:
        raise InvalidInputError(f"Invalid domain label: {label!r}")
    if not _LABEL_RE.match(label):
        raise InvalidInputError(f"Invalid domain label: {label!r}")


def normalize_tld(tld: str) -> str:
    """Return a bare lowercase TLD such as ``"best"`` from ``".best"``/``"BEST"``."""
    if not isinstance(tld, str):
        raise InvalidInputError(f"TLD must be a string, got {type(tld).__name__}")
    value = tld.strip().lower()
    value = value.lstrip(".")
    value = value.rstrip(".")
    if not value:
        raise InvalidInputError(f"Invalid TLD: {tld!r}")
    labels = [_to_ascii(part) for part in value.split(".")]
    for label in labels:
        _check_label(label)
    normalized = ".".join(labels)
    if len(normalized) > 253:
        raise InvalidInputError(f"Invalid TLD: {tld!r}")
    return normalized


def normalize_domain(domain: str) -> str:
    """Return a lowercase ASCII (punycode) domain name without a trailing dot."""
    if not isinstance(domain, str):
        raise InvalidInputError(f"Domain must be a string, got {type(domain).__name__}")
    value = domain.strip().lower().rstrip(".")
    if not value or "." not in value:
        raise InvalidInputError(
            f"Invalid domain: {domain!r} (expected something like 'example.com')"
        )
    labels = [_to_ascii(part) for part in value.split(".")]
    if any(not part for part in labels):
        raise InvalidInputError(f"Invalid domain: {domain!r}")
    for label in labels:
        _check_label(label)
    normalized = ".".join(labels)
    if len(normalized) > 253:
        raise InvalidInputError(f"Invalid domain: {domain!r}")
    return normalized


def format_tld(name: str) -> str:
    """Add the leading dot back for display: ``"co.uk"`` -> ``".co.uk"``."""
    return "." + name


def validate_int_option(
    value: object, name: str, *, minimum: int = 0, allow_none: bool = False
) -> int | None:
    """Validate an integer option (``limit``, ``start_at``, ``page_size`` ...)."""
    if value is None and allow_none:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidInputError(f"{name} must be an integer, got {value!r}")
    if value < minimum:
        raise InvalidInputError(f"{name} must be >= {minimum}, got {value}")
    return value
