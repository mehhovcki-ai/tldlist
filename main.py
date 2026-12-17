"""Runnable examples for every part of the ``tldlist`` package.

Usage
-----
    python main.py                 # run every example
    python main.py --list          # list example names
    python main.py domain_search   # run one or more selected examples
    python main.py quick_start rate_per_tld promo_codes

Every example fetches live data from tld-list.com.
"""

from __future__ import annotations

import json
import sys

import tldlist
from tldlist import (
    AvailabilityUnknownError,
    InvalidInputError,
    RegistrarNotFoundError,
    TldListError,
    TldNotFoundError,
    allTlds,
    configure,
    domainSearch,
    promoCodes,
    ratePerTLD,
    registrarInfo,
    registrarTlds,
    registrars,
    tldInfoLook,
    tldRegistrars,
    tldSublevels,
)


def _section(title: str) -> None:
    print(f"\n{'=' * 72}\n{title}\n{'=' * 72}")


def _short(text: str, limit: int = 110) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


# ---------------------------------------------------------------------------
# Original quick-start pseudo-code
# ---------------------------------------------------------------------------


def example_quick_start() -> None:
    """The original pseudo-code: TLD info, taken/free check, cheapest prices."""
    info = tldInfoLook(".best")
    print(f"{info.tld}: {info.type}, registry sponsor: {info.registry.sponsor}")

    result = domainSearch("paws.best")
    if result.taken:  # bool(result) is True when taken
        print(f"{result.domain} is taken. sad!")
    else:
        print(f"{result.domain} is free. yay!")

    prices = ratePerTLD(".best")
    print("Cheapest first year: ", prices.firstYear)   # alias of first_year
    print("Cheapest renewal:    ", prices.renewal)
    print("Cheapest transfer:   ", prices.transfer)
    print("Best 3 year value:   ", prices.threeYears)  # alias of three_year


# ---------------------------------------------------------------------------
# tldInfoLook(tld) -> TldInfo
# ---------------------------------------------------------------------------


def example_tld_info_look() -> None:
    """tldInfoLook(tld): everything tld-list.com knows about a TLD."""
    info = tldInfoLook(".best")  # ".best" or "best"; also ".com", ".co.uk", ...

    # --- TLD facts (parsed from the /tld/<name> page) ---
    print("tld:", info.tld, "| url:", info.url)
    print("type:", info.type, "| new gTLD:", info.new_gtld, "| level:", info.domain_level)
    print("categories:", info.categories)
    print("entity/country:", info.entity_country, "| intended usage:", info.intended_usage)
    print("description:", _short(info.description))
    print("policies:", info.policies)
    print("registry:", info.registry)
    print("syntax:", info.syntax)

    print("nameservers:", len(info.nameservers))
    for ns in info.nameservers[:2]:
        print("  ", ns)
    print("launch schedule:")
    for event in info.launch_schedule:
        print("  ", event)
    print("articles:", [(a.title, len(a.body)) for a in info.articles])
    print("faq:")
    for item in info.faq[:2]:
        print("  Q:", item.question)
        print("  A:", _short(item.answer, 80))
    print("sources:", info.sources)

    # --- Market data and pricing detail (from the page's embedded payload) ---
    print("prices updated at:", info.prices_updated_at)
    print("price range:", info.price_range)
    print("registrars:", len(info.registrars), "of", info.total_registrars)
    print("market share:", [(m.name, round(m.percentage, 1)) for m in info.market_share[:3]])
    trends = info.registration_trends
    if trends is not None:
        print(
            "registration trends:",
            f"daily={len(trends.daily)} weekly={len(trends.weekly)}",
            f"monthly={len(trends.monthly)} all_time={len(trends.all_time)}",
        )
        print("  latest daily point:", trends.daily[-1])
    print("sublevels:", len(info.sublevels), "of", info.total_sublevels)

    # as_dict() returns a plain nested dict that is JSON-serializable.
    print("as_dict() JSON size:", len(json.dumps(info.as_dict())), "bytes")


