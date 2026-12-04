"""The person's occupation as codes (SEARCH-FROM-CV, PROFILE-01): a job title from the CV or typed by the person -> ranked ESCO occupations, and an
ESCO occupation -> the codes a source can search by (the Swedish JobSearch occupation-group and occupation-name ids, the ESCO URI EURES filters by).
Published practice followed: ESCO's own occupation search matches the typed text against every label of an occupation in every language and returns a
ranked list for a person to choose from; the JobTech Taxonomy links Swedish occupation names to ESCO with exact and close matches and files each under
one SSYK 2012 unit group (devtools/build_occupation_codes.py builds packs/occupation_codes.json from both). A code search needs the right unit group,
not one exact occupation, so candidates are ranked per ISCO-08 unit group: the group most of the matching names belong to comes first.
Generic (D-24, D-26): no occupation is named here; the names live in the ESCO packs. Pure: no network, no AI, no profile data; a missing pack gives
empty answers. It only proposes: the person confirms the occupation with one click, and the typed titles keep working as search words."""
import collections
import functools
import re
import threading
from pathlib import Path

from . import esco_roles, titles

PACK = Path(__file__).resolve().parent.parent / "packs" / "occupation_codes.json"
WORDS = Path(__file__).resolve().parent.parent / "packs" / "role_words.json"      # the grammar, level and generic words (jf/titles.py reads them)
MIN_SCORE = 0.1   # an option weaker than this (a short name sharing only a compound ending) is not offered
SHORT_STOP = frozenset("am an as at be by do go he if in is it me my no of on or re so to un up us we pe pa ta ab ac os av".split())      # two-letter words of ordinary sentences (any language) are never kept as acronyms
MIN_LETTERS = 3               # shorter words ('de', 'of' in another language, 'm', 'w', 'd') say nothing about the job and would match most names; the pack's field words (IT, HR ...) stay
LIMIT = 3                     # occupations offered per title: the best of the best unit groups, so the person sees the choice when a title is ambiguous
_INDEX = {}
_INDEX_LOCK = threading.RLock()      # one build at a time: the web server is threaded, and parallel cold builds (3 s each) starved every other request (walk)


def _words(text):
    return [w for w in re.findall(r"[^\W_]+", str(text or "").casefold()) if w]


def _grammar():
    p = titles._pack()
    return p["skip"] | p["split"] | p["free"] | p["place"] | p["tail"] | p["scope"] | p["days"]


@functools.lru_cache(maxsize=None)
def _stem(word):
    """The singular forms of a word (packs/role_words.json plural_suffixes): a plural and its singular are one word. Kept per word (the index build asks for
    the same words 490,000 times: the first Suggest roles of a loaded PC took longer than the setup walk waited); emptied when the index is built again."""
    return frozenset(titles.singular_forms(word)) | {word}


COMPOUND = 0.6                # a compound match counts less than the same word: a compound that ends in the title's word may name another job
TAIL = 5                      # a word this long or longer also matches a compound that ends with it (the compounds of Swedish and German)
GROUP_TOP = 5                 # a unit group's support: its best occupation's score plus SUPPORT times the next four's
SUPPORT = 0.3
ALIAS = 0.8                   # an exact alternative name counts less than an occupation's own (preferred) name: one alias alone is weak evidence
ONE_WORD_ALIAS = 0.5          # less still for a one-word alternative name (a common word can be the alias of one narrow occupation): the group many names share wins
LEVEL_KEEP = 0.9                # F17: a title that is an occupation's name plus a level word scores that name's score times this (the level says little about the job)
ALIAS_LANG = "alias"          # F16: the 'language' of an everyday title from esco_roles.aliases(): English words, but never proof enough to search by unconfirmed
                              # (_sure allows only 'en' and the person's languages); shown only as the name that fitted (how 'alias')


def _mtime(path):
    try:
        return Path(path).stat().st_mtime_ns
    except OSError:
        return 0


def _index():
    """The name index (see _index_built), built by one thread only; the others wait for that build instead of making their own."""
    with _INDEX_LOCK:
        return _index_built()


