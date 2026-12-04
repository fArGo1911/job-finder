"""ADVERT-ESSENTIALS-01: clean the facts the local AI read from an advert (industry, sector, seniority, scope) by fixed rules, and give each
advert a key that finds the same job read twice. The rules are data in packs/advert_facts.json; nothing here names an industry.

BUILT because the domain crunch of 28-30 Nov 2026 (about 27,000 adverts, CRUNCH-RUNBOOK.md sections 6-9) showed four faults no prompt
fixed: the AI's sector put 30% of jobs into 'construction and real estate' (the prompt's own examples leaking); seniority words outside
the fixed levels; about 1,758 repeated title and employer pairs; Swedish 'Region X' employers and county names read as 'several
countries'. BORROWED: the practice of letting the model write a free-text label and mapping it to a fixed taxonomy by a curated lookup
table rather than asking the model to pick the category (the usual pattern for industry codes such as NAICS or LinkedIn industries:
classify the text you can quote, map the code by table); the dedupe rule (same title and employer) from the benchmark's merge_new.py.

All pure (no network, no AI, no files but the pack):
  - sector_for_industry(label): the fixed sector group for a free-text industry label; an unknown label is 'other', never a guess.
  - seniority(word): a word mapped to the fixed levels; an unknown word is 'not_stated'.
  - scope(value, quote, title, employer, location): 'regional (several countries)' only with evidence; one area inside one country is
    local; neither is not_stated.
  - dedupe_key(title, employer) and duplicates(adverts): the same job written a little differently gets one key.
  - clean(answer, advert): one crunch answer with the rules applied, the raw value kept beside each changed one.
"""
import copy
import json
import re
from functools import lru_cache
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent / "packs" / "advert_facts.json"
REGIONAL = "regional (several countries)"
NOT_STATED = "not_stated"


@lru_cache(maxsize=1)
def pack():
    return json.loads(PACK.read_text(encoding="utf-8"))


def _norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def _kw_rx(kw):
    """A keyword as a whole-word pattern; a trailing * lets the word go on ('insur*' matches insurtech)."""
    if kw.endswith("*"):
        return r"(?<![\w-])" + re.escape(kw[:-1]) + r"[\w-]*"
    return r"(?<![\w-])" + re.escape(kw) + r"(?![\w-])"


def _any_rx(words):
    return re.compile("|".join(_kw_rx(w) for w in sorted(words, key=len, reverse=True)), re.I)


@lru_cache(maxsize=1)
def _rules():
    p = pack()
    return [(sector, _any_rx(words)) for sector, words in p["industry_rules"]]


def sector_for_industry(label):
    lab = _norm(label)
    exact = pack()["industry_exact"]
    if lab in exact and not lab.startswith("_"):
        return exact[lab]
    for sector, rx in _rules():
        if rx.search(lab):
            return sector
    return "other"


def seniority(word):
    w = _norm(word)
    p = pack()
    if w in p["seniority_levels"]:
        return w
    return p["seniority_map"].get(w, NOT_STATED) if not w.startswith("_") else NOT_STATED


def seniority_rung(level):
    """A fixed seniority level as a rung of the jf/levels.py ladder (the pack's seniority_rung); None for not_stated or an unknown word."""
    r = pack()["seniority_rung"].get(_norm(level))
    return r if isinstance(r, int) else None


@lru_cache(maxsize=1)
def _level_rx():
    s = pack()["seniority_from_advert"]
    title = [(lv, _any_rx(words)) for lv, words in s["title_words"].items()]
    text = [(lv, _any_rx(phrases)) for lv, phrases in s["text_phrases"].items()]      # whole words: a phrase never starts inside a word
    return title, text


def seniority_from_advert(title, text=""):
    """A level the advert states in plain words: a title word naming a people-leading or trainee grade, else a sentence saying no
    experience is needed. Anything less clear is not_stated (the pack says which words are left out and why)."""
    title_rx, text_rx = _level_rx()
    t = _norm(title)
    for lv, rx in title_rx:
        if rx.search(t):
            return lv
    body = _norm(text)
    for lv, rx in text_rx:
        if rx.search(body):
            return lv
    return NOT_STATED


