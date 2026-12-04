"""Arbetsformedlingen Platsbanken through the JobTech open API.
Kind: api. Terms: JobTech, read 2026-11-18 (jobsearch keyless, ads CC0, code Apache-2.0, VERIFICATION.md).
Rate: 1 request per second per host; every request goes through jf/polite.py (1 request per second per host unless said otherwise, saved 429 cooldown).
Cache: none. Fixtures: tests/recorded/ and the tests named in tests/test_sources*.py (recorded pages, replayed; the suite never contacts the board)."""

from jf.profile import countries, places
from ...core import NotConfigured, Result, vacancy
from ...polite import http_json
from .._common import SE_LABEL, SE_NAME, SE_SERVICE, _run_queries, require_country, local_towns, role_queries

REPORTED_AS = SE_LABEL     # the name this board is reported under in the search statistics


def jobtech(c, ctx):
    """Arbetsformedlingen Platsbanken through the JobTech open API (Sweden). Full adverts, no key."""
    require_country("jobtech", ctx)
    regions = c.get("region_concept_ids")
    # no region ids (nothing in the program sets them; walker round 16): ask by role and town, the way the service's own search box works
    swedish = [(m, t) for m, t in ctx["places"] if countries.code(ctx["geo"].country(m)) == "se"]
    wide = any(places.nationwide(m, ctx["geo"].country(m)) for m, _ in swedish)
    towns = [] if wide else local_towns([t for _, t in swedish])
    if wide:
        regions = None
    if not (regions or towns or wide):
        raise NotConfigured("no Swedish town or region in your profile, so it is not searched")
    cap = c.get("max_per_query", 300)
    code_cap = c.get("max_per_code_query", 1000)     # a code query holds every advert of the person's occupation groups in a town: it may be larger
    by_code = _code_queries(ctx, regions, towns, wide=wide) if c.get("by_occupation", True) else {}

    def fetch(q):
        offset, total = 0, 1
        coded = isinstance(q, (str, tuple)) and q in by_code      # an extra query may be a list (not hashable): it is never a code query
        if coded:
            params = by_code[q]
        else:
            params = {"q": q if regions or isinstance(q, str) else " ".join(q)}
            if regions:
                params["region"] = regions
        while offset < min(total, code_cap if coded else cap):
            d = http_json("https://jobsearch.api.jobtechdev.se/search", {**params, "limit": 100, "offset": offset})
            total = (d.get("total") or {}).get("value", 0)
            if not d.get("hits"):
                break
            for h in d["hits"]:
                a = h.get("workplace_address") or {}
                v = vacancy(
                    h.get("headline"), (h.get("employer") or {}).get("name"),
                    ", ".join(x for x in (a.get("municipality"), a.get("region"), SE_NAME) if x), SE_SERVICE,
                    h.get("webpage_url"), (h.get("application_details") or {}).get("url"), h.get("publication_date"),
                    (h.get("description") or {}).get("text_formatted") or (h.get("description") or {}).get("text"),
                    (h.get("employment_type") or {}).get("label", ""), source_id=h["id"])
                if h.get("application_deadline"):
                    v["application_deadline"] = h["application_deadline"]
                if h.get("removed") is True:
                    v["_board_closed"] = True
                yield h["id"], v
            offset += 100
    roles = role_queries(ctx, country="se") + c.get("extra_queries", [])
    return _run_queries(list(by_code) + (roles if regions or wide else [(" ".join(str(x) for x in r) if isinstance(r, (list, tuple)) else r, t) for r in roles for t in towns]), fetch, Result(), SE_SERVICE)


def _code_queries(ctx, regions, towns, *, wide=False):
    """{query: params} for a search by occupation code (SEARCH-FROM-CV): the service files every advert under an occupation group (SSYK 2012), so asking
    for the person's occupation groups finds adverts whatever their title says; the title words still run as well. The groups come ready in
    ctx['occupation_codes'] (job_finder.py, from jf/occupations.py: 'se_groups' ids and 'se_group_labels'). The query is named by the groups' own
    labels, so 'found by' says what was asked."""
    codes = ctx.get("occupation_codes") or {}
    groups = [g for g in codes.get("se_groups") or [] if isinstance(g, str) and g]
    if not groups:
        return {}
    labels = codes.get("se_group_labels") or {}
    name = " + ".join(labels.get(g) or g for g in groups)
    if wide:
        return {name: {"occupation-group": groups}}
    if regions:
        return {name: {"occupation-group": groups, "region": regions}}
    return {(name, t): {"occupation-group": groups, "q": t} for t in towns}
