"""Individual registrar pages (https://tld-list.com/registrars/<slug>)."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from ._client import BASE_URL, _client
from ._directory import _parse_promo
from ._exceptions import (
    InvalidInputError,
    NotFoundError,
    RegistrarNotFoundError,
    TldListError,
)
from ._flight import decode_json_after, extract_flight
from ._models import (
    PromoCode,
    RegistrarInfo,
    RegistrarPrice,
    RegistrarTld,
)
from ._rates import _parse_registrar_price
from ._tld_info import _cents, _clean, _kv_rows, _scope_for
from ._validation import format_tld, validate_int_option

_PAGE_SIZE = 500
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")

_STAT_LABELS = {
    "Total TLDs": "total_tlds",
    "Cheapest Registration": "cheapest_registration_count",
    "Cheapest Renewal": "cheapest_renewal_count",
    "Cheapest Transfer": "cheapest_transfer_count",
}


def _normalize_registrar(value: str) -> str:
    """Return a URL slug from a slug, registrar id, or full tld-list.com URL."""
    if not isinstance(value, str):
        raise InvalidInputError(
            f"Registrar must be a string, got {type(value).__name__}"
        )
    text = value.strip().lower()
    if not text:
        raise InvalidInputError("Registrar slug cannot be empty")
    if text.startswith(("http://", "https://")):
        parts = [part for part in urlparse(text).path.split("/") if part]
        if len(parts) >= 2 and parts[0] == "registrars":
            text = parts[1]
        elif len(parts) >= 1:
            text = parts[0]
        else:
            raise InvalidInputError(f"Invalid registrar URL: {value!r}")
    text = text.strip("/")
    if not _SLUG_RE.match(text):
        raise InvalidInputError(f"Invalid registrar: {value!r}")
    return text


def _decode_cfemail(encoded: str | None) -> str | None:
    """Decode Cloudflare's email obfuscation (data-cfemail attribute)."""
    if not isinstance(encoded, str) or len(encoded) < 4:
        return None
    try:
        raw = bytes.fromhex(encoded)
    except ValueError:
        return None
    key = raw[0]
    try:
        return bytes(byte ^ key for byte in raw[1:]).decode("utf-8")
    except UnicodeDecodeError:
        return None


def _deobfuscate_emails(soup: BeautifulSoup) -> None:
    for element in soup.select("[data-cfemail]"):
        decoded = _decode_cfemail(element.get("data-cfemail"))
        if decoded:
            element.string = decoded


def _parse_int_text(text: str) -> int | None:
    match = re.search(r"-?\d[\d,]*", text)
    if not match:
        return None
    try:
        return int(match.group().replace(",", ""))
    except ValueError:
        return None


def _parse_stats(soup: BeautifulSoup) -> dict[str, int | None]:
    stats: dict[str, int | None] = {field: None for field in _STAT_LABELS.values()}
    for span in soup.find_all("span"):
        label = _clean(span.get_text(" ", strip=True))
        field = _STAT_LABELS.get(label)
        if field is None or stats[field] is not None:
            continue
        previous = span.find_previous_sibling("span")
        if previous is None:
            continue
        value = _parse_int_text(previous.get_text(" ", strip=True))
        if value is not None:
            stats[field] = value
    return stats


def _parse_flight_updated_at(flight: str) -> datetime | None:
    match = re.search(r'"updatedAt":([0-9]+(?:\.[0-9]+)?)', flight)
    if match is None:
        return None
    try:
        return datetime.fromtimestamp(
            float(match.group(1)) / 1000.0, tz=timezone.utc
        )
    except (ValueError, OverflowError, OSError):
        return None


