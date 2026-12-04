"""Jobylon job feeds: one connector (site id -> (vacancies, adverts listed)), moved out of jf/sources/ats/__init__.py (M4).
Kind: ats. Terms: public career-site endpoints made for embedding; vendors' developer terms still unread (read 2026-11-18, gap: BUILD-PLAN-MASTER open item 4).
Rate: 1 request per second per host (jf/polite.py), 429 -> saved Retry-After cooldown. Cache: none.
Fixtures: tests/recorded/ and the tests named in tests/test_career_sites.py and tests/test_open_items_18nov.py (recorded or stand-in answers)."""

from ...core import vacancy
from ._common import http_json


def jobylon(site, ctx):
    """site = the id of the employer's public Jobylon feed."""
    listed = http_json(f"https://feed.jobylon.com/feeds/{site}/", {"format": "json"})
    out = []
    for h in listed:
        locs = []
        for l in h.get("locations") or []:
            l = l.get("location") or {}
            locs.append(", ".join(str(x) for x in (l.get("city"), l.get("municipality"), l.get("country")) if x) or l.get("text", ""))
        urls = h.get("urls") or {}
        out.append(vacancy(h.get("title"), (h.get("company") or {}).get("name", ""), "; ".join(x for x in locs if x),
                           "Jobylon", urls.get("ad"), urls.get("apply"), h.get("from_date"),
                           (h.get("descr") or "") + "<h3>Requirements</h3>" + (h.get("skills") or ""),
                           h.get("employment_type", "")))
    return out, len(listed)

