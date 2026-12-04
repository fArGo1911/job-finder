"""One search at a time, whoever starts it (version 3, stage D; Fable's audit B3).

The dashboard's runner only knows its own child process, so a search started by the morning task was invisible to it
and the two could run at once: each loads history.json at the start and writes it at the end, and the later writer
dropped the other's new entries. Every search now takes state/search.lock (process id, start time, who started it)
and frees it at the end. A lock whose process is no longer running, or that is older than LOCK_MAX_AGE, is stale and
ignored, so a crash never blocks searching."""
import json
import os
import sys
import time

from jf.profile.state import state_dir


def lock_file():
    """state/search.lock in the profile, looked up at call time; a test may set search_lock.LOCK."""
    return globals().get("LOCK") or state_dir() / "search.lock"


def __getattr__(name):
    if name == "LOCK":
        return lock_file()
    if name == "STATE_DIR":
        return state_dir()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


LOCK_MAX_AGE = 3 * 3600          # a search takes 5-25 minutes; after three hours the person is asked (B5, audit 20): age alone never frees the lock
START_SLACK = 2.0                # seconds: two readings of one process's start time agree to within this


def process_start(pid):
    """When this process started (seconds, any fixed origin), or None when the system will not say. Two programs that got the same
    process number at different times have different start times, so a lock whose number was reused is told apart (B5, audit 20)."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return None
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = wintypes.HANDLE
        h = k.OpenProcess(0x1000, False, pid)
        if not h:
            return None
        try:
            c, e, kt, ut = (wintypes.FILETIME() for _ in range(4))
            if not k.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)):
                return None
            return ((c.dwHighDateTime << 32) | c.dwLowDateTime) / 1e7
        finally:
            k.CloseHandle(h)
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
            return int(f.read().rsplit(")", 1)[1].split()[19]) / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError):
        return None


def _alive(pid):
    """Is a process with this id running? Windows: OpenProcess + GetExitCodeProcess (os.kill would end it)."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)            # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259    # STILL_ACTIVE
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def holder():
    """The search holding the lock now, as {pid, started, by}, or None (no lock, or a stale one)."""
    try:
        d = json.loads(lock_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or not _alive(d.get("pid")):
        return None
    mine, now_ = d.get("pstart"), process_start(d.get("pid"))
    if isinstance(mine, (int, float)) and now_ is not None and abs(mine - now_) > START_SLACK:
        return None                                       # the number belongs to another program now: the search that wrote this is gone
    return d


def too_old(d):
    """A search still alive after LOCK_MAX_AGE: the dashboard asks 'A search has been running since <time>. Stop it?' instead of starting a second one."""
    return bool(d) and time.time() - float(d.get("started") or 0) > LOCK_MAX_AGE


def cut_off():
    """True when a search left its lock behind and is no longer running (the program was closed or stopped in the middle of it, E9-11).
    The next search takes the lock over, so this is false again after it."""
    try:
        d = json.loads(lock_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(d, dict) and not _alive(d.get("pid")) and holder() is None


def acquire(by):
    """Take the lock for this process. Returns None when taken (or already ours), else the holder's details."""
    for _ in range(2):
        h = holder()
        if h and int(h.get("pid", 0)) != os.getpid():
            return h
        if h:
            return None                                   # ours already (a search that runs inside another step)
        try:
            lock_file().unlink()                          # stale or absent
        except FileNotFoundError:
            pass
        except OSError:
            pass
        lock_file().parent.mkdir(parents=True, exist_ok=True)
        tmp = lock_file().with_name(f"{lock_file().name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"pid": os.getpid(), "started": time.time(), "by": by, "pstart": process_start(os.getpid())}), encoding="utf-8")
        try:
            os.link(str(tmp), str(lock_file()))           # B5: the file appears whole or not at all; never an empty file another search can mistake for no lock
        except FileExistsError:
            continue                                      # another search took it a moment ago: look again
        except OSError:                                   # no hard links here: the old two-step way
            try:
                fd = os.open(str(lock_file()), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(tmp.read_text(encoding="utf-8"))
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
        from jf.core import outbound
        outbound.log_event("Search started (" + str(by)[:30] + ")", "the job sites you switched on", "search")      # audit 11 M8: one line per search
        return None
    return holder() or {"pid": 0, "started": time.time(), "by": "another search"}


def release():
    """Free the lock if this process holds it."""
    try:
        d = json.loads(lock_file().read_text(encoding="utf-8"))
        if int(d.get("pid", 0)) == os.getpid():
            lock_file().unlink()
    except (OSError, ValueError):
        pass


def held_sentence(held, seconds, lang):
    """R128-2: "Another search is running (who, started when). Nothing was done ...", all words from the catalogue in the profile's language."""
    from jf import i18n
    by = (held or {}).get("by") or ""
    who = i18n.t("dash.run.by_dashboard", lang) if by == "the dashboard" else i18n.t("dash.run.by_scheduled", lang) if by == "the scheduled search" else by or i18n.t("dash.run.by_default", lang)
    mins = int(max(0, seconds) // 60)
    ago = i18n.t("dash.run.ago_now", lang) if mins < 1 else i18n.t("dash.run.ago_min", lang, n=mins)
    return i18n.t("dash.run.lock_held", lang, by=who, ago=ago)
