"""Named searches (ON-05, with ON-09): several independent searches, each with its own roles, level, direction, places, work pattern,
exclusions, words and provider queries, so a change of direction in one never touches another.

Kept in named_searches.json in the profile folder. When that file does not exist there is exactly one search, 'main', and its criteria are the
ones config.json holds today: nothing is migrated or written until the person makes a second search or renames the first, and config.json and
searches.json are never rewritten here. The 'main' search keeps living in config.json (the existing editors stay its one source of truth); every
other search holds all of its own criteria in this file.

The facts about the PERSON (CV, confirmed experience, languages, home places with their commute, employers never wanted, AI and source
settings) stay one shared profile. effective_config(cfg, search) is the config.json a run, a scorer or a preview sees for one search: the
profile with that search's criteria laid over the keys listed in PER_SEARCH_KEYS. For 'main' it is config.json itself.

Ids are stable and never given out twice (retired ids are kept), because later rows key their data by them: decisions learnt per search
(LEARN-01), a correction applied to one search (AI-01, 'rules'), counts per search (SEARCH-HEALTH-01), the move a search is for (INTENT-01).
Published practice followed: LinkedIn and Indeed job alerts (one list; each alert has its own filters and is edited or paused on its own),
jobspy-js config profiles (named searches in one JSON file). Design note ON05-design-note.md, 30 Nov 2026."""
import copy
import hashlib
import json
import re
from datetime import datetime

from jf import intent
from jf.core import paths
from jf.profile.geo import remote_area, remote_enabled

VERSION = 1
MAIN_ID = "main"
DEFAULT_NAME = "My search"
MAX_SEARCHES = 10            # each search multiplies the calls to every source on a home PC (LinkedIn allows 20 alerts)
NAME_MAX = 60
DIRECTIONS = ("", "stay", "sideways", "change", "starting")
MOVES = (None, "same", "step_up", "sideways", "widen", "new")

# The providers whose config section holds 'extra_queries' (searched beside the roles). A search keeps its own copy, verbatim (ON-09:
# provider-specific queries have their own meaning and are never discarded or rebuilt from the roles).
QUERY_PROVIDERS = ("jobtech", "joblinks", "workable_search", "smartrecruiters_search")

# Every top-level config.json key the run, the scorer or a source reads is one of these two kinds (tests/test_named_searches.py checks that a
# key read anywhere in jf/ is classified, so a new key cannot silently be shared by every search or silently ignored by one).
PER_SEARCH_KEYS = ("target_roles", "role_also", "looking", "locations", "areas", "remote_in_country", "occupations", "occupations_for", "matching",
                   *QUERY_PROVIDERS)
# Profile-wide on purpose. adzuna 'where' and jobtech 'region_concept_ids' name places but stay shared: the area filter of each search keeps
# only its own places, so the cost is extra calls, not wrong results (Opus review of slice 1, finding 10).
PROFILE_KEYS = ("schema", "profile", "profile_summary", "profile_name", "ui_language", "cv_file", "cv_purposes", "cv_trash_purposes", "mail",
                "mail_tracking", "ollama", "ai", "openai", "bias", "browser", "activities", "reports", "reports_made", "reports_migrated",
                "linkedin", "linkedin_search", "paid", "paid_actors", "paid_service", "features", "sources", "official_feeds", "rss_feeds", "eures",
                "adzuna", "reed", "jooble", "arbeitnow", "recruiters", "company_sites", "career_sites", "plugins", "outreach", "letters",
                "scores", "stats", "dashboard", "schedule", "max_advert_age_days", "contacts_path", "_about", "_about_areas")

# The criteria a search stores. APPLIED reach the run and the scorer today through effective_config; the others are kept for the rows that
# will apply them (FILTERS-01, AI-01, INTENT-01, LinkedIn per search) and a screen must not present them as working until then.
CRITERIA = ("direction", "move", "roles", "level", "sectors", "sectors_must", "places", "work_pattern", "exclusions", "words",
            "provider_queries", "occupations", "occupations_for", "rules")
