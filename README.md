# tldlist

Unofficial Python client for live [tld-list.com](https://tld-list.com) data.
The site has no public API, so this package fetches the same data its own
pages use — TLD information, domain availability, registrar prices, market
statistics, sub-level domains, promo codes and registrar profiles.

Every call gets fresh data. Not affiliated with tld-list.com.

## Install

The package is not on PyPI. Pick one of these:

**From this GitHub repository**

```bash
pip install git+https://github.com/mehhovcki-ai/tldlist.git
```

**From the latest release wheel** (pure Python, works on Windows, macOS, Linux and any Python 3.10+)

```bash
pip install https://github.com/mehhovcki-ai/tldlist/releases/latest/download/tldlist-0.3.0-py3-none-any.whl
```

**From source**

```bash
git clone https://github.com/mehhovcki-ai/tldlist.git
cd tldlist
pip install .
```

Dependencies (`curl_cffi`, `beautifulsoup4`) are installed automatically.
You can also run scripts directly from the repository folder without installing.

## What can you get?

| What | Function | What it returns |
| --- | --- | --- |
| TLD overview | `tldInfoLook` | Description, categories, type, domain level, New gTLD flag |
| Registry and policies | `tldInfoLook` | Sponsor, registry website, WHOIS server, DNSSEC, restrictions, min/max registration and renewal years |
| Technical details | `tldInfoLook` | Min/max length, root nameservers with IPv4/IPv6, launch schedule |
| TLD articles and FAQ | `tldInfoLook` | Long-form articles, frequently asked questions, source links |
| Market data | `tldInfoLook` | Last price update time, price range, registrar market share, new-domain trends (daily, weekly, monthly, all-time) |
| Domain availability | `domainSearch` | Taken, available or premium status for one domain or a list |
| Cheapest prices | `ratePerTLD` | Cheapest first year, renewal, transfer, best 3-year value, popularity, WHOIS privacy, DNSSEC |
| Every extension | `allTlds` | Same price summary for all ~3,550 TLDs, paged by popularity |
| Full registrar table for a TLD | `tldRegistrars` | Every registrar's prices, regular prices, promo codes, WHOIS privacy price, restore fee, features, payment methods, terms and notes |
| Sub-level domains | `tldSublevels` | Registrable sub-levels such as `br.com` under `.com`, with cheapest registration |
| Registrar directory | `registrars` | All 173 registrars (58 active): TLD counts, "cheapest for" counts, payment methods |
| Promo codes | `promoCodes` | Active codes, registrar, usage limit, end date, all TLDs and final prices |
| Registrar profile | `registrarInfo` | Stats, visit URL, company profile, description, promo codes, full TLD price list |
| One registrar's price list | `registrarTlds` | That registrar's prices per TLD next to the cheapest rival prices |

## Quick start

```python
from tldlist import tldInfoLook, domainSearch, ratePerTLD

info = tldInfoLook(".best")          # or "best"
print(info.type, info.registry.sponsor)

result = domainSearch("paws.best")
if result.taken:                     # bool(result) is also True when taken
    print("taken. sad!")
else:
    print("free. yay!")

prices = ratePerTLD(".best")
print(prices.firstYear)              # Spaceship: $0.98 (regular $1.68) [promo SPSR86]
print(prices.renewal)                # Sav: $15.78
print(prices.transfer)               # Wix: $11.95 (regular $23.90) [promo DOM50]
print(prices.threeYears)             # Netim: registration $1.00, renewal $25.50
```

Run all examples: `python main.py` (or `python main.py --list`).

## API reference

### `domainSearch(domain)`

Pass a domain string, or a list of domains to check many at once (results come back in the same order).

```python
r = domainSearch("paws.best")
r.status        # "available", "unavailable", "premium-available" or "premium-unavailable"
r.taken         # True for unavailable / premium-unavailable
r.available     # True for available / premium-available
r.premium       # True if the registry marks it as a premium name
bool(r)         # same as r.taken
```

- Domain and TLD names are case-insensitive. Internationalized domains are converted to punycode.
- Raises `AvailabilityUnknownError` if the status cannot be determined (for example an unsupported TLD), so a falsy result always really means available.
- Raises `InvalidInputError` for malformed input.

### `ratePerTLD(tld)`

Accepts `".best"` or `"best"`, including multi-label TLDs like `".co.uk"`.

```python
rates = ratePerTLD(".best")
rates.first_year       # RegistrarPrice or None (alias: rates.firstYear)
rates.renewal          # RegistrarPrice or None
rates.transfer         # RegistrarPrice or None
rates.three_year       # ThreeYearValue or None (alias: rates.threeYears)
rates.popularity       # int or None
rates.whois_privacy    # bool or None
rates.dnssec_supported # bool or None
```

`RegistrarPrice` has `registrar`, `price` (USD `Decimal` per year), `price_type`, `currency`, `regular_price`, `promo_code`, `registrar_id`, `terms`, `notes`, `free_features`.

`ThreeYearValue` has `registrar`, `registration`, `renewal`, `value_score`, `registrar_id`, `original_currency`, and `total` (`registration + 2 * renewal`).

Raises `TldNotFoundError` for unknown TLDs.

### `allTlds(limit=None, start_at=0, page_size=500)`

Same shape as `ratePerTLD` for every extension, sorted by popularity. Without options it pages through the full table (~3,550 rows). `limit` caps results, `start_at` skips rows, `page_size` sets rows per request.

### `tldInfoLook(tld, include_registrars=True, include_sublevels=True)`

Returns a `TldInfo` with everything tld-list.com shows for a TLD:

```python
info = tldInfoLook(".com")

# TLD facts
info.tld, info.url, info.description
info.categories, info.domain_level, info.type, info.new_gtld
info.entity_country, info.intended_usage
info.policies        # restrictions, DNSSEC, min/max registration years, ...
info.registry        # website, WHOIS server, sponsor, sponsor address
info.syntax          # min/max length
info.nameservers     # host, IPv4, IPv6
info.launch_schedule # period, start, end, description
info.articles        # title, body
info.faq             # question, answer
info.sources

# Market data and pricing detail
info.prices_updated_at    # datetime (UTC)
info.price_range          # min/max registration, min renewal/transfer/WHOIS privacy
info.total_registrars     # 58
info.registrars           # full per-registrar table (RegistrarOffer)
info.market_share         # name, domains, percentage
info.registration_trends  # daily, weekly, monthly, all_time TrendPoints
info.total_sublevels      # 27
info.sublevels            # domain, cheapest_registration
```

`RegistrarOffer` fields: `registrar`, `registrar_id`, `registration`, `registration_regular`, `renewal`, `renewal_regular`, `transfer`, `transfer_regular`, `whois_privacy` (`None` if unsupported), `restore`, promo codes per price type, `payment_methods`, `free_features`, `features`, `value_score`, `promos`, `terms`, `notes`.

Pass `include_registrars=False` or `include_sublevels=False` to skip the extra requests; the rows embedded in the page (first 10) are kept.

### `tldRegistrars(tld, limit=None)` and `tldSublevels(tld, limit=None)`

Standalone fetches for just those tables, returning the same objects as `info.registrars` and `info.sublevels`. `limit` caps the number of rows.

### `registrars(active_only=False)`

The registrar directory from `/registrars`. The page shows 58 active registrars; the embedded data has 173 including inactive ones.

Each `Registrar` has `id`, `name`, `slug`, `payment_methods`, `total_tlds`, `cheapest_registration_count`, `cheapest_renewal_count`, `cheapest_transfer_count`, `active`.

### `promoCodes()`

Active promo codes from `/promo-codes`.

Each `PromoCode` has `code`, `registrar_id`, `registrar_name`, `registrar_slug`, `uses` (limit per customer or `None`), `end_date`, `tlds` (`PromoTld(tld, price_type, final_price)`), and `tld_names`.

### `registrarInfo(registrar, include_tlds=True, include_promos=True, include_visit_url=True)`

A registrar's detail page, e.g. `/registrars/spaceship`. Accepts a slug (`"spaceship"`, `"123-reg"`), internal id (`"123reg"`) or full URL.

```python
info = registrarInfo("spaceship")
info.id, info.slug, info.name, info.url
info.headline, info.tagline
info.visit_url                            # where the "Visit" button points
info.total_tlds
info.cheapest_registration_count
info.cheapest_renewal_count
info.cheapest_transfer_count
info.prices_updated_at
info.profile                              # company profile key/value rows
info.about                                # long description
info.promos                               # PromoCode list for this registrar
info.tlds                                 # RegistrarTld rows
```

`RegistrarTld` row: `tld`, `registration`, `renewal`, `transfer`, `whois_privacy` (this registrar's prices), `cheapest_registration`, `cheapest_renewal`, `cheapest_transfer` (best across all registrars), `popularity`, `whois_privacy_supported`, `dnssec_supported`.

Raises `RegistrarNotFoundError` for unknown registrars.

### `registrarTlds(registrar, limit=None, start_at=0)`

Just a registrar's TLD price table (`RegistrarTld` rows), sorted by popularity. Accepts slug, id or URL. `limit` and `start_at` page through it.

### `configure(**kwargs)`

```python
import tldlist

tldlist.configure(min_interval=2.0)      # seconds between requests (default 1.0; 0 disables)
tldlist.configure(timeout=30.0, max_retries=4, retry_backoff=0.75)
tldlist.configure(impersonate="chrome")  # pin one curl_cffi profile
tldlist.configure(proxy="http://user:pass@host:8080")   # or "socks5://host:1080"; None clears
tldlist.configure(proxies={"http": "http://host:8080", "https": "http://host:8080"})
```

Invalid values raise `InvalidInputError`; unknown option names raise `TypeError`.
Transient failures (5xx, 429, Cloudflare challenges, timeouts, connection errors) are retried automatically. For debug logs: `logging.getLogger("tldlist").setLevel(logging.DEBUG)`.

## Errors

All errors inherit from `tldlist.TldListError`:

`TldListConnectionError`, `NotFoundError`, `TldNotFoundError`, `RegistrarNotFoundError`, `AvailabilityUnknownError`, `CaptchaRequiredError`, `RateLimitedError`, `ServiceUnavailableError`, `InvalidInputError`.

## How it works

tld-list.com has no public API and sits behind Cloudflare. Plain `requests` gets a "Just a moment..." challenge page. This library:

1. Uses `curl_cffi` with browser impersonation so requests pass the Cloudflare check.
2. Calls the same internal Next.js server actions the website uses for availability, price summaries, registrar tables and sub-level tables. If the site changes its action ids, the client finds them again from the site's JavaScript.
3. Reads structured data embedded in each page (market stats, price ranges, promo codes, registrar directory) and parses the `/tld/<name>` and `/registrars/<slug>` HTML for written content.

## Notes

- Unofficial scraping of tld-list.com: if the site changes markup or adds stronger bot protection, the package may need updates.
- Prices are USD `Decimal` values as displayed by tld-list.com. Promo prices often have conditions; check `promo_code`, `regular_price` and `terms`.
- Requests are spaced 1 second apart by default to stay polite.
- Check tld-list.com's terms before heavy or commercial use.

## Development

```bash
python -m pytest -q tests/test_unit.py                 # offline unit tests
TLD_LIST_LIVE=1 python -m pytest -q tests/test_live.py # live tests (opt-in)
python main.py                                         # run every example
```

See [AGENTS.md](AGENTS.md) for internals and contribution notes.
