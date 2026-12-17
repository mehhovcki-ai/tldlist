"""Cheapest registrar prices per TLD (ratePerTLD)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from ._client import _client
from ._exceptions import TldNotFoundError
from ._models import RegistrarPrice, ThreeYearValue, TldRates, _money
from ._validation import format_tld, normalize_tld, validate_int_option

_PAGE_SIZE = 500
_MAX_PAGE_SIZE = 500


def _as_money(cents: Any) -> Decimal | None:
    if cents is None or isinstance(cents, bool):
        return None
    try:
        return _money(int(cents))
    except (TypeError, ValueError):
        return None


def _parse_registrar_price(
    raw: Any, price_type: str, currency: str = "USD"
) -> RegistrarPrice | None:
    if not isinstance(raw, dict):
        return None
    price = _as_money(raw.get("price"))
    registrar = raw.get("registrarName")
    if price is None or not registrar:
        return None
    free_features = tuple(
        str(feature.get("name"))
        for feature in raw.get("freeFeatures") or ()
        if isinstance(feature, dict) and feature.get("name")
    )
    return RegistrarPrice(
        registrar=str(registrar),
        price=price,
        price_type=str(raw.get("priceType") or price_type),
        currency=currency,
        regular_price=_as_money(raw.get("priceorig")),
        promo_code=raw.get("promo") or None,
        registrar_id=raw.get("registrarId") or None,
        terms=raw.get("terms") or None,
        free_features=free_features,
        notes=raw.get("notes") or None,
    )


def _parse_three_year(raw: Any) -> ThreeYearValue | None:
    if not isinstance(raw, dict):
        return None
    registration = _as_money(raw.get("priceRegister"))
    renewal = _as_money(raw.get("priceRenewal"))
    registrar = raw.get("registrarName")
    if registration is None or renewal is None or not registrar:
        return None
    score = raw.get("valueScore")
    return ThreeYearValue(
        registrar=str(registrar),
        registration=registration,
        renewal=renewal,
        value_score=float(score) if isinstance(score, (int, float)) else None,
        registrar_id=raw.get("registrarId") or None,
        original_currency=raw.get("originalCurrency") or None,
    )


def _parse_row(row: dict[str, Any], tld_name: str) -> TldRates:
    whois = row.get("whoisPrivacy")
    dnssec = row.get("dnssecSupported")
    clicks = row.get("clicks")
    return TldRates(
        tld=format_tld(tld_name),
        first_year=_parse_registrar_price(row.get("cheapRegister"), "register"),
        renewal=_parse_registrar_price(row.get("cheapRenewal"), "renewal"),
        transfer=_parse_registrar_price(row.get("cheapTransfer"), "transfer"),
        three_year=_parse_three_year(row.get("bestValue")),
        popularity=clicks if isinstance(clicks, int) and not isinstance(clicks, bool) else None,
        whois_privacy=whois if isinstance(whois, bool) else None,
        dnssec_supported=dnssec if isinstance(dnssec, bool) else None,
    )


def _find_row(tld_name: str) -> dict[str, Any] | None:
    """Look up the TLD summary row by exact name via the site's table action."""
    start = 0
    while True:
        data = _client.call_action(
            "getTldsSummary",
            [
                {
                    "limit": _PAGE_SIZE,
                    "startAt": start,
                    "sortBy": "clicks",
                    "sortDesc": True,
                    "filters": {"nameSearch": tld_name},
                }
            ],
        )
        rows = data.get("tlds") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            rows = []
        for row in rows:
            if isinstance(row, dict) and row.get("name") == tld_name:
                return row
        total = data.get("totalCount") if isinstance(data, dict) else None
        start += len(rows)
        if not rows or not isinstance(total, int) or start >= total:
            return None


def ratePerTLD(tld: str) -> TldRates:
    """Return the cheapest first-year, renewal, transfer and 3-year value for a TLD.

    Prices come live from tld-list.com in USD.  Raises :class:`TldNotFoundError`
    if tld-list.com does not list the TLD.
    """
    tld_name = normalize_tld(tld)
    row = _find_row(tld_name)
    if row is None:
        raise TldNotFoundError(f"TLD '.{tld_name}' was not found on tld-list.com")
    return _parse_row(row, tld_name)


def allTlds(
    limit: int | None = None,
    start_at: int = 0,
    page_size: int = 500,
) -> list[TldRates]:
    """Return the rate summary for TLDs listed on tld-list.com (sorted by popularity).

    With no options this pages through the whole extension table (~3,550 rows,
    several requests).  Each item has the same fields as :func:`ratePerTLD`.

    Args:
        limit: Maximum number of TLDs to return (``None`` = all of them).
        start_at: Offset into the popularity-sorted list to start from.
        page_size: Rows requested per HTTP call (values above 500 are fetched
            in multiple calls of 500).
    """
    limit_value = validate_int_option(limit, "limit", minimum=0, allow_none=True)
    offset = validate_int_option(start_at, "start_at", minimum=0)
    size_value = validate_int_option(page_size, "page_size", minimum=1)
    if limit_value == 0:
        return []

    batch_size = min(size_value, _MAX_PAGE_SIZE)
    rates: list[TldRates] = []
    while True:
        remaining = None if limit_value is None else limit_value - len(rates)
        if remaining is not None and remaining <= 0:
            break
        want = batch_size if remaining is None else min(batch_size, remaining)
        data = _client.call_action(
            "getTldsSummary",
            [
                {
                    "limit": want,
                    "startAt": offset,
                    "sortBy": "clicks",
                    "sortDesc": True,
                    "filters": {},
                }
            ],
        )
        batch = data.get("tlds") if isinstance(data, dict) else None
        if not isinstance(batch, list) or not batch:
            break
        for row in batch:
            if isinstance(row, dict) and row.get("name"):
                rates.append(_parse_row(row, str(row["name"])))
        total = data.get("totalCount") if isinstance(data, dict) else None
        offset += len(batch)
        if len(batch) < want or (isinstance(total, int) and offset >= total):
            break
    return rates
