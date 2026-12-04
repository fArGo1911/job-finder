"""Workable company widgets: one connector (site id -> (vacancies, adverts listed)), moved out of jf/sources/ats/__init__.py (M4).
Kind: ats. Terms: public career-site endpoints made for embedding; vendors' developer terms still unread (read 2026-11-18, gap: BUILD-PLAN-MASTER open item 4).
Rate: 1 request per second per host (jf/polite.py), 429 -> saved Retry-After cooldown. Cache: none.
Fixtures: tests/recorded/ and the tests named in tests/test_career_sites.py and tests/test_open_items_18nov.py (recorded or stand-in answers)."""

from ...core import vacancy
from ._common import http_json, nice


def workable(site, ctx):
    data = http_json(f"https://apply.workable.com/api/v1/widget/accounts/{site}", {"details": "true"})
    listed = data.get("jobs", [])
    out = []
    for h in listed:
        locs = h.get("locations") or [h]
        loc = "; ".join(", ".join(x for x in (l.get("city"), l.get("country")) if x) for l in locs)
        out.append(vacancy(h.get("title"), data.get("name") or nice(site), loc, "Workable", h.get("url"),
                           h.get("application_url"), h.get("published_on"), h.get("description"),
                           h.get("employment_type", "")))
    return out, len(listed)

