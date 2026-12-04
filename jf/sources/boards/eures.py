"""EURES, the EU job portal: public vacancies of the employment services of the EU, Iceland, Liechtenstein, Norway and Switzerland, each coded to an ESCO occupation.
Kind: api (a keyless JSON search, POST). Terms: the EURES legal notice (https://eures.europa.eu/legal-notice_en, publisher the European Labour Authority, ELA)
authorises re-use of the content provided ELA is acknowledged as the source, so the board is reported as "EURES (European Labour Authority)"; the notice says nothing
about automated access, and the robots.txt of eures.europa.eu blocks only the Drupal admin paths; read 2026-11-29. The search needs no cookie, token or login.
Route researched from the MIT documentation github.com/rorar/EURES-API-Documentation (register B77) and the MIT readers kalil0321/ats-scrapers eures.py and
strelov1/freehire aggregators/eures.go; none of their code is copied (jf/vendor/ats_scrapers/scrapers/eu_jobs.py is the crawler of the whole portal, a different job).
Rate: 1 request per second per host; every request goes through jf/polite.py (saved 429 cooldown). Few requests: a word search reads at most two pages of 50;
a search by occupation code reads up to CODE_PAGES pages of 50 and stops at the first page with no new advert (EURES-DEPTH, 1 Dec 2026); the portal's own limit
(page times results per page above 10,000 is refused) is never near. Where: the person's towns are asked by their region (locationCodes 'de3'; the portal files each country at its own level: Germany NUTS-1, France NUTS-2,
Ireland NUTS-3, so the codes come from its own getCountryStats), with the country's "not specified" code beside it ('de-NS': adverts that name no region, 1,004 of Ireland's 1,020);
a country whose town the pack does not know is asked by the whole country.
Cache: the run's own (ctx["_eures_cache"], ten minutes): the identical request is not sent twice in one run. Fixtures: tests/recorded/eures/ (invented vacancies in the portal's JSON shape, replayed; the suite never contacts the portal) and tests/test_sources_eures.py."""
import json
import time
import unicodedata

from requests import HTTPError

from ...core import NoNetwork, NotConfigured, Result, errlog, vacancy
from ...polite import http_json, wait_for
from jf.profile import countries
from .._common import _run_queries, role_queries
from ..registry import pack_lines

REPORTED_AS = "EURES (European Labour Authority)"     # the name this board is reported under in the search statistics (ELA acknowledged as the source)
SEARCH_URL = "https://europa.eu/eures/api/jv-searchengine/public/jv-search/search"
STATS_URL = "https://europa.eu/eures/api/jv-searchengine/public/statistics/getCountryStats"
ADVERT_URL = "https://europa.eu/eures/portal/jv-se/jv-details/{id}?lang=en"
PAGE_SIZE = 50          # the portal refuses more than 50 results per page
MAX_PAGES = 2           # polite: a word search reads one or two pages of 50 per role (it matches words anywhere in an advert: deeper pages are noise)
CODE_PAGES = 6          # a search by occupation code reads up to six pages (300 adverts) of the person's region or country, newest first
CACHE_SECONDS = 600
RESOURCE_RETRY_DELAYS = (2, 4)  # seconds, shared across the pages of one query
RELAX_BELOW = 10        # a word search that found fewer than this many is asked once more by its head noun alone
# the one country whose EURES code is not its ISO code (Greece is "el" in the NUTS and EURES codes, "gr" in ISO 3166)
EURES_CODE = {"gr": "el"}
ESCO_OCCUPATION = "http://data.europa.eu/esco/occupation/"      # the start of an ESCO occupation address, kept whole in the advert
ISCO_PREFIX = "http://data.europa.eu/esco/isco/C"               # the start of an ISCO-08 group address; what follows is the code ("2511")
# what the national services write when they hide the employer (privacy), unaccented and lower case; blank is what the card then shows
NO_EMPLOYER = {"", "-", "--", "n/a", "na", "n.a.", "none", "null", "unknown", "not specified", "not stated", "not provided", "not disclosed",
               "non renseigne", "non communique", "non precise", "nicht angegeben", "keine angabe", "no especificado", "no consta",
               "non specificato", "niet opgegeven", "ej angiven"}
