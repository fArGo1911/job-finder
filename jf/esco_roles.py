"""Role registry from ESCO (occupations, with alternative labels as synonyms) and O*NET (ordinary activities per occupation), read from
packs/esco_roles.json and packs/onet_activities.json. Used to suggest a role while the person types and to find other names for the same job.
It never decides anything and never blocks: a role that is not in the registry works exactly the same (the caller just gets nothing back), and a missing or
damaged pack gives empty answers, not errors. No occupation is named here (D-24); the names live in the packs, which carry their source and licence.
Pure: no network, no AI, no profile data.
BORROWED from O*NET job titles with the ESCO-O*NET crosswalk (B81, packs/onet_titles.json): everyday titles that propose an occupation (aliases()).
BORROWED from EURES and Platsbanken (JobTech) adverts: name use per occupation and country (packs/name_use.json, F17)."""
import json
import re
from pathlib import Path

PACKS = Path(__file__).resolve().parent.parent / "packs"
ESCO = PACKS / "esco_roles.json"
ONET = PACKS / "onet_activities.json"
NAMES = PACKS / "esco_role_names.json"      # G7: the names of the same occupations in the market languages, keyed by ESCO code
CORE = ("sv", "de")                         # the languages the typing help, labels and role checks use (a one-word title in any other language is not by itself a role)
_CACHE = {}


def _words(text):
    return re.findall(r"[^\W_]+", str(text or "").casefold())


def _stamp(path):
    """Which file and which state of it: (path, modification time, size), (path, 0, 0) when it is missing. Caches built from a pack key on this and not on
    the time alone: two packs written within one clock tick (a test writes a scratch pack, the next writes another under the same version) are two stamps."""
    p = Path(path)
    try:
        st = p.stat()
        return (str(p), st.st_mtime_ns, st.st_size)
    except OSError:
        return (str(p), 0, 0)


def _read(path):
    """The pack as a dict, {} when it is missing or damaged. Read once per file and modification time."""
    p = Path(path)
    try:
        key = _stamp(p)
        if key[1] == 0:
            raise OSError("missing")
        if key not in _CACHE:
            d = json.loads(p.read_text(encoding="utf-8-sig"))
            _CACHE[key] = d if isinstance(d, dict) else {}
        return _CACHE[key]
    except (OSError, ValueError):
        return {}


def load(pack=None):
    """-> [{"role", "synonyms": [...], optional "soc", "isco"}]; [] when the pack is missing or damaged."""
    d = _read(pack or ESCO)
    return [r for r in d.get("roles", []) if isinstance(r, dict) and str(r.get("role") or "").strip()] if isinstance(d.get("roles"), list) else []


def _other(r, pack=None, langs=CORE, roles=None):
    """{language: [names]} the names pack holds for one occupation (preferred label first); {} when there is none. The names pack goes with the default
    registry only, so a test registry passed in stays what it is. `langs` limits it to those languages (the core ones by default; None means every language
    the pack holds). `roles`: the pack's roles dict when the caller already holds it (a loop over every occupation reads the pack once, not once per
    occupation: each read checks the file's time, 47,000 checks made the first Suggest roles of a loaded PC take longer than the walk waited)."""
    if pack is not None:
        return {}
    got = ((_read(NAMES).get("roles") or {}) if roles is None else roles).get(str(r.get("esco_code") or ""))
    return {k: [str(n) for n in v if str(n).strip()] for k, v in got.items() if langs is None or k in langs} if isinstance(got, dict) else {}


def _lang(lang):
    """'sv-SE' -> 'sv'; anything else the pack does not carry -> '' (English names)."""
    short = str(lang or "").split("-")[0].casefold()
    return short if short in CORE else ""


def _english(r):
    return [str(r["role"])] + [str(s) for s in r.get("synonyms", []) if str(s).strip()]


