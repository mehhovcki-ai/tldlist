"""TLD information lookups (tldInfoLook, tldRegistrars, tldSublevels)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from bs4 import BeautifulSoup, Tag

from ._client import BASE_URL, _client
from ._exceptions import NotFoundError, TldNotFoundError
from ._flight import extract_flight, parse_iso_datetime
from ._models import (
    Article,
    FaqItem,
    LaunchEvent,
    MarketShareEntry,
    NameServer,
    RegistrarOffer,
    RegistrarPromo,
    RegistrationTrends,
    Sublevel,
    TldInfo,
    TldPolicies,
    TldPriceRange,
    TldRegistry,
    TldSyntax,
    TrendPoint,
    _money,
)
from ._rates import _parse_registrar_price
from ._validation import format_tld, normalize_tld, validate_int_option

_ACTION_PAGE = 500


# ---------------------------------------------------------------------------
# Small value helpers
# ---------------------------------------------------------------------------


def _clean(text: str | None) -> str:
    if not text:
        return ""
    return " ".join(text.split())


def _scope_for(heading: Tag) -> Tag | None:
    """Find the block that belongs to one ``<h2>`` section heading.

    Some sections wrap the heading in its own div (with the table/rows as a
    sibling), so we climb to the highest ancestor that still contains only this
    one heading and no other ``<h2>``.
    """
    scope = heading.parent
    while scope is not None:
        parent = scope.parent
        if parent is None or parent.name in ("body", "html", "[document]"):
            break
        if len(parent.find_all("h2")) > 1:
            break
        scope = parent
    return scope


def _parse_bool(value: str | None) -> bool | None:
    if value is None:
        return None
    lowered = value.strip().lower()
    if lowered in ("yes", "true"):
        return True
    if lowered in ("no", "false"):
        return False
    return None


def _parse_int(value: str | None) -> int | None:
    if not value:
        return None
    match = re.search(r"-?\d+", value.replace(",", ""))
    return int(match.group()) if match else None


def _cents(value: Any) -> Decimal | None:
    """USD cents (int) -> Decimal dollars; anything unexpected -> None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return _money(int(value))


# ---------------------------------------------------------------------------
# HTML parsing
# ---------------------------------------------------------------------------


def _extract_description(soup: BeautifulSoup) -> str:
    """The intro paragraph shown behind the "Read more" button."""
    for button in soup.find_all("button"):
        if "read more" in _clean(button.get_text(" ", strip=True)).lower():
            paragraph = button.find_previous("p")
            if paragraph is not None:
                text = _clean(paragraph.get_text(" ", strip=True))
                if text:
                    return text
    return ""


def _kv_rows(scope: Tag) -> dict[str, tuple[str | None, str | None]]:
    """Extract label -> (value, description) rows used by the info tables."""
    rows: dict[str, tuple[str | None, str | None]] = {}
    for paragraph in scope.find_all("p"):
        classes = paragraph.get("class") or ()
        if "font-bold" not in classes:
            continue
        container = paragraph.parent
        row = container.parent if container is not None else None
        if row is None:
            continue
        columns = row.find_all("div", recursive=False)
        value_el = columns[-1] if columns else None
        desc_el = paragraph.find_next_sibling("p")
        label = _clean(paragraph.get_text(" ", strip=True))
        if not label:
            continue
        value = _clean(value_el.get_text(" ", strip=True)) if value_el is not None else ""
        desc = _clean(desc_el.get_text(" ", strip=True)) if desc_el is not None else ""
        rows[label] = (value or None, desc or None)
    return rows


def _block_text(element: Tag) -> str:
    """Render rich-text content, keeping paragraphs/lists on separate lines."""
    parts: list[str] = []
    for child in element.find_all(recursive=False):
        if child.name in ("ul", "ol"):
            for item in child.find_all("li", recursive=False):
                text = _clean(item.get_text(" ", strip=True))
                if text:
                    parts.append(f"- {text}")
        else:
            text = _clean(child.get_text(" ", strip=True))
            if text:
                parts.append(text)
    if not parts:
        text = _clean(element.get_text(" ", strip=True))
        if text:
            parts.append(text)
    return "\n".join(parts)


