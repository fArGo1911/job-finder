"""SmartRecruiters company career pages: one connector (site id -> (vacancies, adverts listed)), moved out of jf/sources/ats/__init__.py (M4).
Kind: ats. Terms: public career-site endpoints made for embedding; vendors' developer terms still unread (read 2026-11-18, gap: BUILD-PLAN-MASTER open item 4).
Rate: 1 request per second per host (jf/polite.py), 429 -> saved Retry-After cooldown. Cache: none.
Fixtures: tests/recorded/ and the tests named in tests/test_career_sites.py and tests/test_open_items_18nov.py (recorded or stand-in answers)."""

from jf.profile import countries
from ...core import vacancy
from ._common import http_json


def sr_countries(ctx=None):
    """SmartRecruiters country codes to read: the countries of the profile's places (config.json), by pack; both
    packs of the first release when the profile is not at hand."""
    geo = (ctx or {}).get("geo")
    codes = {countries.code(c) for c in getattr(geo, "countries", [])} - {""}
    return sorted(codes or {"gb", "se"})


def sr_detail(company, job_id):
    d = http_json(f"https://api.smartrecruiters.com/v1/companies/{company}/postings/{job_id}")
    secs = ((d.get("jobAd") or {}).get("sections") or {})
    raw = "".join(f"<h3>{(s or {}).get('title', '')}</h3>{(s or {}).get('text', '')}" for s in secs.values())
    result = {"raw": raw, "apply_url": d.get("applyUrl", "")}
    tenant = (d.get("company") or {}).get("identifier")
    tenant_matches = not tenant or (isinstance(tenant, str) and tenant.casefold() == company.casefold())
    if tenant_matches and str(d.get("id") or job_id) == str(job_id):
        if isinstance(job := d.get("jobId"), str) and job.strip():
            result["_smartrecruiters_job_id"] = job.strip().casefold()
        if isinstance(ref := d.get("refNumber"), str) and ref.strip():
            result["requisition_id"] = ref.strip()
        if isinstance(city := (d.get("location") or {}).get("city"), str) and city.strip():
            result["_smartrecruiters_city"] = city.strip()
    return result


def sr_vacancy(h, source, found_by=""):
    l = h.get("location") or {}
    country = countries.get(l.get("country")) and countries.name(l.get("country")) or (l.get("country") or "").upper()
    comp = h.get("company") or {}
    url = f"https://jobs.smartrecruiters.com/{comp.get('identifier')}/{h['id']}"
    v = vacancy(h.get("name"), comp.get("name"), ", ".join(x for x in (l.get("city"), country) if x), source, url,
                url, h.get("releasedDate"), employment_type=(h.get("typeOfEmployment") or {}).get("label", ""),
                found_by=found_by, detail=lambda: sr_detail(comp.get("identifier"), h["id"]))
    if isinstance(city := l.get("city"), str) and city.strip():
        v["_smartrecruiters_city"] = city.strip()
    v["employer_page"] = True          # SmartRecruiters lists a posting only while it is open on the employer's own page (AZ-AUDIT 1.4)
    return v


def smartrecruiters(site, ctx):
    out, n = [], 0
    for country in sr_countries(ctx):
        offset, total = 0, 1
        while offset < total:
            data = http_json(f"https://api.smartrecruiters.com/v1/companies/{site}/postings",
                             {"country": country, "limit": 100, "offset": offset})
            total = data.get("totalFound", 0)
            for h in data.get("content", []):
                n += 1
                out.append(sr_vacancy(h, "SmartRecruiters"))
            offset += 100
    return out, n

