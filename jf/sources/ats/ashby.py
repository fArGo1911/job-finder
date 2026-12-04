"""Ashby job boards: one connector (site id -> (vacancies, adverts listed)), moved out of jf/sources/ats/__init__.py (M4).
Kind: ats. Terms: public career-site endpoints made for embedding; vendors' developer terms still unread (read 2026-11-18, gap: BUILD-PLAN-MASTER open item 4).
Rate: 1 request per second per host (jf/polite.py), 429 -> saved Retry-After cooldown. Cache: none.
Fixtures: tests/recorded/ and the tests named in tests/test_career_sites.py and tests/test_open_items_18nov.py (recorded or stand-in answers)."""

from ...core import parse_date, vacancy
from ._common import http_json, nice


def ashby(site, ctx):
    listed = http_json(f"https://api.ashbyhq.com/posting-api/job-board/{site}").get("jobs", [])
    out = []
    for h in listed:
        locs = [h.get("location") or ""] + [x.get("location", "") for x in (h.get("secondaryLocations") or [])]
        job = vacancy(h.get("title"), nice(site), "; ".join(x for x in locs if x), "Ashby", h.get("jobUrl"),
                      h.get("applyUrl"), raw=h.get("descriptionHtml") or h.get("descriptionPlain"),
                      employment_type=h.get("employmentType", ""))
        # Ashby's public board documents this as the most recent publication.
        job["last_published"] = parse_date(h.get("publishedAt"))
        out.append(job)
    return out, len(listed)

