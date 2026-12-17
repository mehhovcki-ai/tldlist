"""Data models returned by the public API."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any


def _money(cents: int | float | None) -> Decimal | None:
    """Convert a USD amount in cents (as tld-list.com stores it) to dollars."""
    if cents is None:
        return None
    return (Decimal(str(cents)) / Decimal(100)).quantize(Decimal("0.01"))


def _plain(value: Any) -> Any:
    """Recursively convert dataclass output to JSON-friendly Python types."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


# ---------------------------------------------------------------------------
# Pricing (ratePerTLD)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RegistrarPrice:
    """One registrar's price for a specific action (register / renew / transfer)."""

    registrar: str
    price: Decimal
    price_type: str  # "register", "renewal" or "transfer"
    currency: str = "USD"
    regular_price: Decimal | None = None
    promo_code: str | None = None
    registrar_id: str | None = None
    terms: dict[str, Any] | None = None
    free_features: tuple[str, ...] = ()
    notes: dict[str, Any] | None = None

    def __str__(self) -> str:
        text = f"{self.registrar}: ${self.price:.2f}"
        if self.regular_price is not None and self.regular_price != self.price:
            text += f" (regular ${self.regular_price:.2f})"
        if self.promo_code:
            text += f" [promo {self.promo_code}]"
        return text

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class ThreeYearValue:
    """tld-list.com's "Best 3 Year Value" pick for a TLD."""

    registrar: str
    registration: Decimal  # first-year registration price
    renewal: Decimal  # yearly renewal price
    value_score: float | None = None
    registrar_id: str | None = None
    original_currency: str | None = None

    @property
    def total(self) -> Decimal:
        """Total paid over three years: register once, then renew twice."""
        return (self.registration + 2 * self.renewal).quantize(Decimal("0.01"))

    def __str__(self) -> str:
        return (
            f"{self.registrar}: registration ${self.registration:.2f}, "
            f"renewal ${self.renewal:.2f} (3-year total ${self.total:.2f})"
        )

    def as_dict(self) -> dict[str, Any]:
        data = _plain(asdict(self))
        data["total"] = str(self.total)
        return data


@dataclass(frozen=True)
class TldRates:
    """Cheapest prices for a TLD, as shown on tld-list.com.

    Attributes:
        tld: Normalized TLD including the leading dot, e.g. ``".best"``.
        first_year: Cheapest first-year registration.
        renewal: Cheapest renewal.
        transfer: Cheapest transfer.
        three_year: tld-list.com's "Best 3 Year Value" registrar.
        popularity: tld-list.com popularity counter (clicks), if available.
        whois_privacy: Whether WHOIS privacy is offered, as listed by tld-list.com.
        dnssec_supported: Whether the TLD supports DNSSEC, as listed by tld-list.com.
    """

    tld: str
    first_year: RegistrarPrice | None = None
    renewal: RegistrarPrice | None = None
    transfer: RegistrarPrice | None = None
    three_year: ThreeYearValue | None = None
    popularity: int | None = None
    whois_privacy: bool | None = None
    dnssec_supported: bool | None = None

    # camelCase aliases so the names from the original pseudo-code work too.
    @property
    def firstYear(self) -> RegistrarPrice | None:  # noqa: N802
        return self.first_year

    @property
    def threeYears(self) -> ThreeYearValue | None:  # noqa: N802
        return self.three_year

    def __str__(self) -> str:
        lines = [f"Prices for {self.tld} (USD, 1 year):"]
        lines.append(
            "  First year: "
            + (str(self.first_year) if self.first_year else "n/a")
        )
        lines.append("  Renewal:    " + (str(self.renewal) if self.renewal else "n/a"))
        lines.append(
            "  Transfer:   " + (str(self.transfer) if self.transfer else "n/a")
        )
        lines.append(
            "  Best 3-year value: "
            + (str(self.three_year) if self.three_year else "n/a")
        )
        return "\n".join(lines)

    def as_dict(self) -> dict[str, Any]:
        return {
            "tld": self.tld,
            "first_year": self.first_year.as_dict() if self.first_year else None,
            "renewal": self.renewal.as_dict() if self.renewal else None,
            "transfer": self.transfer.as_dict() if self.transfer else None,
            "three_year": self.three_year.as_dict() if self.three_year else None,
            "popularity": self.popularity,
            "whois_privacy": self.whois_privacy,
            "dnssec_supported": self.dnssec_supported,
        }


# ---------------------------------------------------------------------------
# Availability (domainSearch)
# ---------------------------------------------------------------------------

AVAILABLE = "available"
UNAVAILABLE = "unavailable"
PREMIUM_AVAILABLE = "premium-available"
PREMIUM_UNAVAILABLE = "premium-unavailable"
KNOWN_STATUSES = (AVAILABLE, UNAVAILABLE, PREMIUM_AVAILABLE, PREMIUM_UNAVAILABLE)


