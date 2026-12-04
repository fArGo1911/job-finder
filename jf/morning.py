"""The scheduled free search, 07:00 and 15:00 (version 3, stage D; the owner approved this exception to 'nothing runs on its own').

Windows Task Scheduler starts `pythonw.exe job_finder.py --scheduled` twice a day. It runs the free search exactly as
More > Search free sources only does (free sources and the local AI, never a paid LinkedIn search), records history,
writes its log to state/scheduled_search.log, and ends with a Windows notification. It takes the search lock like every other
search, so it never runs beside a search started from the dashboard: if one is running, it stops quietly."""
import json
import re
import subprocess
import sys
from datetime import date, datetime
from xml.sax.saxutils import escape

from jf.core import errlog
from .core import BASE
from jf.core import paths
from jf.profile.state import state_dir


def log_file():
    """state/scheduled_search.log in the profile, looked up at call time; a test may set morning.LOG."""
    return globals().get("LOG") or state_dir() / "scheduled_search.log"


def __getattr__(name):
    if name == "LOG":
        return log_file()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"   # Windows PowerShell's id
CLOSED_STAGE = re.compile(r"Declined|Withdrawn|Rejected|Closed")            # as CLOSED_STAGE in the dashboard
BUSY = 3                                                           # job_finder.main(): another search holds the lock


def follow_ups_due(marks, today=None):
    """Follow-ups due today or earlier, as the dashboard counts them (followDue in report.py)."""
    today = today or date.today().isoformat()
    return sum(1 for m in marks.values() if isinstance(m, dict) and m.get("follow_up") and m["follow_up"] <= today
               and (m.get("applied") or m.get("saved")) and not (m.get("applied") and CLOSED_STAGE.search(m.get("stage") or "")))


def message(code, summary, due, lang=None):
    """-> (title, text) for the notification, in the profile's language (B7, audit 20)."""
    from jf import i18n
    if lang is None:
        try:
            from jf.core import load_json
            lang = i18n.language(load_json(paths.P("config.json"), {}))      # tried again when another request is replacing it
        except (OSError, ValueError):
            lang = i18n.REFERENCE
    if code != 0:
        return i18n.t("morning.fail_title", lang), i18n.t("morning.fail_text", lang)
    if (summary or {}).get("down"):
        if summary.get("down_kind") == "sites":        # every site answered with a fault of its own: not the internet
            return i18n.t("morning.down_title_sites", lang), i18n.t("morning.down_text_sites", lang)
        return i18n.t("morning.down_title", lang), i18n.t("morning.down_text", lang)
    if (summary or {}).get("empty"):                   # AZ-6.F5: no source gave a single advert; not "No new matches"
        return i18n.t("morning.empty_title", lang), i18n.t("morning.empty_text", lang, when=summary.get("kept_from") or "")
    n, good = (summary or {}).get("new", 0), (summary or {}).get("good", 0)
    bits = [i18n.t("morning.new", lang, n=n) + (", " + i18n.t("morning.good", lang, good=good) if good else "") if n else i18n.t("morning.none", lang)]
    if due:
        bits.append(i18n.t("morning.due", lang, n=due))
    return i18n.t("morning.title", lang, bits=", ".join(bits)), i18n.t("morning.done", lang)


def dashboard_url(launch_key=None):
    """The address of a Job Finder dashboard that is open now, or '' when none runs. launch_key is jf.web.launch_key, passed in by the caller
    (job_finder): this module sits below the web layer (tests/test_layers.py)."""
    if launch_key is None:
        return ""
    d = launch_key.recorded()              # AZ privacy 15: this profile's own Job Finder, opened through its start address
    if d and already_running(int(d.get("port") or 0), profile_hash()):
        return launch_key.open_url(d["port"], d["key"])
    return ""


def notify(title, text, launch):
    """A Windows notification; clicking it opens `launch` (an address or a file). Returns True when shown."""
    xml = (f'<toast activationType="protocol" launch="{escape(launch, {chr(34): "&quot;"})}">'
           f'<visual><binding template="ToastGeneric"><text>{escape(title)}</text><text>{escape(text)}</text></binding></visual></toast>')
    q = lambda s: "'" + s.replace("'", "''") + "'"           # a PowerShell string: no backslash escapes, ' doubled
    ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null\n"
          "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null\n"
          "$x = New-Object Windows.Data.Xml.Dom.XmlDocument\n"
          f"$x.LoadXml({q(xml)})\n"
          f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier({q(APP_ID)}).Show("
          "[Windows.UI.Notifications.ToastNotification]::new($x))\n")
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", "-"],
                           input=ps, text=True, capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def last_run(text=None):
    """The newest run in state/scheduled_search.log, for Settings > 4. Reminders: {at, result, ok} (ok None when the
    run wrote no result: still running, or stopped without a word), or None when there has been no run."""
    if text is None:
        try:
            text = log_file().read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
    heads = list(re.finditer(r"(?m)^===== scheduled search starting (\d{4}-\d\d-\d\d \d\d:\d\d)", text)) \
        or list(re.finditer(r"(?m)^===== scheduled search (\d{4}-\d\d-\d\d \d\d:\d\d)", text))
    if not heads:
        return None
    block = text[heads[-1].start():]
    note = re.search(r"Notification: (?:Job Finder: )?(.*?) \((?:shown|could not be shown)\)", block)
    if note:
        return {"at": heads[-1].group(1), "result": note.group(1), "ok": "stopped" not in note.group(1)}
    if "Another search was running" in block:
        return {"at": heads[-1].group(1), "result": "did nothing, because another search was running", "ok": True}
    if "stopped before it began" in block or "Unexpected error" in block or "Traceback" in block:
        return {"at": heads[-1].group(1), "result": "stopped with a problem", "ok": False}
    return {"at": heads[-1].group(1), "result": "no result written (still running, or it stopped without a word)", "ok": None}


