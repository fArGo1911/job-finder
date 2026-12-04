# Source: https://github.com/kalil0321/ats-scrapers/blob/2dbcf9a51c633057113bc2fb4b3a704dc69ede45/src/ats_scrapers/fetch.py @ 2dbcf9a51c (18 Nov 2026)
# Licence: MIT
# Copyright: Copyright (c) 2026 Kalil Bouzigues
# Changed: D-33: a 403/406 is retried once through jf/sources/impersonation.py (curl_cffi) when the scraper asks for it (escalate) and the source's switch is on; rewritten around the same public interface (Fetcher.request/get_json/post_json/get_text, FetchResponse, Engine) so the copied scrapers run unchanged: plain `requests` in a worker thread instead of httpx; the proxy settings are removed and upstream's httpcloak engine is replaced by curl_cffi in jf/sources/impersonation.py; every request goes through jf.polite (JobFinder User-Agent, one shared per-host limiter, Retry-After cooldown saved to disk); HTTP 429 is never retried here, it raises RateLimited so the cooldown applies to every source; an optional cookie jar (cookies=True, off by default, 25 Nov 2026) keeps only the cookies the site's own responses set and sends them back on later calls, as an ordinary client does (Phenom's CSRF cookie); it changes nothing else.
"""Request-shaped fetch used by the copied ats-scrapers files. Only the interface of the upstream module is kept (see header)."""
from __future__ import annotations

import asyncio
import json as json_mod
from typing import Any, Literal
from urllib.parse import urlparse

import requests

from jf import polite
from jf.sources import impersonation
from jf.core import RateLimited
from jf.vendor.ats_scrapers.exceptions import CompanyNotFoundError, ScraperError

Engine = Literal["httpx"]


class MalformedJSONError(ScraperError, ValueError):
    """A 2xx response whose body is not valid JSON (WAF/maintenance HTML)."""


class RetryExhaustedError(ScraperError):
    """A retryable HTTP or network failure used up its attempts."""


DEFAULT_RETRIES = 3
DEFAULT_RETRY_BASE_DELAY = 1.5
DEFAULT_MAX_RETRY_DELAY = 30.0
DEFAULT_TIMEOUT = 30.0
_RETRYABLE = frozenset({408}) | frozenset(range(500, 600))
SESSION = None     # test hook: an object with .request(method, url, ...) used instead of the requests module


class FetchResponse:
    __slots__ = ("_context", "headers", "status_code", "text", "url")

    def __init__(self, status_code, text, headers, context=None, url=None):
        self.status_code, self.text, self.url, self.headers, self._context = status_code, text, url, headers, context

    def json(self) -> Any:
        try:
            return json_mod.loads(self.text)
        except ValueError as exc:
            raise MalformedJSONError(f"{self._context or 'fetch'}: response is not valid JSON: {exc}") from exc


class Fetcher:
    def __init__(self, *, label: str, timeout: float = DEFAULT_TIMEOUT, engine: Any = "httpx", escalate: bool = False,
                 headers: dict | None = None, proxy: str | None = None, follow_redirects: bool = True, retries: int | None = None,
                 retry_base_delay: float | None = None, max_retry_delay: float | None = None, missing_host_not_found: bool = False, source_key: str = "", cookies: bool = False) -> None:
        self.label, self.timeout = label, timeout
        self.headers = dict(polite.HEADERS, **(headers or {}))
        self.follow_redirects = follow_redirects
        self._retries, self._base, self._max = retries, retry_base_delay, max_retry_delay
        self.missing_host_not_found = missing_host_not_found
        self.escalate, self.source_key = escalate, source_key
        self.cookies = requests.cookies.RequestsCookieJar() if cookies else None   # the site's own cookies only, sent back to it by the requests library's domain rules

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc) -> None:
        return None

    async def aclose(self) -> None:
        return None

    async def get_json(self, url: str, **kwargs: Any) -> Any:
        return (await self.request("GET", url, **kwargs)).json()

    async def post_json(self, url: str, *, json: Any = None, **kwargs: Any) -> Any:
        return (await self.request("POST", url, json=json, **kwargs)).json()

    async def get_text(self, url: str, **kwargs: Any) -> str:
        return (await self.request("GET", url, **kwargs)).text

    async def request(self, method: str, url: str, *, params: dict | None = None, headers: dict | None = None, json: Any = None,
                      handled: frozenset | set = frozenset()) -> FetchResponse:
        retries = self._retries if self._retries is not None else DEFAULT_RETRIES
        base = self._base if self._base is not None else DEFAULT_RETRY_BASE_DELAY
        top = self._max if self._max is not None else DEFAULT_MAX_RETRY_DELAY
        last = "exhausted retries"
        for attempt in range(1, retries + 1):
            try:
                response = await asyncio.to_thread(self._once, method, url, params, headers, json)
            except RateLimited:
                raise                                   # a 429 (or a host still cooling down): never retried here, the cooldown is saved
            except ScraperError:
                raise
            except Exception as exc:                    # network layer
                last = str(exc)
                if attempt == retries:
                    raise RetryExhaustedError(f"{self.label}: {method} {url} failed after {retries} attempts: {exc}") from exc
                await asyncio.sleep(min(base * 2 ** (attempt - 1), top))
                continue
            status = response.status_code
            if status in handled or 200 <= status < 300:
                return response
            if status == 404:
                raise CompanyNotFoundError(f"{self.label} not found")
            if status in _RETRYABLE:
                last = f"HTTP {status}"
                if attempt == retries:
                    raise RetryExhaustedError(f"{self.label}: {url} returned {status} after {retries} attempts")
                await asyncio.sleep(min(base * 2 ** (attempt - 1), top))
                continue
            raise ScraperError(f"{self.label}: {url} returned {status}")
        raise ScraperError(f"{self.label}: {method} {url} failed: {last}")

    def _once(self, method, url, params, headers, json) -> FetchResponse:
        host = polite.before_request(url)
        http = SESSION or requests
        extra = {} if self.cookies is None else {"cookies": self.cookies}
        r = http.request(method, url, params=params, json=json, headers=dict(self.headers, **(headers or {})),
                         timeout=self.timeout, allow_redirects=self.follow_redirects, **extra)
        if self.cookies is not None and getattr(r, "cookies", None) is not None:
            self.cookies.update(r.cookies)
        if (r.status_code in impersonation.BLOCKED and self.escalate and self.source_key and impersonation.enabled(self.source_key)
                and impersonation.available()):
            polite.before_request(url)          # the same pacing and cooldown check as for any request
            r = impersonation.request(method, url, params=params, json=json, headers=dict(self.headers, **(headers or {})),
                                      timeout=self.timeout, allow_redirects=self.follow_redirects)
        polite.after_response(host, r.status_code, polite.retry_after_of(r))   # raises on 429, after saving the cooldown
        return FetchResponse(r.status_code, r.text, dict(r.headers), self.label, str(getattr(r, "url", url)))


__all__ = ["Fetcher", "FetchResponse", "MalformedJSONError", "RetryExhaustedError", "Engine", "urlparse"]
