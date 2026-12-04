# Source: https://github.com/kalil0321/ats-scrapers/blob/66ef4ce8f34031d1e9b495b3311f0e17afd4dd1b/src/ats_scrapers/scrapers/varbi.py @ 66ef4ce8f3 (25 Nov 2026)
# Licence: MIT
# Copyright: Copyright (c) 2026 Kalil Bouzigues
# Changed: import paths (ats_scrapers -> jf.vendor.ats_scrapers); runs on our own Fetcher/Job in this folder (no httpx, no pydantic: URLs are plain strings, no EmploymentType literal); removed the browser-style Mozilla/5.0 User-Agent (standard 4: requests say JobFinder/<version>); BeautifulSoup replaced by the standard-library HTMLParser (no extra dependency): _Text for the descriptions, _Detail for the detail page; the country name is looked up in packs/countries first (jf.profile.countries), upstream's small table only for the rest; "today" for the deadline is the UTC date (no named time zone); one advert that is odd (untrusted link, no title or text, a closing date in words, a detail page that does not match) is left out or kept as listed with a warning in errors.log instead of failing the whole employer; at most DETAIL_CAP (100) detail pages are read
"""Varbi employer RSS feeds with public job-detail metadata.

Only employer-specific ``{tenant}.varbi.com`` boards are supported. Feeds
provide complete descriptions; detail pages add location, employment terms,
requisitions and application dates without credentials. Date-only deadlines
are retained as dates in ``raw``, rather than inventing a closing time.
"""

from __future__ import annotations

import asyncio
import html
import re
import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import TYPE_CHECKING, ClassVar
from urllib.parse import urlsplit

from jf.profile import countries
from jf.core import errlog
from jf.vendor.ats_scrapers.exceptions import ScraperError
from jf.vendor.ats_scrapers.models import ATSType, Job
from jf.vendor.ats_scrapers.scrapers._slug import require_host_label
from jf.vendor.ats_scrapers.scrapers.base import BaseScraper, ScraperRegistry

if TYPE_CHECKING:
    from jf.vendor.ats_scrapers.fetch import Fetcher

DETAIL_CAP = 100      # detail pages read per employer: one request a second each (review #13), so at most about two minutes


async def _keep(job):
    return job


_JOB_PATH = re.compile(r"^/(?:[a-z]{2}/)?what:job/jobID:(\d+)/?$")
_JOBSITE = re.compile(r"\bhttps://([a-z0-9-]+\.varbi\.com)/(?:[a-z]{2}/)?$", re.I)
_NON_VACANCY_TITLE = re.compile(
    r"\((?:scholarship|stipendium)\)|^(?:intresseanmälan|spontanansökan|"
    r"general application|open application|expression of interest|"
    r"open sollicitatie|spontane sollicitatie|uopfordret ansøgning|"
    r"spontanansøgning)\b", re.I,
)
_COMPANY_PREFIX = re.compile(
    r"^(?:New jobs at|Nya lediga jobb hos|Lediga jobb hos|Ledige stillinger hos|"
    r"Ledige job hos|Nye ledige stillinger hos|Nieuwe vacatures bij)\s+", re.I,
)
_COUNTRIES = {
    "sverige": "SE", "denmark": "DK", "danmark": "DK",
    "norway": "NO", "norge": "NO", "finland": "FI", "suomi": "FI",
    "iceland": "IS", "island": "IS", "germany": "DE", "tyskland": "DE",
    "netherlands": "NL", "nederländerna": "NL", "nederland": "NL",
}
_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "maj": 5,
    "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "okt": 10,
    "nov": 11, "dec": 12, "des": 12,
    "january": 1, "januari": 1, "february": 2, "februari": 2,
    "march": 3, "mars": 3, "april": 4, "june": 6, "juni": 6,
    "july": 7, "juli": 7, "august": 8, "augusti": 8, "september": 9,
    "october": 10, "oktober": 10, "november": 11, "december": 12,
}
_METADATA_FIELDS = (
    "type-of-employment", "hours", "town", "county", "country",
    "reference-number", "published", "ends",
)


