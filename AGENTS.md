# AGENTS.md

Guide for coding agents working on the `tldlist` package. Read this first.

## What this project is

An **unofficial Python client for live tld-list.com data** (the site has no public API).
It fetches on every call:

- TLD facts + market data (`tldInfoLook`)
- domain availability (`domainSearch`)
- cheapest registrar prices (`ratePerTLD`, `allTlds`)
- per-registrar price tables for a TLD (`tldRegistrars`)
- sub-level domains (`tldSublevels`)
- registrar directory (`registrars`), promo codes (`promoCodes`)
- individual registrar pages (`registrarInfo`, `registrarTlds`)

Not affiliated with tld-list.com. Requires network access in live use.

## Environment & commands

- Python 3.10+ (dev machine: 3.14, Windows 10, Git Bash / PowerShell).
- Dependencies: `curl_cffi` (browser TLS impersonation, passes Cloudflare) and
  `beautifulsoup4` (HTML parsing).
- Run from the repo root; the `tldlist/` package is importable in place.
  Optional editable install: `pip install -e .` (`pyproject.toml`, setuptools).

```bash
# offline unit tests (no network, fast)
python -m pytest -q tests/test_unit.py

# live tests (hit tld-list.com, ~25s)
PYTHONIOENCODING=utf-8 TLD_LIST_LIVE=1 python -m pytest -q tests/test_live.py
# PowerShell:  $env:TLD_LIST_LIVE = "1"; python -m pytest -q tests/test_live.py

# runnable examples (one per public feature)
python main.py --list          # list example names
python main.py                 # run all examples (~20s, 15 examples)
python main.py domain_search   # run selected example(s)

# quick smoke test
PYTHONIOENCODING=utf-8 python -c "import tldlist; print(tldlist.ratePerTLD('.best'))"
```

On Windows Git Bash, prefix commands with `PYTHONIOENCODING=utf-8` when output
may contain non-ASCII (site text contains arrows/quotes that crash cp1251).
Default `min_interval` is 1.0s between requests; tests/demo lower it to 0.25–0.5s.
Do not hammer the site.

## File map

```
tldlist/
  __init__.py      public exports + __version__ (keep __all__ in sync)
  _client.py       HTTP layer: curl_cffi sessions, Cloudflare retry/rotation,
                   throttle, proxy settings, Next.js server-action caller,
                   action-id discovery, configure()
  _flight.py       Next.js RSC "flight" payload helpers: extract_flight(),
                   decode_json_after(), parse_iso_datetime(),
                   resolve_flight_refs()
  _models.py       all frozen dataclasses + as_dict() (JSON-serializable via _plain)
  _validation.py   TLD/domain normalization + validate_int_option
  _availability.py domainSearch
  _rates.py        ratePerTLD, allTlds (+ _parse_registrar_price shared helper)
  _tld_info.py     tldInfoLook, tldRegistrars, tldSublevels; parse_tld_page()
  _directory.py    registrars(), promoCodes() (/registrars, /promo-codes)
  _registrar.py    registrarInfo(), registrarTlds() (/registrars/<slug>)
  _exceptions.py   exception hierarchy
  py.typed         PEP 561 marker
main.py            runnable example per public feature (EXAMPLES dict + runner)
README.md          user documentation
tests/test_unit.py offline tests (synthetic HTML/flight payloads, monkeypatched _client)
tests/test_live.py live tests, skipped unless TLD_LIST_LIVE is set
```

## How it works (must-know internals)

tld-list.com is a **Next.js App Router** app behind **Cloudflare**. Plain
`requests` gets a 403 "Just a moment..." challenge. The library:

1. Uses `curl_cffi` sessions with `impersonate` profiles `chrome`, `chrome136`,
   `safari` (rotation with fresh sessions + backoff on failure). Older profiles
   (chrome124/131, firefox, edge101) get challenged — don't use them.
   `_send()` retries 5xx, 429 (honors `Retry-After`, capped 30s), Cloudflare
   403 challenges, timeouts and connection errors. Proxies are passed per
   request via `configure(proxy=...)` / `configure(proxies=...)`.
2. Calls **internal Next.js server actions** (the same ones the website UI
   uses) by POSTing to `/domain-name-search` with headers
   `Next-Action: <action id>`, `Content-Type: text/plain;charset=UTF-8`,
   `Accept: text/x-component`, `Origin`/`Referer` set. Body is JSON array of
   positional args, e.g. `json.dumps([{"tldName": "com", ...}])`.
   Response is RSC "flight" text: lines like `0:{...}` / `1:{...}`; the object
   containing `"success"` is the result; `{"success": false, "error": CODE}`
   maps to `CAPTCHA_REQUIRED`, `RATE_LIMIT_EXCEEDED`, `SERVICE_UNAVAILABLE`
   exceptions. `call_action()` returns `result["data"]` (dict or list or str
   depending on action).