def example_tld_info_look_options() -> None:
    """tldInfoLook(...) options: skip the extra registrar / sub-level requests."""
    quick = tldInfoLook("com", include_registrars=False, include_sublevels=False)
    print("tld:", quick.tld, "| total registrars:", quick.total_registrars)
    print("embedded registrar rows kept:", len(quick.registrars))
    print("embedded sub-level rows kept:", len(quick.sublevels))
    # With the defaults (True/True) the full tables are fetched via server actions.


# ---------------------------------------------------------------------------
# domainSearch(domain) -> DomainResult | list[DomainResult]
# ---------------------------------------------------------------------------


def example_domain_search() -> None:
    """domainSearch: is a domain taken or available? Single or many domains."""
    result = domainSearch("paws.best")
    print("single:", result)  # "paws.best: taken"
    print("status:", result.status)  # available | unavailable | premium-available | premium-unavailable
    print("taken:", result.taken, "| available:", result.available, "| premium:", result.premium)
    print("is_taken:", result.is_taken, "| is_available:", result.is_available)
    print("bool(result):", bool(result), "(True means taken)")
    print("as_dict:", result.as_dict())

    free = domainSearch("zzzqqqnotarealdomain123.best")
    print("free domain:", free, "| bool:", bool(free))

    # A list/iterable returns results in the same order.
    many = domainSearch(["paws.best", "zzzqqqnotarealdomain123.best", "example.com"])
    for item in many:
        print("  list result:", item.domain, item.status)


# ---------------------------------------------------------------------------
# ratePerTLD(tld) -> TldRates
# ---------------------------------------------------------------------------


def example_rate_per_tld() -> None:
    """ratePerTLD(tld): cheapest first year, renewal, transfer and 3-year value."""
    rates = ratePerTLD(".best")  # also accepts "best", ".co.uk", ...
    print(rates)  # pretty multi-line summary

    print("tld:", rates.tld)
    print("first year:", rates.first_year, "| alias firstYear:", rates.firstYear)
    print("renewal:", rates.renewal)
    print("transfer:", rates.transfer)
    print("best 3-year value:", rates.three_year, "| alias threeYears:", rates.threeYears)

    first = rates.first_year
    if first is not None:
        print("first-year details:")
        print("  registrar:", first.registrar, "| id:", first.registrar_id)
        print("  price:", first.price, first.currency, "| regular price:", first.regular_price)
        print("  promo code:", first.promo_code, "| price type:", first.price_type)
        print("  free features:", first.free_features)
        print("  terms:", first.terms)

    three = rates.three_year
    if three is not None:
        print("3-year details:", three.registrar, three.registration, three.renewal)
        print("  3-year total:", three.total, "| value score:", three.value_score)
        print("  registrar id:", three.registrar_id, "| original currency:", three.original_currency)

    print("popularity:", rates.popularity)
    print("whois privacy:", rates.whois_privacy, "| DNSSEC supported:", rates.dnssec_supported)
    print("as_dict:", json.dumps(rates.as_dict())[:160], "...")


# ---------------------------------------------------------------------------
# allTlds(limit, start_at, page_size) -> list[TldRates]
# ---------------------------------------------------------------------------


def example_all_tlds() -> None:
    """allTlds: rate summary for all extensions (paged, popularity sorted)."""
    first_batch = allTlds(limit=5, start_at=0, page_size=3)
    for rates in first_batch:
        print(" ", rates.tld, "->", rates.first_year)

    next_batch = allTlds(limit=3, start_at=5)
    print("next page (start_at=5):", [r.tld for r in next_batch])

    # Without options it pages through every extension (~3,550 rows, several requests):
    # every = allTlds()


# ---------------------------------------------------------------------------
# tldRegistrars(tld, limit) -> list[RegistrarOffer]
# ---------------------------------------------------------------------------