APPLIED = ("direction", "move", "roles", "level", "sectors", "sectors_must", "places", "exclusions.titles", "provider_queries (not linkedin)",
           "occupations", "occupations_for")


def named_file():
    """named_searches.json in the profile, looked up at call time; a test may set named_searches.NAMED_FILE."""
    return globals().get("NAMED_FILE") or paths.P("named_searches.json")


class Unreadable(Exception):
    """named_searches.json exists but cannot be read: it is never overwritten, so no saved search is lost by a save."""


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _words(values, limit=200):
    """A clean list of strings: stripped, no empties, each once (case-insensitive, first spelling kept)."""
    out, seen = [], set()
    for v in values if isinstance(values, (list, tuple)) else []:
        s = " ".join(str(v).split()) if isinstance(v, (str, int, float)) else ""
        if s and s.casefold() not in seen:
            seen.add(s.casefold())
            out.append(s)
    return out[:limit]


def _main_entry(name=DEFAULT_NAME, enabled=True, extra=None):
    """The main search: its criteria live in config.json; any other field (written by a later row: health, learning) is kept."""
    out = {k: v for k, v in (extra or {}).items() if k not in CRITERIA}
    out.update({"id": MAIN_ID, "name": name, "enabled": enabled, "from_config": True})
    return out


def default_data():
    return {"version": VERSION, "searches": [_main_entry()], "retired_ids": []}