3. Action ids live in `_client._DEFAULT_ACTION_IDS`. If the site redeploys and
   ids change, `_discover_action()` rescans JS chunks from `/domain-name-search`,
   `/tld/com`, `/registrars/spaceship` for `createServerReference)("<id>",...,"<name>")`
   and retries. Keep the 32–64 hex regex broad (ids are 42 hex chars currently).
4. Pages embed their props as `self.__next_f.push([1, "..."])` chunks.
   `_flight.extract_flight(html)` concatenates and decodes them; regex +
   `JSONDecoder.raw_decode` pulls structured data (stats, market share,
   registrar tables, promo lists, directory). Flight back-references look like
   `"$1:data:rows:0:register:terms"` — **colon-separated** paths resolved by
   `resolve_flight_refs()` (called automatically inside `call_action`).
5. Written content on `/tld/<name>` and `/registrars/<slug>` pages is parsed
   with BeautifulSoup (`parse_tld_page`, `parse_registrar_page`). Cloudflare
   obfuscates emails with `data-cfemail`; `_registrar._deobfuscate_emails`
   decodes them.

### Server actions and their quirks

| Action name | Args (single object in list unless noted) | Notes |
| --- | --- | --- |
| `searchDomainsAvailability` | `[["domain1", "domain2", ...]]` (arg is a list) | **Quirk:** checks `<first label>.<tld>` for every entry using the FIRST domain's label. `_availability` groups domains by first label. Statuses: `available`, `unavailable`, `premium-available`, `premium-unavailable`, `unknown`. `unknown` raises `AvailabilityUnknownError`. |
| `getTldsSummary` | `{"limit", "startAt", "sortBy", "sortDesc", "filters"}` | `filters: {"nameSearch": "best"}` is a substring match — always exact-match `row["name"]` in Python. Max `limit` 500; paginate with `totalCount`. Returns `{"tlds": [...], "totalCount": N}`. |
| `getTldRegistrars` | `{"tldName", "limit", "startAt", "sortBy": "price._register", "sortDesc", "filters"}` | Returns bare **list** of registrar offers (not dict). |
| `getTldSublevels` | `{"tldName", "limit", "startAt", "sortBy": "name", "sortDesc", "filters"}` | Returns bare **list** of sub-level rows. |
| `getRegistrarTlds` | `{"registrarId", "limit", "startAt", "sortBy": "clicks", "sortDesc", "filters"}` | `registrarId` is the **internal id**, not the URL slug (`123-reg` → `123reg`; extract from page flight `"registrarId":"..."`). Returns `{"rows": [...], "totalCount": N}`. Rows contain flight refs for repeated terms/notes/features (auto-resolved). |
| `getRegistrarHref` | positional args: `[registrarId, None, None, "en"]` | Returns visit/affiliate URL string. |

Real-world data quirks already handled — preserve these:
- Prices from actions are **integer cents USD**; models convert to `Decimal`
  dollars via `_money` / `_cents`. `valueScore` is passed through as float.
- `dnssecSupported` can be `True`, `False`, or the string `"$undefined"` → `None`.
- `whoisPrivacyPrice` is absent when WHOIS privacy is unsupported → `None`;
  `0` means free (`Decimal("0.00")`).
- Promo `endDate` in flight payloads has a `$D` prefix (`"$D2026-12-31T00:00:00.000Z"`);
  `parse_iso_datetime` strips it. `uses` is `1` → "Limit 1 per customer", `None` = unlimited.
- TLD pages embed only the first 10 registrars/sub-levels + `totalRegistrars` /
  `totalSublevels`. `tldInfoLook` compares and fetches the rest via actions.
  `tldInfoLook(..., include_registrars=False)` / `include_sublevels=False` skips
  those extra requests (embedded rows kept).
- `tldInfoLook` "About" rows vary by TLD (`Entity/Country`, `Intended usage`
  only on some, e.g. `.com`). Use `.get`-style tolerance, never assume presence.
- All parsing functions are tolerant: missing sections/keys → `None` / empty
  tuples, never crash.

## Public API (see README.md for full field docs and main.py for runnable examples)

Functions exported from `tldlist`:
`tldInfoLook(tld, *, include_registrars=True, include_sublevels=True)`,
`domainSearch(domain_or_list)`, `ratePerTLD(tld)`,
`allTlds(limit=None, start_at=0, page_size=500)`,
`tldRegistrars(tld, limit=None)`, `tldSublevels(tld, limit=None)`,
`registrars(active_only=False)`, `promoCodes()`,
`registrarInfo(registrar, *, include_tlds=True, include_promos=True, include_visit_url=True)`,
`registrarTlds(registrar, limit=None, start_at=0)`, `configure(**kwargs)`.