def _index_built():
    """{"rows": [(joined words, words, [stem sets], ISCO group, esco code, role, label, preferred?, language)], "by_stem": {stem: {rows}},
    "by_tail": {last letters: {rows}}, "grammar", "level", "top", "generic": word sets} for every name of every registry occupation, in every language
    the names pack holds ('en' for the English names). Built once per pack version (the word lists too: they are read once, not per title)."""
    key = (esco_roles._read(esco_roles.ESCO).get("version"), esco_roles._read(esco_roles.NAMES).get("version"), len(esco_roles.load()),
           esco_roles._stamp(esco_roles.ESCO), esco_roles._stamp(esco_roles.NAMES), _mtime(WORDS), _mtime(esco_roles.ONET_TITLES), _mtime(esco_roles.TITLE_ALIASES), _mtime(esco_roles.LEVELS))
    if key not in _INDEX:
        _INDEX.clear()
        _stem.cache_clear()                     # the word lists may have changed with the pack
        grammar = _grammar()
        rows, by_stem, by_tail = [], collections.defaultdict(set), collections.defaultdict(set)
        short = set()                  # short words that real English names hold ("3D", "AV", "TV"): kept in a title, as the pack's field words are
        for r in esco_roles.load():    # first pass: the short words, so the names below lose exactly the short words a title loses (_clean)
            if str(r.get("esco_code") or "") and len(str(r.get("isco") or "")) == 4:
                for name in esco_roles._english(r):          # a short word kept from a title only where an English name spells it as an acronym or with a digit ("3D", "TV", "QA")
                    for tok in re.findall(r"[^\W_]+", str(name)):
                        if 2 <= len(tok) < MIN_LETTERS and not tok.isdigit() and tok == tok.upper() and tok.casefold() not in grammar and tok.casefold() not in SHORT_STOP:
                            short.add(tok.casefold())
        keep = short | set(titles.field_words())
        aliases = esco_roles.aliases()
        support = _support()                    # read once: the build asked for it, and for the names pack, once per name (47,000 file-time checks, the slow first Suggest roles under load)
        names_pack = esco_roles._read(esco_roles.NAMES).get("roles") or {}
        claimed = esco_roles.claims()           # F17: a title the editorial list takes from every other occupation that carries it
        for r in esco_roles.load():
            code, isco = str(r.get("esco_code") or ""), str(r.get("isco") or "")
            if not code or len(isco) != 4:
                continue
            other = esco_roles._other(r, langs=None, roles=names_pack)
            preferred = {str(r["role"]).casefold()} | {v[0].casefold() for v in other.values() if v}
            named = [(n, "en") for n in esco_roles._english(r)] + [(n, lang) for lang, v in other.items() for n in v]
            named += [(n, ALIAS_LANG) for n in aliases.get(code, [])]       # F16: everyday titles from O*NET and the editorial list
            for name, lang in named:
                if claimed.get(" ".join(str(name).split()).casefold(), code) != code:
                    continue
                for form in str(name).split("/"):
                    # a short joining word between two words of the name ('jefe DE cocina', 'chef DE cuisine') is left out, as a title loses it
                    # (_clean), so the name is exact (GITHUB-PAGE2 recall gap). Only BETWEEN two kept words, and never an acronym or field word
                    # ('pr-chef', 'hr-manager', 'radio and TV technician' keep theirs: re-review HIGH)
                    w0 = [x for x in _words(form) if x not in grammar]
                    w = [x for k, x in enumerate(w0) if not (0 < k < len(w0) - 1 and len(x) < MIN_LETTERS and x.isalpha() and x not in keep)]
                    if not w:
                        continue
                    stems = [_stem(x) for x in w]
                    for x in set().union(*stems):
                        by_stem[x].add(len(rows))
                    for x in w:
                        if len(x) >= TAIL:
                            by_tail[x[-TAIL:]].add(len(rows))
                    rows.append((" ".join(w), w, stems, isco, code, str(r["role"]), " ".join(form.split()), name.casefold() in preferred, lang))
        _INDEX[key] = {"rows": rows, "by_stem": by_stem, "by_tail": by_tail, "grammar": grammar, "level": frozenset(titles.level_words()) | support | frozenset(str(w).casefold() for k in ("junior_words", "junior_words_local") for w in esco_roles._read(esco_roles.LEVELS).get(k, [])),
                       "with_support": frozenset(r[3] for r in rows if r[8] == "en" and set(r[1]) & support), "support": support,
                       "short": frozenset(short), "named": frozenset(r[0] for r in rows), "claimed": frozenset(claimed), "top": frozenset(titles.top_words()), "generic": frozenset(titles.generic_nouns()), "field": frozenset(titles.field_words())}
    return _INDEX[key]


