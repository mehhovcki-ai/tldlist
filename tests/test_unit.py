"""Offline unit tests (no network). Run with: pytest -q"""

from __future__ import annotations

from decimal import Decimal

import pytest

from tldlist._client import _extract_action_result
from tldlist._exceptions import InvalidInputError, TldListError
from tldlist._models import DomainResult
from tldlist._rates import _parse_row
from tldlist._tld_info import parse_tld_page
from tldlist._validation import normalize_domain, normalize_tld


# ---------------------------------------------------------------------------
# validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(".best", "best"), ("best", "best"), ("  .BEST ", "best"), ("co.uk", "co.uk")],
)
def test_normalize_tld(raw, expected):
    assert normalize_tld(raw) == expected


@pytest.mark.parametrize("raw", ["", ".", "..", "bad tld", "-bad.com", "a..b", 123])
def test_normalize_tld_invalid(raw):
    with pytest.raises(InvalidInputError):
        normalize_tld(raw)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Paws.Best", "paws.best"),
        ("paws.best.", "paws.best"),
        (" bücher.de ", "xn--bcher-kva.de"),
    ],
)
def test_normalize_domain(raw, expected):
    assert normalize_domain(raw) == expected


@pytest.mark.parametrize("raw", ["", "paws", "not a domain", "a..b.com", "-a.com"])
def test_normalize_domain_invalid(raw):
    with pytest.raises(InvalidInputError):
        normalize_domain(raw)


# ---------------------------------------------------------------------------
# DomainResult
# ---------------------------------------------------------------------------


def test_domain_result_semantics():
    taken = DomainResult("paws.best", "unavailable")
    free = DomainResult("zzz.best", "available")
    premium_free = DomainResult("paws.best", "premium-available")
    premium_taken = DomainResult("paws.best", "premium-unavailable")

    assert taken.taken and not taken.available and bool(taken) is True
    assert free.available and not free.taken and bool(free) is False
    assert premium_free.available and premium_free.premium and not premium_free.taken
    assert premium_taken.taken and premium_taken.premium and bool(premium_taken) is True
    assert taken.is_taken and free.is_available


# ---------------------------------------------------------------------------
# server-action response parsing
# ---------------------------------------------------------------------------


def test_extract_action_result():
    body = (
        '0:{"a":"$@1","q":"","i":false,"b":"abc"}\n'
        '1:{"success":true,"data":{"domains":'
        '[{"name":"paws.best","status":"unavailable"}]},"error":null}'
    )
    result = _extract_action_result(body)
    assert result["success"] is True
    assert result["data"]["domains"][0]["status"] == "unavailable"


def test_extract_action_result_server_error():
    with pytest.raises(TldListError):
        _extract_action_result('0:{"a":"$@1"}\n1:E{"digest":"123"}')


def test_extract_action_result_garbage():
    with pytest.raises(TldListError):
        _extract_action_result("<html>nope</html>")


# ---------------------------------------------------------------------------
# ratePerTLD row parsing
# ---------------------------------------------------------------------------

_BEST_ROW = {
    "name": "best",
    "cheapRegister": {
        "registrarName": "Spaceship",
        "price": 98,
        "promo": "SPSR86",
        "priceorig": 168,
        "priceType": "register",
        "registrarId": "spaceship",
        "freeFeatures": [{"name": "dns"}, {"name": "whois-privacy"}],
        "terms": {"limit-per-customer": {"amount": 1}},
    },
    "cheapRenewal": {"registrarName": "Sav", "price": 1578, "priceType": "renewal"},
    "cheapTransfer": {
        "registrarName": "Wix",
        "price": 1195,
        "promo": "DOM50",
        "priceorig": 2390,
        "priceType": "transfer",
    },
    "bestValue": {
        "registrarName": "Netim",
        "priceRegister": 100,
        "priceRenewal": 2550,
        "valueScore": 11.37,
        "registrarId": "netim",
    },
    "clicks": 22051,
    "whoisPrivacy": True,
    "dnssecSupported": True,
}


def test_parse_row_full():
    rates = _parse_row(_BEST_ROW, "best")
    assert rates.tld == ".best"
    assert rates.first_year.registrar == "Spaceship"
    assert rates.first_year.price == Decimal("0.98")
    assert rates.first_year.regular_price == Decimal("1.68")
    assert rates.first_year.promo_code == "SPSR86"
    assert rates.first_year.free_features == ("dns", "whois-privacy")
    assert rates.renewal.price == Decimal("15.78")
    assert rates.transfer.price == Decimal("11.95")
    assert rates.transfer.promo_code == "DOM50"
    assert rates.three_year.registrar == "Netim"
    assert rates.three_year.registration == Decimal("1.00")
    assert rates.three_year.renewal == Decimal("25.50")
    assert rates.three_year.total == Decimal("52.00")
    assert rates.popularity == 22051
    assert rates.whois_privacy is True
    assert rates.dnssec_supported is True
    # camelCase aliases from the original pseudo-code
    assert rates.firstYear is rates.first_year
    assert rates.threeYears is rates.three_year


def test_parse_row_sparse():
    row = {
        "name": "bestbuy",
        "cheapRegister": {"promo": None, "priceType": "register"},
        "cheapRenewal": {"promo": None, "priceType": "renewal"},
        "cheapTransfer": {"promo": None, "priceType": "transfer"},
        "bestValue": None,
        "clicks": 998,
        "whoisPrivacy": False,
        "dnssecSupported": "$undefined",
    }
    rates = _parse_row(row, "bestbuy")
    assert rates.first_year is None
    assert rates.renewal is None
    assert rates.transfer is None
    assert rates.three_year is None
    assert rates.whois_privacy is False
    assert rates.dnssec_supported is None


