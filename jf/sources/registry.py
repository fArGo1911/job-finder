"""Which job sources exist, read from packs/sources.json, and the name each one is reported under (M4).
SOURCE_KEYS used to be a hand-written dict in jf/sources/__init__.py; it is now computed here: every board module under jf/sources/boards/
declares REPORTED_AS, the sources that live elsewhere (LinkedIn, recruiters) are named in EXTERNAL, and ORDER fixes the order the
Statistics > Sources table has always listed them in. A test checks the result against the old table, against job_finder.SOURCES and against
the pack, so a new source cannot be added without all three.
Kind: registry (no network). Terms: none, read 2026-11-18. Rate: none. Cache: none. Fixtures: tests/test_sources_registry.py."""
import importlib
import json
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent.parent / "packs" / "sources.json"

# the order the Statistics > Sources table lists sources in (unchanged since before M4)
ORDER = ("linkedin", "linkedin_search", "jobtech", "joblinks", "workable_search", "smartrecruiters_search", "arbeitnow", "eures", "official_feeds", "rss_feeds",
         "reed", "adzuna", "jooble", "recruiters", "career_sites")
# sources that are not a board module under jf/sources/boards/
EXTERNAL = {"linkedin": "LinkedIn (imported by you)", "linkedin_search": "LinkedIn search results (Apify)",
            "recruiters": "Recruiters and executive search"}


OPT_IN = frozenset({"workable_search"})


def source_enabled(key, section=None):
    """Use an explicit opt-in for general Workable search and preserve other sources' defaults."""
    section = section if isinstance(section, dict) else {}
    if key in OPT_IN:
        return section.get("enabled") is True
    return section.get("enabled") is not False


def pack_lines():
    """The 'sources' lines of packs/sources.json; [] when the pack is missing or damaged (the program then still runs)."""
    try:
        return [x for x in json.loads(PACK.read_text(encoding="utf-8-sig")).get("sources", []) if isinstance(x, dict)]
    except (OSError, ValueError, AttributeError):
        return []


def pack_keys():
    return [x.get("key") for x in pack_lines()]


def reported_as(key):
    """The name a source is reported under in the search statistics."""
    if key in EXTERNAL:
        return EXTERNAL[key]
    return importlib.import_module(f"jf.sources.boards.{key}").REPORTED_AS


def source_keys():
    """{reported name: source key}, in ORDER."""
    return {reported_as(k): k for k in ORDER}


def _starter_markets(cfg):
    """Reviewed source packs for a search that names both the pilot city and role."""
    from jf.core import load_json, paths
    from jf.profile.countries import location_country_code

    if paths.P("watchlist.json").exists() or (cfg.get("career_sites") or {}).get("starter_boards") is False:
        return
    places = {
        (city.casefold(), location_country_code(place.get("country")))
        for city, place in (cfg.get("locations") or {}).items()
    }
    roles = {" ".join(role.casefold().split()) for role in cfg.get("target_roles") or []}
    pack = load_json(paths.program_dir() / "packs" / "employer_starters.json", {}) or {}
    for market in pack.get("markets", []):
        if (market["city"].casefold(), market["country"]) in places and roles.intersection(market["roles"]):
            yield market


def starter_pages(cfg, excluded=()):
    from jf.core import employer_key

    return [page for market in _starter_markets(cfg) for page in market.get("pages", ())
            if not any(name in employer_key(page["name"]) for name in excluded)]


def starter_sites(cfg, excluded=(), paused=()):
    """Verified ATS boards for this search."""
    from jf.core import employer_key

    out = {}
    for market in _starter_markets(cfg):
        for employer in market.get("employers", ()):
            board = employer["board"]
            if board in paused or any(
                name in employer_key(employer["name"]) or name in employer_key(board) for name in excluded
            ):
                continue
            out.setdefault(employer["platform"], []).append(board)
    return out
