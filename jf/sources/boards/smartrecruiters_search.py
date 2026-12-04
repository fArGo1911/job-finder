"""jobs.smartrecruiters.com: one public search across every employer on SmartRecruiters.
Kind: api. Terms: public search endpoint, vendor developer terms unread (BUILD-PLAN-MASTER open item 4, read 2026-11-18).
Rate: 1 request per second per host; every request goes through jf/polite.py (1 request per second per host unless said otherwise, saved 429 cooldown).
Cache: none. Fixtures: tests/recorded/ and the tests named in tests/test_sources*.py (recorded pages, replayed; the suite never contacts the board)."""

from .. import ats
from ...core import Result
from ...polite import http_json
from jf.profile import countries
from .._common import _run_queries, role_queries

REPORTED_AS = "SmartRecruiters job search (all employers on SmartRecruiters)"     # the name this board is reported under in the search statistics


def _my_countries(ctx):
    """The ISO codes (lower case) of the person's countries, or an empty set when ANY of their places has a country the packs cannot resolve (Malaysia, 'Remote',
    'Europe'): then nothing can be told apart and no advert is dropped (a missing fact never rejects; Opus review of febd5f71: Madrid + Kuala Lumpur lost the Kuala Lumpur advert)."""
    geo = ctx.get("geo")
    codes = [countries.code(geo.country(m)) for m, _ in (ctx.get("places") or [])] if geo else []
    return set() if not codes or "" in codes else {c.lower() for c in codes}


def smartrecruiters_search(c, ctx):
    """jobs.smartrecruiters.com: one public search across every employer on SmartRecruiters.
    The place has to be part of the keywords (its country filter is ignored by the service)."""
    mine = _my_countries(ctx)
    seen = {"read": set(), "kept": set()}      # distinct adverts: every (role, place) query returns the same rows, a row is counted once

    def fetch(q):
        # AZ-1.16, measured live 1 Dec 2026: the service ignores country, city, location and offset (identical answers with or without them) and matches
        # the keyword words as 'any of': 'director Toronto' returned 80 adverts and none in Toronto, 'nurse New York' 96 in the United States. An advert in
        # a country the person did not name is not an answer to the search: it is dropped here and counted, not passed on as 'read'.
        d = http_json("https://jobs.smartrecruiters.com/sr-jobs/search", {"keyword": " ".join(q), "limit": 100})
        for h in d.get("content", []):
            seen["read"].add(h["id"])
            where = str((h.get("location") or {}).get("country") or "").lower()
            if mine and where and where not in mine:
                continue
            seen["kept"].add(h["id"])
            yield h["id"], ats.sr_vacancy(h, "SmartRecruiters job search")
    # the service returns at most 100 results per query and cannot be paged, so many specific queries are
    # the only way to reach more of it
    queries = [(r, t) for market, t in ctx["places"] for r in role_queries(ctx, market) + c.get("extra_queries", [])]
    res = _run_queries(queries, fetch, Result(), "SmartRecruiters job search")
    if ctx.get("places"):
        res.note = "its search uses place words as keywords"
    if seen["read"] and mine:
        res.note = f"{len(seen['read'])} adverts came back, {len(seen['kept'])} in your countries ({res.note})"
    return res

