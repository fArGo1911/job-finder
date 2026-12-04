"""Health step 6 (S52 rebuild, audit section 7): the "needs you" rows, as CONDITIONS, not events.

A condition is something Job Finder can check again now ("the newest backup is 9 days old"); it leaves the list the moment its
check passes. An event is a line in a log; events stay behind "For support" and are never counted here. Every row has one
plain sentence (a catalogue key, en-GB and sv-SE) and one to three actions, and nothing else (NN/g error-message guidelines:
say what is wrong in the person's words and give the way out; Google SRE practice: alert on symptoms a person can act on).

needs_you(state) is pure: it reads a plain dict, so every condition is raised and cleared by a fixture
(tests/test_health_conditions.py). The dict, every key optional:
  now            datetime (default: now)
  failing        failures.streaks(search_log runs): [{"what", "runs", "since", "problem"}]
  last_search    {"when": iso or None, "search_down": bool}
  imports        stats["imports"] of the last search (rows with outcome "not imported" are files that could not be read)
  misread        jf.linkedin.misread_alert_rows(...) entries (Health 4b)
  timed_on       bool: the person's timed searches are switched on
  backup         {"made": iso or None, "failed": bool (the last attempt failed)}
  files          [{"name": catalogue key of the plain name, "ok": bool, "copy_from": iso or None}]
  disk_free_gb   float
  ai             {"on": bool, "answered": bool}
  mail           {"connected": bool, "ok": bool, "since": iso}
  paid_nothing   [{"name", "jobs", "matches", "days"}]   (searches that are on, from jf/search_health.py)
  paid_blocked   "" or a catalogue key of the plain reason
  faults_7d      int: internal faults (tracebacks) in the last 7 days
Each row: {"id", "kind", "key", "args", "since", "actions", "counted"}. counted is False only for the internal-fault row,
which the audit keeps out of every count."""
import re
from datetime import datetime

FAIL_RUNS, FAIL_HOURS = 3, 24          # a source counts as failing after 3 searches in a row over more than 24 hours (not a slow-down)
BELL_RUNS, BELL_HOURS = 3, 24          # S52 E9: a failing backup or mail reading reaches the bell after 3 failures in a row or 24 hours (repeated())
NO_SEARCH_DAYS_TIMED, NO_SEARCH_DAYS = 2, 7
BACKUP_DAYS = 7
DISK_GB = 1.0
PAID_LEAST_JOBS = 20

# kind -> the actions its row offers (catalogue keys hc.act.<action>); a kind with no actions may not exist (test)
ACTIONS = {
    "source_failing": ["change_address", "switch_off", "try_again"],
    "search_down": ["search_again"],
    "import_unreadable": ["show_file", "remove_file"],
    "alerts_misread": ["search_now"],
    "no_search": ["search_now", "timed_on"],
    "backup_late": ["backup_now", "choose_folder"],
    "file_unreadable": ["restore"],
    "disk_full": ["open_folder"],
    "ai_silent": ["start_ai", "without_ai"],
    "mail_silent": ["connect_mail"],
    "paid_nothing": ["switch_off_paid", "keep_paid"],
    "paid_blocked": ["open_connections"],
    "internal_fault": ["copy_details", "dismiss"],
}
# kind -> its sentence keys (one per variant); every key has an en-GB and an sv-SE row (test)
SENTENCES = {
    "source_failing": ["hc.source_moved", "hc.source_not_found", "hc.source_refused", "hc.source_silent"],
    "search_down": ["hc.search_down"],
    "import_unreadable": ["hc.import_unreadable"],
    "alerts_misread": ["hc.alerts_misread", "hc.alerts_misread_one"],
    "no_search": ["hc.no_search"],
    "backup_late": ["hc.backup_late", "hc.backup_none", "hc.backup_failed"],
    "file_unreadable": ["hc.file_unreadable", "hc.file_unreadable_plain"],
    "disk_full": ["hc.disk_full"],
    "ai_silent": ["hc.ai_silent"],
    "mail_silent": ["hc.mail_silent"],
    "paid_nothing": ["hc.paid_nothing", "hc.paid_nothing_day"],
    "paid_blocked": ["hc.paid_blocked"],
    "internal_fault": ["hc.internal_fault", "hc.internal_fault_one"],
}
from jf.core.failures import SEP     # "<source> · <site>" for one site of a many-site source


