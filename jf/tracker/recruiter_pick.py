"""Pick the recruiters out of the person's own LinkedIn connections (RECRUITER-01). Nothing is fetched: it reads the connections that
jf/tracker/contacts.py already parsed from LinkedIn's own data export, and one small file of the person's own corrections.

The rule, in plain words: a connection is counted as a recruiter when the position they wrote contains a recruiter word from
packs/recruiter_words.json (a list per language, all tried on every position) or a word the person added; the person can say 'this one
is' or 'this one is not' for any single connection, and that wins over the words. The rule is a guess, so the screen shows it and counts
what it did. Counts are proven by `counts()`: total = rows in the export, recruiters = rows listed, and the reasons add up.
The person's own file: tracker/recruiter_picks.json {"schema": 1, "yes": [key], "no": [key], "words": [word]}; a key is the profile link, or
name and company when the export has none. Only text the person typed or chose is stored there; never an e-mail address.
BORROWED: jf/tracker/store.py (the dated, atomic, never-overwrite-a-damaged-file writer). BUILT: the matcher (the old rule was one English
and Swedish regex inside contacts.py)."""
import json
import re
from pathlib import Path

from . import model, store

PACK = Path(__file__).resolve().parent.parent.parent / "packs" / "recruiter_words.json"
MAX_LIST = 20000          # corrections or words kept in the person's own file; the next one is refused, never dropped
MAX_WORD = 40


def pack(path=None):
    """{code: {name, verified, words}}; empty when the file is missing or damaged (no word is then known, nothing is picked by words)."""
    try:
        d = json.loads(Path(path or PACK).read_text(encoding="utf-8-sig"))
        out = {}
        for code, v in (d.get("languages") or {}).items():
            words = [str(w).strip() for w in (v.get("words") or []) if str(w).strip()]
            out[str(code)] = {"name": str(v.get("name") or code), "verified": v.get("verified") is True, "words": words}
        return out
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def _piece(word):
    star = word.endswith("*")
    core = word.rstrip("*").strip()
    if not core:
        return None
    return r"\s+".join(re.escape(x) for x in core.split()) + (r"\w*" if star else r"\b")


def matcher(extra=(), words=None):
    """-> a function(position) giving the word that matched ('' for none). `words` is the pack's {code: ...} (default: the shipped pack)."""
    pairs = []
    for code, v in (pack() if words is None else words).items():
        pairs += [(w, code) for w in v["words"]]
    pairs += [(w, "mine") for w in extra]
    rx = []
    for w, code in pairs:
        p = _piece(w)
        if p:
            rx.append((w, code, re.compile(r"(?<!\w)" + p, re.IGNORECASE)))

    def find(position):
        text = str(position or "")
        for w, code, r in rx:
            if r.search(text):
                return w
        return ""
    return find


_DEFAULT = []


def is_recruiter(position):
    """The shipped words only (what contacts.load uses to mark a row); the person's own words and corrections come in with classify()."""
    if not _DEFAULT:
        _DEFAULT.append(matcher())
    return bool(_DEFAULT[0](position))


def key_of(p):
    """A connection's key for the person's corrections: the profile link, else name and company."""
    u = str(p.get("url") or "").strip().casefold().rstrip("/")
    return "u:" + u if u else "p:" + "|".join(str(p.get(k) or "").strip() for k in ("name", "company", "connected")).casefold()


def _file(folder=None):
    return store.tracker_dir(folder) / "recruiter_picks.json"


def load_picks(folder=None):
    from jf.core import safefile
    d, _ = safefile.read_json(_file(folder), lambda x: not isinstance(x, dict))
    d = d if isinstance(d, dict) else {}
    texts = lambda v: [x for x in v if isinstance(x, str)][:MAX_LIST] if isinstance(v, list) else []
    return {"schema": model.SCHEMA, "yes": texts(d.get("yes")), "no": texts(d.get("no")), "words": texts(d.get("words"))}


def save_picks(picks, folder=None):
    store._save(_file(folder), {"schema": model.SCHEMA, "yes": list(picks["yes"]), "no": list(picks["no"]), "words": list(picks["words"])})