def parse_registrar_page(slug: str, html: str) -> RegistrarInfo:
    """Parse a ``/registrars/<slug>`` page (header, stats, profile, about tab)."""
    soup = BeautifulSoup(html, "html.parser")
    _deobfuscate_emails(soup)
    flight = extract_flight(html)

    canonical = re.search(
        r'<link[^>]+rel="canonical"[^>]+href="https?://tld-list\.com/registrars/([^"/?#]+)',
        html,
    )
    canonical_slug = canonical.group(1) if canonical else slug

    id_match = re.search(
        r'"registrarId":"([^"]+)","registrarName":"([^"]+)"', flight
    )
    if id_match:
        registrar_id = id_match.group(1)
        registrar_name = id_match.group(2)
    else:
        registrar_id = ""
        registrar_name = ""

    heading = soup.find("h1")
    headline = _clean(heading.get_text(" ", strip=True)) if heading else ""
    tagline = ""
    if heading is not None:
        sibling = heading.find_next_sibling("p")
        if sibling is not None:
            tagline = _clean(sibling.get_text(" ", strip=True))
    if not registrar_name:
        registrar_name = headline.replace(" domains", "").strip() or canonical_slug

    profile: dict[str, str] = {}
    about = ""
    for h2 in soup.find_all("h2"):
        title = _clean(h2.get_text(" ", strip=True))
        lowered = title.lower()
        if lowered.endswith(" information"):
            scope = _scope_for(h2)
            if scope is None:
                continue
            for label, (value, _desc) in _kv_rows(scope).items():
                if value:
                    profile[label] = value
        elif lowered.startswith("about "):
            scope = _scope_for(h2)
            if scope is None:
                continue
            paragraphs = [
                _clean(paragraph.get_text(" ", strip=True))
                for paragraph in scope.find_all("p")
            ]
            paragraphs = [text for text in paragraphs if text]
            if paragraphs:
                about = "\n\n".join(paragraphs)
            else:
                about = _clean(scope.get_text(" ", strip=True))

    stats = _parse_stats(soup)
    return RegistrarInfo(
        id=registrar_id,
        slug=canonical_slug,
        name=registrar_name,
        url=f"{BASE_URL}/registrars/{canonical_slug}",
        headline=headline,
        tagline=tagline,
        prices_updated_at=_parse_flight_updated_at(flight),
        total_tlds=stats["total_tlds"],
        cheapest_registration_count=stats["cheapest_registration_count"],
        cheapest_renewal_count=stats["cheapest_renewal_count"],
        cheapest_transfer_count=stats["cheapest_transfer_count"],
        profile=profile,
        about=about,
    )


# ---------------------------------------------------------------------------
# Registrar TLD price table (getRegistrarTlds action)
# ---------------------------------------------------------------------------


def _own_price(
    raw: Any,
    registrar_name: str,
    registrar_id: str,
    default_type: str,
) -> RegistrarPrice | None:
    if not isinstance(raw, dict):
        return None
    price = _cents(raw.get("price"))
    if price is None:
        return None
    price_type = raw.get("priceType") or default_type
    free_features = tuple(
        str(item.get("name"))
        for item in raw.get("freeFeatures") or ()
        if isinstance(item, dict) and item.get("name")
    )
    return RegistrarPrice(
        registrar=registrar_name or registrar_id,
        price=price,
        price_type=str(price_type),
        regular_price=_cents(raw.get("priceorig")),
        promo_code=raw.get("promo") or None,
        registrar_id=registrar_id or None,
        terms=raw.get("terms") or None,
        free_features=free_features,
        notes=raw.get("notes") or None,
    )


def parse_registrar_tld(
    raw: Any, registrar_name: str = "", registrar_id: str = ""
) -> RegistrarTld | None:
    """Parse one row from the registrar's TLD price table."""
    if not isinstance(raw, dict):
        return None
    name = raw.get("name")
    if not name:
        return None
    clicks = raw.get("clicks")
    whois_supported = raw.get("whoisPrivacy")
    dnssec = raw.get("dnssecSupported")
    return RegistrarTld(
        tld=format_tld(str(name).strip().lower().lstrip(".")),
        registration=_own_price(
            raw.get("register"), registrar_name, registrar_id, "register"
        ),
        renewal=_own_price(
            raw.get("renewal"), registrar_name, registrar_id, "renewal"
        ),
        transfer=_own_price(
            raw.get("transfer"), registrar_name, registrar_id, "transfer"
        ),
        whois_privacy=_own_price(
            raw.get("whoisPrivacyPrice"),
            registrar_name,
            registrar_id,
            "whois-privacy",
        ),
        cheapest_registration=_parse_registrar_price(
            raw.get("cheapRegister"), "register"
        ),
        cheapest_renewal=_parse_registrar_price(raw.get("cheapRenewal"), "renewal"),
        cheapest_transfer=_parse_registrar_price(
            raw.get("cheapTransfer"), "transfer"
        ),
        popularity=(
            clicks
            if isinstance(clicks, int) and not isinstance(clicks, bool)
            else None
        ),
        whois_privacy_supported=(
            whois_supported if isinstance(whois_supported, bool) else None
        ),
        dnssec_supported=dnssec if isinstance(dnssec, bool) else None,
    )


def _fetch_registrar_tlds(
    registrar_id: str,
    registrar_name: str = "",
    limit: int | None = None,
    start_at: int = 0,
) -> list[RegistrarTld]:
    limit_value = validate_int_option(limit, "limit", minimum=0, allow_none=True)
    offset = validate_int_option(start_at, "start_at", minimum=0)
    if limit_value == 0:
        return []
    tlds: list[RegistrarTld] = []
    total: int | None = None
    while True:
        remaining = None if limit_value is None else limit_value - len(tlds)
        if remaining is not None and remaining <= 0:
            break
        want = _PAGE_SIZE if remaining is None else min(_PAGE_SIZE, remaining)
        data = _client.call_action(
            "getRegistrarTlds",
            [
                {
                    "registrarId": registrar_id,
                    "limit": want,
                    "startAt": offset,
                    "sortBy": "clicks",
                    "sortDesc": True,
                    "filters": {},
                }
            ],
        )
        rows = data.get("rows") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            rows = []
        count = data.get("totalCount") if isinstance(data, dict) else None
        if isinstance(count, int) and not isinstance(count, bool):
            total = count
        for row in rows:
            parsed = parse_registrar_tld(row, registrar_name, registrar_id)
            if parsed is not None:
                tlds.append(parsed)
        offset += len(rows)
        if (
            not rows
            or len(rows) < want
            or (total is not None and offset >= total)
        ):
            break
    return tlds


