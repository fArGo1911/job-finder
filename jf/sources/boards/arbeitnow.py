"""arbeitnow.com free job-board API (adverts gathered from several platforms, full text).
Kind: api. Terms: the free API's own page, unread (BUILD-PLAN-MASTER open item 4, read 2026-11-18).
Rate: 1 request per second per host; every request goes through jf/polite.py (1 request per second per host unless said otherwise, saved 429 cooldown).
Cache: none. Fixtures: tests/recorded/ and the tests named in tests/test_sources*.py (recorded pages, replayed; the suite never contacts the board)."""

from ...core import NotConfigured, Result, parse_date, short_err, vacancy
from ...polite import http_json
from .._common import profile_countries, require_country

REPORTED_AS = "Arbeitnow (aggregator)"     # the name this board is reported under in the search statistics
# Arbeitnow's free, keyless editions (documented on its blog, read 25 Nov 2026; the UK edition launched in 2026). W70: a UK profile
# used to get nothing from it because only the German edition was read.
EDITIONS = {"de": "https://www.arbeitnow.com/api/job-board-api", "gb": "https://www.arbeitnow.co.uk/api/job-board-api"}


def arbeitnow(c, ctx):
    """arbeitnow.com free job-board API: adverts gathered from several recruitment platforms, full text.
    Mostly Germany; useful for some cities, nothing for others. It is rate-limited, so reading stops politely."""
    require_country("arbeitnow", ctx)
    res, seen = Result(), set()
    known = profile_countries(ctx)
    urls = [u for cc, u in EDITIONS.items() if cc in known]
    if not urls:
        if ctx.get("places"):
            # a place in a country the packs do not know: the first edition would read ~3,400 adverts of another country for nothing
            # and use up the service's rate limit (walker round 16), so it is not asked
            raise NotConfigured("Arbeitnow (aggregator) covers only the countries of its own editions, and none of your places is there")
        urls = [EDITIONS["de"]]                                                       # no place yet: the edition it always read
    for base in urls:
        for page in range(1, c.get("max_pages", 14) + 1):
            try:
                data = http_json(base, {"page": page}).get("data", [])
            except Exception as e:
                if page == 1 and base == urls[0]:
                    raise
                res.note = f"stopped after {page - 1} pages ({short_err(e)})"
                break
            if not data:
                break
            for h in data:
                res.read += 1
                if h.get("slug") in seen:
                    continue
                seen.add(h.get("slug"))
                v = vacancy(h.get("title"), h.get("company_name"), h.get("location"), "Arbeitnow", h.get("url"), h.get("url"),
                            raw=h.get("description"), employment_type=", ".join(h.get("job_types") or []), remote=h.get("remote"))
                # The aggregator's record creation date can be later than the employer advert.
                v["source_listed"] = parse_date(h.get("created_at"))
                v["found_by"].add("Arbeitnow")
                res.jobs.append(v)
    return res

