"""The Trash (S27, J14.2) over jf/evidence/trash.py: what the person deleted waits 30 days and goes back exactly where it was.

store      <profile>/trash.json  {items:[{id, kind, label, deleted_at, home{file, path, index, screen}, payload}]}  (jf.evidence.trash writes it)
view()     the list for the screen: kind headings in a fixed order, newest first, days left; no file path, id or json path in a row
put_back() one or many; each goes into its home file at its old index, byte for byte when the file kept its layout; returns what Undo needs
undo_put_back() sends them back to Trash with their ORIGINAL deleted date
delete_one() / empty()  for good, only with confirmed=True; the dated copies of trash.json (state/backups) are cleaned too, so "for good" is true
prune()    items older than 30 days (call on start)
Legacy CV trash (cvs/trash/<file>) is shown as CV items and put back to cvs/ ("<name> (put back)" when the name is taken).
Everything works on the profile folder it is given. Kind: local files only."""
import json
import re
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from ..evidence import trash as store

KEEP_DAYS = store.KEEP_DAYS
KIND_ORDER = ("cv", "application", "answer", "statement", "angle", "contact", "employer", "recruiter", "place", "report")
# kind -> (singular, heading, "from" screen name, route)
KIND_WORD = {"cv": ("CV", "CVs", "CVs", "#/cvs"), "application": ("Application", "Applications", "Applications", "#/applications"),
             "answer": ("Answer", "Answers", "Answers", "#/answers"), "statement": ("Experience", "Experience", "Experience", "#/bank"),
             "contact": ("Contact", "Contacts", "Contacts", "#/contacts"), "employer": ("Employer", "Employers", "Employers", "#/employers"),
             "recruiter": ("Recruiter", "Recruiters", "Recruiters", "#/recruiters"), "place": ("Place", "Places", "Places", "#/places"),
             "report": ("Report", "Reports", "Reports", "#/reports"), "angle": ("Angle", "Angles", "Angles", "#/bank")}
LEGACY = "cvfile:"
_TOKEN = re.compile(r"([^.\[\]]+)|\[(\d+)\]")


def _path(profile):
    return Path(profile) / "trash.json"


def _now(now):
    return now or datetime.now(timezone.utc).astimezone()


def _when(text, fallback):
    try:
        d = datetime.fromisoformat(text)
        return d if d.tzinfo else d.replace(tzinfo=fallback.tzinfo)
    except (TypeError, ValueError):
        return fallback


def _days_left(deleted, now):
    return max(0, KEEP_DAYS - (_now(now) - _when(deleted, _now(now))).days)


