"""BM.8: which job sources cover the user's places, for the page that shows it (S3, S41). Read from packs/sources.json (jf/sources/registry.py),
the same file the country gate (jf/sources/_common.require_country) uses, so what is shown is what a search will do.
Kind: registry reader (no network). Terms: none, read 2026-11-25. Rate: none. Cache: none. Fixtures: tests/test_source_coverage.py.

  coverage(countries, has_key=None, linkedin_on=False, names=None) -> {
    "countries": [{"code": "gb", "name": "<country name>"|"" , "sources": [{"key", "label", "state", "everywhere": bool, "key_is_free": bool}],
                   "national": bool,            # at least one source named for this country (not just the everywhere ones)
                   "no_national_source": bool,  # none: the page shows `message` (the pack's sentence, {country} filled in)
                   "message": str}],
    "everywhere": [the same entries for the sources that work in any country]}
  state: "searched" (eligible without a key), "empty" (a list the person fills in is empty: RSS feeds, recruiters, employer sites), "ready" (needs a key and one is saved), "needs_key" (a key is needed and not saved; key_is_free says whether
  it is free), "off" (LinkedIn features not switched on), "paid" (never run by the wizard). `countries` are lower-case ISO codes of the user's
  places, worked out by the caller (jf.profile.countries); the order of national sources is the pack's, with the everywhere ones after them.
  No Glassdoor or scraped review-site route exists here, by decision (BM.8). Norway's NAV feed is NOT listed: its terms need a registered consumer
  (see the note nav-feed-terms.md), so it is not promised until the owner registers."""
import json

from .sources import registry
from jf.core import errlog


EMPLOYER_PAGES = ("workable_search", "smartrecruiters_search")     # the free sources that search employers' own job pages in any country (the one list)


def searches_employer_pages(entries):
    """True when one of these source entries searches employers' own job pages and is not switched off. The one rule for the setup places step
    (jf/setup_api.place_line) and Settings > Places and sources, so the two screens never disagree (Opus review of 59d5abf4)."""
    return any(e.get("key") in EMPLOYER_PAGES and e.get("state") != "off" for e in entries or ())


def _no_site_here(everywhere):
    return everywhere is not None and not searches_employer_pages(everywhere)


def _message(everywhere=None):
    """The sentence for a country with no source of its own (AZ-AUDIT 1.12): what is searched there (employers' own job pages), or, when no
    free source searches employer pages, that there is no free job site for it. `everywhere`: the entries of the sources that work anywhere."""
    if _no_site_here(everywhere):
        return _no_site()
    return _no_source()