# ---------------------------------------------------------------------------
# tldInfoLook HTML parsing
# ---------------------------------------------------------------------------

_TLD_PAGE = """
<html><body>
<div class="group">
  <p>The .test extension is a sample TLD for tests.</p>
  <button>Read more</button>
</div>
<section><div>
  <h2>About the .test domain</h2>
  <div>
    <div class="flex"><div class="w-3/5"><p class="font-bold">Categories</p><p>desc</p></div>
      <div class="flex-1"><p>Miscellaneous, New gTLDs</p></div></div>
    <div class="flex"><div class="w-3/5"><p class="font-bold">Domain level</p><p>desc</p></div>
      <div class="flex-1"><p>Top-level domain</p></div></div>
    <div class="flex"><div class="w-3/5"><p class="font-bold">Type</p><p>desc</p></div>
      <div class="flex-1"><p>gTLD</p></div></div>
    <div class="flex"><div class="w-3/5"><p class="font-bold">New gTLD</p><p>desc</p></div>
      <div class="flex-1"><p>Yes</p></div></div>
  </div>
</div></section>
<section><div>
  <h2>.test policies</h2>
  <div>
    <div class="flex"><div class="w-3/5"><p class="font-bold">Restrictions</p><p>desc</p></div>
      <div class="flex-1"><p>No known restrictions</p></div></div>
    <div class="flex"><div class="w-3/5"><p class="font-bold">Local presence required</p><p>desc</p></div>
      <div class="flex-1"><p>No</p></div></div>
    <div class="flex"><div class="w-3/5"><p class="font-bold">DNSSEC supported</p><p>desc</p></div>
      <div class="flex-1"><p>Yes</p></div></div>
    <div class="flex"><div class="w-3/5"><p class="font-bold">Premium domains</p><p>desc</p></div>
      <div class="flex-1"><p>Registrations</p></div></div>
    <div class="flex"><div class="w-3/5"><p class="font-bold">Minimum registration years</p><p>desc</p></div>
      <div class="flex-1"><p>1</p></div></div>
    <div class="flex"><div class="w-3/5"><p class="font-bold">Maximum registration years</p><p>desc</p></div>
      <div class="flex-1"><p>10</p></div></div>
    <div class="flex"><div class="w-3/5"><p class="font-bold">Minimum renewal years</p><p>desc</p></div>
      <div class="flex-1"><p>1</p></div></div>
  </div>
</div></section>
<section><div><div>
  <div><h2>.test registry</h2>
    <div>
      <div class="flex"><div class="w-3/5"><p class="font-bold">Registry website</p><p>desc</p></div>
        <div class="flex-1"><p>https://registry.test</p></div></div>
      <div class="flex"><div class="w-3/5"><p class="font-bold">WHOIS server</p><p>desc</p></div>
        <div class="flex-1"><p>whois.nic.test</p></div></div>
      <div class="flex"><div class="w-3/5"><p class="font-bold">Sponsor</p><p>desc</p></div>
        <div class="flex-1"><p>Test Sponsor Ltd</p></div></div>
      <div class="flex"><div class="w-3/5"><p class="font-bold">Sponsor address</p><p>desc</p></div>
        <div class="flex-1"><p>1 Test Street</p></div></div>
    </div>
  </div>
  <div><h2>.test domain syntax</h2>
    <div>
      <div class="flex"><div class="w-3/5"><p class="font-bold">Minimum registerable characters</p><p>desc</p></div>
        <div class="flex-1"><p>3</p></div></div>
      <div class="flex"><div class="w-3/5"><p class="font-bold">Maximum registerable characters</p><p>desc</p></div>
        <div class="flex-1"><p>63</p></div></div>
    </div>
  </div>
</div></div></section>
<section><div>
  <div><h2>.test root nameservers</h2><p>intro</p></div>
  <div><table><thead><tr><th><span>Host name</span></th><th><span>IPv4 address</span></th>
  <th><span>IPv6 address</span></th></tr></thead>
  <tbody><tr><td><span class="font-bold">a.nic.test</span></td><td><span>192.0.2.1</span></td>
  <td><span>2001:db8::1</span></td></tr></tbody></table></div>
</div></section>
<section><div>
  <div><h2>.test launch schedule</h2></div>
  <div><table><thead><tr><th><span>Period</span></th><th><span>Type</span></th>
  <th><span>Start</span></th><th><span>End</span></th></tr></thead>
  <tbody><tr><td><span class="font-bold">Sunrise</span><span>Early access</span></td>
  <td><span></span></td><td><span>2020-01-01</span></td><td><span>2020-02-01</span></td></tr>
  <tr><td><span class="font-bold">Delegated</span><span>Into root</span></td>
  <td><span></span></td><td><span>2019-12-01</span></td><td><span></span></td></tr>
  </tbody></table></div>
</div></section>
<section><div>
  <h2>All you need to know about .test domains</h2>
  <div><div><button><h3>.test facts</h3></button>
    <div><div><div class="rich-text rich-table"><p>Fact one.</p><p>Fact two.</p></div></div></div>
  </div></div>
</div></section>
<section><div>
  <h2>.test frequently asked questions</h2>
  <div><div><button><h3>What is .test?</h3></button>
    <div><div><div class="rich-text rich-table"><p>A test TLD.</p></div></div></div>
  </div></div>
</div></section>
<section><div>
  <h2>Sources</h2>
  <ul><li><a href="https://example.org/source">source</a></li>
  <li><a href="/relative">ignored</a></li></ul>
</div></section>
</body></html>
"""


