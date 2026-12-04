"""state/<name>.json: caches and counters that can be rebuilt (R.2 M2: split out of jf/core/__init__.py)."""
import json
import os
import threading
from datetime import datetime

from jf.core import paths


def state_dir():
    """Cooldowns and caches; safe to delete, never holds history. Looked up at call time in the profile (stage B0); a test may set STATE_DIR."""
    return globals().get("STATE_DIR") or paths.P("state")


def __getattr__(name):           # STATE_DIR still reads (and mock.patch can still replace it), always current
    if name == "STATE_DIR":
        return state_dir()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# state files that are nothing but caches of pages fetched before (second batch item 9): a damaged one is simply
# started again. Every other state file holds something that cannot be fetched again (paid runs, AI readings, the
# search statistics, Workable's cooldown, e-mails older than a search reads) - a damaged one is kept for you.
CACHES = {"workable_cache", "recruiter_pages", "company_sites"}


def load_state(name, default):
    """Read state/<name>.json. A damaged file is never written over: it is renamed <name>.damaged-<time>.json (kept in
    state\\) and the search carries on as with an empty one - for a cache that is all (one line in errors.log); for
    anything else it is written to errors.log as a problem, so the bell shows it."""
    path = state_dir() / f"{name}.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except ValueError as e:                  # damaged (bad JSON, not UTF-8): set aside, start empty
        from jf.core import errlog
        keep = state_dir() / f"{name}.damaged-{datetime.now():%Y%m%d-%H%M%S}.json"
        try:
            os.replace(path, keep)
            where = f"kept as state\\{keep.name}"
        except FileNotFoundError:            # another thread set it aside a moment ago
            return default
        except OSError as e2:
            where = f"could not be set aside ({type(e2).__name__})"
        if name in CACHES:
            errlog.warn(f"state\\{name}.json was damaged", e, f"A cache: started again empty ({where}).")
        else:
            errlog.record(f"state\\{name}.json was damaged", e, f"Job Finder carried on without it; the damaged file is {where}.")
        return default
    except OSError as e:                     # locked by another program: carry on empty this time
        from jf.core import errlog
        errlog.warn(f"reading state\\{name}.json", e, "Treated as empty; the search carries on.")
        return default


def save_state(name, data):
    """Write state/<name>.json via a temporary file, so a crash cannot leave half a file."""
    sd = state_dir()
    sd.mkdir(parents=True, exist_ok=True)
    tmp = sd / f"{name}.json.{os.getpid()}.{threading.get_ident()}.tmp"        # one file per writer: two processes (the scheduled search and a manual one) must not share it (review #14)
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(sd / f"{name}.json")
