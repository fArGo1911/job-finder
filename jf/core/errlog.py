"""state/errors.log: the full detail of every crash, so a fault can be found afterwards.

A search, the scheduled search and the dashboard server each write here when something goes wrong that they did not
expect: the time, where it happened, and the whole traceback (the window or the search log only shows one line).
The page's own script errors are sent here too. A caller that hangs up early is not a fault and is not written.

The file is kept small: past 1 MB it becomes errors.log.1 (the older .1 becomes .2, and so on, three kept). Writing
here never raises - a failure to record a fault must not become a second fault."""
import os
import re
import threading
import traceback
from datetime import datetime

from pathlib import Path

# standard library only (not jf.core, which needs requests): the scheduled search records a failed import with this
from jf.core import paths    # also standard library only


def errors_log():
    """state/errors.log in the profile, looked up at call time (stage B0); a test may set errlog.ERRORS."""
    return globals().get("ERRORS") or paths.P("state", "errors.log")


def __getattr__(name):
    if name == "ERRORS":
        return errors_log()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


REFUSED = []     # in a test run: each log path refused because it lies outside the temporary folder (Health D0); the suite fails on any


def _refused(log):
    """In a test run only temporary logs may be written: a real person's errors.log is never touched by a test (Health D0, 30 Nov 2026:
    14 of the 24 rows on the owner's Health page came from runs on 17 and 25 Nov). Remembers a refused path for the end-of-run check."""
    if paths.under_test() and not paths.in_temp(log):
        REFUSED.append(str(log))
        return True
    return False


MAX_BYTES = 1_000_000
KEEP = 3
QUIET = (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)   # the other side hung up: not a fault
_lock = threading.Lock()


# Shapes of a secret that must never reach a log: provider keys, bearer tokens, and key/token/password in a URL or header.
#   - a provider key standing alone (a word boundary before it: 'risk-management-director-12345' in a job URL is not a key);
#   - 'Bearer'/'Basic' followed by a token that contains a digit ('basic settings' is ordinary text);
#   - key / token / password / secret / authorization set with = or : , the value either quoted (spaces allowed, as in a
#     Gmail app password) or running to a space, & or quote (so ; , ) inside it do not end it); and a bare key=... parameter;
#   - the user:password part of a web address (the part before the @ sign).
_SECRET = re.compile(
    r"(?P<alone>(?<![A-Za-z0-9])(?:sk-[A-Za-z0-9_\-]{12,}|apify_api_[A-Za-z0-9]{8,}|gh[pous]_[A-Za-z0-9]{20,}))"
    r"|(?P<auth>(?<![A-Za-z0-9])(?i:bearer|basic)\s+(?=[A-Za-z0-9._~+/=\-]*\d)[A-Za-z0-9._~+/=\-]{8,})"
    r"|(?P<jooble>(?<=jooble\.org/api/)[^\s/?\"'&]+)"
    r"|(?P<pair>(?<![A-Za-z0-9])(?i:(?:api[_-]?key|apikey|app[_-]?key|app[_-]?id|token|password|passwd|secret|authorization|x-api-key)[\"']?\s*[=:]\s*|key=)"
    r"(?:(?i:bearer|basic)\s+)?)(?:\"[^\"\n]{1,200}\"|'[^'\n]{1,200}'|(?i:[a-z]{4}(?:[ \t]+[a-z]{4}){3})(?![a-zA-Z])|[^\s&\"']{4,})"
    r"|(?P<url>(?<=://)[^/\s:@]+:[^/\s@]+(?=@))")


def scrub(text, by_value=True, max_age=0):
    """Replace anything shaped like a key, token or password with ..., and every key Job Finder stores for this profile by its exact
    value (audit 11 H3); used on everything written to a log. by_value=False is the shapes only."""
    def sub(m):
        return (m.group("pair") + "...") if m.group("pair") else "..."
    text = _SECRET.sub(sub, str(text))
    if by_value:
        try:
            from jf.core import known_secrets
            text = known_secrets.hide(text, max_age=max_age)
        except Exception:              # noqa: BLE001 - writing a log never fails because the key store could not be read  # deliberate: the logger cannot log its own failure
            pass
    return text