def test_parse_tld_page():
    info = parse_tld_page("test", _TLD_PAGE)
    assert info.tld == ".test"
    assert info.url == "https://tld-list.com/tld/test"
    assert info.description == "The .test extension is a sample TLD for tests."
    assert info.categories == ("Miscellaneous", "New gTLDs")
    assert info.domain_level == "Top-level domain"
    assert info.type == "gTLD"
    assert info.new_gtld is True

    assert info.policies.restrictions == "No known restrictions"
    assert info.policies.local_presence_required is False
    assert info.policies.dnssec_supported is True
    assert info.policies.premium_domains == "Registrations"
    assert info.policies.min_registration_years == 1
    assert info.policies.max_registration_years == 10
    assert info.policies.min_renewal_years == 1

    assert info.registry.website == "https://registry.test"
    assert info.registry.whois_server == "whois.nic.test"
    assert info.registry.sponsor == "Test Sponsor Ltd"
    assert info.registry.sponsor_address == "1 Test Street"
    assert info.syntax.min_length == 3
    assert info.syntax.max_length == 63

    assert len(info.nameservers) == 1
    ns = info.nameservers[0]
    assert (ns.host, ns.ipv4, ns.ipv6) == ("a.nic.test", "192.0.2.1", "2001:db8::1")

    assert len(info.launch_schedule) == 2
    assert info.launch_schedule[0].period == "Sunrise"
    assert info.launch_schedule[0].description == "Early access"
    assert info.launch_schedule[0].start == "2020-01-01"
    assert info.launch_schedule[0].end == "2020-02-01"
    assert info.launch_schedule[1].period == "Delegated"
    assert info.launch_schedule[1].end is None

    assert [a.title for a in info.articles] == [".test facts"]
    assert info.articles[0].body == "Fact one.\nFact two."
    assert [f.question for f in info.faq] == ["What is .test?"]
    assert info.faq[0].answer == "A test TLD."
    assert info.sources == ("https://example.org/source",)


def test_tld_info_as_dict_is_json_friendly():
    import json

    info = parse_tld_page("test", _TLD_PAGE)
    json.dumps(info.as_dict())  # must not raise


# ---------------------------------------------------------------------------
# Flight payload parsing (stats, market share, registrars, sublevels)
# ---------------------------------------------------------------------------


def _page_with_flight(payload: str) -> str:
    import json

    literal = json.dumps(payload)
    return (
        "<html><body>"
        f"<script>self.__next_f.push([1,{literal}])</script>"
        "</body></html>"
    )


def test_extract_flight_handles_escapes_and_multiple_chunks():
    from tldlist._flight import extract_flight

    html = (
        '<script>self.__next_f.push([1,"hello \\"world\\"\\n"])</script>'
        '<script>self.__next_f.push([1,"second"])</script>'
    )
    assert extract_flight(html) == 'hello "world"\nsecond'


_REGISTRAR_RAW = {
    "_id": "spaceship",
    "name": "Spaceship",
    "features": ["dns", "whois-privacy", "email-forward"],
    "promo": [
        {
            "_id": "sheet-com67-2026",
            "type": "price",
            "_amount": 380,
            "end": "2026-12-31T00:00:00.000Z",
            "code": "COM67",
            "pricetype": ["register"],
        },
        {
            "_id": "sheet-dom50-2026",
            "type": "discount-percent",
            "_amount": 5000,
            "code": "DOM50",
            "pricetype": ["register", "transfer"],
        },
    ],
    "priceorig": {"_register": 968, "_renewal": None, "_transfer": 1038},
    "price": {
        "_register": 380,
        "_renewal": 1088,
        "_transfer": 394,
        "_whoisprivacy": 0,
        "_restore": 5000,
    },
    "terms": {"limit-per-customer": {"amount": 1}},
    "notes": {},
    "valueScore": 13.85,
    "promoApplied": {"register": ["sheet-com67-2026"], "renewal": [], "transfer": []},
    "paymentMethods": ["cc", "paypal", "bitcoin"],
    "freeFeatures": [{"name": "dns"}, {"name": "whois-privacy"}],
}


def test_parse_registrar_offer():
    from tldlist._tld_info import parse_registrar_offer

    offer = parse_registrar_offer(_REGISTRAR_RAW)
    assert offer.registrar_id == "spaceship"
    assert offer.registrar == "Spaceship"
    assert offer.registration == Decimal("3.80")
    assert offer.registration_regular == Decimal("9.68")
    assert offer.renewal == Decimal("10.88")
    assert offer.renewal_regular is None
    assert offer.transfer == Decimal("3.94")
    assert offer.whois_privacy == Decimal("0.00")
    assert offer.supports_whois_privacy is True
    assert offer.restore == Decimal("50.00")
    assert offer.registration_promo_code == "COM67"
    assert offer.renewal_promo_code is None
    assert offer.payment_methods == ("cc", "paypal", "bitcoin")
    assert offer.free_features == ("dns", "whois-privacy")
    assert offer.value_score == 13.85
    assert offer.terms == {"limit-per-customer": {"amount": 1}}
    assert len(offer.promos) == 2
    price_promo, percent_promo = offer.promos
    assert price_promo.code == "COM67" and price_promo.kind == "price"
    assert price_promo.amount == Decimal("3.80")
    assert price_promo.price_types == ("register",)
    assert price_promo.end_date is not None and price_promo.end_date.year == 2026
    assert percent_promo.kind == "discount-percent"
    assert percent_promo.amount == Decimal("50.00")
    assert percent_promo.price_types == ("register", "transfer")