def load():
    """The named searches. No file: the one 'main' search. A damaged file raises Unreadable (the caller says so; nothing overwrites it)."""
    f = named_file()
    try:
        raw = json.loads(f.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return default_data()
    except (ValueError, OSError) as e:
        raise Unreadable(f"{f.name} could not be read: {e}") from e
    if not isinstance(raw, dict) or not isinstance(raw.get("searches"), list):
        raise Unreadable(f"{f.name} has no list of searches")
    if isinstance(raw.get("version"), int) and raw["version"] > VERSION:
        raise Unreadable(f"{f.name} was written by a newer Job Finder (version {raw['version']})")
    return normalise(raw)


UNREADABLE_NOTE = "Your searches file (named_searches.json) could not be read, so only your first search ran. It was not changed."


def load_or_default():
    """For a run or a screen that must go on: a damaged or newer file gives the 'main' search only (config.json as today), never a crash or
    an empty run; the answer then carries '_note', a sentence the run shows (Seat 37, 30 Nov 2026), and the error log has the cause."""
    try:
        return load()
    except Unreadable as e:
        from jf.core import errlog
        errlog.warn("reading named_searches.json", e, "Only your main search is used until the file is repaired.")
        return dict(default_data(), _note=UNREADABLE_NOTE)


def list_searches():
    """THE reader of the named searches for every caller that only reads (the run, a screen): the main search first, then the added ones, in
    order. (searches, note): note is '' or the sentence to show when the file could not be read. Writers use load() and save(), which refuse
    a damaged file. tests/test_named_searches.py checks that no other module opens the file itself."""
    data = load_or_default()
    return data["searches"], data.get("_note", "")


def normalise(data):
    """One well-formed structure: 'main' exactly once and first, every other search cleaned, ids unique. Nothing is dropped: unknown top-level
    fields stay, a search with no id or a repeated id gets a new id (its criteria are kept), a second 'main' becomes an added search."""
    out = {k: v for k, v in data.items() if k not in ("version", "searches", "retired_ids", "_refused")}
    out.update({"version": VERSION, "searches": [], "retired_ids": _words(data.get("retired_ids"), 10_000)})
    main, seen = None, {MAIN_ID}
    for s in data.get("searches") or []:
        if not isinstance(s, dict):
            continue
        sid = str(s.get("id") or "")
        if sid == MAIN_ID and main is None:
            main = _main_entry(_name(s.get("name")) or DEFAULT_NAME, s.get("enabled") is not False, s)
            continue
        if not sid or sid in seen:
            sid = _new_id({"searches": [{"id": x} for x in seen], "retired_ids": out["retired_ids"]}, _name(s.get("name")) or "search")
        seen.add(sid)
        out["searches"].append(clean_search(dict(s, id=sid)))
    out["searches"].insert(0, main or _main_entry())
    return out


def _name(v):
    return " ".join(str(v or "").split())[:NAME_MAX]


def clean_search(s):
    """An added search as stored: every criterion present, with its type (unknown keys are kept, so a later row's field is not lost)."""
    places = s.get("places") if isinstance(s.get("places"), dict) else {}
    excl = s.get("exclusions") if isinstance(s.get("exclusions"), dict) else {}
    words = s.get("words") if isinstance(s.get("words"), dict) else {}
    pq = s.get("provider_queries") if isinstance(s.get("provider_queries"), dict) else {}
    out = dict(s)
    out.pop("from_config", None)                 # only 'main' lives in config.json; an added search never becomes a second main
    out.update({
        "id": str(s["id"]), "name": _name(s.get("name")) or "Search", "enabled": s.get("enabled") is not False,
        "direction": s.get("direction") if s.get("direction") in DIRECTIONS else "",
        "move": s.get("move") if s.get("move") in MOVES else None,
        "roles": _words(s.get("roles")),
        "level": str(s.get("level") or ""),
        "sectors": _words(s.get("sectors")), "sectors_must": bool(s.get("sectors_must")),
        "places": {"cities": _words(places.get("cities")), "remote_in_country": places.get("remote_in_country") is True},
        "work_pattern": s.get("work_pattern") if s.get("work_pattern") in (None, "onsite", "hybrid", "remote") else None,
        "exclusions": {"titles": _words(excl.get("titles")), "employers": _words(excl.get("employers"))},
        "words": {k: _words(words.get(k)) for k in ("must", "nice", "avoid")},
        # verbatim (ON-09): spelling, case and repeats of a provider's own query are its meaning and are not cleaned
        "provider_queries": {k: [q for q in v if (isinstance(q, dict) if k == "linkedin" else isinstance(q, str))]
                             for k, v in pq.items() if isinstance(v, list)},
        "occupations": _words(s["occupations"]) if isinstance(s.get("occupations"), list) else None,
        "occupations_for": _words(s.get("occupations_for")),
        "rules": [r for r in s.get("rules") or [] if isinstance(r, dict)],
    })
    return out


def save(data):
    """Write named_searches.json atomically. Refuses over a file that cannot be read (Unreadable), so a damaged file is never replaced blind."""
    f = named_file()
    if f.exists():
        load()                                   # raises Unreadable: the person's searches in a damaged file are not overwritten
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(normalise(data), indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)


def get(data, sid):
    return next((s for s in data["searches"] if s["id"] == sid), None)


def active_id(data):
    sid = data.get("active_id")
    return sid if get(data, sid) is not None else MAIN_ID


def enabled(data):
    return [s for s in data["searches"] if s.get("enabled")]


def criteria(cfg, search):
    """A search's criteria in the stored shape. For 'main' they are read from config.json (the profile's places are all its places)."""
    if not search.get("from_config"):
        return copy.deepcopy({k: search[k] for k in CRITERIA})
    lk = cfg.get("looking") if isinstance(cfg.get("looking"), dict) else {}
    m = cfg.get("matching") if isinstance(cfg.get("matching"), dict) else {}
    pq = {k: list((cfg.get(k) or {}).get("extra_queries") or []) for k in QUERY_PROVIDERS if isinstance(cfg.get(k), dict)}
    return copy.deepcopy({
        "direction": lk.get("direction") if lk.get("direction") in DIRECTIONS else "", "move": lk.get("move") if lk.get("move") in MOVES else None,
        "roles": _words(cfg.get("target_roles")), "level": str(lk.get("level") or ""),
        "sectors": _words(lk.get("sectors")), "sectors_must": bool(lk.get("sectors_must")),
        "places": {"cities": list((cfg.get("locations") or {}).keys()), "remote_in_country": remote_of(cfg)},
        "work_pattern": None,
        "exclusions": {"titles": _words(m.get("excluded_titles")), "employers": []},
        "words": {"must": [], "nice": [], "avoid": []},
        "provider_queries": pq,
        "occupations": list(cfg["occupations"]) if isinstance(cfg.get("occupations"), list) else None,
        "occupations_for": _words(cfg.get("occupations_for")),
        "rules": []})


def remote_of(cfg):
    """Whether the profile searches remote work in its country: the saved choice, else (older profiles never saved it) whether a remote area is
    in scope, which is what the run reads (Opus review of slice 1, finding 1: a copy of an older profile lost its remote adverts)."""
    return remote_enabled(cfg)


def unknown_places(cfg, search):
    """The places a search names that the profile no longer has (renamed or removed): the screen says so; they search nothing."""
    locs = cfg.get("locations") or {}
    return [c for c in criteria(cfg, search)["places"]["cities"] if c not in locs]


def effective_config(cfg, search):
    """The config.json one search runs and is scored with. 'main': config.json itself (a copy). Any other search: the shared profile with its
    roles, direction, level, places, remote work, title exclusions, occupations and provider queries laid over the keys the run reads."""
    out = copy.deepcopy(cfg)
    if search.get("from_config"):
        return out
    c = criteria(cfg, search)
    out["target_roles"] = list(c["roles"])
    lk = dict(out.get("looking") or {})
    lk.update({"direction": c["direction"], "roles": list(c["roles"]), "level": c["level"], "sectors": list(c["sectors"]),
               "sectors_must": c["sectors_must"]})
    lk.pop("move", None)                        # INTENT-01: this search's move, never the main search's
    if c["move"]:
        lk["move"] = c["move"]
        lk["direction"] = intent.direction(lk)  # the scorer's direction the move implies (a starter stays 'starting')
    lk.pop("seniority", None)                   # a label of the main search's level; never carried to another search
    lk["deal_breakers"] = list(c["exclusions"]["titles"])      # this search's leave-out words, not the main search's
    out["looking"] = lk
    locs = cfg.get("locations") or {}
    cities = set(c["places"]["cities"])
    out["locations"] = {k: v for k, v in locs.items() if k in cities}
    remote = c["places"]["remote_in_country"]
    countries = {str((locs.get(k) or {}).get("country") or "").casefold() for k in cities} - {""}
    areas = []
    for a in copy.deepcopy(cfg.get("areas") or []):
        if remote_area(a):
            # remote work in the country of one of this search's places, whichever city the area was filed under (Opus review, finding 2)
            home = str((locs.get(a.get("market")) or {}).get("country") or "").casefold()
            a["in_scope"] = bool(remote and (a.get("market") in cities or (home and home in countries)))
        elif a.get("market") not in cities:
            a["in_scope"] = False               # a place this search does not cover: its adverts are out of this search's area
        areas.append(a)
    out["areas"] = areas
    out["remote_in_country"] = remote
    m = dict(out.get("matching") or {})
    m["excluded_titles"] = list(c["exclusions"]["titles"])
    if {r.casefold() for r in c["roles"]} != {str(r).casefold() for r in cfg.get("target_roles") or []}:      # the same roles in another order are the same search
        # The older leadership scorer (matching.executive_titles / senior_titles, jf/matching LEADERSHIP_SWITCH_KEYS) judges titles by
        # commercial-leadership level words, not by the roles: a search with roles of its own (a CFO search in a sales leader's profile) is
        # judged by its roles, with the own-roles scorer every newer profile uses. An unedited copy keeps the main search's scorer.
        for k in ("executive_titles", "senior_titles"):
            m.pop(k, None)
    out["matching"] = m
    for k in QUERY_PROVIDERS:
        if isinstance(out.get(k), dict) or k in c["provider_queries"]:
            sec = dict(out.get(k) or {})
            sec["extra_queries"] = list(c["provider_queries"].get(k) or [])
            out[k] = sec
    if c["occupations"] is None:
        out.pop("occupations", None)
        out.pop("occupations_for", None)
    else:
        out["occupations"], out["occupations_for"] = list(c["occupations"]), list(c["occupations_for"])
    return out


class InvalidAdjustment(ValueError):
    """The selected search or the one-time criterion is invalid."""


def run_adjustment(cfg, search, change):
    """Validate one criterion without editing the saved search or its profile."""
    if not isinstance(change, dict) or set(change) != {"field", "value"}:
        raise InvalidAdjustment("invalid")
    field, value = change["field"], change["value"]
    c = criteria(cfg, search)
    if field == "remote":
        if type(value) is not bool:
            raise InvalidAdjustment("invalid")
        prior = c["places"]["remote_in_country"]
    elif field in ("roles", "cities", "exclude"):
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value) or sum(map(len, value)) > 1200:
            raise InvalidAdjustment("invalid")
        value = _words(value)
        if field == "roles" and not value:
            raise InvalidAdjustment("roles_missing")
        if field == "cities" and not value:
            raise InvalidAdjustment("places_missing")
        if field == "cities" and any(city not in (cfg.get("locations") or {}) for city in value):
            raise InvalidAdjustment("unknown_place")
        prior = {"roles": c["roles"], "cities": c["places"]["cities"], "exclude": c["exclusions"]["titles"]}[field]
        if {item.casefold() for item in prior} == {item.casefold() for item in value}:
            raise InvalidAdjustment("unchanged")
    else:
        raise InvalidAdjustment("invalid")
    if prior == value:
        raise InvalidAdjustment("unchanged")
    return {"field": field, "value": value}