def log_tail(chars=20000):
    """The end of state/scheduled_search.log, for 'Read the log' in Settings > 4. Reminders."""
    try:
        text = log_file().read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return text[-chars:].lstrip("\n")


def run(main, launch_key=None):
    """Run the free search (main = job_finder.main) with the output in state/scheduled_search.log, then notify."""
    import os
    log_file().parent.mkdir(parents=True, exist_ok=True)
    os.environ.update(JF_BY="the scheduled search", JF_NO_OPEN="1", JF_LOG_TIMES="1")
    sys.argv = [sys.argv[0]]                       # a plain search: no paid flag can reach it
    with open(log_file(),"a", encoding="utf-8") as log:
        from jf.core import errlog
        sys.stdout = sys.stderr = errlog.Scrubbed(log)       # no key or token reaches this log either (P4.4)
        print(f"\n===== scheduled search {datetime.now():%Y-%m-%d %H:%M} =====", flush=True)
        try:
            code = main()
        except Exception as e:                    # never a silent failure: say it in the log and the notification
            from jf.core import errlog
            errlog.record("the scheduled search", e)
            print(f"Unexpected error: {type(e).__name__}: {e} (the full detail is in state\\errors.log)", flush=True)
            code = 1
        if code == BUSY:
            print("Another search was running, so the scheduled search did nothing.", flush=True)
            return code
        from jf.tracker import marks as marks_store
        title, text = message(code, search_summary(), follow_ups_due(marks_store.load()))
        url = dashboard_url(launch_key) or (BASE / "Open Job Finder.bat").as_uri()
        print(f"Notification: {title} ({'shown' if notify(title, text, url) else 'could not be shown'}); click opens {url}", flush=True)
        return code


PORT_RANGE = range(8765, 8785)


def profile_hash():
    """A short hash of this profile's folder (never the path): the token refusal carries the same one, so a second start can tell whose copy answers (B10, audit 20)."""
    import hashlib
    return hashlib.sha256(str(paths.profile_dir()).lower().encode("utf-8")).hexdigest()[:12]


def already_running(port, profile=None):
    """Is a Job Finder dashboard answering on this port? (A 2-second look at this PC only.) With `profile` (B10, audit 20): only one that belongs to
    that profile; a copy that answers with another profile's hash is somebody else's, and a second start takes the next port."""
    import http.client
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        c.request("GET", "/api/status")          # without the token Job Finder answers 403 with its own message
        r = c.getresponse()
        body = r.read(300)
        if not (r.status == 403 and b"missing or wrong token" in body):
            return False
        if profile:
            try:
                theirs = json.loads(body.decode("utf-8", "replace")).get("profile")
            except ValueError:
                theirs = None
            if theirs != profile:            # review LOW: a reply without this profile's hash (a port squatter) is not ours
                return False
        return True
    except (OSError, http.client.HTTPException):
        return False


_SUMMARY = {"mtime": None, "value": None}


def search_summary():
    """What the last search found, for the 'search finished' notification (version 3, stage C): matches first found
    by this search ('fresh'; 'new' means first seen within the last days) and how many of them are Excellent or Good.
    Read from last_results.json, again only when the file has changed."""
    f = paths.P("last_results.json")
    try:
        mtime = f.stat().st_mtime
        if _SUMMARY["mtime"] != mtime:
            from jf import advert_store
            last = advert_store.last_results(f)          # ADVERT-STORE-01 part 2: from the store when it holds exactly this file
            jobs = last.get("jobs", [])
            new =[j for j in jobs if j.get("fresh") and str(j.get("category", "")).startswith(("Excellent", "Good", "Potential"))]
            from jf.core import failures
            statuses = last.get("statuses", [])
            down = failures.search_down(statuses)     # no source answered (R97-2)
            kept = (last.get("stats") or {}).get("kept_from") or {}         # AZ-6.F5, F6: nothing was read; the list on screen is the last one that read adverts
            _SUMMARY.update(mtime=mtime, value={"new": len(new), "good": sum(1 for j in new if str(j.get("category", "")).startswith(("Excellent", "Good"))), "down": down,
                                                **({"down_kind": failures.down_kind(statuses)} if down else {}),
                                                **({"kept_from": kept.get("when") or "", "empty": kept.get("why") == "empty"} if kept else {})})
        return _SUMMARY["value"]
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        errlog.warn("search summary: reading last_results.json", e)
        return None