def _names(r, pack=None, lang=None):
    """Every name of one role, in the order they are tried: the person's language first (when the names pack has it), then English, then the other language."""
    other, first = _other(r, pack), _lang(lang)
    out = list(other.get(first, [])) if first else []
    out += _english(r)
    for k, v in other.items():
        if k != first:
            out += v
    return out


def label(r, pack=None, lang=None):
    """The name shown for a role: its preferred label in the person's language when the names pack has one, else the English label."""
    got = _other(r, pack).get(_lang(lang)) if _lang(lang) else None
    return got[0] if got else str(r["role"])


def suggest(typed, limit=8, pack=None, lang=None):
    """Roles for what the person has typed so far: [{"role", "matched"}], 'role' in the person's language when the names pack has one (G7), 'matched' being
    the name that fitted (the role itself or one of its synonyms, in any language the pack holds, so a Swedish title is found by a person using English).
    Every typed word must start a word of one name, in any order; the role's own name wins over a synonym; shortest names first. Nothing typed gives []."""
    want = _words(typed)
    if not want:
        return []
    out, shown = [], set()
    for i, r in enumerate(load(pack)):
        shown_name = label(r, pack, lang)
        for name in _names(r, pack, lang):
            have = _words(name)
            if all(any(h.startswith(w) for h in have) for w in want):
                if shown_name.casefold() not in shown:         # two occupations can share one name in a language: offer it once
                    shown.add(shown_name.casefold())
                    out.append((0 if name == shown_name else 1, len(have), i, {"role": shown_name, "matched": name}))
                break
    return [x for _, _, _, x in sorted(out, key=lambda t: t[:3])][:max(0, int(limit))]


_KNOWN = {}


def known(name, pack=None):
    """True when the registry holds this exact name (compared without case) as a role or one of its names in any language: a one-word title such as the
    ones Swedish and German CVs use is a role when the registry says so (G7), where one word alone says nothing."""
    key = " ".join(str(name or "").split()).casefold()
    if not key:
        return False
    cache_key = (str(pack), _stamp(pack or ESCO), _stamp(NAMES), _read(pack or ESCO).get("version"), _read(NAMES).get("version"), len(load(pack)))
    if cache_key not in _KNOWN:
        _KNOWN.clear()
        names = {n.strip().casefold() for r in load(pack) for n in _names(r, pack)}
        _KNOWN[cache_key] = names | {n.split(",")[0].strip() for n in names if "," in n}     # 'name, detail' is also the plain name
    return key in _KNOWN[cache_key]


def _find(role, pack=None):
    """The one registry entry a typed name means: the role whose own label (in any language the names pack holds) it is, else the only role that lists it as
    one of its names; None when the name is unknown or belongs to several roles by synonym alone (the registry never guesses between them)."""
    key = str(role or "").strip().casefold()
    if not key:
        return None
    roles = load(pack)
    own = [r for r in roles if key in {str(r["role"]).strip().casefold()} | {v[0].strip().casefold() for v in _other(r, pack).values() if v}]
    if own:
        return own[0]
    listed = [r for r in roles if key in {n.strip().casefold() for n in _names(r, pack)}]
    return listed[0] if len(listed) == 1 else None


_ISCO = {}


def isco_of(name, pack=None):
    """The ISCO-08 unit group (four digits) of the one registry entry a typed name means, '' when the name is unknown or belongs to several
    roles by synonym alone: the same answer as _find, from one table built once per pack (SEARCH-QUALITY-01: a matcher asks this for every
    title of a profile, and _find reads the whole registry each time)."""
    key = str(name or "").strip().casefold()
    if not key:
        return ""
    cache_key = (str(pack), _stamp(pack or ESCO), _stamp(NAMES), _read(pack or ESCO).get("version"), _read(NAMES).get("version"), len(load(pack)))
    if cache_key not in _ISCO:
        _ISCO.clear()
        own, listed = {}, {}
        for r in load(pack):
            code = str(r.get("isco") or "")
            for n in {str(r["role"]).strip().casefold()} | {v[0].strip().casefold() for v in _other(r, pack).values() if v}:
                own.setdefault(n, code)
            for n in {x.strip().casefold() for x in _names(r, pack)}:
                listed.setdefault(n, []).append(code)
        table = {n: codes[0] for n, codes in listed.items() if len(codes) == 1}
        table.update(own)
        _ISCO[cache_key] = table
    code = _ISCO[cache_key].get(key, "")
    return code if len(code) == 4 else ""