WORDS = {"directhire": "direct hire", "fulltime": "full-time", "parttime": "part-time", "selfemployed": "self-employed", "oncall": "on call"}


def iso_code(country):
    """The ISO code of a country as a profile writes it ('Spain', 'Deutschland'): the country packs, else the EU, EEA and Switzerland list; '' if unknown."""
    return countries.code_eea(country)


def covered():
    """The ISO codes of the countries EURES covers: the 'countries' of its line in packs/sources.json (the one list the country gate and the coverage page read)."""
    line = next((x for x in pack_lines() if x.get("key") == "eures"), {})
    return {str(c).lower() for c in line.get("countries") or []}


def eures_code(iso):
    """The code EURES uses for an ISO country code ('de' -> 'de', 'gr' -> 'el'), or '' for a country it does not cover (the United Kingdom)."""
    iso = (iso or "").lower()
    return EURES_CODE.get(iso, iso) if iso in covered() else ""


def _plain(text):
    return "".join(ch for ch in unicodedata.normalize("NFKD", str(text or "")) if not unicodedata.combining(ch)).strip().lower()


def clean_employer(h):
    """The employer's name as the advert gives it (the nested employer object, or the flat employerName some feeds have), blank when it is missing or one of
    the placeholders the national services write instead of a name."""
    e = h.get("employer")
    name = h.get("employerName") or (e.get("name") if isinstance(e, dict) else e)
    name = " ".join(str(name or "").split())
    return "" if _plain(name) in NO_EMPLOYER else name


def _place(h):
    """(place, regions): the countries the advert names, in words ('Germany'), and the NUTS region codes it gives, as data. The codes are not put in
    the place text: 'Germany (DE300)' is no town and no country-only place, so the place check dropped every EURES advert (CV2, 30 Nov 2026), and
    a code is jargon on a card (D-26). A EURES record names no town: jf/profile/geo.py Geo.region_place reads the codes against the person's
    towns (AZ-AUDIT 1.3), and an advert whose codes say nothing about them is 'country only'."""
    out, regions, where = [], [], h.get("locationMap")
    for cc, got in (where.items() if isinstance(where, dict) else ()):
        low = str(cc).lower()
        iso = next((k for k, v in EURES_CODE.items() if v == low), low)
        out.append(countries.name_eea(iso))
        regions += [r for r in (got or []) if isinstance(r, str) and r]
    return "; ".join(dict.fromkeys(n for n in out if n)), list(dict.fromkeys(regions))


def _kind(h):
    """The contract and the working hours in plain words: 'direct hire, full-time'."""
    codes = [h.get("positionOfferingCode")] + list(h.get("positionScheduleCodes") or [])
    words = [WORDS.get(str(c).lower(), str(c).lower()) for c in codes if isinstance(c, str) and c.strip()]
    return ", ".join(dict.fromkeys(words))


def _occupations(h):
    """([ESCO occupation addresses], [ISCO-08 codes]) from jobCategoriesCodes, in the order given, each once."""
    esco, isco = [], []
    for c in h.get("jobCategoriesCodes") or []:
        if not isinstance(c, str):
            continue
        if c.startswith(ESCO_OCCUPATION) and c not in esco:
            esco.append(c)
        elif c.startswith(ISCO_PREFIX) and c[len(ISCO_PREFIX):] not in isco:
            isco.append(c[len(ISCO_PREFIX):])
    return esco, isco


def _translated(h, field):
    """The advert's own title or description, else the English translation, else any translation (an advert that carries only a translation)."""
    if (h.get(field) or "").strip():
        return h[field]
    tr = h.get("translations") if isinstance(h.get("translations"), dict) else {}
    for lang in ["en"] + [k for k in tr if k != "en"]:
        t = tr.get(lang)
        if isinstance(t, dict) and (t.get(field) or "").strip():
            return t[field]
    return ""


