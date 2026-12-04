"""One-off, repeatable import of applied jobs from marks.json into the tracker (DATA-MODELS section 3, Migration; P6.1).

BUILT: nothing to borrow, the marks format is Job Finder's own. This module only READS marks.json (a plain read of the
file; it never calls marks.load(), which may set a damaged file aside, and never writes it). Rules:
  * one application per mark with applied: true, keyed by the job key; running it again adds nothing twice;
  * state from the old stage label (model.LEGACY); an unknown label becomes applied with legacy_label set;
  * the mark's follow_up becomes a follow-up when it is a date, else its text is added to the note;
  * a mark changed after the application's last history entry, with a different stage, adds a history entry by "page";
  * the mark is the one source of truth for whether and when you applied: undo sets the application aside, a corrected day is copied (AZ-6.F18, F19).
Screens: none yet. The Follow up page needs `import_from_file` at start-up and after a marks sync, then `load_applications`."""
import json
from datetime import datetime
from pathlib import Path

from jf.core import paths
from . import model


def read_marks(path=None):
    """The marks in a marks.json (a path to read; default the profile's). Read-only; {} when missing or unreadable."""
    p = Path(path) if path else paths.P("marks.json")
    try:
        d = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    m = d.get("marks") if isinstance(d, dict) else None
    return m if isinstance(m, dict) else {}


def _cv_sent(mark):
    """The CV the mark says went out. AZ-6.F20: never inferred. A confirmed answer (jf/tracker/sent.py: a dict with confirmed true) is copied as it is;
    an older guessed name (a plain string, written by "I applied" before 1 Dec 2026) keeps its name with confirmed false, so it reads "(not confirmed)"
    and never counts as sent; a tailored file made for the job is not a CV sent."""
    cv = mark.get("cv_sent")
    if isinstance(cv, dict):
        return {k: v for k, v in cv.items()}
    if isinstance(cv, str) and cv.strip():
        return {"file": None, "label": cv.strip(), "tailored": False, "angle": None, "confirmed": False}
    return None


def _sync_cv(app, mark):
    """A confirmed answer given after the application was imported reaches it; what Statistics added (angle, statements) stays."""
    cv = mark.get("cv_sent")
    if not (isinstance(cv, dict) and cv.get("confirmed") is True):
        return False
    have = app.get("cv_sent") if isinstance(app.get("cv_sent"), dict) else {}
    merged = {**have, **cv}
    if merged == have:
        return False
    app["cv_sent"] = merged
    return True


def _create(key, mark):
    app = model.empty_application(key)
    start = model.parse_dt(mark.get("applied_at"))
    state, rnd, legacy = model.normalise_stage(mark.get("stage"))
    app["legacy_label"] = legacy
    app["applied_at"] = model.iso(start) if start else None
    if start:
        app["applied_at_from_mark"] = start.date().isoformat()        # AZ-6.F19: the day last taken from the mark
    app["cv_sent"] = _cv_sent(mark)
    note = str(mark.get("note") or "").strip()
    fu = str(mark.get("follow_up") or "").strip()
    if fu:
        if model.parse_date(fu):
            app["follow_ups"].append({"id": model.new_id("fu"), "due": fu, "what": "", "done_at": None, "step": 1})
        else:
            note = f"{note}\nFollow up: {fu}".strip()
    app["note"] = note
    app["follow_up_from_mark"] = fu if model.parse_date(fu) else ""          # AZ-6.F35: what the table said when the application was made
    app["followed_up_from_mark"] = mark.get("followed_up") if model.parse_date(mark.get("followed_up")) else ""
    when = start or model.parse_dt(mark.get("t")) or model.parse_dt("1970-01-01")
    initial = {"at": model.iso(when), "state": "applied", "by": "import"}
    if start is None:
        initial["date_inferred"] = True
    app["history"].append(initial)
    if state != "applied":
        # the stage was set later than the day of applying: the change is dated when the mark last changed (never before it)
        later = model.parse_dt(mark.get("t"))
        at = later if later and later >= when else when
        e = {"at": model.iso(at), "state": state, "by": "import", "date_inferred": True}      # the day the mark last changed, not the day it happened: Statistics shows such a reply as 'date not known'
        if rnd:
            e["round"] = rnd
        app["history"].append(e)
        app["state"], app["round"] = state, rnd
    return app


def _follow(app, mark):
    """A mark that changed after the application's last entry with a different stage adds one history entry by 'page'."""
    t = model.parse_dt(mark.get("t"))
    h = app.get("history") or []
    if not t or not h:
        return False
    if t <= model.parse_dt(h[-1]["at"]):
        return False
    state, rnd, _ = model.normalise_stage(mark.get("stage"))
    if state == app.get("state") and rnd == app.get("round"):
        return False
    e = {"at": model.iso(t), "state": state, "by": "page"}
    if rnd:
        e["round"] = rnd
    h.append(e)
    app["state"], app["round"] = state, rnd
    return True