def _accordion_items(scope: Tag) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    for heading in scope.find_all("h3"):
        title = _clean(heading.get_text(" ", strip=True))
        if not title:
            continue
        button = heading.parent
        block = button.parent if button is not None else None
        body = ""
        if block is not None:
            content = block.find("div", class_="rich-text")
            if content is not None:
                body = _block_text(content)
        items.append((title, body))
    return items


def _nameservers(scope: Tag) -> tuple[NameServer, ...]:
    table = scope.find("table")
    if table is None:
        return ()
    servers: list[NameServer] = []
    for tr in table.select("tbody tr"):
        cells = tr.find_all("td")
        if not cells:
            continue
        host_el = cells[0].find("span", class_="font-bold") or cells[0].find("span")
        host = _clean(host_el.get_text(" ", strip=True)) if host_el else _clean(
            cells[0].get_text(" ", strip=True)
        )
        ipv4 = _clean(cells[1].get_text(" ", strip=True)) if len(cells) > 1 else ""
        ipv6 = _clean(cells[2].get_text(" ", strip=True)) if len(cells) > 2 else ""
        if host:
            servers.append(NameServer(host=host, ipv4=ipv4 or None, ipv6=ipv6 or None))
    return tuple(servers)


def _launch_schedule(scope: Tag) -> tuple[LaunchEvent, ...]:
    table = scope.find("table")
    if table is None:
        return ()
    events: list[LaunchEvent] = []
    for tr in table.select("tbody tr"):
        cells = tr.find_all("td")
        if not cells:
            continue
        spans = cells[0].find_all("span")
        if spans:
            period = _clean(spans[0].get_text(" ", strip=True))
            description = _clean(spans[1].get_text(" ", strip=True)) if len(spans) > 1 else ""
        else:
            period = _clean(cells[0].get_text(" ", strip=True))
            description = ""
        if not period:
            continue
        if len(cells) >= 4:
            kind = _clean(cells[1].get_text(" ", strip=True)) or None
            start = _clean(cells[2].get_text(" ", strip=True)) or None
            end = _clean(cells[3].get_text(" ", strip=True)) or None
        elif len(cells) == 3:
            kind = _clean(cells[1].get_text(" ", strip=True)) or None
            start = _clean(cells[2].get_text(" ", strip=True)) or None
            end = None
        else:
            kind = None
            start = _clean(cells[1].get_text(" ", strip=True)) or None
            end = None
        events.append(
            LaunchEvent(
                period=period,
                kind=kind,
                start=start,
                end=end,
                description=description or None,
            )
        )
    return tuple(events)


# ---------------------------------------------------------------------------
# Raw data parsing (flight payload and server actions)
# ---------------------------------------------------------------------------


def _parse_registrar_promo(raw: Any) -> RegistrarPromo | None:
    if not isinstance(raw, dict):
        return None
    code = raw.get("code")
    promo_id = raw.get("_id")
    kind = raw.get("type")
    amount = _cents(raw.get("_amount"))
    if not code and not promo_id and amount is None:
        return None
    price_types = tuple(
        str(item) for item in raw.get("pricetype") or () if item
    )
    return RegistrarPromo(
        promo_id=str(promo_id) if promo_id else None,
        code=str(code) if code else None,
        kind=str(kind) if kind else None,
        amount=amount,
        price_types=price_types,
        start_date=parse_iso_datetime(raw.get("start")),
        end_date=parse_iso_datetime(raw.get("end")),
    )