def example_tld_registrars() -> None:
    """tldRegistrars: each registrar's full price list for a TLD."""
    offers = tldRegistrars(".best", limit=3)  # sorted by cheapest registration
    for offer in offers:
        print(" ", offer)  # "Spaceship: register $0.98, renew $18.88, transfer $18.88"

    offer = offers[0]
    print("registrar:", offer.registrar, "| id:", offer.registrar_id)
    print("registration:", offer.registration, "| regular:", offer.registration_regular)
    print("renewal:", offer.renewal, "| regular:", offer.renewal_regular)
    print("transfer:", offer.transfer, "| regular:", offer.transfer_regular)
    print(
        "applied promo codes:",
        offer.registration_promo_code,
        offer.renewal_promo_code,
        offer.transfer_promo_code,
    )
    print("whois privacy price:", offer.whois_privacy, "| supported:", offer.supports_whois_privacy)
    print("restore fee:", offer.restore, "| value score:", offer.value_score)
    print("payment methods:", offer.payment_methods)
    print("free features:", offer.free_features, "| features:", offer.features)
    print("terms:", offer.terms)
    print("notes:", offer.notes)
    print("attached promos:")
    for promo in offer.promos[:3]:
        print(
            "  ",
            promo.promo_id,
            promo.code,
            promo.kind,
            promo.amount,
            promo.price_types,
            "ends",
            promo.end_date,
        )
    print("as_dict() keys:", sorted(offer.as_dict().keys()))


# ---------------------------------------------------------------------------
# tldSublevels(tld, limit) -> list[Sublevel]
# ---------------------------------------------------------------------------


def example_tld_sublevels() -> None:
    """tldSublevels: registrable sub-level domains (e.g. br.com under .com)."""
    sublevels = tldSublevels("com", limit=5)  # alphabetical
    for sub in sublevels:
        print(" ", sub)  # "ae.com: Easyspace: $33.01"
        if sub.cheapest_registration is not None:
            cp = sub.cheapest_registration
            print(
                "   domain:",
                sub.domain,
                "| registrar:",
                cp.registrar,
                "| price:",
                cp.price,
                "| promo:",
                cp.promo_code,
            )


# ---------------------------------------------------------------------------
# registrars(active_only=False) -> list[Registrar]
# ---------------------------------------------------------------------------


def example_registrars() -> None:
    """registrars: the /registrars directory (active and legacy registrars)."""
    active = registrars(active_only=True)  # what the page shows
    everyone = registrars()  # includes inactive/legacy registrars
    print("active registrars:", len(active), "| all registrars:", len(everyone))

    registrar = active[0]
    print("id:", registrar.id, "| name:", registrar.name, "| slug:", registrar.slug)
    print("total TLDs:", registrar.total_tlds)
    print(
        "cheapest-for counts: registration",
        registrar.cheapest_registration_count,
        "| renewal",
        registrar.cheapest_renewal_count,
        "| transfer",
        registrar.cheapest_transfer_count,
    )
    print("payment methods:", registrar.payment_methods)
    print("active:", registrar.active)
    print("as_dict:", registrar.as_dict())


# ---------------------------------------------------------------------------
# promoCodes() -> list[PromoCode]
# ---------------------------------------------------------------------------


def example_promo_codes() -> None:
    """promoCodes: active promo codes from tld-list.com/promo-codes."""
    promos = promoCodes()
    print("active promo codes:", len(promos))

    promo = promos[0]
    print("code:", promo.code, "| registrar:", promo.registrar_name, f"({promo.registrar_slug})")
    print("registrar id:", promo.registrar_id, "| uses:", promo.uses, "| ends:", promo.end_date)
    print("applies to", len(promo.tlds), "TLD entries:")
    for item in promo.tlds[:3]:
        print("  ", item.tld, item.price_type, item.final_price)

    biggest = max(promos, key=lambda p: len(p.tlds))
    print("biggest promo:", biggest.code, "on", len(biggest.tlds), "entries")
    print("its first TLDs:", biggest.tld_names[:5])
    print("as_dict:", json.dumps(promo.as_dict())[:200], "...")


