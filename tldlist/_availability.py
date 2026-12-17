"""Domain availability lookups (domainSearch)."""

from __future__ import annotations

from collections.abc import Iterable

from ._client import _client
from ._exceptions import AvailabilityUnknownError
from ._models import KNOWN_STATUSES, DomainResult
from ._validation import normalize_domain


def _split_label(domain: str) -> tuple[str, str]:
    """Split ``"paws.co.uk"`` into ``("paws", "co.uk")``."""
    label, _, suffix = domain.partition(".")
    return label, suffix


def _lookup_normalized(domains: list[str]) -> list[DomainResult]:
    # tld-list.com's availability action checks "<first label>.<tld>" for every
    # entry using the FIRST domain's label, so we group requests by label.
    groups: dict[str, dict[str, None]] = {}
    for domain in domains:
        label, suffix = _split_label(domain)
        groups.setdefault(label, {})[suffix] = None

    statuses: dict[str, str] = {}
    for label, suffixes in groups.items():
        query = [f"{label}.{suffix}" for suffix in suffixes]
        data = _client.call_action("searchDomainsAvailability", [query])
        if not isinstance(data, dict):
            data = {}
        for item in data.get("domains") or []:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            status = item.get("status")
            if isinstance(name, str) and isinstance(status, str):
                statuses[name.strip().lower()] = status

    results: list[DomainResult] = []
    for domain in domains:
        status = statuses.get(domain)
        if status not in KNOWN_STATUSES:
            detail = f"status {status!r}" if status else "no result returned"
            raise AvailabilityUnknownError(
                domain,
                f"Availability of {domain!r} is unknown ({detail}); "
                "the TLD may not be supported by tld-list.com",
            )
        results.append(DomainResult(domain=domain, status=status))
    return results


def domainSearch(domain: str | Iterable[str]) -> DomainResult | list[DomainResult]:
    """Check whether one or more domains are taken, live via tld-list.com.

    For a single domain string, returns a :class:`DomainResult` whose truthiness
    is ``True`` when the domain is taken::

        result = domainSearch("paws.best")
        if result.taken:
            print("taken")
        elif result.available:
            print("free")

    A list/iterable of domains returns a list of :class:`DomainResult` in the
    same order.  Raises :class:`AvailabilityUnknownError` if tld-list.com cannot
    determine the status of a domain (for example an unsupported TLD).
    """
    if isinstance(domain, str):
        normalized = normalize_domain(domain)
        return _lookup_normalized([normalized])[0]
    if not isinstance(domain, Iterable):
        raise TypeError(
            "domainSearch() expects a domain string or an iterable of domain strings"
        )
    normalized_list = [normalize_domain(item) for item in domain]
    if not normalized_list:
        return []
    return _lookup_normalized(normalized_list)
