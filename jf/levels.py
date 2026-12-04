"""Level fit L (scoring step S7): is the advert's level near the person's own? One ladder, 0 the entry rung, 1 junior/assistant/associate, 2 unmarked or
mid, 3 senior, 4 lead/principal/head/staff-before-a-technical-noun, 5 the top rung (vp, chief and the like) (packs/role_words.json title_words.ladder). The advert's level is the highest level word of
its title (jf/titles.py); a title that says none has no level, and only then do the years the text asks for decide ("at least ten years", "no experience needed").
A level word that is part of the person's own vocabulary (a typed role, a CV title line: the 'staff' of a job that is called that) is not a level, and a word that is a level only
before some nouns (the pack lists them) is looked up in the pack. Unknown is not mid: with no level on either side L is 1.
L is a table of the distance (advert minus person), asymmetric because too junior hurts more than a stretch: +1 0.8, +2 0.45, +3 0.2, -1 0.75, -2 0.4, -3 0.15.
Pure; no profession is named here."""
import json
import re
from pathlib import Path
from datetime import date
from typing import NamedTuple, Optional

from . import titles
from jf.core import errlog

FIT = {"above": {1: 0.8, 2: 0.45, 3: 0.2}, "below": {1: 0.75, 2: 0.4, 3: 0.15}, "far": 0.1}
USER = {"starting": 1, "junior": 1, "mid": 2, "senior": 3, "leader": 4, "head": 4, "upper": 5, "top": 5}
OLD_WORDS = {"starting out": "junior", "leading a team or function": "leader"}      # the words an earlier version stored in looking.seniority
NAMES = ("entry", "junior", "mid-level", "senior", "lead", "top-level")
ASKS_FOR = ("an entry", "a junior", "a mid", "a senior", "a lead", "a top")      # M17-06: the words after 'asks for', each with its own article ('an entry level', 'a mid level', never 'a mid-level level')
_NUM = dict(zip("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(), range(1, 21)))
_NUMRX = r"(\d{1,2}|" + "|".join(_NUM) + r")"
_YEARS = re.compile(r"(?<![\w/])" + _NUMRX + r"\s*(\+)?\s*(?:(?:-|–|to)\s*\d{1,2}\s*)?(?:years?|yrs?)\b", re.I)
_PAST_SPAN = re.compile(r"\b(?:past|last|previous)\s+$", re.I)
_ASKS = re.compile(r"(experience|at least|minimum|min\.|more than|over|exper|proven|track record)", re.I)
_AGE_YEARS = re.compile(r"^\s+(?:old|of age)\b", re.I)
_EMPLOYER_YEARS = re.compile(
    r"\b(?:we|(?:our|the) (?:company|business|team))\s+(?:has|have|brings?|offers?)\s+"
    r"(?:(?:more than|over|nearly)\s+)?$"
    r"|\bwith\b[^.!?\n]{0,130}\b(?:customers|clients|partners|employees|members|users)\s*(?:,|and|&)\s*$",
    re.I,
)


class AdvertLevel(NamedTuple):
    rank: Optional[int]
    source: str            # "title", "years" or ""
    word: str              # the level word, or the years phrase
    years: Optional[int]


class LevelFit(NamedTuple):
    L: float
    distance: int
    reason: str


_LABELS = []


def _wizard_labels():
    """{label lower case: level id} from the levels of packs/wizard_copy.json (Experienced is mid): a level stored as the wizard shows it is still a level."""
    if not _LABELS:
        out = {}
        try:
            d = json.loads((Path(__file__).resolve().parent.parent / "packs" / "wizard_copy.json").read_text(encoding="utf-8-sig"))
            todo = [d]
            while todo:
                o = todo.pop()
                if isinstance(o, dict):
                    for lv in o.get("levels") or ():
                        if isinstance(lv, dict) and lv.get("id") and lv.get("label"):
                            out[str(lv["label"]).strip().lower()] = str(lv["id"]).strip().lower()
                    todo += list(o.values())
                elif isinstance(o, list):
                    todo += o
        except (OSError, ValueError, AttributeError, TypeError):
            out = {}
        _LABELS.append(out)
    return _LABELS[0]


def user_rung(level):
    """The person's chosen level as a rung (starting 1, junior 1, mid 2, senior 3, leader 4); None when they gave none. The wizard's own label (Experienced) counts as its level."""
    k = str(level or "").strip().lower()
    return USER.get(k) if k in USER else USER.get(_wizard_labels().get(k, "") or OLD_WORDS.get(k, ""))


def hides_by_level(jobs, ids):
    """{level id: how many of these jobs the step would hide}: jobs whose own stated level (title word, else years asked) is below the step's rung. A job that states no
    level is never counted (unknown is not junior). `jobs` are dicts with title and text; `ids` the level ids in order."""
    out = {i: 0 for i in ids}
    ranks = []
    for j in jobs or ():
        try:
            r = advert_level(titles.read_title(str(j.get("title") or ""), []), str(j.get("text") or "")).rank
        except Exception as e:                              # one odd job must not blank the counts
            errlog.warn("levels.hides_by_level", e, "The program carried on with a default.")
            r = None
        if r is not None:
            ranks.append(r)
    for i in ids:
        u = user_rung(i)
        out[i] = sum(1 for r in ranks if u is not None and r < u)
    return out


def rung_of_years(n):
    """0-1 years entry, 2-4 mid, 5-8 senior, 9 and more lead (0 and 1 map to rungs 0 and 1)."""
    n = int(n)
    return 0 if n <= 0 else 1 if n == 1 else 2 if n <= 4 else 3 if n <= 8 else 4


def _num(s):
    s = str(s).lower()
    return int(s) if s.isdigit() else _NUM.get(s)


def years_asked(text):
    """The years of experience an advert asks for (the lowest number of a range), 0 for 'no experience needed' and its pack phrases, None when it says nothing.
    A number of years counts only when the words around it ask for experience (a company's age is not a request)."""
    t = str(text or "")
    if not t:
        return None
    best = None
    for m in _YEARS.finditer(t):
        n = _num(m.group(1))
        before = t[max(0, m.start() - 150):m.start()]
        after = t[m.end():m.end() + 45]
        if n is None or _PAST_SPAN.search(before) or _AGE_YEARS.match(after) or _EMPLOYER_YEARS.search(before):
            continue
        around = before[-40:] + m[0] + after
        if m.group(2) or _ASKS.search(around):
            best = n if best is None else max(best, n)
    rx = titles.no_experience_rx()
    if best is None and rx is not None and rx.search(t):
        return 0
    return best


HEAD_RUNG = 4          # head of, lead: the first leadership rung of the ladder
TOP_RUNG = 5           # director, VP, chief: the top rung of the ladder


def _always_rank(word):
    """A level word that is a rank even inside the person's own job name: the words that lead a 'Head of X' title (head, director, VP, chief:
    packs/role_words.json level_classes.top); not lead, staff or principal, which also name jobs (Operations Lead, Staff Planner)."""
    return word in titles.top_words()


def advert_level(title, text, profile=None):
    """AdvertLevel of an advert: `title` is a jf.titles.Title, `text` the advert's text, `profile` a jf.cvprofile.Profile (its own vocabulary is not a level)."""
    lad = titles.ladder()
    ob = titles.only_before()
    words = list(title.level)
    if title.head in lad:
        words.append(title.head)                          # a title whose noun is itself a level word: the noun is the level
    best, bw = None, ""
    for w in words:
        r = lad.get(w)
        if r is None:
            continue
        if w in ob and title.head not in ob[w]:
            continue                                       # a word like 'staff' is a level only before the nouns the pack names
        if profile is not None and not _always_rank(w) and profile.is_level_vocab(w):
            continue                                       # the person's own words are not a rank ('Assistant Planner', 'Operations Lead'); head of, director, VP and
                                                           # chief always are (CV5: a CTO advert for a search naming the CTO role was read by the years it asks)
        if best is None or r > best:
            best, bw = r, w
    if best is not None:
        return AdvertLevel(best, "title", bw, None)
    n = years_asked(text)
    if n is not None:
        return AdvertLevel(rung_of_years(n), "years", "%d years" % n if n else "no experience needed", n)
    return AdvertLevel(None, "", "", None)


def level_fit(advert_rung, user_rung_):
    """LevelFit(L, distance, one plain line); no rung on either side gives L = 1."""
    if advert_rung is None or user_rung_ is None:
        return LevelFit(1.0, 0, "")
    d = int(advert_rung) - int(user_rung_)
    if int(user_rung_) <= 1 and int(advert_rung) <= 1:                       # M17-06: entry, graduate and junior are one step for a person who is starting
        return LevelFit(1.0, 0, "the level of the advert is your level")
    if d == 0:
        return LevelFit(1.0, 0, "the level of the advert is your level")
    tab = FIT["above"] if d > 0 else FIT["below"]
    L = tab.get(abs(d), FIT["far"])
    u = NAMES[int(user_rung_)]
    return LevelFit(L, d, "the advert asks for %s level, %s yours (%s)" % (ASKS_FOR[int(advert_rung)], "above" if d > 0 else "below", u))


_DATES = re.compile(r"\b(?:19|20)\d\d\b(?:\s*[-–—]\s*(?:(?:19|20)\d\d|present|now|current))?|\b\d+\b", re.I)


def cv_rung(cv_text, places=()):
    """The level the CV itself shows (J-M3): the rung of the CV's first title line when that line states a level in its words ('Senior Example Officer',
    'Operations Manager, Example Co, 2016-2026'), looking at the first dozen lines only (the present title comes first, past jobs after it); None when that line states no level (or there is no title line). The person's chosen lowest level is a floor, not their level, so the level warnings read this first."""
    lad, nouns = titles.ladder(), titles.role_nouns()
    seen = 0
    for ln in str(cv_text or "").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        seen += 1
        if seen > 12:
            break
        part = _DATES.sub(" ", ln.split(",")[0]).strip(" -–—|:;")
        if not part or len(part.split()) > 8 or ln.endswith((".", "!", "?")):
            continue
        t = titles.read_title(part, list(places or ()))
        if t.head not in nouns and t.head not in lad:
            continue
        return advert_level(t, "").rank            # the first title line is the present title; an older job further down is never the person's level


def level_from_years(cv_text):
    """The level a CV's years suggest, for the wizard to pre-set (W49/W54): 'junior' under 2 years, 'mid' under 5, else 'senior'; None when the CV gives no years.
    'six years' or '1 year' anywhere counts; failing that, the span of the dated roles (2011-2016, 2016-2026)."""
    t = str(cv_text or "")
    best = None
    for m in re.finditer(r"(?<![\w/])" + _NUMRX + r"\s*\+?\s*(?:years?|yrs?)\b", t, re.I):
        n = _num(m.group(1))
        if n is not None:
            best = n if best is None else max(best, n)
    if best is None:
        yrs = [int(y) for y in re.findall(r"(?<!\d)((?:19|20)\d\d)(?!\d)", t)]
        if len(yrs) >= 2:
            end = date.today().year if re.search(r"(?i)\b(present|now|current)\b", t) else max(yrs)
            best = max(0, min(end, date.today().year) - min(yrs))
    if best is None:
        return None
    return "junior" if best < 2 else "mid" if best < 5 else "senior"
