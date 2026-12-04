# Source: https://github.com/kalil0321/ats-scrapers/blob/66ef4ce8f34031d1e9b495b3311f0e17afd4dd1b/src/ats_scrapers/scrapers/tesla.py @ 66ef4ce8f3 (25 Nov 2026)
# Licence: MIT
# Copyright: Copyright (c) 2026 Kalil Bouzigues
# Changed: import paths (ats_scrapers -> jf.vendor.ats_scrapers); runs on our own Fetcher/Job in this folder; upstream reads both endpoints from inside a stealth-patched browser page (warm-up scrolling, cloud-browser fallback, returns [] when no browser is installed): that whole browser path is dropped, the two JSON endpoints are read with our Fetcher (one request each, jf.polite pacing; a block such as a 403 is retried through the TLS-impersonation fallback only when the source's switch is on, otherwise it raises instead of returning an empty list); the detail requests are one per job through the Fetcher, not batched inside a page; the proxy and cloud_browser options are removed. The listing parser, the job address and the description formatter are as upstream.
"""Tesla careers scraper.

Tesla's public listings live at
``https://www.tesla.com/cua-api/apps/careers/state``, which returns
the entire job catalog as one JSON document. The per-job detail endpoint
(``/cua-api/careers/job/{job_id}``) yields the description,
responsibilities, requirements and the compensation text.

The site sits behind bot management that often refuses a plain request.
Upstream clears it with a stealth-patched browser; this port has no
browser, so a refused request ends in an error that says so (never an
empty list that would read as "Tesla has no jobs").
"""

from __future__ import annotations

import asyncio
import html
import logging
import re
from datetime import UTC, datetime
from typing import Any, ClassVar
from urllib.parse import quote

from jf.vendor.ats_scrapers.exceptions import ScraperError
from jf.vendor.ats_scrapers.fetch import Fetcher
from jf.vendor.ats_scrapers.models import ATSType, Job
from jf.vendor.ats_scrapers.scrapers.base import BaseScraper, ScraperRegistry

log = logging.getLogger(__name__)

_BASE_URL = "https://www.tesla.com"
_STATE_ENDPOINT = "/cua-api/apps/careers/state"
# Per-job detail endpoint; the path differs from the state endpoint (no
# ``apps/`` segment). Yields ``jobDescription``, ``jobResponsibilities``,
# ``jobRequirements``, ``jobCompensationAndBenefits``, ``department``,
# ``timeType``.
_JOB_DETAIL_ENDPOINT = "/cua-api/careers/job/{job_id}"

_DETAIL_CONCURRENCY = 4


