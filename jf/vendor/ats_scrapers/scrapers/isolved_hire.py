# Source: https://github.com/kalil0321/ats-scrapers/blob/66ef4ce8f34031d1e9b495b3311f0e17afd4dd1b/src/ats_scrapers/scrapers/isolved_hire.py @ 66ef4ce8f3 (25 Nov 2026)
# Licence: MIT
# Copyright: Copyright (c) 2026 Kalil Bouzigues
# Changed: import paths (ats_scrapers -> jf.vendor.ats_scrapers); it is a host name on top of our applicantpro.py port. Everything else is as upstream.
"""isolved Hire public career-site scraper.

isolved Hire runs on the ApplicantPro platform under its own host: the portal
page, the listing call and the detail call are ApplicantPro's, at
``{tenant}.isolvedhire.com``.
"""

from __future__ import annotations

from typing import ClassVar

from jf.vendor.ats_scrapers.models import ATSType
from jf.vendor.ats_scrapers.scrapers.applicantpro import ApplicantProScraper
from jf.vendor.ats_scrapers.scrapers.base import ScraperRegistry


@ScraperRegistry.register(ATSType.ISOLVED_HIRE)
class IsolvedHireScraper(ApplicantProScraper):
    """Scrape one public isolved Hire employer portal."""

    ats = ATSType.ISOLVED_HIRE
    host: ClassVar[str] = "isolvedhire.com"