def test_parse_registrar_offer_sparse():
    from tldlist._tld_info import parse_registrar_offer

    offer = parse_registrar_offer({"_id": "x", "name": "X", "price": {"_renewal": 500}})
    assert offer.registration is None
    assert offer.renewal == Decimal("5.00")
    assert offer.whois_privacy is None
    assert offer.supports_whois_privacy is False
    assert offer.promos == ()
    assert parse_registrar_offer({}) is None
    assert parse_registrar_offer(None) is None


def test_parse_sublevel():
    from tldlist._tld_info import parse_sublevel

    sub = parse_sublevel(
        {
            "name": "co.com",
            "cheapestRegistration": {
                "registrarName": "Spaceship",
                "price": 1512,
                "promo": "SPSR86",
                "registrarId": "spaceship",
            },
        }
    )
    assert sub.domain == "co.com"
    assert sub.cheapest_registration.registrar == "Spaceship"
    assert sub.cheapest_registration.price == Decimal("15.12")
    assert sub.cheapest_registration.promo_code == "SPSR86"
    assert parse_sublevel({}) is None


_FLIGHT_PAYLOAD = (
    '{"buildTimestamp":1797519601592.279,"children":['
    '["$","$L6f",null,{"tldName":"test","data":{"daily":'
    '[{"date":"2026-12-02","total":174522},{"date":"2026-12-03","total":170978}],'
    '"weekly":[{"date":"2026-09-14","total":963450}],"monthly":[],"allTime":[]}}],'
    '["$","$L71",null,{"tldName":"test","data":'
    '[{"name":"Godaddy","value":47450932,"percentage":33.3536},'
    '{"name":"Other","value":49655072,"percentage":34.9029}]}],'
    '["$","$L6b",null,{"tldName":"test","initialRegistrars":'
    '[{"_id":"spaceship","name":"Spaceship","price":{"_register":98,"_renewal":1888,'
    '"_transfer":1888,"_whoisprivacy":0},"priceorig":{"_register":168},'
    '"paymentMethods":["cc"],"freeFeatures":[{"name":"dns"}]}],'
    '"totalRegistrars":45,"priceRange":{"min":98,"max":15199},'
    '"initialSorting":[{"id":"registration","desc":false}],"initialPageSize":10,'
    '"minPrices":{"_register":98,"_renewal":1578,"_transfer":1195,"_whoisprivacy":0}}],'
    '["$","$L72",null,{"tldName":"test","initialSublevels":'
    '[{"name":"br.com","cheapestRegistration":{"registrarName":"Namecheap",'
    '"price":500,"registrarId":"namecheap"}}],"totalSublevels":27,'
    '"pageSize":10}]}]}'
)


def test_parse_tld_page_flight_extras():
    from datetime import datetime, timezone

    html = _TLD_PAGE.replace(
        "</body>",
        f"<script>self.__next_f.push([1,{__import__('json').dumps(_FLIGHT_PAYLOAD)}])</script></body>",
    )
    info = parse_tld_page("test", html)

    assert info.prices_updated_at == datetime.fromtimestamp(
        1797519601592.279 / 1000.0, tz=timezone.utc
    )
    assert info.price_range is not None
    assert info.price_range.min_registration == Decimal("0.98")
    assert info.price_range.max_registration == Decimal("151.99")
    assert info.price_range.min_renewal == Decimal("15.78")
    assert info.price_range.min_transfer == Decimal("11.95")
    assert info.price_range.min_whois_privacy == Decimal("0.00")

    assert info.total_registrars == 45
    assert len(info.registrars) == 1
    assert info.registrars[0].registrar == "Spaceship"
    assert info.registrars[0].registration == Decimal("0.98")

    assert [m.name for m in info.market_share] == ["Godaddy", "Other"]
    assert info.market_share[0].domains == 47450932
    assert info.market_share[0].percentage == pytest.approx(33.3536)

    assert info.registration_trends is not None
    assert len(info.registration_trends.daily) == 2
    assert info.registration_trends.daily[0].date == __import__("datetime").date(
        2026, 12, 2
    )
    assert info.registration_trends.daily[0].total == 174522
    assert len(info.registration_trends.weekly) == 1
    assert info.registration_trends.monthly == ()
    assert info.registration_trends.all_time == ()

    assert info.total_sublevels == 27
    assert len(info.sublevels) == 1
    assert info.sublevels[0].domain == "br.com"
    assert info.sublevels[0].cheapest_registration.price == Decimal("5.00")

    import json

    json.dumps(info.as_dict())  # Decimal/datetime/date must all be serializable


def test_parse_tld_page_without_flight_data_has_empty_extras():
    info = parse_tld_page("test", _TLD_PAGE)
    assert info.prices_updated_at is None
    assert info.price_range is None
    assert info.total_registrars is None
    assert info.registrars == ()
    assert info.market_share == ()
    assert info.registration_trends is None
    assert info.sublevels == ()


# ---------------------------------------------------------------------------
# registrars() and promoCodes()
# ---------------------------------------------------------------------------


