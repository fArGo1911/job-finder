# Source: https://github.com/kalil0321/ats-scrapers/blob/66ef4ce8f34031d1e9b495b3311f0e17afd4dd1b/src/ats_scrapers/scrapers/_engagement.py @ 66ef4ce8f3 (25 Nov 2026)
# Licence: MIT
# Copyright: Copyright (c) 2026 Kalil Bouzigues
# Changed: import paths only
"""Read an explicit relationship from an ATS contract or employment-type label."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from jf.vendor.ats_scrapers.models import EngagementType

_LABELS: dict[str, EngagementType] = {
    "permanent": "permanent",
    "permanent employee": "permanent",
    "permanent employment": "permanent",
    "fixed term": "fixed_term",
    "fixed term contract": "fixed_term",
    "fixed term employment": "fixed_term",
    "independent contractor": "independent_contractor",
    "self employed": "independent_contractor",
    "selfemployed": "independent_contractor",
    "freelancer": "independent_contractor",
    "freelance": "independent_contractor",
    "temporary": "temporary",
    "temporary employment": "temporary",
    "apprentice": "apprenticeship",
    "apprenticeship": "apprenticeship",
    "intern": "internship",
    "internship": "internship",
}


def engagement_from_label(value: object) -> EngagementType | None:
    if not isinstance(value, str):
        return None
    label = re.sub(r"[\s_-]+", " ", value.strip().casefold())
    # Pinpoint and Recruitee combine schedule and duration in either order.
    label = re.sub(r"^(?:full|part) ?time | (?:full|part) ?time$", "", label)
    return _LABELS.get(label)
