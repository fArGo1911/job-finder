"""Protection for your own data files: marks.json, history.json, learned.json and employers.json.

- Before each of these files is written, the version on disk is copied to state\\backups\\<name>-<time>.json; the
  newest 10 of each are kept, older ones are removed (only these copies, never the files themselves).
- A marks.json or learned.json that can no longer be read is never written over: it is renamed
  <name>.damaged-<time>.json beside it, written to state\\errors.log, and the dashboard says so until the damaged copy
  is moved or deleted. Job Finder then carries on as with an empty file (the page still has your marks and sends
  them again)."""
import json
import os
import re
import shutil
import threading
import time
from datetime import datetime

from jf.core import errlog
from jf.core import paths

KEEP = 10
SESSION_SECONDS = 600      # DATA-MODELS R3 rev 3 (D-22): one dated copy per editing session; a session ends after 10 minutes without a write
_last_write = {}         # file -> time of its last write in this run (a new run always starts a new session)
DAMAGED = re.compile(r"^(marks|learned|applications|contacts|bank|searches)\.damaged-\d{8}-\d{6}(-\d+)?\.json$")


def backups_of(path):
    """state\\backups beside the file (for your files: the program folder's state\\backups)."""
    return path.parent / "state" / "backups"


def _log(path):
    """The errors.log in the state folder beside the file (for your files: state\\errors.log)."""
    return path.parent / "state" / "errors.log"


def _clock():
    return time.time()


def backup(path, force=False):
    """Copy `path` (if it exists) into state\\backups before it is written; keep the newest KEEP of that file.
    Only the first write of an editing session is copied; a session lasts SESSION_SECONDS from that copy (a fixed span, it does not slide with
    later writes, and a copy that failed starts none), unless `force` (Put back and Restore always take a fresh copy: their Undo is that copy).
    Returns the copy's path, or None. Never raises: a failed backup is written to errors.log and the write goes on."""
    now, last = _clock(), _last_write.get(str(path))
    if not force and last is not None and now - last < SESSION_SECONDS:
        return None
    try:
        if not path.exists() or path.stat().st_size == 0:
            _last_write[str(path)] = now          # nothing to copy yet (the file is being made): the session starts here
            return None
        folder = backups_of(path)
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"{path.stem}-{datetime.now():%Y%m%d-%H%M%S-%f}{path.suffix}"
        if path.name == "config.json":           # the settings copy holds no key or password (R-04): keys live in Windows Credential Manager
            from .redact import copy_redacted
            copy_redacted(path, dest)
        else:
            shutil.copy2(path, dest)
        _last_write[str(path)] = now              # only a copy that was made starts the session
        old = sorted(folder.glob(f"{path.stem}-" + "[0-9]" * 8 + "-*" + path.suffix))
        for f in old[:-KEEP]:
            try:
                f.unlink()
            except OSError:
                pass
        return dest
    except OSError as e:
        errlog.record(f"backup of {path.name} before writing it", e, to=_log(path))
        return None


_LOCKS = {}
_LOCKS_GUARD = threading.Lock()
LOCK_WAIT = 5.0           # seconds a save waits for another save of the same file (another thread, or another copy of the program)
LOCK_STALE = 15.0         # a lock file older than this was left by a program that stopped: it is taken over


