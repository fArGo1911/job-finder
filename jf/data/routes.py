"""The 'Your data' routes for the page (added to jf.setup_api.ROUTES, prefix data/). Each is fn(body, svc) -> dict; a refusal is
{ok: False, code, message, button} (the same shape as the wizard's), never a bare text and never a raise.
Everything works on the profile in use (jf.core.paths.profile_dir()); nothing here reads or writes any other.

  data/summary                      the page's one read (last backup, counts, Trash count, put-back offers, upgrade status)
  data/backup_now                   a backup of this profile into its backups folder
  data/restore/backups              backups found for this profile
  data/restore/check {zip}          check a backup (reads only): kind, counts, modes, and rows (Now / In backup / Difference) per mode
  data/restore/run {zip, mode}      mode merge | replace; -> {before_dir, safety_zip, added, counts, reenter[...]}
  data/restore/undo {before_dir}    Undo, and the 30-day "Put back what you had before the restore"
  data/trash/view | put_back {ids, allow_copy} | undo {undo} | delete_one {id, confirmed} | empty {confirmed}
  data/history/files | versions {name} | diff {name, id} | put_back {name, id, mode} | put_back_one {name, id, key} | undo {name, undo}
  data/delete/preview | run {confirmed, permanent?} | undo {folder}
  data/browser/save {hidden_employers, drafts, marks}   (S67 E2: a new marks_exports/browser-<date>.json)
  data/upgrade/earlier | status | run {confirmed} | undo"""
from jf.core import paths
from . import erase, history, overview, restore, trash

BUTTONS = {"not_zip": "Choose another file", "not_backup": "Choose another file", "damaged": "Choose another file", "newer": "Choose another file",
           "locked": "Choose another file", "too_big": "Choose another file", "unreadable": "Try again", "stopped": "Close", "bad_request": "Close",
           "search": "Close", "refused": "Close", "failed": "Try again", "not_confirmed": "Close", "nothing": "Close", "home_gone": "Close", "bad_path": "Choose another file"}


def refuse(code, message, button=None):
    return {"ok": False, "code": code, "message": message, "button": button or BUTTONS.get(code, "Close")}


def _need(b, *names):
    miss = [n for n in names if not b.get(n)]
    return refuse("bad_request", "Something was missing from that request. Nothing was changed.") if miss else None


def _profile():
    return paths.profile_dir()


def _from(result, code="failed"):
    """A module answer {ok, text, ...} -> the route answer; a failure becomes a refusal."""
    if result.get("ok"):
        return dict(result, message=result.get("text", ""))
    return refuse(result.get("code") or code, result.get("text", "Nothing was changed."))


# ---- overview, backup ----
def summary(b, svc):
    return dict(overview.summary(_profile(), paths.program_dir()), ok=True)


def backup_now(b, svc):
    r = overview.backup_now(_profile())
    return _from(r, "busy" if r.get("busy") else "failed")


# ---- restore ----
# A backup file is named to the page by an id this module issued (restore/backups lists them, restore/pick registers one the person chose), or by a
# path that lies inside the profile's backups folders or the old Desktop ones. Never a UNC path, never "..", never any other file.
_PICKED = {}


def _issue(path):
    import hashlib
    pid = "pk_" + hashlib.sha1(str(path).lower().encode("utf-8")).hexdigest()[:10]
    _PICKED[pid] = str(path)
    return pid


def _bad_path(text="That file cannot be used. Choose a Job Finder backup on this computer."):
    return refuse("bad_path", text)


def _plain_local(raw):
    """The raw text names an absolute path on a local drive: not UNC, not relative, no '..'."""
    from pathlib import PureWindowsPath
    t = str(raw or "")
    if not t or t.startswith(("\\\\", "//")) or ".." in PureWindowsPath(t).parts or ".." in t.replace("\\", "/").split("/"):
        return False
    import os
    from pathlib import Path
    return Path(t).is_absolute() and (os.name != "nt" or bool(PureWindowsPath(t).drive))


def _allowed_dirs():
    from .. import backup
    d = backup.default_dir(_profile())
    return [d, d / backup.AUTO_DIR] + backup.legacy_folders()