def _legacy(profile):
    folder = Path(profile) / "cvs" / "trash"
    out = []
    if folder.is_dir():
        for f in sorted(folder.iterdir()):
            if f.is_file():
                out.append({"id": LEGACY + f.name, "kind": "cv", "label": f.name,
                            "deleted_at": datetime.fromtimestamp(f.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
                            "home": {"screen": KIND_WORD["cv"][3]}, "payload": {}})
    return out


def _detail(payload):
    """The item's own words, for Show details: its text values with spaces in them, never an id or a path."""
    if not isinstance(payload, dict):
        return ""
    return " · ".join(v for v in payload.values() if isinstance(v, str) and " " in v)[:400]


def _row(it, now):
    kind = it.get("kind", "")
    word = KIND_WORD.get(kind, (kind.capitalize(), kind.capitalize(), kind.capitalize(), "#/"))
    left = _days_left(it.get("deleted_at"), now)
    home = it.get("home") or {}
    return {"id": it["id"], "kind": kind, "label": str(it.get("label", ""))[:80], "from": word[2], "screen": home.get("screen") or word[3],
            "deleted_at": it.get("deleted_at", ""), "days_left": left, "last_day": left <= 1, "detail": _detail(it.get("payload"))}


def view(profile, now=None):
    """-> {count, keep_days, groups:[{kind, title, count, items:[row]}]} with the kinds in S27's fixed order, newest deleted first in each."""
    items = store.items(_path(profile)) + _legacy(profile)
    by = {}
    for it in items:
        by.setdefault(it.get("kind", ""), []).append(it)
    order = [k for k in KIND_ORDER if k in by] + sorted(k for k in by if k not in KIND_ORDER)
    groups = []
    for k in order:
        rows = [_row(i, now) for i in sorted(by[k], key=lambda i: i.get("deleted_at", ""), reverse=True)]
        groups.append({"kind": k, "title": KIND_WORD.get(k, (k, k.capitalize(), "", ""))[1], "count": len(rows), "items": rows})
    return {"count": len(items), "keep_days": KEEP_DAYS, "groups": groups}


# ---- put back -------------------------------------------------------------------------------------------------------------------------

def _read_home(profile, home):
    """-> (file, doc, text, list) or raises KeyError('home_gone')."""
    f = Path(profile) / str(home.get("file", ""))
    try:
        f.resolve().relative_to(Path(profile).resolve())      # a home.file from trash.json ('../x.json', an absolute path) must stay inside the profile
    except (ValueError, OSError):
        raise KeyError("home_gone")
    try:
        text = f.read_text(encoding="utf-8")
        doc = json.loads(text.lstrip("﻿"))
    except (OSError, ValueError):
        raise KeyError("home_gone")
    node = doc
    try:
        where = home.get("path", "")
        if isinstance(where, (list, tuple)):                  # a home named as a list of keys (the Reports list is ["reports"])
            for key in where:
                node = node[key]
        else:
            for name, idx in _TOKEN.findall(str(where)):
                node = node[int(idx)] if idx != "" and name == "" else node[name]
    except (KeyError, IndexError, TypeError):
        raise KeyError("home_gone")
    if not isinstance(node, list):
        raise KeyError("home_gone")
    return f, doc, text, node


def _dump(doc, original):
    """Write the document in the layout the file already had (indent and final newline), so a delete then a put back changes no byte."""
    m = re.search(r"\n( +)\S", original)
    out = json.dumps(doc, indent=len(m.group(1)) if m else None, ensure_ascii=False)
    return out + ("\n" if original.endswith("\n") else "")


_SETTINGS_FILES = ("config.json", "employers.json", "recruiters.json", "marks.json", "learned.json")


def _save_home(f, doc, text):
    if f.name in _SETTINGS_FILES:          # a settings file gets its dated copy first, like every other save, so Settings history and its Undo see this change
        from jf.core import safefile
        try:
            safefile.backup(f, force=True)
        except OSError:
            pass
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(_dump(doc, text), encoding="utf-8")
    tmp.replace(f)


def _saved_kind(item):
    home = item.get("home") or {}
    if item["kind"] == "statement" and home.get("file") == "evidence/bank.json" and "owner" in home:
        return "statement"
    if home.get("record") == item["kind"]:
        return item["kind"]
    return None


def _change_saved(profile, item, restore):
    """Use each record's own storage and refuse to replace a newer live version."""
    kind, home, payload = _saved_kind(item), item["home"], item["payload"]
    root = Path(profile)
    if kind == "answer":
        from jf.cv import tailor
        return tailor.restore_answer(root / "answer_bank.db", payload["values"], restore)
    if kind == "contact":
        from jf.tracker import people, store as tracker
        folder = root / "tracker"
        contacts = tracker.load_contacts(folder)
        cid = home["id"]
        current = contacts["contacts"].get(cid)
        if restore and current is None:
            people.restore_contact(contacts, cid, payload)
        elif not restore and current == payload:
            people.delete_contact(tracker.load_applications(folder), contacts, cid)
        else:
            return False
        tracker.save_contacts(contacts, folder)
        return True
    if kind == "statement":
        from jf import bank
        f = root / "evidence" / "bank.json"
        data = bank.load(f)
        current, _ = bank.find(data, payload["id"])
        if restore and current is None and not bank.read_only(data):
            owner_id = home["owner"]
            lines = next((lines for owner, lines in bank._holders(data)
                          if owner_id and (owner or {}).get("x-jf", {}).get("id") == owner_id), data["x-jf"]["loose"])
            lines.insert(home["index"], payload)
        elif not restore and current == payload:
            bank.remove(data, payload["id"])
        else:
            return False
        bank.save(f, data)
        return True
    if kind == "place":
        from jf.profile import config_secrets, places
        from jf.core import safefile
        f = root / "config.json"
        original = f.read_text(encoding="utf-8-sig")
        cfg = json.loads(original)
        if restore:
            updated = places.restore_place(cfg, payload)
        elif (cfg.get("locations") or {}).get(payload["city"]) == payload["entry"]:
            _, updated = places.remove_place(cfg, payload["city"])
        else:
            return False
        if updated is None:
            return False
        config_secrets.copy_redacted(f, root / f"config.backup-{datetime.now():%Y%m%d-%H%M%S}.json")
        updated.pop("profile_summary", None)
        safefile.write_atomic(f, _dump(updated, original), keep_backup=False)
        return True
    return False


def _put_one(profile, it, allow_copy):
    """-> (record, None) or (None, reason)."""
    if it["id"].startswith(LEGACY):
        src = Path(profile) / "cvs" / "trash" / it["id"][len(LEGACY):]
        dst = Path(profile) / "cvs" / src.name
        if dst.exists():
            dst = dst.with_name(f"{dst.stem} (put back){dst.suffix}")
        if not src.is_file():
            return None, "home_gone"
        shutil.move(str(src), str(dst))
        return {"item": it, "legacy": [str(dst), str(src)]}, None
    home, payload = it.get("home") or {}, it.get("payload")
    if _saved_kind(it):
        try:
            restored = _change_saved(profile, it, restore=True)
        except (KeyError, OSError, sqlite3.Error, TypeError, ValueError):
            return None, "home_gone"
        return ({"item": it, "saved_record": True}, None) if restored else (None, "record_conflict")
    try:
        f, doc, text, lst = _read_home(profile, home)
    except KeyError:
        return None, "home_gone"
    pid = payload.get("id") if isinstance(payload, dict) else None
    clash = pid is not None and any(isinstance(e, dict) and e.get("id") == pid for e in lst)
    if clash and not allow_copy:
        return None, "duplicate"
    payload = json.loads(json.dumps(payload))
    if clash:
        payload["id"] = f"{pid}_copy"
    idx = min(int(home.get("index", len(lst))), len(lst))
    lst.insert(idx, payload)
    _save_home(f, doc, text)
    return {"item": it, "file": home.get("file"), "path": home.get("path", ""), "index": idx, "payload": payload}, None


def put_back(profile, ids, now=None, allow_copy=False):
    """-> {ok, put_back:[ids], failed:[{id, reason}], undo:[..]}. reason: home_gone | duplicate (ask, then call again with allow_copy=True) | gone."""
    path, done, failed, undo = _path(profile), [], [], []
    held = {i["id"]: i for i in store.items(path) + _legacy(profile)}
    wanted = set(ids)
    for tid in reversed([i for i in held if i in wanted]):        # file order is deletion order: put the LATEST deletion back first
        rec, why = _put_one(profile, held[tid], allow_copy)
        if rec is None:
            failed.append({"id": tid, "reason": why})
            continue
        if not tid.startswith(LEGACY):
            store.take(tid, path)
        done.append(tid)
        undo.append(rec)
    failed += [{"id": t, "reason": "gone"} for t in ids if t not in held]
    return {"ok": not failed, "put_back": done, "failed": failed, "undo": undo}


def _legacy_pair(profile, pair):
    """(dst, src) when both name a file directly in <profile>/cvs and <profile>/cvs/trash; else None. The page sends these back in the Undo request."""
    try:
        dst, src = Path(str(pair[0])).resolve(), Path(str(pair[1])).resolve()
        base = Path(profile).resolve() / "cvs"
    except (OSError, TypeError, IndexError, ValueError):
        return None
    return (dst, src) if dst.parent == base and src.parent == base / "trash" else None


def undo_put_back(profile, undo):
    """Take each put-back item out of its home again and send it back to Trash with its ORIGINAL id and deleted date."""
    path = _path(profile)
    data = store._load(path)
    failed = []
    for rec in reversed(undo):
        if not isinstance(rec, dict):
            continue
        if "legacy" in rec:
            paths_ = _legacy_pair(profile, rec["legacy"])
            if paths_:                                       # only a CV inside this profile's cvs\ folder and its cvs	rash\ ever moves (A2 #8)
                dst, src = paths_
                src.parent.mkdir(parents=True, exist_ok=True)
                if dst.is_file() and not src.exists():
                    shutil.move(str(dst), str(src))
            continue
        item = rec.get("item")
        if rec.get("saved_record") and isinstance(item, dict):
            try:
                removed = _change_saved(profile, item, restore=False)
            except (KeyError, OSError, sqlite3.Error, TypeError, ValueError):
                removed = False
            if removed:
                data["items"].append(item)
            else:
                failed.append(item.get("id"))
            continue
        if not (isinstance(item, dict) and isinstance(item.get("id"), str) and isinstance(rec.get("file"), str)):
            continue
        try:
            f, doc, text, lst = _read_home(profile, {"file": rec["file"], "path": rec.get("path", "")})
        except KeyError:
            data["items"].append(rec["item"])          # its home is gone: the item must not be lost, it goes back to Trash
            continue
        for i in (rec["index"], *range(len(lst))):
            if 0 <= i < len(lst) and lst[i] == rec["payload"]:
                del lst[i]
                break
        _save_home(f, doc, text)
        data["items"].append(rec["item"])
    store._save(path, data)
    return {"ok": not failed}


# ---- for good -------------------------------------------------------------------------------------------------------------------------

def _clean_copies(profile, only_id=None):
    folder = Path(profile) / "state" / "backups"
    for f in (folder.glob("trash-*.json") if folder.is_dir() else ()):
        try:
            if only_id is None:
                f.unlink()
                continue
            d = json.loads(f.read_text(encoding="utf-8"))
            d["items"] = [i for i in d.get("items", []) if i.get("id") != only_id]
            f.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        except (OSError, ValueError):
            continue


def delete_one(profile, trash_id, confirmed=False):
    if not confirmed:
        return {"ok": False, "text": "This cannot be undone. Nothing was deleted."}
    if trash_id.startswith(LEGACY):
        if trash_id not in {i["id"] for i in _legacy(profile)}:          # only a file that is really in cvs/trash
            return {"ok": False, "text": "That item is not in Trash any more."}
        (Path(profile) / "cvs" / "trash" / trash_id[len(LEGACY):]).unlink(missing_ok=True)
        return {"ok": True, "text": "Deleted for good."}
    it = store.take(trash_id, _path(profile))
    _clean_copies(profile, trash_id)
    return {"ok": it is not None, "text": "Deleted for good." if it else "That item is not in Trash any more."}


def empty(profile, confirmed=False):
    if not confirmed:
        return {"ok": False, "deleted": 0, "text": "Nothing was deleted: the dialog was not confirmed."}
    legacy = _legacy(profile)
    n = store.empty(_path(profile))
    _clean_copies(profile)
    for it in legacy:
        (Path(profile) / "cvs" / "trash" / it["id"][len(LEGACY):]).unlink(missing_ok=True)
    total = n + len(legacy)
    return {"ok": True, "deleted": total, "text": f"Trash emptied: {total} items deleted for good. Backups made before today may still hold them."}


def prune(profile, now=None):
    """Items older than 30 days go (run on start). -> how many."""
    return store.purge(now, _path(profile))