def test_registrars_parsing(monkeypatch):
    from tldlist import registrars
    from tldlist._client import _client

    payload = (
        '{"registrars":['
        '{"_id":"101domain","name":"101domain","slug":"101domain",'
        '"paymentMethods":["cc","paypal"],"totalTlds":1865,'
        '"cheapestRegisterCount":157,"cheapestRenewalCount":143,'
        '"cheapestTransferCount":203,"active":true},'
        '{"_id":"old","name":"Old Reg","slug":"old-reg",'
        '"paymentMethods":[],"totalTlds":0,"cheapestRegisterCount":0,'
        '"cheapestRenewalCount":0,"cheapestTransferCount":0,"active":false}'
        "]}"
    )
    monkeypatch.setattr(_client, "get_html", lambda path: _page_with_flight(payload))

    everyone = registrars()
    assert [r.id for r in everyone] == ["101domain", "old"]
    first = everyone[0]
    assert first.name == "101domain" and first.slug == "101domain"
    assert first.payment_methods == ("cc", "paypal")
    assert first.total_tlds == 1865
    assert first.cheapest_registration_count == 157
    assert first.cheapest_renewal_count == 143
    assert first.cheapest_transfer_count == 203
    assert first.active is True
    assert everyone[1].active is False
    assert [r.id for r in registrars(active_only=True)] == ["101domain"]


def test_promo_codes_parsing(monkeypatch):
    from tldlist import promoCodes
    from tldlist._client import _client

    payload = (
        '{"promos":['
        '{"promoCode":"COM67","registrarId":"spaceship","tlds":'
        '[{"name":"com","priceType":"register","finalPrice":380}],'
        '"endDate":"$D2026-12-31T00:00:00.000Z","uses":1,'
        '"registrarName":"Spaceship","registrarSlug":"spaceship"},'
        '{"promoCode":"UK36","registrarId":"spaceship","tlds":'
        '[{"name":"co.uk","priceType":"register","finalPrice":224},'
        '{"name":"uk","priceType":"register","finalPrice":224}],'
        '"endDate":null,"uses":null,'
        '"registrarName":"Spaceship","registrarSlug":"spaceship"}'
        "]}"
    )
    monkeypatch.setattr(_client, "get_html", lambda path: _page_with_flight(payload))

    promos = promoCodes()
    assert [p.code for p in promos] == ["COM67", "UK36"]
    first = promos[0]
    assert first.registrar_id == "spaceship"
    assert first.registrar_name == "Spaceship"
    assert first.registrar_slug == "spaceship"
    assert first.uses == 1
    assert first.end_date is not None and first.end_date.year == 2026
    assert len(first.tlds) == 1
    assert first.tlds[0].tld == ".com"
    assert first.tlds[0].price_type == "register"
    assert first.tlds[0].final_price == Decimal("3.80")
    assert promos[1].uses is None and promos[1].end_date is None
    assert promos[1].tld_names == (".co.uk", ".uk")
    import json

    json.dumps([p.as_dict() for p in promos])


# ---------------------------------------------------------------------------
# Registrar detail pages (registrarInfo / registrarTlds)
# ---------------------------------------------------------------------------


def test_resolve_flight_refs():
    from tldlist._flight import resolve_flight_refs

    root = {
        "success": True,
        "data": {
            "rows": [
                {
                    "register": {"terms": {"limit": {"amount": 1}}, "price": 380},
                    "renewal": {
                        "terms": "$1:data:rows:0:register:terms",
                        "price": 1088,
                        "note": "$undefined",
                    },
                }
            ]
        },
    }
    resolved = resolve_flight_refs(root, root)
    renewal = resolved["data"]["rows"][0]["renewal"]
    assert renewal["terms"] == {"limit": {"amount": 1}}
    assert renewal["note"] == "$undefined"  # not a reference; left untouched
    # The original object is not mutated
    assert root["data"]["rows"][0]["renewal"]["terms"] == (
        "$1:data:rows:0:register:terms"
    )


_REGISTRAR_ROW = {
    "name": "com",
    "register": {
        "price": 380,
        "priceorig": 968,
        "priceType": "register",
        "promo": "COM67",
        "terms": {"limit-per-customer": {"amount": 1}},
        "notes": {},
        "freeFeatures": [{"name": "dns"}, {"name": "whois-privacy"}],
    },
    "renewal": {
        "price": 1088,
        "priceorig": None,
        "priceType": "renewal",
        "promo": None,
        "terms": {},
        "notes": {},
        "freeFeatures": [],
    },
    "transfer": {
        "price": 394,
        "priceorig": 1038,
        "priceType": "transfer",
        "promo": "SPSCOMTR",
    },
    "whoisPrivacyPrice": {
        "price": 0,
        "priceorig": None,
        "priceType": None,
        "promo": None,
    },
    "cheapRegister": {
        "registrarName": "Spaceship",
        "price": 380,
        "promo": "COM67",
        "priceorig": 968,
        "priceType": "register",
        "registrarId": "spaceship",
    },
    "cheapRenewal": {
        "registrarName": "Sav",
        "price": 1015,
        "priceType": "renewal",
        "registrarId": "sav",
    },
    "cheapTransfer": {
        "registrarName": "Spaceship",
        "price": 394,
        "priceType": "transfer",
        "registrarId": "spaceship",
    },
    "clicks": 1443072,
    "whoisPrivacy": True,
    "dnssecSupported": True,
}