def _clean(title, index):
    """The title's words without grammar, place, shift or scope words, abbreviations spelled out ('CFO' -> its words when the pack lists it)."""
    text = titles.expand_abbreviations(re.sub(r"\s*[\(\[].*?[\)\]]", " ", str(title or "")))
    return [w for w in _words(text) if w not in index["grammar"] and not w.isdigit() and (len(w) >= MIN_LETTERS or w in index["field"] or w in index["short"] or w in index["top"])]


def _same(word, stems, label_word, label_stems, top=frozenset()):
    """How far one title word and one label word are the same word: 1 when equal or the same singular form, or when both are top-level words
    (packs/role_words.json: 'Head of Sales', 'VP Sales' and 'Sales Director' name one job, F16), COMPOUND when one is a longer word ending in the other
    (both long, as in Swedish and German compounds), else 0."""
    if stems & label_stems or (word in top and label_word in top):
        return 1.0
    short, long_ = sorted((word, label_word), key=len)
    return COMPOUND if len(short) >= TAIL and long_ != short and long_.endswith(short) else 0.0


def resolve(title, limit=LIMIT):
    """Ranked ESCO occupations for one job title: [{"esco_code", "role", "isco", "label", "score", "how"}], best first, at most `limit`, one per ISCO unit
    group. A name scores by how much of the title it holds times how much of the name the title holds (level words weigh half: 'Senior' says less
    about the job than the job's own noun); a title with a head, chief or director word favours management groups (ISCO major group 1). Unit groups are ranked by
    their best name plus a share of the next ones, so several names agreeing beat one stray alias. 'how': 'exact' (the title is a name of the occupation),
    'alias' (the title is an everyday title from esco_roles.aliases(), F16: counted only as a whole name, never searched by unconfirmed) or 'words'
    (top words such as head, VP and director are one level: 'Head of Sales' is the name 'sales director', as 'words'); 'lang' is the language of the name that fitted ('en' for English). Options under MIN_SCORE are left out. [] when nothing fits, or when
    the title is only level words ('Senior')."""
    index = _index()
    words = _clean(title, index)
    level = index["level"]
    if not words or all(w in level for w in words):
        return []
    weight = [0.5 if w in level else 1.0 for w in words]
    top = bool(set(words) & index["top"]) or esco_roles._top(str(title))
    exact = " ".join(words)
    # NAMES4 (F17 review 3): a top word (director, head, VP) is part of the job, not only its level: 'Senior Finance Director' -> 'finance director'
    core_words = [w for w in words if not (w in level and w not in index["top"])]
    core = " ".join(core_words) if len(core_words) < len(words) and exact not in index["named"] else ""
    core_stems = [_stem(w) for w in core_words]   # a title that is a name itself keeps that reading     # F17: the title without its level words ('Junior Business Analyst' -> the name 'business analyst')
    rows = index["rows"]
    top_words = index["top"]
    stems = [_stem(w) for w in words]
    near = set()
    for w, s in zip(words, stems):
        if w in level:
            continue                                 # a name is found through the job's own words; a level word alone is never a match
        for x in s:
            near |= index["by_stem"].get(x, set())
        if len(w) >= TAIL:
            near |= index["by_tail"].get(w[-TAIL:], set())
    core_own = set()                                 # F17: codes whose preferred name is the title without its level words
    found = {}                                       # esco code -> (score, how, label, role, isco, lang)
    for i in near:
        joined, lw, lstems, isco, code, role, label, pref, lang = rows[i]
        if joined == exact:
            score = 1.0 if pref else ALIAS if len(lw) > 1 or (lang == ALIAS_LANG and joined in index["claimed"]) else ONE_WORD_ALIAS
            how = "exact" if score > ONE_WORD_ALIAS else "words"      # a one-word alias is not proof enough to search by it unconfirmed
        else:
            hit_t = [max(_same(w, s, x, xs) for x, xs in zip(lw, lstems)) for w, s in zip(words, stems)]
            hit_l = sum(max(_same(w, s, x, xs) for w, s in zip(words, stems)) for x, xs in zip(lw, lstems))
            whole = len(lw) == len(words) and hit_l == len(lw) and all(h == 1.0 for h in hit_t)      # the same name in its plural or singular form
            ranked_same = False                      # F16: 'Head of Sales' and 'VP Sales' are the name 'sales director' (top words are one level)
            if not whole and len(lw) == len(words) and lang != ALIAS_LANG:      # never on an alias: 'Head of Finance' is not O*NET's 'Finance VP' (CEO)
                ranked_same = all(max(_same(w, s, x, xs, top_words) for x, xs in zip(lw, lstems)) == 1.0 for w, s in zip(words, stems)) and \
                    sum(max(_same(w, s, x, xs, top_words) for w, s in zip(words, stems)) for x, xs in zip(lw, lstems)) == len(lw)
            # NAMES4 (F17 review 4): the core is matched by word forms, as a whole title is ('Junior Entwicklerin' is the name 'Entwickler')
            core_hit = bool(core) and (joined == core or (len(lw) == len(core_words) and all(
                _same(w, s, x, xs) == 1.0 for w, s, x, xs in zip(core_words, core_stems, lw, lstems))))
            # NAMES4 (F17 review 1, 2): with a level word, a one-word name counts in full only when it is an English preferred name that IS
            # that word ('night auditor' shrank to 'auditor' when its shift word was taken out), or an everyday title the editorial list
            # claims; any other one-word alias is never support for a part of a title (F16), and a shrunk name is read as a part match.
            # Preferred or not, in any language that writes it so: German 'Manager' (1120) is the reading of 'Senior Manager' (re-review).
            if core_hit and len(lw) == 1 and not ((lang != ALIAS_LANG and label.casefold() == joined)
                                                  or (lang == ALIAS_LANG and joined in index["claimed"])):
                core_hit = False
            if whole or ranked_same:
                score = 1.0 if pref else ALIAS if len(lw) > 1 or (lang == ALIAS_LANG and joined in index["claimed"]) else ONE_WORD_ALIAS   # review 4: a claimed title in another form
                how = "exact" if score > ONE_WORD_ALIAS and whole else "words"
            elif core_hit:
                score, how = (1.0 if pref else ALIAS if len(lw) > 1 or (lang == ALIAS_LANG and joined in index["claimed"]) else ONE_WORD_ALIAS) * LEVEL_KEEP, "words"
                if pref and len(lw) > 1:
                    core_own.add(code)
            elif lang == ALIAS_LANG:
                continue                             # F16: an everyday title counts only as a whole name, never as support for a part of one
            elif not any(h and wt == 1.0 for h, wt in zip(hit_t, weight)):
                continue                             # a level word alone ('Senior') is not a match
            else:
                score, how = ALIAS * (sum(wt * h for h, wt in zip(hit_t, weight)) / sum(weight)) * (hit_l / len(lw)), "words"
        if lang == ALIAS_LANG and how == "exact":
            how = "alias"                            # F16: an everyday title proposes the occupation; the person confirms before a code search
        if top and words != [w for w in words if w not in level]:
            score *= 1.25 if isco.startswith("1") else 0.8
        # for one occupation an exact name beats any partial one, whatever their scores: a two-word name in another language ('director (de)
        # marketing', its joining word left out) must not outrank the exact English 'Head of Marketing' through the top-word equivalence
        if score >= MIN_SCORE and (how == "exact", score) > (found.get(code, (0, ""))[1] == "exact", found.get(code, (0, ""))[0]):
            found[code] = (score, how, label, role, isco, lang)
    if not found:
        return []
    groups = collections.defaultdict(list)
    for code, (score, how, label, role, isco, lang) in found.items():
        groups[isco].append((score, code, how, label, role, lang))
    support = {}
    for g, v in groups.items():
        best = sorted((c[0] for c in v), reverse=True)[:GROUP_TOP]
        support[g] = best[0] + SUPPORT * sum(best[1:])
    own = {g for g, v in groups.items() if any(c[0] >= 1.0 and c[2] == "exact" for c in v)}
    own |= {found[c][4] for c in core_own if c in found}      # F17: 'Senior Business Analyst' is that name's own group too     # the title is an occupation's own name: that group first
    ranked = sorted(groups, key=lambda g: (g not in own, -support[g], g))
    lift = None
    said_support = [w for w in words if w in index["support"]]
    if core and said_support and ranked and ranked[0] not in index["with_support"] and not esco_roles._senior_any(core):      # an assistant manager is a deputy, not a support grade
        # F17: 'Assistant comptable': the field's own group has no assistant name, a group that shares the field's name and has one is the support grade
        per_word = [{rows[i][3] for x in s for i in index["by_stem"].get(x, ())} for w, s in zip(words, stems) if w in core.split()]
        field = set.intersection(*per_word) if per_word else set()      # the groups that hold a name with every word of the field
        near_support = [g for g in ranked[1:] if g in field and g in index["with_support"] and g[:1] in "34" and g[:1] > ranked[0][:1]]      # the support grade: associate professionals or clerks, below the field's own group
        if near_support:
            moved = near_support[0]
            ranked = [moved] + [g for g in ranked if g != moved]
            own.add(moved)
            lift = moved
    out = []
    for isco in ranked:
        score, code, how, label, role, lang = max(groups[isco], key=lambda c: (c[0], c[2] == "exact", c[5] == "en", -len(c[3]), c[1]))
        out.append({"esco_code": code, "role": role, "isco": isco, "label": label, "score": round(score, 3), "how": how, "lang": lang})
    if lift and len(out) > 1:                 # the support group takes the score of the field's group it replaces (the same name is the evidence), never 'exact'
        out[0]["score"], out[0]["how"] = max(out[0]["score"], out[1]["score"]), "words"
    beaten = [out[1]] if lift and len(out) > 1 else []     # the field's group the support group replaced is no peer; below: tied options the label rule decided against: no longer peers
    first = out[0]       # F17: the same name under two unit groups with the same score is a tie, seen whatever `limit` is; both stay, in the order of the ranking
    tied = [o for o in out if o["score"] == first["score"] and o["how"] == first["how"] and o["how"] in ("exact", "alias")]
    if len(tied) > 1:
        mine = set(words) - level
        said = {id(o): len(mine & set(_words(o["role"]))) / max(1, len(mine)) for o in tied}      # F17: the group whose own label holds all of the title's words wins the tie
        best = max(said.values())
        winners = [o for o in tied if said[id(o)] == best] if best == 1.0 else tied     # only a label that holds ALL the title's words decides; part of them is no evidence
        if len(winners) < len(tied):
            rest = [o for o in out if o not in winners and not (o in tied)]
            out = winners + [o for o in tied if o not in winners] + rest
            beaten = [o for o in tied if o not in winners]
            tied = winners
        if len(tied) > 1:
            for o in tied:
                o["how"] = "tie"
    claim = esco_roles.claims().get(exact)       # an editorial claim is a decision: the claimed occupation's group first, the others no peers
    if claim:
        mine = [o for o in out if o["esco_code"] == claim]
        if mine:
            beaten = [o for o in out if o not in mine]
            out = mine + [o for o in out if o not in mine]
    peers = [o for o in out if o["score"] == out[0]["score"] and o not in beaten]       # Seat 39: equal weight, whatever the kind of name, is 'not sure'; the screen reads these two fields
    for o in out:
        o["ambiguous"] = len(peers) > 1 and o in peers
        o["candidates"] = [p["isco"] for p in peers] if o["ambiguous"] else []
    return out[:max(0, int(limit))]



