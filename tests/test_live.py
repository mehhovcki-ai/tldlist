"""Live tests against tld-list.com.

Skipped by default. Run with the TLD_LIST_LIVE environment variable set:

    PowerShell:  $env:TLD_LIST_LIVE = "1"; pytest -q
    bash:        TLD_LIST_LIVE=1 pytest -q
"""

from __future__ import annotations

import os
from decimal import Decimal

import pytest

import tldlist
from tldlist import (
    AvailabilityUnknownError,
    RegistrarNotFoundError,
    TldNotFoundError,
    allTlds,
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

pytestmark = pytest.mark.skipif(
    not os.environ.get("TLD_LIST_LIVE"),
    reason="set TLD_LIST_LIVE=1 to run live tests against tld-list.com",
)


@pytest.fixture(autouse=True)
def _faster_throttle():
    tldlist.configure(min_interval=0.5)
    yield
    tldlist.configure(min_interval=1.0)


def test_domain_search_taken_and_free():
    taken = domainSearch("paws.best")
    assert taken.domain == "paws.best"
    assert taken.status == "unavailable"
    assert taken.taken and bool(taken) and not taken.available

    free = domainSearch("zzzqqqnotarealdomain123.best")
    assert free.status == "available"
    assert free.available and not free.taken and not bool(free)


def test_domain_search_list_and_casing():
    results = domainSearch(["PAWS.BEST", "zzzqqqnotarealdomain123.best"])
    assert [r.domain for r in results] == ["paws.best", "zzzqqqnotarealdomain123.best"]
    assert results[0].taken and results[1].available


def test_domain_search_unknown_tld():
    with pytest.raises(AvailabilityUnknownError):
        domainSearch("paws.notarealtld123")


def test_rate_per_tld():
    rates = ratePerTLD(".best")
    assert rates.tld == ".best"
    assert rates.first_year is not None and rates.first_year.price > 0
    assert rates.renewal is not None and rates.transfer is not None
    assert rates.three_year is not None
    assert rates.three_year.total == (
        rates.three_year.registration + 2 * rates.three_year.renewal
    )
    # camelCase aliases
    assert rates.firstYear is rates.first_year
    assert rates.threeYears is rates.three_year


def test_rate_per_tld_cctld():
    rates = ratePerTLD("co.uk")
    assert rates.tld == ".co.uk"
    assert rates.first_year is not None
    assert isinstance(rates.first_year.price, Decimal)


def test_rate_per_tld_not_found():
    with pytest.raises(TldNotFoundError):
        ratePerTLD("notarealtld123")


def test_tld_info_look():
    info = tldInfoLook(".best")
    assert info.tld == ".best"
    assert info.type == "gTLD"
    assert info.new_gtld is True
    assert "New gTLDs" in info.categories
    assert info.registry.sponsor == "BestTLD Pty Ltd"
    assert info.policies.dnssec_supported is True
    assert info.syntax.min_length == 3
    assert len(info.nameservers) >= 1
    assert len(info.launch_schedule) >= 1
    assert len(info.faq) >= 1


def test_tld_info_not_found():
    with pytest.raises(TldNotFoundError):
        tldInfoLook("notarealtld123")


def test_tld_info_look_enriched_for_com():
    import json

    info = tldInfoLook("com")
    assert info.entity_country == "commercial"
    assert info.intended_usage == "Commerce entities"
    assert info.prices_updated_at is not None
    assert info.price_range is not None
    assert info.price_range.min_registration is not None
    assert info.price_range.max_registration is not None
    assert info.price_range.max_registration >= info.price_range.min_registration

    assert info.total_registrars is not None and info.total_registrars > 10
    assert len(info.registrars) == info.total_registrars
    assert all(offer.registrar for offer in info.registrars)
    assert any(offer.payment_methods for offer in info.registrars)
    assert any(offer.promos for offer in info.registrars)

    assert len(info.market_share) > 0
    assert all(entry.percentage >= 0 for entry in info.market_share)
    assert info.market_share[0].domains > 0

    trends = info.registration_trends
    assert trends is not None
    assert len(trends.daily) > 0
    assert len(trends.weekly) > 0
    assert len(trends.monthly) > 0
    assert trends.daily[-1].total > 0

    assert info.total_sublevels is not None and info.total_sublevels > 0
    assert len(info.sublevels) == info.total_sublevels
    assert all(sub.domain.endswith(".com") for sub in info.sublevels)

    json.dumps(info.as_dict())  # must not raise


def test_tld_registrars_and_sublevels():
    offers = tldRegistrars("best")
    assert len(offers) > 10
    assert all(o.registrar for o in offers)
    assert any(o.registration is not None for o in offers)

    subs = tldSublevels("com")
    assert len(subs) > 0
    assert all(s.domain.endswith(".com") for s in subs)


def test_registrars_directory():
    everyone = registrars()
    assert len(everyone) > 58
    assert any(r.active for r in everyone)
    assert any(not r.active for r in everyone)
    active = registrars(active_only=True)
    assert len(active) < len(everyone)
    assert all(r.active for r in active)
    assert all(r.name and r.slug for r in active)


def test_promo_codes():
    promos = promoCodes()
    assert len(promos) > 0
    for promo in promos:
        assert promo.code
        assert promo.registrar_id
        assert len(promo.tlds) > 0
        assert all(t.tld.startswith(".") for t in promo.tlds)
        assert all(t.final_price > 0 for t in promo.tlds)


def test_all_tlds():
    rates = allTlds()
    assert len(rates) > 3000
    assert any(r.tld == ".com" for r in rates)


def test_registrar_info():
    import json

    info = registrarInfo("spaceship")
    assert info.id == "spaceship"
    assert info.slug == "spaceship"
    assert info.name == "Spaceship"
    assert info.url == "https://tld-list.com/registrars/spaceship"
    assert "Spaceship" in info.headline
    assert info.tagline
    assert info.total_tlds is not None and info.total_tlds > 100
    assert info.cheapest_registration_count is not None
    assert info.cheapest_renewal_count is not None
    assert info.cheapest_transfer_count is not None
    assert info.prices_updated_at is not None
    assert info.visit_url and info.visit_url.startswith("http")

    assert info.profile.get("Company Name")
    assert info.profile.get("Year Founded")
    assert "@" in (info.profile.get("Email") or "")
    assert info.about and len(info.about) > 100

    assert len(info.tlds) == info.total_tlds
    com = next(t for t in info.tlds if t.tld == ".com")
    assert com.registration is not None and com.registration.price > 0
    assert com.registration.registrar == "Spaceship"
    assert com.renewal is not None and com.transfer is not None
    assert com.cheapest_registration is not None
    assert len(info.promos) > 0
    assert all(p.code for p in info.promos)

    json.dumps(info.as_dict())  # must not raise


def test_registrar_slug_differs_from_id():
    info = registrarInfo("123-reg")
    assert info.id == "123reg"
    assert info.slug == "123-reg"
    assert info.name == "123 Reg"
    assert len(info.tlds) > 0

    tlds = registrarTlds("123-reg")
    assert len(tlds) == len(info.tlds)

    tlds_by_id = registrarTlds("123reg")
    assert len(tlds_by_id) == len(tlds)


def test_registrar_not_found():
    with pytest.raises(RegistrarNotFoundError):
        registrarInfo("not-a-real-registrar-xyz")
    with pytest.raises(RegistrarNotFoundError):
        registrarTlds("not-a-real-registrar-xyz")


def test_options_and_limits_live():
    rates = allTlds(limit=3, page_size=2)
    assert [r.tld for r in rates] == [".com", ".net", ".co"]

    offers = tldRegistrars("best", limit=3)
    assert len(offers) == 3

    subs = tldSublevels("com", limit=5)
    assert len(subs) == 5

    tlds = registrarTlds("spaceship", limit=3)
    assert len(tlds) == 3
    tlds_offset = registrarTlds("spaceship", limit=2, start_at=1)
    assert [t.tld for t in tlds_offset] == [t.tld for t in tlds[1:3]]

    partial = registrarInfo(
        "spaceship",
        include_tlds=False,
        include_promos=False,
        include_visit_url=False,
    )
    assert partial.tlds == ()
    assert partial.promos == ()
    assert partial.visit_url is None
    assert partial.total_tlds is not None and partial.total_tlds > 100
    assert partial.profile.get("Company Name")

    tld_partial = tldInfoLook("best", include_registrars=False, include_sublevels=False)
    assert len(tld_partial.registrars) <= 10
    assert tld_partial.total_registrars is not None and tld_partial.total_registrars > 10
