"""What the first search found (ONBOARD-DESIGN-v2 section 5, states F1 to F3) and the Places country line (screen 6). Pure: no network, no clock, no files of the person.
Kind: logic (no network). Terms: none. Rate: none. Cache: none. Fixtures: tests/fixtures/first_results/ and tests/test_results_gate.py (the gate), tests/test_first_results.py.

  state(rows, person) -> {"state": "F1"|"F2"|"F3", "lines": [sentences shown above the list], "next_steps": [{"names", "way", "state", "line", "button"}],
                          "counts": {"good", "check", "less", "read"}, "lists": {"good": [ids], "check": [ids], "less": [ids], "read": [ids]}, "read": n}
  country_line(country, cfg) -> the screen-6 sentence for a country with no free public job service, or ''.

rows are the job list's rows in list order ({"id", "group": good|check|less, ...}); person is {"answers": {move, roles, level, places [[town, country]]}, "has_cv",
"extra": the extra sources are on, "cfg": optional config (paid switch)}. F1: at least one good match. F2: adverts were read and none is a good match (adverts to check
do not make a found state: the design's F2 is "none fitted"). F3: nothing was read. The wording rule is the owner's (1 Dec 2026): sentences speak about where jobs are
listed and never rank one kind of work above another; never 'broader job title', never 'No search has found jobs yet', never 'CV' (this module never writes it).
The extra-sources list is ONE list worked out from packs/apify_actors.json (the sites a paid search can read and the countries each covers): a site joins by an entry
there, no sentence is rewritten. Today Job Finder's own search of them is not published, so their row is 'coming soon' and has no button (owner, 1 Dec)."""
from jf import i18n, levels

GROUPS = ("good", "check", "less")
OWN_SEARCH_PUBLISHED = False       # owner, 1 Dec 2026: no route to another developer's search before Job Finder's own is published (ACTOR-PUBLISH-01)
FIRST = "LinkedIn"                 # always named first
SENIOR_RANK = 4                    # levels.USER: leader and head 4, upper and top 5: the leadership levels. Test 15 (1 Dec 2026): a senior (rank 3) engineer in Berlin
                                   # got good matches from the free sources, so the trigger narrowed from 'Senior or above' (3) to the leadership levels


def _leadership(answers):
    return levels.USER.get(str((answers or {}).get("level") or "").lower(), 0) >= SENIOR_RANK


def _codes(answers):
    from jf.profile import countries
    return [c for c in dict.fromkeys(countries.code_any(country) for _t, country in (answers or {}).get("places") or []) if c]


