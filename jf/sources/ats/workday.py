"""Workday career sites: one connector (site id -> (vacancies, adverts listed)), moved out of jf/sources/ats/__init__.py (M4).
Kind: ats. Terms: public career-site endpoints made for embedding; vendors' developer terms still unread (read 2026-11-18, gap: BUILD-PLAN-MASTER open item 4).
Rate: 1 request per second per host (jf/polite.py), 429 -> saved Retry-After cooldown. Cache: none.
Fixtures: tests/recorded/ and the tests named in tests/test_career_sites.py and tests/test_open_items_18nov.py (recorded or stand-in answers)."""

from ...core import vacancy
from ._common import PAGE_CAP, http_json, nice


def workday(site, ctx):
    """site = '<tenant>.wdN.myworkdayjobs.com/<SiteName>'. Workday only offers paged search, so the
    configured places are used as search text; the advert's real location is confirmed from its detail."""
    host, _, name = site.partition("/")
    tenant = host.split(".")[0]
    api = f"https://{host}/wday/cxs/{tenant}/{name}"
    seen, out = set(), []
    for _, term in ctx["places"]:
        offset, total = 0, 1
        while offset < min(total, PAGE_CAP):
            d = http_json(api + "/jobs", method="POST",
                          body={"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": term})
            total = d.get("total", 0) if offset == 0 else total
            posts = d.get("jobPostings", [])
            if not posts:
                break
            for p in posts:
                path = p.get("externalPath")
                if not path or path in seen:
                    continue
                seen.add(path)

                def detail(path=path):
                    i = http_json(api + path).get("jobPostingInfo", {})
                    locs = [i.get("location") or ""] + list(i.get("additionalLocations") or [])
                    return {"raw": i.get("jobDescription", ""), "location": "; ".join(x for x in locs if x),
                            "published": i.get("startDate", ""), "employment_type": i.get("timeType", ""),
                            "original_listing": True, "requisition_id": i.get("jobReqId"),
                            "application_deadline": i.get("endDate")}
                v = vacancy(p.get("title"), nice(tenant), p.get("locationsText", ""), "Workday",
                            f"https://{host}/{name}{path}", detail=detail)
                v["geo_pending"] = True  # '2 Locations' etc.: location is only known after the detail fetch
                out.append(v)
            offset += 20
    return out, len(seen)