def _sync_date(app, mark):
    """AZ-6.F19: the day on the card is the application day. The mark is the one source of truth (the Follow up date route writes the mark too), so a
    day changed on the card reaches the tracker and the report. Only a CHANGE of the card's day is copied: app["applied_at_from_mark"] holds the
    day last taken from the mark. An application made before this field existed whose day was corrected in Follow up (it differs from the day the
    import first wrote) keeps that correction. The import's own first history entry moves with the day, never past a later entry."""
    start = model.parse_dt(mark.get("applied_at"))
    if start is None:
        return False
    day, last = start.date().isoformat(), app.get("applied_at_from_mark")
    if last == day:
        return False
    h = app.get("history") or []
    first = h[0] if h and h[0].get("by") == "import" and h[0].get("state") == "applied" else None
    if last is None and first is not None and not first.get("date_inferred"):
        imported = model.parse_dt(first.get("at"))
        if imported is not None and model.application_day(app) not in (None, imported.date()):
            app["applied_at_from_mark"] = day          # corrected in Follow up before this version: the person's correction stays
            return True
    app["applied_at_from_mark"] = day
    if model.application_day(app) != start.date():
        app["applied_at"] = model.iso(start)
        if first is not None:
            nxt = model.parse_dt(h[1]["at"]) if len(h) > 1 else None
            if nxt is None or start <= nxt:
                first["at"] = model.iso(start)
                first.pop("date_inferred", None)
    return True


def _open_follow_up(app):
    fus = sorted((f for f in app.get("follow_ups") or [] if not f.get("done_at")), key=lambda f: f.get("due") or "")
    return fus[0] if fus else None


def _unbaselined_board(app, want, done_day):
    """Re-review D1-D3 (1 Dec): an application from before follow_up_from_mark existed that has an open follow-up on the Board. Before this version a
    Board change (Done, Dismiss, Add) reached only the tracker, so the Board is the newer side unless the table holds a date the Board has never had.
    The import-made follow-up cannot be told from one the person added (ids are random), so nothing on the Board is removed or moved here.
      * the table has no date: the Board's is the date (D1: you applied, then set the reminder in Follow up);
      * the table's date is one the Board has (open, or the day a step was done): the Board's;
      * a date the Board has never had (a table edit, or the original date after a Dismiss, D2/D3): kept as well, as one more open follow-up, so
        no date is lost; the person can Dismiss the one they do not want.
    The mark is brought in line with the Board by import_from_file (mirror_follow_up, under the profile lock). -> True when this applies."""
    fus = [f for f in app.get("follow_ups") or [] if isinstance(f, dict)]
    if "follow_up_from_mark" in app or not fus:                      # re-review D4: follow-ups that are all done (Done with no next one) are the Board's too
        return False
    known = {f.get("due") for f in fus} | {f.get("done_at") for f in fus if f.get("done_at")}
    if want and want not in known:
        from . import tasks
        tasks.add_follow_up(app, want, "", min(3, 1 + sum(1 for f in fus if f.get("done_at"))))
    app["follow_up_from_mark"], app["followed_up_from_mark"] = want, done_day
    if (_open_follow_up(app) or {}).get("due") != want:
        app["follow_up_mirror_owed"] = True
    return True


def _sync_follow_up(app, mark):
    """AZ-6.F35: the next follow-up date on the Apply table (mark["follow_up"]) and the Board (app["follow_ups"]) are one date. The mark is the one
    source of truth for it (the Board's follow-up routes write it back: mirror_follow_up). A change made on the table since the last import is
    copied: a new date moves the open follow-up (or opens one); "Followed up" (mark["followed_up"] changed) closes the open one as done that day and
    opens the next; no date closes it (done when followed up, else dismissed). app["follow_up_from_mark"] holds the date last taken from the mark;
    an application from before this field starts from the open follow-up the import made."""
    want = mark.get("follow_up") if model.parse_date(mark.get("follow_up")) else ""
    done_day = mark.get("followed_up") if model.parse_date(mark.get("followed_up")) else ""
    open_fu = _open_follow_up(app)
    if _unbaselined_board(app, want, done_day):
        return True
    last = app.get("follow_up_from_mark")
    if last is None:
        last = open_fu["due"] if open_fu else ""
    last_done = app.get("followed_up_from_mark") or ""
    if want == last and done_day == last_done:
        if "follow_up_from_mark" not in app:
            app["follow_up_from_mark"], app["followed_up_from_mark"] = want, done_day
            return True
        return False
    newly_done = bool(done_day) and done_day != last_done
    if open_fu is not None and (newly_done or not want):
        if newly_done:
            open_fu["done_at"] = done_day
        else:
            app["follow_ups"] = [f for f in app["follow_ups"] if f is not open_fu]
        open_fu = None
    if want:
        if open_fu is not None:
            open_fu["due"] = want
        else:
            from . import tasks
            step = min(3, 1 + sum(1 for f in app.get("follow_ups") or [] if f.get("done_at")))
            tasks.add_follow_up(app, want, "", step)
    app["follow_up_from_mark"], app["followed_up_from_mark"] = want, done_day
    return True