def adjusted_config(cfg, search, change):
    """Apply a validated one-time criterion and retain the saved search's other settings."""
    field, value = change["field"], change["value"]
    c = criteria(cfg, search)
    if field == "roles":
        c.update(roles=value, occupations=None, occupations_for=[])
    elif field == "cities":
        c["places"]["cities"] = value
    elif field == "remote":
        c["places"]["remote_in_country"] = value
    else:
        c["exclusions"]["titles"] = value
    revised = effective_config(cfg, c)
    if field == "roles":
        for key in ("executive_titles", "senior_titles"):
            revised["matching"].pop(key, None)
    if not search.get("from_config"):
        return revised

    # Main owns additional legacy preferences. Take only the keys this change controls.
    out = copy.deepcopy(cfg)
    if field == "roles":
        out["target_roles"] = value
        if isinstance(out.get("looking"), dict):
            out["looking"]["roles"] = value
        if isinstance(out.get("matching"), dict):
            for key in ("executive_titles", "senior_titles"):
                out["matching"].pop(key, None)
        out.pop("occupations", None)
        out.pop("occupations_for", None)
    elif field == "exclude":
        out["matching"] = dict(out.get("matching") or {}, excluded_titles=value)
        if isinstance(out.get("looking"), dict):
            out["looking"]["deal_breakers"] = value
    else:
        if field == "cities":
            out["locations"] = revised["locations"]
            out["areas"] = revised["areas"]
        else:
            for old, new in zip(out.get("areas") or [], revised["areas"]):
                if remote_area(old):
                    old["in_scope"] = new["in_scope"]
        out["remote_in_country"] = revised["remote_in_country"]
    return out


