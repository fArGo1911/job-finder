"""Read a job title once (scoring step S2). A title is not a string to search: it is level words, a head noun (the job), field words (what kind of that job)
and tags that say nothing about the job (place, "m/f/d", "Band 5", "(Saturdays)", text after " - "). Every rule that needs to know about a title reads this
result; none searches the string again. Pure: no user, no CV, no advert text, no file except the word lists in packs/role_words.json ("title_words" and
"level_classes") and the country lists read through jf/profile/countries (a country is a place, CV7). Place words that are only places for one search are passed in by the caller."""
import unicodedata
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)?", re.UNICODE)
_GENDER = re.compile(r"\(?\s*\b[mwfdxi]\s*/\s*[mwfdxi](?:\s*/\s*[mwfdxi])?\b\s*\)?", re.I)      # m/f/d, m/w/d, w/m/x, d/m/w, (m/f)
_BAND = re.compile(r"\bband\s*\d+\w?\b", re.I)
_DASH = re.compile(r"\s[-–—]\s|\s[-–—]$|^[-–—]\s|\s*,\s+|\s*\|\s*")       # CV5: 'Country IT Director | CPG & Retail |': a bar ends the job too
_BRACKET = re.compile(r"[(\[]([^()\[\]]*)[)\]]")
_PAY = re.compile(r"[£$€]\s*\d[\d.,]*\s*(?:k\b|(?:per|a|an|/)\s*\w+)?|\b\d[\d.,]*\s*(?:k\s*)?(?:per|a|an|/)\s*(?:hour|hr|h|day|week|month|year|annum)\b|\bper\s+(?:hour|hr|day|week|month|year|annum)\b", re.I)    # £12.60 per hour, 30k a year: pay is not part of the job
_REPORTS_TO = re.compile(r"\s+(?:reporting\s+)?to\s+the\s+\S.*$", re.I)                           # '... to the CEO', '... reporting to the Board'
_JOIN = re.compile(r"\b(co)-(?=[a-z])", re.I)                                                    # Co-ordinator is Coordinator


class Title(NamedTuple):
    level: tuple            # level words as written ("senior", "staff", "head"); the head noun itself is never in it
    head: str               # the job: the last content word; "" if the title has no words
    fields: tuple           # words that say which kind of that job ("operations" in "Operations Manager")
    scope: tuple            # "group", "global" ...: how wide the job is, not what it is
    dropped: tuple          # tags taken out (lower case): "band 5", "m/f/d", "(saturdays)", the text after " - ", a place


@lru_cache(maxsize=1)
def _raw_pack():
    try:
        with open(Path(__file__).resolve().parent.parent / "packs" / "role_words.json", encoding="utf-8-sig") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    return d if isinstance(d, dict) else {}


def _per_language(x):
    """A pack list kept per language ({"en": [...], "sv": [...], "_about": "..."}) as one list of its words; a plain list stays as it is."""
    if isinstance(x, dict):
        return [w for k, ws in x.items() if not str(k).startswith("_") and isinstance(ws, (list, tuple)) for w in ws]
    return x


