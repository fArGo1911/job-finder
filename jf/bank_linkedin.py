"""BM.6 / S73: checking what came in from a LinkedIn data export. The reading and the adding are in jf/bank.py (linkedin_parse, import_linkedin); this is what the person does next:
see what the export holds (entries, counts), tick the drafts one by one (tick, tick_item: a line needs "how much was yours" first, no tick-all), see them grouped by job and whether the job
is already on their CV (groups), leave and come back (waiting), and take away what they have not checked, with an undo (remove_unchecked, restore_removed).
Local only, no network, no AI. Every draft arrives unconfirmed with no strength; only a tick makes it usable (D-10), and a skill, certificate or language never counts as something done."""
import copy
import re

from . import bank as _bank

HOSTS = ("work", "education", "projects", "volunteer")
SHORT = tuple(_bank.SHORT_KINDS)
SOURCE = "import:linkedin"


def entries(bank, source):
    """What the export holds that the bank does not have yet (nothing is written). Raises ValueError: not_linkedin, unreadable, too_large."""
    return _bank.linkedin_parse(bank, source)[0]


def counts(found):
    return _bank.linkedin_counts(found)


def _norm(text):
    return re.sub(r"\s+", " ", str(text or "").lower()).strip()


def items(bank):
    """Every item of the bank that can be ticked as a whole: jobs, studies, projects, volunteering roles and short entries."""
    return [i for s in HOSTS + SHORT for i in bank.get(s) or [] if isinstance(i, dict)]


def _find_item(bank, item_id):
    for section in HOSTS + SHORT:
        for it in bank.get(section) or []:
            if isinstance(it, dict) and (it.get("x-jf") or {}).get("id") == item_id:
                return section, it
    return None, None


def counts_as_used(item):
    """A role or short entry is used only after the person's tick (item level `x-jf.confirmed`)."""
    return bool((item.get("x-jf") or {}).get("confirmed"))


def tick(bank, sid, strength, now=None):
    """'Yes, this is mine' for one line, with how much of it was theirs, in one step (a tick with no choice is refused). Editing the line afterwards unticks it (bank.edit)."""
    _bank._writable(bank)
    s, _ = _bank.find(bank, sid)
    if s is None:
        raise KeyError(sid)
    if strength not in _bank.STRENGTHS:
        raise ValueError("Choose how much of it was yours before you tick it.")
    s["strength"] = strength
    return _bank.confirm(bank, sid, now)


def untick(bank, sid):
    _bank._writable(bank)
    s, _ = _bank.find(bank, sid)
    if s is None:
        raise KeyError(sid)
    s["confirmed"] = False
    s.pop("confirmed_at", None)
    return s


def tick_item(bank, item_id, now=None):
    """'I held this role' (a job that came with no description) or the tick of a skill, certificate or language."""
    _bank._writable(bank)
    _, it = _find_item(bank, item_id)
    if it is None:
        raise KeyError(item_id)
    xj = it.setdefault("x-jf", {})
    xj["confirmed"], xj["confirmed_at"] = True, _bank.now_iso(now)
    return it


def untick_item(bank, item_id):
    _bank._writable(bank)
    _, it = _find_item(bank, item_id)
    if it is None:
        raise KeyError(item_id)
    xj = it.setdefault("x-jf", {})
    xj["confirmed"] = False
    xj.pop("confirmed_at", None)
    return it


def _mine(s):
    return s.get("source") == SOURCE


def waiting(bank):
    """How many drafts still wait for a tick: lines, roles and short entries from the import (the tab badge and the progress line count this)."""
    n = sum(1 for s, _ in _bank.statements(bank) if _mine(s) and not s.get("confirmed"))
    for section in HOSTS + SHORT:
        for it in bank.get(section) or []:
            xj = (it or {}).get("x-jf") or {}
            if xj.get("source") == SOURCE and (xj.get("role_only") or section in SHORT) and not xj.get("confirmed"):
                n += 1
    return n


def _dates(it):
    a, b = it.get("startDate", ""), it.get("endDate", "")
    return "%s - %s" % (a, b) if a and b else a or ""