def clean_word(text):
    w = " ".join(str(text or "").split())
    if not w or len(w) > MAX_WORD:
        raise model.Refused("word_bad", "A word is 1 to 40 characters.")
    return w


def set_choice(picks, key, choice):
    """choice: 'yes' (this one is a recruiter), 'no' (this one is not), or '' (back to the words). Changes `picks`; returns the previous choice."""
    if choice not in ("yes", "no", ""):
        raise model.Refused("choice_bad", "Choose yes, no or put back.")
    if not isinstance(key, str) or not key or len(key) > 400:
        raise model.Refused("key_bad", "That person cannot be found.")
    was = "yes" if key in picks["yes"] else "no" if key in picks["no"] else ""
    if choice and not was and len(picks["yes"]) + len(picks["no"]) >= MAX_LIST:
        raise model.Refused("list_full", "Too many choices are kept. Remove some first.")
    picks["yes"] = [k for k in picks["yes"] if k != key]
    picks["no"] = [k for k in picks["no"] if k != key]
    if choice:
        picks[choice].append(key)
    return was


def add_word(picks, text):
    w = clean_word(text)
    if len(picks["words"]) >= MAX_LIST and w.casefold() not in {x.casefold() for x in picks["words"]}:
        raise model.Refused("words_full", "Too many words are kept. Remove some first.")
    if w.casefold() not in {x.casefold() for x in picks["words"]}:
        picks["words"].append(w)
    return w


def remove_word(picks, text):
    picks["words"] = [x for x in picks["words"] if x.casefold() != str(text or "").strip().casefold()]


def classify(people, picks=None):
    """The connections with `recruiter` (the answer), `why` ('word', 'yes', 'no' or '') and `word` (the word that matched). The person's own
    yes and no win over the words."""
    picks = picks or {"yes": [], "no": [], "words": []}
    find = matcher(picks.get("words") or ())
    yes, no = set(picks.get("yes") or ()), set(picks.get("no") or ())
    out, seen = [], set()
    for p in people:
        k = key_of(p)
        if k in seen:                       # the same person twice in an export counts once
            continue
        seen.add(k)
        word = find(p.get("position"))
        if k in no:
            why, rec = "no", False
        elif k in yes:
            why, rec = "yes", True
        else:
            why, rec = ("word", True) if word else ("", False)
        out.append(dict(p, key=p.get("key", ""), pick_key=k, recruiter=rec, why=why, word=word))
    return out


def counts(classified):
    """{total, recruiters, firms, by_word, said_yes, said_no, missed_by_no}: recruiters = by_word + said_yes; missed_by_no = rows a word
    matched that the person said are not recruiters. firms = distinct named companies among the recruiters (no company is not a firm). total = people
    with a name, each once (a row with no name is not a person; the same person twice counts once)."""
    rec = [p for p in classified if p["recruiter"]]
    return {"total": len(classified), "recruiters": len(rec), "firms": len({(p.get("company") or "").strip().casefold() for p in rec} - {""}),
            "by_word": sum(1 for p in rec if p["why"] == "word"), "said_yes": sum(1 for p in rec if p["why"] == "yes"),
            "said_no": sum(1 for p in classified if p["why"] == "no"),
            "missed_by_no": sum(1 for p in classified if p["why"] == "no" and p["word"])}


def summary(people=None, folder=None):
    """THE one call for 'Found {n} contacts, {r} of them recruiters' (the wizard, the Recruiters tab, the walk): the person's own connections
    (parsed by jf/tracker/contacts.load from their LinkedIn export in their own profile folders, or the list given) through the shipped words,
    the person's own words and corrections (tracker/recruiter_picks.json in `folder`, default the profile's), and the counts of counts().
    -> {"counts": counts(...), "file": the export's file name or '', "people": the classified rows}. Nothing is written or fetched."""
    file = ""
    if people is None:
        from . import contacts
        people, file = contacts.load()
    cl = classify(people, load_picks(folder))
    return {"counts": counts(cl), "file": file, "people": cl}