class Scrubbed:
    """A text stream that scrubs each whole line before it reaches the real one (the scheduled search's log: review 25 Nov,
    'only errlog.record was scrubbed'). Lines are held until their newline, so a secret is never cut in half by two writes."""

    def __init__(self, stream):
        self._s, self._buf = stream, ""

    def write(self, text):
        self._buf += str(text)
        *lines, self._buf = self._buf.split("\n")
        for ln in lines:
            self._s.write(scrub(ln) + "\n")
        return len(text)

    def flush(self):
        if self._buf:
            self._s.write(scrub(self._buf, max_age=30))
            self._buf = ""
        self._s.flush()

    def __getattr__(self, name):
        return getattr(self._s, name)


def _rotate(path):
    try:
        if path.stat().st_size < MAX_BYTES:
            return
    except OSError:
        return
    for i in range(KEEP, 0, -1):
        src = path if i == 1 else path.with_name(f"{path.name}.{i - 1}")
        try:
            if src.exists():
                os.replace(src, path.with_name(f"{path.name}.{i}"))
        except OSError:       # another program has it open: try again next time
            return


def record(where, exc=None, detail="", to=None):
    """Append one entry: time, where, and the traceback of `exc` (or of the exception being handled now).
    `to` is another log file (a data file's own state\\errors.log). Returns the text written ('' when nothing
    was, e.g. for a caller that hung up)."""
    if exc is None:
        import sys
        exc = sys.exc_info()[1]
    if isinstance(exc, QUIET):
        return ""
    lines = [f"===== {datetime.now():%Y-%m-%d %H:%M:%S} | {where} | process {os.getpid()}"]
    if detail:
        lines.append(str(detail).rstrip())
    if exc is not None:
        lines.append("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)).rstrip())
    text = scrub("\n".join(lines)) + "\n\n"
    try:
        with _lock:
            log = Path(to or errors_log())
            if _refused(log):
                return ""
            log.parent.mkdir(parents=True, exist_ok=True)
            _rotate(log)
            with open(log, "a", encoding="utf-8") as f:
                f.write(text)
    except OSError:
        return ""
    return text


_HEAD = None


def recent(n=40, path=None, every_file=False):
    """The newest entries of errors.log (and errors.log.1 when the current file has fewer; with every_file, all KEEP older
    files, for a count over days that must not come out short after a busy week), newest first:
    [{"at": "2026-11-17T07:00:12", "where", "warning": bool, "text"}] - for Statistics > Problems (second batch item 5).
    Never raises: an unreadable log gives []."""
    import re
    global _HEAD
    _HEAD = _HEAD or re.compile(r"^===== (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) \| (.*?) \| process \d+\s*$", re.M)
    log = path or errors_log()
    out = []
    for f in [log] + [log.with_name(f"{log.name}.{i}") for i in range(1, (KEEP if every_file else 1) + 1)]:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        heads = list(_HEAD.finditer(text))
        part = []
        for i, h in enumerate(heads):
            body = text[h.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)].strip()
            where = h.group(2)
            warning = where.startswith("warning: ")
            part.append({"at": h.group(1).replace(" ", "T"), "where": where[9:] if warning else where, "warning": warning,
                         "text": body[:4000]})
        out = part[::-1] + out if f is log else out + part[::-1]
        if len(out) >= n:
            break
    return out[:n]


def errors_since(hours=24, path=None):
    """The times of the errors (not warnings) written in the last `hours`, newest first - for the bell."""
    from datetime import timedelta
    cut = (datetime.now() - timedelta(hours=hours)).isoformat(timespec="seconds")
    return [e["at"] for e in recent(200, path) if not e["warning"] and e["at"] >= cut][:50]


_warned = set()
_in_warn = threading.local()     # set while warn() writes: a fault met by the logger itself (the key store unreadable while scrubbing) is not a second warning of that call
MAX_WARNINGS = 100       # per process: a fault repeated in a loop cannot fill the log


