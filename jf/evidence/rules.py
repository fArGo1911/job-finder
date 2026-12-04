"""The rules around jf/bank.py that the evidence view, the angles and the bias measures need (P5.2 to P5.4). jf/bank.py (the landed P5.1 engine) keeps the file, the provenance gate and the
imports; this file adds what it does not have, as functions over the same bank dict: a checked add (themes known and at most 5, a figure that is in the text, no second copy in
one place, a word list cleaned of hidden characters), checkable facts, an unconfirmed list, and a trash with put back for a deleted statement. BUILT (own rules; checked against jf/bank.py
on 25 Nov: nothing of this was there). Nothing here reads or writes a file except trash.json through trash.py; saving the bank is the caller's act (jf.bank.save)."""
import copy
import re

from .. import bank as _bank
from . import themes as _themes
from . import trash as _trash

STRENGTH_WORDS = {"did": "I did this myself", "led": "I led it", "part": "I was part of it", "similar": "I did something similar"}
MAX_TEXT = 600
MAX_THEMES = 5
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f​-‏‪-‮⁠﻿]")


class BankError(ValueError):
    """A change refused. `code` is a stable word the page maps to copy (bank.error.*); the message is plain English."""
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def clean_text(text):
    """-> (text, hidden characters removed). Line breaks and tabs become one space; other control characters are removed and counted."""
    text = re.sub(r"[\r\n\t]+", " ", str(text or ""))
    n = len(_CONTROL.findall(text))
    return re.sub(r"\s{2,}", " ", _CONTROL.sub("", text)).strip(), n


def checkable_of(text):
    """The parts an employer could check (numbers and years), for 'Check before sending'. Titles, degrees and employers are marked by the item they belong to (P5.5)."""
    out = [{"kind": "date", "span": m.group(0)} for m in re.finditer(r"\b(19|20)\d{2}\b", text)]
    for m in re.finditer(r"\d+(?:[.,]\d+)?%?", text):
        if not any(m.group(0) == o["span"] for o in out):
            out.append({"kind": "number", "span": m.group(0)})
    return out


def get(bank, sid):
    return _bank.find(bank, sid)[0]


def unconfirmed(bank):
    """Statements not usable yet (the 'Not confirmed yet' band, S17 E13)."""
    return [s for s, _ in _bank.statements(bank) if not _bank.usable(s)]


def add_checked(bank, text, strength="did", work_id=None, themes=(), figure="", source="typed", keep_both=False, now=None):
    """jf.bank.add plus the checks the screen promises. Raises BankError: empty, too_long, figure_not_in_text, themes_max, theme, duplicate. -> the new (unconfirmed) statement."""
    text, _removed = clean_text(text)
    if not text:
        raise BankError("empty", "This entry has no text.")
    if len(text) > MAX_TEXT:
        raise BankError("too_long", f"{len(text)} of {MAX_TEXT} characters. Shorten it to save.")
    figure = str(figure or "").strip()
    if figure and figure.lower() not in text.lower():
        raise BankError("figure_not_in_text", "This figure is not in your text. Add it to the text, or remove it.")
    themes = list(dict.fromkeys(themes or ()))
    if len(themes) > MAX_THEMES:
        raise BankError("themes_max", f"Up to {MAX_THEMES} themes. Remove one first.")
    known = {t["id"] for t in _themes.load()}
    if any(t not in known for t in themes):
        raise BankError("theme", "That theme is not one Job Finder offers.")
    if not keep_both:
        for s, owner in _bank.statements(bank):
            same_place = (owner is None and work_id is None) or (owner is not None and work_id and owner.get("x-jf", {}).get("id") == work_id)
            if same_place and s["text"].strip().lower() == text.lower():
                raise BankError("duplicate", "You already have this here.")
    try:
        s = _bank.add(bank, text, strength, source, work_id, now)
    except ValueError as e:
        raise BankError("bad", str(e))
    s["themes"] = themes
    s["checkable"] = checkable_of(text)
    if figure:
        s["figure"] = figure
    return s


def delete_to_trash(bank, sid, trash_path=None, now=None):
    """Remove a statement and keep it in trash.json with its place. -> the trash id. Nothing is saved here: the caller saves the bank (jf.bank.save)."""
    for owner, lst in _bank._holders(bank):
        for i, s in enumerate(lst):
            if s.get("id") == sid:
                home = {"file": "evidence/bank.json", "owner": (owner or {}).get("x-jf", {}).get("id"), "index": i}
                tid = _trash.add("statement", s["text"][:40], home, copy.deepcopy(s), now=now, path=trash_path)
                del lst[i]
                return tid
    raise BankError("missing", "That entry is not here any more.")


def put_back(bank, trash_id, trash_path=None):
    """Return a deleted statement to where it was (to 'not tied to a job' when its job is gone). -> the statement, or None when the trash no longer has it."""
    it = _trash.take(trash_id, path=trash_path)
    if not it:
        return None
    target = None
    for owner, lst in _bank._holders(bank):
        if owner is not None and it["home"].get("owner") and owner.get("x-jf", {}).get("id") == it["home"]["owner"]:
            target = lst
    if target is None:
        target = bank.setdefault("x-jf", {}).setdefault("loose", [])
    target.insert(min(int(it["home"].get("index", len(target))), len(target)), it["payload"])
    return it["payload"]
