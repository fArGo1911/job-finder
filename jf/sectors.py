"""Sector fit by code (LANGUAGE-DESIGN 4.6, MAIN4, 30 Nov 2026). A sector belongs to the employer and is a NACE Rev. 2.1 division (packs/
nace_sectors.json), so the fit never reads a word of a title and is the same in every language. A search's sectors are the ones the person
gave for that search (never filled in for them); an advert's sector is what the crunch read with a checked quote. The fit has three values:
'same' (the two share a division: software and IT services share 62 and 63), 'other' (both are known and share none) and '' (not known).
For offline searches, separate market words broaden queries and explicit work phrases can show a mismatch without assigning an employer a code.
Pure; reads one pack."""
import json
import re
from functools import lru_cache
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent / "packs" / "nace_sectors.json"


@lru_cache(maxsize=1)
def pack():
    """The pack, or empty tables when it is missing or damaged (no sector is then known, so nothing changes)."""
    try:
        d = json.loads(PACK.read_text(encoding="utf-8-sig"))
        return {"divisions": dict(d.get("divisions") or {}), "sectors": {str(k): tuple(v) for k, v in (d.get("sectors") or {}).items()},
                "search_terms": d.get("search_terms") or {}, "explicit_work_terms": d.get("explicit_work_terms") or {}}
    except (OSError, ValueError, AttributeError, TypeError):
        return {"divisions": {}, "sectors": {}, "search_terms": {}, "explicit_work_terms": {}}


def divisions(items):
    """The NACE divisions of sector names or division codes ('telecommunications' -> {'61'}; '62' -> {'62'}); unknown items give nothing."""
    p = pack()
    if isinstance(items, str):
        items = [items]
    out = set()
    for x in items or ():
        k = str(x or "").strip()
        if k in p["divisions"]:
            out.add(k)
        else:
            out.update(p["sectors"].get(k, ()))
    return frozenset(out)


def fit(search_divisions, advert_sector):
    """'same', 'other' or '' (not known) for an advert's sector (a name or codes) against a search's divisions."""
    mine, theirs = frozenset(search_divisions or ()), divisions(advert_sector)
    if not mine or not theirs:
        return ""
    return "same" if mine & theirs else "other"


def market_terms(selected, languages):
    """Short sector queries, chosen only from sectors the person requested."""
    data = {key.casefold(): words for key, words in pack().get("search_terms", {}).items()}
    words = []
    for sector in selected or ():
        names = data.get(str(sector).strip().casefold(), {})
        words.extend(next((names[lang] for lang in languages if names.get(lang)), names.get("en", ())))
    return list(dict.fromkeys(words))


def translated_scope(word, languages):
    """Translate a known sector query word without dropping the qualifier from a title."""
    for labels in pack().get("search_terms", {}).values():
        if any(word.casefold() == label.casefold() for words in labels.values() for label in words):
            return next((labels[lang][0] for lang in languages if labels.get(lang)), word)
    return word


def known_search_term(word):
    key = word.casefold()
    return any(key == label.casefold() for names in pack().get("search_terms", {}).values()
               for labels in names.values() for label in labels)


@lru_cache(maxsize=1)
def _explicit_terms():
    return {code: re.compile(r"(?<!\w)(?:" + "|".join(re.escape(term) for term in words) + r")(?!\w)", re.I)
            for code, words in pack().get("explicit_work_terms", {}).items() if words}


_WORK_CONTEXT = re.compile(r"\b(?:sell\w*|sales|selling|försälj\w*|sälj\w*|we (?:are|build|develop|provide)|vi (?:är|bygger|utvecklar|erbjuder))\b", re.I)
_OFFER = re.compile(r"\b(?:(?:our|the) (?:product|service|portfolio)\w*|(?:vår[at]?|våra) (?:produkt|tjänst|portfölj)\w*|"
                    r"is (?:a|the) (?:global |market )?leader in|"
                    r"(?:has|offers|provides) (?:an? )?(?:[\w-]+ ){0,3}portfolio of|"
                    r"(?:is|är) .{0,55} (?:business|provider|manufacturer|bolag|företag|leverantör|aktör)\w*)\b", re.I)
_SOFTWARE_PRODUCT = re.compile(r"\b(?:cloud-based|molnbaserad\w*) (?:[\w-]+ ){0,2}(?:software|platform|management|mjukvara|plattform)\b", re.I)
_CUSTOMER_OR_EXPERIENCE = re.compile(r"\b(?:sell(?:ing|s)? to|sälj(?:er|a) till|customer\w*|client\w*|kunder|experience (?:in|of|with)|erfarenhet)\b", re.I)


def described_work(title, advert):
    """Recognise an explicit sector of the work, without treating employers, customers or generic skills as sector evidence."""
    from jf import negation

    def named(text):
        return frozenset(code for code, rx in _explicit_terms().items()
                         if any(not negation.negated(text, m.start(), m.end()) for m in rx.finditer(text)))

    if got := named(title):
        return got
    clauses = re.split(r"(?<=[.!?;])\s+|\n", advert or "")
    codes = set()
    for clause in clauses:
        if _OFFER.search(clause):
            codes.update(named(clause))
            if _SOFTWARE_PRODUCT.search(clause):
                codes.add("62")
        elif _WORK_CONTEXT.search(clause) and not _CUSTOMER_OR_EXPERIENCE.search(clause):
            codes.update(named(clause))
    return frozenset(codes)
