"""Employer career sites from employers.json plus those discovered in earlier runs (reads them through jf/sources/ats).
Kind: ats. Terms: see jf/sources/ats/__init__.py (read 2026-11-18).
Rate: 1 request per second per host; every request goes through jf/polite.py (1 request per second per host unless said otherwise, saved 429 cooldown).
Cache: none. Fixtures: tests/recorded/ and the tests named in tests/test_sources*.py (recorded pages, replayed; the suite never contacts the board)."""

from .. import ats
from ...core import NotConfigured

REPORTED_AS = "Employer career sites (optional watch list)"     # the name this board is reported under in the search statistics


def career_sites(c, ctx):
    """Employer career sites from employers.json plus those discovered in earlier runs."""
    sites = {p: list(dict.fromkeys(ids)) for p, ids in ctx["career_sites"].items()}
    if not any(sites.values()):
        raise NotConfigured("no employer career sites are set up (optional)")
    return ats.read_all(sites, ctx)