@lru_cache(maxsize=1)
def _pack():
    d = _raw_pack()
    tw =d.get("title_words") if isinstance(d.get("title_words"), dict) else {}
    lc = d.get("level_classes") if isinstance(d.get("level_classes"), dict) else {}
    low = lambda x: frozenset(str(w).lower() for w in (x or []) if str(w).strip())
    level = low(lc.get("low")) | low(lc.get("senior")) | low(lc.get("top")) | low(tw.get("level_extra"))
    rn = d.get("role_nouns") if isinstance(d.get("role_nouns"), dict) else {}
    mg = [frozenset(str(w).lower() for w in g if str(w).strip()) for g in (tw.get("modifier_groups") or []) if isinstance(g, (list, tuple))]
    ff = tw.get("function_fields") if isinstance(tw.get("function_fields"), dict) else {}
    fg = [frozenset(str(w).lower() for ws in g.values() if isinstance(ws, (list, tuple)) for w in ws if str(w).strip())
          for k, g in ff.items() if not k.startswith("_") and isinstance(g, dict)]
    top = low(lc.get("top"))
    lad = {}
    for rung, ws in (tw.get("ladder") or {}).items():
        try:
            for w in ws:
                lad[str(w).lower()] = int(rung)
        except (TypeError, ValueError):
            pass
    ob = {str(k).lower(): frozenset(str(x).lower() for x in v) for k, v in (tw.get("only_before") or {}).items() if isinstance(v, (list, tuple))}
    ne = [re.escape(str(x).lower()) for x in (tw.get("no_experience") or []) if str(x).strip()]
    abbr = sorted(((str(k).lower(), str(v)) for k, v in (tw.get("abbreviations") or {}).items() if str(k).strip()), key=lambda kv: -len(kv[0]))
    abbr_rx = re.compile(r"(?<!\w)(" + "|".join(re.escape(k) for k, _ in abbr) + r")(?!\w)", re.I) if abbr else None
    suffixes = [(str(a), str(b)) for a, b in (tw.get("plural_suffixes") or []) if str(a)]
    return {"abbr": dict(abbr), "abbr_rx": abbr_rx, "suffixes": suffixes, "place_split": low(tw.get("place_split_words")), "free": low(tw.get("free_words")), "no_field": low(_per_language(tw.get("no_field_words"))), "place_suffixes": low(tw.get("place_suffixes")), "field_words": low(tw.get("field_words")), "degrees": low(tw.get("degree_words")), "numbers": low(tw.get("number_words")), "groupwords": frozenset(w for g in (d.get("groups") or []) if isinstance(g, dict) for w in (str(x).lower() for x in g.get("words", []))), "noexp": re.compile(r"(?i)(?<!\w)(?:" + "|".join(ne) + r")(?!\w)") if ne else None, "ladder": lad, "only_before": ob, "top": top, "default_head": str(tw.get("default_head") or ""), "split": low(tw.get("split_words")) or frozenset({"of", "for"}), "mgroups": mg, "fgroups": fg,"nouns": low(rn.get("specific")) | low(rn.get("generic")), "generic_nouns": low(rn.get("generic")), "level": level, "scope": low(tw.get("scope")), "place": low(tw.get("place_tags")), "tail": low(tw.get("tail_tags")),
            "days": low(tw.get("days")), "skip": low(tw.get("skip")), "stated_labels": tuple(str(x).lower() for x in (tw.get("stated_labels") or []) if str(x).strip()), "title_nouns": low(tw.get("title_nouns")) | frozenset(w for g in (d.get("groups") or []) if isinstance(g, dict) for w in (str(x).lower() for x in g.get("also", [])))}


def stated_labels():
    """The words that label a line naming the role the person is after ("Target role: ..."; packs/role_words.json title_words.stated_labels)."""
    return _pack()["stated_labels"]


def title_nouns():
    """Job nouns of other languages (packs/role_words.json title_words.title_nouns and the 'also' words of the synonym groups). Used ONLY to recognise a title
    the person's CV states on its first lines (jf/rolephrase.py); the title reader and the scorer never read this list (R39-1)."""
    return _pack()["title_nouns"]


def join_prefixes(text):
    """'Co-ordinator' is 'Coordinator' (a hyphen after 'co' only)."""
    return _JOIN.sub(lambda m: m.group(1), text or "")


def expand_abbreviations(text):
    """'L&D', 'HCA', 'Sr.', 'Usk' written in full (packs/role_words.json title_words.abbreviations), so a title and a role typed either way read the same."""
    p = _pack()
    if not p["abbr_rx"]:
        return text or ""
    return p["abbr_rx"].sub(lambda m: p["abbr"].get(m.group(1).lower(), m.group(1)), text or "")


def singular_forms(word):
    """The other shapes a plural or definite noun may have lost a suffix to (packs/role_words.json title_words.plural_suffixes, per language): 'undersköterskor' gives 'undersköterska'. Never the word itself."""
    w = str(word or "").lower()
    out = []
    for suf, rep in _pack()["suffixes"]:
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            v = w[: -len(suf)] + rep
            if v != w and v not in out:
                out.append(v)
    return out


def free_words():
    """Words of a title that only place or time the job (a shift, a pay word, 'bank'): they never make it another job (packs/role_words.json title_words.free_words)."""
    return _pack()["free"]


def no_field_words():
    """Words that name no kind of work even inside a job title (packs/role_words.json title_words.no_field_words): the team of a Team Assistant is no field.
    MATCH-TRUST: a common advert word of another typed role ('operations' of an Operations Director) still names the person's work; these never do."""
    return _pack()["no_field"]


def place_suffixes():
    """Endings of a word that names a place of work, not a kind of job (packs/role_words.json title_words.place_suffixes): -mottagning, -avdelning, -vägen."""
    return _pack()["place_suffixes"]