def _dt(x):
    try:
        return datetime.fromisoformat(str(x)[:19]) if x else None
    except ValueError:
        return None


def _hours(a, b):
    a, b = _dt(a), _dt(b)
    return (b - a).total_seconds() / 3600 if a and b else None


def _row(kind, key, args=None, since=None, rid=None, counted=True, bell=None):
    return {"id": f"{kind}:{rid}" if rid else kind, "kind": kind, "key": key, "args": dict(args or {}), "since": since or "",
            "actions": list(ACTIONS[kind]), "counted": counted, "bell": counted if bell is None else bool(bell and counted)}


def repeated(fails, since, now):
    """S52 E9 (SEAT 42's ruling, 1 Dec 2026): a background job's failure reaches the bell once it failed BELL_RUNS times in a row, or has kept
    failing for more than BELL_HOURS; Health lists it at once either way. One row per problem, with the Health card's own sentence."""
    if int(fails or 0) >= BELL_RUNS:
        return True
    h = _hours(since, now.isoformat(timespec="seconds")) if since else None
    return h is not None and h > BELL_HOURS


IMPORT_FILE = re.compile(r"could not be imported", re.I)    # older versions logged an unreadable import file as a failing source: it is the import row
SLOW_DOWN = re.compile(r"slow down|paused until|rate.?limit|\b429\b|too many requests", re.I)   # a site asking us to wait is never a failure (audit section 7)


def _source_key(problem):
    """The sentence for a failing source, from what the site answered: 404/410 says the page moved; a name or company that
    cannot be found says only that (Opus review: "moved" is not known then); a refusal; anything else, not answering."""
    p = str(problem).lower()
    if re.search(r"\b(404|410)\b", p):
        return "hc.source_moved"
    if any(x in p for x in ("not found", "notfound", "getaddrinfo", "name or service", "nodename", "no longer")):
        return "hc.source_not_found"
    if re.search(r"\b403\b", p) or any(x in p for x in ("blocked", "captcha", "refus", "forbidden")):
        return "hc.source_refused"
    return "hc.source_silent"


def internal_faults(days=7, now=None, path=None):
    """The internal faults of the last `days` days: every error (not warning) in errors.log and its kept older files, whatever
    its shape: a Python traceback, a script error in the browser, a fault recorded without an exception, a failed backup. Only
    the automatic backup skipped because a search was running is left out: it is logged on purpose and asked again after the
    search (Opus reviews of step 6, 30 Nov 2026)."""
    from datetime import timedelta
    from jf.core import errlog
    cut = ((now or datetime.now()) - timedelta(days=days)).isoformat(timespec="seconds")
    return [e for e in errlog.recent(5000, path, every_file=True) if not e["warning"] and e["at"] >= cut and not _busy_backup(e)]


BUSY = "A search is running and writing your files"      # jf/backup.py's busy text: older versions logged it in the header


def _busy_backup(e):
    return e["where"].startswith("automatic backup") and (BUSY in e["where"] or e["text"].startswith(BUSY))


