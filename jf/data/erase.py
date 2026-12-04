"""Delete all my data, with optional Undo (J16, S66 E6) over jf/data_reset.py.

The data is moved to a dated folder beside the profile and the profile's stored keys are removed, so the next start shows
Welcome as if new. Undo moves the data back within UNDO_DAYS; the keys are not stored in any file, so they must be entered again.
Permanent deletion also removes the dated folder and this profile's other managed recovery copies.
  preview()     - what would go, what stays, what only the person can undo elsewhere; changes nothing
  delete_all()  - only with confirmed=True; the live profile only with allow_live=True; refused while a search runs unless stop_search ends it
  undo()        - back from the dated folder; anything Job Finder made under the same names since is set aside beside it, never overwritten
  undo_offers() - the dated folders still inside the Undo window
Kind: local file moves and the key store; no network."""
import json
import re
import shutil
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from .. import data_reset

UNDO_DAYS = 30
_STAMP = re.compile(r" - data removed (\d{8}-\d{6})$")
_RECOVERY = (r"(?: - data removed \d{8}-\d{6}| - made since delete \d{8}-\d{6}|"
             r"\.before-restore-\d{8}-\d{6}|\.after-undo-\d{8}-\d{6}-\d{6}|\.restore-safety)")
_SAFETY_ZIP = re.compile(r"Job Finder before restore \d{4}-\d{2}-\d{2} \d{6}\.zip")
ELSEWHERE = (
    {"what": "The mail app password (Gmail or another mailbox)", "where": "your mail account's security page"},
    {"what": "The Microsoft app registration, if you made one for Outlook mail", "where": "the Microsoft Entra app registrations page"},
    {"what": "The paid search key (Apify)", "where": "the Apify account's integrations page"},
)


def _language_of(profile):
    """The profile's page language before the data moves ('' when none is set): the language is not personal data."""
    from .. import i18n
    try:
        cfg = json.loads((Path(profile) / "config.json").read_text(encoding="utf-8-sig"))
        return str(((cfg or {}).get("profile") or {}).get("ui_language") or (cfg or {}).get("ui_language") or "") if i18n.language(cfg) != i18n.REFERENCE else ""
    except (OSError, ValueError, AttributeError):
        return ""


def _keep_language(profile, lang):
    """R116-7: after the data is moved, the new first screen is still in the language the person chose: a config.json holding only that setting.
    Undo sets it aside with anything else made since the delete (nothing is overwritten)."""
    if not lang:
        return
    try:
        Path(profile).mkdir(parents=True, exist_ok=True)
        (Path(profile) / "config.json").write_text(json.dumps({"profile": {"ui_language": lang}}, indent=1), encoding="utf-8")
    except OSError:
        pass


def _search_running():
    from .. import search_lock
    return bool(search_lock.holder())


def preview(profile, search_running=None, now=None, backend=None, lang=None):
    """What Delete all my data would do: the data_reset plan plus {search_running, elsewhere, kept}, said in `lang` (the profile's language; English when None)."""
    p = data_reset.plan(profile, now, backend)
    p["search_running"] = _search_running() if search_running is None else bool(search_running)
    p["elsewhere"] = data_reset.elsewhere_words(lang)
    p["kept"] = data_reset.kept_words(lang)
    return p


def _recovery_folders(profile):
    pattern = re.compile(re.escape(profile.name) + _RECOVERY)
    return [folder for folder in sorted(profile.parent.iterdir()) if pattern.fullmatch(folder.name)]


def _safety_archive(path):
    from . import restore
    try:
        if _SAFETY_ZIP.fullmatch(path.name) and path.resolve() == path.absolute() and path.is_file():
            with zipfile.ZipFile(path) as archive:
                return any(restore._norm(info.filename, False) for info in archive.infolist())
    except (OSError, RuntimeError, zipfile.BadZipFile):
        pass
    return False


def _dated_recovery(folder):
    entries = list(folder.iterdir())
    managed = data_reset._data_entries(folder, managed_only=True)
    metadata = folder / "restore.json"
    if ".before-restore-" in folder.name and metadata not in entries:
        return False
    if metadata in entries:
        if metadata.resolve() != metadata.absolute() or not metadata.is_file() or metadata.stat().st_size > 4096:
            return False
        note = json.loads(metadata.read_text(encoding="utf-8"))
        stamp = datetime.fromisoformat(note["made"]).strftime("%Y%m%d-%H%M%S")
        if not folder.name.endswith(".before-restore-" + stamp) or note.get("mode") not in ("merge", "replace"):
            return False
        entries.remove(metadata)
    if not managed or set(entries) != set(managed):
        return False
    data_reset._verify_managed_entries(managed)
    return True


