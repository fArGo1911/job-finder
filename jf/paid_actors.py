"""S78: one tested paid actor per board (LinkedIn, Indeed, Glassdoor), chosen from packs/apify_actors.json, price shown beside the choice.

Kind: pack reader + input builders + result readers for paid Apify runs. Terms: each actor runs under Apify's terms (S35 warning, shown before the first
run). Rate: none (no call is made here; the run itself is jf/linkedin_search.run). Cache: the pack is read once. Fixtures: tests/test_paid_actors.py (fake clients only).

  pack()                 -> the pack as a dict ({} when it cannot be read: a missing pack never stops a paid run or the page)
  entries(board)         -> the tested actors of one board, in file order; the first is the default
  resolve(cfg, board)    -> {"id", "entry" (None for an id outside the pack), "tested", "label"}; order: config paid_actors[board] >
                            (linkedin only) linkedin_search.actor > the first entry
  choose(current, board, id) -> the new paid_actors dict; ValueError for anything not in the pack (nothing can be pasted)
  reset()                -> {board: first entry id} for every board that has entries
  price_line(entry)      -> "about USD 0.70 per 1,000 jobs" (currency code, never a symbol, never 0 for a missing price)
  build_input(entry, selected, cfg, excluded_employers, title_excludes) -> the actor's input
  read_item(entry, item) -> the saved job dict (the shape jf/linkedin_search.item_to_vacancy reads) or None
  sample_check(entry, run_actor, search, cfg) -> the five-advert test run of a generic entry (SOURCE-PLUGINS-01); the runner is given, it only reports
  An entry with "generic": true has no builder or reader of its own: its input_template and field_map are used (jf/generic_actor.py).
  ROUTES                 -> paid_actors/get, paid_actors/choose, paid_actors/reset (merged into setup_api.ROUTES)

Nothing here starts a run or reads the token: choosing an actor never spends."""
import json
import re
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from jf import generic_actor, paid_rule, paid_service

PACK = Path(__file__).resolve().parent.parent / "packs" / "apify_actors.json"
BOARDS = paid_rule.SITES
INDEED_SOURCE = "Indeed search (Apify)"
GLASSDOOR_SOURCE = "Glassdoor search (Apify)"
LABELS = {"linkedin": "LinkedIn", "indeed": "Indeed", "glassdoor": "Glassdoor"}
INDEED_DATE_WINDOWS = {1, 3, 7, 14}


