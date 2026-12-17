"""Registrar directory and promo codes pages.

* ``registrars()``  -> https://tld-list.com/registrars
* ``promoCodes()``  -> https://tld-list.com/promo-codes
"""

from __future__ import annotations

from typing import Any

from ._client import _client
from ._exceptions import TldListError
from ._flight import decode_json_after, extract_flight, parse_iso_datetime
from ._models import PromoCode, PromoTld, Registrar, _money
from ._validation import format_tld


def _as_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return int(value)


def _parse_registrar(raw: dict[str, Any]) -> Registrar:
    registrar_id = raw.get("_id") or raw.get("id") or raw.get("slug") or ""
    return Registrar(
        id=str(registrar_id),
        name=str(raw.get("name") or registrar_id),
        slug=str(raw.get("slug") or registrar_id),
        payment_methods=tuple(
            str(method) for method in raw.get("paymentMethods") or () if method
        ),
        total_tlds=_as_int(raw.get("totalTlds")),
        cheapest_registration_count=_as_int(raw.get("cheapestRegisterCount")),
        cheapest_renewal_count=_as_int(raw.get("cheapestRenewalCount")),
        cheapest_transfer_count=_as_int(raw.get("cheapestTransferCount")),
        active=bool(raw.get("active", True)),
    )


def registrars(active_only: bool = False) -> list[Registrar]:
    """Return the registrars listed on https://tld-list.com/registrars.

    The page displays the active registrars; the page's embedded data also
    includes inactive/legacy registrars.  By default every registrar is returned
    with its ``active`` flag set; pass ``active_only=True`` to match the page.

    Each :class:`Registrar` includes the number of TLDs it offers, how many TLDs
    it is cheapest for (registration / renewal / transfer), and its payment methods.
    """
    html = _client.get_html("/registrars")
    found = decode_json_after(extract_flight(html), '{"registrars":[')
    raw_list = found[0].get("registrars") if found is not None else None
    if not isinstance(raw_list, list):
        raise TldListError(
            "Could not find the registrar list in tld-list.com's page data"
        )
    result = [_parse_registrar(row) for row in raw_list if isinstance(row, dict)]
    if active_only:
        result = [registrar for registrar in result if registrar.active]
    return result


def _parse_promo(raw: dict[str, Any]) -> PromoCode | None:
    code = raw.get("promoCode")
    if not code:
        return None
    tlds: list[PromoTld] = []
    for item in raw.get("tlds") or []:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        final = item.get("finalPrice")
        if not name or isinstance(final, bool) or not isinstance(final, (int, float)):
            continue
        price = _money(int(final))
        if price is None:
            continue
        tlds.append(
            PromoTld(
                tld=format_tld(str(name).strip().lower().lstrip(".")),
                price_type=str(item.get("priceType") or ""),
                final_price=price,
            )
        )
    uses_raw = raw.get("uses")
    uses = (
        int(uses_raw)
        if isinstance(uses_raw, (int, float)) and not isinstance(uses_raw, bool)
        else None
    )
    registrar_id = str(raw.get("registrarId") or "")
    return PromoCode(
        code=str(code),
        registrar_id=registrar_id,
        registrar_name=str(raw.get("registrarName") or ""),
        registrar_slug=str(raw.get("registrarSlug") or registrar_id),
        uses=uses,
        end_date=parse_iso_datetime(raw.get("endDate")),
        tlds=tuple(tlds),
    )


def promoCodes() -> list[PromoCode]:
    """Return the active promo codes listed on https://tld-list.com/promo-codes.

    Each :class:`PromoCode` has the code, registrar, optional "limit N per
    customer" (``uses``), optional ``end_date``, and every TLD it applies to with
    the promo price and price type (register / renewal / transfer).
    """
    html = _client.get_html("/promo-codes")
    found = decode_json_after(extract_flight(html), '{"promos":[')
    raw_list = found[0].get("promos") if found is not None else None
    if not isinstance(raw_list, list):
        raise TldListError("Could not find the promo list in tld-list.com's page data")
    result: list[PromoCode] = []
    for row in raw_list:
        if not isinstance(row, dict):
            continue
        promo = _parse_promo(row)
        if promo is not None:
            result.append(promo)
    return result