def _support():
    """The words that say 'assistant' in any language (packs/role_levels.json support_words): a level word that marks the support grade of a field."""
    return frozenset(str(w).casefold() for w in esco_roles._read(esco_roles.LEVELS).get("support_words", []))


def _pack():
    return esco_roles._read(PACK)


def codes(esco_codes):
    """The codes the sources search by, for confirmed ESCO occupations: {"uris": [ESCO URIs], "se_groups": [JobSearch occupation-group ids],
    "se_names": [JobSearch occupation-name ids], "se_group_labels": {group id: Swedish label}}; empty for occupations the pack does not hold."""
    roles = _pack().get("roles") or {}
    out = {"uris": [], "se_groups": [], "se_names": []}
    for c in esco_codes or ():
        row = roles.get(str(c)) or {}
        if row.get("uri"):
            out["uris"].append(row["uri"])
        se = row.get("se") or {}
        out["se_groups"] += se.get("groups") or []
        out["se_names"] += se.get("names") or []
    out = {k: list(dict.fromkeys(v)) for k, v in out.items()}
    out["se_group_labels"] = {g: group_label(g)[1] for g in out["se_groups"] if group_label(g)[1]}
    out["eu_groups"] = eu_groups(esco_codes)
    return out


_BY_CODE = {}


