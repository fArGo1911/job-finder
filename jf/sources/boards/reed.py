"""Reed (UK) job search API, optional, needs the person's own free key.
Kind: api. Terms: Reed's API terms, unread (BUILD-PLAN-MASTER open item 4, read 2026-11-18).
Rate: 1 request per second per host; every request goes through jf/polite.py (1 request per second per host unless said otherwise, saved 429 cooldown).
Cache: none. Fixtures: tests/recorded/ and the tests named in tests/test_sources*.py (recorded pages, replayed; the suite never contacts the board)."""

from jf import polite
from jf.profile import countries
from ...core import NotConfigured, Result, vacancy
from .._common import _run_queries

REPORTED_AS = "Reed (UK, optional)"     # the name this board is reported under in the search statistics


def reed(c, ctx):
    """Reed.co.uk search API (UK). Optional: needs a free API key. NOT TESTED - no key has been supplied."""
    import base64
    from jf.profile import vault
    key = vault.load("JobFinder Reed") or c.get("api_key")     # R-04: the vault first; a key still in config.json (a migration that failed) is only the fallback
    if not key:
        raise NotConfigured("optional - add a free Reed key in Settings > Connections (get one at https://www.reed.co.uk/developers)")
    base = "https://www.reed.co.uk/api/1.0"
    places = [t for m, t in ctx["places"] if countries.code(ctx["geo"].country(m)) in countries.source_countries("reed")]

    def call(url, params=None):
        token = base64.b64encode(f"{key}:".encode()).decode()
        return polite.get_json(url, params=params, headers=dict(polite.JSON_HEADERS, Authorization=f"Basic {token}"))

    def fetch(q):
        role, place = q
        skip = 0
        while skip < c.get("max_per_query", 200):
            d = call(base + "/search", {"keywords": role, "locationName": place,
                                        "distanceFromLocation": c.get("distance_miles", 15),
                                        "resultsToTake": 100, "resultsToSkip": skip})
            rows = d.get("results", [])
            for h in rows:
                yield h["jobId"], vacancy(
                    h.get("jobTitle"), h.get("employerName"), h.get("locationName"), "Reed", h.get("jobUrl"), "",
                    h.get("date"), h.get("jobDescription"),
                    detail=lambda i=h["jobId"]: {"raw": call(f"{base}/jobs/{i}").get("jobDescription", "")})
            if len(rows) < 100:
                break
            skip += 100
    return _run_queries([(r, p) for r in ctx["roles"] for p in places], fetch, Result(), "Reed")