# ---------------------------------------------------------------------------
# registrarInfo(registrar, include_...) -> RegistrarInfo
# ---------------------------------------------------------------------------


def example_registrar_info() -> None:
    """registrarInfo: a registrar's detail page (/registrars/<slug>)."""
    info = registrarInfo("spaceship")  # slug, id ("123reg"), or full URL

    print("id:", info.id, "| slug:", info.slug, "| name:", info.name)
    print("url:", info.url)
    print("headline:", info.headline)
    print("tagline:", info.tagline)
    print("visit url:", info.visit_url)
    print(
        "stats: total TLDs",
        info.total_tlds,
        "| cheapest registration",
        info.cheapest_registration_count,
        "| renewal",
        info.cheapest_renewal_count,
        "| transfer",
        info.cheapest_transfer_count,
    )
    print("prices updated at:", info.prices_updated_at)

    print("profile (About tab):")
    for label, value in info.profile.items():
        print(f"  {label}: {_short(value, 90)}")
    print("about:", _short(info.about, 140))
    print("promo codes:", [p.code for p in info.promos])
    print("TLD price rows:", len(info.tlds))
    if info.tlds:
        row = info.tlds[0]
        print("first row:", row.tld, "| registration:", row.registration)
        print("  renewal:", row.renewal, "| transfer:", row.transfer)
        print("  whois privacy:", row.whois_privacy, "| supported:", row.whois_privacy_supported)
        print("  cheapest registration (any registrar):", row.cheapest_registration)
        print("  popularity:", row.popularity, "| DNSSEC:", row.dnssec_supported)
    print("as_dict() JSON size:", len(json.dumps(info.as_dict())), "bytes")


def example_registrar_info_options() -> None:
    """registrarInfo(...) options: skip TLD table, promos and visit-URL call."""
    partial = registrarInfo(
        "spaceship",
        include_tlds=False,
        include_promos=False,
        include_visit_url=False,
    )
    print("name:", partial.name, "| total TLDs (from page stats):", partial.total_tlds)
    print("tlds:", len(partial.tlds), "| promos:", len(partial.promos), "| visit url:", partial.visit_url)
    print("profile still present:", bool(partial.profile), "| about:", bool(partial.about))


# ---------------------------------------------------------------------------
# registrarTlds(registrar, limit, start_at) -> list[RegistrarTld]
# ---------------------------------------------------------------------------


def example_registrar_tlds() -> None:
    """registrarTlds: just a registrar's TLD price list (paged, accessible)."""
    rows = registrarTlds("spaceship", limit=3)
    for row in rows:
        print(row)  # ".com: registration $3.80"
        reg = row.registration
        if reg is not None:
            print(
                "   registration:",
                reg.price,
                "| regular:",
                reg.regular_price,
                "| promo:",
                reg.promo_code,
                "| features:",
                reg.free_features,
            )
        print("   renewal:", row.renewal, "| transfer:", row.transfer)
        print("   whois privacy:", row.whois_privacy, "| supported:", row.whois_privacy_supported)
        print("   cheapest registration (all registrars):", row.cheapest_registration)
        print("   popularity:", row.popularity, "| DNSSEC:", row.dnssec_supported)

    offset_rows = registrarTlds("spaceship", limit=2, start_at=1)
    print("start_at=1:", [r.tld for r in offset_rows])

    # URL slugs that differ from the internal id also work, e.g.:
    # registrarTlds("123-reg", limit=3)  # slug "123-reg" -> internal id "123reg"


# ---------------------------------------------------------------------------
# configure(...) - client settings
# ---------------------------------------------------------------------------


