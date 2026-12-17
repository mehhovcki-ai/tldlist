"""Helpers for reading Next.js RSC "flight" payloads embedded in tld-list.com pages.

tld-list.com is a Next.js App Router app.  Each server-rendered page embeds its
component props as a stream of ``self.__next_f.push([1, "..."])`` script chunks.
Those props contain clean, structured data (stats history, market share,
registrar tables, promo lists, ...) which is much easier to consume than the
rendered HTML.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

_PUSH = "self.__next_f.push([1,"


def parse_iso_datetime(value: Any) -> datetime | None:
    """Parse ISO date/datetime strings from flight data (handles the ``$D`` prefix)."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text.startswith("$D"):
        text = text[2:]
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def extract_flight(html: str) -> str:
    """Concatenate all decoded flight chunks from a page's HTML."""
    parts: list[str] = []
    pos = 0
    while True:
        start = html.find(_PUSH, pos)
        if start == -1:
            break
        quote = start + len(_PUSH)
        if quote >= len(html) or html[quote] != '"':
            pos = quote
            continue
        k = quote + 1
        escaped = False
        closed = False
        while k < len(html):
            ch = html[k]
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                closed = True
                break
            k += 1
        if not closed:
            break
        literal = html[quote : k + 1]
        try:
            parts.append(json.loads(literal))
        except json.JSONDecodeError:
            pass
        pos = k + 1
    return "".join(parts)


def decode_json_after(text: str, marker: str) -> tuple[Any, int] | None:
    """Find ``marker`` in ``text`` and JSON-decode the value starting right after it.

    ``marker`` is the exact prefix that precedes the JSON value (for example
    ``'"initialRegistrars":'`` or ``'{"promos":'``).  Returns ``(value, end)`` or
    ``None`` when the marker is missing or not followed by valid JSON.
    """
    index = text.find(marker)
    if index == -1:
        return None
    start = index + len(marker)
    if marker.startswith("{") or marker.startswith("["):
        start = index
    try:
        value, end = json.JSONDecoder().raw_decode(text, start)
    except json.JSONDecodeError:
        return None
    return value, end


def search_data(html: str, marker: str) -> Any:
    """Decode a JSON value from a page's flight payload; return None if absent."""
    found = decode_json_after(extract_flight(html), marker)
    return found[0] if found is not None else None


_REF_RE = re.compile(r"^\$[0-9a-fA-F]+:(.+)$")


def _lookup_path(root: Any, parts: list[str]) -> Any:
    current = root
    for part in parts:
        if isinstance(current, dict):
            if part not in current:
                return None
            current = current[part]
        elif isinstance(current, list):
            try:
                index = int(part)
            except ValueError:
                return None
            if index < 0 or index >= len(current):
                return None
            current = current[index]
        else:
            return None
    return current


def resolve_flight_refs(value: Any, root: Any, _depth: int = 0) -> Any:
    """Resolve React-flight back-references such as ``"$1:data:rows:0:register:terms"``.

    Flight payloads replace repeated objects with a path into an earlier chunk.
    tld-list.com's ``getRegistrarTlds`` action uses these for repeated
    ``terms`` / ``notes`` / ``freeFeatures`` values.  Unresolvable references are
    left untouched.
    """
    if _depth > 20:
        return value
    if isinstance(value, str):
        match = _REF_RE.match(value)
        if match is None:
            return value
        target = _lookup_path(root, match.group(1).split(":"))
        if target is None or target is value:
            return value
        return resolve_flight_refs(target, root, _depth + 1)
    if isinstance(value, list):
        return [resolve_flight_refs(item, root, _depth) for item in value]
    if isinstance(value, dict):
        return {
            key: resolve_flight_refs(item, root, _depth)
            for key, item in value.items()
        }
    return value
