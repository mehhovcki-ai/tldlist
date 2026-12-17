"""Exceptions raised by the :mod:`tldlist` package."""

from __future__ import annotations


class TldListError(Exception):
    """Base class for every error raised by this package."""


class TldListConnectionError(TldListError):
    """tld-list.com could not be reached, or Cloudflare kept blocking the request."""


class NotFoundError(TldListError):
    """The requested resource does not exist on tld-list.com."""


class TldNotFoundError(NotFoundError, LookupError):
    """The requested TLD is not known to tld-list.com."""


class RegistrarNotFoundError(NotFoundError, LookupError):
    """The requested registrar is not known to tld-list.com."""


class AvailabilityUnknownError(TldListError):
    """tld-list.com could not determine whether the domain is available.

    This usually means the TLD is not supported by the availability checker.
    """

    def __init__(self, domain: str, message: str | None = None) -> None:
        self.domain = domain
        super().__init__(
            message or f"Could not determine whether {domain!r} is available"
        )


class CaptchaRequiredError(TldListError):
    """tld-list.com wants a human CAPTCHA before answering more lookups."""


class RateLimitedError(TldListError):
    """tld-list.com is rate limiting this client. Slow down and retry later."""


class ServiceUnavailableError(TldListError):
    """tld-list.com reported that a backend service is temporarily unavailable."""


class InvalidInputError(TldListError, ValueError):
    """The TLD or domain name passed to a function is not valid."""