def _no_site():
    try:
        return str(json.loads(registry.PACK.read_text(encoding="utf-8-sig")).get("no_site_message") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def _no_source():
    try:
        return str(json.loads(registry.PACK.read_text(encoding="utf-8-sig")).get("no_source_message") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def _state(line, has_key, linkedin_on, cfg):
    if line.get("paid"):
        return "paid"
    if line.get("linkedin") and not linkedin_on:
        return "off"
    key = line.get("key")
    if key in registry.OPT_IN and not registry.source_enabled(key, cfg.get(key)):
        return "off"
    if line.get("needs_key"):
        return "ready" if has_key(line.get("key")) else "needs_key"
    return "searched"


def _entry(line, has_key, linkedin_on, cfg):
    return {"key": line.get("key"), "label": line.get("label", line.get("key")), "state": _state(line, has_key, linkedin_on, cfg),
            "everywhere": "*" in {str(c) for c in line.get("countries") or []}, "key_is_free": bool(line.get("key_is_free"))}


PER_COUNTRY = ("official_feeds",)       # sources whose cover is decided by a pack per country (packs/feeds/<cc>.json), not by the pack's own country list


def _pack_feed_state(code):
    """'off' for a country that has an official-feed pack (whether a feed runs depends on its terms and the person's switch), None for one that has none."""
    from . import official_feeds
    return "off" if official_feeds.load_packs().get(code) else None


EMPTYABLE = ("rss_feeds", "recruiters", "career_sites")      # sources that read a list the person fills in: with no list there is nothing to read


def _nothing_to_read(cfg):
    """Keys of the EMPTYABLE sources whose list is empty in this profile: no RSS feed, no active recruiter, no employer career site other than the shipped
    invented examples (D-26). A failure to look means 'not known': the source then stays 'searched' as before."""
    out = set()
    if not (cfg.get("rss_feeds") or {}).get("feeds"):
        out.add("rss_feeds")
    try:
        from . import recruiters
        if not recruiters.search_firms(registry.starter_pages(cfg)):
            out.add("recruiters")
    except Exception as e:       # noqa: BLE001
        errlog.warn("source_coverage._nothing_to_read", e, "The program carried on with a default.")
        pass
    try:
        from jf.core import paths
        from .core import load_json
        example = load_json(paths.program_dir() / "packs" / "employers_example.json", {}).get("career_sites") or {}
        shipped = {f"{p}:{i}" for p, ids in example.items() for i in ids}
        sites = load_json(paths.P("employers.json"), {}).get("career_sites") or {}
        # a profile with its own watch list (watchlist.json, the Employers screen) reads that list: it is the person's own choice
        if (not paths.P("watchlist.json").exists()
                and not [i for p, ids in sites.items() for i in ids if f"{p}:{i}" not in shipped]
                and not registry.starter_sites(cfg)):
            out.add("career_sites")
    except Exception as e:       # noqa: BLE001
        errlog.warn("source_coverage._nothing_to_read", e, "The program carried on with a default.")
        pass
    return out


def coverage(countries, has_key=None, linkedin_on=False, names=None, feed_state=None, empty=None, cfg=None):
    """`feed_state(code)` -> 'searched' | 'off' | None: the state of the official feeds of that country, None when it has no feed pack.
    `empty` = keys of the sources that have nothing to read in this profile (see _nothing_to_read): their 'searched' becomes 'empty'."""
    has_key = has_key or (lambda key: False)
    names = names or {}
    feed_state = feed_state or _pack_feed_state
    lines = registry.pack_lines()
    feed_line = next((x for x in lines if x.get("key") == "official_feeds"), None)
    empty = set(empty or ())
    cfg = cfg or {}
    mark = lambda e: dict(e, state="empty") if e["key"] in empty and e["key"] in EMPTYABLE and e["state"] == "searched" else e
    everywhere = [mark(_entry(x, has_key, linkedin_on, cfg)) for x in lines
                  if "*" in {str(c) for c in x.get("countries") or []} and x.get("key") not in PER_COUNTRY]
    out, seen = [], set()
    for raw in countries or []:
        code = str(raw or "").strip().lower()
        if not code or code in seen:
            continue
        seen.add(code)
        here = [_entry(x, has_key, linkedin_on, cfg) for x in lines
                if code in {str(c).lower() for c in x.get("countries") or []} and "*" not in {str(c) for c in x.get("countries") or []}]
        name = names.get(code, "")
        state = feed_state(code) if feed_line else None
        if state:
            here = here + [dict(_entry(feed_line, has_key, linkedin_on, cfg), state=state, everywhere=False)]
        out.append({"code": code, "name": name, "sources": here + everywhere, "national": bool(here), "no_national_source": not here,
                    "no_official_feed": not state,
                    "message": _message(everywhere).replace("{country}", name or code.upper()) if not here else ""})
    return {"countries": out, "everywhere": everywhere}


def _cfg(svc):
    try:
        return svc.control()._cfg()
    except Exception as e:       # noqa: BLE001 - no profile yet: no places
        errlog.warn("source_coverage._cfg", e, "The program carried on with a default.")
        return {}


def _key_saved(svc, key):
    try:
        from . import connections
        return bool(svc.vault.load(connections.secret_name(key)))
    except Exception as e:       # noqa: BLE001 - a source with no key slot, or no vault: not saved
        errlog.warn("source_coverage._key_saved", e, "The program carried on with a default.")
        return False


def route(b, svc):
    """POST /api/setup/sources/coverage {} -> {ok, heading, countries: [...], everywhere: [...]} as coverage() returns them, each source with
    `state_text` (words in the user's language, catalogue rows sources.coverage.*) and each country with `name`; `message` is the pack's own sentence
    when a country has no national source. The countries are those of the places in the profile (config.json locations)."""
    from jf import i18n
    from jf.profile import countries
    from jf.profile.geo import Geo
    cfg = _cfg(svc)
    lang = i18n.language(cfg)
    named = list(Geo(cfg).countries)
    covered = {str(c).lower() for x in registry.pack_lines() for c in x.get("countries") or [] if c != "*"}

    def code_of(n):
        """The country pack's code; else the code of a country that a source's line names but that has no pack of its own (Spain, Norway: EURES, MARKET-01)."""
        k = countries.code(n)                    # since MATCH-TRUST every country the packs know has a code: only a packed one or one a source covers counts here
        return k if (k and (countries.get(k) or k in covered)) else ""
    codes = [c for c in (code_of(n) for n in named) if c]
    unknown = [n for n in named if not code_of(n)]       # a country no pack and no source line knows: no national source can be named for it
    from . import official_feeds

    def feed_state(code):
        if not official_feeds.load_packs().get(code):
            return None
        if official_feeds.feeds_for(code, cfg):
            return "searched"
        from . import feeds_api       # a feed that is not ready cannot be switched on: it says "not available yet", never "Off" with no way to turn it on
        return "off" if any(feeds_api.ready(f) for f in official_feeds.load_packs().get(code, [])) else "unavailable"
    keys = {x["key"]: _key_saved(svc, x["key"]) for x in registry.pack_lines() if x.get("key") and x.get("needs_key") and not x.get("paid")}
    out = coverage(codes, has_key=keys.get, linkedin_on=bool((cfg.get("features") or {}).get("linkedin")),
                   names={c: countries.name_eea(c) for c in codes}, feed_state=feed_state, empty=_nothing_to_read(cfg), cfg=cfg)

    labels = {
        "jobtech": i18n.t("sources.label.jobtech", lang),
        "joblinks": i18n.t("sources.label.joblinks", lang),
        "arbeitnow": i18n.t("sources.label.arbeitnow", lang),
        "eures": i18n.t("sources.label.eures", lang),
        "adzuna": i18n.t("sources.label.adzuna", lang),
        "reed": i18n.t("sources.label.reed", lang),
        "jooble": i18n.t("sources.label.jooble", lang),
        "workable_search": i18n.t("sources.label.workable_search", lang),
        "smartrecruiters_search": i18n.t("sources.label.smartrecruiters_search", lang),
        "official_feeds": i18n.t("sources.label.official_feeds", lang),
        "rss_feeds": i18n.t("sources.label.rss_feeds", lang),
        "recruiters": i18n.t("sources.label.recruiters", lang),
        "career_sites": i18n.t("sources.label.career_sites", lang),
        "linkedin": i18n.t("sources.label.linkedin", lang),
        "linkedin_search": i18n.t("sources.label.linkedin_search", lang),
    }

    def words(s):
        text = {"searched": lambda: i18n.t("sources.coverage.searched", lang),
                "ready": lambda: i18n.t("sources.coverage.ready", lang),
                "needs_key": lambda: i18n.t("sources.coverage.needs_key", lang) if s["key_is_free"] else i18n.t("sources.coverage.needs_paid_key", lang),
                "empty": lambda: i18n.t("sources.coverage.empty", lang),
                "off": lambda: i18n.t("sources.coverage.feed_off", lang) if s["key"] == "official_feeds" else i18n.t("sources.coverage.off", lang),
                "unavailable": lambda: i18n.t("sources.coverage.feed_unavailable", lang),
                "paid": lambda: i18n.t("sources.coverage.paid", lang)}[s["state"]]()
        return dict(s, state_text=text, label=labels.get(s["key"], s["label"]))

    out["countries"] += [{"code": "", "name": n, "sources": list(out["everywhere"]), "national": False, "no_national_source": True,
                          "no_official_feed": True, "message": _message(out["everywhere"]).replace("{country}", n)} for n in unknown]
    for c in out["countries"]:
        if c["code"] and c["name"]:
            c["name"] = countries.name_in(c["code"], lang) if countries.get(c["code"]) else c["name"]      # a country with no pack keeps its English name
        if c["message"]:
            nm = c["name"] or c["code"].upper()
            c["message"] = i18n.t("sources.coverage.no_site", lang, country=nm) if _no_site_here(out["everywhere"]) else                 i18n.t("sources.coverage.no_source", lang, country=nm)
        c["sources"] = [words(s) for s in c["sources"]]
        # G9: one honest line about what to expect from the free sources of this country (only for countries with a line in the catalogue)
        said = i18n.t("sources.coverage.expect." + c["code"], lang, country=c["name"] or c["code"].upper()) if c["code"] else ""
        c["expect"] = said if said and said != "sources.coverage.expect." + c["code"] else ""
        own = [s for s in c["sources"] if not s.get("everywhere")]          # R68-1: 'These sources cover it:' only when some are listed under it
        nm = c["name"] or c["code"].upper()
        more = i18n.t("sources.coverage.no_feed", lang, country=nm)       # 'These sources cover X:' above the list, for a national source or none ('More that cover X' had nothing before it)
        c["feed_note"] = (more if own else i18n.t("sources.coverage.no_feed_only", lang, country=nm)) if c["no_official_feed"] else ""
        c["plain"] = c["message"] or c["expect"] or i18n.t("sources.coverage.plain", lang, country=nm)     # the one sentence the first-search step shows (O-6.1: no source list in setup)
    out["everywhere"] = [words(s) for s in out["everywhere"]]
    from jf import linkedin_search, paid_actors, source_rows
    from jf.profile.state import load_state
    runs = load_state("search_log", {"runs": []}).get("runs", [])
    paid_runs = linkedin_search.own_runs(load_state("apify_log", {"runs": []}).get("runs", []))
    rows = source_rows.build(registry.pack_lines(), codes, runs, has_key=keys.get)
    local_names = {c["code"]: c["name"] or c["code"].upper() for c in out["countries"] if c["code"]}
    rows["paid"] = []
    for key, label in paid_actors.LABELS.items():
        entry = paid_actors.resolve(cfg, key)["entry"] or {}
        supported = {"gb" if c.lower() == "uk" else c.lower() for c in entry.get("countries") or []}
        rows["paid"].append({"key": key + "_search", "board": key, "label": label, "countries": [local_names[c] for c in codes if c in supported],
                             **source_rows.paid_history(paid_runs, key)})
    states = {}
    for country in out["countries"]:
        for s in country["sources"]:
            states.setdefault(s["key"], []).append((country["name"], s["state"]))
    for s in out["everywhere"]:
        states.setdefault(s["key"], [("", s["state"])])
    for group in ("free", "signup", "more", "other"):
        for row in rows[group]:
            key = row["key"]
            row["label"] = labels.get(key, row["label"])
            if group == "other":
                row["countries"] = [local_names.get(c) or (countries.name_in(c, lang) if countries.get(c) else countries.name_eea(c) or c.upper()) for c in row["covers"]]
                continue
            covering = states.get(key, [])
            row["countries"] = list(dict.fromkeys(name for name, _ in covering if name))
            included = [name for name, state in covering if state in ("searched", "ready")]
            if included:
                row["eligibility"] = "included"
                row["included_countries"] = [name for name in included if name]
            else:
                available = {state for _, state in covering}
                row["eligibility"] = next((state for state in ("needs_key", "empty", "off") if state in available), "unavailable")
    out["rows"] = rows
    return {"ok": True, "heading": i18n.t("sources.coverage.heading", lang), "everywhere_text": i18n.t("sources.coverage.everywhere", lang), **out}


ROUTES = {"sources/coverage": route}