LEVELS = PACKS / "role_levels.json"


def _senior(name):
    return bool(set(str(w).casefold() for w in _read(LEVELS).get("senior_words", [])) & set(_words(name)))


def _junior(name):
    return bool(set(str(w).casefold() for w in _read(LEVELS).get("junior_words", [])) & set(_words(name)))


NAME_USE = PACKS / "name_use.json"   # F17: how often each name of an occupation is the title of a country's adverts that carry that occupation's code
_MARKS = re.compile(r"[(\[]\s*[mwfdhxi]\s*[/|*]\s*[mwfdhxi](?:\s*[/|*]\s*[mwfdhxi])?\s*[)\]]|/\s*-?\s*(?:innen|in|ne|e|r)(?![\w-])|/\s*-\s*(?:frau|mann)(?!\w)", re.I)   # never '/ e-commerce' (Opus review)


def normalise(title):
    """A title as the use counts spell it: lower case, without the notice of who may apply ('(m/w/d)', '(m/f/d)', '/in', '/-in') and with single spaces."""
    text = _MARKS.sub(" ", str(title or "")).casefold()
    return " ".join(re.sub(r"[^\w\s-]", " ", text).split())


def _use_rank(code, country, names):
    """`names` in the order of the country's use of them for one occupation (most used first; names with no count and ties keep their order); unchanged when
    there is no country, no count or no pack. A name is found by its first form ('Widgetplaner/Widgetplanerin' counts as 'widgetplaner')."""
    counts = ((_read(NAME_USE).get("use") or {}).get(str(code)) or {}).get(str(country or "").casefold()) if code and country else None
    if not isinstance(counts, dict) or not counts:
        return list(names)

    def n(name):
        f = _forms(name)
        v = counts.get(normalise(f[0] if f else name), 0)
        return v if isinstance(v, int) else 0
    return sorted(names, key=lambda x: -n(x))


def synonyms(role, pack=None, lang=None, country=None):
    """Other names for the same job, from the role or from any one of its names (compared without case), in the person's language when the names pack has
    one (G7), else English; [] when the registry does not know it or the name could mean several roles."""
    r, key = _find(role, pack), str(role or "").strip().casefold()
    first = _lang(lang)
    if r and first and _other(r, pack).get(first):
        names = [n for n in _other(r, pack)[first] if n.strip().casefold() != key]
        return _use_rank(r.get("esco_code"), country, names)
    names = [n for n in _names(r, pack, "en") if n.strip().casefold() != key and n in _english(r)] if r else []
    names = names if _senior(role) else [n for n in names if not _senior(n)]
    return _use_rank(r.get("esco_code"), country, names) if r else names     # R71-1: stay at the level of the role typed


def activities(role, pack=None, activity_pack=None):
    """Ordinary activities of the role from O*NET (through the role's 'soc' link); [] for a role with no link, an unknown or an ambiguous role."""
    occupations = _read(activity_pack or ONET).get("occupations", {})
    r = _find(role, pack)
    if not r or not isinstance(occupations, dict):
        return []
    return [str(a) for a in (occupations.get(r.get("soc")) or {}).get("activities", [])]


ONET_TITLES = PACKS / "onet_titles.json"   # F16: everyday English titles per ESCO occupation, from O*NET through the ESCO-O*NET crosswalk
TITLE_ALIASES = PACKS / "title_aliases.json"   # F16: the short editorial list for titles neither source files under the job they mean
_ALIASES = {}