def registrarTlds(
    registrar: str,
    limit: int | None = None,
    start_at: int = 0,
) -> list[RegistrarTld]:
    """Return the TLDs a registrar offers, with its prices and the cheapest rivals.

    Accepts a registrar slug (``"123-reg"``), id (``"123reg"``) or profile URL.
    ``limit`` caps how many TLDs are returned (most popular first) and
    ``start_at`` skips that many rows.

    Raises :class:`RegistrarNotFoundError` if the registrar does not exist.
    """
    value = _normalize_registrar(registrar)
    limit_value = validate_int_option(limit, "limit", minimum=0, allow_none=True)
    offset = validate_int_option(start_at, "start_at", minimum=0)
    if limit_value == 0:
        return []
    tlds = _fetch_registrar_tlds(value, limit=limit_value, start_at=offset)
    if tlds:
        return tlds
    # URL slugs can differ from the internal registrar id (e.g. "123-reg" -> "123reg").
    try:
        html = _client.get_html(f"/registrars/{value}")
    except NotFoundError as exc:
        raise RegistrarNotFoundError(
            f"Registrar {value!r} was not found on tld-list.com"
        ) from exc
    info = parse_registrar_page(value, html)
    if info.id and info.id != value:
        tlds = _fetch_registrar_tlds(
            info.id, info.name, limit=limit_value, start_at=offset
        )
    return tlds


# ---------------------------------------------------------------------------
# Registrar info
# ---------------------------------------------------------------------------


def _fetch_registrar_promos(slug: str) -> tuple[PromoCode, ...]:
    try:
        html = _client.get_html(f"/registrars/{slug}/promos")
    except NotFoundError:
        return ()
    found = decode_json_after(extract_flight(html), '{"promos":[')
    raw_list = found[0].get("promos") if found is not None else None
    if not isinstance(raw_list, list):
        return ()
    promos: list[PromoCode] = []
    for row in raw_list:
        if not isinstance(row, dict):
            continue
        promo = _parse_promo(row)
        if promo is not None:
            promos.append(promo)
    return tuple(promos)


def _fetch_visit_url(registrar_id: str) -> str | None:
    try:
        data = _client.call_action(
            "getRegistrarHref", [registrar_id, None, None, "en"]
        )
    except TldListError:
        return None
    if isinstance(data, str) and data:
        return data
    return None


def registrarInfo(
    registrar: str,
    *,
    include_tlds: bool = True,
    include_promos: bool = True,
    include_visit_url: bool = True,
) -> RegistrarInfo:
    """Return everything tld-list.com shows for one registrar.

    Accepts a registrar slug (``"spaceship"``, ``"123-reg"``), id (``"123reg"``)
    or profile URL.  The result includes the header/tagline, stats, the
    "About" tab (company profile rows + long description), the registrar's
    promo codes (``/registrars/<slug>/promos``) and its complete TLD price list.

    Args:
        include_tlds: Fetch the registrar's full TLD price table (one extra call).
        include_promos: Fetch the registrar's promo codes page.
        include_visit_url: Resolve where the "Visit <registrar>" button points
            (returns the site's affiliate/tracking URL when available).

    Raises :class:`RegistrarNotFoundError` if tld-list.com does not know the
    registrar.
    """
    value = _normalize_registrar(registrar)
    try:
        html = _client.get_html(f"/registrars/{value}")
    except NotFoundError as exc:
        raise RegistrarNotFoundError(
            f"Registrar {value!r} was not found on tld-list.com"
        ) from exc
    info = parse_registrar_page(value, html)
    registrar_id = info.id or value

    promos = _fetch_registrar_promos(info.slug) if include_promos else ()
    tlds = tuple(_fetch_registrar_tlds(registrar_id, info.name)) if include_tlds else ()
    visit_url = _fetch_visit_url(registrar_id) if include_visit_url else None

    total_tlds = info.total_tlds
    if total_tlds is None and include_tlds:
        total_tlds = len(tlds)
    return replace(
        info,
        id=registrar_id,
        promos=promos,
        tlds=tlds,
        visit_url=visit_url,
        total_tlds=total_tlds,
    )