@ScraperRegistry.register(ATSType.VARBI)
class VarbiScraper(BaseScraper):
    """Fetch one public Varbi employer, not Varbi's aggregate job board."""

    ats = ATSType.VARBI
    default_headers: ClassVar[dict[str, str]] = {}

    def __init__(
        self,
        company_slug: str,
        *,
        timeout: float = 30.0,
        include_descriptions: bool = True,
        company_name: str | None = None,
        proxy: str | None = None,
    ) -> None:
        super().__init__(
            company_slug, timeout=timeout, include_descriptions=include_descriptions,
            proxy=proxy,
        )
        self.company_slug = require_host_label(company_slug, provider="VarbiScraper").lower()
        if self.company_slug in {"www", "api", "support", "login"}:
            raise ScraperError("Varbi requires an employer-specific tenant")
        self.host = f"{self.company_slug}.varbi.com"
        self.feed_url = f"https://{self.host}/what:rssfeed/"
        self.company_name = (company_name or "").strip() or None

    async def afetch(self) -> list[Job]:
        async with self.make_fetcher(follow_redirects=False) as fetch:
            response = await fetch.request("GET", self.feed_url)
            if response.status_code != 200:
                raise ScraperError(f"Varbi feed returned {response.status_code}")
            jobs = self._parse_feed(response.text)
            if not self.include_descriptions:
                for job in jobs:
                    job.description = None
                return jobs
            semaphore = asyncio.Semaphore(4)
            if len(jobs) > DETAIL_CAP:
                errlog.warn(f"Varbi {self.company_slug}: detail pages capped", None,
                            f"{len(jobs)} adverts; the first {DETAIL_CAP} get their detail page, the rest keep what the feed says")
            results = await asyncio.gather(*(
                self._enrich_or_keep(fetch, semaphore, job) if i < DETAIL_CAP else _keep(job) for i, job in enumerate(jobs)
            ), return_exceptions=True)
            for result in results:
                if isinstance(result, BaseException):
                    raise result
        return [job for job in results if isinstance(job, Job)]

    async def _enrich_or_keep(self, fetch: Fetcher, semaphore: asyncio.Semaphore, job: Job) -> Job | None:
        """One advert whose detail page cannot be read or does not match is kept as the feed lists it; it never costs the other adverts."""
        try:
            return await self._enrich_detail(fetch, semaphore, job)
        except ScraperError as error:
            errlog.warn(f"Varbi {self.company_slug}: detail page not used", None, f"{job.url}: {str(error)[:120]}")
            return job

    def get_description(self, job: Job) -> str | None:
        if job.description:
            return job.description

        async def run() -> str | None:
            async with self.make_fetcher(follow_redirects=False) as fetch:
                response = await fetch.request("GET", self.feed_url)
            if response.status_code != 200:
                raise ScraperError(f"Varbi feed returned {response.status_code}")
            return next(
                (item.description for item in self._parse_feed(response.text)
                 if item.ats_id == job.ats_id), None,
            )

        return self._run_sync(run())

    def _parse_feed(self, xml_text: str) -> list[Job]:
        if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", xml_text, re.I):
            raise ScraperError("Varbi feed contains an unsupported XML declaration")
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as error:
            raise ScraperError("Varbi returned malformed RSS") from error
        channel = root.find("channel") if root.tag == "rss" else None
        if channel is None:
            raise ScraperError("Varbi returned an unrecognized RSS feed")
        heading = _text(channel.findtext("title", ""))
        company = self.company_name
        if company is None and _COMPANY_PREFIX.match(heading):
            company = _COMPANY_PREFIX.sub("", heading).strip()
        if not company:
            raise ScraperError("Varbi feed omitted a readable employer name")
        # A renamed employer keeps its old tenant host as an alias, and Varbi
        # caches one feed for both hosts: the feed can link the other host,
        # the one its own description names as the job site. Its adverts are
        # served on either host and on no other tenant's.
        jobsite = _JOBSITE.search(_text(channel.findtext("description", "")))
        hosts = {self.host, jobsite[1].lower()} if jobsite else {self.host}
        jobs: dict[str, Job] = {}
        for item in channel.findall("item"):
            title = _text(item.findtext("title", ""))
            url = (item.findtext("link") or "").strip()
            parsed = urlsplit(url)
            match = _JOB_PATH.fullmatch(parsed.path)
            if (
                parsed.scheme != "https" or parsed.netloc.lower() not in hosts
                or parsed.query or parsed.fragment or not match
            ):
                errlog.warn(f"Varbi {self.company_slug}: advert left out", None, f"untrusted job link: {url[:120]}")
                continue
            url = parsed._replace(netloc=self.host).geturl()
            description = _description_text(item.findtext("description", ""))
            if not title or not description:
                errlog.warn(f"Varbi {self.company_slug}: advert left out", None, f"no title or description: {url[:120]}")
                continue
            if _NON_VACANCY_TITLE.search(title):
                continue
            job_id = match[1]
            if job_id in jobs:
                continue
            jobs[job_id] = Job(
                ats_type=self.ats, ats_id=f"{self.company_slug}:{job_id}",
                title=title, company=company, url=url,
                description=description[:25_000],
                posted_at=_posted_at(item.findtext("pubDate", "")),
                fetched_at=datetime.now(UTC),
                raw={"source_feed": self.feed_url},
            )
        return list(jobs.values())

    async def _enrich_detail(
        self, fetch: Fetcher, semaphore: asyncio.Semaphore, job: Job,
    ) -> Job | None:
        async with semaphore:
            response = await fetch.request(
                "GET", job.url, handled=frozenset({404, 410}),
            )
        if response.status_code in {404, 410}:
            return None
        if response.status_code != 200:
            raise ScraperError(f"Varbi detail returned {response.status_code}")
        return self._apply_detail(job, response.text)

    def _apply_detail(self, job: Job, html_text: str) -> Job | None:
        page = _Detail()
        page.feed(html_text)
        # The page's own address and its details table identify the advert.
        # The heading does not: an advert written in one language only has
        # an empty heading on the page of another language, which is the
        # page the feed links to.
        if not page.has_quick_info or page.og_url != job.url:
            raise ScraperError(f"Varbi detail did not match the listed job: {job.url}")
        # A withdrawn advert still answers 200 with its own address and its
        # details; Varbi only adds a notice in red beside the heading
        # ("This advert is not available!", in the page's language).
        if page.danger_in_header:
            return None
        metadata = {field: " ".join(parts) for field, parts in page.fields.items() if parts}
        deadline_text = metadata.get("ends", "")
        deadline = _date(deadline_text)
        if deadline_text and deadline is None:
            errlog.warn(f"Varbi {self.company_slug}: unrecognised closing date", None, deadline_text[:60])      # kept, as an advert with no closing date
        if deadline and deadline < _today():
            return None
        job.location = ", ".join(
            dict.fromkeys(metadata[field] for field in ("town", "county", "country")
                          if metadata.get(field))
        ) or None
        country = metadata.get("country", "")
        job.country_iso = (countries.code(country) or "").upper() or _COUNTRIES.get(country.casefold())
        if job.country_iso:
            job.region = "Europe"
        job.requisition_id = metadata.get("reference-number") or None
        job.commitment = metadata.get("type-of-employment") or None
        job.employment_type = _employment_type(metadata)
        raw = dict(job.raw or {})
        raw["metadata"] = metadata
        if deadline:
            raw["application_deadline_date"] = deadline.isoformat()
        job.raw = raw
        job_id = str(job.ats_id).rsplit(":", 1)[-1]
        for url in page.links:
            parsed = urlsplit(url)
            if (
                parsed.scheme == "https" and parsed.netloc.lower() == self.host
                and not parsed.query and not parsed.fragment
                and re.fullmatch(
                    rf"/(?:[a-z]{{2}}/)?(?:what:login/jobID:{re.escape(job_id)}/type:job/apply:1"
                    rf"|apply/positionquick/{re.escape(job_id)})/",
                    parsed.path,
                )
            ):
                job.apply_url = url
                break
        return job