def aliases():
    """{esco code: [everyday English titles]} from the two alias packs: the editorial list wins, so a title it files under one occupation is taken from
    every other one. Only for proposing an occupation (jf/occupations.py): an alias is never a search word, a synonym or a label. {} when both packs are
    missing; a code the registry does not hold is dropped."""
    key = tuple(_stamp(p) for p in (ONET_TITLES, TITLE_ALIASES, ESCO))
    if _ALIASES.get("key") != key:
        have = {str(r.get("esco_code")) for r in load()}
        edited = {" ".join(str(k).split()).casefold(): str(v.get("esco_code") or "") for k, v in (_read(TITLE_ALIASES).get("aliases") or {}).items()
                  if isinstance(v, dict)}
        spelled = {" ".join(str(k).split()).casefold(): " ".join(str(v.get("title") or k).split()) for k, v in (_read(TITLE_ALIASES).get("aliases") or {}).items()
                   if isinstance(v, dict)}
        out = {}
        for code, names in (_read(ONET_TITLES).get("titles") or {}).items():
            if str(code) in have and isinstance(names, list):
                kept = [str(n) for n in names if str(n).strip() and str(n).strip().casefold() not in edited]
                if kept:
                    out[str(code)] = kept
        for name, code in edited.items():
            if code in have:
                out.setdefault(code, []).append(spelled[name])
        _ALIASES.clear()
        _ALIASES.update(key=key, table=out)
    return _ALIASES["table"]


def claims():
    """{title without case: esco code} for the editorial entries that CLAIM their title ('claims': true in packs/title_aliases.json): the title is taken from every
    other occupation that carries it (an ESCO misfiling, or a word every compound name shares) and counts at full alias strength for the one occupation."""
    have = {str(r.get("esco_code")) for r in load()}
    return {" ".join(str(k).split()).casefold(): str(v.get("esco_code")) for k, v in (_read(TITLE_ALIASES).get("aliases") or {}).items()
            if isinstance(v, dict) and v.get("claims") and str(v.get("esco_code")) in have}


def attribution():
    """The credit lines the licences ask for, from the packs themselves (the role registry, the O*NET activities, the O*NET titles of F16, the name
    use of F17, and the move-idea packs: packs/occupation_neighbours.json and packs/esco_skills.json, FABLE-CV F1), each line once."""
    lines = [str(_read(p).get("attribution") or "") for p in (ESCO, ONET, ONET_TITLES, NAME_USE)]
    lines.append(str(_read(PACKS / "countries" / "_nuts.json").get("attribution") or ""))      # region names reach cards (MATCH-TRUST2, AZ-1.3)
    for p in (PACKS / "occupation_neighbours.json", PACKS / "esco_skills.json"):
        d = _read(p)
        lines += [str(d.get("esco_attribution") or ""), str(d.get("onet_attribution") or "")]
    return [x for x in dict.fromkeys(lines) if x]


# ---- 30 Nov 2026: a search in a country also asks for the job names of that country's languages (ESCO, not translated adverts)
MARKET_PER_LANGUAGE = 3            # the most names one language adds for one title (the preferred label first, then the first alternative labels)
MAX_NAME_WORDS = 5                 # a longer name is a description, not a title to search for
_MARKET_INDEX = {}


def pack_language(code):
    """'sv-SE' -> 'sv', 'no' or 'nn' -> 'nb'; '' when the names pack does not hold the language (English is always the registry's own)."""
    short = str(code or "").split("-")[0].casefold()
    short = {"no": "nb", "nn": "nb"}.get(short, short)
    return short if short in [str(x) for x in _read(NAMES).get("languages", [])] else ""


MIN_NAME_LETTERS = 4               # a shorter name ("AD", "vd", "kok") is an abbreviation or a stem, not a title to search for
_ENDINGS = ("innen", "in", "ne", "e", "a", "esse", "essa", "sa", "euse", "ora", "rice", "trice", "riz", "inna", "en", "ar", "er", "s", "n", "ern", "ka", "es")   # a woman's, plural or definite ending