def label_of(esco_code, lang=None):
    """The name of an ESCO occupation in the registry ('' when unknown): English, or its preferred name in `lang` when the names pack holds one
    (any language of packs/esco_role_names.json; English otherwise). What 'found by' and the move cards show."""
    reg = esco_roles.load()
    if _BY_CODE.get("_n") != (id(reg), len(reg)):
        _BY_CODE.clear()
        _BY_CODE.update({str(r.get("esco_code")): r for r in reg if r.get("esco_code")})
        _BY_CODE["_n"] = (id(reg), len(reg))
    r = _BY_CODE.get(str(esco_code))
    if not r:
        return ""
    short = str(lang or "").split("-")[0].casefold()
    if short and short != "en":
        got = esco_roles._other(r, langs=(short,)).get(short)
        if got:
            return got[0]
    return str(r.get("role") or "")


def eu_groups(esco_codes):
    """The ISCO-08 unit groups of the person's ESCO occupations, for EURES: [{"isco", "uris": [every ESCO occupation address of that unit group],
    "label": the person's occupations in it, by name}], one per group, in the person's order. The whole group is asked, not the one code: measured
    live on 30 Nov 2026, the national services code one job to different occupations of the same group, and one code alone found 0% to 100% of its
    group's adverts (CV3, tests/test_eures_by_code.py). Codes the registry does not hold give nothing."""
    roles = _pack().get("roles") or {}
    groups, names = collections.defaultdict(list), collections.defaultdict(list)
    for c in esco_codes or ():
        c = str(c)
        if not (roles.get(c) or {}).get("uri"):
            continue
        isco = c.split(".")[0]
        if c not in groups[isco]:
            groups[isco].append(c)
        name = label_of(c) or c
        if name not in names[isco]:
            names[isco].append(name)
    out = []
    for isco, own in groups.items():
        uris = [r["uri"] for code, r in roles.items() if r.get("uri") and code.split(".")[0] == isco]
        out.append({"isco": isco, "uris": list(dict.fromkeys(uris)), "label": ", ".join(names[isco]), "codes": own,
                    "own": list(dict.fromkeys(roles[c]["uri"] for c in own))})
    return out