def parse_registrar_offer(raw: Any) -> RegistrarOffer | None:
    """Parse one registrar row (from page payload or getTldRegistrars action)."""
    if not isinstance(raw, dict):
        return None
    registrar_id = raw.get("_id") or raw.get("registrarId") or ""
    name = raw.get("name") or raw.get("registrarName") or ""
    if not registrar_id and not name:
        return None
    prices = raw.get("price") if isinstance(raw.get("price"), dict) else {}
    regular = raw.get("priceorig") if isinstance(raw.get("priceorig"), dict) else {}
    promos = tuple(
        promo
        for promo in (_parse_registrar_promo(item) for item in raw.get("promo") or ())
        if promo is not None
    )
    promos_by_id = {promo.promo_id: promo for promo in promos if promo.promo_id}
    applied = raw.get("promoApplied") if isinstance(raw.get("promoApplied"), dict) else {}

    def applied_code(price_kind: str) -> str | None:
        for promo_id in applied.get(price_kind) or ():
            promo = promos_by_id.get(promo_id)
            if promo is not None and promo.code:
                return promo.code
        return None

    free_features = tuple(
        str(item.get("name"))
        for item in raw.get("freeFeatures") or ()
        if isinstance(item, dict) and item.get("name")
    )
    features = tuple(str(item) for item in raw.get("features") or () if item)
    score = raw.get("valueScore")
    return RegistrarOffer(
        registrar_id=str(registrar_id),
        registrar=str(name or registrar_id),
        registration=_cents(prices.get("_register")),
        registration_regular=_cents(regular.get("_register")),
        renewal=_cents(prices.get("_renewal")),
        renewal_regular=_cents(regular.get("_renewal")),
        transfer=_cents(prices.get("_transfer")),
        transfer_regular=_cents(regular.get("_transfer")),
        whois_privacy=_cents(prices.get("_whoisprivacy")),
        restore=_cents(prices.get("_restore")),
        registration_promo_code=applied_code("register"),
        renewal_promo_code=applied_code("renewal"),
        transfer_promo_code=applied_code("transfer"),
        payment_methods=tuple(
            str(item) for item in raw.get("paymentMethods") or () if item
        ),
        free_features=free_features,
        features=features,
        value_score=(
            float(score)
            if isinstance(score, (int, float)) and not isinstance(score, bool)
            else None
        ),
        promos=promos,
        terms=raw.get("terms") or None,
        notes=raw.get("notes") or None,
    )


def parse_sublevel(raw: Any) -> Sublevel | None:
    """Parse one sub-level domain row (from page payload or getTldSublevels)."""
    if not isinstance(raw, dict):
        return None
    name = raw.get("name")
    if not name:
        return None
    cheapest = _parse_registrar_price(raw.get("cheapestRegistration"), "register")
    return Sublevel(domain=str(name), cheapest_registration=cheapest)


def _parse_trend_points(raw: Any) -> tuple[TrendPoint, ...]:
    if not isinstance(raw, list):
        return ()
    points: list[TrendPoint] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        raw_date = item.get("date")
        total = item.get("total")
        if not isinstance(raw_date, str) or isinstance(total, bool) or not isinstance(
            total, (int, float)
        ):
            continue
        try:
            day = date.fromisoformat(raw_date[:10])
        except ValueError:
            continue
        points.append(TrendPoint(date=day, total=int(total)))
    return tuple(points)


def _parse_trends(raw: Any) -> RegistrationTrends | None:
    if not isinstance(raw, dict):
        return None
    trends = RegistrationTrends(
        daily=_parse_trend_points(raw.get("daily")),
        weekly=_parse_trend_points(raw.get("weekly")),
        monthly=_parse_trend_points(raw.get("monthly")),
        all_time=_parse_trend_points(raw.get("allTime")),
    )
    if not (trends.daily or trends.weekly or trends.monthly or trends.all_time):
        return None
    return trends


def _parse_market_share(raw: Any) -> tuple[MarketShareEntry, ...]:
    if not isinstance(raw, list):
        return ()
    entries: list[MarketShareEntry] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        value = item.get("value")
        percentage = item.get("percentage")
        if not name or isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if isinstance(percentage, bool) or not isinstance(percentage, (int, float)):
            continue
        entries.append(
            MarketShareEntry(
                name=str(name), domains=int(value), percentage=float(percentage)
            )
        )
    return tuple(entries)


def _decode_after_pattern(text: str, pattern: str) -> Any:
    """Decode JSON at the start of the first capturing group of ``pattern``."""
    match = re.search(pattern, text)
    if match is None:
        return None
    try:
        value, _ = json.JSONDecoder().raw_decode(text, match.start(1))
    except json.JSONDecodeError:
        return None
    return value