def _new_id(data, name):
    taken = {s["id"] for s in data["searches"]} | set(data.get("retired_ids") or [])
    n = 0
    while True:
        sid = "s-" + hashlib.sha1(f"{name}|{_now()}|{n}".encode("utf-8")).hexdigest()[:6]
        if sid not in taken and sid != MAIN_ID:
            return sid
        n += 1


def create_from(data, cfg, source_id, name, linkedin_custom=None):
    """A new search, a copy of an existing one (its criteria and its provider queries, verbatim), under a new name. 'linkedin_custom': the
    custom LinkedIn searches of the source (from searches.json for 'main'); they are kept, never regenerated away (ON-09).
    Returns (data, new search) or (data, None) with a reason in data['_refused']."""
    data = normalise(data)
    nm = _name(name)
    src = get(data, source_id)
    if src is None:
        return dict(data, _refused="no_such_search"), None
    if not nm:
        return dict(data, _refused="name_missing"), None
    if any(s["name"].casefold() == nm.casefold() for s in data["searches"]):
        return dict(data, _refused="name_taken"), None
    if len(data["searches"]) >= MAX_SEARCHES:
        return dict(data, _refused="too_many"), None
    c = criteria(cfg, src)
    if linkedin_custom:
        c["provider_queries"]["linkedin"] = [dict(q) for q in linkedin_custom if isinstance(q, dict)]
    new = clean_search({"id": _new_id(data, nm), "name": nm, "enabled": True, "created": _now(), **c})
    data["searches"].append(new)
    return data, new


