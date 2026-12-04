"""Logging fix 5: the scheduled search writes to state\\scheduled_search.log from its very first line.

Task Scheduler starts `pythonw.exe job_finder.py --scheduled`, which has no window: anything that goes wrong before
jf/morning.py opens the log (a missing or broken package while job_finder.py imports the search) used to vanish.
job_finder.py calls start() before its other imports. Standard library only, so it works when the rest does not."""
import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

from jf.core import paths      # standard library only, like this file


def log_file():
    return globals().get("LOG") or paths.P("state", "scheduled_search.log")



HEADER = "===== scheduled search starting"
MAX_BYTES = 2_000_000      # second batch item 6 (the owner: 2 MB a log): past this, the oldest runs are dropped
KEEP_BYTES = 1_000_000     # ... down to about this much, starting at a run's first line


def trim(log, max_bytes=MAX_BYTES, keep_bytes=KEEP_BYTES):
    """Keep the log under max_bytes: drop the oldest runs so about keep_bytes remain, cut at a run's starting line.
    Done before the log is opened, so nothing holds it. Returns True when it was trimmed; never raises."""
    try:
        if log.stat().st_size <= max_bytes:
            return False
        text = log.read_text(encoding="utf-8", errors="replace")
        cut = text.find(HEADER, max(0, len(text) - keep_bytes))
        if cut < 0:
            cut = len(text) - keep_bytes
        tmp = log.with_name(log.name + ".tmp")
        tmp.write_text(f"(older runs removed {datetime.now():%Y-%m-%d %H:%M} to keep this log under {max_bytes // 1_000_000} MB)\n"
                       + text[cut:], encoding="utf-8")
        os.replace(tmp, log)
        return True
    except OSError:
        return False


def start(log=None):
    """Send stdout and stderr to the log (appended, line by line) and write the starting line. A fault that stops the
    program before the search begins is then written there in full, and to state\\errors.log."""
    log = log or log_file()
    trim(log)
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        fh = open(log, "a", encoding="utf-8", buffering=1)
    except OSError:
        return None
    sys.stdout = sys.stderr = fh
    print(f"\n{HEADER} {datetime.now():%Y-%m-%d %H:%M:%S} (process {os.getpid()})", flush=True)
    before = sys.excepthook

    def hook(kind, value, tb):
        try:
            fh.write("The scheduled search stopped before it began: "
                     + "".join(traceback.format_exception(kind, value, tb)))
            fh.flush()
            from jf.core import errlog
            errlog.record("the scheduled search, while starting", value)
        except Exception:  # deliberate: the logger cannot log its own failure
            before(kind, value, tb)
    sys.excepthook = hook
    return fh