@dataclass
class _FlightExtras:
    prices_updated_at: datetime | None = None
    price_range: TldPriceRange | None = None
    total_registrars: int | None = None
    initial_registrars: list[Any] | None = None
    total_sublevels: int | None = None
    initial_sublevels: list[Any] | None = None
    market_share: tuple[MarketShareEntry, ...] = ()
    registration_trends: RegistrationTrends | None = None


def _extract_flight_extras(html: str) -> _FlightExtras:
    extras = _FlightExtras()
    flight = extract_flight(html)
    if not flight:
        return extras

    match = re.search(r'"buildTimestamp":([0-9]+(?:\.[0-9]+)?)', flight)
    if match:
        try:
            millis = float(match.group(1))
            extras.prices_updated_at = datetime.fromtimestamp(
                millis / 1000.0, tz=timezone.utc
            )
        except (ValueError, OverflowError, OSError):
            pass

    extras.registration_trends = _parse_trends(
        _decode_after_pattern(flight, r'"data":(\{"daily":\[)')
    )
    extras.market_share = _parse_market_share(
        _decode_after_pattern(
            flight, r'"data":(\[\{"name":"[^"]*","value":\d+,"percentage":)'
        )
    )

    total_reg = re.search(r'"totalRegistrars":(\d+)', flight)
    if total_reg:
        extras.total_registrars = int(total_reg.group(1))
    initial_reg = _decode_after_pattern(flight, r'"initialRegistrars":(\[)')
    if isinstance(initial_reg, list):
        extras.initial_registrars = initial_reg

    total_sub = re.search(r'"totalSublevels":(\d+)', flight)
    if total_sub:
        extras.total_sublevels = int(total_sub.group(1))
    initial_sub = _decode_after_pattern(flight, r'"initialSublevels":(\[)')
    if isinstance(initial_sub, list):
        extras.initial_sublevels = initial_sub

    range_match = re.search(r'"priceRange":\{"min":(\d+),"max":(\d+)\}', flight)
    min_prices = _decode_after_pattern(flight, r'"minPrices":(\{)')
    if range_match or isinstance(min_prices, dict):
        mins = min_prices if isinstance(min_prices, dict) else {}
        price_range = TldPriceRange(
            min_registration=_cents(int(range_match.group(1))) if range_match else None,
            max_registration=_cents(int(range_match.group(2))) if range_match else None,
            min_renewal=_cents(mins.get("_renewal")),
            min_transfer=_cents(mins.get("_transfer")),
            min_whois_privacy=_cents(mins.get("_whoisprivacy")),
        )
        if any(
            value is not None
            for value in (
                price_range.min_registration,
                price_range.max_registration,
                price_range.min_renewal,
                price_range.min_transfer,
                price_range.min_whois_privacy,
            )
        ):
            extras.price_range = price_range

    return extras


