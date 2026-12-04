"""JobTech JobAd Links: adverts collected from many Swedish job boards (short extracts).
Kind: api. Terms: JobTech, read 2026-11-18 (links keyless, ads CC0, VERIFICATION.md).
Rate: 1 request per second per host; every request goes through jf/polite.py (1 request per second per host unless said otherwise, saved 429 cooldown).
Cache: none. Fixtures: tests/recorded/ and the tests named in tests/test_sources*.py (recorded pages, replayed; the suite never contacts the board)."""

from jf.profile import countries
from ...core import NotConfigured, Result, vacancy
from ...polite import http_json
from .._common import SE_NAME, _run_queries, require_country, local_towns, role_queries

REPORTED_AS = "Swedish job boards via JobTech Links"     # the name this board is reported under in the search statistics


def joblinks(c, ctx):
    """JobTech JobAd Links: adverts collected from many Swedish job boards. Short extracts only."""
    require_country("joblinks", ctx)
    places = local_towns([t for m, t in ctx["places"] if countries.code(ctx["geo"].country(m)) == "se"])
    if not places:      # AZ-2.11: a place in a country the packs do not know (Malaysia) passes the country gate and, with no Swedish town, asked nothing and was reported 'ok: 0'
        raise NotConfigured("no Swedish town in your profile, so it is not searched")

    def fetch(q):
        d = http_json("https://links.api.jobtechdev.se/joblinks", {"q": " ".join(q), "limit": 100})
        for h in d.get("hits", []):
            a = (h.get("workplace_addresses") or [{}])[0]
            link = next((entry for entry in h.get("source_links") or []
                         if isinstance(entry, dict) and isinstance(entry.get("url"), str)
                         and entry["url"].strip().lower().startswith(("http://", "https://"))), {})
            yield h["id"], vacancy(
                h.get("headline"), (h.get("employer") or {}).get("name"),
                ", ".join(x for x in (a.get("municipality"), a.get("region"), SE_NAME) if x),
                f"Swedish job boards ({link.get('label') or 'JobTech Links'})", (link.get("url") or "").strip(), "",
                h.get("publication_date"), h.get("brief"))
    queries = [(r, p) for r in role_queries(ctx, country="se") + c.get("extra_queries", []) for p in places]
    return _run_queries(queries, fetch, Result(), "Swedish job boards")

