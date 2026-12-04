"""PROFILE-01 part 1: a draft profile read from the CV, each part with the CV line it came from, generic for every user (no profession,
industry, city or employer is named here: D-24, D-26).
  - level(cv_text): the person's level on the jf/levels.py ladder, from the newest job title in the CV that states one.
  - sectors(cv_text): the fixed sectors (packs/advert_facts.json, the same table the adverts are sorted by) the CV's own lines name.
  - limits(cv_text): what the CV says about the things a hard limit asks: the languages it lists and the driving licences (jf/limits.py).
  - draft(cv_text): the three together, as plain data.

BORROWED: the usual practice of resume parsers and of job boards' seniority fields: the seniority of a person is read from the job title
of the most recent role, by its level words (job boards' seniority filters and resume parsers read the experience section's title lines,
newest first, and map their keywords to a fixed ladder; no code is copied); the sectors by the same keyword-to-taxonomy table
the adverts use (jf/advert_facts.py), so a person's sector and an advert's sector are the same words. BUILT the title-line test: a CV writes
its job titles as short lines in capitals or Title Case, and jf/levels.cv_rung looked only at the first title line and only when its last
word was a known role noun ('VP WHOLESALE SERVICES' gave nothing). Pure: no files but the packs, no network, no AI.
"""
import json
import re
from pathlib import Path

from jf import advert_facts, limits, titles

LOOK_LINES = 60          # job titles sit in the first part of a CV; skills lists and references further down are not titles
TITLE_WORDS = 8          # a title is a short line
_DATES = re.compile(r"\b(?:19|20)\d\d\b(?:\s*[-–—]\s*(?:(?:19|20)\d\d|present|now|current))?|\b\d+\b|\(.*?\)", re.I)
_SPLIT = re.compile(r",|\s[-–—|]\s|\s(?:at|@)\s")


_JOB_RANGE = re.compile(r"\b((?:19|20)\d\d)\b(?:\s*(?:[-–—]|to|till|bis|à|a|al|tot)\s*(?:\b((?:19|20)\d\d)\b|(present|now|current|today|date|nu|idag|heute|aujourd'hui|présent|actuel|actualidad|presente|attuale|oggi|heden|nu|jetzt|nå|nyt|nykyään)))?", re.I)
EARLIER_YEARS = 10       # FABLE-CV F15: a job that ended this many years before the newest one is 'earlier career': shown apart, not ticked
SURE = 0.4               # an occupation match this strong makes a short line a title in any language the name packs carry
SENTENCE_WORDS = 4       # this many words after the dates make the line a sentence
NAMED = 0.8              # an occupation match this strong means the words ARE a name of that occupation (exact or alias)
NEAR = 2                 # a title sits on the dated line itself or within this many lines of it (employer and dates on one line, the title on the next)


_PHONE = re.compile(r"\+\s?\d|\b\d{2,4}(?: \d{2,4}){2,}\b")    # a phone number holds digits that look like a year: its line is never a job date


def _heading(part):
    """A section heading ('EDUCATION', 'Profile', 'Berufserfahrung'): a line that is one of the headings in packs/cv_headings.json (any language),
    or one word in capitals that is no role phrase and states no level (ACTOR-REVIEW: 'Profile' and 'Education' were read as titles)."""
    from jf import rolephrase
    if " ".join(part.split()).casefold().strip(" :") in _headings():
        return True
    w = part.split()
    return len(w) == 1 and part.upper() == part and not rolephrase.is_role_phrase(part) and not titles.read_title(part, []).level


_HEADINGS = []


def _headings():
    if not _HEADINGS:
        try:
            d = json.loads((Path(__file__).resolve().parent.parent / "packs" / "cv_headings.json").read_text(encoding="utf-8-sig"))
            _HEADINGS.append(frozenset(str(h).casefold() for h in d.get("headings", [])))
        except (OSError, ValueError, AttributeError):
            _HEADINGS.append(frozenset())
    return _HEADINGS[0]


def _sentence_after(line):
    """True when running words follow the dates ('Since 2019 I have worked on ...'): a sentence that names a year, not a job's dates."""
    m = _JOB_RANGE.search(line)
    return len(re.findall(r"[^\W\d_]+", line[m.end():])) >= SENTENCE_WORDS


