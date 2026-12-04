"""Windows Task Scheduler, read and clean up only (D-34, U-42, P0.10).

Timed free searches now run inside Job Finder, only while it is open (jf/schedule_timer.py); the app creates no Windows entry any more.
Earlier versions did make one, named after the install folder (since U-42) or, before that, "Job Finder free searches". This module
only (1) reads whether this install still has its own entry, so the Reminders card can offer to remove it, and (2) removes that one
entry. It never creates, replaces, changes, runs or deletes "Job Finder free searches": that name is the owner's own task (D-71)."""
import os
import re
import subprocess
import sys
import time

from jf.core import paths
from .core import BASE

LEGACY_TASK = "Job Finder free searches"    # the owner's own Windows task (D-71): this program never creates, changes, runs or deletes it, from any copy or profile (U-42)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def task_name(base=None):
    """The name an earlier version gave its own task, made from the install folder: two installs (or a tester's export) never share one, and none is ever the legacy name."""
    import hashlib
    folder = os.path.normcase(os.path.abspath(str(base if base is not None else BASE))).rstrip("\\/")
    return f"Job Finder free searches ({hashlib.sha1(folder.encode('utf-8')).hexdigest()[:8]})"


TASK = task_name()
_WRITES = ("/create", "/delete", "/change", "/run", "/end")


def _names_legacy(args):
    low = [str(a).strip().strip('"').strip("\\").strip().lower() for a in args]
    return LEGACY_TASK.lower() in low


def _schtasks(*args):
    """The one place that calls Task Scheduler. Any write (create, delete, change, run, end) that names the owner's legacy task is refused here, before anything runs."""
    if args and str(args[0]).lower() in _WRITES and _names_legacy(args[1:]):
        return 1, "Job Finder never creates, changes, runs or deletes the task '" + LEGACY_TASK + "'."
    r = subprocess.run(["schtasks.exe", *args], capture_output=True, text=True, errors="replace", creationflags=NO_WINDOW)
    return r.returncode, (r.stdout + r.stderr).strip()


def cleanup():
    """Remove ONLY this install's own entry that an earlier version made. Returns (ok, message). Nothing to remove counts as ok."""
    if TASK.lower() == LEGACY_TASK.lower():            # cannot happen (task_name always adds the folder code); stated so a later edit cannot make it so
        return False, "Job Finder never deletes the task '" + LEGACY_TASK + "'."
    code, out = _schtasks("/Delete", "/TN", TASK, "/F")
    _cache["at"] = 0
    return code == 0 or "cannot find" in out.lower(), out


_cache = {"at": 0.0, "value": None}


def _runs_this_profile():
    """The entry starts job_finder.py with no profile variable, so it runs the profile that program resolves to by itself
    (profile.txt, a config.json beside the program, or the default folder). Any other profile (JOBFINDER_PROFILE, a second person) is not
    what it runs, so it must not be shown as On there (W60)."""
    try:
        own = paths.resolve(paths.program_dir(), env={"LOCALAPPDATA": os.environ.get("LOCALAPPDATA", "")})
        return os.path.normcase(os.path.abspath(own)) == os.path.normcase(os.path.abspath(paths.profile_dir()))
    except OSError:
        return True


def status():
    """{'on': bool, 'times': [...], 'own_task': bool} from Task Scheduler itself (looked up at most once a minute). 'own_task' is True while this
    install still has the entry an earlier version made (the card then offers to remove it). The owner's own task is never looked at as ours."""
    if sys.platform != "win32":
        return {"on": False, "times": [], "own_task": False}
    if time.time() - _cache["at"] < 60 and _cache["value"] is not None:
        return _cache["value"]
    code, out = _schtasks("/Query", "/TN", TASK, "/XML")
    # Windows leaves <Enabled> out of its answer while the task is enabled (the default) and writes
    # <Enabled>false</Enabled> only when it is disabled (seen 17 Nov 2026: the page said Off for a task that was on)
    settings = out.split("<Settings>", 1)[-1].split("</Settings>", 1)[0]
    value = {"on": code == 0 and "<Enabled>false</Enabled>" not in settings,
             "times": sorted(set(re.findall(r"<StartBoundary>[^<]*T(\d\d:\d\d)", out))) if code == 0 else [],
             "own_task": code == 0}
    if value["on"] and not _runs_this_profile():
        value = {"on": False, "times": value["times"], "other_profile": True, "own_task": True}
    _cache.update(at=time.time(), value=value)
    return value


def cli(arg):
    """`job_finder.py --schedule off` in a command window removes this install's own entry (the card's Remove button does the same). `on` no longer exists."""
    if arg != "off":
        print("Timed free searches now run only while Job Finder is open: switch them on in Settings > Reminders. No Windows entry is made.")
        return 1
    ok, out = cleanup()
    print("Removed this install's own Windows entry. Nothing runs on its own now." if ok else "Could not remove it: " + out)
    return 0 if ok else 1