def field_words():
    """Short words that are a field of their own (packs/role_words.json title_words.field_words): 'IT', 'HR'."""
    return _pack()["field_words"]


def _words(text):
    return [w.lower() for w in _WORD.findall(join_prefixes(text))]


def _country(word):
    """CV7: a country name in a title (jf/profile/countries.code_any: the pack's countries and the EU/EEA list, never a namesake word). Never raises."""
    from jf.profile import countries                       # here, not at the top: jf.profile reads titles
    return bool(countries.code_any(word))


def read_title(title, places=()):
    """Title(level, head, fields, scope, dropped). `places` are the place names of this search (they are tags, not fields). Never raises."""
    p = _pack()
    text = expand_abbreviations(unicodedata.normalize("NFC", str(title or "")))      # a letter made of o + a combining accent is the same title as the one-piece letter
    dropped = []

    def drop(s):
        s = " ".join(s.split()).lower()
        if s:
            dropped.append(s)

    for m in _PAY.finditer(text):
        drop(m.group(0))
    text = _PAY.sub(" ", text)
    for m in _GENDER.finditer(text):
        drop(re.sub(r"[()\s]", "", m.group(0)))
    text = _GENDER.sub(" ", text)
    m = _REPORTS_TO.search(text)                            # CV5: 'Executive Assistant to the CEO': who the job reports to, not what it is
    bosses = executive_short_forms() | p["top"] | _executive_pack()["president"] | {g.split()[0] for g in _executive_pack()["general"] if g.split()} | {"board"}
    if m and any(w in bosses or w.rstrip("s") in bosses for w in _words(m.group(0).split("the", 1)[1])):      # CV6: a title like "Planner to the Deaf" keeps its words: only a title naming an executive, a director, a head or the board (any word after the, plurals too) is a boss
        drop(m.group(0))
        text = text[:m.start()]
    for m in _BAND.finditer(text):
        drop(m.group(0))
    text = _BAND.sub(" ", text)
    extra = []
    m = _DASH.search(text)                                  # "Customer Assistant - Scanning": what follows the dash is a team or a site, not the job
    tail = ""
    if m:
        tail, text = text[m.end():], text[:m.start()]
    place_rx = [re.compile(r"(?<!\w)" + re.escape(str(x).lower()) + r"(?!\w)") for x in (places or ()) if str(x).strip()]

    def tag(chunk):
        c = " ".join(_words(chunk))
        if not c:
            return True
        return all(w in p["days"] or w in p["place"] for w in c.split()) or any(r.fullmatch(c) for r in place_rx)

    def bracket(m):
        inner = m.group(1)
        if tag(inner):
            drop(inner)
        else:
            extra.append(inner)                              # "(Python)", "(MEP)": field words of the job, after the head
        return " "
    while tail and tag(text):                                # CV6: 'Remote | VP Sales': a part before the bar that is only place or tags is not the job; the part after it is
        drop(text)
        text, tail = tail, ""
        m = _DASH.search(text)
        if m:
            tail, text = text[m.end():], text[:m.start()]
    tail = _BRACKET.sub(lambda m: (drop(m.group(1)), " ")[1], tail)
    drop(tail)
    text = _BRACKET.sub(bracket, text)
    low = text.lower()
    for r in place_rx:
        for m in r.finditer(low):
            drop(m.group(0))
        low = r.sub(" ", low)
    words = []
    raw = _words(low)
    land = set()                                            # CV7 review: 'Director of United Kingdom': a country of two or three words, longest first
    for n in (3, 2):
        for i in range(len(raw) - n + 1):
            if not land & set(range(i, i + n)) and _country(" ".join(raw[i:i + n])):
                land |= set(range(i, i + n))
    for i, w in enumerate(raw):
        if i in land:
            drop(w)
            continue
        if words and w in p["place_split"] and (any(x in p["nouns"] or x in p["level"] for x in words) or not any(x in p["nouns"] for x in raw[i + 1:])):
            # CV5: '... Sales at atNorth', 'Head of Partnerships at Example Group': what follows at, till or hos is where, not what kind (after the job)
            # CV6: not when no word before it is a job word and a job noun follows: 'Work at Home Customer Service Representative' is one name
            drop(" ".join(raw[i + 1:]))
            break
        if w in p["place"] or w in p["days"] or w in p["tail"] or w.isdigit() or _country(w):          # CV5: 'Sales Lead 1': a number is no job; CV7: 'Sales Director Sweden': a country is where, never the job
            drop(w)
        elif w not in p["skip"]:
            words.append(w)
    while words and words[-1] in p["split"]:               # CV7: 'head of EMEA', 'Director for Ireland': the place after of / for is gone, so the of is no job; the rank is
        words.pop()
    if not words:
        return Title((), "", (), (), tuple(dropped))
    left, right = words, []
    for i, w in enumerate(words):                           # "Head of X", "Y of Z": split at the first of / for that has words on both sides
        if w in p["split"] and 0 < i < len(words) - 1:
            left, right = words[:i], words[i + 1:]
            if w in p["place_split"] and not all(x in p["level"] or x in p["scope"] for x in left):      # "Undersköterska till Attendo Lundby Park": what follows till/hos/at is where, not what kind
                drop(" ".join(right))
                right = []
            break
    level, scope, fields = [], [], []
    front = []
    if right and len(left) > 1 and left[-1] in p["top"] and p["ladder"].get(left[-1]) == 4 and not all(w in p["level"] or w in p["scope"] for w in left):
        front, left = left[:-1], left[-1:]                  # CV5: "Commercial Head of Operational Technology": the words before Head are fields of the job after "of"
    if right and all(w in p["level"] or w in p["scope"] for w in left):      # the noun after "of" is the job: "Global Head of Customer Success"
        for w in front:
            (scope if w in p["scope"] else level if w in p["level"] else fields).append(w)
        for w in left:
            (scope if w in p["scope"] else level).append(w)
        head, rest = right[-1], right[:-1]
        for w in rest:
            (scope if w in p["scope"] else fields).append(w)
        fields.extend(_clean(extra, p))
        return Title(tuple(level), head, tuple(fields), tuple(scope), tuple(dropped))
    head_at = len(left) - 1                                  # "Y of Z": the job is the noun before "of"; what follows says the field
    for i, w in enumerate(left + right):
        if i == head_at:
            continue
        if w in p["scope"]:
            scope.append(w)
        elif w in p["level"] and i < head_at:
            level.append(w)
        else:
            fields.append(w)
    fields.extend(_clean(extra, p))
    return Title(tuple(level), left[-1], tuple(fields), tuple(scope), tuple(dropped))