def test_parse_registrar_tld():
    from tldlist._registrar import parse_registrar_tld

    row = parse_registrar_tld(_REGISTRAR_ROW, "Spaceship", "spaceship")
    assert row.tld == ".com"
    assert row.registration.registrar == "Spaceship"
    assert row.registration.price == Decimal("3.80")
    assert row.registration.regular_price == Decimal("9.68")
    assert row.registration.promo_code == "COM67"
    assert row.registration.price_type == "register"
    assert row.registration.terms == {"limit-per-customer": {"amount": 1}}
    assert row.registration.notes is None
    assert row.registration.free_features == ("dns", "whois-privacy")
    assert row.renewal.price == Decimal("10.88")
    assert row.transfer.price == Decimal("3.94")
    assert row.transfer.promo_code == "SPSCOMTR"
    assert row.whois_privacy.price == Decimal("0.00")
    assert row.whois_privacy.price_type == "whois-privacy"
    assert row.whois_privacy_supported is True
    assert row.cheapest_registration.registrar == "Spaceship"
    assert row.cheapest_renewal.registrar == "Sav"
    assert row.cheapest_renewal.price == Decimal("10.15")
    assert row.cheapest_transfer.registrar == "Spaceship"
    assert row.popularity == 1443072
    assert row.dnssec_supported is True

    sparse = parse_registrar_tld(
        {"name": "in", "whoisPrivacy": False, "dnssecSupported": "$undefined"},
        "Spaceship",
        "spaceship",
    )
    assert sparse.whois_privacy is None
    assert sparse.whois_privacy_supported is False
    assert sparse.dnssec_supported is None
    assert sparse.registration is None
    assert parse_registrar_tld({}) is None


def _cfemail(email: str, key: int = 0x42) -> str:
    return f"{key:02x}" + "".join(f"{byte ^ key:02x}" for byte in email.encode())


def _build_registrar_page(email: str = "hello@123reg.test") -> str:
    import json as _json

    body = f"""
<html><head>
<link rel="canonical" href="https://tld-list.com/registrars/123-reg"/>
</head><body>
<h1 class="mb-3">123 Reg domains</h1>
<p>Find the cheapest domain among 2 TLDs on 123 Reg</p>
<div>
  <div><span>2</span><span>Total TLDs</span></div>
  <div><span>1</span><span>Cheapest Registration</span></div>
  <div><span>0</span><span>Cheapest Renewal</span></div>
  <div><span>1</span><span>Cheapest Transfer</span></div>
</div>
<div class="hidden"><div class="wrapper">
  <section><h2 class="mb-4">123 Reg information</h2><div>
    <div class="flex"><div><p class="mb-1 font-bold">Company Name</p></div>
      <div class="flex-1"><p>123 Reg Ltd</p></div></div>
    <div class="flex"><div><p class="mb-1 font-bold">Year Founded</p></div>
      <div class="flex-1"><p>2000</p></div></div>
    <div class="flex"><div><p class="mb-1 font-bold">Email</p></div>
      <div class="flex-1"><p><span data-cfemail="{_cfemail(email)}">[email&#160;protected]</span></p></div></div>
  </div></section>
  <section><h2 class="mb-4">About 123 Reg</h2>
    <div><p>First paragraph.</p><p>Second paragraph.</p></div>
  </section>
</div></div>
<script>self.__next_f.push([1,__FLIGHT__])</script>
</body></html>
"""
    flight = (
        '{"updatedAt":1797519601592.279,"children":[["$","$L4d",null,'
        '{"registrarId":"123reg","registrarName":"123 Reg"}]}'
    )
    return body.replace("__FLIGHT__", _json.dumps(flight))


def test_parse_registrar_page():
    from tldlist._registrar import parse_registrar_page

    info = parse_registrar_page("123-reg", _build_registrar_page())
    assert info.id == "123reg"
    assert info.slug == "123-reg"
    assert info.name == "123 Reg"
    assert info.url == "https://tld-list.com/registrars/123-reg"
    assert info.headline == "123 Reg domains"
    assert info.tagline == "Find the cheapest domain among 2 TLDs on 123 Reg"
    assert info.total_tlds == 2
    assert info.cheapest_registration_count == 1
    assert info.cheapest_renewal_count == 0
    assert info.cheapest_transfer_count == 1
    assert info.prices_updated_at is not None
    assert info.prices_updated_at.year == 2026
    assert info.profile["Company Name"] == "123 Reg Ltd"
    assert info.profile["Year Founded"] == "2000"
    assert info.profile["Email"] == "hello@123reg.test"  # Cloudflare obfuscation decoded
    assert info.about == "First paragraph.\n\nSecond paragraph."
    import json

    json.dumps(info.as_dict())


def test_registrar_info_and_tlds_orchestration(monkeypatch):
    from tldlist import (
        NotFoundError,
        RegistrarNotFoundError,
        registrarInfo,
        registrarTlds,
    )
    from tldlist._client import _client

    page = _build_registrar_page()
    promos_payload = (
        '{"promos":[{"promoCode":"COM67","registrarId":"123reg","tlds":'
        '[{"name":"com","priceType":"register","finalPrice":380}],'
        '"endDate":null,"uses":1,"registrarName":"123 Reg","registrarSlug":"123-reg"}]}'
    )
    pages = {
        "/registrars/123-reg": page,
        "/registrars/123-reg/promos": _page_with_flight(promos_payload),
    }
    actions: list[tuple[str, list]] = []

    def fake_get_html(path: str) -> str:
        if path in pages:
            return pages[path]
        raise NotFoundError(path)

    def fake_call_action(name: str, args: list):
        actions.append((name, args))
        if name == "getRegistrarTlds":
            if args[0]["registrarId"] == "123reg":
                return {"rows": [_REGISTRAR_ROW], "totalCount": 1}
            return {"rows": [], "totalCount": 0}
        if name == "getRegistrarHref":
            return "https://example.test/visit"
        raise AssertionError(f"unexpected action {name}")

    monkeypatch.setattr(_client, "get_html", fake_get_html)
    monkeypatch.setattr(_client, "call_action", fake_call_action)

    info = registrarInfo("123-reg")
    assert info.id == "123reg"
    assert info.slug == "123-reg"
    assert info.total_tlds == 2  # from page stats
    assert len(info.tlds) == 1
    assert info.tlds[0].tld == ".com"
    assert info.tlds[0].registration.registrar == "123 Reg"
    assert info.visit_url == "https://example.test/visit"
    assert len(info.promos) == 1
    assert info.promos[0].code == "COM67"
    assert info.promos[0].tlds[0].tld == ".com"

    # Full URL input works too
    assert registrarInfo("https://tld-list.com/registrars/123-reg").id == "123reg"

    # registrarTlds with a URL slug that differs from the internal id retries
    # after resolving the id from the page.
    tlds = registrarTlds("123-reg")
    assert len(tlds) == 1
    assert tlds[0].registration.registrar == "123 Reg"
    tried = [args[0]["registrarId"] for name, args in actions if name == "getRegistrarTlds"]
    assert tried[-2:] == ["123-reg", "123reg"]

    # Unknown registrar / invalid input
    with pytest.raises(RegistrarNotFoundError):
        registrarInfo("nope-nope")
    with pytest.raises(RegistrarNotFoundError):
        registrarTlds("nope-nope")
    with pytest.raises(InvalidInputError):
        registrarInfo("bad slug!")