Models (frozen dataclasses, all with JSON-safe `.as_dict()`):
`TldInfo`, `TldPolicies`, `TldRegistry`, `TldSyntax`, `NameServer`, `LaunchEvent`,
`Article`, `FaqItem`, `TldPriceRange`, `MarketShareEntry`, `RegistrationTrends`,
`TrendPoint`, `RegistrarOffer`, `RegistrarPromo`, `Sublevel`, `TldRates`,
`RegistrarPrice`, `ThreeYearValue`, `DomainResult`, `Registrar`, `PromoCode`,
`PromoTld`, `RegistrarTld`, `RegistrarInfo`.

Exceptions: `TldListError` base; `TldListConnectionError`, `NotFoundError`,
`TldNotFoundError`, `RegistrarNotFoundError`, `AvailabilityUnknownError`,
`CaptchaRequiredError`, `RateLimitedError`, `ServiceUnavailableError`,
`InvalidInputError`.

Key semantics:
- `DomainResult.__bool__` is `taken` (so `if domainSearch("x")` = "is taken");
  `.taken`, `.available`, `.premium`, `.status`, `.is_taken`, `.is_available`.
  `unknown` status raises `AvailabilityUnknownError` instead of returning falsy.
- `TldRates` has camelCase aliases `firstYear` / `threeYears` for the original
  pseudo-code; snake_case (`first_year`, `three_year`) is primary.
- `ThreeYearValue.total == registration + 2 * renewal` (computed).
- Registrar acceptors (`registrarInfo`, `registrarTlds`) take a slug, internal
  id, or full tld-list.com URL; slug/id mismatch (`123-reg` → `123reg`) is
  resolved automatically (`registrarTlds` falls back to fetching the page when
  the action returns no rows for the given value).

## Conventions

- Prices: `Decimal` USD (quantized 0.01). Don't switch to float.
- Inputs normalized via `_validation`: TLD `.best`/`best`/`.BEST` → `best`,
  multi-label `co.uk` supported; domains lowercased, IDN → punycode, validated.
- Options validated with `validate_int_option` → `InvalidInputError` (subclass
  of `ValueError`). Unknown `configure()` keys → `TypeError`.
- `as_dict()` results must stay `json.dumps`-able: `_models._plain` converts
  `Decimal`→str, `datetime`/`date`→ISO string, tuples→lists. Use it in any new
  model's `as_dict()` (or `_plain(asdict(self))`).
- New public names must be exported in `tldlist/__init__.py` (`__all__`) and
  documented in `README.md`; bump `__version__` and `pyproject.toml` version
  together on user-visible feature releases (currently 0.3.0).
- No caching: every call fetches live data (by design).
- Thread safety: `_client` uses thread-local sessions, a throttle lock, and a
  lock around action discovery. Keep new state thread-safe.
- Every example in `main.py` is a standalone `example_*` function registered in
  `EXAMPLES`; add one for any new feature. Keep output clear — users copy it
  into docs.
- Import private helpers within the package freely (e.g. `_tld_info._cents`,
  `_rates._parse_registrar_price`, `_directory._parse_promo`), but no cycles:
  `_registrar` → `_directory`, `_tld_info`, `_rates`; `_tld_info` → `_rates`,
  `_client`, `_flight`; `_client` → `_flight`.

## Adding / changing things

- **New API function**: add parser + function in the relevant `_module.py` or a
  new module; add models to `_models.py`; export in `__init__.py`; add offline
  unit tests (synthetic HTML/flight payload with `monkeypatch.setattr(_client, ...)`)
  + live test in `tests/test_live.py`; add `example_*` in `main.py`; update README.
- **Site changed / action stopped working**: run with
  `logging.getLogger("tldlist").setLevel(logging.DEBUG)`. Check whether an action
  id changed: `_client._discover_action(name)` rescans page JS chunks. Inspect a
  fetched page with `curl_cffi` (`impersonate="chrome"`): save HTML, call
  `_flight.extract_flight(html)` and grep for the prop names (`initialRegistrars`,
  `initialRows`, `data`, `promos`, ...). Update regexes/ids; add a unit test
  fixture reflecting the new shape.
- **Testing parsing offline**: save a live page HTML once, feed to
  `parse_tld_page("com", html)` / `parse_registrar_page("spaceship", html)` —
  no network. Unit tests must never require network; live tests are opt-in via
  `TLD_LIST_LIVE`.
- **Debugging availability/actions quickly**:
  ```python
  import json, tldlist
  from tldlist._client import _client
  tldlist.configure(min_interval=0)
  data = _client.call_action("getTldsSummary", [{"limit": 5, "startAt": 0,
      "sortBy": "clicks", "sortDesc": True, "filters": {"nameSearch": "best"}}])
  print(json.dumps(data)[:500])
  ```
- **Timeouts / Cloudflare**: if live tests fail with `TldListConnectionError`,
  the site may be challenging `chrome`; try `tldlist.configure(impersonate="chrome136")`
  or `"safari"`, or a proxy (`configure(proxy="http://...")`). Don't disable
  rotation/retry logic.
- **Scratch files**: remove any temporary `.scratch/` directory before finishing.