@lru_cache(maxsize=1)
def _scope_rx():
    p = pack()
    counts = r"\d[\d.,]*\s*\+?\s*(?:%s)" % "|".join(re.escape(w) for w in p["count_words"])
    areas = sorted(p["one_country_areas"], key=len, reverse=True)
    one = "|".join(re.escape(w) for w in areas)
    single = "|".join(re.escape(w) for w in areas if " " not in w)
    names = {n: cc for cc, ns in p["country_names"].items() if not cc.startswith("_") for n in ns}
    return {"areas": _any_rx(p["multi_country_areas"]), "counts": re.compile(counts, re.I),
            "countries": _any_rx(names), "country_of": names,
            # whole word, or a one-word area at the end of a compound word (GÖTALANDSREGIONEN); a phrase ('state of') needs its own left edge
            "one": re.compile(r"(?<!\w)(?:%s)(?!\w)|(?:%s)(?!\w)" % (one, single), re.I)}


def _several_countries(text):
    rx = _scope_rx()
    if rx["areas"].search(text) or rx["counts"].search(text):
        return True
    # names of one country (United Kingdom, UK, England) count once
    return len({rx["country_of"].get(m.group(0).lower(), m.group(0).lower()) for m in rx["countries"].finditer(text)}) >= 2


def scope(value, quote="", title="", employer="", location=""):
    p = pack()
    v = _norm(value)
    v = p["scope_map"].get(v, v) if not v.startswith("_") else v
    if v not in p["scope_levels"]:
        return NOT_STATED
    if v != REGIONAL:
        return v
    if _several_countries("%s\n%s" % (quote or "", title or "")):
        return REGIONAL
    if _scope_rx()["one"].search("%s\n%s\n%s" % (quote or "", employer or "", location or "")):
        return "local"
    return NOT_STATED


_GENDER_MARK = re.compile(r"[(\[]\s*[a-z*](?:\s*[/|*,]\s*[a-z*])+\s*[)\]]", re.I)     # (m/w/d), [m/f/d], (H/F): not part of the job


def _key_part(s):
    s = _GENDER_MARK.sub(" ", str(s or "").lower())       # a place or team in brackets stays: it can be another job
    return re.sub(r"[^\w]+", " ", s).strip()


def dedupe_key(title, employer):
    t, e = _key_part(title), _key_part(employer).split()
    legal = set(pack()["employer_legal_words"])
    while len(e) > 1 and e[-1] in legal:
        e.pop()
    if not t or not e:
        return None
    return "%s|%s" % (t, " ".join(e))


def duplicates(adverts):
    """{id of a repeat: id of the first advert with the same key}; adverts without a key are never repeats."""
    first, out = {}, {}
    for a in adverts:
        k = dedupe_key(a.get("title"), a.get("employer"))
        if k is None:
            continue
        if k in first:
            out[str(a["id"])] = first[k]
        else:
            first[k] = str(a["id"])
    return out


def _field(rec, name):
    f = rec.get(name)
    return f if isinstance(f, dict) else {"value": NOT_STATED if f is None else f, "quote": ""}


def clean(answer, advert=None):
    """One crunch answer with the rules applied. Each changed field keeps the AI's word as 'raw'; 'fixed' lists the fields changed."""
    out = copy.deepcopy(answer)
    advert = advert or {}
    fixed = []
    ind = _field(answer, "industry")
    old = answer.get("sector", {}).get("value") if isinstance(answer.get("sector"), dict) else None
    new = sector_for_industry(ind.get("value"))
    out["sector"] = {"value": new, "quote": ind.get("quote", ""), "quote_ok": ind.get("quote_ok"), "from": "industry", "raw": old}
    if new != old:
        fixed.append("sector")
    sen = _field(answer, "seniority")
    v = seniority(sen.get("value"))
    if v == NOT_STATED and advert:
        filled = seniority_from_advert(advert.get("title", ""), advert.get("description", ""))
        if filled != NOT_STATED:
            out["seniority"] = dict(sen, value=filled, raw=sen.get("value"), **{"from": "advert words"})
            fixed.append("seniority")
            v = None
    if v is not None and v != sen.get("value"):
        out["seniority"] = dict(sen, value=v, raw=sen.get("value"))
        fixed.append("seniority")
    sc = _field(answer, "scope")
    v = scope(sc.get("value"), sc.get("quote", ""), advert.get("title", ""), advert.get("employer", ""), advert.get("location", ""))
    if v != sc.get("value"):
        out["scope"] = dict(sc, value=v, raw=sc.get("value"))
        fixed.append("scope")
    out["fixed"] = fixed
    if advert:
        out["dedupe_key"] = dedupe_key(advert.get("title"), advert.get("employer"))
    return out
