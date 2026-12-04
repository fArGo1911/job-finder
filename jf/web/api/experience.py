"""Your experience (S17, S73): the page's calls /api/experience/<action>. The logic is jf/bank.py and jf/bank_linkedin.py; this reads and writes the bank file (evidence/bank.json) and
answers in plain words from packs/experience_copy.json (the page holds none of its own). Local only: a LinkedIn export is read from this PC, nothing is sent anywhere (D-01, D-10).
Nothing is added without a tick: preview writes nothing, import adds only the ticked keys as drafts, and a draft is used only after its own tick."""
import base64
import binascii
import json
from pathlib import Path

from jf import bank as B, bank_linkedin as BL
from jf.core import paths

COPY = Path(__file__).resolve().parents[3] / "packs" / "experience_copy.json"
ACTIONS = ("list", "preview", "upload", "import", "undo", "tick", "untick", "tick_item", "untick_item", "edit", "remove", "remove_unchecked", "restore", "restore_trash")
_held = {}                      # {token: bytes}: a file chosen in the browser, kept in memory only, never on disk (S73 E2); the last three only
UPLOAD_MAX = 18 * 1024 * 1024   # the server reads at most 25 MB of request (base64 is a third larger)


def deck():
    from jf import pack_copy
    return pack_copy.current("experience_copy")


def bank_file():
    return paths.P("evidence", "bank.json")


def _say(key, **kw):
    text = str(deck().get(key, ""))
    for k, v in kw.items():
        text = text.replace("{%s}" % k, str(v))
    return text


def _refuse(code):
    return {"ok": False, "code": code, "message": _say("err_" + code) or _say("err_unreadable"), "button": _say("choose_another")}


def _source(b):
    """The file to read: a held upload (token) or a path typed or pasted (quotes stripped). -> (source, file name) or (None, '')."""
    tok = str(b.get("token") or "")
    if tok in _held:
        return _held[tok], str(b.get("name") or "")[:120]
    p = str(b.get("path") or "").strip().strip('"').strip("'").strip()
    return (Path(p), Path(p).name) if p else (None, "")


def _cv_employers(bank):
    """The jobs already on the person's CV: the bank's own work items that did not come from this import (NV: reuse the S44 E9 match helper when it lands)."""
    return [w.get("name", "") for w in bank.get("work") or [] if isinstance(w, dict) and (w.get("x-jf") or {}).get("source") != BL.SOURCE]


def _page(bank):
    return {"waiting": BL.waiting(bank), "checked": BL.checked_count(bank), "groups": BL.groups(bank, _cv_employers(bank)), "short": BL.short_entries(bank),
            "own": [{"id": s["id"], "text": s["text"], "strength": s.get("strength")} for s, _ in B.statements(bank) if s.get("confirmed") and s.get("source") != BL.SOURCE],
            "read_only": B.read_only(bank), "strengths": list(B.STRENGTHS), "imports": len((bank.get("x-jf") or {}).get("imports") or [])}


def _entry(e):
    return {"key": e["key"], "kind": e["kind"], "section": e["section"], "title": e["title"], "position": e["position"],
            "dates": " - ".join(x for x in (e["start"], e["end"]) if x) if e["start"] and e["end"] else e["start"], "text": e["text"]}