# ---------------------------------------------------------------------------
# Options: limits, pagination, include flags, proxy and reliability settings
# ---------------------------------------------------------------------------


def test_configure_validation_and_proxy_settings():
    import tldlist
    from tldlist._client import _client

    original = dict(_client.settings.__dict__)
    try:
        tldlist.configure(proxy="http://127.0.0.1:9")
        assert _client.settings.proxies == {
            "http": "http://127.0.0.1:9",
            "https": "http://127.0.0.1:9",
        }
        tldlist.configure(proxies={"https": "http://127.0.0.1:8"})
        assert _client.settings.proxies == {"https": "http://127.0.0.1:8"}
        tldlist.configure(proxy=None)
        assert _client.settings.proxies is None
        tldlist.configure(proxies={"http": "http://a:1"}, timeout=5, max_retries=2)
        assert _client.settings.proxies == {"http": "http://a:1"}
        assert _client.settings.timeout == 5.0
        assert _client.settings.max_retries == 2

        for bad in (
            {"timeout": 0},
            {"timeout": -1},
            {"max_retries": 0},
            {"min_interval": -1},
            {"retry_backoff": -1},
            {"proxy": ""},
            {"proxy": 123},
            {"proxies": "nope"},
            {"proxies": {"https": ""}},
            {"proxies": {"https": 5}},
            {"proxy": "http://a:1", "proxies": {"https": "http://b:2"}},
            {"impersonate": ""},
        ):
            with pytest.raises(InvalidInputError):
                tldlist.configure(**bad)
        with pytest.raises(TypeError):
            tldlist.configure(not_an_option=1)
    finally:
        tldlist.configure(**original)


def test_all_tlds_options(monkeypatch):
    from tldlist import InvalidInputError, allTlds
    from tldlist._client import _client

    rows = [{"name": f"tld{i}", "clicks": 1000 - i} for i in range(12)]
    calls: list[dict] = []

    def fake_call_action(name: str, args: list):
        assert name == "getTldsSummary"
        options = args[0]
        calls.append(options)
        start = options["startAt"]
        limit = options["limit"]
        return {"tlds": rows[start : start + limit], "totalCount": len(rows)}

    monkeypatch.setattr(_client, "call_action", fake_call_action)

    result = allTlds(limit=5, page_size=2)
    assert [r.tld for r in result] == [f".tld{i}" for i in range(5)]
    assert [(c["startAt"], c["limit"]) for c in calls] == [(0, 2), (2, 2), (4, 1)]

    calls.clear()
    sliced = allTlds(limit=2, start_at=10, page_size=5)
    assert [r.tld for r in sliced] == [".tld10", ".tld11"]
    assert calls[0]["startAt"] == 10

    calls.clear()
    assert allTlds(limit=0) == []
    assert calls == []

    # Page size above 500 is fetched in chunks of 500 by the one-call fake here,
    # so just confirm validation.
    for kwargs in (
        {"limit": -1},
        {"limit": "5"},
        {"start_at": -1},
        {"page_size": 0},
        {"page_size": 1.5},
    ):
        with pytest.raises(InvalidInputError):
            allTlds(**kwargs)


def test_tld_registrars_and_sublevels_limits(monkeypatch):
    from tldlist import InvalidInputError, tldRegistrars, tldSublevels
    from tldlist._client import _client

    reg_rows = [
        {"_id": f"r{i}", "name": f"Reg{i}", "price": {"_register": 100 + i}}
        for i in range(1200)
    ]
    reg_calls: list[dict] = []

    def fake_registrars(name: str, args: list):
        assert name == "getTldRegistrars"
        options = args[0]
        reg_calls.append(options)
        start = options["startAt"]
        return reg_rows[start : start + options["limit"]]

    monkeypatch.setattr(_client, "call_action", fake_registrars)
    limited = tldRegistrars("best", limit=3)
    assert [o.registrar for o in limited] == ["Reg0", "Reg1", "Reg2"]
    assert reg_calls[-1]["limit"] == 3

    reg_calls.clear()
    everyone = tldRegistrars("best")
    assert len(everyone) == 1200
    assert [c["limit"] for c in reg_calls] == [500, 500, 500]
    assert [c["startAt"] for c in reg_calls] == [0, 500, 1000]

    sub_rows = [
        {"name": f"s{i}.com", "cheapestRegistration": {"registrarName": "X", "price": 100}}
        for i in range(6)
    ]
    sub_calls: list[dict] = []

    def fake_sublevels(name: str, args: list):
        assert name == "getTldSublevels"
        options = args[0]
        sub_calls.append(options)
        start = options["startAt"]
        return sub_rows[start : start + options["limit"]]

    monkeypatch.setattr(_client, "call_action", fake_sublevels)
    subs = tldSublevels("com", limit=2)
    assert [s.domain for s in subs] == ["s0.com", "s1.com"]
    assert sub_calls[-1]["limit"] == 2

    assert tldRegistrars("best", limit=0) == []
    assert tldSublevels("com", limit=0) == []
    with pytest.raises(InvalidInputError):
        tldRegistrars("best", limit=-1)
    with pytest.raises(InvalidInputError):
        tldSublevels("com", limit="3")


