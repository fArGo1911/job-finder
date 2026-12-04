"""The words the scoring looks for (stage C0, 18 Nov 2026): DATA, not constants in jf/matching.py.

Built-in pack: packs/lexicons/commercial-leadership.json (exactly the values matching.py had until C0, so the owner's scores do not move).
Other packs may ship beside it. A profile's own lexicon.json (in the profile folder) REPLACES the built-in one
whole: a key it leaves out is empty, never filled from the commercial pack, so a profile is not credited for words it does not use. A damaged file is
ignored with a line in state\\errors.log and the built-in pack is used. Nothing here writes a file."""
import json
from functools import lru_cache
from pathlib import Path

from jf.core import errlog
from jf.core import paths

PACKS = Path(__file__).resolve().parent.parent.parent / "packs" / "lexicons"
KEYS = ("skills", "sv_synonyms", "sector_only_skills", "commercial_text", "strategic_text", "pnl_strong", "pnl_weak",
        "intl_strong", "intl_weak", "generic_industry")
EMPTY = {"skills": [], "sv_synonyms": {}, "sector_only_skills": [], "commercial_text": [], "strategic_text": [], "pnl_strong": [],
         "pnl_weak": [], "intl_strong": [], "intl_weak": [], "generic_industry": []}


@lru_cache(maxsize=8)
def pack(name):
    """A shipped pack by name, or None."""
    try:
        return normalise(json.loads((PACKS / f"{name}.json").read_text(encoding="utf-8-sig")))
    except (OSError, ValueError):
        return None


def normalise(d):
    """Only known keys, right types, lower-cased, no duplicates, no blanks: a hand-edited or AI-drafted file cannot break the matcher."""
    out = {k: (dict(v) if isinstance(v, dict) else list(v)) for k, v in EMPTY.items()}
    if not isinstance(d, dict):
        return out
    for k in KEYS:
        v = d.get(k)
        if k == "sv_synonyms":
            if isinstance(v, dict):
                out[k] = {str(a).lower(): [str(x).lower() for x in b if str(x).strip()] for a, b in v.items() if isinstance(b, list) and str(a).strip()}
        elif isinstance(v, list):
            seen, items = set(), []
            for x in v:
                s = str(x).strip().lower() if k != "skills" else str(x).strip()
                if s and s.lower() not in seen:
                    seen.add(s.lower())
                    items.append(s)
            out[k] = items
    return out


_STOP = set("""about above across after again all also among and any are around as at back be because been before being between both but by can could did does doing down during each
either every few for from further had has have having her here him his how into its itself just made make many may more most much must new not now off often once only other our out over own
per same she should since some such than that the their them then there these they this those through to too under until upon very was were what when where which while who whom why will with within without
would you your years year experience experienced work working worked role roles team teams strong including skills skill profile education reference token cv invented present lead led run ran""".split())


_HEADING_WORDS = frozenset("""profil profile erfarenhet utbildning kompetenser kompetens f\u00e4rdigheter referenser sammanfattning kontakt spr\u00e5k intressen summary objective
contact languages interests qualifications experience education skills employment certifications""".split())      # a CV's own headings: a pair that starts with one is the heading and the next line, not a phrase
_NUMBER_WORDS = frozenset("""ett tv\u00e5 tre fyra fem sex sju \u00e5tta nio tio elva tolv tjugo trettio fyrtio femtio hundra tusen f\u00f6rsta andra tredje
one two three four five six seven eight nine ten eleven twelve twenty thirty forty fifty hundred thousand first second third""".split())


def pair_ok(a, b):
    """R131-1: two neighbouring words are a phrase unless one is a CV heading word ('experience planned', 'retail experience') or a number word ('coordinator eight')."""
    return not ({a, b} & (_HEADING_WORDS | _NUMBER_WORDS))


def terms_from_cv(text, limit=80):
    """Words and two-word phrases of a person's own CV that a job advert could share (P6.4): the starter vocabulary of a profile that names its own roles.
    Whole words of 4+ letters that are not common English words, and pairs of them that follow each other; the ones that occur most come first.
    Pure: reads nothing, writes nothing. A profession-neutral replacement for the built-in commercial skill list, which only suits a leadership search."""
    import re
    from collections import Counter
    words = [w.lower() for w in re.findall(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9+#.\-]*", text or "")]
    words = [w.strip(".-") for w in words]
    counts = Counter()
    for i, w in enumerate(words):
        if len(w) >= 4 and w not in _STOP:
            counts[w] += 1
            if i + 1 < len(words) and len(words[i + 1]) >= 4 and words[i + 1] not in _STOP:
                if pair_ok(w, words[i + 1]):          # R131-1: not 'profil driftchef' (a heading and a title) nor 'driftchef tolv' (a number word)
                    counts[w + " " + words[i + 1]] += 1
    return [t for t, _n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))][:limit]


def current():
    """The lexicon in force: the profile's lexicon.json when it exists and reads, else the built-in commercial-leadership pack."""
    f = paths.P("lexicon.json")
    if f.is_file():
        try:
            return normalise(json.loads(f.read_text(encoding="utf-8-sig")))
        except (OSError, ValueError) as e:
            errlog.warn("lexicon.json could not be read", e, "The built-in word list is used instead.")
    return pack("commercial-leadership") or normalise({})
