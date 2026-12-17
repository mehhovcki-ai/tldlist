"""Low-level HTTP client for tld-list.com.

tld-list.com sits behind Cloudflare and is a Next.js app, so plain ``requests``
gets a "Just a moment..." challenge page.  We use ``curl_cffi`` with browser
impersonation so the TLS/HTTP fingerprint matches a real browser, and we talk
to the same internal server actions the website's own frontend uses.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from typing import Any

from curl_cffi import requests as curl_requests

from ._exceptions import (
    CaptchaRequiredError,
    InvalidInputError,
    NotFoundError,
    RateLimitedError,
    ServiceUnavailableError,
    TldListConnectionError,
    TldListError,
)
from ._flight import resolve_flight_refs

logger = logging.getLogger("tldlist")

BASE_URL = "https://tld-list.com"
SEARCH_PAGE = "/domain-name-search"

# Impersonation profiles that currently pass Cloudflare.  We rotate through
# them (with a fresh session) if one starts getting challenged.
_IMPERSONATIONS = ("chrome", "chrome136", "safari")

# Next.js server-action ids used by tld-list.com's own web UI.  If the site is
# redeployed and these change, the client automatically rediscovers them by
# reading the site's JavaScript bundles (see _Client._discover_action).
_DEFAULT_ACTION_IDS = {
    "searchDomainsAvailability": "408dd0c35df849a781983146978df26e28755db7a0",
    "getTldsSummary": "40f8b1f3bc83b23cf2ac15a20ee4d7a6d720132d32",
    "getTldRegistrars": "40c09ae07038f3b178f729241a2d227e05e9062d15",
    "getTldSublevels": "407bdc7e81af3c87e26c6c5c945d6c33200905f60a",
    "getRegistrarTlds": "407915c41f524049eadc5998decfffb4213432271c",
    "getRegistrarHref": "78b5e546e3eb37a7f97d3777eefffa01be0eb9d6d7",
}

_ACTION_REF_RE = re.compile(
    r'createServerReference\)\("([0-9a-f]{32,64})"[^)]*?"([A-Za-z0-9_]+)"\)'
)
_SCRIPT_SRC_RE = re.compile(r'src="(/_next/static/[^"]+\.js)"')


@dataclass
class Settings:
    #: Pin a single curl_cffi impersonation instead of rotating.
    impersonate: str | None = None
    timeout: float = 30.0
    max_retries: int = 4
    #: Minimum seconds between HTTP requests (politeness delay). 0 disables it.
    min_interval: float = 1.0
    retry_backoff: float = 0.75
    #: Optional proxy mapping for curl_cffi, e.g. {"http": "...", "https": "..."}.
    proxies: dict[str, str] | None = None


def _is_retryable(response: Any) -> bool:
    """Return True for transient failures (5xx, rate limits, Cloudflare challenges)."""
    code = response.status_code
    if code in (429, 500, 502, 503, 504):
        return True
    if code != 403:
        return False
    body = response.text[:5000].lower()
    return (
        "just a moment" in body
        or "challenge-platform" in body
        or "cf-chl" in body
        or "cloudflare" in body
    )


def _extract_action_result(text: str) -> dict[str, Any]:
    """Pull the JSON result out of a Next.js server-action (RSC flight) body."""
    error_rows: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = re.match(r"^[0-9a-f]+:(.*)$", line, re.S)
        if not match:
            continue
        body = match.group(1)
        if body.startswith("{"):
            try:
                obj = json.loads(body)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict) and "success" in obj:
                return obj
        elif body.startswith("E"):
            error_rows.append(body[1:])
    if error_rows:
        raise TldListError(f"tld-list.com server action failed: {error_rows[0][:200]}")
    raise TldListError("Unexpected response from tld-list.com server action")


class _Client:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()
        self._local = threading.local()
        self._throttle_lock = threading.Lock()
        self._last_request = 0.0
        self._action_ids: dict[str, str] = {}
        self._action_lock = threading.Lock()

    # -- configuration -----------------------------------------------------

    def configure(self, **kwargs: Any) -> None:
        allowed = {
            "impersonate",
            "timeout",
            "max_retries",
            "min_interval",
            "retry_backoff",
            "proxy",
            "proxies",
        }
        unknown = set(kwargs) - allowed
        if unknown:
            raise TypeError(
                f"Unknown configuration option(s): {', '.join(sorted(unknown))}"
            )
        if "proxy" in kwargs and "proxies" in kwargs:
            raise InvalidInputError("Use either proxy= or proxies=, not both")

        updates: dict[str, Any] = {}
        if "impersonate" in kwargs:
            value = kwargs["impersonate"]
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise InvalidInputError("impersonate must be a non-empty string or None")
            updates["impersonate"] = value.strip() if isinstance(value, str) else None
        if "timeout" in kwargs:
            value = kwargs["timeout"]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                raise InvalidInputError("timeout must be a positive number of seconds")
            updates["timeout"] = float(value)
        if "max_retries" in kwargs:
            value = kwargs["max_retries"]
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise InvalidInputError("max_retries must be an integer >= 1")
            updates["max_retries"] = value
        for key in ("min_interval", "retry_backoff"):
            if key in kwargs:
                value = kwargs[key]
                if (
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or value < 0
                ):
                    raise InvalidInputError(f"{key} must be a non-negative number")
                updates[key] = float(value)
        if "proxy" in kwargs:
            value = kwargs["proxy"]
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise InvalidInputError("proxy must be a non-empty URL string or None")
            updates["proxies"] = (
                {"http": value.strip(), "https": value.strip()}
                if isinstance(value, str)
                else None
            )
        elif "proxies" in kwargs:
            value = kwargs["proxies"]
            if value is None:
                updates["proxies"] = None
            elif isinstance(value, dict) and all(
                isinstance(key, str) and isinstance(item, str) and item.strip()
                for key, item in value.items()
            ):
                updates["proxies"] = {key: item.strip() for key, item in value.items()} or None
            else:
                raise InvalidInputError(
                    "proxies must be a dict like {'http': '...', 'https': '...'} or None"
                )

        reset = False
        for key, value in updates.items():
            if key in ("impersonate", "proxies") and getattr(self.settings, key) != value:
                reset = True
            setattr(self.settings, key, value)
        if reset:
            self._reset_session()

    # -- session management ------------------------------------------------

    def _reset_session(self) -> None:
        session = getattr(self._local, "session", None)
        if session is not None:
            try:
                session.close()
            except Exception:  # pragma: no cover - best effort cleanup
                pass
        self._local.session = None

    def _session(self, impersonate: str) -> Any:
        session = getattr(self._local, "session", None)
        if session is None or getattr(self._local, "impersonate", None) != impersonate:
            self._reset_session()
            session = curl_requests.Session(impersonate=impersonate)
            self._local.session = session
            self._local.impersonate = impersonate
        return session

    def _impersonation_for(self, attempt: int) -> str:
        if self.settings.impersonate:
            return self.settings.impersonate
        return _IMPERSONATIONS[attempt % len(_IMPERSONATIONS)]

    def _throttle(self) -> None:
        interval = self.settings.min_interval
        if not interval or interval <= 0:
            return
        with self._throttle_lock:
            now = time.monotonic()
            wait = self._last_request + interval - now
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.monotonic()

    # -- raw HTTP ----------------------------------------------------------

    def _sleep_before_retry(self, attempt: int, response: Any | None = None) -> None:
        delay = self.settings.retry_backoff * (attempt + 1)
        if response is not None:
            retry_after = response.headers.get("retry-after")
            if retry_after:
                try:
                    delay = max(delay, min(float(retry_after), 30.0))
                except (TypeError, ValueError):
                    pass
        if delay > 0:
            time.sleep(delay)

    def _send(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        data: str | None = None,
    ) -> Any:
        attempts = max(1, int(self.settings.max_retries))
        last_error: object = None
        for attempt in range(attempts):
            impersonate = self._impersonation_for(attempt)
            session = self._session(impersonate)
            self._throttle()
            kwargs: dict[str, Any] = {}
            if self.settings.proxies:
                kwargs["proxies"] = self.settings.proxies
            try:
                response = session.request(
                    method,
                    url,
                    headers=headers,
                    data=data,
                    timeout=self.settings.timeout,
                    **kwargs,
                )
            except Exception as exc:  # network error / timeout / bad proxy
                last_error = exc
                logger.debug(
                    "tld-list.com %s %s failed with %s (attempt %d/%d)",
                    method,
                    url,
                    exc,
                    attempt + 1,
                    attempts,
                )
                self._reset_session()
                self._sleep_before_retry(attempt)
                continue
            if _is_retryable(response):
                last_error = TldListError(
                    f"HTTP {response.status_code} from tld-list.com"
                )
                logger.debug(
                    "tld-list.com %s %s returned HTTP %d (attempt %d/%d), retrying",
                    method,
                    url,
                    response.status_code,
                    attempt + 1,
                    attempts,
                )
                self._reset_session()
                self._sleep_before_retry(attempt, response)
                continue
            return response
        raise TldListConnectionError(
            f"Request to tld-list.com failed after {attempts} attempt(s): {last_error}"
        )

    def get_html(self, path: str) -> str:
        """GET a tld-list.com page and return its HTML."""
        response = self._send("GET", BASE_URL + path)
        if response.status_code == 404:
            raise NotFoundError(f"tld-list.com has no page at {path!r}")
        if response.status_code != 200:
            raise TldListError(
                f"tld-list.com returned HTTP {response.status_code} for {path!r}"
            )
        return response.text

    # -- Next.js server actions --------------------------------------------

    def _post_action(self, action_id: str, args: list[Any]) -> Any:
        headers = {
            "Next-Action": action_id,
            "Content-Type": "text/plain;charset=UTF-8",
            "Accept": "text/x-component",
            "Origin": BASE_URL,
            "Referer": BASE_URL + SEARCH_PAGE,
        }
        return self._send(
            "POST", BASE_URL + SEARCH_PAGE, headers=headers, data=json.dumps(args)
        )

    def _discover_action(self, action_name: str) -> str:
        """Re-read the site's JS bundles to find the current action id."""
        with self._action_lock:
            cached = self._action_ids.get(action_name)
            if cached:
                return cached
            # Different pages load different chunks, so check a couple of pages.
            for page in (SEARCH_PAGE, "/tld/com", "/registrars/spaceship"):
                try:
                    html = self.get_html(page)
                except TldListError:
                    continue
                srcs = list(dict.fromkeys(_SCRIPT_SRC_RE.findall(html)))
                for src in srcs:
                    response = self._send("GET", BASE_URL + src)
                    if response.status_code != 200:
                        continue
                    for action_id, name in _ACTION_REF_RE.findall(response.text):
                        self._action_ids[name] = action_id
                if action_name in self._action_ids:
                    return self._action_ids[action_name]
            raise TldListError(
                f"Could not find tld-list.com's {action_name!r} action; "
                "the site may have changed. Please update the package."
            )

    def call_action(self, action_name: str, args: list[Any]) -> Any:
        """Invoke one of tld-list.com's internal server actions and return its data.

        The returned ``data`` is usually a ``dict``; some actions return a ``list``.
        """
        action_id = self._action_ids.get(action_name) or _DEFAULT_ACTION_IDS.get(
            action_name
        )
        if action_id is None:
            action_id = self._discover_action(action_name)
        response = self._post_action(action_id, args)
        if response.status_code == 404 or response.headers.get(
            "x-nextjs-action-not-found"
        ):
            # The site was redeployed with new action ids; rediscover and retry.
            action_id = self._discover_action(action_name)
            response = self._post_action(action_id, args)
        if response.status_code != 200:
            raise TldListError(
                f"tld-list.com action {action_name!r} returned HTTP "
                f"{response.status_code}"
            )
        result = _extract_action_result(response.text)
        result = resolve_flight_refs(result, result)
        if not result.get("success"):
            code = result.get("error")
            if code == "CAPTCHA_REQUIRED":
                raise CaptchaRequiredError(
                    "tld-list.com asked for a CAPTCHA; wait a while before retrying"
                )
            if code == "RATE_LIMIT_EXCEEDED":
                raise RateLimitedError(
                    "tld-list.com is rate limiting lookups; slow down and retry later"
                )
            if code == "SERVICE_UNAVAILABLE":
                raise ServiceUnavailableError(
                    "tld-list.com reported the lookup service is temporarily unavailable"
                )
            raise TldListError(f"tld-list.com action {action_name!r} failed: {code!r}")
        return result.get("data")


_client = _Client()


def configure(**kwargs: Any) -> None:
    """Adjust client settings.

    Supported options:

    * ``impersonate`` - pin a curl_cffi browser profile (e.g. ``"chrome"``) or
      ``None`` to rotate profiles on retries (default).
    * ``timeout`` - request timeout in seconds (default 30).
    * ``max_retries`` - attempts per HTTP request, at least 1 (default 4).
    * ``min_interval`` - minimum seconds between HTTP requests (default 1.0;
      ``0`` disables the politeness delay).
    * ``retry_backoff`` - base seconds for exponential-ish backoff between
      retries (default 0.75).
    * ``proxy`` - proxy URL applied to http and https, e.g.
      ``"http://user:pass@host:8080"`` or ``"socks5://host:1080"``; ``None`` clears.
    * ``proxies`` - per-scheme mapping such as
      ``{"http": "http://host:8080", "https": "http://host:8080"}``; ``None`` clears.
      Use either ``proxy`` or ``proxies``, not both in one call.

    Raises ``InvalidInputError`` for invalid values and ``TypeError`` for
    unknown option names.
    """
    _client.configure(**kwargs)
