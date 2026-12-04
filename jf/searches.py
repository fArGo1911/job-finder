"""LinkedIn search generation: Job Finder decides WHAT to search for; LinkedIn (through the Apify Actor, or
your own browser) does the searching.

Searches are composed from editable building blocks kept in searches.json:
    categories   - five job families, each a list of equivalent senior titles (grouped four to a search)
    geographies  - a city, a country or a region: a place, plus words that steer a search towards
                   international / regional responsibility ('focused') or none ('broad')
A search = one title group x one geography x one form. Titles come from three places: built-in defaults,
your target_roles in config.json, and - for telecom - the experience areas found in your CV (so a CV that
mentions interconnect or A2P adds searches for those titles). Nothing is ever written by the local AI.

'Regenerate' rebuilds the generated searches from the blocks. Your custom searches are kept, and so are the
on / off choices you made on generated ones. Nothing is dropped because it produced few results."""
import hashlib
import json
import re
from datetime import datetime
from itertools import zip_longest
from urllib.parse import quote_plus

from jf.core import paths

def searches_file():
    """searches.json in the profile, looked up at call time; a test may set searches.SEARCHES_FILE."""
    return globals().get("SEARCHES_FILE") or paths.P("searches.json")


def __getattr__(name):
    if name == "SEARCHES_FILE":
        return searches_file()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


GROUP_SIZE = 4

DEFAULT_CATEGORIES = {
    "exec": {"name": "Executive Commercial Leadership", "enabled": True,
             "about": "Chief commercial / revenue officers, managing directors and country or general managers.",
             "titles": ["chief commercial officer", "chief revenue officer", "managing director", "commercial director",
                        "general manager", "country manager", "chief executive officer", "chief business officer",
                        "VP commercial", "regional general manager", "chief operating officer", "head of commercial"]},
    "sales": {"name": "International Sales Leadership", "enabled": True,
              "about": "VP / SVP sales, heads of sales and regional or international sales directors.",
              "titles": ["vice president sales", "SVP sales", "head of sales", "sales director",
                         "regional sales director", "international sales director", "VP international sales",
                         "director of sales EMEA"]},
    "telecom": {"name": "Telecom and Carrier Management", "enabled": True,
                "about": "Carrier relations, wholesale, interconnect and operator partnerships in telecom and CPaaS.",
                "titles": ["VP carrier relations", "head of carrier services", "wholesale director", "head of wholesale",
                           "director interconnect", "head of carrier relations", "VP wholesale", "director telecom"]},
    "partnerships": {"name": "Strategic Partnerships", "enabled": True,
                     "about": "Partnership, alliance and business development leaders.",
                     "titles": ["VP partnerships", "head of strategic partnerships", "director business development",
                                "head of business development", "director strategic partnerships",
                                "head of partnerships", "VP business development", "director alliances"]},
    "it": {"name": "Senior IT Leadership", "enabled": True,
           "about": "CIO, CTO, VP technology and IT directors. The title screen accepts these exact leadership titles "
                    "(matching.technology_executive_titles / technology_director_titles in config.json).",
           "titles": ["chief information officer", "chief technology officer", "VP technology", "IT director",
                      "head of IT", "chief digital officer", "VP engineering", "director of technology"]},
}

# Telecom titles added only when the CV shows the experience (keys are matched against the CV's experience areas)
CV_TELECOM_TITLES = {
    "cpaas": ["VP CPaaS", "head of CPaaS"], "a2p": ["head of A2P messaging", "director A2P"],
    "rcs": ["head of RCS", "director RCS"], "interconnect": ["head of interconnect", "VP interconnect"],
    "roaming": ["head of roaming", "director roaming"], "messaging": ["VP messaging", "head of messaging"],
    "operator": ["director operator partnerships", "head of operator partnerships"],
    "carrier": ["director carrier sales", "VP carrier services"], "wholesale": ["VP wholesale sales"],
}

_FORM_WORDS = re.compile(r"\s*\((?:titles only|with extra words)\)\s*$")


def place_name(geography):
    """The place of a generated search without the form: the titles-only place is stored as 'Stockholm (titles only)' (default_geographies), and every screen that
    shows a search's form beside its place (Statistics, the paid-run suggestions) must not say it twice ('Stockholm (titles only) (broad)', 30 Nov 2026)."""
    return _FORM_WORDS.sub("", str(geography or ""))