def roles_without_codes(role_titles, esco_codes):
    """The titles whose first reading (resolve) is in no ISCO unit group of the person's ESCO codes: what a source that is asked by code must
    still ask by words, so a role with no code (no sure reading, or an occupation with no address) is never left out. Only the first reading
    counts: another role's code among a title's lower readings ('engine test engineer' reads 3115 first, 2149 third) does not search it
    (narrow Opus review of f0063286). A person who confirmed a lower reading gets one extra word search, never a lost role."""
    groups = {str(c).split(".")[0] for c in esco_codes or ()}
    out = []
    for t in role_titles or ():
        if not str(t).strip():
            continue
        first = resolve(str(t), 1)
        if not first or first[0]["isco"] not in groups:
            out.append(t)
    return out


def group_label(concept_id):
    """(SSYK code, Swedish label) of a JobSearch occupation-group id, ('', '') when unknown: what the person is shown next to a code search."""
    got = (_pack().get("se_groups") or {}).get(str(concept_id))
    return (str(got[0]), str(got[1])) if isinstance(got, list) and len(got) == 2 else ("", "")


MARKET_SURE = 0.8             # names only for a title that IS a name of its occupation (exact or alias); a word match may be another job
MARKET_NAMES = 5             # names offered per CV title (FABLE-CV F3: the 3 to 5 most used names of its occupation)