def update(data, sid, fields, cfg=None):
    """Change the criteria of an added search. 'main' is changed through the existing config.json editors (refused here: 'main_in_config').
    With cfg, a place the profile does not have is refused ('unknown_place')."""
    data = normalise(data)
    s = get(data, sid)
    if s is None:
        return dict(data, _refused="no_such_search"), None
    if s.get("from_config"):
        return dict(data, _refused="main_in_config"), None
    merged = clean_search({**s, **{k: v for k, v in (fields or {}).items() if k in CRITERIA}})
    if cfg is not None and unknown_places(cfg, merged) != unknown_places(cfg, s) and unknown_places(cfg, merged):
        return dict(data, _refused="unknown_place"), None
    data["searches"][data["searches"].index(s)] = merged
    return data, merged


def rename(data, sid, name):
    data = normalise(data)
    s, nm = get(data, sid), _name(name)
    if s is None:
        return dict(data, _refused="no_such_search"), None
    if not nm:
        return dict(data, _refused="name_missing"), None
    if any(o is not s and o["name"].casefold() == nm.casefold() for o in data["searches"]):
        return dict(data, _refused="name_taken"), None
    s["name"] = nm
    return data, s


def set_enabled(data, sid, on):
    """Switch a search on or off (a pause; nothing is deleted). The last search that is on cannot be switched off: a run always has one."""
    data = normalise(data)
    s = get(data, sid)
    if s is None:
        return dict(data, _refused="no_such_search"), None
    if not on and s.get("enabled") and len(enabled(data)) == 1:
        return dict(data, _refused="last_on"), None
    s["enabled"] = bool(on)
    return data, s


def delete(data, sid):
    """Remove an added search (the caller keeps the returned search for Undo). 'main' cannot be removed. Its id is retired, never reused."""
    data = normalise(data)
    s = get(data, sid)
    if s is None:
        return dict(data, _refused="no_such_search"), None
    if s.get("from_config"):
        return dict(data, _refused="main_kept"), None
    if s.get("enabled") and len(enabled(data)) == 1:
        return dict(data, _refused="last_on"), None
    data["searches"].remove(s)
    data["retired_ids"] = _words(list(data.get("retired_ids") or []) + [sid], 10_000)
    return data, s


def restore(data, search):
    """Undo of delete: the same search back, with its own id."""
    data = normalise(data)
    if get(data, search.get("id")) is not None:
        return dict(data, _refused="already_there"), None
    data["retired_ids"] = [r for r in data.get("retired_ids") or [] if r != search.get("id")]
    s = clean_search(search)
    data["searches"].append(s)
    return data, s


_KEY_READ = re.compile(r"""(?:\bcfg|\bconfig|\(\s*(?:cfg|config)\s+or\s+\{\}\s*\))\s*(?:\.get\(|\.setdefault\(|\.pop\(|\[)\s*["']([a-z_0-9]+)["']""")


def keys_read_in(text):
    """The top-level config.json keys a piece of source code reads through cfg.get or cfg[...] with a quoted key (used by the family test)."""
    return set(_KEY_READ.findall(text))