def _review_legacy(profile):
    """Offer only recognizable legacy copies, each with a receipt tied to its exact path and file state."""
    unverified, candidates = [], {}
    for folder in _recovery_folders(profile):
        if data_reset.owns_recovery(folder, profile):
            continue
        unverified.append(folder.name)
        try:
            if folder.resolve() != folder.absolute() or not folder.is_dir():
                continue
            if folder.name.endswith(".restore-safety"):
                copies = [path for path in sorted(folder.iterdir()) if _safety_archive(path)]
            else:
                copies = [folder] if _dated_recovery(folder) else []
            for path in copies:
                info = path.stat()
                name = path.relative_to(profile.parent).as_posix()
                candidates[name] = f"{info.st_dev}:{info.st_ino}:{info.st_size}:{info.st_mtime_ns}"
        except (OSError, RuntimeError, ValueError, TypeError, KeyError, zipfile.BadZipFile):
            continue
    return {"unverified_recovery": unverified, "legacy_copies": candidates}


def remove_legacy_copy(profile, name, receipt, confirmed=False):
    """Physically remove just the one reviewed historical copy after a separate confirmation."""
    profile = Path(profile)
    if (not confirmed or not isinstance(name, str) or not (profile / data_reset.NO_LEGACY_UNDO).is_file()
            or profile.resolve() != profile.absolute()):
        return {"ok": False, "text": "Nothing was deleted: confirm this copy after permanently deleting the profile."}
    reviewed = _review_legacy(profile)["legacy_copies"].get(name)
    if not reviewed or reviewed != receipt:
        return {"ok": False, "text": "Nothing was deleted: this recovery copy changed or could not be verified."}
    path = profile.parent / name
    try:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    except OSError:
        return {"ok": False, "text": "The recovery copy could not be removed. Close any open files and try again."}
    return dict(_review_legacy(profile), ok=True)


def _purge_recovery(profile, newly_removed, profile_id):
    """Purge only folders with the recovery names generated for this profile, with no redirects outside the parent folder."""
    newly_removed = Path(newly_removed).absolute()
    for folder in _recovery_folders(profile):
        if folder.resolve() != folder.absolute() or not folder.is_dir():
            continue
        if folder.absolute() == newly_removed or data_reset.owns_recovery(folder, profile):
            shutil.rmtree(folder)
            continue
        if profile_id and not folder.name.endswith(".restore-safety") and data_reset.recovery_profile_id(folder) == profile_id:
            try:
                data_reset._verify_managed_entries(folder.iterdir())
            except (OSError, RuntimeError, ValueError):
                continue
            shutil.rmtree(folder)


