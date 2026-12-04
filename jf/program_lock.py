"""D10-07: one Job Finder per data folder. The page server takes state/program.lock (process id, start time, port) while it runs. A second start on the same
folder finds the first one alive, opens its page and ends, so two programs never write the same files (two writers corrupted marks.json in the audit).
A lock whose process has ended is stale and taken over, so a crash never blocks the next start. A different data folder has its own lock and its own port."""
import json
import os
import time

from jf.profile.state import state_dir
from jf.search_lock import _alive


def lock_file():
    return state_dir() / "program.lock"


def _process_started(pid):
    """When the process with this id began (seconds since 1970), or None when that cannot be read (not Windows, or no access)."""
    import sys
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = wintypes.HANDLE
    h = k.OpenProcess(0x1000, False, int(pid))
    if not h:
        return None
    try:
        c, e, kt, ut = (wintypes.FILETIME() for _ in range(4))
        if not k.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)):
            return None
        ticks = (c.dwHighDateTime << 32) | c.dwLowDateTime            # 100 ns since 1601
        return ticks / 1e7 - 11644473600
    finally:
        k.CloseHandle(h)


def _pid_reused(pid, started):
    """True when the process now holding this id began after the lock was written: the program that wrote the lock has ended and Windows gave its
    id to another process (seen on a clean Windows 11 VM 30 Nov 2026: a killed Job Finder's id went to RuntimeBroker and the next start said
    'already running'). A reboot does the same."""
    began = _process_started(pid)
    try:
        return began is not None and began > float(started) + 5
    except (TypeError, ValueError):
        return False


def holder():
    """{pid, started, port} of the Job Finder running on this folder now, or None (no lock, or one left by a program that has ended)."""
    try:
        d = json.loads(lock_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or not _alive(d.get("pid")) or int(d.get("pid", 0)) == os.getpid():
        return None
    if _pid_reused(d.get("pid"), d.get("started")):
        return None
    return d


def acquire(port=0):
    """None when this process now holds the lock, else the other program's {pid, started, port}."""
    for _ in range(2):
        h = holder()
        if h:
            return h
        try:
            lock_file().parent.mkdir(parents=True, exist_ok=True)
            tmp = lock_file().with_name(f"program.lock.{os.getpid()}.tmp")                     # written whole under its own name, then renamed: never read half written
            tmp.write_text(json.dumps({"pid": os.getpid(), "started": time.time(), "port": int(port)}), encoding="utf-8")
            os.replace(tmp, lock_file())
            return None
        except OSError:
            continue
    return holder() or {"pid": 0, "started": time.time(), "port": 0}


def set_port(port):
    """Record the port this program's page is on, once it is known."""
    try:
        acquire_port = {"pid": os.getpid(), "started": time.time(), "port": int(port)}
        tmp = lock_file().with_name(f"program.lock.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(acquire_port), encoding="utf-8")
        os.replace(tmp, lock_file())
    except OSError:
        pass


def release():
    try:
        if int(json.loads(lock_file().read_text(encoding="utf-8")).get("pid", 0)) == os.getpid():
            lock_file().unlink()
    except (OSError, ValueError):
        pass
