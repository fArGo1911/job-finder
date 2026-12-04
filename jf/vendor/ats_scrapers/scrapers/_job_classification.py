# Source: https://github.com/kalil0321/ats-scrapers/blob/66ef4ce8f34031d1e9b495b3311f0e17afd4dd1b/src/ats_scrapers/scrapers/_job_classification.py @ 66ef4ce8f3 (25 Nov 2026)
# Licence: MIT
# Copyright: Copyright (c) 2026 Kalil Bouzigues
# Changed: import paths only
"""Map source classifications without inferring qualifications from job text."""

from __future__ import annotations

from typing import Literal

from jf.vendor.ats_scrapers.models import EducationRequirement


def classification_label(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    label = value.strip()
    if label.casefold() in {
        "", "-", "n/a", "none", "not applicable", "not specified", "other", "unknown", "unspecified",
    }:
        return None
    return label


def education_level(
    value: object, *, requirement: Literal["required", "unspecified"] = "unspecified"
) -> list[EducationRequirement] | None:
    label = classification_label(value)
    if label is None or label.casefold() in {
        "not required", "no requirement", "equivalent experience",
        "expérience équivalente", "gleichwertige erfahrung", "experiencia equivalente",
    }:
        return None
    return [EducationRequirement(label=label, requirement=requirement)]
