# Source: https://github.com/kalil0321/ats-scrapers/blob/2dbcf9a51c633057113bc2fb4b3a704dc69ede45/src/ats_scrapers/scrapers/base.py @ 2dbcf9a51c (18 Nov 2026)
# Licence: MIT
# Copyright: Copyright (c) 2026 Kalil Bouzigues
# Changed: kept the BaseScraper/ScraperRegistry shape the copied scrapers use (ats, afetch, fetch, make_fetcher, get_description, enrich_descriptions); httpcloak engine replaced by curl_cffi through jf/sources/impersonation.py (D-33), proxy option removed; make_fetcher builds our jf.polite based Fetcher.
"""Base class and registry for the copied ATS scrapers (see header for what differs from upstream)."""
from __future__ import annotations

import asyncio
import concurrent.futures
from abc import ABC, abstractmethod
from typing import Any, ClassVar

from jf.vendor.ats_scrapers.exceptions import ScraperError
from jf.vendor.ats_scrapers.fetch import Fetcher
from jf.vendor.ats_scrapers.models import ATSType, Job


class BaseScraper(ABC):
    ats: ClassVar[ATSType]
    fetch_engine: ClassVar[str] = "httpx"
    fetch_escalate: ClassVar[bool] = True      # D-33: retry a 403/406 through jf/sources/impersonation.py
    default_headers: ClassVar[dict[str, str] | None] = None

    def __init__(self, company_slug: str, *, timeout: float = 30.0, include_descriptions: bool = True, proxy: str | None = None) -> None:
        self.company_slug = company_slug
        self.timeout = timeout
        self.include_descriptions = include_descriptions

    @abstractmethod
    async def afetch(self) -> list[Job]:
        """Return all currently active jobs for this company."""

    def fetch(self) -> list[Job]:
        return self._run_sync(self.afetch())

    def make_fetcher(self, **overrides: Any) -> Fetcher:
        config: dict[str, Any] = {"label": f"{type(self).__name__}({self.company_slug!r})", "timeout": self.timeout,
                                  "headers": type(self).default_headers, "escalate": type(self).fetch_escalate,
                                  "source_key": type(self).ats.value}
        config.update(overrides)
        return Fetcher(**config)

    @staticmethod
    def _run_sync(coro):
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coro)
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, coro).result()

    def get_description(self, job: Job) -> str | None:
        return job.description

    def enrich_descriptions(self, jobs: list[Job]) -> list[Job]:
        for job in jobs:
            if job.description:
                continue
            description = self.get_description(job)
            if description:
                job.description = description[:25_000]
        return jobs

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}({self.company_slug!r})"


class ScraperRegistry:
    _scrapers: ClassVar[dict[ATSType, type[BaseScraper]]] = {}

    @classmethod
    def register(cls, ats: ATSType):
        def decorator(scraper_cls):
            cls._scrapers[ats] = scraper_cls
            return scraper_cls
        return decorator

    @classmethod
    def get(cls, ats):
        ats_enum = ATSType(ats) if isinstance(ats, str) else ats
        try:
            return cls._scrapers[ats_enum]
        except KeyError as exc:
            raise ScraperError(f"No scraper registered for {ats_enum.value!r}. Available: {sorted(s.value for s in cls._scrapers)}") from exc

    @classmethod
    def all(cls) -> dict:
        return dict(cls._scrapers)

    @classmethod
    def has_scraper(cls, ats) -> bool:
        try:
            return (ATSType(ats) if isinstance(ats, str) else ats) in cls._scrapers
        except ValueError:
            return False


def get_scraper(ats, company_slug: str, **kwargs: object) -> BaseScraper:
    return ScraperRegistry.get(ats)(company_slug, **kwargs)
