"""Helpers shared by the platform connectors of jf/sources/ats/ (M4).
The two network functions here are FORWARDERS: they look http_json / http_text up on the package jf.sources.ats at call time, so a test that
patches `ats.http_text` (the package, also reachable as jf.sources.ats) still changes what every platform file calls.
Kind: ats. Terms: see jf/sources/ats/__init__.py (read 2026-11-18). Rate: jf/polite.py. Cache: none. Fixtures: tests/test_career_sites.py."""
import re
import sys

PAGE_CAP = 150  # most adverts read per employer and place on platforms that only offer paged search


def http_json(*a, **k):
    return sys.modules["jf.sources.ats"].http_json(*a, **k)


def http_text(*a, **k):
    return sys.modules["jf.sources.ats"].http_text(*a, **k)


def nice(token):
    name = re.sub(r"[-_]+", " ", token)
    return name.upper() if len(name) <= 3 else name.title()