@lru_cache(maxsize=1)
def pack():
    try:
        d = json.loads(PACK.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def entries(board):
    """An entry marked "enabled": false is never offered, chosen or used as the default (an example, or an Actor added by settings and not yet switched on)."""
    rows = pack().get(board)
    return [e for e in rows if isinstance(e, dict) and e.get("id") and e.get("enabled") is not False] if isinstance(rows, list) else []


def _stored(cfg, board):
    try:
        v = (cfg.get("paid_actors") or {}).get(board)
    except AttributeError:
        return ""
    return v.strip() if isinstance(v, str) and v.strip() else ""


def _legacy(cfg, board):
    if board != "linkedin":
        return ""
    try:
        v = (cfg.get("linkedin_search") or {}).get("actor")
    except AttributeError:
        return ""
    return v.strip() if isinstance(v, str) and v.strip() else ""


def service_entry():
    offered = paid_service.service()
    if not offered:
        return None
    return {"id": offered["id"], "label": offered["name"], "slug": offered.get("slug"), "private_service": True,
            "memory_mbytes": offered.get("memory_mbytes", 256), "price_model": "usage based",
            "build": offered["build"], "exclude_known_linkedin_ids": True,
            "contract_version": offered.get("contract_version", "1.0"), "countries": offered.get("linkedin_countries", "").split(),
            "input_builder": "linkedin_service", "result_reader": "linkedin_service"}


def entry_for_actor(board, aid):
    """Use the start-time Actor's adapter when recovering results later."""
    service = service_entry() if board == "linkedin" else None
    if service and service["id"] == aid:
        return service
    return next((e for e in entries(board) if e["id"] == aid), None)


def resolve(cfg, board):
    rows = entries(board)
    cfg = cfg if isinstance(cfg, dict) else {}
    service = service_entry() if board == "linkedin" and paid_service.mode(cfg) == "service" else None
    if service:
        return {"id": service["id"], "entry": service, "tested": True, "label": service["label"]}
    aid = _stored(cfg, board) or _legacy(cfg, board) or (rows[0]["id"] if rows else "")
    entry = next((e for e in rows if e["id"] == aid), None)
    return {"id": aid, "entry": entry, "tested": entry is not None, "label": (entry or {}).get("label", "")}


def choose(current, board, actor_id):
    """The paid_actors dict after choosing `actor_id` for `board`. Only an id in the pack for that board is accepted: no id or address can be pasted."""
    if not isinstance(actor_id, str) or actor_id not in [e["id"] for e in entries(board)]:
        raise ValueError("that actor is not one of the tested ones for this board")
    return {**(current or {}), board: actor_id}


def reset():
    return {b: entries(b)[0]["id"] for b in BOARDS if entries(b)}


def _usd(v, places):
    return "USD " + (f"{v:.{places}f}")


def price_line(entry):
    per = (entry or {}).get("per_1000_usd")
    if isinstance(per, bool) or not isinstance(per, (int, float)) or per <= 0:
        return "price not known"
    fee = entry.get("start_fee_usd")
    base = f"about {_usd(per, 2)} per 1,000 jobs"
    if isinstance(fee, (int, float)) and not isinstance(fee, bool) and fee > 0:
        return f"{base}, and {_usd(fee, 3)} each time a search starts"
    return base


def per_job(entry):
    """USD per job from the entry, or None when the pack does not say."""
    per = (entry or {}).get("per_1000_usd")
    return per / 1000 if isinstance(per, (int, float)) and not isinstance(per, bool) and per > 0 else None


# ---------------------------------------------------------------------------------------------- input builders

def _iso_code(search, *, eea=False):
    """The search's two-letter country code in lower case ('' when no part of the place names a country)."""
    from jf.profile import countries
    names = [str(search.get("country") or "")] + [p.strip() for p in str(search.get("location") or "").split(",")][::-1]
    return next((c for c in (countries.code_any(n, eea=eea) for n in names if n) if c), "")


def _country_code(search):
    code = _iso_code(search)
    return (pack().get("country_codes") or {}).get(code, code)


def _linkedin_cheap(entry, selected, cfg, excluded_employers, title_excludes):
    from jf import linkedin_search
    return linkedin_search._build_cheap_input(selected, cfg, excluded_employers, title_excludes)


def _linkedin_curious(entry, selected, cfg, excluded_employers, title_excludes):
    from jf import linkedin_search, searches
    c = linkedin_search.settings(cfg)
    return {"urls": [searches.linkedin_url(s["query"], s["location"], c["published_within"]) for s in selected],
            "limitPerSource": c["max_items_per_run"], "scrapeCompany": False}


def service_scope(search):
    return str(search.get("location") or "").strip(), _iso_code(search, eea=True).upper()


def location_issue(entry, search):
    """Return the accepted geographic constraint the selected Actor cannot honour."""
    from jf.profile import countries, places

    parts = str(search.get("location") or "").split(",")
    explicit = countries.code_any(str(search.get("country") or ""))
    suffix = countries.code_any(parts[-1])
    if explicit and suffix and explicit != suffix:
        return "conflicting_country"
    if places.radius_km(search):
        return "unsupported_radius"
    entry = entry or {}
    builder = entry.get("input_builder")
    markets = entry.get("countries") or []
    if builder == "linkedin_service":
        place, country = service_scope(search)
        if not place or not country:
            return "missing_country"
        return "unsupported_country" if markets and country not in markets else ""
    if builder in ("indeed_valig", "glassdoor_valig"):
        country = _country_code(search)
        if not country:
            return "missing_country"
        return "unsupported_country" if country not in markets else ""
    if entry.get("generic") and (markets or "country" in generic_actor.placeholders(entry.get("input_template"))):
        country = _iso_code(search)
        if not country:
            return "missing_country"
        if markets and country not in {str(code).strip().lower() for code in markets}:
            return "unsupported_country"
    return ""


def _linkedin_service(entry, selected, cfg, excluded_employers, title_excludes):
    from jf import linkedin_search
    from jf.matching import learning

    scopes = {service_scope(s) for s in selected}
    if len(scopes) != 1:
        raise ValueError("Job Finder Search needs one place and country per run.")
    (location, country), = scopes
    if not location or not country or (entry["countries"] and country not in entry["countries"]):
        raise ValueError("Job Finder Search needs a place in a supported country. Include the country in your search location.")
    c = linkedin_search.settings(cfg)
    keywords = list(dict.fromkeys(str(s.get("query") or "").strip() for s in selected))
    if not all(keywords):
        raise ValueError("Job Finder Search needs at least one role or keyword per search.")
    limit = min(c["max_items_per_run"], 10_000)
    inp = {"sources": ["linkedin"], "keywords": keywords, "location": location, "countries": [country], "maxResults": limit,
           "maxResultsPerSource": limit, "contractVersion": entry["contract_version"], "proxyConfiguration": {"useApifyProxy": True}}
    days = _days(c["published_within"])
    if days is not None:
        inp["postedWithinDays"] = min(days, 31)
    title_excludes = list(title_excludes or []) + list(learning.load().get("manual_excludes", []))
    if title_excludes:
        inp["excludeTitleWords"] = sorted(set(title_excludes))
    if excluded_employers:
        inp["excludeCompanies"] = sorted(set(excluded_employers))
    return inp


def _indeed_valig(entry, selected, cfg, excluded_employers, title_excludes):
    from jf import linkedin_search
    from jf.profile import countries
    if len(selected) != 1:
        raise ValueError("this actor takes one search per run")
    s = selected[0]
    country = _country_code(s)
    if country not in (entry.get("countries") or []):
        raise ValueError("Indeed is not searched for this country, so nothing was sent")
    c = linkedin_search.settings(cfg, "indeed")
    parts = [part.strip() for part in str(s.get("location") or "").split(",") if part.strip()]
    iso = _iso_code(s)
    if parts and countries.code_any(parts[-1]) == iso:
        parts.pop()
    request = {"country": country, "title": s["query"], "limit": c["max_items_per_run"]}
    if parts:
        request["location"] = ", ".join(parts)
    if (days := _days(c["published_within"])) in INDEED_DATE_WINDOWS:
        request["datePosted"] = str(days)
    return request


def _glassdoor_valig(entry, selected, cfg, excluded_employers, title_excludes):
    """Keep the entire place label because the Actor takes no separate country field."""
    from jf import linkedin_search
    if len(selected) != 1:
        raise ValueError("this actor takes one search per run")
    s = selected[0]
    country = _country_code(s)
    if country not in (entry.get("countries") or []):
        raise ValueError("Glassdoor is not searched for this country, so nothing was sent")
    c = linkedin_search.settings(cfg, "glassdoor")
    request = {"keywords": s["query"], "location": str(s.get("location") or "").strip(), "limit": c["max_items_per_run"]}
    if days := _days(c["published_within"]):
        request["daysOld"] = days
    return request


BUILDERS = {"linkedin_cheap_scraper": _linkedin_cheap, "linkedin_curious_coder": _linkedin_curious, "linkedin_service": _linkedin_service, "indeed_valig": _indeed_valig,
            "glassdoor_valig": _glassdoor_valig}


def _days(published):
    """LinkedIn's time filter ("r604800", seconds) as whole days, or None when there is no filter."""
    m = re.fullmatch(r"r(\d+)", str(published or ""))
    return max(1, int(m.group(1)) // 86400) if m else None


def _generic(entry, selected, cfg, max_items=None):
    """SOURCE-PLUGINS-01: the input of an Actor added by settings, from its input template (jf/generic_actor.py). One search per run (the template has one
    {query}); the country is the ISO code in capitals (docs/CONNECTOR-STANDARD.md) unless the entry maps it; nothing is sent for a country that is not known
    when the template needs one, or that is outside the entry's own countries list."""
    from jf import linkedin_search
    bad = generic_actor.entry_problems(entry)
    if bad:
        raise ValueError("this actor's settings cannot be used (" + ", ".join(bad) + "), so nothing was sent")
    if len(selected) != 1:
        raise ValueError("this actor takes one search per run")
    s = selected[0]
    iso = _iso_code(s)
    if "country" in generic_actor.placeholders(entry["input_template"]) and not iso:
        raise ValueError("the country of this search is not known, so nothing was sent")
    markets = [str(c).strip().lower() for c in entry.get("countries") or []]
    if markets and iso not in markets:
        raise ValueError("this actor is not used for this country, so nothing was sent")
    code = iso.upper()
    c = linkedin_search.settings(cfg)
    values = {"query": s["query"], "location": str(s.get("location") or "").strip(), "country": (entry.get("country_codes") or {}).get(code, code),
              "max_items": c["max_items_per_run"] if max_items is None else max_items, "posted_within_days": _days(c["published_within"])}
    return generic_actor.fill(entry["input_template"], values)


def build_input(entry, selected, cfg, excluded_employers=(), title_excludes=(), *, known_linkedin_ids=None):
    if any(location_issue(entry, s) in {"unsupported_radius", "conflicting_country"} for s in selected):
        raise ValueError("This search service cannot use the selected geographic constraints.")
    if entry.get("generic"):
        if entry.get("enabled") is False:
            raise ValueError("this actor is switched off, so nothing was sent")
        run_input = _generic(entry, selected, cfg)
        if known_linkedin_ids and entry.get("exclude_known_linkedin_ids") is True:
            run_input["excludeLinkedInIds"] = known_linkedin_ids
        return run_input
    run_input = BUILDERS[entry["input_builder"]](entry, selected, cfg, excluded_employers, title_excludes)
    if known_linkedin_ids and entry.get("exclude_known_linkedin_ids") is True:
        run_input["excludeLinkedInIds"] = known_linkedin_ids
    return run_input


def sample_check(entry, run_actor, search, cfg=None):
    """The connector standard's test run for an Actor added by settings: run_actor(actor_id, run_input) -> items is given by the caller (a test passes a
    fake; nothing here starts a real run), the input asks for 5 adverts, and the verdict says ok or what is wrong (jf/generic_actor.judge). It only
    reports: the entry and the settings are not changed and nothing is switched on. An entry that is still off can be checked."""
    def no(kind, **more):
        return {"ok": False, "checked": 0, "problems": [dict(kind=kind, **more)], "adverts": []}
    bad = generic_actor.entry_problems(entry)
    if bad:
        return no("settings", codes=bad)
    try:
        run_input = _generic(entry, [search], cfg if isinstance(cfg, dict) else {}, max_items=generic_actor.SAMPLE_SIZE)
    except ValueError as e:
        return no("not_sent", reason=str(e))
    try:
        items = run_actor(entry["id"], run_input)
    except Exception as e:          # whatever the runner raises (Apify refused, no credit, no network) is the verdict, never a traceback
        return no("run_failed", reason=str(e))
    return generic_actor.judge(entry, items)


# ---------------------------------------------------------------------------------------------- result readers

def _read_cheap(item):
    from jf import linkedin_search
    return linkedin_search.clean_item(item)


def _put(d, k, v):
    if v not in (None, ""):
        d[k] = v


def _read_curious(item):
    """curious_coder's fields onto the names the saved results use. The poster's name and photo are never kept."""
    d = {}
    for dst, src in (("jobId", "id"), ("jobTitle", "title"), ("location", "location"), ("publishedAt", "postedAt"), ("searchString", "inputUrl"),
                     ("companyName", "companyName"), ("jobDescription", "descriptionText"), ("applyUrl", "applyUrl"), ("contractType", "employmentType"),
                     ("experienceLevel", "seniorityLevel"), ("sector", "industries"), ("applicationsCount", "applicantsCount")):
        _put(d, dst, item.get(src))
    return {k: (str(v) if k == "jobId" else v) for k, v in d.items()} if d.get("jobId") else None


def _read_linkedin_service(item):
    from jf.linkedin_search import _linkedin_listing_id

    if item.get("source") != "linkedin":
        return None
    jid = _linkedin_listing_id(item) or _linkedin_listing_id({"jobId": item.get("sourceId") or item.get("identifier")})
    description = item.get("descriptionText") or item.get("description")
    if not jid or not isinstance(description, str) or not description.strip():
        return None
    d = {"jobId": jid, "jobDescription": description}
    for key, value in (("jobTitle", item.get("title")), ("companyName", item.get("company") or item.get("hiringOrganization")),
                       ("location", item.get("location") or item.get("jobLocation")), ("publishedAt", item.get("postedAt") or item.get("datePosted")),
                       ("searchString", item.get("searchString")), ("applyUrl", item.get("applyUrl")),
                       ("contractType", item.get("jobType") or item.get("employmentType")), ("experienceLevel", item.get("seniority")),
                       ("sector", item.get("industry"))):
        if isinstance(value, str):
            _put(d, key, value)
    return d


def _read_indeed(item):
    if not item.get("key") or item.get("expired") is True:
        return None
    loc = item.get("location") if isinstance(item.get("location"), dict) else {}
    where = ", ".join(x for x in (loc.get("city"), loc.get("countryName")) if x)
    emp = item.get("employer") if isinstance(item.get("employer"), dict) else {}
    desc = item.get("description") if isinstance(item.get("description"), dict) else {}
    types = item.get("jobTypes") if isinstance(item.get("jobTypes"), dict) else {}
    d = {"_source": "indeed"}
    for k, v in (("jobId", str(item["key"])), ("jobTitle", item.get("title")), ("companyName", emp.get("name")), ("location", where),
                 ("publishedAt", item.get("datePublished")), ("jobDescription", desc.get("text") or desc.get("html")), ("applyUrl", item.get("jobUrl")),
                 ("listingUrl", item.get("url")), ("contractType", ", ".join(str(x) for x in types.values()))):
        _put(d, k, v)
    return d


def _today():
    return date.today()


def _read_glassdoor(item, observed_on=None):
    """The Glassdoor actor's fields onto the saved names. It gives an age in days, not a date (date = today - age), a Glassdoor address (no employer apply
    address, so none is made up) and an HTML description. Its pay is not kept: the saved job has no pay field."""
    if item.get("id") in (None, ""):
        return None
    emp = item.get("employer") if isinstance(item.get("employer"), dict) else {}
    loc = item.get("location") if isinstance(item.get("location"), dict) else {}
    age = item.get("ageInDays")
    d = {"_source": "glassdoor"}
    for k, v in (("jobId", str(item["id"])), ("jobTitle", item.get("title")), ("companyName", emp.get("name")), ("location", loc.get("name")),
                 ("publishedAt", ((observed_on or _today()) - timedelta(days=age)).isoformat() if type(age) is int and 0 <= age < 3660 else None),
                 ("jobDescription", item.get("description")), ("listingUrl", item.get("seoUrl") or item.get("url"))):
        _put(d, k, v)
    return d


READERS = {"linkedin_cheap_scraper": _read_cheap, "linkedin_curious_coder": _read_curious, "linkedin_service": _read_linkedin_service,
           "indeed_valig": _read_indeed, "glassdoor_valig": _read_glassdoor}


def remote_flag(item):
    """The provider's remote fact, if present in its native or standard field."""
    if str(item.get("jobLocationType") or "").strip().upper() == "TELECOMMUTE":
        return True
    remote = item.get("remote")
    return remote if isinstance(remote, bool) else None


def read_item(entry, item, *, observed_on=None):
    if not isinstance(item, dict):
        return None
    if entry.get("generic"):
        d = generic_actor.read(entry, item)
    else:
        reader = READERS[entry["result_reader"]]
        d = reader(item, observed_on=observed_on) if reader is _read_glassdoor else reader(item)
    if not d or not d.get("jobId"):
        return None
    flag = remote_flag(item)
    if flag is not None:
        d["remote"] = flag
    return d


# ---------------------------------------------------------------------------------------------- the page's routes

def _ctl(svc):
    return svc.control()


LABEL_ROWS = {"LinkedIn jobs, closer to your words": "live.apify_curious"}      # S14-24: a tool's label that is a sentence in the pack, said in the profile's language


def _label(e):
    from jf import live_words
    name = e.get("label", e["id"])
    return live_words.paid("curious") if name in LABEL_ROWS else name


def _board(board, cfg):
    rows, r = entries(board), resolve(cfg, board)
    own = cfg.get("paid_service") or {}
    service = service_entry() if board == "linkedin" and isinstance(own, dict) and own.get("state") == "ready" else None
    if service:
        rows = [service] + rows
    b = {"board": board, "label": LABELS[board], "options": [{"id": e["id"], "label": _label(e), "price": price_line(e),
                                                              "details": {"price_model": e.get("price_model"), "plan": e.get("plan"),
                                                                          "last_checked": e.get("last_checked"), "actor": e.get("slug") or e["id"]}} for e in rows],
         "selected": r["id"], "earlier": bool(r["id"]) and not r["tested"], "unavailable": not rows}
    b["price"] = price_line(r["entry"]) if r["entry"] else ""
    return b


def _get(b, svc):
    cfg = _ctl(svc)._cfg()
    from jf import live_words as dw          # S14-16: the words are catalogue rows, said in the profile's language
    return {"ok": True, "title": dw.paid("title"), "reset": dw.paid("reset"), "earlier": dw.paid("earlier"),
            "unavailable": dw.paid("unavailable"), "checked_note": dw.paid("checked_note") if pack().get("checked_note") else "",
            "list_error": "" if pack() else dw.paid("list_error"), "note": dw.paid("note"),
            "boards": [_board(x, cfg) for x in BOARDS]}


def _choose(b, svc):
    ctl = _ctl(svc)
    cfg = ctl._cfg()
    board = b.get("board")
    if board not in BOARDS:
        return {"ok": False, "code": "bad_choice", "message": "That site is not one Job Finder can search for you."}
    try:
        cfg["paid_actors"] = choose(cfg.get("paid_actors"), board, b.get("id"))
    except ValueError:
        return {"ok": False, "code": "bad_choice", "message": "That tool is not one Job Finder has tested, so it cannot be chosen."}
    ctl._save_cfg(cfg)
    r = _get({}, svc)
    r["undo"] = f"Paid search for {LABELS[board]} is now {resolve(cfg, board)['label']}"
    return r


def _reset(b, svc):
    ctl = _ctl(svc)
    cfg = ctl._cfg()
    cfg["paid_actors"] = reset()
    own = cfg.get("paid_service")
    if isinstance(own, dict):
        own.pop("use", None)
        own.pop("explicit_tools", None)
    ctl._save_cfg(cfg)
    r = _get({}, svc)
    r["undo"] = "Paid searches use Job Finder's choice"
    return r


ROUTES = {"paid_actors/get": _get, "paid_actors/choose": _choose, "paid_actors/reset": _reset}
