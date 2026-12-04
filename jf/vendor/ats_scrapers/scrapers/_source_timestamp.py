# Source: https://github.com/kalil0321/ats-scrapers/blob/66ef4ce8f34031d1e9b495b3311f0e17afd4dd1b/src/ats_scrapers/scrapers/_source_timestamp.py @ 66ef4ce8f3 (25 Nov 2026)
# Licence: MIT
# Copyright: Copyright (c) 2026 Kalil Bouzigues
# Changed: import paths only
"""Parse explicit posting-record clocks from public provider payloads."""

from __future__ import annotations

import re
from datetime import UTC, datetime

# datetime preserves microseconds. Additional fractional digits must be zero
# for the source instant to be exactly representable.
_TIMESTAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d{1,6}0*)?"
    r"(?:Z| UTC|[+-](?:[01]\d|2[0-3]):[0-5]\d)"
)


def source_timestamp(value: object) -> datetime | None:
    """Return an exact UTC instant for an offset-bearing source timestamp."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not _TIMESTAMP.fullmatch(text):
        return None
    if text.endswith(" UTC"):
        text = text.removesuffix(" UTC") + "+00:00"
    try:
        return datetime.fromisoformat(text).astimezone(UTC)
    except (OverflowError, ValueError):
        return None