class locked:
    """D10-01: one writer at a time per data file, between threads (a lock in the program) and between programs (a lock file in the state folder (locks),
    made exclusively). Use `with locked(path):` around a read-change-write; write_atomic takes it for its own stretch (it may be taken twice by one thread)."""
    def __init__(self, path):
        self.path = path
        self.mine = None

    def __enter__(self):
        key = str(self.path)
        with _LOCKS_GUARD:
            lk = _LOCKS.setdefault(key, threading.RLock())
        lk.acquire()
        self.lk = lk
        held = getattr(_HELD, "n", None)
        if held is None:
            _HELD.n = held = {}
        held[key] = held.get(key, 0) + 1
        if held[key] == 1:
            self.mine = self._take()
        return self

    def _take(self):
        folder = self.path.parent / "state" / "locks"
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            return None
        f = folder / (self.path.name + ".lock")
        end = time.time() + LOCK_WAIT
        while True:
            try:
                fd = os.open(str(f), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.close(fd)
                return f
            except FileExistsError:
                try:
                    if time.time() - f.stat().st_mtime > LOCK_STALE:
                        f.unlink()
                        continue
                except OSError:
                    pass
                if time.time() > end:
                    return None            # never block a save for ever: go on without the file lock
                time.sleep(0.01)
            except OSError:
                return None

    def __exit__(self, *a):
        key = str(self.path)
        _HELD.n[key] -= 1
        if self.mine is not None:
            try:
                self.mine.unlink()
            except OSError:
                pass
        self.lk.release()


_HELD = threading.local()


def write_atomic(path, text, newline=None, *, keep_backup=True):
    """Write via a temporary file, normally with a backup."""
    with locked(path):
        if keep_backup:
            backup(path)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            with open(tmp, "w", encoding="utf-8", newline=newline) as fh:
                fh.write(text)
                fh.flush()
                try:
                    os.fsync(fh.fileno())          # D10-09: on disk before the rename, so a power cut leaves the old file or the new one
                except OSError:
                    pass
            _retry(lambda: tmp.replace(path))
        except OSError:
            try:
                tmp.unlink()                       # E9-06: a failed save leaves no half-made file behind
            except OSError:
                pass
            raise


def set_aside(path, err):
    """`path` could not be read: rename it to <name>.damaged-<time>.json so nothing writes over it, and say so in
    errors.log. Returns the new name ('' if it could not be moved - then the caller must not write the file)."""
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    dest = path.with_name(f"{path.stem}.damaged-{stamp}{path.suffix}")
    n = 1
    while dest.exists():
        n += 1
        dest = path.with_name(f"{path.stem}.damaged-{stamp}-{n}{path.suffix}")
    try:
        os.replace(path, dest)
    except FileNotFoundError:      # another thread set it aside a moment ago
        return "gone"
    except OSError as e:
        errlog.record(f"{path.name} is damaged and could not be set aside", e, to=_log(path))
        return ""
    errlog.record(f"{path.name} could not be read and was set aside as {dest.name}; Job Finder goes on without it. "
                  f"The newest good copies are in state\\backups.", err, to=_log(path))
    return dest.name


def _retry(fn, seconds=4.0, pause=0.004):
    """Windows refuses a read while another thread replaces the file (and the replace while it is read): look again every few milliseconds for up to
    `seconds` (R108-5, R92-5). Both sides hold the file for an instant only, so many quick looks find the gap between them; six looks at 50 ms and more
    apart (the first version) missed it on a loaded PC: test_config_read_race failed with 'write PermissionError' and 'read PermissionError'."""
    end = time.monotonic() + seconds
    while True:
        try:
            return fn()
        except PermissionError:
            if time.monotonic() >= end:
                raise
            time.sleep(pause)


def _read_retry(path):
    return _retry(lambda: path.read_text(encoding="utf-8-sig"))


def read_json(path, damaged_if=lambda d: False):
    """Read one of your JSON files. -> (data, ok). Missing file: (None, True). A file that cannot be read, or whose
    content `damaged_if` rejects, is set aside: (None, True) once it is out of the way, (None, False) when it could
    not be moved (then do not write it)."""
    try:
        d = json.loads(_read_retry(path))
        if damaged_if(d):
            raise ValueError(f"unexpected content ({type(d).__name__} at the top)")
        return d, True
    except FileNotFoundError:
        return None, True
    except ValueError as e:        # bad JSON or not UTF-8 (UnicodeDecodeError is a ValueError)
        time.sleep(0.1)            # D10-01: a file being replaced at this instant is not damaged: look once more before setting it aside
        try:
            d = json.loads(_read_retry(path))
            if not damaged_if(d):
                return d, True
        except FileNotFoundError:
            return None, True
        except (ValueError, OSError):
            pass
        return None, bool(set_aside(path, e))


def damaged_files(folder=None):
    """Damaged copies still lying beside the program, newest first, for the dashboard's warning."""
    base = folder or paths.profile_dir()
    out = []
    for where in (base, base / "tracker", base / "evidence"):       # the tracker and the experience bank keep their files in these folders
        try:
            out += [f.name for f in where.iterdir() if DAMAGED.match(f.name)]
        except OSError:
            pass
    return sorted(out, reverse=True)


# E9-04: settings (config.json) that cannot be read are put back from the newest readable dated copy, and the page says so once.
NOTICES = []        # [{"kind": "settings_restored", "when": "HH:MM", "copy": name, "kept": name}] until the page has shown them


def _newest_good_config(path):
    found = []
    for pat, folder in (("config-*.json", backups_of(path)), ("config.backup-*.json", path.parent)):
        try:
            found += [f for f in folder.glob(pat)]
        except OSError:
            pass
    for f in sorted(found, key=lambda x: x.stat().st_mtime if x.exists() else 0, reverse=True):
        try:
            d = json.loads(f.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and d:
            return f, d
    return None, None


def heal_config(path):
    """If config.json cannot be read (cut short, empty, not a settings object) keep the damaged file in state\backups
    and put back the newest readable dated copy. -> True when something was done. Never raises."""
    try:
        try:
            if isinstance(json.loads(_read_retry(path)), dict):        # a read refused during a replace is not damage (review of bdfa7fbd)
                return False
        except FileNotFoundError:
            return False
        except (OSError, ValueError) as e:
            err = e
        else:
            err = ValueError("settings are not an object")
        stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
        folder = backups_of(path)
        folder.mkdir(parents=True, exist_ok=True)
        kept = folder / f"config.damaged-{stamp}.json"
        n = 1
        while kept.exists():
            n += 1
            kept = folder / f"config.damaged-{stamp}-{n}.json"
        copy, data = _newest_good_config(path)
        os.replace(path, kept)
        if copy is not None:
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
            when = datetime.fromtimestamp(copy.stat().st_mtime).strftime("%H:%M")
        else:
            when = ""
        note = {"kind": "settings_restored", "when": when, "copy": copy.name if copy else "", "kept": kept.name}
        NOTICES.append(note)
        _keep_notice(path, note)
        errlog.record(f"config.json could not be read; the damaged file is kept as state/backups/{kept.name}"
                      + (f" and the copy {copy.name} was put back" if copy else " and no readable copy was found"), err, to=_log(path))
        return True
    except OSError as e:
        errlog.record("config.json could not be read and could not be put back", e, to=_log(path))
        return False


def _notice_file(path):
    return path.parent / "state" / "notices.json"


def _keep_notice(path, note):
    """R119-5: the page asks the running program for the notice, but the damage may be found by another process (the launcher, a search)
    before the page is open. The notice is also kept in state\notices.json until the page has shown it."""
    try:
        f = _notice_file(path)
        f.parent.mkdir(parents=True, exist_ok=True)
        try:
            kept = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            kept = []
        kept = [k for k in kept if isinstance(k, dict)] + [note]
        f.write_text(json.dumps(kept[-5:], ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def take_notices():
    out = list(NOTICES)
    del NOTICES[:]
    try:
        from jf.core import paths
        f = _notice_file(paths.P("config.json"))
        if f.is_file():
            for k in json.loads(f.read_text(encoding="utf-8")):
                if isinstance(k, dict) and k not in out:
                    out.append(k)
            f.unlink()
    except (OSError, ValueError, ImportError):
        pass
    return out