def delete_all(profile, confirmed=False, allow_live=False, search_running=None, stop_search=None, backend=None, now=None,
               permanent=False):
    """-> {ok, text, folder, files, keys_removed, undo_until}. Nothing is changed unless ok."""
    profile = Path(profile)
    now = now or datetime.now()
    out = {"ok": False, "text": "", "folder": "", "files": 0, "keys_removed": [], "undo_until": ""}
    if not confirmed:
        out["text"] = "Nothing was deleted: the confirm was not given."
        return out
    if (_search_running() if search_running is None else search_running):
        if not (stop_search and stop_search()):
            out["text"] = "A search is running. Stop it first, then delete."
            return out
    if permanent and profile.with_name(profile.name + ".restore-tmp").exists():
        out["text"] = "A restore is running. Wait for it to finish, then delete."
        return out
    if permanent and profile.resolve() != profile.absolute():
        out["text"] = "Open the profile directly before deleting it permanently. Nothing was deleted."
        return out
    lang = _language_of(profile)
    profile_id = data_reset.recovery_profile_id(profile) if permanent else ""
    r = data_reset.run(profile, execute=True, allow_live=allow_live, backend=backend, now=now, managed_only=permanent)
    if r["refused"] or not r["executed"]:
        out["text"] = "Nothing was deleted: " + (r["refused"] or "the data could not be moved") + "."
        return out
    _keep_language(profile, lang)
    data_reset.mark_recovery(r["destination"], profile)
    if permanent:
        out.update(permanent=True, files=r["files"], keys_removed=r["keys_removed"])
        try:
            data_reset.refuse_legacy_undo(profile)
            _purge_recovery(profile, r["destination"], profile_id)
            out.update(_review_legacy(profile))
        except OSError:
            out.update(code="partial", text="Your profile was cleared, but a recovery copy could not be removed. Close any files from Job Finder and try again.")
            return out
        message = ("Your Job Finder data and verified recovery copies were permanently deleted. "
                   "Unverified folders remain and cannot be used with Undo." if out["unverified_recovery"]
                   else "Your Job Finder data and its recovery copies were permanently deleted.")
        out.update(ok=True, text=message)
        return out
    # AZ-6.F42: the browser's copy of the deleted marks is set aside on the next page load, not written back. The delete moved state\ (and the
    # marks generation token in it) away, so the next page load makes a new token; nothing is written into the emptied profile here, so it looks
    # new and Undo puts it back byte for byte.
    out.update(ok=True, folder=r["destination"], files=r["files"], keys_removed=r["keys_removed"],
               undo_until=(now + timedelta(days=UNDO_DAYS)).date().isoformat(),
               text=f"Your data was moved to a dated folder and its keys were removed from Windows. You can undo this until "
                    f"{(now + timedelta(days=UNDO_DAYS)).date().isoformat()}; keys must be entered again.")
    return out


def undo_offers(profile, now=None):
    """Dated folders of this profile still inside the window: [{folder, removed, days_left}], newest first."""
    profile, now, out = Path(profile), now or datetime.now(), []
    if not profile.parent.is_dir():
        return out
    for d in profile.parent.iterdir():
        if not d.is_dir() or not d.name.startswith(profile.name + " - data removed "):
            continue
        m = _STAMP.search(d.name)
        if not m or not data_reset.can_undo_recovery(d, profile):
            continue
        when = datetime.strptime(m.group(1), "%Y%m%d-%H%M%S")
        left = UNDO_DAYS - (now - when).days
        if left > 0:
            out.append({"folder": str(d), "removed": when.isoformat(timespec="seconds"), "days_left": left})
    return sorted(out, key=lambda o: o["removed"], reverse=True)


def undo(profile, folder, now=None, search_running=None):
    """Move the data back from the dated folder. Not while a search runs. A name that exists in the profile now is set aside first (nothing is overwritten or lost)."""
    profile, folder = Path(profile), Path(folder)
    if str(folder) not in [o["folder"] for o in undo_offers(profile, now)]:
        return {"ok": False, "text": "There is nothing to undo, or the 30 days are over."}
    names = [e.name for e in folder.iterdir() if e.name != data_reset.RECOVERY_OWNER]
    if _search_running() if search_running is None else search_running:
        return {"ok": False, "code": "search", "text": "A search is running. Wait for it to finish, then undo."}
    clash = [n for n in names if (profile / n).exists()]
    aside = None
    if clash:                      # Job Finder made new files since (Welcome writes config.json, errors are logged): they are set aside, never overwritten, never lost
        aside = profile.parent / f"{profile.name} - made since delete {datetime.now():%Y%m%d-%H%M%S}"
    profile.mkdir(parents=True, exist_ok=True)
    try:
        if aside:
            aside.mkdir(parents=True)
            data_reset.move_all([profile / n for n in clash], aside)
        try:
            data_reset.move_all([folder / n for n in names], profile)
        except OSError:
            if aside:
                for n in clash:
                    data_reset.move_back(aside / n, profile / n)
            raise
    except OSError as e:
        if aside:
            try:
                aside.rmdir()
            except OSError:
                pass
        return {"ok": False, "text": f"Putting your data back stopped: {e}. Nothing was changed."}
    try:
        (folder / data_reset.RECOVERY_OWNER).unlink(missing_ok=True)
        folder.rmdir()
    except OSError:
        pass
    if aside:
        data_reset.mark_recovery(aside, profile)
    extra = f" What Job Finder had made in the meantime was kept in {aside.name} beside it." if aside else ""
    return {"ok": True, "text": "Your data is back. Your keys and passwords are not: enter them again in Settings." + extra}