class Executive(NamedTuple):
    general: bool           # runs a whole business or market (CEO, VD, COO, general manager), of no one function
    fields: tuple           # the function it leads (commercial, sales, technology), lower case, English for a Swedish compound
    front: tuple = ()       # words in front of a general title ('Hotel General Manager'): what it is the head of, charged when the person's words do not name them
    serves: bool = False    # the executive word names the boss, not the job ('Assistant to the CEO', 'President of the Board', 'Chief of Staff'): general and fields mean nothing


@lru_cache(maxsize=1)
def _executive_pack():
    tw = _raw_pack().get("title_words")
    d = tw.get("top_titles") if isinstance(tw, dict) else None
    d = d if isinstance(d, dict) else {}
    low = lambda x: tuple(str(w).lower() for w in (x if isinstance(x, (list, tuple)) else []) if str(w).strip())
    fd = d.get("fields") if isinstance(d.get("fields"), dict) else {}
    sh = d.get("short") if isinstance(d.get("short"), dict) else {}
    co = low(d.get("chief_officer"))
    short = {str(k).lower(): str(v) for k, v in sh.items() if str(k).strip()}
    return {"chief": co[0] if len(co) == 2 else "", "officer": co[1] if len(co) == 2 else "", "president": frozenset(low(d.get("president"))), "alone": frozenset(low(d.get("alone"))),
            "general": low(d.get("general")), "general_fields": frozenset(low(d.get("general_fields"))),
            "fields": {str(k).lower(): low(v) for k, v in fd.items()}, "not_with": frozenset(low(d.get("not_with"))), "not_after": frozenset(low(d.get("not_after"))),
            "short": short, "short_rx": re.compile(r"(?<!\w)(" + "|".join(re.escape(k) for k in sorted(short, key=len, reverse=True)) + r")(?!\w)", re.I) if short else None}


def executive_short_forms():
    """The executive short forms (CEO, COO, VD ...: packs/role_words.json top_titles.short), lower case."""
    return frozenset(_executive_pack()["short"])


_EXEC_SPLIT = re.compile(r"\s+[-–—|]\s+|\s*[,|()\[\]/]\s*|\s+[-–—]$")