def call(action, b):
    b = b if isinstance(b, dict) else {}
    path = bank_file()
    bank = B.load(path)
    try:
        if action == "list":
            return dict({"ok": True, "copy": deck()}, **_page(bank))
        if action == "upload":
            try:
                raw = base64.b64decode(str(b.get("data") or ""), validate=True)
            except (binascii.Error, ValueError):
                return _refuse("unreadable")
            if not raw:
                return _refuse("no_file")
            if str(b.get("name") or "").lower().endswith(".csv"):        # E9-12: one file out of the export, not the export
                return _refuse("csv")
            if len(raw) > UPLOAD_MAX:
                return _refuse("too_large")
            tok = B.new_id("up")
            _held[tok] = raw
            while len(_held) > 3:
                _held.pop(next(iter(_held)))
            return dict(call("preview", {"token": tok, "name": b.get("name")}), token=tok, name=str(b.get("name") or "")[:120])
        if action == "preview":
            src, _name = _source(b)
            if src is None:
                return _refuse("no_file")
            found = BL.entries(bank, src)
            _e, meta = B.linkedin_parse(bank, src)
            return {"ok": True, "entries": [_entry(e) for e in found], "counts": BL.counts(found), "already": meta["already"] + meta["already_other"], "files": meta["files"],
                    "skipped": meta["skipped"], "read_only": B.read_only(bank), "nothing_new": not found}
        if action == "import":
            src, name = _source(b)
            if src is None:
                return _refuse("no_file")
            keys = {k for k in (b.get("keys") or []) if isinstance(k, str)}
            if not keys:
                return {"ok": True, "added": 0, "message": _say("nothing_ticked")}
            r = B.import_linkedin(bank, src, only=keys, file_name=name)
            n = len(r["added"]) + len(r["roles"]) + len(r["short"])
            if n:
                B.save(path, bank)
            return dict({"ok": True, "added": n, "already": r["already"], "batch": r["batch"] if n else "", "message": _say("added", n=n, k=r["already"])}, **_page(bank))
        if action == "undo":
            batch = str(b.get("batch") or "")
            gone = B.remove_import(bank, {"batch": batch}) if batch else 0
            B.save(path, bank)
            return dict({"ok": True, "removed": gone}, **_page(bank))
        if action in ("tick", "untick", "tick_item", "untick_item"):
            fn = {"tick": lambda: BL.tick(bank, str(b.get("id")), str(b.get("strength") or "")), "untick": lambda: BL.untick(bank, str(b.get("id"))),
                  "tick_item": lambda: BL.tick_item(bank, str(b.get("id"))), "untick_item": lambda: BL.untick_item(bank, str(b.get("id")))}[action]
            try:
                fn()
            except KeyError:
                return {"ok": False, "code": "changed", "message": _say("err_changed"), "button": _say("reload")}
            except ValueError:
                return {"ok": False, "code": "need_strength", "message": _say("tick_need")}
            B.save(path, bank)
            return dict({"ok": True}, **_page(bank))
        if action == "edit":
            try:
                B.edit(bank, str(b.get("id")), str(b.get("text") or ""))
            except KeyError:
                return {"ok": False, "code": "changed", "message": _say("err_changed"), "button": _say("reload")}
            except ValueError:
                return {"ok": False, "code": "bad_text", "message": _say("err_text")}
            B.save(path, bank)
            return dict({"ok": True}, **_page(bank))
        if action == "remove":
            s, _ = B.find(bank, str(b.get("id")))
            if s is None:
                return {"ok": False, "code": "changed", "message": _say("err_changed"), "button": _say("reload")}
            if B.read_only(bank):
                raise B.ReadOnly
            from jf.evidence import rules
            tid = rules.delete_to_trash(bank, s["id"])
            B.save(path, bank)
            return dict({"ok": True, "trash_id": tid, "message": _say("removed_one")}, **_page(bank))
        if action == "remove_unchecked":
            rec = BL.remove_unchecked(bank, str(b.get("batch") or "") or None)
            n = len(rec["statements"]) + len(rec["items"]) + len(rec["short"])
            if n:
                B.save(path, bank)
            return dict({"ok": True, "record": rec, "message": _say("removed", n=len(rec["statements"]) + sum(1 for i in rec["items"] if i["item"].get("x-jf", {}).get("role_only")) + len(rec["short"]))}, **_page(bank))
        if action == "restore":
            rec = b.get("record") if isinstance(b.get("record"), dict) else {}
            BL.restore_removed(bank, rec)
            B.save(path, bank)
            return dict({"ok": True}, **_page(bank))
        if action == "restore_trash":
            from jf.data import trash
            ids = [str(b.get("id") or "")]
            if not trash.put_back(paths.profile_dir(), ids)["ok"]:
                return {"ok": False, "message": _say("err_changed")}
            return dict({"ok": True}, **_page(B.load(path)))
    except B.ReadOnly:
        return {"ok": False, "code": "read_only", "message": _say("err_read_only")}
    except ValueError as e:
        return _refuse(str(e) if str(e) in ("not_linkedin", "unreadable", "too_large") else "unreadable")
    return {"ok": False, "code": "unknown", "message": _say("err_unreadable")}


def experience(h, p, b, ctx):
    action = p.rsplit("/", 1)[1]
    if action not in ACTIONS:
        return h.reply(404, {"error": "not found"})
    return h.reply(200, call(action, b))


ROUTES = {}
PREFIXES = {"/api/experience/": experience}
