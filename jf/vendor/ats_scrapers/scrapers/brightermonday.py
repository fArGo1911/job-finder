# Source: https://github.com/kalil0321/ats-scrapers/blob/66ef4ce8f34031d1e9b495b3311f0e17afd4dd1b/src/ats_scrapers/scrapers/brightermonday.py @ 66ef4ce8f3 (25 Nov 2026)
# Licence: MIT
# Copyright: Copyright (c) 2026 Kalil Bouzigues
# Changed: import paths only (ats_scrapers -> jf.vendor.ats_scrapers); the work is in _listings_board.py in this folder.
"""BrighterMonday: the job board of Kenya and Uganda."""

from __future__ import annotations

from typing import ClassVar

from jf.vendor.ats_scrapers.models import ATSType
from jf.vendor.ats_scrapers.scrapers._listings_board import ListingsBoardScraper
from jf.vendor.ats_scrapers.scrapers.base import ScraperRegistry


@ScraperRegistry.register(ATSType.BRIGHTERMONDAY)
class BrighterMondayScraper(ListingsBoardScraper):
    """BrighterMonday: ``ke``, ``ug``, or every site."""

    ats = ATSType.BRIGHTERMONDAY
    sites: ClassVar[dict[str, tuple[str, str]]] = {
        "ke": ("www.brightermonday.co.ke", "Kenya"),
        "ug": ("www.brightermonday.co.ug", "Uganda"),
    }