def extra_sources(answers):
    """The names of the sites the extra sources add for this person's countries, LinkedIn first (a site for a country the person did not choose is never in the list).
    Read from packs/apify_actors.json: a board with a country list covers those countries, one without covers every country."""
    import json
    from jf.core import paths
    try:
        pack = json.loads((paths.program_dir() / "packs" / "apify_actors.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    swap = {str(k): str(v) for k, v in (pack.get("country_codes") or {}).items()}      # {'gb': 'uk'}
    codes = _codes(answers)
    names = []
    for board in ("linkedin", "indeed", "glassdoor"):
        covered = {c for a in pack.get(board) or [] for c in a.get("countries") or []}
        if not covered or not (answers or {}).get("places") or any(swap.get(c, c) in covered for c in codes):
            names.append(board.capitalize() if board != "linkedin" else FIRST)
    return sorted(names, key=lambda n: (n != FIRST, names.index(n)))


def sources_text(names):
    """'LinkedIn, Indeed and Glassdoor'; with more than three names the first two and '{n} more job sites'."""
    if len(names) > 3:
        return f"{names[0]}, {names[1]} and {len(names) - 2} more job sites"
    return ", ".join(names[:-1]) + (" and " if len(names) > 1 else "") + names[-1] if names else ""


def _places_text(answers):
    towns = [t for t, _c in (answers or {}).get("places") or []]
    return " and ".join([", ".join(towns[:-1]), towns[-1]]) if len(towns) > 1 else (towns[0] if towns else "")


def _roles_text(answers):
    roles = list((answers or {}).get("roles") or [])
    return " or ".join([", ".join(roles[:-1]), roles[-1]]) if len(roles) > 1 else (roles[0] if roles else "your roles")


def _next_steps(names, person, tail):
    steps = []
    if names:
        on = bool(person.get("extra"))
        if not OWN_SEARCH_PUBLISHED and not on:
            steps.append({"names": names, "way": "paid", "state": "coming_soon", "line": "Job Finder's own search is coming soon.", "button": ""})
        else:
            steps.append({"names": names, "way": "paid", "state": "on" if on else "off", "line": "Paid, with your own Apify account.",
                          "button": ("Search " if on else "Set up ") + sources_text(names)})
    return steps + tail


def state(rows, person):
    """The first-results state of a search: see the module text."""
    person = person or {}
    answers = person.get("answers") or {}
    ids = {g: [r["id"] for r in rows if r.get("group") == g] for g in GROUPS}
    counts = {g: len(ids[g]) for g in GROUPS}
    counts["read"] = len(rows)
    lists = dict(ids, read=[r["id"] for r in rows])
    names = extra_sources(answers)
    src = sources_text(names)
    refer = bool(names) and _leadership(answers) and not person.get("extra")
    sentence = f"These sources list few roles like yours. Most are advertised on {src}."
    own = [{"names": [], "way": "", "state": "", "line": "", "button": b} for b in ("Change roles", "Add a place")]
    if not rows:
        place_line = ""
        for _t, country in answers.get("places") or []:
            place_line = country_line(country, person.get("cfg") or {})
            if place_line:
                break
        lines = [f"Job Finder found no adverts in {_places_text(answers)}."] + ([place_line] if place_line else [])
        return {"state": "F3", "lines": lines, "next_steps": _next_steps(names, person, own), "counts": counts, "lists": lists, "read": 0}
    if counts["good"]:
        lines = [f"{counts['good']} good matches · {counts['check']} to check · {counts['less']} less likely."] + ([sentence] if refer else [])
        return {"state": "F1", "lines": lines, "next_steps": [], "counts": counts, "lists": lists, "read": counts["read"]}
    lines = ["No job fitted your roles this time.", f"Job Finder read {counts['read']} adverts in {_places_text(answers)}. None was for {_roles_text(answers)}.",
             sentence if refer else "These sources listed no roles like yours this time."]
    see = [{"names": [], "way": "", "state": "", "line": "", "button": i18n.t("first.see_adverts", n=counts["read"])}]
    return {"state": "F2", "lines": lines, "next_steps": _next_steps(names, person, see + own), "counts": counts, "lists": lists, "read": counts["read"]}


def country_line(country, cfg):
    """The Places line for a country (screen 6), worked out from the sources a search really reads for it (jf.source_coverage.coverage over packs/sources.json), never
    from the country packs. A country with a national source: ''. One with none but the sources that read every country, among them the employers' own job pages:
    "For {country}, Job Finder searches employers' own job pages." One with no source of any kind: "Job Finder has no free job site for {country}. {sources} cover it."
    With paid searches on, nothing."""
    from jf import linkedin_search, source_coverage
    from jf.profile import countries
    if linkedin_search.paid_on(cfg or {}):
        return ""
    code = countries.code_any(country)
    name = countries.name_eea(code)
    if not name or name.lower() == code:
        name = (country or "").strip()
    if not name:
        return ""
    # An unrecognized country can only use sources with worldwide coverage.
    entry = source_coverage.coverage([code or "zz"], names={code or "zz": name})["countries"][0]
    if not entry["no_national_source"]:
        return ""
    if any(s["key"] == "career_sites" for s in entry["sources"]):
        return f"For {name}, Job Finder searches employers' own job pages."
    return f"Job Finder has no free job site for {name}. {sources_text(extra_sources({'places': [['', country]]}))} cover it."