def _usable(name):
    """A label that can be one search word: long enough, and not a 'name, detail' label, a bracketed one or one with a double quote (which breaks the query)."""
    return len(re.sub(r"[\W_]", "", name)) >= MIN_NAME_LETTERS and not re.search(r'[,()"“”]', name)


def _forms(name):
    """The name one ESCO label holds, as a list of one: 'animateur 3D/animatrice 3D' (the man's and the woman's form) is its first form, because an advert that
    says 'animateur/animatrice' is found by the first, and the second would only use up a place; [] for a label too long to be a title, too short, or one that
    is a name with a detail ('name, detail'), bracketed or quoted."""
    name = " ".join(str(name).split())
    if name.count("/") == 1 and len(name) > 8:
        first, second = [x.strip() for x in name.split("/")]
        if len(first) > 2 and len(second) > 2:
            name = first
    return [name] if name and len(_words(name)) <= MAX_NAME_WORDS and _usable(name) else []


def _derived(base):
    """The names a base word gives in its woman's form, plural or definite form, in the market languages (Vertriebsleiter -> Vertriebsleiterin, Koch -> Köchin,
    directeur -> directrice, cuisinier -> cuisinière, projectleider -> projectleidster, cameriere -> cameriera, kokki -> kokit, kelner -> kelnerka)."""
    out = {base + e for e in _ENDINGS}
    if base.endswith(("o", "e", "i")):
        out |= {base[:-1] + "a", base[:-1] + "it", base[:-2] + "it", base[:-1] + "inna", base[:-1] + "essa"}
    if base.endswith("eur"):
        out |= {base[:-3] + "euse", base[:-3] + "rice"}
    if base.endswith(("or", "tore")):
        out |= {base[:-2] + "ora", base[:-2] + "rice", base[:-4] + "trice"}
    if base.endswith("ier"):
        out.add(base[:-3] + "ière")
    if base.endswith("er"):
        out |= {base[:-2] + "ère", base[:-2] + "ster", base[:-2] + "erska"}
    if base.endswith(("a", "ä")):
        out.add(base + "t")
    out |= {base[:-1] + "ka", base[:-1] + "y", base[:-2] + "inna"} if len(base) > 4 else set()
    return out


def _unumlaut(word):
    return word.translate(str.maketrans("äöü", "aou"))


def _variant_of(name, others):
    """True when `name` is the woman's form, the plural or the definite form of another name in `others` (same words but one, that one derived from the
    other's: Vertriebsleiter / Vertriebsleiterin, Koch / Köchin, kock / kocken). ESCO lists both as separate labels and the variant would crowd out other
    names; an advert that says 'Vertriebsleiter/in' is found by the base form."""
    mine = name.casefold().split()
    for o in others:
        theirs = str(o).casefold().split()
        if len(theirs) != len(mine) or str(o).casefold() == name.casefold():
            continue
        diff = [(m, t) for m, t in zip(mine, theirs) if m != t]
        if len(diff) != 1:
            continue
        w, m = diff[0]
        if w in _derived(m) or _unumlaut(w) in _derived(_unumlaut(m)) or (_unumlaut(w) != w and _unumlaut(w) in _derived(m)):
            return True
    return False


def _market_index():
    """({name without case: [role index]} over the English labels, {name: [role index]} over the preferred labels in every language), rebuilt only when a pack file changes."""
    key = (_read(ESCO).get("version"), _read(NAMES).get("version"), len(load()),
           _stamp(NAMES), _stamp(ESCO))
    if _MARKET_INDEX.get("key") != key:
        every, preferred = {}, {}
        for i, r in enumerate(load()):
            other = _other(r, langs=None)
            first = [str(r["role"])] + [v[0] for v in other.values() if v]
            for n in first:
                for f in _forms(n):
                    ids = preferred.setdefault(f.casefold(), [])
                    if i not in ids:
                        ids.append(i)
            for n in _english(r):                  # a name from another language that is only one of a role's alternatives could mean another job: only English aliases count
                for f in _forms(n):
                    ids = every.setdefault(f.casefold(), [])
                    if i not in ids:
                        ids.append(i)
        _MARKET_INDEX.clear()
        _MARKET_INDEX.update(key=key, every=every, preferred=preferred)
    return _MARKET_INDEX["every"], _MARKET_INDEX["preferred"]