@ScraperRegistry.register(ATSType.TESLA)
class TeslaScraper(BaseScraper):
    """Tesla scraper. Single tenant, the slug is ignored."""

    ats = ATSType.TESLA
    default_headers: ClassVar[dict[str, str]] = {"Accept": "application/json"}

    async def afetch(self) -> list[Job]:
        async with self.make_fetcher() as fetch:
            payload = await fetch.get_json(f"{_BASE_URL}{_STATE_ENDPOINT}")
            if not isinstance(payload, dict):
                raise ScraperError("Tesla: the careers state was not a JSON object")
            jobs = self._parse_payload(payload)
            # The state endpoint's listings carry no description, so each
            # row is completed from its detail endpoint.
            if self.include_descriptions and jobs:
                semaphore = asyncio.Semaphore(_DETAIL_CONCURRENCY)
                details = await asyncio.gather(
                    *(self._detail(fetch, semaphore, str(j.ats_id)) for j in jobs)
                )
                got = 0
                for job, detail in zip(jobs, details, strict=True):
                    if not detail:
                        continue
                    got += 1
                    job.description = _format_description(detail) or None
                    if not job.department:
                        job.department = detail.get("department") or None
                log.info("Tesla: fetched %d/%d job descriptions", got, len(jobs))
        return jobs

    def get_description(self, job: Job) -> str | None:
        if job.description:
            return job.description
        if not job.ats_id:
            return None

        async def run() -> str | None:
            async with self.make_fetcher() as fetch:
                detail = await self._detail(fetch, asyncio.Semaphore(1), job.ats_id)
            return _format_description(detail) if detail else None

        return self._run_sync(run())

    async def _detail(
        self, fetch: Fetcher, semaphore: asyncio.Semaphore, job_id: str
    ) -> dict[str, Any] | None:
        """The detail payload of one job, or None when it cannot be read.

        A failed detail request leaves that job without text: partial
        coverage beats dropping the listings already read.
        """
        url = _BASE_URL + _JOB_DETAIL_ENDPOINT.replace(
            "{job_id}", quote(job_id, safe="")
        )
        async with semaphore:
            try:
                data = await fetch.get_json(url)
            except ScraperError:
                return None
        return data if isinstance(data, dict) and data else None

    def _parse_payload(self, payload: dict[str, Any]) -> list[Job]:
        listings = payload.get("listings") or []
        locations = (payload.get("lookup") or {}).get("locations") or {}
        departments = (payload.get("lookup") or {}).get("departments") or {}
        fetched_at = datetime.now(tz=UTC)
        jobs: list[Job] = []
        for entry in listings:
            job_id = entry.get("id") or entry.get("ji")
            title = entry.get("t") or entry.get("title")
            if not job_id or not title:
                continue
            location = locations.get(entry.get("l"))
            department_id = entry.get("d")
            department = departments.get(department_id) if department_id else None
            slug = self._url_slug(title, str(job_id))
            url = f"{_BASE_URL}/careers/search/job/{slug}"
            jobs.append(
                Job(
                    url=url,
                    title=title,
                    company="Tesla",
                    ats_type=ATSType.TESLA,
                    ats_id=str(job_id),
                    location=location,
                    department=department,
                    fetched_at=fetched_at,
                    raw=entry,
                )
            )
        return jobs

    @staticmethod
    def _url_slug(title: str, job_id: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
        return f"{slug}-{job_id}" if slug else job_id


_TAG_RE = re.compile(r"<[^>]+>")
_WS_RUN_RE = re.compile(r"[ \t]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")


def _html_to_text(raw: str) -> str:
    """Strip HTML tags + unescape entities + normalise whitespace.

    Tesla's detail endpoint ships ``jobResponsibilities`` /
    ``jobRequirements`` with embedded ``<li>``, ``<ul>``, ``<p>``
    markup; ``Job.description`` is documented as plain text and
    several downstream consumers assume that. A simple
    regex-strip is sufficient here: these payloads are
    well-formed snippets, not arbitrary HTML.

    Order matters: unescape entities *first*, then strip tags. If
    we stripped tags before unescaping, an encoded tag like
    ``&lt;script&gt;...`` would survive the strip pass and then
    unescape back into a literal ``<script>`` in the output.
    Doing the unescape first means any decoded tags get caught by
    the strip pass.
    """
    # 1. Unescape entities so any encoded tags surface as real
    #    angle-brackets that the strip pass below will then remove.
    text = html.unescape(raw)
    # 2. Replace block-level closing/self-closing tags with newlines
    #    before stripping so list items stay on separate lines.
    text = re.sub(
        r"<\s*(?:br\s*/?|/li|/p|/div|/h[1-6]|/tr|/ul|/ol)\s*>",
        "\n",
        text,
        flags=re.IGNORECASE,
    )
    # 3. Strip any remaining tags.
    text = _TAG_RE.sub("", text)
    # 4. Collapse runs of horizontal whitespace; squash 3+ newlines.
    text = _WS_RUN_RE.sub(" ", text)
    text = _BLANK_LINES_RE.sub("\n\n", text)
    return text.strip()


def _format_description(detail: dict[str, Any]) -> str:
    """Concatenate the four description-bearing fields from the
    Tesla per-job detail payload into a single string.

    The description reads with section headers (Description /
    Responsibilities / Requirements / Compensation & Benefits): Tesla
    surfaces those as distinct fields and the structure is worth
    preserving. Each section value is run through ``_html_to_text``
    first because Tesla mixes HTML markup into these fields and
    ``Job.description`` must be plain text.
    """
    sections = (
        ("Description", detail.get("jobDescription")),
        ("Responsibilities", detail.get("jobResponsibilities")),
        ("Requirements", detail.get("jobRequirements")),
        ("Compensation & Benefits",
         detail.get("jobCompensationAndBenefits")),
    )
    parts = []
    for label, value in sections:
        if not isinstance(value, str):
            continue
        cleaned = _html_to_text(value)
        if cleaned:
            parts.append(f"{label}:\n{cleaned}")
    return "\n\n".join(parts)
