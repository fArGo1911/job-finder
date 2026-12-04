"""SAP SuccessFactors career sites (both layouts): one connector (site id -> (vacancies, adverts listed)), moved out of jf/sources/ats/__init__.py (M4).
Kind: ats. Terms: public career-site endpoints made for embedding; vendors' developer terms still unread (read 2026-11-18, gap: BUILD-PLAN-MASTER open item 4).
Rate: 1 request per second per host (jf/polite.py), 429 -> saved Retry-After cooldown. Cache: none.
Fixtures: tests/recorded/ and the tests named in tests/test_career_sites.py and tests/test_open_items_18nov.py (recorded or stand-in answers)."""

import re
import requests

from ... import polite
from ...core import vacancy
from .._common import xml_text
from ._common import PAGE_CAP, http_json, http_text, nice


SF_DESC = re.compile(r'(?is)class="[^"]*jobdescription[^"]*"[^>]*>(.*?)</span>\s*</div>|'
                     r'itemprop="description"[^>]*>(.*?)</(?:span|div)>\s*</div>')


def sf_detail(url):
    t = http_text(url)
    m = SF_DESC.search(t)
    if m:
        return {"raw": m.group(1) or m.group(2)}
    m = re.search(r'(?is)<script type="application/ld\+json">(.*?)</script>', t)
    d = re.search(r'"description"\s*:\s*"((?:[^"\\]|\\.)*)"', m.group(1)) if m else None
    return {"raw": d.group(1).encode().decode("unicode_escape", "replace") if d else ""}


def _text_retry(url, params=None, tries=3, sleep=polite.wait_for):
    """http_text, tried again after a pause when the site is slow or briefly unwell (a timeout, a dropped connection, a 5xx):
    Colt's career site timed out or answered 503 on different searches in turn (18 Nov 2026), and was reported as a
    failure each time. A 4xx is the site's real answer and is not retried."""
    for n in range(tries):
        try:
            return http_text(url, params)
        except (requests.Timeout, requests.ConnectionError) as e:
            err = e
        except requests.HTTPError as e:
            if e.response is None or e.response.status_code < 500:
                raise
            err = e
        if n < tries - 1:
            pause = 2 * (n + 1)
            sleep(pause)
    raise err


def successfactors(site, ctx):
    """site = the careers host, e.g. 'jobs.example.com'. Handles both SuccessFactors career-site layouts:
    the newer one with a JSON search service, and the classic one with an HTML results table."""
    seen, out = set(), []
    company = nice(site.split(".")[-2])
    for _, term in ctx["places"]:
        try:  # newer layout
            page, total = 0, 1
            while page * 10 < min(total, PAGE_CAP):
                d = http_json(f"https://{site}/services/recruiting/v1/jobs", method="POST", body={
                    "locale": "en_GB", "pageNumber": page, "sortBy": "", "keywords": "", "location": term,
                    "facetFilters": {}, "brand": "", "skills": [], "categoryId": 0, "alertId": "", "rcmCandidateId": ""})
                total = d.get("totalJobs", 0)
                rows = d.get("jobSearchResult", [])
                if not rows:
                    break
                for row in rows:
                    x = row.get("response", {})
                    if x.get("id") in seen:
                        continue
                    seen.add(x.get("id"))
                    url = f"https://{site}/job/{x.get('unifiedUrlTitle') or x.get('urlTitle')}/{x.get('id')}-en_GB"
                    out.append(vacancy(x.get("unifiedStandardTitle"), company,
                                       "; ".join(s.strip(" ,") for s in (x.get("jobLocationShort") or [])),
                                       "SuccessFactors", url, published=x.get("unifiedStandardStart"),
                                       detail=lambda u=url: sf_detail(u)))
                page += 1
            continue
        except (requests.HTTPError, ValueError) as e:
            newer_err = e        # normal for a site with the classic layout; written down only if that finds nothing too
        start = 0  # classic layout
        while start < PAGE_CAP:
            t = _text_retry(f"https://{site}/search/", {"q": "", "locationsearch": term, "startrow": start})
            rows = re.findall(r'(?is)<tr class="data-row.*?</tr>', t)
            # No rows for a place is normal when the employer has no job there (an employer may have none in your city), and a 401/404
            # from the newer layout's JSON service just means this site has the classic layout. Only a page that does
            # not look like a results page at all (no 'data-row' table and no 'no results' text) is worth a warning.
            looks_like_results = "jobTitle-link" in t or re.search(r"(?i)no (?:open )?(?:jobs|results|matching|positions|vacancies)|0 jobs|nothing found", t)
            if start == 0 and not rows and not looks_like_results:
                from jf.core import errlog
                errlog.warn(f"SuccessFactors {site}: neither page layout listed jobs", newer_err,
                            f"Place '{term}': the newer layout failed (above) and the classic one gave no rows.")
            for row in rows:
                a = re.search(r'(?is)class="jobTitle-link"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', row)
                if not a or a.group(1) in seen:
                    continue
                seen.add(a.group(1))
                loc = re.search(r'(?is)class="jobLocation"[^>]*>(.*?)</span>', row)
                date = re.search(r'(?is)class="jobDate"[^>]*>(.*?)</span>', row)
                url = f"https://{site}" + xml_text(a.group(1))
                out.append(vacancy(xml_text(a.group(2)), company,
                                   xml_text(loc.group(1)) if loc else "",
                                   "SuccessFactors", url, published=xml_text(date.group(1)) if date else "",
                                   detail=lambda u=url: sf_detail(u)))
            if len(rows) < 25:
                break
            start += 25
    return out, len(seen)