def warn(where, exc=None, detail=""):
    """A fault that was handled - the program carried on with a default (an empty list, no answer, the old value) -
    is written as a warning, so it is no longer silent. The same warning (place + kind + message) is written once a
    process; after MAX_WARNINGS one line says the rest are left out. Returns the text written, or ''."""
    if exc is None:
        import sys
        exc = sys.exc_info()[1]
    if isinstance(exc, QUIET) or getattr(_in_warn, "on", False):
        return ""
    import re      # a memory address ("object at 0x0000021F...") differs each time: not part of what makes it the same
    key = (where, type(exc).__name__ if exc else "", re.sub(r"0x[0-9a-fA-F]+", "", str(exc if exc else detail))[:200])
    with _lock:
        if key in _warned or len(_warned) > MAX_WARNINGS:
            return ""
        _warned.add(key)
        full = len(_warned) > MAX_WARNINGS
    _in_warn.on = True
    try:
        if full:
            return record("warning: too many", None, f"{MAX_WARNINGS} warnings written by this process; further ones are left out")
        return record(f"warning: {where}", exc, detail)
    finally:
        _in_warn.on = False


# Health step 15 (audit D0): entries that Job Finder's own tests wrote into a real errors.log before the D0 guard. A test run under Linux (WSL) names its
# files with POSIX paths (a traceback File line under the mnt, home or tmp root); a Windows install never does, so such an entry is a test's, not the person's.
_TEST_PATH = re.compile(r'(?m)^[ \t]+File "/(?:mnt|home|tmp)/')      # a traceback's own File line only, never a path quoted in a message
_ENTRY_START = re.compile(r"(?m)^===== ")      # not _HEAD: recent() keeps its own pattern under that name


def _entries(text):
    """[(start, end, first line)] of each '===== ' entry in the log text, in file order."""
    starts = [m.start() for m in _ENTRY_START.finditer(text)]
    return [(s, (starts[i + 1] if i + 1 < len(starts) else len(text)), text[s:text.find("\n", s) if "\n" in text[s:] else len(text)].rstrip("\r"))
            for i, s in enumerate(starts)]


def test_entries(path=None):
    """The first lines of the entries in errors.log that a test wrote (see _TEST_PATH); [] when there are none or the file cannot be read. Read only."""
    try:
        text = Path(path or errors_log()).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [head for s, e, head in _entries(text) if _TEST_PATH.search(text[s:e])]


def remove_test_entries(path=None, expect=None):
    """Removes exactly the entries test_entries() lists, after keeping a copy beside the file (errors.log.before-cleanup). `expect` is the number the
    person was shown: when the file now holds a different number, nothing is removed (the list changed under the offer). -> {"removed": n, "kept": path} or
    {"removed": 0, "changed": True}."""
    log = Path(path or errors_log())
    with _lock:              # record() appends and rotates under this lock: no entry written meanwhile is lost (review of d2ff1d79)
        raw = log.read_bytes()
        text = raw.decode("utf-8", errors="surrogateescape")
        drop = [(s, e) for s, e, _ in _entries(text) if _TEST_PATH.search(text[s:e])]
        if expect is not None and len(drop) != expect:
            return {"removed": 0, "changed": True}
        if not drop:
            return {"removed": 0}
        keep = log.with_name(f"{log.name}.before-cleanup-{datetime.now():%Y%m%d-%H%M%S}")
        n = 1
        while keep.exists():          # an earlier copy is never written over
            n += 1
            keep = log.with_name(f"{log.name}.before-cleanup-{datetime.now():%Y%m%d-%H%M%S}-{n}")
        keep.write_bytes(raw)
        out, at = [], 0
        for s, e in drop:
            out.append(text[at:s])
            at = e
        out.append(text[at:])
        tmp = log.with_name(log.name + ".cleanup-tmp")
        tmp.write_bytes("".join(out).encode("utf-8", errors="surrogateescape"))
        os.replace(tmp, log)
    return {"removed": len(drop), "kept": str(keep)}
