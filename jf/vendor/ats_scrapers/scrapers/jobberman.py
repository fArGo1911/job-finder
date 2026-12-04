# Source: https://github.com/kalil0321/ats-scrapers/blob/66ef4ce8f34031d1e9b495b3311f0e17afd4dd1b/src/ats_scrapers/scrapers/jobberman.py @ 66ef4ce8f3 (25 Nov 2026)
# Licence: MIT
# Copyright: Copyright (c) 2026 Kalil Bouzigues
# Changed: import paths only (ats_scrapers -> jf.vendor.ats_scrapers); the work is in _listings_board.py in this folder.
"""Jobberman: the job board of Nigeria and Ghana."""

from __future__ import annotations

from typing import ClassVar

from jf.vendor.ats_scrapers.models import ATSType
from jf.vendor.ats_scrapers.scrapers._listings_board import ListingsBoardScraper
from jf.vendor.ats_scrapers.scrapers.base import ScraperRegistry


@ScraperRegistry.register(ATSType.JOBBERMAN)
class JobbermanScraper(ListingsBoardScraper):
    """Jobberman: ``ng``, ``gh``, or every site."""

    ats = ATSType.JOBBERMAN
    sites: ClassVar[dict[str, tuple[str, str]]] = {
        "ng": ("www.jobberman.com", "Nigeria"),
        "gh": ("www.jobberman.com.gh", "Ghana"),
    }
