"""Country packs (stage B1, 17 Nov 2026): what the program knows about a country is DATA in packs/countries/<cc>.json,
not words in the code. A pack says how the country is spelt (English and local), which job sources cover it, which
company register to link to, and how a search for a city there is worded. Cities themselves are in config.json
('locations' and 'areas'). The packs are program files: they live beside the program, not in the profile."""
import json
import re
from functools import lru_cache
from pathlib import Path

PACKS = Path(__file__).resolve().parent.parent.parent / "packs" / "countries"


@lru_cache(maxsize=1)
def all_packs():
    """{code: pack}, read once. A damaged or missing pack file is skipped: the country is then simply unknown."""
    out = {}
    for f in sorted(PACKS.glob("*.json")):
        if f.name.startswith("_"):
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8-sig"))
            out[d["code"].lower()] = d
        except (OSError, ValueError, KeyError):
            continue
    return out


@lru_cache(maxsize=1)
def namesakes():
    try:
        d = json.loads((PACKS / "_namesakes.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {"words": [], "state_codes": [], "world": {}}

    def ok(x):      # 'words' are regex fragments by design ('u\.s\.a?'); one that does not compile is dropped, never allowed to crash every search
        try:
            re.compile(x)
            return isinstance(x, str) and bool(x)
        except (re.error, TypeError):
            return False
    d["regions"] = d.get("regions") if isinstance(d.get("regions"), dict) else {}
    region_names = [re.escape(name) for region in d["regions"].values() if isinstance(region, dict)
                    for name in region.get("names", []) if isinstance(name, str) and name]
    d["words"] = [w for w in [*d.get("words", []), *region_names] if ok(w)]
    d["state_codes"] = [w for w in d.get("state_codes", []) if isinstance(w, str) and re.fullmatch(r"[A-Za-z]{1,4}", w)]
    return d


@lru_cache(maxsize=1)
def exonyms():
    """[[spelling, spelling, ...], ...]: groups of one city written several ways (packs/countries/_exonyms.json). A damaged or
    missing file means no groups, never an error in a search."""
    try:
        d = json.loads((PACKS / "_exonyms.json").read_text(encoding="utf-8-sig"))
        return [[w for w in g if isinstance(w, str) and w.strip()] for g in d.get("groups", []) if isinstance(g, list)]
    except (OSError, ValueError, AttributeError):
        return []


def exonym_variants(words):
    """The given place words plus every other spelling of the same city, e.g. ['Munich'] -> ['Munich', 'München', 'Muenchen']."""
    from jf.core.text import unaccent
    index = {}
    for g in exonyms():
        for w in g:
            index.setdefault(unaccent(w).lower(), g)
    out = list(words)
    for w in words:
        out += index.get(unaccent(w).lower(), [])
    return list(dict.fromkeys(out))


def local_spellings(term):
    """[the local spelling] of a town typed in its English spelling, for a service written in the local language ('Gothenburg' -> ['Göteborg']): the
    second spelling of its group in _exonyms.json, or [] when the town has none."""
    from jf.core.text import unaccent
    t = unaccent(term).lower()
    return next(([g[1]] for g in exonyms() if len(g) > 1 and unaccent(g[0]).lower() == t), [])


@lru_cache(maxsize=1)
def nuts():
    """({NUTS code: name}, {NUTS country: {folded municipality: NUTS-3 code}}, {NUTS-3 code 2024: code 2027}) from packs/countries/_nuts.json (Eurostat
    NUTS 2024 and 2027, LAU 2024, built by devtools/build_nuts_pack.py). A damaged or missing file means no regions: EURES adverts then name only the
    country, as before."""
    try:
        d = json.loads((PACKS / "_nuts.json").read_text(encoding="utf-8-sig"))
        regions = {str(k): str(v) for k, v in (d.get("regions") or {}).items()}
        towns = {str(cc): {str(t): str(c) for t, c in (m or {}).items()} for cc, m in (d.get("towns") or {}).items() if isinstance(m, dict)}
        nxt = {str(k): str(v) for k, v in (d.get("next") or {}).items()}
        return regions, towns, nxt
    except (OSError, ValueError, AttributeError):
        return {}, {}, {}


def nuts_country(cc):
    """The NUTS country prefix of an ISO code: 'it' -> 'IT'; Greece is 'EL' in NUTS (and in EURES), 'gr' in ISO."""
    cc = (cc or "").strip().lower()
    return {"gr": "EL"}.get(cc, cc.upper())


@lru_cache(maxsize=1)
def nuts_suffixes():
    """The administrative suffixes a town may carry in the Eurostat list ('linn', 'city', 'mestska cast'), from _nuts.json; () when missing."""
    try:
        d = json.loads((PACKS / "_nuts.json").read_text(encoding="utf-8-sig"))
        return tuple(str(x).lower() for x in d.get("admin_suffixes") or [])
    except (OSError, ValueError, AttributeError):
        return ()


def town_regions(words, country):
    """{NUTS-3 codes} of the towns named by these place words in this country (AZ-AUDIT 1.3): a town of the LAU list, in any spelling the exonyms
    know ('Munich' -> München -> DE212), else a NUTS-3 region whose own name holds the word ('Stockholm' in 'Stockholms län'). Empty when the
    country or the town is unknown."""
    import re
    from jf.core.text import unaccent
    regions, towns, nxt = nuts()
    cc = nuts_country(code(country))
    known = towns.get(cc) or {}
    if not cc or not (known or any(k.startswith(cc) for k in regions)):
        return set()
    out = set()
    for w in exonym_variants([w for w in words if isinstance(w, str)]):
        f = " ".join(unaccent(w).lower().split())
        if not f:
            continue
        if f not in known:               # 'Cork City', 'Narva linn': the administrative suffix the list carries is no part of the name typed (_nuts.json admin_suffixes)
            for suf in nuts_suffixes():
                if f.endswith(" " + suf) and f[:-len(suf) - 1] in known:
                    f = f[:-len(suf) - 1]
                    break
        if f in known:
            out.add(known[f])
            continue
        rx = re.compile(r"(?<!\w)" + re.escape(f) + r"s?(?!\w)")
        named = {k for k, n in regions.items() if len(k) == 5 and k.startswith(cc) and rx.search(unaccent(n).lower())}
        if len(named) == 1:                     # a region's own name holds the town; two such regions are two places, and neither is taken (Opus review 1)
            out |= named
    return out | {nxt[c] for c in out if c in nxt}          # NUTS 2027 (from 1 Jan 2027): the same region under its new code


def get(code):
    return all_packs().get((code or "").lower())


def for_name(country):
    """The pack whose names include this country name ('United Kingdom', 'Sweden', 'Deutschland'), or None."""
    c = (country or "").strip().lower()
    return next((p for p in all_packs().values() if c and (c == p["code"] or c in [n.lower() for n in p["names"]])), None)


def _pack_code(country):
    p = for_name(country)
    return p["code"] if p else ""


def code(country):
    """The two-letter code of a country the packs know: its own pack (de, gb, se), else the world list of _namesakes.json, else the EU, EEA and
    Switzerland list, also without accents ('Spain', 'España', 'Espana' -> 'es'); '' when no pack names it. MATCH-TRUST (ONBOARD-DESIGN 4, 1 Dec 2026):
    until then only the three packed countries had a code, so every caller took Spain or France as an unknown country (no feed named, UK key
    boards offered, other countries' national boards asked). get(code) is still None for a country without its own pack."""
    return _pack_code(country) or code_eea(country)


def code_any(country, eea=True):
    """The two-letter code of a country name: the pack's code, else the code of the world list in _namesakes.json ('Spain' -> 'es'), else the
    EU, EEA and Switzerland list ('Greece' -> 'gr', 'Hungary' -> 'hu': language step 0, a country EURES covers is a known country), else ''.
    eea=False leaves that last list out: a paid source whose countries are not listed keeps the countries it was sent before (review of step 0)."""
    c = (country or "").strip().lower()
    if not c:
        return ""
    k = _pack_code(country)
    if k:
        return k.lower()
    return next((cc for cc, names in (namesakes().get("world") or {}).items() if c in [str(n).lower() for n in names]), "") or \
        (next((cc for cc, names in eea_names().items() if c in [n.lower() for n in names]), "") if eea else "")


@lru_cache(maxsize=1)
def eea_names():
    """{code: [names]} for the EU, the EEA and Switzerland (packs/countries/_eea_names.json), for countries that have no pack of their own. A damaged or
    missing file means {}, never an error in a search. Kept apart from the 'world' list of _namesakes.json, which matching reads."""
    try:
        d = json.loads((PACKS / "_eea_names.json").read_text(encoding="utf-8-sig"))
        return {str(k).lower(): [str(n) for n in v if isinstance(n, str) and n.strip()] for k, v in (d.get("names") or {}).items() if isinstance(v, list)}
    except (OSError, ValueError, AttributeError):
        return {}


def code_eea(country):
    """code_any() (which reads the EU, EEA and Switzerland list too), and then that list without accents: the EU, EEA and Switzerland list: 'Ireland' -> 'ie', 'Czechia' -> 'cz', 'Norge' -> 'no'; '' when the country is in none of them."""
    k = code_any(country)
    if k:
        return k
    from jf.core.text import unaccent
    c = unaccent((country or "").strip()).lower()           # 'Espana', 'Osterreich': a person may type the name without its accents
    return next((cc for cc, names in eea_names().items() if c and c in [unaccent(n).lower() for n in names]), "")


def location_country_code(value):
    """Normalize a dedicated country field or configured country name to its country code."""
    text = str(value or "").strip()
    if not text:
        return ""
    return code_eea(text) or (text.lower() if re.fullmatch(r"[A-Za-z]{2}", text) else "")


@lru_cache(maxsize=1)
def _location_country_words():
    # Scope words include synonyms for nearby territories used in role scoring. A place's actual country takes precedence.
    names = {**scope_countries(), **namesakes().get("location_aliases", {})}
    codes = {}
    for code, region in namesakes().get("regions", {}).items():
        if isinstance(region, dict):
            names.update({name.casefold(): code for name in region.get("names", []) if isinstance(name, str)})
            codes.update({abbr: code for abbr in region.get("codes", []) if isinstance(abbr, str)})
    names.update({name.casefold(): code for code, aliases in eea_names().items() for name in aliases})
    names.update({name.casefold(): code for code, pack in all_packs().items() for name in pack.get("names", [])})
    return names, codes


_LOCATION_COUNTRY_PARTS = re.compile(r"[;,/|()\n]+|\s+[-–—]\s+|\s+or\s+", re.I)
_LOCATION_QUALIFIER = re.compile(r"(?i)^(?:remote|hybrid|home[- ]based|on[- ]?site)\s+(?:in\s+)?")


def location_country_codes(location):
    """Country evidence from delimited place qualifiers, such as UK, England, Ontario or ON."""
    names, codes = _location_country_words()
    out = set()
    for part in _LOCATION_COUNTRY_PARTS.split(str(location or "")):
        word = _LOCATION_QUALIFIER.sub("", part.strip()).strip(" .")
        cc = codes.get(word) or names.get(" ".join(word.casefold().split()).replace(".", ""))
        if cc:
            out.add(cc)
    return out


def advert_country_codes(advert):
    """The known country evidence of a current or previously saved advert."""
    if not isinstance(advert, dict):
        return set()
    if codes := advert.get("_location_countries"):
        return set(codes)
    codes = location_country_codes(advert.get("location") or advert.get("job_location"))
    if cc := location_country_code(advert.get("address_country")):
        codes.add(cc)
    if not codes and (cc := location_country_code(advert.get("country"))):
        codes.add(cc)
    return codes


@lru_cache(maxsize=1)
def _language_table():
    """{code: [language codes]} from packs/countries/_languages.json (countries with no pack of their own); {} when missing or damaged."""
    try:
        d = json.loads((PACKS / "_languages.json").read_text(encoding="utf-8-sig"))
        return {str(k).lower(): [str(x).lower() for x in v if isinstance(x, str)] for k, v in (d.get("languages") or {}).items() if isinstance(v, list)}
    except (OSError, ValueError, AttributeError):
        return {}


def languages_of(country):
    """The language codes of a country given by name or code ('Spain', 'es', 'Norge' -> ['es'], ['es'], ['nb']): the country pack's own 'languages', else the
    table in _languages.json; [] when the country is unknown. Used to widen a search with the job names of the country's languages."""
    c = (country or "").strip()
    if not c:
        return []
    k = code_eea(c) or (c.lower() if len(c) == 2 and c.isalpha() else "")
    if not k:
        return []
    pack = get(k)
    if pack and pack.get("languages"):
        return [str(x).lower() for x in pack["languages"]]
    return list(_language_table().get(k, []))


def name(cc):
    """The English name for a country code ('se' -> 'Sweden'); the code itself in capitals if there is no pack."""
    p = get(cc)
    return p["names"][0] if p else (cc or "").upper()


def name_eea(cc):
    """name(), and for a country with no pack its English name from the EU, EEA and Switzerland list ('ie' -> 'Ireland'); else the code in capitals."""
    if get(cc):
        return name(cc)
    first = (eea_names().get((cc or "").lower()) or [""])[0]
    return first.title() if first else (cc or "").upper()


def name_in(cc, lang=None):
    """The name of a country in the profile's language: the pack's `names_in` for that language (packs/countries/<cc>.json), else its English name."""
    from jf import i18n
    p = get(cc)
    said = ((p or {}).get("names_in") or {}).get(lang) if lang and lang != i18n.REFERENCE else None
    return str(said) if said else name(cc)


def all_names(countries):
    """Every spelling (English, local, short forms) of the given country names, longest first, for a regex. A country with no pack of its own
    gets every spelling of the EU, EEA and Switzerland list (eea_names), so 'Czech Republic' in a profile also matches 'Czechia' in an advert."""
    out = []
    for c in countries:
        p = for_name(c)
        out += p["names"] if p else ([c] if c else []) + (eea_names().get(code_eea(c)) or [] if c else [])
    return sorted(dict.fromkeys(out), key=len, reverse=True)


def names_regex(countries):
    """Compiled whole-word regex for every spelling of these countries, or None when there are none."""
    names = all_names(countries)
    return re.compile(r"(?i)\b(" + "|".join(re.escape(n) for n in names) + r")\b") if names else None


def noise(countries):
    return [w for c in countries for w in ((for_name(c) or {}).get("noise") or [])]


def scope_countries():
    """{word: group} for counting how many countries an advert names: every pack's scope words (one group per pack, so
    'UK and Ireland' counts once) plus the world list for countries without a pack."""
    out = {}
    for cc, words in namesakes().get("world", {}).items():
        for w in words:
            out[str(w).lower()] = cc
    for cc, p in all_packs().items():
        for w in p.get("scope_words", []):
            out[str(w).lower()] = cc
    return out


def source_countries(source_id):
    """Country codes whose pack lists this source as one that works there."""
    return [cc for cc, p in all_packs().items() if source_id in p.get("sources", [])]