def label(s):
    """'category / place (form)': the one name the paid-run suggestions use for a saved search."""
    return f"{s.get('category', '')} / {place_name(s.get('geography'))} ({s.get('form', '')})"


def default_geographies(cfg):
    """The starter geographies, one set per city in config.json 'locations' (stage B1: nothing here names a city).
    The wording comes from the city's country pack (packs/countries/<cc>.json, 'search'): where the search steers
    to, and whether a titles-only and a regional variant exist. A city that needs international scope is searched
    with the steering words switched on; any other city is searched titles-only (the steered forms stay off)."""
    from jf.profile import countries, places
    out = {}
    new = (cfg.get("schema") or 0) >= 2                    # G8: a profile made by the current setup has no steering words unless international work is on
    for city, p in (cfg.get("locations") or {}).items():
        pack = countries.for_name(p.get("country")) or {}
        sc = pack.get("search") or {}
        wide = places.nationwide(city, p.get("country"))
        loc = ((p.get("country") or city) if wide else
               (sc.get("location") or "{city}, " + (p.get("country") or "")).format(city=city))
        focused = sc.get("focused", []) if (p.get("require_international_scope") or not new) else []
        about = (sc.get("about") or "{city}").format(city=city)
        key = city.lower()
        if p.get("require_international_scope"):
            out[key] = {"name": city, "location": loc, "about": about, "focused": focused, "forms_on": ["focused"]}
            continue
        # off since 16 Nov 2026: the titles-only search below searches the same place for the same titles with no
        # extra condition, so it already returns every job this one would - it was paid for twice
        out[key] = {"name": city, "location": loc, "about": about, "focused": focused, "forms_on": []}
        special = sc.get("titles_only_key")
        broad_key = special if special and special not in out and not wide else key + "-titles"
        out[broad_key] = {
            "name": f"{city} (titles only)", "location": loc, "focused": [], "forms_on": ["broad"],
            "about": ("Your roles in the {city} area with no extra terms." if new else
                      (sc.get("titles_only_about") or "Senior roles in the {city} area with no extra terms.")).format(city=city)}
        rg = sc.get("regional")
        if rg and not new:
            out[rg["key"]] = {"name": rg["name"].format(city=city), "location": loc, "about": rg["about"].format(city=city),
                              "focused": rg["focused"], "forms_on": []}
    return out


DEFAULT_SETTINGS = {
    "local_titles": True,           # a search in a country also asks for the job names of that country's language(s) (ESCO); false: the titles as typed only
    "title_excludes": ["intern", "internship", "trainee", "graduate", "junior", "assistant", "student", "apprentice",
                       "receptionist", "driver", "cleaner", "telesales", "SDR", "BDR", "recruiter", "nurse", "teacher",
                       # not "chef": in Swedish it means manager (försäljningschef, IT-chef); cooks are named instead
                       "head chef", "sous chef", "kock", "waiter", "account executive", "inside sales", "sales development",
                       "customer service"],
}


def settings_for(cfg):
    """The starter settings, but a leave-out word that is part of one of the person's own roles is never left out (G8: a nurse must not have 'nurse' left out)."""
    s = json.loads(json.dumps(DEFAULT_SETTINGS))
    own = {w for r in list(cfg.get("target_roles") or []) + list((cfg.get("looking") or {}).get("roles") or []) for w in re.findall(r"\w+", str(r).lower())}
    s["title_excludes"] = [x for x in s["title_excludes"] if not (set(re.findall(r"\w+", x.lower())) & own)]
    return s


def _quote(t):
    return f'"{t}"' if " " in t else t


def build_query(titles, modifiers):
    titles = [t for t in titles if isinstance(t, str)]
    titles = [" ".join(str(t).replace('"', " ").replace("“", " ").replace("”", " ").split()) for t in titles]      # a double quote inside a title would end the quoted phrase early
    q = " OR ".join(f'"{t}"' for t in titles if t)
    if modifiers:
        q = f"({q}) AND ({' OR '.join(_quote(m) for m in modifiers)})"
    return q


MAX_LOCAL_TITLES = 12      # the most job names a search adds from the country's own languages (a longer keyword list is not read by every board)