def _zip_from(b):
    """-> (Path, None) or (None, refusal)."""
    from pathlib import Path
    if b.get("id"):
        got = _PICKED.get(str(b["id"]))
        return (Path(got), None) if got else (None, _bad_path("That file was not chosen here. Choose it again."))
    raw = b.get("zip")
    if not raw:
        return None, _need(b, "zip")
    try:
        p = Path(str(raw)).resolve()
        ok = _plain_local(raw) and p.suffix.lower() == ".zip" and p.is_file() and any(p.parent == d.resolve() for d in _allowed_dirs())
    except OSError:
        ok = False
    return (p, None) if ok else (None, _bad_path())


def restore_pick(b, svc):
    """The person chose a backup file (the Windows file picker gave the page its path): register it and hand back an id for check and run."""
    from pathlib import Path
    raw = b.get("path")
    if not raw:
        return _need(b, "path")
    try:
        p = Path(str(raw)).resolve()
        ok = _plain_local(raw) and p.suffix.lower() == ".zip" and p.is_file()
    except OSError:
        ok = False
    return {"ok": True, "id": _issue(p), "name": p.name} if ok else _bad_path()


def restore_backups(b, svc):
    rows = restore.find_backups(profile=_profile())
    for r in rows:
        r["id"] = _issue(r["path"])
    return {"ok": True, "backups": rows}


def restore_check(b, svc):
    z, bad = _zip_from(b)
    if bad:
        return bad
    info = restore.inspect(z)
    if not info["ok"]:
        return refuse(info["refused"] or "not_backup", info["text"])
    info["rows"] = {m: restore.compare(z, _profile(), m) for m in info["modes"]}
    info["message"] = ""
    return info


def restore_run(b, svc):
    bad = _need(b, "mode")
    z, bad2 = (None, bad) if bad else _zip_from(b)
    if bad2:
        return bad2
    try:
        r = restore.restore(z, _profile(), b["mode"], has_secret=lambda n: bool(svc.vault.load(n)))
    except restore.RestoreRefused as e:
        return refuse("refused", str(e))
    return _from(r)


def restore_undo(b, svc):
    from jf.core.write_lock import profile_write_lock
    with profile_write_lock():
        bad = _need(b, "before_dir")
        return bad or _from(restore.undo(_profile(), b["before_dir"]), "nothing")


# ---- trash ----
def trash_view(b, svc):
    return dict(trash.view(_profile()), ok=True)


def trash_put_back(b, svc):
    bad = _need(b, "ids")
    if bad:
        return bad
    r = trash.put_back(_profile(), list(b["ids"]), allow_copy=bool(b.get("allow_copy")))
    r["message"] = ""
    return r                           # ok False here means some rows could not be put back: each failed[] row has its own reason


def trash_undo(b, svc):
    bad = _need(b, "undo")
    return bad or dict(trash.undo_put_back(_profile(), b["undo"]), message="")


def trash_delete_one(b, svc):
    bad = _need(b, "id")
    if bad:
        return bad
    r = trash.delete_one(_profile(), b["id"], confirmed=b.get("confirmed") is True)
    return _from(r, "not_confirmed" if b.get("confirmed") is not True else "nothing")


def trash_empty(b, svc):
    r = trash.empty(_profile(), confirmed=b.get("confirmed") is True)
    return _from(r, "not_confirmed")


# ---- history ----
def history_files(b, svc):
    return {"ok": True, "files": history.files_present(_profile())}


def _name(b):
    return b.get("name") if b.get("name") in history.FILES else None


def history_versions(b, svc):
    return {"ok": True, "versions": history.versions(_profile(), b["name"])} if _name(b) else _need({}, "name")


def history_diff(b, svc):
    bad = _need(b, "id") or (None if _name(b) else _need({}, "name"))
    if bad:
        return bad
    d = history.diff(_profile(), b["name"], b["id"])
    return dict(d, ok=True, message="") if d else refuse("nothing", "That version is not there any more.")


def history_put_back(b, svc):
    bad = _need(b, "id") or (None if _name(b) else _need({}, "name"))
    return bad or _from(history.put_back(_profile(), b["name"], b["id"], mode=b.get("mode") or "all"), "nothing")


