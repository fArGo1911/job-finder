"""Adzuna job search API, optional, needs the person's own free key.
Kind: api. Terms: Adzuna's API terms, unread (BUILD-PLAN-MASTER open item 4, read 2026-11-18).
Rate: 0.4 requests per second; every request goes through jf/polite.py (1 request per second per host unless said otherwise, saved 429 cooldown).
Cache: none. Fixtures: tests/recorded/ and the tests named in tests/test_sources*.py (recorded pages, replayed; the suite never contacts the board)."""

from jf.profile import countries, places
from ...core import NotConfigured, Result, vacancy
from ...polite import http_json
from .._common import _run_queries

REPORTED_AS = "Adzuna (UK, optional)"     # the name this board is reported under in the search statistics


def adzuna(c, ctx):
    """Adzuna UK (optional). The key is kept in Windows Credential Manager ('JobFinder Adzuna', "app_id:app_key");
    a key still left in config.json is used only when the vault has none. One call per target role, so a search uses about 20 calls."""
    from jf.profile import vault
    stored = vault.load("JobFinder Adzuna")                  # R-04: the vault first; a key still in config.json (a migration that failed) is only the fallback
    if ":" in stored:
        c = dict(c, app_id=stored.split(":", 1)[0], app_key=stored.split(":", 1)[1])
    if not (c.get("app_id") and c.get("app_key")):
        raise NotConfigured("optional - add a free Adzuna key in Settings > Connections (get one at https://developer.adzuna.com)")

    # Adzuna runs one country at a time (/jobs/<cc>/search): a country for each country of the profile that the pack
    # says Adzuna covers. Each selected place keeps its own centre and distance.
    geo = ctx["geo"]
    targets = {}
    for m, t in ctx["places"]:
        country = geo.country(m)
        code = (countries.for_name(country) or {}).get("adzuna")
        if code:
            wide = places.nationwide(m, country)
            radius = places.radius_km(getattr(geo, "places", {}).get(m, {}))
            where = "" if wide else (t if radius else c.get("where") or t)
            targets[where, code, None if wide else radius or c.get("distance_km", 40)] = None
    if not targets:
        raise NotConfigured("Adzuna covers none of the countries you search (see packs/countries)")

    def one(where, cc, distance):
        def fetch(q):
            params = {"app_id": c["app_id"], "app_key": c["app_key"], "what_phrase": q,
                      "results_per_page": 50, "content-type": "application/json"}
            if where:
                params.update(where=where, distance=distance)
            d = http_json(f"https://api.adzuna.com/v1/api/jobs/{cc}/search/1", params, per_second=0.4)
            for h in d.get("results", []):
                yield h["id"], vacancy(h.get("title"), (h.get("company") or {}).get("display_name"),
                                       (h.get("location") or {}).get("display_name"), "Adzuna", h.get("redirect_url"), "",
                                       h.get("created"), h.get("description"), h.get("contract_time", ""))
        return _run_queries(ctx["roles"], fetch, Result(), "Adzuna")
    res = Result()
    for where, cc, distance in targets:
        part = one(where, cc, distance)
        res.jobs += part.jobs
        res.read += part.read
        res.problems += part.problems
    return res