def advert(h):
    """One portal record as a Job Finder vacancy, or None when it has no id or no title. The ESCO occupation addresses are kept under `esco_occupations` and the
    ISCO-08 codes under `isco` (both lists, empty when the advert has none)."""
    ident, title = h.get("id"), _translated(h, "title")
    if not ident or not str(title).strip():
        return None
    link = ADVERT_URL.format(id=ident)
    place, regions = _place(h)
    v = vacancy(title, clean_employer(h), place, REPORTED_AS, link, link, h.get("creationDate"), _translated(h, "description"), _kind(h),
                source_id=ident)
    v["esco_occupations"], v["isco"] = _occupations(h)
    v["regions"] = regions                       # NUTS codes: Geo.region_place places the advert by them; never shown
    return v


_WORDS = {}


def title_words():
    """({function words}, {level and modifier words}) of every EU/EEA language, from packs/eures_title_words.json (lower case); empty sets when the pack is missing."""
    if not _WORDS:
        import re
        from pathlib import Path
        try:
            d = json.loads((Path(__file__).resolve().parents[3] / "packs" / "eures_title_words.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            d = {}
        _WORDS["stop"] = {_plain(w) for ws in (d.get("stop") or {}).values() for w in ws}
        _WORDS["level"] = {_plain(w) for w in d.get("level") or []}
    return _WORDS["stop"], _WORDS["level"]


REGION_TAGS = {"emea", "apac", "dach", "latam", "mena", "nordics", "nordic", "benelux", "cee", "eu", "emea&i", "ceemea"}


def _title_parts(role):
    """(words asked, the head word) of a role title, by its structure and not by position (Opus re-review of e53c09e8, measured live 1 Dec 2026): a trailing qualifier
    after a comma or a spaced dash and a region tag ('Operations Manager, EMEA') are left out; where a function word joins the parts ('Director of Sales Operations',
    'Jefe de proyecto', 'Head of Finance') the head is the word before it and it is asked with the first word after it (the last when the part after is long); a level
    word is left out only when it modifies the word after it ('Senior Nurse'), kept when it is the head ('Care Assistant', 'Team Lead', 'Head of Finance');
    without a function word the last two words are asked and the head is the last. A title with nothing left asks the whole title's words."""
    import re
    text = re.sub(r"\([^)]*\)", " ", str(role or ""))
    cut = re.split(r"\s*,\s*|\s+[-–—|]\s+", text, maxsplit=1)
    if len(cut) > 1 and len([w for w in re.split(r"[\s/&+]+", cut[0]) if w.strip(". ")]) >= 2:
        text = cut[0]
    stop, level = title_words()
    raw = [w for w in re.split(r"[\s,;:/&|+\-–]+", text) if w.strip(". ")]
    while len(raw) > 1 and _plain(raw[-1]) in REGION_TAGS:
        raw.pop()
    toks = [w for w in raw if len(w) > 1]
    is_stop = lambda w: _plain(w) in stop
    is_level = lambda w: _plain(w) in level
    fn = next((i for i, w in enumerate(toks) if is_stop(w) and any(not is_stop(x) for x in toks[:i]) and any(not is_stop(x) for x in toks[i + 1:])), None)
    if fn is not None:
        head = [w for w in toks[:fn] if not is_stop(w)][-1]
        after = [w for w in toks[fn + 1:] if not is_stop(w) and not is_level(w)] or [w for w in toks[fn + 1:] if not is_stop(w)]
        return [head, after[0] if len(after) < 3 else after[-1]], head
    words = [w for w in toks if not is_stop(w)]
    kept = [w for i, w in enumerate(words) if not is_level(w) or i == len(words) - 1]
    words = (kept[-2:] if len(kept) > 2 else kept) or [w for w in raw if len(w) > 1] or [str(role or "").strip()]
    return words, words[-1]


def content_words(role):
    """The words of a role title the portal is asked for (see _title_parts)."""
    return _title_parts(role)[0]


def head_word(role):
    """The head noun of a role title, asked alone when the full ask comes back short (see _title_parts)."""
    return _title_parts(role)[1]


def keywords(role, relaxed=False):
    """The keyword entries of a word search: one per content word, each asked of the TITLE only (AZ-1.17, measured live 1 Dec 2026: 'Elettricista' in Italy asked
    of EVERYWHERE read 179 records of which 39 of the first 50 named an electrician, asked of the title 154 and 50 of 50; one entry matches ANY word, two entries
    are ANDed: 'director' + 'operaciones' 4 records, all operations directors). Level words that only modify are not required (Opus review: 'Senior Operations
    Manager' 12 records against 240 for 'Operations Manager'); relaxed asks the head noun alone ('Director', 'Jefe', 'Nurse')."""
    words = [head_word(role)] if relaxed else content_words(role)
    return [{"keyword": w, "specificSearchCode": "TITLE"} for w in words if w]


def body(role, codes, page, uris=(), relaxed=False):
    """The search the portal wants (every field present; list fields empty when not used). keywords are objects, never plain strings (the portal answers 400).
    A search by occupation sends the occupation addresses (`uris`) and no words."""
    return {"resultsPerPage": PAGE_SIZE, "page": page, "sortSearch": "MOST_RECENT",
            "keywords": keywords(role, relaxed) if role else [], "publicationPeriod": "LAST_MONTH",
            "occupationUris": list(uris), "skillUris": [], "requiredExperienceCodes": [], "positionScheduleCodes": [], "sectorCodes": [],
            "educationAndQualificationLevelCodes": [], "positionOfferingCodes": [], "locationCodes": list(codes), "euresFlagCodes": [],
            "otherBenefitsCodes": [], "requiredLanguages": [], "minNumberPost": None, "sessionId": "jobfinder", "requestLanguage": "en",
            "userPreferredLanguage": None}


def ask(body_, cache):
    """The portal's answer to one search, from the run's cache (a dict kept in the search context) when the identical request was answered in the last ten minutes."""
    key, now = json.dumps(body_, sort_keys=True), time.time()
    hit = cache.get(key)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    d = http_json(SEARCH_URL, method="POST", body=body_)
    cache[key] = (now, d)
    return d


def resource_unavailable(error):
    """Recognise the portal's temporary failure without retrying validation errors or rate limits."""
    response = error.response
    if response is None or response.status_code != 400:
        return False
    try:
        payload = response.json()
    except ValueError:
        return False
    return isinstance(payload, dict) and payload.get("errorType") == "RESOURCE_UNAVAILABLE"


def portal_regions(cache):
    """{EURES country code: [the region codes the portal filters that country by]} from its statistics (one GET a run, kept in the run's cache), {} when the
    portal does not answer (the whole country is then asked). The level differs by country: Germany 'de3', France 'frk2', Ireland 'ie061'."""
    key = "stats"
    if key not in cache:
        try:
            d = http_json(STATS_URL)
        except (NoNetwork, RuntimeError, OSError, ValueError) as e:    # the portal did not answer or answered badly: the whole country is asked, as before, and the fault is logged
            errlog.warn("eures.portal_regions", e, "The region filter was left out; the whole country was asked.")
            d = []
        out, totals = {}, {}
        for e in d if isinstance(d, list) else ():
            if isinstance(e, dict) and str(e.get("code") or "").isalpha():
                totals[str(e["code"]).lower()] = e.get("jobs") if isinstance(e.get("jobs"), int) else None
                out[str(e["code"]).lower()] = [str(c["code"]).lower() for c in e.get("children") or [] if isinstance(c, dict) and str(c.get("code") or "").lower() not in ("", "ns")]
        cache[key] = out
        cache["totals"] = {k: v for k, v in totals.items() if v is not None}     # adverts the portal holds per country, for the note (Ireland: about 1,020 a month)
    return cache[key]


def location_codes(ctx):
    """({EURES country code: [locationCodes]}, [missed]) for the person's places, in the order of the places: the region codes the portal files the towns the pack knows under,
    the whole country (its EURES code) for a country with a town it does not know; `missed` names the places in countries EURES does not cover."""
    geo, places = ctx.get("geo"), ctx.get("places") or []
    by_country, missed, order = {}, [], []
    for market, _ in places:
        name = geo.country(market) if geo else ""
        iso = iso_code(name)
        code = eures_code(iso)
        if not code:
            if (iso.upper() or name) not in missed:
                missed.append(iso.upper() or name or market)
            continue
        if code not in by_country:
            by_country[code] = {"regions": [], "whole": False, "markets": []}
            order.append(code)
        if market in by_country[code]["markets"]:
            continue
        by_country[code]["markets"].append(market)
        known = portal_regions(ctx.setdefault("_eures_cache", {})) if geo and geo.nuts3(market) else {}
        got = sorted({max((r for r in known.get(code, []) if n.startswith(r)), key=len, default="") for n in geo.nuts3(market)}) if known else []
        if got and "" not in got:
            by_country[code]["regions"] += [r for r in got if r not in by_country[code]["regions"]]
        else:
            by_country[code]["whole"] = True
    return {code: ([code] if by_country[code]["whole"] or not by_country[code]["regions"] else sorted(by_country[code]["regions"]) + [code + "-NS"]) for code in order}, missed


def eures(c, ctx):
    """EURES, the EU job portal: the person's roles, in the countries of their places that EURES covers. A profile whose places are all elsewhere (the United
    Kingdom, for one) is told so and nothing is asked; a profile with no place yet is asked for the whole portal."""
    places = ctx.get("places") or []
    where_by, missed = location_codes(ctx)
    codes = list(where_by)
    if places and not codes:
        raise NotConfigured(f"{REPORTED_AS} covers only the countries of the EU and the EEA and Switzerland, and none of your places is there")

    # The person's occupations, as whole ISCO unit groups (jf/occupations.eu_groups): asked by code, one search per group, and then no words. The
    # portal's keyword search matches any word anywhere in an advert ('commercial director' in Germany: 452,285 hits against 4,390 adverts coded to
    # that group, measured live 30 Nov 2026), so the 100 newest adverts a word search reads hold about one of the person's occupation; a person
    # with no occupation codes is still asked by words.
    # Each group is asked twice: the person's own occupations first (a big group's 100 newest adverts can be mostly other occupations: a test
    # engineer among 26 kinds of engineer, Opus review of bcbdcf38), then the rest of the group (the same job coded to a neighbour). A role that
    # gave no code is still asked by its words.
    eu = [g for g in ((ctx.get("occupation_codes") or {}).get("eu_groups") or []) if g.get("uris")]
    groups = {}
    for g in eu:
        own = g.get("own") or []
        rest = [u for u in g["uris"] if u not in own]
        if own:
            groups[g["label"]] = own
        if rest:
            groups[f"{g['label']}, more of occupation group {g['isco']}"] = rest
    # the roles no code covers, worked out by job_finder (a source never imports the occupation reader: test_layers); without that list every
    # typed role is asked by words too: one more search, never a lost role
    uncoded = (ctx.get("occupation_codes") or {}).get("eu_uncoded_roles")
    uncoded = list(uncoded) if isinstance(uncoded, (list, tuple)) else list(ctx.get("roles") or [])

    # MATCH-TRUST (ONBOARD-AUDIT-B, 1 Dec 2026): each country is its own search with its own pages. One search for ES and PT is sorted newest first
    # across both, so its 100 newest were all Spanish (measured live: 'operations director' ES+PT 1,424 records, page 1 all Spain; PT alone 201)
    # while the log said 'read for ES, PT'.
    where = []
    recovered_400 = 0

    def fetch(query):
        nonlocal recovered_400
        uris = groups.get(query) or ()
        seen_here = set()
        pages_left = CODE_PAGES if uris else MAX_PAGES
        retry_delays = iter(RESOURCE_RETRY_DELAYS)
        cache = ctx.setdefault("_eures_cache", {})
        for relaxed in ((False,) if uris or len(keywords(query)) < 2 else (False, True)):
            got = 0
            for page in range(1, pages_left + 1):
                request = body("" if uris else query, where, page, uris, relaxed)
                pages_left -= 1
                retrying = False
                while True:
                    try:
                        d = ask(request, cache)
                    except HTTPError as e:
                        # The portal also uses HTTP 400 for temporary resource outages.
                        delay = next(retry_delays, None) if resource_unavailable(e) else None
                        if delay is None:
                            raise
                        wait_for(delay)
                        retrying = True
                    else:
                        recovered_400 += int(retrying)
                        break
                rows = [h for h in (d.get("jvs") or []) if isinstance(h, dict)]
                new = 0
                for h in rows:
                    v = advert(h)
                    if v and h["id"] not in seen_here:
                        seen_here.add(h["id"])
                        new += 1
                        got += 1
                        yield h["id"], v
                if len(rows) < PAGE_SIZE or page * PAGE_SIZE >= int(d.get("numberRecords") or 0) or (page > 1 and not new) or not pages_left:
                    break
            if got >= RELAX_BELOW or pages_left <= 0:
                break
    res, seen, per = Result(), set(), []
    for code in codes or [None]:
        country = next((iso for iso, eures in EURES_CODE.items() if eures == code), code)
        words = uncoded if eu else role_queries(ctx, country=country or "")
        queries = list(groups) + [w for w in words if w not in groups]
        where[:] = where_by.get(code, []) if code else []
        try:
            part = _run_queries(queries, fetch, Result(), "EURES")
        except NoNetwork:
            raise
        except RuntimeError as e:                    # one country whose searches all failed does not throw away the other countries' adverts (Opus review 3)
            if len(codes) <= 1:
                raise
            res.problems.append("%s: %s" % (code.upper(), e))
            per.append("%s failed" % code.upper())
            continue
        res.read += part.read
        res.problems += part.problems
        new = [v for v in part.jobs if v["source_id"] not in seen]
        seen |= {v["source_id"] for v in new}
        res.jobs += new
        if code:
            per.append("%s %d" % (code.upper(), len(part.jobs)))
    if places:
        tot = (ctx.get("_eures_cache") or {}).get("totals") or {}
        per = [f"{p} (of {tot[p.split()[0].lower()]:,} the portal holds for it)" if p.split()[0].lower() in tot and p.split()[-1].isdigit() else p for p in per]    # a thin country says so: 5 of 1,020, not a plain 5
        res.note = "read for " + ", ".join(per) + ("; no cover for " + ", ".join(missed) if missed else "")
    if recovered_400:
        recovery = f"recovered {recovered_400} rejected EURES request(s)"
        res.note = f"{res.note}; {recovery}" if res.note else recovery
    stale = unknown_regions(res.jobs)
    if stale:              # NUTS 2027 from 1 Jan 2027: a code the region pack does not know places the advert by country only; say so, never silently
        res.note = (res.note + "; " if res.note else "") + "%d advert%s with a region code the region list does not know (the list may be out of date)" % (stale, "" if stale == 1 else "s")
    return res


def unknown_regions(jobs):
    """How many adverts carry a NUTS region code (more than the two country letters) that packs/countries/_nuts.json does not hold. An advert counts once."""
    known = countries.nuts()[0]
    return sum(1 for v in jobs if any(len(r) > 2 and r.upper() not in known for r in ((v.get("regions") if isinstance(v, dict) else getattr(v, "regions", None)) or [])))
