"""Eightfold career sites: one connector (site id -> (vacancies, adverts listed)), moved out of jf/sources/ats/__init__.py (M4).
Kind: ats. Terms: public career-site endpoints made for embedding; vendors' developer terms still unread (read 2026-11-18, gap: BUILD-PLAN-MASTER open item 4).
Rate: 1 request per second per host (jf/polite.py), 429 -> saved Retry-After cooldown. Cache: none.
Fixtures: tests/recorded/ and the tests named in tests/test_career_sites.py and tests/test_open_items_18nov.py (recorded or stand-in answers)."""

from ...core import vacancy
from ._common import PAGE_CAP, http_json, nice


def eightfold(site, ctx):
    """site = '<careers host>|<domain>', e.g. 'jobs.example.com|example.com'."""
    host, _, domain = site.partition("|")
    seen, out = set(), []
    for _, term in ctx["places"]:
        start, count = 0, 1
        while start < min(count, PAGE_CAP):
            d = http_json(f"https://{host}/api/pcsx/search",
                          {"domain": domain, "query": "", "location": term, "start": start, "sort_by": "timestamp"})["data"]
            count = d.get("count", 0)
            posts = d.get("positions", [])
            if not posts:
                break
            for p in posts:
                if p["id"] in seen:
                    continue
                seen.add(p["id"])

                def detail(pid=p["id"]):
                    i = http_json(f"https://{host}/api/pcsx/position_details", {"position_id": pid, "domain": domain})["data"]
                    return {"raw": i.get("jobDescription", "")}
                out.append(vacancy(p.get("name"), nice(domain.split(".")[0]), "; ".join(p.get("locations") or []),
                                   "Eightfold", f"https://{host}{p.get('positionUrl', '')}", published=p.get("postedTs"),
                                   detail=detail))
            start += len(posts)
    return out, len(seen)