def executive(title):
    """Executive(general, fields, front) when the title is a leadership title at the top of some work (packs/role_words.json title_words.top_titles):
    'CEO Lifeplan', 'VD till Stockholmshem', 'COO, New Venture', 'Chief Commercial Officer', 'SVP, International Sales', 'Försäljningschef'; else None.
    Only the first part of the title counts (before a dash, comma, slash, bar or bracket: what follows names the employer or the team), except the
    field of a bare 'VP' ('VP, Sales', 'VP - Sales'). A bare VP, SVP or Vice President with no field is a rank many banks give, not an executive: None.
    Never the job of someone who works for the executive or the board ('Assistant to the CEO', 'President of the Board'), and never a title whose
    job noun follows the executive word ('CIO Advisory Consultant'). The short forms (CEO, VD) are written in full here only: the title reader keeps
    them, so the level ladder never reads an assistant to the CEO as a chief. Never raises."""
    try:
        ex = _executive(title, False)
        if ex is None:
            ex = _executive(title, True)
            return ex._replace(serves=True) if ex is not None and _names_the_boss(title) else None
        return ex
    except (TypeError, ValueError, AttributeError, re.error):
        return None


def _names_the_boss(title):
    """True when the title holds a word that makes it someone else's job (assistant, board, staff: top_titles.not_with) or names the executive
    after 'to', 'of', 'till' ('Assistant to the CEO', 'Chief of Staff to the CEO'); not for a title the strict reading only passed over."""
    e = _executive_pack()
    ws = [w.lower() for w in re.findall(r"[^\W_]+", unicodedata.normalize("NFC", str(title or "")))]
    heads = {e["chief"]} | set(e["president"]) | set(e["short"]) | {g.split()[0] for g in e["general"] if g.split()}
    if any(w in e["not_with"] for w in ws):
        return True
    return any(w in e["not_after"] and (ws[i + 1] in heads or (i + 2 < len(ws) and ws[i + 2] in heads)) for i, w in enumerate(ws[:-1]))


def _executive(title, lax):
    """executive() with lax=True: the words that make it someone else's job are ignored, so the caller can tell 'an executive word, but not the job'."""
    p, e = _pack(), _executive_pack()
    text = join_prefixes(unicodedata.normalize("NFC", str(title or "")))
    if e["short_rx"]:
        text = e["short_rx"].sub(lambda m: e["short"].get(m.group(1).lower(), m.group(1)), text)
    text = _PAY.sub(" ", expand_abbreviations(text))
    chunks = [c for c in _EXEC_SPLIT.split(text) if c and c.strip()]
    if not chunks:
        return None
    ws = [w.lower() for w in re.findall(r"[^\W_]+(?:-[^\W_]+)*", text if lax else chunks[0])]      # lax: the boss may be named in brackets ('Executive Assistant (CEO)')
    if not ws or (not lax and any(w in e["not_with"] for w in ws)):
        return None

    def after_boss(i):
        return not lax and i > 0 and ws[i - 1] in e["not_after"]

    def content(xs):
        return tuple(w for w in xs if w not in p["skip"] and w not in p["split"] and w not in p["level"] and w not in p["scope"] and w not in p["free"]
                     and w not in p["place"] and not any(c.isdigit() for c in w))

    def a_job_after(j):
        return not lax and any(w in p["nouns"] for w in ws[j:])                 # 'CIO Advisory Consultant': the job is the consultant
    line = " ".join(ws)
    for i, w in enumerate(ws):                                        # chief X officer: X is the field; chief executive / operating officer runs the whole
        if e["chief"] and w == e["chief"] and e["officer"] in ws[i + 1:i + 4] and not after_boss(i):
            j = ws.index(e["officer"], i + 1)
            if a_job_after(j + 1):
                return None
            mid = content(ws[i + 1:j])
            return Executive(True, ()) if not mid or all(x in e["general_fields"] for x in mid) else Executive(False, mid)
    for phrase in e["general"]:
        m = re.search(r"(?<![\w-])" + re.escape(phrase) + r"(?![\w-])", line)
        if not m or phrase in e["president"]:
            continue
        k = len(line[:m.start()].split())
        if after_boss(k) or a_job_after(k + len(phrase.split())):
            return None
        return Executive(True, (), content(ws[:k]))
    for phrase, fields in e["fields"].items():
        m = re.search(r"(?<![\w-])" + re.escape(phrase) + r"(?![\w-])", line)
        if m and not after_boss(len(line[:m.start()].split())):
            return Executive(False, fields)
    marks = [i for i, w in enumerate(ws) if w in e["president"]]
    if marks:
        i = marks[0]
        if after_boss(i) or a_job_after(i + 1):
            return None
        tail = content(ws[i + 1:])
        if not tail and len(chunks) > 1 and i == len(ws) - 1 and all(x in p["level"] or x in p["scope"] for x in ws[:i]):       # 'VP, Sales', 'Regional Vice President, Commercial': the field follows the comma
            tail = content(w.lower() for w in re.findall(r"[^\W_]+", chunks[1]))
        if tail:
            return Executive(False, tail)
        return Executive(True, ()) if len(ws) == 1 and ws[0] in e["alone"] else None     # 'President' alone runs the whole; a bare VP is a rank
    return None