def _today() -> date:
    """Today's date in UTC. It is never ahead of the date in the Nordic countries, so an advert is never dropped before its
    deadline has passed; it can stay up to a few hours after it."""
    return datetime.now(UTC).date()


def _text(value: str) -> str:
    return html.unescape(html.unescape(value)).strip()


class _Text(HTMLParser):
    """Visible text of a fragment (script and style left out), white space folded."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data.strip())


def _description_text(value: str) -> str:
    parser = _Text()
    parser.feed(_text(value))
    return " ".join(" ".join(parser.parts).split())


class _Detail(HTMLParser):
    """What the detail page needs, read with the standard library: the og:url meta, whether a table.quick-info exists, the text of
    each .quick-info-<field> td, whether a .text-danger sits inside .page-header, and every link."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.og_url = None
        self.has_quick_info = False
        self.fields: dict[str, list[str]] = {}
        self.danger_in_header = False
        self.links: list[str] = []
        self._stack: list[tuple[str, set[str]]] = []
        self._field = None
        self._field_depth = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = set((a.get("class") or "").split())
        if tag == "meta" and a.get("property") == "og:url":
            self.og_url = a.get("content")
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        if tag == "table" and "quick-info" in classes:
            self.has_quick_info = True
        if "text-danger" in classes and any("page-header" in c for _, c in self._stack):
            self.danger_in_header = True
        if tag == "td" and self._field is None:
            for field in _METADATA_FIELDS:
                if f"quick-info-{field}" in {c for _, cs in self._stack for c in cs}:
                    self._field, self._field_depth = field, len(self._stack)
                    self.fields.setdefault(field, [])
                    break
        if tag not in ("meta", "br", "img", "input", "link", "hr"):
            self._stack.append((tag, classes))

    def handle_endtag(self, tag):
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i][0] == tag:
                del self._stack[i:]
                break
        if self._field is not None and len(self._stack) <= self._field_depth:
            self._field = None

    def handle_data(self, data):
        if self._field is not None and data.strip():
            self.fields[self._field].append(data.strip())