def mirror_follow_up(app, mark, today=None):
    """After a Board change (Done, Undo, Dismiss, Add): the mark's next follow-up date becomes the earliest open one, and the change is remembered
    so the next import does not take it for a table edit. -> True when the mark changed."""
    open_fu = _open_follow_up(app)
    want = open_fu["due"] if open_fu else ""
    done_days = sorted(f["done_at"] for f in app.get("follow_ups") or [] if f.get("done_at"))
    done_day = done_days[-1] if done_days else (mark.get("followed_up") or "")
    changed = (mark.get("follow_up") or "") != want or (done_day and (mark.get("followed_up") or "") != done_day)
    mark["follow_up"] = want
    if done_day:
        mark["followed_up"] = done_day
    app["follow_up_from_mark"], app["followed_up_from_mark"] = want, mark.get("followed_up") or ""
    return bool(changed)


def import_marks(marks, apps):
    """Fold `marks` into `apps` ({"applications": {...}}, changed in place). -> (created, updated) counts.
    The mark is the one source of truth for whether and when you applied (AZ-6.F18, F19):
      * applied: an application is made once (never twice); a corrected applied day is copied; one set aside by an undo comes back as it was;
      * not applied (you pressed Undo or un-applied the card): its application is moved to apps["undone"], out of Follow up, reports, reminders
        and Statistics, with everything you added in Follow up kept, and the day it was set aside. A job with no mark at all is left alone
        (a missing or unreadable marks file never removes anything)."""
    have = apps.setdefault("applications", {})
    created = updated = 0
    for key, mark in (marks or {}).items():
        if not isinstance(mark, dict):
            continue
        if not mark.get("applied"):
            if key in have:
                gone = have.pop(key)
                gone["undone_at"] = model.iso(model.parse_dt(mark.get("t")) or datetime.now())
                apps.setdefault("undone", {})[key] = gone
                updated += 1
            continue
        back = (apps.get("undone") or {}).pop(key, None) if key not in have else None
        if back is not None:
            back.pop("undone_at", None)
            have[key] = back
            updated += 1
        if key not in have:
            have[key] = _create(key, mark)
            created += 1
            continue
        if _follow(have[key], mark) | _sync_date(have[key], mark) | _sync_cv(have[key], mark) | _sync_follow_up(have[key], mark):
            updated += 1
    if "undone" in apps and not apps["undone"]:
        apps.pop("undone")
    return created, updated


def import_from_file(marks_path=None, folder=None):
    """Read marks.json and fold it into the tracker file; write only when something changed. -> (created, updated)."""
    from . import store
    apps = store.load_applications(folder)
    created, updated = import_marks(read_marks(marks_path), apps)
    if created or updated:
        store.save_applications(apps, folder)
    owed = [a for a in (apps.get("applications") or {}).values() if isinstance(a, dict) and a.get("follow_up_mirror_owed")]
    if owed:
        _mirror_owed(owed, apps, marks_path, folder)
    return created, updated


def _mirror_owed(owed, apps, marks_path, folder):
    """Re-review D: bring the mark's follow-up date in line with the Board for applications the upgrade found changed on the Board. Only on the
    profile's own marks.json, under the profile write lock (re-entrant), with the marks store's atomic write and backup; the tracker is written after
    the marks, so a failure leaves the flag for the next import."""
    from jf.core.write_lock import profile_write_lock
    from . import marks as marks_store, store
    read_from = Path(marks_path) if marks_path else Path(paths.P("marks.json"))
    if read_from != Path(marks_store.marks_file()):
        return                                       # marks read from elsewhere (a copy, a test file) are never written
    with profile_write_lock():
        all_marks = marks_store.load()
        changed = False
        for a in owed:
            mark = all_marks.get(a.get("job_key"))
            if isinstance(mark, dict) and mark.get("applied"):
                if mirror_follow_up(a, mark):
                    mark["t"] = int(datetime.now().timestamp() * 1000)
                    changed = True
            a.pop("follow_up_mirror_owed", None)
        if changed:
            marks_store.save(all_marks)
        store.save_applications(apps, folder)