def local_titles(group, geo, settings=None):
    """The job names of the search's country, in its language(s), to add to the titles of one group (30 Nov 2026: a person types a role in their own
    language and a search in another country must also ask for what that country calls it). From the ESCO names pack (jf/esco_roles.py market_titles):
    each title's preferred and first alternative names, shared out between the titles in turn; English names are added for a title typed in another
    language, and the titles typed stay as they are. Which languages: the geography's own 'languages' when it lists them, else those of the country
    its place text ends with (packs/countries). [] when the setting 'local_titles' is off, the country is unknown or ESCO does not hold the title.
    Only the words searched change: adverts are never translated or hidden by their language."""
    if settings is not None and settings.get("local_titles") is False:
        return []
    from jf import esco_roles, role_aliases
    from jf.profile import countries
    langs = geo.get("languages")
    if isinstance(langs, str):
        langs = [langs]
    group = [t for t in group if isinstance(t, str)]
    if langs is None:
        langs = countries.languages_of(str(geo.get("location") or "").rsplit(",", 1)[-1])
    have = {t.casefold() for t in group}
    out = []
    country = countries.code_any(str(geo.get("location") or "").rsplit(",", 1)[-1].strip()) or ""     # F17: the names that country's adverts use most come first
    for names in zip_longest(*[role_aliases.reviewed_aliases(t, langs) or esco_roles.market_titles(t, langs, country=country) for t in group]):
        for n in names:
            if n and n.casefold() not in have and n.casefold() not in {x.casefold() for x in out}:
                out.append(n)
    return out[:MAX_LOCAL_TITLES]


def linkedin_url(query, location, published="r604800"):
    """The exact LinkedIn job-search address for a search. The same address is sent to the Actor and shown as
    the manual link, so what you review by hand is what the automation searched."""
    return ("https://www.linkedin.com/jobs/search/?keywords=" + quote_plus(query) + "&location=" + quote_plus(location)
            + (f"&f_TPR={published}" if published else "") + "&sortBy=DD")


def own_categories(cfg):
    """One category, 'Your roles': the roles the person named (target roles and 'looking' roles), each once. No roles: no category."""
    seen, titles = set(), []
    also = cfg.get("role_also") if isinstance(cfg.get("role_also"), dict) else {}     # decision B: titles folded into a kept role, still searched
    for r in list(cfg.get("target_roles") or []) + list((cfg.get("looking") or {}).get("roles") or []):
        for t in [r] + list(also.get(str(r).strip()) or []):
            t = str(t).strip()
            if t and t.lower() not in seen:
                seen.add(t.lower())
                titles.append(t)
    return {"own": {"name": "Your roles", "enabled": True, "about": "The roles you named in your profile.", "titles": titles}} if titles else {}


def seed_blocks(cfg, cv_terms):
    """Default blocks plus what the profile adds: target roles from config.json and CV-driven telecom titles.
    A profile made by the current setup (config 'schema' 2 or more) starts from nothing but its OWN roles (D-24/D-26): the shipped categories below
    belong to profiles made before that and are never shown to anyone else."""
    if (cfg.get("schema") or 0) >= 2:
        return {"categories": own_categories(cfg), "geographies": default_geographies(cfg), "settings": settings_for(cfg)}
    cats = json.loads(json.dumps(DEFAULT_CATEGORIES))
    rules = [("exec", r"chief (commercial|revenue|executive|operating|business)|managing director|general manager|"
                      r"country manager|commercial director"),
             ("telecom", r"carrier|wholesale|interconnect|roaming|telecom|cpaas"),
             ("partnerships", r"partnership|business development|alliance"),
             ("sales", r"sales|vice president|svp|regional director|emea")]
    for role in cfg.get("target_roles", []):
        for key, rx in rules:
            if re.search(rx, role, re.I):
                if role.lower() not in [t.lower() for t in cats[key]["titles"]]:
                    cats[key]["titles"].append(role)
                break
    cv = {t.lower() for t in (cv_terms or [])}
    for term, titles in CV_TELECOM_TITLES.items():
        if term in cv:
            cats["telecom"]["titles"] += [t for t in titles if t.lower() not in [x.lower() for x in cats["telecom"]["titles"]]]
    return {"categories": cats, "geographies": default_geographies(cfg),
            "settings": json.loads(json.dumps(DEFAULT_SETTINGS))}


