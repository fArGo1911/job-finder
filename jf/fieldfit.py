"""Field fit F (scoring step S6): how much of the person's own field the advert talks about. The person's field is the specific words of their profile
(jf/cvprofile.py, weighted by where each word sits), the advert's text is its title and description, and a word counts by how specific it is in THIS search
(jf/wordstats.py: a word every advert has weighs 0, so manager, team and budget never make a field).
  coverage = the weight of the profile's words (not the words of the roles asked for: the role fit has them) that the advert uses, each word's weight being where it sits
             in the CV (3, 2 or 1) times how specific it is in this search; for a person changing direction or starting out, the same over the activity words of the
             roles asked for, and the better of the two counts (what they did, or what the roles they ask for do)
  F = 0.35 + 0.65 x min(1, coverage / 0.25)      so an advert that shares no specific word gives 0.35, and 100 x R x F x L stays under 40 (no cap needed)
A profile too thin to have an opinion (no CV, a few entries) gives F = 1 and says so: no evidence is not bad evidence (P6). For a person changing direction or
starting out the profile also holds the activity words of the roles asked for (the role-activity pack: the stated goal is weak evidence of what transfers).
Pure; no profession is named here."""
import json
from pathlib import Path
from typing import NamedTuple

from . import cvprofile, role_ideas, titles

FIT = {"floor": 0.35, "need": 8.0, "short_need": 5.0, "short_chars": 2000, "other_language": 0.95}
CHANGE_FLOOR = 0.7        # R1: a person changing direction or starting out: the old CV is evidence of what transferred, not of what is wanted
THIN_LINE = "ranked on title, level and place; add your CV or entries to rank on fit"
OTHER_LANGUAGE = "the advert is not in the language of your CV: ranked on title, level and place"


class FieldFit(NamedTuple):
    F: float
    coverage: float
    shared: tuple          # the person's words the advert also uses, most weighty first
    thin: bool
    reason: str            # one plain line


_EDU = Path(__file__).resolve().parent.parent / "packs" / "education_words.json"
_edu_cache = []


def _education_words():
    """The words of packs/education_words.json (study words and school words) as field-evidence exclusions; a missing or damaged pack gives none."""
    if not _edu_cache:
        try:
            d = json.loads(_EDU.read_text(encoding="utf-8-sig"))
            _edu_cache.append(frozenset(str(w).lower() for k in ("words", "institution_words") for w in d.get(k, []) if " " not in str(w)))
        except (OSError, ValueError, AttributeError, TypeError):
            _edu_cache.append(frozenset())
    return _edu_cache[0]


def activities_for(roles, path=None):
    """The activity words of the asked-for roles from the role-activity pack, read through role_ideas.load (case-insensitive role match); a missing or damaged pack gives []."""
    asked = {str(r).casefold() for r in (roles or ())}
    out = []
    for r in role_ideas.load(path)[1]:
        if str(r.get("role", "")).casefold() in asked:
            out += [str(k) for k in r.get("keywords", []) if str(k).strip()]
    return out


def _says_field(profile, word):
    """ONBOARD-AUDIT id 87, AZ-AUDIT 2.5: may this shared word be shown as the person's field on the card? Only their own vocabulary (a word of a title
    line, a role, the headline, or said twice: cvprofile.accounts_for), never a language name or level ('english', 'dutch', 'fluent': jf/limits.py), nor a
    word that only places or times a job (titles.free_words). Display only: the field fit counts every shared word as before."""
    from . import limits
    if not profile.accounts_for(word) or word in titles.free_words():
        return False
    return not (limits._ANY_LANG.fullmatch(word) or any(rx.fullmatch(word) for _, rx in limits._LEVELS))


def field_fit(profile, advert_text, specific, floor=None):
    """FieldFit for one advert. `specific(word)` is the batch's weight of a word (Matcher.specific); `advert_text` is title and description."""
    if profile.thin:
        return FieldFit(1.0, 0.0, (), True, THIN_LINE)
    lang = cvprofile.is_english(advert_text)
    if profile.english is not None and lang is not None and lang != profile.english:        # words in two languages cannot be compared: no evidence, not bad evidence
        return FieldFit(FIT["other_language"], 0.0, (), True, OTHER_LANGUAGE)       # M17-05: cannot compare is neutral, not the best possible answer
    words = {cvprofile.norm(w) for w in cvprofile._tokens(advert_text or "", 3)}
    notfield = titles.level_words() | titles.degree_words() | _education_words()          # a rank (senior, staff, head) or a qualification or school (degree, university) says nothing about the field
    spec = {t: (0.0 if t in notfield else specific(t)) for t in profile.terms()}
    cv_terms = {t: w * spec[t] for t, w in profile.terms().items() if t not in profile.role_words and t not in profile.activities and w * spec[t] > 0}
    act_terms = {t: w * spec[t] for t, w in profile.terms().items() if t in profile.activities and t not in cv_terms and w * spec[t] > 0}
    best, hit = -1.0, []
    for group in (cv_terms, act_terms):                # two kinds of evidence, the better one counts: what the person did, and what the roles they ask for do
        if group:
            h = sorted(((v, t) for t, v in group.items() if t in words), key=lambda p: (-p[0], p[1]))
            c = sum(v for v, _ in h)
            if c > best:
                best, hit = c, h
    if best < 0:
        return FieldFit(1.0, 0.0, (), True, THIN_LINE)
    cov = best
    need = FIT["short_need"] if len(advert_text or "") < FIT["short_chars"] else FIT["need"]       # M17-09: a short advert cannot hold as many field words as a long one
    f = FIT["floor"] + (1 - FIT["floor"]) * min(1.0, cov / need)
    if floor is not None:
        f = max(f, floor)                        # R1: F = max(F from the words, the floor of this direction)
    shared = tuple(t for _, t in hit)
    shown = [t for t in shared if _says_field(profile, t)]       # display only (id 87): the score above used every shared word
    words = (": " + ", ".join(shown[:5])) if shown else ""       # no field word to show: the line says so without a list (Opus review 2 of MATCH-TRUST2, item 4)
    reason = ("the advert talks about your field" + words) if f >= 0.999 else (
        "the advert shares part of your field" + words if shared else "the advert shares no word of your field, only words every advert has")
    return FieldFit(round(f, 4), round(cov, 4), shared, False, reason)