def parse_tld_page(tld_name: str, html: str) -> TldInfo:
    """Parse a tld-list.com ``/tld/<name>`` page into a :class:`TldInfo`.

    This is a pure parser: it returns the registrar/sub-level rows embedded in
    the page itself.  :func:`tldInfoLook` fetches the remaining pages of those
    tables when the page only embeds the first few rows.
    """
    soup = BeautifulSoup(html, "html.parser")
    description = _extract_description(soup)

    categories: tuple[str, ...] = ()
    domain_level: str | None = None
    tld_type: str | None = None
    new_gtld: bool | None = None
    entity_country: str | None = None
    intended_usage: str | None = None
    policy_rows: dict[str, tuple[str | None, str | None]] = {}
    registry_rows: dict[str, tuple[str | None, str | None]] = {}
    syntax_rows: dict[str, tuple[str | None, str | None]] = {}
    nameservers: tuple[NameServer, ...] = ()
    launch_schedule: tuple[LaunchEvent, ...] = ()
    articles: list[Article] = []
    faq: list[FaqItem] = []
    sources: list[str] = []

    for heading in soup.find_all("h2"):
        title = _clean(heading.get_text(" ", strip=True))
        lowered = title.lower()
        scope = _scope_for(heading)
        if scope is None or not title:
            continue
        if lowered.startswith("about the ") and lowered.endswith(" domain"):
            rows = _kv_rows(scope)

            def about(label: str) -> str | None:
                entry = rows.get(label)
                return entry[0] if entry else None

            raw_categories = about("Categories")
            if raw_categories:
                categories = tuple(
                    part.strip() for part in raw_categories.split(",") if part.strip()
                )
            domain_level = about("Domain level")
            tld_type = about("Type")
            new_gtld = _parse_bool(about("New gTLD"))
            entity_country = about("Entity/Country")
            intended_usage = about("Intended usage")
        elif lowered.endswith(" policies"):
            policy_rows = _kv_rows(scope)
        elif lowered.endswith(" registry"):
            registry_rows = _kv_rows(scope)
        elif lowered.endswith(" domain syntax"):
            syntax_rows = _kv_rows(scope)
        elif "root nameservers" in lowered:
            nameservers = _nameservers(scope)
        elif "launch schedule" in lowered:
            launch_schedule = _launch_schedule(scope)
        elif lowered.startswith("all you need to know about"):
            articles = [Article(title=t, body=b) for t, b in _accordion_items(scope)]
        elif "frequently asked questions" in lowered:
            faq = [FaqItem(question=q, answer=a) for q, a in _accordion_items(scope)]
        elif lowered == "sources":
            sources = [
                anchor["href"]
                for anchor in scope.find_all("a", href=True)
                if anchor["href"].startswith(("http://", "https://"))
            ]

    def policy(label: str) -> str | None:
        entry = policy_rows.get(label)
        return entry[0] if entry else None

    def registry(label: str) -> str | None:
        entry = registry_rows.get(label)
        return entry[0] if entry else None

    def syntax(label: str) -> str | None:
        entry = syntax_rows.get(label)
        return entry[0] if entry else None

    extras = _extract_flight_extras(html)
    registrars = tuple(
        offer
        for offer in (
            parse_registrar_offer(row) for row in extras.initial_registrars or ()
        )
        if offer is not None
    )
    sublevels = tuple(
        sublevel
        for sublevel in (
            parse_sublevel(row) for row in extras.initial_sublevels or ()
        )
        if sublevel is not None
    )

    return TldInfo(
        tld=format_tld(tld_name),
        url=f"{BASE_URL}/tld/{tld_name}",
        description=description,
        categories=categories,
        domain_level=domain_level,
        type=tld_type,
        new_gtld=new_gtld,
        entity_country=entity_country,
        intended_usage=intended_usage,
        policies=TldPolicies(
            restrictions=policy("Restrictions"),
            local_presence_required=_parse_bool(policy("Local presence required")),
            dnssec_supported=_parse_bool(policy("DNSSEC supported")),
            premium_domains=policy("Premium domains"),
            min_registration_years=_parse_int(policy("Minimum registration years")),
            max_registration_years=_parse_int(policy("Maximum registration years")),
            min_renewal_years=_parse_int(policy("Minimum renewal years")),
        ),
        registry=TldRegistry(
            website=registry("Registry website"),
            whois_server=registry("WHOIS server"),
            sponsor=registry("Sponsor"),
            sponsor_address=registry("Sponsor address"),
        ),
        syntax=TldSyntax(
            min_length=_parse_int(syntax("Minimum registerable characters")),
            max_length=_parse_int(syntax("Maximum registerable characters")),
        ),
        nameservers=nameservers,
        launch_schedule=launch_schedule,
        articles=tuple(articles),
        faq=tuple(faq),
        sources=tuple(sources),
        prices_updated_at=extras.prices_updated_at,
        price_range=extras.price_range,
        total_registrars=extras.total_registrars,
        registrars=registrars,
        market_share=extras.market_share,
        registration_trends=extras.registration_trends,
        total_sublevels=extras.total_sublevels,
        sublevels=sublevels,
    )


# ---------------------------------------------------------------------------
# Full-table fetches via server actions
# ---------------------------------------------------------------------------


