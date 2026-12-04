"""The CV profile (scoring step S3): what a person's own words say about their field, weighted by where each word sits. Pure: it reads the CV text, the
confirmed experience-bank titles, the roles the person asked for and the activities of those roles (packs/role_activities.json), nothing else.

weight 3  a word of a title line ("Operations Manager, Example Logistics, 2016-2026" gives operations, manager), of the headline (the first sentence of the first line that reads as a sentence), of a role the person asked for, or of a confirmed bank title: the person's own vocabulary
weight 2  a word the body of the CV says twice or more
weight 2  a word of a target role's own activities, unless the person's own text weighs more (a stated goal is evidence of what they want)
weight 1  a word said once
weight 0  anything else; the person's own places, recognised employer names, dates and common English words are never terms

A profile with too little text to have an opinion is `thin`: the ranking then says so and does not guess a field (P6). Words are compared by a light stem
(operations = operation). Nothing here knows a profession."""
import unicodedata
import json
import re
from collections import Counter
from pathlib import Path

from . import titles
from .matching import lexicon      # the real module, not the jf.matching.lexicon shim (the shim imports jf.matching, which imports this file)

THIN_BELOW = 17                 # content words in the CV and its own title words (repeats counted); fewer than this and the CV has no opinion of its own (bench D and F, sixteen words, are thin; E 18 and B 21 are not)
WEIGHT = {"own": 3, "repeated": 2, "once": 1, "activity": 2}
_TOKEN = re.compile(r"[a-zà-ÿ][a-zà-ÿ0-9+#]*")
_DATES = re.compile(r"\b(?:19|20)\d\d\b(?:\s*[-–—]\s*(?:(?:19|20)\d\d|present|now|current))?|\b\d+\b", re.I)
_NUMBERS = frozenset("one two three four five six seven eight nine ten eleven twelve twenty thirty forty fifty hundred first second third".split())
_CAPS2 = re.compile(r"(?<![A-Za-z])[A-Z]{2}(?![A-Za-z])")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_EMPLOYER = re.compile(r"^(?:company|employer|organisation|organization|arbetsgivare|företag|arbeitgeber|employeur)\s*:\s*(.+)$", re.I)
_LEGAL_NAME = re.compile(r"\b(?:(?i:ab|ag|a/s|bv|gmbh|inc|llc|ltd|limited|oy|plc|sarl)|AS|SAS)\.?$")
_JOB_COMPANY = re.compile(r"\s+[|–—-]\s+|,\s*|\s+(?:at|hos|bei|chez)\s+", re.I)
_YEAR = re.compile(r"\b(?:19|20)\d\d\b")


ENGLISH_SHARE = 0.10            # function words (and, the, of ...) over all words: English prose has far more than this, German or Swedish prose almost none of THESE words


def is_english(text):
    """True / False by the share of English function words; None when there is too little text to tell."""
    ws = [w for w in _TOKEN.findall(str(text or "").lower()) if w]
    if len(ws) < 8:
        return None
    return sum(1 for w in ws if w in lexicon._STOP) / len(ws) >= ENGLISH_SHARE


_FUNCTION_PACK = Path(__file__).resolve().parent.parent / "packs" / "function_words.json"
_function_cache = []


def _function_lists():
    """({language: frozenset of its function words}, min_share) from packs/function_words.json; a missing or damaged pack gives no language."""
    if not _function_cache:
        try:
            d = json.loads(_FUNCTION_PACK.read_text(encoding="utf-8-sig"))
            _function_cache.append(({k: frozenset(str(w).lower() for w in v) for k, v in (d.get("languages") or {}).items()}, float(d.get("min_share", 0.14))))
        except (OSError, ValueError, AttributeError, TypeError):
            _function_cache.append(({}, 0.14))
    return _function_cache[0]


def language_of(text):
    """The language (a key of packs/function_words.json) whose function words are the biggest share of the text, at least min_share; None for English (the lexicon's own stop list),
    for a text too short to tell (under 8 words) and for one that matches no list."""
    ws = [w for w in _TOKEN.findall(str(text or "").lower()) if w]
    if len(ws) < 8:
        return None
    lists, need = _function_lists()
    best, share = None, 0.0
    for lang, words in lists.items():
        s = sum(1 for w in ws if w in words) / len(ws)
        if s > share:
            best, share = lang, s
    if best is None or share < need:
        return None
    if sum(1 for w in ws if w in lexicon._STOP) / len(ws) >= share:        # English words are at least as many: an English text with a foreign word or two
        return None
    return best


