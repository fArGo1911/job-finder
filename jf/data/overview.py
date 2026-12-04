"""What Settings > Your data reads and the upgrade doors (S66, S50, S67; J14.7, J15.1, J15.6). One call each; nothing here knows about screens.
  summary()        last backup, Trash count, counts, the 30-day put-back offers (restore, delete), history files, upgrade status
  backup_now()     jf/backup.py's backup of the given profile, with the plain result text
  upgrade_status() whether Undo upgrade is offered and for how many more days
  undo_upgrade()   jf/upgrade.undo_upgrade with its refusals as plain words
  earlier_version() is there data from an earlier Job Finder to move (the old folder: a config.json beside the program, no profile.txt yet)
Everything works on the folders it is given."""
import json
from datetime import date, datetime, timedelta
from pathlib import Path

from .. import backup, upgrade
from . import erase, history, restore, trash


def upgrade_status(program_dir, today=None):
    """-> {can_undo, days_left, upgraded, new_folder}."""
    today = today or date.today()
    out = {"can_undo": False, "days_left": 0, "upgraded": "", "new_folder": ""}
    try:
        lines = [ln.strip() for ln in (Path(program_dir) / upgrade.POINTER).read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
        new = Path(lines[0])
        when = date.fromisoformat(json.loads((new / upgrade.RECORD).read_text(encoding="utf-8"))["upgraded"])
    except (OSError, ValueError, KeyError, IndexError):
        return out
    left = upgrade.UNDO_DAYS - (today - when).days
    out.update(upgraded=when.isoformat(), new_folder=str(new), days_left=max(left, 0), can_undo=left >= 0 and new.is_dir())
    return out


def undo_upgrade(program_dir, today=None):
    """-> {ok, text, kept}. The previous version's data is in use again; the old folder was never touched."""
    try:
        kept = upgrade.undo_upgrade(program_dir, today)
    except upgrade.UpgradeStopped as e:
        return {"ok": False, "text": "Nothing was changed: %s." % e.reason, "kept": "", "code": e.code}
    return {"ok": True, "kept": kept, "text": "The previous version's data is in use again, unchanged. The upgraded data is kept beside it."}


def earlier_version(program_dir):
    """Data from an earlier Job Finder: -> {found, old_folder, counts, asks_again}. Not found once a profile.txt exists (already upgraded)."""
    program_dir = Path(program_dir)
    out = {"found": False, "old_folder": str(program_dir), "counts": {}, "asks_again": False}
    if (program_dir / upgrade.POINTER).is_file() or not (program_dir / "config.json").is_file():
        return out
    out.update(found=True, counts=restore.counts_now(program_dir), asks_again=True)       # "Not now" changes no file, so it asks on the next start
    return out


def default_new_folder():
    """Where the upgraded data goes (the same place a new install uses: paths.resolve's last rule)."""
    import os
    if os.environ.get("JF_UPGRADE_NEW_FOLDER"):          # a walk or a test points the upgrade at a scratch folder (devtools/make_earlier_version_fixture.py)
        return Path(os.environ["JF_UPGRADE_NEW_FOLDER"])
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local) / "JobFinder" / "profiles" / "default"


def default_backup_dir():
    import os
    if os.environ.get("JF_UPGRADE_BACKUP_DIR"):
        return Path(os.environ["JF_UPGRADE_BACKUP_DIR"])
    return Path.home() / "Documents" / "Job Finder backups"


def _copy_data(old, new):
    """The move of the upgrade is a COPY of the person's data entries: the old folder is never written to (S67 X1, S67.11)."""
    import shutil
    from .. import data_reset
    Path(new).mkdir(parents=True, exist_ok=True)
    for e in data_reset._data_entries(old):
        if e.name in (".git", "state"):
            continue
        (shutil.copytree if e.is_dir() else shutil.copy2)(e, Path(new) / e.name)


def upgrade_run(program_dir, new_folder=None, backup_dir=None, today=None, verify=None):
    """S67 E4/E5: a verified backup of the old data, a copy to the new folder, then the pointer. -> {ok, text, new_folder, files}.
    The old folder is not written to; a refusal changes nothing (jf/upgrade.run_upgrade)."""
    from .. import data_reset
    program_dir = Path(program_dir)
    if not earlier_version(program_dir)["found"]:
        return {"ok": False, "text": "There is no earlier data to upgrade.", "code": "none_found"}
    new_folder = Path(new_folder) if new_folder else default_new_folder()
    backup_dir = Path(backup_dir) if backup_dir else default_backup_dir()
    try:
        backup_dir.mkdir(parents=True, exist_ok=True)
        done = upgrade.run_upgrade(program_dir, program_dir, new_folder, backup_dir, _copy_data, today=today, verify=verify,
                                   only={e.name for e in data_reset._data_entries(program_dir) if e.name not in (".git", "state")})
    except upgrade.UpgradeStopped as e:
        return {"ok": False, "text": "Nothing was changed: %s." % e.reason, "code": e.code}
    except OSError:
        return {"ok": False, "text": "Nothing was changed: the upgrade could not be written.", "code": "write"}
    return {"ok": True, "new_folder": done["new"], "files": done["backup"]["files"], "text": "Your data was upgraded. Your old folder was not changed."}


def backup_now(profile, dest_dir=None):
    """The backup of THIS profile folder. -> backup.make's {ok, path, files, mb, text}."""
    return backup.make(dest_dir, base=Path(profile))


def summary(profile, program_dir, today=None, now=None, backup_dirs=()):
    """The page's one read. -> {last_backup, counts, trash{count}, history[], restore_put_back[], delete_undo[], upgrade{}}."""
    profile = Path(profile)
    found = restore.find_backups(backup_dirs, profile=profile)
    return {"last_backup": found[0] if found else None, "counts": restore.counts_now(profile),
            "trash": {"count": trash.view(profile, now)["count"]}, "history": history.files_present(profile),
            "restore_put_back": restore.put_back_offers(profile, now), "delete_undo": erase.undo_offers(profile, now),
            "upgrade": upgrade_status(program_dir, today)}