@dataclass(frozen=True)
class DomainResult:
    """Result of an availability lookup for one domain.

    ``bool(result)`` is ``True`` when the domain is taken (registered), so the
    following reads naturally::

        if domainSearch("paws.best"):
            print("taken")
        else:
            print("free")

    Prefer the explicit :attr:`taken` / :attr:`available` properties in new code.
    """

    domain: str
    status: str  # one of KNOWN_STATUSES

    @property
    def available(self) -> bool:
        """True if the domain can be registered (including premium domains)."""
        return self.status in (AVAILABLE, PREMIUM_AVAILABLE)

    @property
    def taken(self) -> bool:
        """True if the domain is already registered."""
        return self.status in (UNAVAILABLE, PREMIUM_UNAVAILABLE)

    @property
    def premium(self) -> bool:
        """True if the registry classifies the domain as a premium name."""
        return self.status in (PREMIUM_AVAILABLE, PREMIUM_UNAVAILABLE)

    # Aliases matching the wording in the pseudo-code.
    @property
    def is_taken(self) -> bool:
        return self.taken

    @property
    def is_available(self) -> bool:
        return self.available

    def __bool__(self) -> bool:
        return self.taken

    def __str__(self) -> str:
        state = "taken" if self.taken else "available"
        if self.premium:
            state += " (premium)"
        return f"{self.domain}: {state}"

    def as_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "status": self.status,
            "available": self.available,
            "taken": self.taken,
            "premium": self.premium,
        }


# ---------------------------------------------------------------------------
# Per-registrar detail data (tldInfoLook / tldRegistrars)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RegistrarPromo:
    """A promotion attached to a registrar's price for one TLD."""

    promo_id: str | None = None
    code: str | None = None
    kind: str | None = None  # "price" (fixed price) or "discount-percent"
    #: For ``kind == "price"``: the promotional price in USD.
    #: For ``kind == "discount-percent"``: the discount percentage (e.g. 50.00).
    amount: Decimal | None = None
    price_types: tuple[str, ...] = ()  # which of register/renewal/transfer it applies to
    start_date: datetime | None = None
    end_date: datetime | None = None

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class RegistrarOffer:
    """One registrar's full price list for a TLD.

    All monetary values are yearly prices in USD (``None`` when the registrar
    does not offer that service for the TLD).  ``whois_privacy`` is ``None``
    when WHOIS privacy is unsupported by that registrar.
    """

    registrar_id: str
    registrar: str
    registration: Decimal | None = None
    registration_regular: Decimal | None = None
    renewal: Decimal | None = None
    renewal_regular: Decimal | None = None
    transfer: Decimal | None = None
    transfer_regular: Decimal | None = None
    whois_privacy: Decimal | None = None
    restore: Decimal | None = None
    registration_promo_code: str | None = None
    renewal_promo_code: str | None = None
    transfer_promo_code: str | None = None
    payment_methods: tuple[str, ...] = ()
    free_features: tuple[str, ...] = ()
    features: tuple[str, ...] = ()
    value_score: float | None = None
    promos: tuple[RegistrarPromo, ...] = ()
    terms: dict[str, Any] | None = None
    notes: dict[str, Any] | None = None

    @property
    def supports_whois_privacy(self) -> bool:
        return self.whois_privacy is not None

    def __str__(self) -> str:
        reg = f"${self.registration:.2f}" if self.registration is not None else "n/a"
        ren = f"${self.renewal:.2f}" if self.renewal is not None else "n/a"
        tra = f"${self.transfer:.2f}" if self.transfer is not None else "n/a"
        return f"{self.registrar}: register {reg}, renew {ren}, transfer {tra}"

    def as_dict(self) -> dict[str, Any]:
        data = _plain(asdict(self))
        data["supports_whois_privacy"] = self.supports_whois_privacy
        return data


@dataclass(frozen=True)
class Sublevel:
    """A registrable sub-level domain of a TLD (e.g. ``br.com`` under ``.com``)."""

    domain: str
    cheapest_registration: RegistrarPrice | None = None

    def __str__(self) -> str:
        if self.cheapest_registration is None:
            return self.domain
        return f"{self.domain}: {self.cheapest_registration}"

    def as_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "cheapest_registration": (
                self.cheapest_registration.as_dict()
                if self.cheapest_registration
                else None
            ),
        }