def market_names(title, languages=(), limit=MARKET_NAMES):
    """FABLE-CV F3: the names a market uses for the occupation a CV title resolves to, so a 'Stay' search is not only the one employer's wording
    the CV holds: the occupation's own name first, then its other names (English, and the `languages` of the person's markets the names pack holds),
    at the CV title's level (no director's name for a manager's title, no trainee's name for a plain one). The title itself is never repeated.
    [] when the title names no occupation. Only proposes: each name is shown as 'suggested' and becomes a search word only when the person adds it."""
    opts = resolve(title, 1)
    if not opts or opts[0]["score"] < MARKET_SURE:
        return []                             # Opus review: a weak match names another job (a senior title resolved to a different group by one shared word): no names then
    role = str(opts[0]["role"])
    typed = " ".join(str(title).split()).casefold()
    top_ok, senior_ok, junior_ok = esco_roles._top(str(title)), esco_roles._senior_any(str(title)), esco_roles._junior_any(str(title))
    out, seen = [], {typed}
    for n in [role] + esco_roles.synonyms(role)[:2] + esco_roles.market_titles(role, list(languages or ())) + esco_roles.synonyms(role):
        n = " ".join(str(n).split())
        k = n.casefold()
        if not n or k in seen or (not top_ok and esco_roles._top(n)) or (not senior_ok and esco_roles._senior_any(n)) \
                or (not junior_ok and esco_roles._junior_any(n)):
            continue
        seen.add(k)
        out.append(n)
        if len(out) >= max(0, int(limit)):
            break
    return out


def for_titles(role_titles, limit=LIMIT):
    """One proposal per title the CV or the person gave: [{"title", "options": resolve(title)}], titles with no option left out. The first option of each
    is what Job Finder proposes; the person confirms or picks another with one click."""
    out, seen = [], set()
    for t in role_titles or ():
        t = str(t or "").strip()
        if not t or t.casefold() in seen:
            continue
        seen.add(t.casefold())
        opts = resolve(t, limit)
        if opts:
            out.append({"title": t, "options": opts})
    return out


def _sure(title, opts, allowed):
    """Is the first option certain enough to search by before the person confirms it? Only when the title is that occupation's own name in English or
    in one of the person's languages (a word means another job in another language: Swedish 'chef' is a manager), the title is not one generic word
    (manager, officer ...), no other option is as exact, and a one-word title has no other reading in another ISCO major group."""
    if not opts:
        return False
    best, index = opts[0], _index()
    if best["how"] != "exact" or best["lang"] not in allowed:
        return False
    content = [w for w in _clean(title, index) if w not in index["level"]]
    if len(content) == 1 and content[0] in index["generic"]:
        return False
    for o in opts[1:]:
        if o["score"] >= best["score"]:
            return False
        if len(content) == 1 and o["score"] >= ONE_WORD_ALIAS and o["isco"][:1] != best["isco"][:1]:
            return False
    return True


def proposed(role_titles, languages=()):
    """The ESCO codes Job Finder proposes for a list of titles, used until the person confirms their own: the first option of a title only when it is
    sure (_sure: an exact name in English or in `languages`, unambiguous), because an unconfirmed guess must not steer a search; each code once."""
    allowed = {"en"} | {str(x).split("-")[0].casefold() for x in languages or () if x}
    return list(dict.fromkeys(p["options"][0]["esco_code"] for p in for_titles(role_titles) if _sure(p["title"], p["options"], allowed)))


def known_codes(esco_codes):
    """The given codes that the registry holds, each once, in order (what a save keeps: a code typed by hand or from an old pack is dropped)."""
    have = {str(r.get("esco_code")) for r in esco_roles.load()}
    return list(dict.fromkeys(str(c) for c in esco_codes or () if str(c) in have))


def _role_key(roles):
    return sorted({str(r).strip().casefold() for r in roles or () if str(r).strip()})


def for_search(cfg):
    """The occupations a search asks by code: the ones the person confirmed (config 'occupations', a list of ESCO codes; an empty list means they
    want none) while the target roles are the ones they were confirmed for (config 'occupations_for'); else the ones proposed from the target roles
    in English and the profile's own language. A change of roles makes an old confirmation of codes lapse, so a new direction is never searched with old codes; a saved empty list (no code search) never lapses."""
    cfg = cfg or {}
    roles = cfg.get("target_roles") or []
    if isinstance(cfg.get("occupations"), list) and not cfg["occupations"]:
        return []                      # a saved "no code search" is the person's choice: no edit of roles or titles turns it back on; only they do
    if isinstance(cfg.get("occupations"), list) and _role_key(cfg.get("occupations_for")) == _role_key(roles):
        return known_codes(cfg["occupations"])
    profile = cfg.get("profile")
    return proposed(roles, [(profile.get("ui_language") if isinstance(profile, dict) else "") or ""])