def groups(bank, cv_employers=()):
    """The review page's groups: one per job, study, project or volunteering role that has drafts or a role-only draft, with whether it is already on the CV (K5).
    -> [{id, section, title, position, dates, on_cv, role_only, confirmed, lines: [{id, text, strength, confirmed}], waiting, checked}]"""
    cv = {_norm(x) for x in cv_employers if _norm(x)}
    out = []
    for section in HOSTS:
        for it in bank.get(section) or []:
            xj = it.get("x-jf") or {}
            lines = [s for s in xj.get("statements") or [] if _mine(s)]
            if not lines and not (xj.get("role_only") and xj.get("source") == SOURCE):
                continue
            title = it.get("institution") if section == "education" else it.get("name")
            position = it.get("studyType") if section == "education" else it.get("position")
            row = [{"id": s["id"], "text": s["text"], "strength": s.get("strength"), "confirmed": bool(s.get("confirmed"))} for s in lines]
            role_wait = 1 if xj.get("role_only") and not xj.get("confirmed") else 0
            out.append({"id": xj.get("id"), "section": section, "title": title or "", "position": position or "", "dates": _dates(it), "on_cv": _norm(title) in cv,
                        "role_only": bool(xj.get("role_only")), "confirmed": bool(xj.get("confirmed")), "lines": row,
                        "waiting": sum(1 for r in row if not r["confirmed"]) + role_wait, "checked": sum(1 for r in row if r["confirmed"]) + (1 if xj.get("role_only") and xj.get("confirmed") else 0)})
    return out


def short_entries(bank):
    """Skills, certificates and languages that came in: [{id, kind, text, confirmed}]."""
    return [{"id": (i.get("x-jf") or {}).get("id"), "kind": _bank.SHORT_KINDS[section], "text": i.get("name", ""), "confirmed": bool((i.get("x-jf") or {}).get("confirmed"))}
            for section in SHORT for i in bank.get(section) or [] if (i.get("x-jf") or {}).get("source") == SOURCE]


def checked_count(bank):
    """Lines, roles and short entries the person has ticked: what is now used for jobs and CVs ({n} in the done line)."""
    n = sum(1 for s, _ in _bank.statements(bank) if _mine(s) and s.get("confirmed"))
    for section in HOSTS:
        n += sum(1 for it in bank.get(section) or [] if (it.get("x-jf") or {}).get("role_only") and (it.get("x-jf") or {}).get("confirmed"))
    return n


def remove_unchecked(bank, batch=None):
    """Takes away what has not been ticked (all import drafts, or one batch's): unticked lines, role-only drafts and short entries, and the items left empty. Ticked ones stay.
    -> a record the page can send back to restore_removed (the Undo of "Moved {n} unchecked drafts to Trash")."""
    _bank._writable(bank)
    rec = {"statements": [], "items": [], "short": []}
    for section in HOSTS:
        keep = []
        for it in bank.get(section) or []:
            xj = it.setdefault("x-jf", {})
            if xj.get("source") == SOURCE and xj.get("role_only") and not xj.get("confirmed") and (not batch or xj.get("import_batch") == batch):
                rec["items"].append({"section": section, "item": copy.deepcopy(it)})
                continue
            took = 0
            for s in list(xj.get("statements") or []):
                if _mine(s) and not s.get("confirmed") and (not batch or s.get("import_batch") == batch):
                    xj["statements"].remove(s)
                    rec["statements"].append({"owner": xj.get("id"), "statement": s})
                    took += 1
            if took and xj.get("source") == SOURCE and not xj.get("statements") and not xj.get("confirmed"):
                rec["items"].append({"section": section, "item": copy.deepcopy(it)})
                continue
            keep.append(it)
        bank[section] = keep
    for section in SHORT:
        keep = []
        for it in bank.get(section) or []:
            xj = it.get("x-jf") or {}
            if xj.get("source") == SOURCE and not xj.get("confirmed") and (not batch or xj.get("import_batch") == batch):
                rec["short"].append({"section": section, "item": it})
            else:
                keep.append(it)
        if section in bank:
            bank[section] = keep
    return rec


def restore_removed(bank, rec):
    """The Undo of remove_unchecked: puts back the items, then the lines on them."""
    _bank._writable(bank)
    for r in rec.get("items") or []:
        if r["section"] in HOSTS:
            it = copy.deepcopy(r["item"])
            it.setdefault("x-jf", {})["statements"] = []
            bank.setdefault(r["section"], []).append(it)
    for r in rec.get("short") or []:
        if r["section"] in SHORT:
            bank.setdefault(r["section"], []).append(r["item"])
    for r in rec.get("statements") or []:
        _, host = _find_item(bank, r["owner"])
        if host is not None:
            host.setdefault("x-jf", {}).setdefault("statements", []).append(r["statement"])
    return waiting(bank)