def example_configure() -> None:
    """configure: timeout, retries, throttle, impersonation and proxies."""
    # This demo lowers the politeness delay so all examples run faster;
    # the package default is min_interval=1.0 second between requests.
    configure(
        timeout=30.0,        # seconds per HTTP request
        max_retries=4,       # attempts per request (retries 5xx/429/timeouts/challenges)
        min_interval=0.25,   # seconds between requests; 0 disables the delay
        retry_backoff=0.75,  # base backoff between retries
        impersonate=None,    # None rotates chrome/chrome136/safari; or pin "chrome"
        proxy=None,          # None clears; or e.g. "http://user:pass@host:8080"
        # proxies={"http": "http://host:8080", "https": "http://host:8080"},
    )
    print("configured: min_interval=0.25, timeout=30.0, max_retries=4")
    print("proxy options:")
    print('  configure(proxy="http://user:pass@host:8080")')
    print('  configure(proxy="socks5://host:1080")')
    print('  configure(proxies={"http": "http://host:8080", "https": "http://host:8080"})')
    print("  configure(proxy=None)  # turn proxy off again")
    print("For retry logs: logging.getLogger('tldlist').setLevel(logging.DEBUG)")


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


def example_exceptions() -> None:
    """Exceptions raised by the package (all inherit from TldListError)."""
    try:
        tldInfoLook("notarealtld123")
    except TldNotFoundError as exc:
        print("tldInfoLook unknown TLD ->", type(exc).__name__, ":", exc)

    try:
        ratePerTLD("notarealtld123")
    except TldNotFoundError as exc:
        print("ratePerTLD unknown TLD ->", type(exc).__name__, ":", exc)

    try:
        registrarInfo("not-a-real-registrar-xyz")
    except RegistrarNotFoundError as exc:
        print("registrarInfo unknown registrar ->", type(exc).__name__, ":", exc)

    try:
        domainSearch("paws.notarealtld123")
    except AvailabilityUnknownError as exc:
        print("domainSearch unknown TLD ->", type(exc).__name__, ":", exc)

    try:
        domainSearch("not a domain")
    except InvalidInputError as exc:
        print("domainSearch invalid input ->", type(exc).__name__, ":", exc)

    try:
        configure(timeout=0)
    except InvalidInputError as exc:
        print("configure bad value ->", type(exc).__name__, ":", exc)

    # Other exceptions (not triggered here):
    #   TldListConnectionError  - network failure / proxy failure / Cloudflare block
    #   CaptchaRequiredError    - tld-list.com wants a CAPTCHA; wait and retry
    #   RateLimitedError        - tld-list.com is rate limiting; slow down
    #   ServiceUnavailableError - tld-list.com reports a backend outage
    #   TldListError            - base class for all of the above
    print("base class:", TldListError.__name__)


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

EXAMPLES = {
    "quick_start": example_quick_start,
    "tld_info_look": example_tld_info_look,
    "tld_info_look_options": example_tld_info_look_options,
    "domain_search": example_domain_search,
    "rate_per_tld": example_rate_per_tld,
    "all_tlds": example_all_tlds,
    "tld_registrars": example_tld_registrars,
    "tld_sublevels": example_tld_sublevels,
    "registrars": example_registrars,
    "promo_codes": example_promo_codes,
    "registrar_info": example_registrar_info,
    "registrar_info_options": example_registrar_info_options,
    "registrar_tlds": example_registrar_tlds,
    "configure": example_configure,
    "exceptions": example_exceptions,
}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-l", "--list"):
        for name, function in EXAMPLES.items():
            print(f"{name:24} {function.__doc__}")
        return 0

    selected = args or list(EXAMPLES)
    unknown = [name for name in selected if name not in EXAMPLES]
    if unknown:
        print(f"Unknown example(s): {', '.join(unknown)}")
        print("Available:", ", ".join(EXAMPLES))
        return 2

    # Make the full demo faster; the library default is 1.0 second.
    tldlist.configure(min_interval=0.25)

    failures = 0
    for name in selected:
        _section(f"{name} - {EXAMPLES[name].__doc__}")
        try:
            EXAMPLES[name]()
        except Exception as exc:  # keep going so one network blip doesn't stop the demo
            failures += 1
            print(f"!! {name} failed: {type(exc).__name__}: {exc}")
    print(f"\nDone: {len(selected) - failures}/{len(selected)} example(s) succeeded.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
