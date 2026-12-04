"""The pay an advert STATES (CV7, 30 Nov 2026), for the person's pay floor (jf/pay_floor.below: a stated pay below the floor may hide an advert;
no stated pay never does). Rule-based in the manner of SearchSteward/salary-parser (MIT, read 30 Nov 2026): an amount counts only inside a
sentence that names pay, with a currency next to it and a period (year, month, hour) after it or named once in the sentence; anything
less is 'not stated'. A sign that means different currencies in different countries ('kr', '$') counts only when the advert's country says
which. Never guesses, never converts currencies. Words are in packs/pay_words.json (every language there). Pure; reads one pack.
  stated(text, country="") -> {"amount": low end (a number), "currency": "SEK", "period": "year"|"month"|"hour"} or None"""
import json
import re
from functools import lru_cache
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent / "packs" / "pay_words.json"
_NUM = r"\d{1,3}(?:[   .,']\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?"
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-ZÅÄÖÜÉ])|\n+")


@lru_cache(maxsize=1)
def _pack():
    """The compiled pack; empty (nothing is ever stated) when the pack is missing or damaged."""
    try:
        d = json.loads(PACK.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    signs = {str(k): str(v) for k, v in (d.get("currency_signs") or {}).items()}
    local = {str(k): {str(c).lower(): str(x) for c, x in (v or {}).items()} for k, v in (d.get("country_signs") or {}).items()}
    codes = [str(c).upper() for c in d.get("currency_codes") or []]
    thousand = [str(t).lower() for t in d.get("thousand_words") or []]
    cur = "|".join(re.escape(s) for s in sorted(list(signs) + list(local) + codes, key=len, reverse=True))
    th = "|".join(re.escape(t) for t in sorted(thousand, key=len, reverse=True))
    cur_rx = r"(?:(?<![A-Za-z])(?:%s)(?![A-Za-z]))" % cur
    one = r"(?P<c{i}>%s)?\s*(?P<n{i}>%s)\s*(?P<k{i}>(?<=\d)(?:%s)(?![A-Za-z])|(?<=\s)(?:%s)(?![A-Za-z]))?\s*(?P<d{i}>%s)?" % (cur_rx, _NUM, th, th, cur_rx)
    amount = re.compile(one.replace("{i}", "1") + r"(?:\s*(?:-|–|—|to|till|bis|à|a)\s*" + one.replace("{i}", "2") + ")?", re.I)
    periods = {}
    for kind, ws in (d.get("periods") or {}).items():
        for w in ws:
            periods[str(w).lower()] = str(kind)
    pw = "|".join(re.escape(w) for w in sorted(periods, key=len, reverse=True))
    per = "|".join(re.escape(str(w)) for w in sorted(d.get("per_words") or [], key=len, reverse=True))
    after = re.compile(r"^\s*(?:(?:%s)\s*){0,2}(?P<p>%s)(?![\wåäöüéæø])" % (per, pw), re.I)          # '€ brutto monatlich', '€ bruts par mois'
    anywhere = re.compile(r"(?<![\wåäöüéæø])(?P<p>%s)(?![\wåäöüéæø])" % pw, re.I)
    paywords = re.compile(r"(?<![\wåäöüéæø])(?:%s)(?![\wåäöüéæø])" % "|".join(re.escape(str(w)) for w in d.get("pay_words") or []), re.I)
    notpay = re.compile(r"(?<![\wåäöüéæø])(?:%s)(?![\wåäöüéæø])" % "|".join(re.escape(str(w)) for w in d.get("not_pay") or []), re.I)
    other = "|".join(re.escape(str(w)) for w in sorted(d.get("other_periods") or [], key=len, reverse=True))
    other_after = re.compile(r"^\s*(?:(?:%s)\s*){0,2}(?:%s)(?![\wåäöüéæø])" % (per, other), re.I)
    return {"signs": signs, "local": local, "codes": set(codes), "amount": amount, "after": after, "anywhere": anywhere,
            "periods": periods, "pay": paywords, "notpay": notpay, "other_after": other_after, "thousand": set(thousand),
            "plus": {str(w).lower() for w in d.get("plus_words") or []}}


def _words_before(text, n):
    return " ".join(text.split()[-n:])


def _words_after(text, n):
    return " ".join(text.split()[:n])


def _number(s):
    """'50,000' / '50 000' / '50.000' / '4,5' / '45.50' -> float, or None."""
    s = re.sub(r"[   ']", "", s)
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", s):
        return float(re.sub(r"[.,]", "", s))
    m = re.fullmatch(r"(\d{1,3}(?:[.,]\d{3})+)[.,](\d{1,2})", s)
    if m:
        return float(re.sub(r"[.,]", "", m.group(1)) + "." + m.group(2))
    try:
        return float(s.replace(",", "."))
    except ValueError:
        return None


def _currency(sign, country, p):
    if not sign:
        return ""
    up = sign.upper()
    if up in p["codes"]:
        return up
    if sign in p["signs"]:
        return p["signs"][sign]
    low = sign.lower()
    for k, by in p["local"].items():
        if k.lower() == low:
            return by.get(str(country or "").lower(), "")          # 'kr' in an advert of unknown country: not stated (never a guess)
    return ""


PAY_NEAR = 4          # words: the pay word must stand this close before the amount ('Salary:', 'ein Bruttogehalt von', 'a salary of')
NOT_PAY_NEAR = 3      # words: a bonus, allowance or budget word this close before the amount or after its period makes it not the pay


def stated(text, country=""):
    """The pay the advert states with its currency and period, as the low end of a range; None when none is stated in full. An amount
    counts only with a pay word just before it, no bonus/allowance/budget word next to it, and its own period (a pay per day or week is
    not one the floor knows: not stated). When two amounts count, the higher one a year is taken: never hide on a doubt."""
    p = _pack()
    if not p:
        return None
    from jf.pay_floor import PERIODS
    found = []
    for sent in _SENT.split(str(text or "")):
        if not p["pay"].search(sent):
            continue
        for m in p["amount"].finditer(sent):
            before, rest = sent[:m.start()], sent[m.end():]
            if not p["pay"].search(_words_before(before, PAY_NEAR)):
                continue
            sign = m.group("c1") or m.group("d1") or m.group("c2") or m.group("d2")
            k = (m.group("k1") or m.group("k2") or "").lower()          # '45 to 55k': the thousand word counts for both ends
            if not sign and k.startswith("tkr"):
                sign = "kr"
            cur = _currency(sign, country, p)
            low = _number(m.group("n1"))
            if not cur or not low:
                continue
            if k:
                low *= 1000
            got = p["after"].match(rest)
            if got:
                period, tail = p["periods"][got.group("p").lower()], rest[got.end():]
            elif p["other_after"].match(rest):
                continue                                              # '£150 per day': a period the floor does not know, never another one from the sentence
            else:
                kinds = {p["periods"][x.group("p").lower()] for x in p["anywhere"].finditer(_words_before(before, PAY_NEAR + 2))}
                period, tail = (next(iter(kinds)) if len(kinds) == 1 else ""), rest
            after_words = _words_after(tail, NOT_PAY_NEAR)
            if after_words.split() and after_words.split()[0].strip(",.;:").lower() in p["plus"]:
                after_words = ""                                      # '50k a year plus bonus': the bonus comes on top of the pay
            if not period or p["notpay"].search(_words_before(before, NOT_PAY_NEAR) + " " + after_words):
                continue
            found.append({"amount": low, "currency": cur, "period": period})
    if not found:
        return None
    return max(found, key=lambda x: x["amount"] * PERIODS[x["period"]])