def _job_years(line):
    """(start, end) years a line states, 'present' as 9999; None when it states no year."""
    m = _JOB_RANGE.search(line or "")
    if not m:
        return None
    start = int(m.group(1))
    end = 9999 if m.group(3) else int(m.group(2)) if m.group(2) else start
    return start, end


def _job_title(part):
    """A job title, generic for every language: it states a level or rank on the ladder (including a rank abbreviation followed by the field,
    'VP SALES', with no job noun), or it reads as a role phrase, or it names an occupation of the ESCO name packs strongly enough (SURE)."""
    from jf import occupations, rolephrase
    t = titles.read_title(part, [])
    if t.level and any(w in titles.ladder() for w in t.level):
        return True
    if rolephrase.is_role_phrase(part):
        return True
    opts = occupations.resolve(part, 1)
    return bool(opts) and opts[0]["score"] >= SURE


def dated_titles(cv_text):
    """FABLE-CV F15: the CV's job titles with their years, newest first: [{"title", "line", "start", "end", "earlier"}]. One reader for the role list
    and the level: a dated line (a year, or a range ending in a year or a 'present' word) carries its title either before the dates on the same line
    ('Title, Employer  2019 - 2023') or on a short title-like line just above or below it ('EMPLOYER  2015 - present' then 'VP SALES'). The newest job
    leads; a job that ended EARLIER_YEARS or more before the newest one is marked 'earlier' (shown apart, unticked). A sentence is never a title (the
    title must be a short capitals or Title Case part, _title_like); employer names and places fail the title test. Pure, any language."""
    lines = [ln.strip() for ln in str(cv_text or "").splitlines()]

    def ok(p):
        if p.endswith((".", "!", "?")) or _heading(p) or not _job_title(p):
            return False
        if _title_like(p):
            return True
        # ACTOR-REVIEW LOW: 'Accounting assistant' (sentence case) is a title when it is short and names an occupation by one of its names
        from jf import occupations
        if not (p[:1].isupper() and len(p.split()) <= 4):
            return False
        # the level words dilute the name ('Apprentice welder' scores 0.53, 'welder' 1.0): the rest of the title must name the occupation
        lvl = {w.casefold() for w in titles.read_title(p, []).level}
        rest = " ".join(w for w in p.split() if w.casefold() not in lvl)
        # ... and only when the rest is itself a job phrase (re-review: 'Head office' -> 'office' named an occupation)
        from jf import rolephrase
        if lvl and len(rest.split()) == 1 and not rolephrase.is_role_phrase(rest):
            return False                     # a level word before ONE word that is no job ('Principal office': 'office' matches 'officer' by its stem);
                                             # a longer rest ('Head of sales') goes on to the name check (re-review HIGH)
        qs = [p] + ([rest] if rest and rest != p else [])
        return any((o := occupations.resolve(q, 1)) and o[0]["score"] >= NAMED for q in qs)

    def before_title(ln):
        """The title part before a dated line's dates ('Title, Employer  2019 - 2023 ...'), or None."""
        before = ln[:_JOB_RANGE.search(ln).start()]
        return next((p for p in (x.strip(" -–—|:;·,.") for x in _SPLIT.split(_DATES.sub(" ", before))) if p and ok(p)), None)

    # a dated line is a sentence ('Since 2019 I have worked ...') only when running words follow its dates AND no title stands before them:
    # words after the dates alone never decide (re-review MEDIUM: 'Welder, Example Co 2016 - 2025 welding steel frames ...' is a job)
    dated = [i for i, ln in enumerate(lines) if len(ln) <= 120 and not _PHONE.search(ln) and _job_years(ln)
             and not (_sentence_after(ln) and before_title(ln) is None)]
    dated_set = set(dated)

    def near(i, side):
        """The first title on a line `side` (-1 above, +1 below) of dated line i, within NEAR lines, stopping at another dated line."""
        for d in range(1, NEAR + 1):
            j = i + side * d
            if not (0 <= j < len(lines)) or j in dated_set or (lines[j] and _heading(lines[j].strip(" :"))):
                return None                  # another dated line or a section heading ends the search (re-review: EDUCATION fed the vote)
            if lines[j] and len(lines[j]) <= 80:
                for p in (x.strip(" -–—|:;·,.") for x in _SPLIT.split(lines[j])):
                    if p and ok(p):
                        return j, p
        return None
    # the layout is one for the whole CV: the title above its dated line or below it, whichever side holds more titles (above on a tie)
    # a vote counts only when the dated line has a title on ONE side (re-review: an entry with titles on both sides says nothing about the layout)
    above = sum(1 for i in dated if near(i, -1) and not near(i, +1))
    below = sum(1 for i in dated if near(i, +1) and not near(i, -1))
    side = +1 if below > above else -1
    found, used = [], set()
    for i in dated:
        ln = lines[i]
        t = before_title(ln)                                 # a title on a dated line comes before its dates ('Title, Employer  2019 - 2023')
        hit = (i, t) if t else near(i, side)
        if not hit or hit[0] in used and hit[0] != i:
            continue
        used.add(hit[0])
        yrs = _job_years(ln)
        found.append({"title": hit[1][:80], "line": lines[hit[0]], "start": yrs[0], "end": yrs[1], "at": hit[0]})
    if not found:
        return []
    newest = max(f["end"] for f in found)
    newest = max([f["end"] for f in found if f["end"] != 9999] + [f["start"] for f in found]) if newest == 9999 else newest
    out, seen = [], set()
    for f in sorted(found, key=lambda f: (-f["end"], -f["start"], f["at"])):
        k = f["title"].casefold()
        if k in seen:
            continue
        seen.add(k)
        f["earlier"] = f["end"] != 9999 and newest - f["end"] >= EARLIER_YEARS
        del f["at"]
        out.append(f)
    return out


