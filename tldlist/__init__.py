"""tldlist - a small Python client for live tld-list.com data.

Public API::

    from tldlist import tldInfoLook, domainSearch, ratePerTLD

    info = tldInfoLook(".best")        # TldInfo  - everything about the TLD
    result = domainSearch("paws.best")  # DomainResult - taken/available
    prices = ratePerTLD(".best")        # TldRates - cheapest registrar prices

    # more data
    from tldlist import tldRegistrars, tldSublevels, registrars, promoCodes, allTlds

    offers = tldRegistrars(".best")     # every registrar's prices for the TLD
    subs = tldSublevels(".com")         # sub-level domains (br.com, ...)
    regs = registrars()                 # /registrars directory
    promos = promoCodes()               # /promo-codes list
    every = allTlds()                   # rate summary for all ~3,500 TLDs

    # one registrar's detail page
    from tldlist import registrarInfo, registrarTlds

    space = registrarInfo("spaceship")  # profile, about, promos, stats, TLD prices
    prices = registrarTlds("spaceship")  # just its TLD price list

All data is fetched live from tld-list.com on every call.  This package is not
affiliated with tld-list.com; please be considerate with request volume.
"""

from __future__ import annotations

from ._availability import domainSearch
from ._client import configure
from ._directory import promoCodes, registrars
from ._exceptions import (
    AvailabilityUnknownError,
    CaptchaRequiredError,
    InvalidInputError,
    NotFoundError,
    RateLimitedError,
    RegistrarNotFoundError,
    ServiceUnavailableError,
    TldListConnectionError,
    TldListError,
    TldNotFoundError,
)
from ._models import (
    Article,
    DomainResult,
    FaqItem,
    LaunchEvent,
    MarketShareEntry,
    NameServer,
    PromoCode,
    PromoTld,
    Registrar,
    RegistrarInfo,
    RegistrarOffer,
    RegistrarPrice,
    RegistrarPromo,
    RegistrarTld,
    RegistrationTrends,
    Sublevel,
    ThreeYearValue,
    TldInfo,
    TldPolicies,
    TldPriceRange,
    TldRates,
    TldRegistry,
    TldSyntax,
    TrendPoint,
)
from ._rates import allTlds, ratePerTLD
from ._registrar import registrarInfo, registrarTlds
from ._tld_info import tldInfoLook, tldRegistrars, tldSublevels

__version__ = "0.3.0"

__all__ = [
    # functions
    "tldInfoLook",
    "domainSearch",
    "ratePerTLD",
    "tldRegistrars",
    "tldSublevels",
    "registrars",
    "promoCodes",
    "allTlds",
    "registrarInfo",
    "registrarTlds",
    "configure",
    # models
    "TldInfo",
    "TldPolicies",
    "TldRegistry",
    "TldSyntax",
    "NameServer",
    "LaunchEvent",
    "Article",
    "FaqItem",
    "TldRates",
    "RegistrarPrice",
    "ThreeYearValue",
    "DomainResult",
    "RegistrarOffer",
    "RegistrarPromo",
    "Sublevel",
    "TldPriceRange",
    "MarketShareEntry",
    "RegistrationTrends",
    "TrendPoint",
    "Registrar",
    "PromoCode",
    "PromoTld",
    "RegistrarTld",
    "RegistrarInfo",
    # exceptions
    "TldListError",
    "TldListConnectionError",
    "NotFoundError",
    "TldNotFoundError",
    "RegistrarNotFoundError",
    "AvailabilityUnknownError",
    "CaptchaRequiredError",
    "RateLimitedError",
    "ServiceUnavailableError",
    "InvalidInputError",
]