def _posted_at(value: str) -> datetime | None:
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo else None


def _date(value: str) -> date | None:
    value = value.strip()
    numeric = re.fullmatch(r"(\d{2})[-.](\d{2})[-.](\d{4})", value)
    if numeric:
        try:
            return date(int(numeric[3]), int(numeric[2]), int(numeric[1]))
        except ValueError:
            return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        match = re.fullmatch(
            r"(\d{1,2})[.\s]+([a-z]+)[.\s]+(\d{4})", value.casefold(),
        )
        if match and match[2] in _MONTHS:
            try:
                return date(int(match[3]), _MONTHS[match[2]], int(match[1]))
            except ValueError:
                pass
        return None


def _employment_type(metadata: dict[str, str]) -> str | None:
    contract = metadata.get("type-of-employment", "").casefold()
    hours = metadata.get("hours", "").casefold()
    if contract.strip() in {"contract", "contractor"}:
        return "CONTRACT"
    if any(word in contract for word in ("internship", "praktik")):
        return "INTERN"
    if any(word in contract for word in ("temporary", "vikariat", "visstid", "tidsbegräns", "tidsbegrænset", "midlertidig")) or contract.startswith("bepaalde tijd"):
        return "TEMPORARY"
    part_time = any(word in hours for word in ("part time", "part-time", "parttime", "deltid"))
    full_time = any(word in hours for word in ("full time", "full-time", "fulltime", "heltid", "fuldtid"))
    if part_time and full_time:
        return None
    if part_time:
        return "PART_TIME"
    if full_time:
        return "FULL_TIME"
    return None