def norm(w):
    w = unicodedata.normalize("NFC", str(w or "")).lower()
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w


def _tokens(text, min_len=3):
    text = _DATES.sub(" ", titles.join_prefixes(unicodedata.normalize("NFC", str(text or ""))))
    out = [t for t in _TOKEN.findall(text.lower()) if len(t) >= min_len]
    if min_len > 2:                                         # a two-letter field word is kept only when it is written in capitals (IT, HR, QA); 'it' the pronoun is not
        out += [t.lower() for t in _CAPS2.findall(text) if t.lower() not in titles.place_tags()]
    return out


class Profile:
    def __init__(self, weights, own_title, thin, words_seen, activities=(), role_words=(), english=None, lead_title=(), title_fields=()):
        self._w, self._own, self.thin, self.words = weights, own_title, bool(thin), words_seen
        self.activities = frozenset(activities)           # the normalised activity words of the roles asked for
        self.lead_title = frozenset(lead_title)           # words of the CV's own title lines that carry no employer or dates (the person's present title, not past jobs)
        self.english = english                            # the language of the CV (True English, False another, None unknown)
        self.role_words = frozenset(role_words)           # the normalised words of the roles asked for (the title's job, not the field the advert talks about)
        self.title_fields = frozenset(title_fields)       # MATCH-TRUST5: the field words of the CV's own title lines (the domains of the jobs the person has held; no head noun, no level, never the headline or the body)

    def weight(self, word):
        return self._w.get(norm(word), 0)

    def in_cv(self, word):
        """Is the word anywhere in the profile, at any weight (R2)?"""
        return self._w.get(norm(word), 0) > 0

    def accounts_for(self, word):
        """Is this word of an advert's title part of the person's own vocabulary (a title line, a role asked for, a bank title, the headline, a repeated word)?"""
        return self._w.get(norm(word), 0) >= 2

    def is_own_title_word(self, word):
        """Is it a word of the person's own titles (so a level-looking word that sits in one of their own title lines is theirs, not a rank)?"""
        return norm(word) in self._own

    def is_level_vocab(self, word):
        """Is it part of the person's own job name (a role they asked for, or the title line of their CV), so that a level-looking word inside their own job name is theirs, not a rank?
        A past job's title ('Junior X, Example Web, 2018-2020') is history, not vocabulary."""
        k = norm(word)
        return k in self.role_words or k in self.lead_title

    def top(self, n=15):
        return [w for w, _ in sorted(self._w.items(), key=lambda kv: (-kv[1], kv[0]))][:n]

    def terms(self):
        return dict(self._w)


def _without_employers(lines, nouns, places):
    """Drop identified employment headings and their name phrases, leaving genuine field words used elsewhere."""
    headings, names = set(), set()

    def job(text):
        return len(text.split()) <= 8 and titles.read_title(text, places).head in nouns

    for i, line in enumerate(lines):
        full = _EMPLOYER.fullmatch(line)
        parts = _JOB_COMPANY.split(line, maxsplit=1)
        if full:
            headings.add(i)
            name = full[1]
        elif len(parts) == 2 and job(parts[0]):
            name = parts[1].split(",", 1)[0]
            if not (_LEGAL_NAME.search(_DATES.sub(" ", name).strip(" ()[] -–—")) or _YEAR.search(line)
                    or re.match(r".*?\s(?:at|hos|bei|chez)\s", line, re.I)):
                continue
        elif (len(line.split()) <= 8 and not job(_DATES.sub(" ", line))
              and (_LEGAL_NAME.search(line) or (_YEAR.search(line) and any(job(lines[j]) for j in (i - 1, i + 1) if 0 <= j < len(lines))))):
            headings.add(i)
            name = line
        else:
            continue
        name = " ".join(_DATES.sub(" ", name).split()).strip(" (,[]).–—-")
        names.update(n for n in (name, _LEGAL_NAME.sub("", name).strip()) if n)

    phrases = []
    for name in sorted(names, key=lambda n: (-len(n), n)):
        if len(name.split()) >= 2:
            phrases.append("(?i:" + r"\s+".join(map(re.escape, name.split())) + ")")
        elif len(name) >= 3 and name[0].isupper():
            phrases.append(re.escape(name))      # Match a single-word brand as written, leaving an ordinary lower-case word alone.
    rx = re.compile(r"(?<!\w)(?:" + "|".join(phrases) + r")(?!\w)") if phrases else None
    return ["" if i in headings else rx.sub(" ", line) if rx else line for i, line in enumerate(lines)]