def _clean(chunks, p):
    return [w for c in chunks for w in _words(c) if w not in p["skip"] and w not in p["level"] and w not in p["scope"]]


def role_nouns():
    """The words that end a job title (packs/role_words.json role_nouns, specific and generic)."""
    return _pack()["nouns"]


def modifier_groups():
    """Words that name one field between them (packs/role_words.json title_words.modifier_groups): a title word that sits with one of the person's own words is theirs."""
    return _pack()["mgroups"]


def function_fields():
    """MATCH-FIELD: the business functions a title may name (packs/role_words.json title_words.function_fields), one group per function holding its
    words in every pack language: under a job word that names no work (director, manager), a function the person's roles do not name is another occupation."""
    return _pack()["fgroups"]


def function_field_ids():
    """MATCH-TRUST5: {function id: its words in every pack language} (packs/role_words.json title_words.function_fields)."""
    ff = _raw_pack().get("title_words", {}).get("function_fields")
    ff = ff if isinstance(ff, dict) else {}
    return {k: frozenset(str(w).lower() for ws in g.values() if isinstance(ws, (list, tuple)) for w in ws if str(w).strip())
            for k, g in ff.items() if not k.startswith("_") and isinstance(g, dict)}


def function_neighbours():
    """MATCH-TRUST5 (review M2): {function id: words beside that function that name no other one} (title_words.function_neighbours)."""
    fn = _raw_pack().get("title_words", {}).get("function_neighbours")
    fn = fn if isinstance(fn, dict) else {}
    return {k: frozenset(str(w).lower() for w in v) for k, v in fn.items() if not k.startswith("_") and isinstance(v, (list, tuple))}


def field_functions():
    """MATCH-TRUST5 (review M3): {a role field word in no function group: the function ids it sits in} (title_words.field_functions)."""
    ff = _raw_pack().get("title_words", {}).get("field_functions")
    ff = ff if isinstance(ff, dict) else {}
    return {str(k).lower(): tuple(v) for k, v in ff.items() if not k.startswith("_") and isinstance(v, (list, tuple))}


def level_words():
    """Every word that reads as a level (packs/role_words.json title_words level classes): a rank is never field evidence."""
    return _pack()["level"]


def top_words():
    """The level words that lead a 'Head of X' title (packs/role_words.json level_classes.top)."""
    return _pack()["top"]


def default_head():
    """The noun a 'Head of X' title is read as (packs/role_words.json title_words.default_head)."""
    return _pack()["default_head"]


def place_tags():
    """Words that are places or work-place tags in any title (packs/role_words.json title_words.place_tags)."""
    return _pack()["place"]


def ladder():
    """{level word: rung 0-5} from packs/role_words.json title_words.ladder."""
    return _pack()["ladder"]


def only_before():
    """{level word: the head nouns it is a level before} (a word like 'staff' is a level only there)."""
    return _pack()["only_before"]


def no_experience_rx():
    """A regex for the phrases that say no experience is needed (packs/role_words.json title_words.no_experience), or None."""
    return _pack()["noexp"]


def degree_words():
    """Words that name a qualification, never a job (packs/role_words.json title_words.degree_words)."""
    return _pack()["degrees"]


def number_words():
    """The words for numbers (packs/role_words.json title_words.number_words)."""
    return _pack()["numbers"]


def group_words():
    """Every noun of every synonym group in packs/role_words.json (job nouns that are not in role_nouns, like a ward sister's)."""
    return _pack()["groupwords"]


def generic_nouns():
    """The job nouns that name no field on their own (packs/role_words.json role_nouns.generic)."""
    return _pack()["generic_nouns"]