def history_put_back_one(b, svc):
    bad = _need(b, "id", "key") or (None if _name(b) else _need({}, "name"))
    return bad or _from(history.put_back_one(_profile(), b["name"], b["id"], b["key"]), "nothing")


def history_undo(b, svc):
    bad = _need(b, "undo") or (None if _name(b) else _need({}, "name"))
    return bad or _from(history.undo(_profile(), b["name"], b["undo"]), "nothing")


# ---- delete all my data ----
def delete_preview(b, svc):
    """What the dialog says. Backups kept INSIDE the profile folder (the default, jf/backup.py) are moved with it, so the dialog must not claim they are untouched."""
    from .. import backup
    p = dict(erase.preview(_profile(), lang=backup._profile_language()), ok=True)
    p["backups_move"] = any(i["name"] == backup.BACKUPS_DIR for i in p["items"])
    p["backup_folder"] = str(backup.default_dir(_profile()))
    return p


def delete_run(b, svc):
    if b.get("confirmed") is not True:
        return refuse("not_confirmed", "Nothing was deleted: the dialog was not confirmed.")
    from jf.core.write_lock import profile_write_lock
    with profile_write_lock():
        r = erase.delete_all(_profile(), confirmed=True, allow_live=True, permanent=b.get("permanent") is True)
    return _from(r)


def delete_legacy(b, svc):
    bad = _need(b, "name") or _need(b, "receipt")
    if bad:
        return bad
    from jf.core.write_lock import profile_write_lock
    with profile_write_lock():
        return _from(erase.remove_legacy_copy(_profile(), b["name"], b["receipt"], b.get("confirmed") is True))


def delete_undo(b, svc):
    from jf.core.write_lock import profile_write_lock
    with profile_write_lock():
        bad = _need(b, "folder")
        return bad or _from(erase.undo(_profile(), b["folder"]), "nothing")


# ---- save what only the browser knows (S67 E2) ----
def browser_save(b, svc):
    """The page sends its hidden employers, drafts and marks; they are written to a NEW marks_exports/browser-<date>.json. Counts come back, never names."""
    from .. import browser_data
    try:
        return dict(browser_data.save({k: b.get(k) for k in ("hidden_employers", "drafts", "marks") if k in b}), ok=True, message="")
    except browser_data.Refused as e:
        return refuse("refused", str(e))
    except OSError:
        return refuse("failed", "The browser data could not be written. Nothing was changed.")


# ---- upgrade doors ----
def upgrade_earlier(b, svc):
    return dict(overview.earlier_version(paths.program_dir()), ok=True)


def upgrade_status(b, svc):
    return dict(overview.upgrade_status(paths.program_dir()), ok=True)


def upgrade_run(b, svc):
    """S67 E4: runs only from the person's press (confirmed: true). Copies the data to the new folder after a verified backup; the old folder is not written to."""
    if b.get("confirmed") is not True:
        return refuse("not_confirmed", "Nothing was changed: the upgrade was not confirmed.")
    return _from(overview.upgrade_run(paths.program_dir()), "nothing")


def upgrade_undo(b, svc):
    return _from(overview.undo_upgrade(paths.program_dir()), "nothing")


ROUTES = {"data/summary": summary, "data/backup_now": backup_now,
          "data/restore/backups": restore_backups, "data/restore/pick": restore_pick, "data/restore/check": restore_check, "data/restore/run": restore_run, "data/restore/undo": restore_undo,
          "data/trash/view": trash_view, "data/trash/put_back": trash_put_back, "data/trash/undo": trash_undo,
          "data/trash/delete_one": trash_delete_one, "data/trash/empty": trash_empty,
          "data/history/files": history_files, "data/history/versions": history_versions, "data/history/diff": history_diff,
          "data/history/put_back": history_put_back, "data/history/put_back_one": history_put_back_one, "data/history/undo": history_undo,
          "data/delete/preview": delete_preview, "data/delete/run": delete_run, "data/delete/undo": delete_undo, "data/delete/legacy": delete_legacy,
          "data/browser/save": browser_save, "data/upgrade/earlier": upgrade_earlier, "data/upgrade/status": upgrade_status, "data/upgrade/run": upgrade_run, "data/upgrade/undo": upgrade_undo}