def test_tld_info_look_include_flags(monkeypatch):
    import json as _json

    from tldlist import tldInfoLook
    from tldlist._client import _client

    html = _TLD_PAGE.replace(
        "</body>",
        f"<script>self.__next_f.push([1,{_json.dumps(_FLIGHT_PAYLOAD)}])</script></body>",
    )
    calls: list[str] = []

    def fake_get_html(path: str) -> str:
        assert path == "/tld/test"
        return html

    def fake_call_action(name: str, args: list):
        calls.append(name)
        return []

    monkeypatch.setattr(_client, "get_html", fake_get_html)
    monkeypatch.setattr(_client, "call_action", fake_call_action)

    partial = tldInfoLook("test", include_registrars=False, include_sublevels=False)
    assert calls == []
    assert len(partial.registrars) == 1  # embedded first page kept
    assert len(partial.sublevels) == 1
    assert partial.total_registrars == 45

    full = tldInfoLook("test")
    assert "getTldRegistrars" in calls
    assert "getTldSublevels" in calls
    assert full.registrars == ()  # fake action returned an empty list
    assert full.sublevels == ()


def test_registrar_options_limits_and_flags(monkeypatch):
    from tldlist import InvalidInputError, registrarInfo, registrarTlds
    from tldlist._client import _client

    page = _build_registrar_page()
    rows = [
        {
            "name": name,
            "register": {"price": 100 + i, "priceType": "register"},
            "whoisPrivacy": False,
        }
        for i, name in enumerate(["com", "net", "org"])
    ]
    calls: list[tuple[str, dict]] = []
    gets: list[str] = []

    def fake_get_html(path: str) -> str:
        gets.append(path)
        return page

    def fake_call_action(name: str, args: list):
        calls.append((name, args[0]))
        if name == "getRegistrarTlds":
            options = args[0]
            start = options["startAt"]
            return {
                "rows": rows[start : start + options["limit"]],
                "totalCount": len(rows),
            }
        if name == "getRegistrarHref":
            return "https://example.test/visit"
        raise AssertionError(name)

    monkeypatch.setattr(_client, "get_html", fake_get_html)
    monkeypatch.setattr(_client, "call_action", fake_call_action)

    info = registrarInfo(
        "123-reg",
        include_tlds=False,
        include_promos=False,
        include_visit_url=False,
    )
    assert gets == ["/registrars/123-reg"]
    assert calls == []
    assert info.tlds == ()
    assert info.promos == ()
    assert info.visit_url is None
    assert info.total_tlds == 2  # stat from the page still parsed

    calls.clear()
    some = registrarTlds("123reg", limit=2)
    assert [t.tld for t in some] == [".com", ".net"]
    assert calls[-1][0] == "getRegistrarTlds"
    assert calls[-1][1]["limit"] == 2 and calls[-1][1]["startAt"] == 0

    calls.clear()
    later = registrarTlds("123reg", limit=2, start_at=1)
    assert [t.tld for t in later] == [".net", ".org"]
    assert calls[-1][1]["startAt"] == 1

    assert registrarTlds("123reg", limit=0) == []
    with pytest.raises(InvalidInputError):
        registrarTlds("123reg", limit=-1)
    with pytest.raises(InvalidInputError):
        registrarTlds("123reg", start_at=-1)


def test_send_retries_transient_responses_and_passes_proxies(monkeypatch):
    from tldlist._client import _Client, Settings

    client = _Client(
        Settings(
            proxies={"https": "http://proxy.example:8080"},
            min_interval=0,
            max_retries=3,
            retry_backoff=0,
        )
    )
    seen: list[dict] = []

    class FakeResponse:
        def __init__(self, status_code: int, text: str = "") -> None:
            self.status_code = status_code
            self.text = text
            self.headers: dict[str, str] = {}

    class FakeSession:
        def __init__(self, responses: list[FakeResponse]) -> None:
            self._responses = list(responses)

        def request(self, method, url, **kwargs):
            seen.append(kwargs)
            return self._responses.pop(0)

    session = FakeSession([FakeResponse(503), FakeResponse(200, "ok")])
    monkeypatch.setattr(client, "_session", lambda impersonate: session)
    response = client._send("GET", "https://tld-list.com/x")
    assert response.status_code == 200
    assert len(seen) == 2
    assert seen[0]["proxies"] == {"https": "http://proxy.example:8080"}
    assert seen[0]["timeout"] == 30.0

    # Network errors are retried and eventually surface as TldListConnectionError.
    import tldlist

    calls = {"n": 0}

    class BrokenSession:
        def request(self, method, url, **kwargs):
            calls["n"] += 1
            raise OSError("boom")

    monkeypatch.setattr(client, "_session", lambda impersonate: BrokenSession())
    with pytest.raises(tldlist.TldListConnectionError):
        client._send("GET", "https://tld-list.com/x")
    assert calls["n"] == 3