def _fetch_all_registrars(
    tld_name: str, limit: int | None = None
) -> list[RegistrarOffer]:
    limit_value = validate_int_option(limit, "limit", minimum=0, allow_none=True)
    if limit_value == 0:
        return []
    offers: list[RegistrarOffer] = []
    start = 0
    while True:
        remaining = None if limit_value is None else limit_value - len(offers)
        if remaining is not None and remaining <= 0:
            break
        want = _ACTION_PAGE if remaining is None else min(_ACTION_PAGE, remaining)
        data = _client.call_action(
            "getTldRegistrars",
            [
                {
                    "tldName": tld_name,
                    "limit": want,
                    "startAt": start,
                    "sortBy": "price._register",
                    "sortDesc": False,
                }
            ],
        )
        batch = data if isinstance(data, list) else []
        for row in batch:
            offer = parse_registrar_offer(row)
            if offer is not None:
                offers.append(offer)
        start += len(batch)
        if len(batch) < want:
            break
    return offers


def _fetch_all_sublevels(tld_name: str, limit: int | None = None) -> list[Sublevel]:
    limit_value = validate_int_option(limit, "limit", minimum=0, allow_none=True)
    if limit_value == 0:
        return []
    sublevels: list[Sublevel] = []
    start = 0
    while True:
        remaining = None if limit_value is None else limit_value - len(sublevels)
        if remaining is not None and remaining <= 0:
            break
        want = _ACTION_PAGE if remaining is None else min(_ACTION_PAGE, remaining)
        data = _client.call_action(
            "getTldSublevels",
            [
                {
                    "tldName": tld_name,
                    "limit": want,
                    "startAt": start,
                    "sortBy": "name",
                    "sortDesc": False,
                }
            ],
        )
        batch = data if isinstance(data, list) else []
        for row in batch:
            sublevel = parse_sublevel(row)
            if sublevel is not None:
                sublevels.append(sublevel)
        start += len(batch)
        if len(batch) < want:
            break
    return sublevels


def tldRegistrars(tld: str, limit: int | None = None) -> list[RegistrarOffer]:
    """Return registrars' price lists for a TLD (registration, renewal, transfer).

    Includes regular prices, applied promo codes, WHOIS-privacy price, restore
    fee, payment methods, free features, notes, terms and attached promotions.
    ``limit`` caps how many registrars are returned (cheapest registration first).
    """
    return _fetch_all_registrars(normalize_tld(tld), limit=limit)


def tldSublevels(tld: str, limit: int | None = None) -> list[Sublevel]:
    """Return registrable sub-level domains for a TLD (e.g. ``br.com`` under ``.com``).

    ``limit`` caps how many sub-levels are returned (alphabetical).
    """
    return _fetch_all_sublevels(normalize_tld(tld), limit=limit)


def tldInfoLook(
    tld: str,
    *,
    include_registrars: bool = True,
    include_sublevels: bool = True,
) -> TldInfo:
    """Return everything tld-list.com shows about a TLD (``".best"`` or ``"best"``).

    Includes registry/policy facts, nameservers, launch schedule, FAQ, market
    share, new-registration trends, price range, sub-level domains and the full
    per-registrar price table.

    Args:
        tld: The TLD, with or without the leading dot.
        include_registrars: Fetch the complete registrar price table (one extra
            request).  When False, only the rows embedded in the page (first 10)
            are kept.
        include_sublevels: Fetch the complete sub-level list (one extra request
            when the TLD has sub-levels).  When False, only the rows embedded in
            the page are kept.

    Raises :class:`TldNotFoundError` if tld-list.com does not have the TLD.
    """
    tld_name = normalize_tld(tld)
    try:
        html = _client.get_html(f"/tld/{tld_name}")
    except NotFoundError as exc:
        raise TldNotFoundError(
            f"TLD '.{tld_name}' was not found on tld-list.com"
        ) from exc
    info = parse_tld_page(tld_name, html)

    updates: dict[str, Any] = {}
    if (
        include_registrars
        and info.total_registrars
        and len(info.registrars) < info.total_registrars
    ):
        updates["registrars"] = tuple(_fetch_all_registrars(tld_name))
    if (
        include_sublevels
        and info.total_sublevels
        and len(info.sublevels) < info.total_sublevels
    ):
        updates["sublevels"] = tuple(_fetch_all_sublevels(tld_name))
    if updates:
        info = replace(info, **updates)
    return info