def needs_you(state):
    from jf.tracker import contacts
    """The rows, in the order of the audit's table; [] when everything is working."""
    s = state or {}
    now = s.get("now") or datetime.now()
    rows = []
    last = s.get("last_search") or {}
    last_when = last.get("when")

    for f in s.get("failing") or []:
        hours = _hours(f.get("since"), last_when)
        if int(f.get("runs") or 0) >= FAIL_RUNS and hours is not None and hours > FAIL_HOURS and not SLOW_DOWN.search(str(f.get("problem", ""))) \
                and not IMPORT_FILE.search(str(f.get("problem", ""))):
            what = str(f.get("what", ""))
            site = what.split(SEP, 1)[1] if SEP in what else what
            name = re.sub(r"\s*\([a-z]+\)$", "", site) or site      # 'gigs (greenhouse)': the system the page runs on is not a name the person knows
            rows.append(_row("source_failing", _source_key(f.get("problem")), {"name": name, "since": f.get("since") or ""}, f.get("since"), what))

    if last_when and last.get("search_down"):
        rows.append(_row("search_down", "hc.search_down", since=last_when))

    seen = set()
    for r in s.get("imports") or []:
        if isinstance(r, dict) and r.get("outcome") == "not imported" and not str(r.get("file", "")).startswith("mailbox") \
                and r.get("file") not in seen and not contacts.is_export_name(r.get("file")):     # contacts reads that file (step 8 review)
            seen.add(r.get("file"))
            rows.append(_row("import_unreadable", "hc.import_unreadable", {"file": r.get("file", "")}, rid=r.get("file", "")))

    judged = [g for g in (s.get("misread") or []) if g.get("judged")]
    if judged:
        rows.append(_row("alerts_misread", "hc.alerts_misread_one" if len(judged) == 1 else "hc.alerts_misread", {"n": len(judged)}))

    if last_when:
        age = (now - _dt(last_when)).total_seconds() / 86400 if _dt(last_when) else None
        if age is not None and age > (NO_SEARCH_DAYS_TIMED if s.get("timed_on") else NO_SEARCH_DAYS):
            rows.append(_row("no_search", "hc.no_search", {"since": last_when}, last_when))

    b = s.get("backup")
    if b is not None:
        made = _dt(b.get("made"))
        bell = not b.get("failed") or repeated(b.get("fails"), b.get("failing_since"), now)     # E9: one failed try is on Health, not in the bell
        if not made:
            rows.append(_row("backup_late", "hc.backup_failed" if b.get("failed") else "hc.backup_none", bell=bell))
        elif (now - made).days >= BACKUP_DAYS or b.get("failed"):
            rows.append(_row("backup_late", "hc.backup_failed" if b.get("failed") else "hc.backup_late", {"since": b.get("made")}, b.get("made"), bell=bell))

    for f in s.get("files") or []:
        if not f.get("ok", True):
            rows.append(_row("file_unreadable", "hc.file_unreadable" if f.get("copy_from") else "hc.file_unreadable_plain",
                             {"name": f.get("name", ""), "copy_from": f.get("copy_from") or ""}, rid=f.get("name", "")))

    free = s.get("disk_free_gb")
    if free is not None and free < DISK_GB:
        rows.append(_row("disk_full", "hc.disk_full", {"gb": f"{free:.1f}"}))

    ai = s.get("ai") or {}
    if ai.get("on") and ai.get("answered") is False:
        rows.append(_row("ai_silent", "hc.ai_silent"))

    m = s.get("mail") or {}
    if m.get("connected") and m.get("ok") is False:
        rows.append(_row("mail_silent", "hc.mail_silent", {"since": m.get("since") or ""}, m.get("since"), bell=repeated(m.get("fails"), m.get("since"), now)))

    for p in s.get("paid_nothing") or []:
        if int(p.get("jobs") or 0) >= PAID_LEAST_JOBS and not int(p.get("matches") or 0):
            rows.append(_row("paid_nothing", "hc.paid_nothing_day" if int(p.get("days") or 14) == 1 else "hc.paid_nothing", {"name": p.get("name", ""), "n": int(p["jobs"]), "days": int(p.get("days") or 14)},
                             rid=p.get("name", "")))

    if s.get("paid_blocked"):
        rows.append(_row("paid_blocked", "hc.paid_blocked", {"reason": s["paid_blocked"]}))

    n = int(s.get("faults_7d") or 0)
    if n:
        rows.append(_row("internal_fault", "hc.internal_fault_one" if n == 1 else "hc.internal_fault", {"n": n}, counted=False))
    return rows


def count(rows):
    """The number the page heading and the bell show: the rows that are counted (never the internal-fault row)."""
    return sum(1 for r in rows if r.get("counted"))


# the person's data files Health checks, with the catalogue key of the name the person knows (never our file name)
DATA_FILES = (("config.json", "hc.file.config"), ("searches.json", "hc.file.searches"), ("employers.json", "hc.file.employers"),
              ("history.json", "hc.file.history"), ("marks.json", "hc.file.marks"), ("learned.json", "hc.file.learned"))