def _title_like(part):
    """A job title as CVs write it: all capitals, or every longer word starting with a capital ('Senior Staff Officer', 'Head of Sales')."""
    words = re.findall(r"[^\W\d_][\w&'’.-]*", part)
    if not words or len(words) > TITLE_WORDS:
        return False
    if part.upper() == part:
        return True
    return all(w[0].isupper() for w in words if len(w) > 3)


def level(cv_text, places=()):
    """{"rung", "word", "line"} for the newest title line that states a level (CVs list the present job first), or None when no title line
    states one (unknown is not mid)."""
    lad, ob = titles.ladder(), titles.only_before()
    seen = 0
    for raw in str(cv_text or "").splitlines():
        ln = raw.strip()
        if not ln:
            continue
        seen += 1
        if seen > LOOK_LINES:
            break
        part = _DATES.sub(" ", _SPLIT.split(ln)[0]).strip(" -–—|:;·")
        if not _title_like(part):
            continue
        t = titles.read_title(part, list(places or ()))
        words = list(t.level) + ([t.head] if t.head in lad else [])
        best, bw = None, ""
        for w in words:
            r = lad.get(w)
            if r is None or (w in ob and t.head not in ob[w]):
                continue
            if best is None or r > best:
                best, bw = r, w
        if best is not None:
            return {"rung": best, "word": bw, "line": ln}
    return None


def sectors(cv_text):
    """[{"sector", "line", "lines"}] the sectors the CV's lines name, the most often named first; each with the first line that names it and
    how many lines do. A sector named in no line is never given."""
    rules = advert_facts._rules()
    found = {}
    for raw in str(cv_text or "").splitlines():
        ln = raw.strip()
        if not ln:
            continue
        for sector, rx in rules:
            if sector != "other" and rx.search(ln):
                row = found.setdefault(sector, {"sector": sector, "line": ln, "lines": 0})
                row["lines"] += 1
    return sorted(found.values(), key=lambda r: -r["lines"])


def limits_of(cv_text):
    """What the CV says about languages and driving licences (jf/limits.person_facts), as plain data."""
    p = limits.person_facts(cv_text)
    return {"languages": dict(p["languages"]), "languages_listed": p["languages_listed"], "licences": sorted(p["licences"]),
            "no_licences": sorted(p["no_licences"]), "licence_known": p["licence_known"]}


def draft(cv_text, places=()):
    """The draft profile: {"level", "sectors", "limits"}."""
    return {"level": level(cv_text, places), "sectors": sectors(cv_text), "limits": limits_of(cv_text)}