def _market_find(title):
    """The one role a typed title means, in any language of the pack: the role that has it as its preferred label (when two roles share that label: none, it is
    not guessed from an alias), else the only role that lists it among its English names, and then only a name of two words or more (one English word listed by
    one occupation is not evidence: a common one-word title can be the alias of a very different occupation); None when it is unknown or belongs to several roles."""
    every, preferred = _market_index()
    key = " ".join(str(title or "").split()).casefold()
    ids = preferred.get(key, [])
    if ids:
        return load()[ids[0]] if len(ids) == 1 else None
    ids = every.get(key, [])
    if len(ids) == 1 and len(_words(key)) >= 2:
        return load()[ids[0]]
    return None



def _level_list(key):
    return tuple(str(w).casefold() for w in _read(LEVELS).get(key, []))


def _has_level(name, words_key, suffixes_key, prefixes_key=None):
    """True when a name has a word of the list, or (compounds: Vertriebsleiter, Küchenchef, Chefkoch) a longer word that ends or begins like one of the lists' endings."""
    words, ends = set(_level_list(words_key)), _level_list(suffixes_key)
    begins = _level_list(prefixes_key) if prefixes_key else ()
    for w in _words(name):
        if w in words or (len(w) > 6 and ((ends and w.endswith(ends)) or (begins and w.startswith(begins)))):
            return True
    return False


def _top(name):
    return _has_level(name, "top_words", "top_suffixes", "top_prefixes")


def _senior_any(name):
    return _has_level(name, "senior_words", "senior_suffixes", "senior_prefixes") or _top(name)


def _junior_any(name):
    return _junior(name) or _has_level(name, "junior_words_local", "junior_suffixes")


def market_titles(title, languages, per_language=MARKET_PER_LANGUAGE, country=""):
    """Other names of the role a typed title means, for a search in a country: the preferred label and the first alternative labels in each of the
    country's `languages` (those the names pack holds), and, for a country that has languages, the English labels when the title typed is not English.
    [] when the registry does not know the title, or knows it as several roles. The title typed is never repeated, no name comes twice, a woman's form is
    skipped when the man's is listed, and (R71-1) a title typed without a level gets no name with a higher level (a manager's name for a plain role, a
    director's for a manager's: packs/role_levels.json, words and word endings in every market language) and no trainee or assistant name.
    With a `country` (ISO code) each language's names are first put in the order that country's adverts use them (packs/name_use.json, F17); the level rule
    and the limits then apply to that order. Pure; adverts are never touched: this only widens the words searched."""
    r = _market_find(title)
    if r is None:
        return []
    typed = " ".join(str(title).split()).casefold()
    every, _ = _market_index()
    senior_ok, top_ok, junior_ok = _senior_any(title), _top(title), _junior_any(title)
    english = {f.casefold() for n in _english(r) for f in _forms(n)}
    out, seen = [], {typed}

    def take(names, limit):
        forms = [f for n in _use_rank(r.get("esco_code"), country, names) for f in _forms(n)]
        got = 0
        for f in forms:
            if got >= limit:
                return
            if f.casefold() in seen or (not top_ok and _top(f)) or (not senior_ok and _senior_any(f)) or (not junior_ok and _junior_any(f)) or _variant_of(f, forms + [title]):
                continue
            seen.add(f.casefold())
            out.append(f)
            got += 1

    langs = [x for x in dict.fromkeys(pack_language(c) for c in languages or ()) if x]
    other = _other(r, langs=None)
    for lg in langs:
        take(other.get(lg, []), per_language)
    if langs and typed not in english and typed not in every:     # typed in another language, for a country that has one: English adverts abroad are found by the English name
        take(_english(r), per_language)
    return out