def build(cv_text, bank_titles=(), roles=(), target_activities=(), places=()):
    """Profile from a CV text (may be empty or None), titles confirmed in the bank, the roles asked for, the activities of those roles and the person's own places."""
    skip = set(lexicon._STOP) | _NUMBERS
    lang = language_of(cv_text)
    if lang:                                                      # the small words of the CV's own language are never the person's field
        skip |= _function_lists()[0][lang]
    for p in places or ():
        skip.update(_tokens(p, 2))
        skip.update(norm(x) for x in _tokens(p, 2))
    nouns = titles.role_nouns()
    weights, own, lead, tfields = {}, set(), set(), set()

    def put(word, kind):
        k = norm(word)
        if k and k not in skip and not k.isdigit():
            weights[k] = max(weights.get(k, 0), WEIGHT[kind])

    lines = _without_employers([ln.strip() for ln in str(cv_text or "").splitlines() if ln.strip()], nouns, places)
    body, headline = [], []
    for i, ln in enumerate(lines):
        if not ln.strip():
            continue
        part = _DATES.sub(" ", ln.split(",")[0]).strip(" -–—|:;")      # "Operations Manager, Example Logistics, 2016-2026": the role, not the employer
        t = titles.read_title(part, places)
        rest = ln.split(",", 1)[1] if "," in ln else ""
        short_rest = not rest or len(rest.split()) <= 6 or bool(re.search(r"(?<!\d)(?:19|20)\d\d(?!\d)", rest))        # "Example Logistics, 2016-2026", not a sentence
        is_title = (bool(part) and len(part.split()) <= 8 and short_rest and not _SENTENCE.search(ln) and not ln.endswith((".", "!", "?"))
                    and t.head in nouns)
        if is_title:
            tfields.update(norm(w) for w in t.fields if w and w not in skip and norm(w))
            for w in t.level + (t.head,) + t.fields + t.scope:
                if w and w not in skip:
                    own.add(norm(w))
                    put(w, "own")
                    if not rest:
                        lead.add(norm(w))
        else:
            if not headline and len(ln.split()) >= 6 and i < 5:         # the first line of the CV that reads as a sentence is its headline (name and contact lines are not)
                headline.append(_SENTENCE.split(re.sub(r"^\w+:\s*", "", ln))[0])
            body.append(ln)
    for h in headline:
        for w in _tokens(h):
            put(w, "own")
    counts = Counter(norm(w) for w in _tokens(" ".join(body), 3) if norm(w) not in skip)
    content = sum(counts.values()) + len(own)                 # the person's own title words count as text read
    for k, n in counts.items():
        if k not in weights:
            weights[k] = WEIGHT["repeated"] if n >= 2 else WEIGHT["once"]
    role_words = set()
    for title in list(bank_titles or ()) + list(roles or ()):
        t = titles.read_title(str(title or ""), places)
        for w in t.level + (t.head,) + t.fields + t.scope:
            if w and title in (roles or ()):
                role_words.add(norm(w))                       # a role's own words, even common English ones (lead): they are the person's job name
            if w and norm(w) not in skip:
                own.add(norm(w))
                put(w, "own")
    acts = set()
    for a in target_activities or ():
        for w in _tokens(a):
            if norm(w) not in skip:
                acts.add(norm(w))
                put(w, "activity")
    return Profile(weights, own, content < THIN_BELOW, content, acts, role_words, is_english(cv_text), lead, tfields)

