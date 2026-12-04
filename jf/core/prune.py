"""Keep Job Finder's own logs and backup copies from growing without end (logging, second batch item 6).

the owner's numbers (17 Nov 2026): the newest 20 files of each kind, and 2 MB a log. Only these files are ever removed -
copies Job Finder made itself, never your data:
  config.backup-*.json, searches.backup-*.json (copies made before Settings changed config / searches)  newest 20 each
  state\\apify_run_*.json (the saved results of paid LinkedIn runs)  newest 20, and never one a search still uses
      (younger than linkedin_search keep_days, 14 by default) - those results were paid for
Already kept small elsewhere: state\\errors.log (1 MB, 3 older copies), state\\search_logs (newest 10),
state\\backups (newest 10 of each file), state\\scheduled_search.log (2 MB, trimmed by jf/core/startlog.py).
Runs at the start of every search (it holds the search lock, so no other search is writing these files)."""
import re
import shutil
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

KEEP = 20


def _newest_first(files):
    def mtime(p):
        try:
            return p.stat().st_mtime
        except OSError:
            return 0
    return sorted(files, key=mtime, reverse=True)


def tidy(base, keep_days=14, keep=KEEP, now=None):
    """Remove the surplus files described above under `base` (the Job Finder folder). Returns the names removed.
    Never raises: a file that cannot be removed now is tried again at the next search."""
    base, now = Path(base), now or time.time()
    removed = []

    def drop(p):
        try:
            p.unlink()
            removed.append(p.name)
        except OSError as e:
            from jf.core import errlog
            errlog.warn("tidying old files", e, f"Could not remove {p}; tried again at the next search.")

    for pattern in ("config.backup-*.json", "searches.backup-*.json"):
        for p in _newest_first(base.glob(pattern))[keep:]:
            drop(p)
    cutoff = now - keep_days * 86400
    for p in _newest_first((base / "state").glob("apify_run_*.json"))[keep:]:
        try:
            old = p.stat().st_mtime < cutoff
        except OSError:
            continue
        if old:
            drop(p)
    return removed


SAFETY_DAYS = 30
_STAMPED = re.compile(r"(?: - data removed | - made since delete |\.before-restore-|\.after-undo-)(\d{8}-\d{6})(?:-\d+)?")


_SAFETY_ZIP = re.compile(r"Job Finder before restore (\d{4}-\d{2}-\d{2} \d{6})\.zip")


def sweep_safety(profile, days=SAFETY_DAYS, now=None, *, exclude=None):
    """Expire only verified recovery copies beside this profile, with an active Undo source excluded."""
    from jf import data_reset
    profile = Path(profile).absolute()
    cutoff = (now or datetime.now()) - timedelta(days=days)
    exclude = Path(exclude).absolute() if exclude else None
    removed = []
    try:
        if profile.resolve() != profile or profile.with_name(profile.name + ".restore-tmp").exists():
            return removed
        names = list(profile.parent.iterdir())
    except (OSError, RuntimeError):
        return removed
    for folder in names:
        if not folder.name.startswith(profile.name) or folder == exclude:
            continue
        match = _STAMPED.fullmatch(folder.name[len(profile.name):])
        if not match or not data_reset.owns_recovery(folder, profile):
            continue
        try:
            if datetime.strptime(match.group(1), "%Y%m%d-%H%M%S") >= cutoff or folder.stat().st_mtime >= cutoff.timestamp():
                continue
            entries = set(folder.iterdir()) - {folder / data_reset.RECOVERY_OWNER}
            allowed = set(data_reset._data_entries(folder, managed_only=True)) | {folder / "restore.json"}
            if entries - allowed:
                continue
            data_reset._verify_managed_entries(entries)
            shutil.rmtree(folder)
            removed.append(folder.name)
        except (OSError, RuntimeError, ValueError):
            continue
    safety = profile.with_name(profile.name + ".restore-safety")
    if data_reset.owns_recovery(safety, profile):
        for path in safety.glob("*.zip"):
            match = _SAFETY_ZIP.fullmatch(path.name)
            if not match or path == exclude:
                continue
            try:
                if (path.resolve() != path or not path.is_file()
                        or datetime.strptime(match.group(1), "%Y-%m-%d %H%M%S") >= cutoff
                        or path.stat().st_mtime >= cutoff.timestamp()):
                    continue
                with zipfile.ZipFile(path) as archive:
                    if archive.comment != data_reset.recovery_archive_stamp(path, profile):
                        continue
                path.unlink()
                removed.append(path.name)
            except (OSError, RuntimeError, ValueError, zipfile.BadZipFile):
                continue
    return removed