def gather(cfg=None, base=None, backup_state=None, timed_on=None, now=None):
    """The state needs_you reads, from this profile's files only (no network: the local re-check on opening Health).
    Not gathered here yet (step 7 wires them from the dashboard's own status): ai, mail, paid_nothing, paid_blocked.
    backup_state: jf/web/api/settings.py _backup_state ({"hours", "made"}); timed_on: the person's timed searches are on.
    Nothing of the person's is written (a part that cannot be read is noted as a warning in errors.log, never counted) and
    nothing is guessed. An import file no longer in the import folder is not listed (it was removed after the search)."""
    import json
    import shutil
    from jf.core import errlog, failures, paths
    from jf.profile.state import load_state
    base = base or paths.profile_dir()
    s = {"now": now or datetime.now()}
    try:
        runs = [r for r in load_state("search_log", {"runs": []}).get("runs", []) if isinstance(r, dict)]
        s["failing"] = failures.streaks(runs)
        from jf import advert_store
        try:
            last = advert_store.last_results_or_none()       # the last search through the store (test_advert_store_readers), not the file read here
        except ValueError:                                   # a damaged file reads as no last search, as load_json(..., None) did
            last = None
        last = last if isinstance(last, dict) else {}
        real = [r for r in runs if not r.get("trial")]           # a trial search (--no-history) is not one of the person's searches: Health's last-search line skips it too
        if real:
            s["last_search"] = {"when": real[-1].get("when"), "search_down": failures.search_down([tuple(x) for x in last.get("statuses") or []])}
        stats = last.get("stats") if isinstance(last.get("stats"), dict) else {}
        li = (cfg or {}).get("linkedin") or {}
        folders = [paths.P(n) for n in dict.fromkeys([li.get("import_folder", "linkedin_import"), li.get("alerts_folder", "linkedin_alerts")])]
        # a file that could not be imported counts only while it is still in the import folder (the row clears when it is removed)
        s["imports"] = [r for r in (stats.get("imports") or []) if not isinstance(r, dict) or r.get("outcome") != "not imported"
                        or str(r.get("file", "")).startswith("mailbox") or any((f / str(r.get("file", ""))).is_file() for f in folders)]
        from jf import linkedin
        from jf.profile.geo import Geo
        s["misread"] = linkedin.misread_alert_rows(s["imports"], last.get("jobs"), Geo(cfg or {}))
    except Exception as e:      # noqa: BLE001 - one part that cannot be read must not hide the others
        errlog.warn("health_conditions.gather: the last search", e, "Health shows the other checks.")
    if timed_on is not None:
        s["timed_on"] = bool(timed_on)
    if backup_state:
        try:
            b = backup_state() or {}
            s["backup"] = {"made": b.get("made"), "failed": bool(b.get("failed")), "fails": b.get("fails") or 0, "failing_since": b.get("failing_since")}
        except Exception as e:  # noqa: BLE001
            errlog.warn("health_conditions.gather: backups", e, "Health shows the other checks.")
    try:                        # the last mail reading (jf/mail_track.py record_read); before, nothing filled "mail", so mail_silent could never show
        c = cfg or {}
        prov = str(((c.get("mail") or {}).get("provider")) or "").lower()
        on = (c.get("mail_tracking") or {}).get("enabled", True) is not False and (
            prov not in ("", "none") or bool(((c.get("linkedin") or {}).get("mailbox") or {}).get("enabled")))
        lr = load_state("mail_events", {}).get("last_read")
        if on and isinstance(lr, dict) and lr.get("at"):
            s["mail"] = {"connected": True, "ok": bool(lr.get("ok")), "since": lr.get("failing_since") or lr.get("at"), "fails": lr.get("fails") or (0 if lr.get("ok") else 1)}
    except Exception as e:  # noqa: BLE001
        errlog.warn("health_conditions.gather: mail", e, "Health shows the other checks.")
    s["files"] = []
    for name, key in DATA_FILES:
        p = base / name
        if p.exists():
            try:
                json.loads(p.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                s["files"].append({"name": key, "ok": False, "copy_from": None})
    try:
        s["disk_free_gb"] = shutil.disk_usage(base).free / 1e9
    except OSError:
        pass
    try:
        s["faults_7d"] = len(internal_faults(now=s["now"]))
    except Exception as e:      # noqa: BLE001
        errlog.warn("health_conditions.gather: the error log", e, "Health shows the other checks.")
    return s