def generate(blocks, published="r604800"):
    """The generated searches for a set of blocks. Order: category, title group, geography, form."""
    out = []
    for ckey, cat in blocks["categories"].items():
        titles = [t for t in cat["titles"] if t.strip()]
        groups = [titles[i:i + GROUP_SIZE] for i in range(0, len(titles), GROUP_SIZE)]
        for gi, group in enumerate(groups, 1):
            for gkey, geo in blocks["geographies"].items():
                for form in ("focused", "broad"):
                    mods = geo.get("focused", []) if form == "focused" else []
                    if form == "focused" and not mods:
                        continue            # a place with no steering words has only the broad form
                    extra = local_titles(group, geo, blocks.get("settings"))
                    query = build_query(group + extra, mods)
                    on = bool(cat.get("enabled", True)) and gi == 1 and form in geo.get("forms_on", [])
                    out.append({
                        "id": f"{ckey}-{gkey}-{form}-{gi}", "origin": "generated", "category": cat["name"],
                        "geography": geo["name"], "form": form, "query": query, "location": geo["location"],
                        "enabled": on,
                        "about": (f"{cat['name']} in {geo['name']}"
                                  + (" - with the job names the country's own language uses" if extra else "")
                                  + (" - steered to international / regional / Nordic responsibility" if form == "focused"
                                     else " - titles only, widest coverage")
                                  + f" (titles {gi} of {len(groups)}).")})
    return out


def load():
    try:
        return json.loads(searches_file().read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return None
    except ValueError as e:                  # S8-12: damaged: set aside as searches.damaged-<time>.json (logged; the dashboard lists it), never written over
        from jf.core import errlog, safefile
        errlog.warn("reading searches.json", e, "searches.json could not be read; set aside and treated as missing.")
        safefile.set_aside(searches_file(), e)
        return None


def _unreadable(path):
    try:
        json.loads(path.read_text(encoding="utf-8-sig"))
        return False
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return True


def save(data):
    dest = searches_file()
    if _unreadable(dest):                    # S8-12: a damaged file that could not be set aside is kept as it is; the search goes on in memory
        from jf.core import errlog, safefile
        if not safefile.set_aside(dest, ValueError("searches.json could not be read")):
            errlog.warn("saving searches.json", None, "searches.json is damaged and could not be set aside, so it was not written over.")
            return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(dest)


def regenerate(cfg, cv_terms, reset_blocks=False, published="r604800"):
    """(Re)build searches.json. Blocks you edited are kept unless reset_blocks; custom searches and the on/off
    choices on generated searches are kept either way. Returns (data, summary line)."""
    old = load() or {}
    blocks = seed_blocks(cfg, cv_terms) if (reset_blocks or not old.get("categories")) else {
        k: old[k] for k in ("categories", "geographies", "settings") if k in old}
    for k, v in seed_blocks(cfg, cv_terms).items():
        blocks.setdefault(k, v)
    previous = {s["id"]: s for s in old.get("searches", []) if s.get("origin") == "generated"}
    custom = [s for s in old.get("searches", []) if s.get("origin") == "custom"]
    gen = generate(blocks, published)
    for s in gen:
        old_row = previous.get(s["id"], {})
        if old_row.get("enabled") is not None:
            s["enabled"] = bool(old_row["enabled"])
        if isinstance(place := old_row.get("place_override"), str) and place:
            s.update(location=place, country="", place_override=place)
    data = {"version": 1, "generated": datetime.now().isoformat(timespec="seconds"),
            "_about": "Edit freely. 'categories' and 'geographies' are the building blocks: change the titles or "
                      "words, then run Regenerate. 'searches' lists every search: set \"enabled\" to true or false. "
                      "Add your own searches with \"origin\": \"custom\" (they are never overwritten).",
            **blocks, "searches": gen + custom}
    save(data)
    on = sum(1 for s in data["searches"] if s.get("enabled"))
    return data, (f"{len(gen)} generated searches + {len(custom)} custom; {on} switched on "
                  f"({len([s for s in gen if s['enabled']])} generated, {len([s for s in custom if s.get('enabled')])} custom)")


def ensure(cfg, cv_terms):
    data = load()
    if data is None:
        data, _ = regenerate(cfg, cv_terms)
    return data


def enabled(data):
    return [s for s in data.get("searches", []) if s.get("enabled")]


def add_custom(data, name, query, location, about=""):
    sid = "custom-" + hashlib.sha1(f"{name}|{query}|{location}".encode("utf-8")).hexdigest()[:6]
    if any(s["id"] == sid for s in data["searches"]):
        return None
    s = {"id": sid, "origin": "custom", "category": "Custom", "geography": location, "form": "custom", "query": query,
         "location": location, "enabled": True, "about": about or name}
    data["searches"].append(s)
    save(data)
    return s