@dataclass(frozen=True)
class TldPriceRange:
    """Price spread across registrars for a TLD (from the TLD page)."""

    min_registration: Decimal | None = None
    max_registration: Decimal | None = None
    min_renewal: Decimal | None = None
    min_transfer: Decimal | None = None
    min_whois_privacy: Decimal | None = None

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class MarketShareEntry:
    name: str
    domains: int  # number of domains under management shown by tld-list.com
    percentage: float

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class TrendPoint:
    date: date
    total: int

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class RegistrationTrends:
    """New-domain registration history for a TLD, in four time windows."""

    daily: tuple[TrendPoint, ...] = ()
    weekly: tuple[TrendPoint, ...] = ()
    monthly: tuple[TrendPoint, ...] = ()
    all_time: tuple[TrendPoint, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


# ---------------------------------------------------------------------------
# Registrars directory and promo codes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Registrar:
    """A registrar listed in tld-list.com's registrar directory."""

    id: str
    name: str
    slug: str
    payment_methods: tuple[str, ...] = ()
    total_tlds: int = 0
    cheapest_registration_count: int = 0
    cheapest_renewal_count: int = 0
    cheapest_transfer_count: int = 0
    active: bool = True

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class PromoTld:
    tld: str  # includes leading dot, e.g. ".com"
    price_type: str  # "register", "renewal" or "transfer"
    final_price: Decimal  # USD

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class PromoCode:
    """An active promo code from tld-list.com/promo-codes."""

    code: str
    registrar_id: str
    registrar_name: str
    registrar_slug: str
    #: "Limit N per customer" as shown by tld-list.com; None when no limit is stated.
    uses: int | None = None
    end_date: datetime | None = None
    tlds: tuple[PromoTld, ...] = ()

    @property
    def tld_names(self) -> tuple[str, ...]:
        return tuple(item.tld for item in self.tlds)

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class RegistrarTld:
    """One TLD as offered by a specific registrar (from ``/registrars/<slug>``).

    The ``registration`` / ``renewal`` / ``transfer`` / ``whois_privacy`` prices
    belong to that registrar; the ``cheapest_*`` fields show the best deal across
    all registrars for comparison.
    """

    tld: str  # ".com"
    registration: RegistrarPrice | None = None
    renewal: RegistrarPrice | None = None
    transfer: RegistrarPrice | None = None
    whois_privacy: RegistrarPrice | None = None  # None = not offered by this registrar
    cheapest_registration: RegistrarPrice | None = None
    cheapest_renewal: RegistrarPrice | None = None
    cheapest_transfer: RegistrarPrice | None = None
    popularity: int | None = None
    whois_privacy_supported: bool | None = None
    dnssec_supported: bool | None = None

    def __str__(self) -> str:
        reg = (
            f"${self.registration.price:.2f}"
            if self.registration is not None
            else "n/a"
        )
        return f"{self.tld}: registration {reg}"

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class RegistrarInfo:
    """Everything tld-list.com shows for one registrar (``/registrars/<slug>``)."""

    id: str  # "spaceship" or "123reg"
    slug: str  # URL slug, e.g. "spaceship" or "123-reg"
    name: str  # "Spaceship" / "123 Reg"
    url: str
    headline: str = ""  # e.g. "Spaceship domains"
    tagline: str = ""  # e.g. "Find the cheapest domain among 502 TLDs on Spaceship"
    visit_url: str | None = None  # where "Visit Spaceship" points (may be an affiliate link)
    total_tlds: int | None = None
    cheapest_registration_count: int | None = None
    cheapest_renewal_count: int | None = None
    cheapest_transfer_count: int | None = None
    prices_updated_at: datetime | None = None
    #: Key-value rows from the "About" tab, e.g. Company Name, Company Type,
    #: Year Founded, Headquarters Address, Email, Accreditations, ICANN Listed Contact.
    profile: dict[str, str] = field(default_factory=dict)
    about: str = ""  # long description from the "About" tab
    promos: tuple[PromoCode, ...] = ()  # from /registrars/<slug>/promos
    tlds: tuple[RegistrarTld, ...] = ()  # full TLD price list for this registrar

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


# ---------------------------------------------------------------------------
# TLD information (tldInfoLook)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TldPolicies:
    restrictions: str | None = None
    local_presence_required: bool | None = None
    dnssec_supported: bool | None = None
    premium_domains: str | None = None
    min_registration_years: int | None = None
    max_registration_years: int | None = None
    min_renewal_years: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class TldRegistry:
    website: str | None = None
    whois_server: str | None = None
    sponsor: str | None = None
    sponsor_address: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class TldSyntax:
    min_length: int | None = None
    max_length: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class NameServer:
    host: str
    ipv4: str | None = None
    ipv6: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class LaunchEvent:
    period: str
    kind: str | None = None
    start: str | None = None
    end: str | None = None
    description: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class Article:
    title: str
    body: str

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class FaqItem:
    question: str
    answer: str

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class TldInfo:
    """Everything tld-list.com knows about one TLD."""

    tld: str  # normalized, e.g. ".best"
    url: str
    description: str = ""
    categories: tuple[str, ...] = ()
    domain_level: str | None = None
    type: str | None = None
    new_gtld: bool | None = None
    entity_country: str | None = None
    intended_usage: str | None = None
    policies: TldPolicies = field(default_factory=TldPolicies)
    registry: TldRegistry = field(default_factory=TldRegistry)
    syntax: TldSyntax = field(default_factory=TldSyntax)
    nameservers: tuple[NameServer, ...] = ()
    launch_schedule: tuple[LaunchEvent, ...] = ()
    articles: tuple[Article, ...] = ()
    faq: tuple[FaqItem, ...] = ()
    sources: tuple[str, ...] = ()
    # -- market data and pricing detail (from the page's embedded payload) --
    prices_updated_at: datetime | None = None
    price_range: TldPriceRange | None = None
    total_registrars: int | None = None
    registrars: tuple[RegistrarOffer, ...] = ()
    market_share: tuple[MarketShareEntry, ...] = ()
    registration_trends: RegistrationTrends | None = None
    total_sublevels: int | None = None
    sublevels: tuple[Sublevel, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))
