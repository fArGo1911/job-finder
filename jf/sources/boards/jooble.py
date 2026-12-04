"""Jooble job search API, optional, needs the person's own free key.
Kind: api. Terms: Jooble's API terms, unread (BUILD-PLAN-MASTER open item 4, read 2026-11-18).
Rate: 1 request per second per host; every request goes through jf/polite.py (1 request per second per host unless said otherwise, saved 429 cooldown).
Cache: none. Fixtures: tests/recorded/ and the tests named in tests/test_sources*.py (recorded pages, replayed; the suite never contacts the board)."""

from ...core import NotConfigured, Result, vacancy
from ...polite import http_json
from .._common import _run_queries, role_queries

REPORTED_AS = "Jooble (optional)"     # the name this board is reported under in the search statistics


def jooble(c, ctx):
    """Jooble aggregator API. Optional: needs a key requested from Jooble. NOT TESTED - no key supplied, and
    its terms page could not be read from this PC. Returns short extracts only."""
    from jf.profile import vault
    key = vault.load("JobFinder Jooble") or c.get("api_key")     # R-04: the vault first; a key still in config.json (a migration that failed) is only the fallback
    if not key:
        raise NotConfigured("optional - add a free Jooble key in Settings > Connections (ask Jooble for one at https://jooble.org/api/about)")

    def fetch(q):
        role, place = q
        d = http_json(f"https://jooble.org/api/{key}", method="POST", body={"keywords": role, "location": place})
        for h in d.get("jobs", []):
            yield h.get("id") or h.get("link"), vacancy(h.get("title"), h.get("company"), h.get("location"), "Jooble",
                                                        h.get("link"), "", h.get("updated"), h.get("snippet"),
                                                        h.get("type", ""))
    return _run_queries([(r, t) for r in role_queries(ctx) for _, t in ctx["places"]], fetch, Result(), "Jooble")

