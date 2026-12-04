"""The tracker routes for the Follow up board and Prepare (BM.1, S68), added to jf.setup_api.ROUTES under tracker/*.
Each is fn(body, svc) -> dict over jf/tracker (the one engine); a refusal is {ok: False, code, message, button}; nothing here raises to the page.
They read and write the profile in use (tracker/applications.json, tracker/contacts.json) through jf.tracker.store, one saved write per call.
Body fields: job_key names the application; ids (iv_..., fu_..., ct_...) are the ones the engine made. `now` / `today` may be given (tests); else the clock.

  tracker/board                       applications by state, each with its next follow-up and next interview
  tracker/import                      fold the old marks into the tracker (once; applied marks only)
  tracker/move {job_key,state,round}  change the stage (history entry by the user)          tracker/move_undo {job_key}
  tracker/follow_list                 follow-ups due today and the applications that went quiet
  tracker/follow_add {job_key,due,what,step}  | follow_done {job_key,id,next_due} | follow_undo {job_key,id} | follow_dismiss {job_key,id}
  tracker/interviews {within_days}    coming up, and the ones waiting for a debrief
  tracker/interview_set {job_key,at,kind,round,with} | interview_move {job_key,id,at} | interview_cancel | interview_done {job_key,id}
  tracker/people {job_key}            people on the application, or all (and the unused ones)
  tracker/person_add {name,role,kind,...} | person_attach {job_key,id,interview_id} | person_detach {job_key,id}
  tracker/prepare {job_key,interview_id,requirements}   the card | prepare_text (the sheet to copy) | prepare_story {..,requirement,text}
  tracker/prepare_ask {..,question} | prepare_unask {..,question} | prepare_debrief {..,text} | prepare_felt {..,word}  (pressing it again clears)
  tracker/stage_words {stages} | speed | weekly | outcome_set {job_key,outcome} | outcome_funnel | outcome_results"""
from datetime import date, datetime
from copy import deepcopy
import time

from jf import i18n
from jf.core import paths, load_json
from ..tracker import importer, interviews, lifecycle, marks as marks_store, model, outcomes, people, prepare, store, tasks
from . import routes as _r
from jf.core import errlog

FELT = model.FELT
FELT_TEXT = {"well": "Went well", "mixed": "Mixed", "not_well": "Not well", "unsure": "Not sure"}
for _c, _b in (("not_found", "Close"), ("invalid", "Close"), ("unreadable", "Try again"), ("text_empty", "Write it"), ("text_long", "Shorten it"),
               ("date_past", "Pick a date"), ("date_bad", "Pick a date"), ("app_needed", "Choose one"), ("name_empty", "Write the name"),
               ("note_long", "Shorten it"), ("linked", "Close"), ("no_interview", "Close")):
    _r.BUTTONS.setdefault(_c, _b)


def _folder():
    return paths.P("tracker")


def _now(b):
    return model.parse_dt(b["now"]) if b.get("now") else datetime.now().replace(microsecond=0)


def _today(b):
    return str(b.get("today") or date.today().isoformat())


def _run(b, fn, need=(), save=True, contacts=False):
    """Run one tracker read/change/write under the same profile lock as mail confirmation and import.

    ValueError/KeyError become refusals; the file is not written on a refusal. The lock covers
    the load as well as both possible saves, so another tracker request cannot replace a newer
    application or contacts snapshot with one read before it.
    """
    miss = [n for n in need if b.get(n) in (None, "")]
    if miss:
        return _r.refuse("bad_request", "Something was missing from that request. Nothing was changed.")
    from jf.core.write_lock import profile_write_lock
    try:
        with profile_write_lock():
            apps = store.load_applications(_folder())
            ctx = {"contacts": store.load_contacts(_folder()), "now": _now(b), "today": _today(b)}
            app = apps["applications"].get(b["job_key"]) if b.get("job_key") else None
            if b.get("job_key") and app is None:
                return _r.refuse("not_found", "That application is not in your follow up list.")
            out = fn(app, apps, ctx)
            if save:
                store.save_applications(apps, _folder())
                if contacts:
                    store.save_contacts(ctx["contacts"], _folder())
    except KeyError:
        return _r.refuse("not_found", "That item is not there any more. Nothing was changed.")
    except model.Refused as e:
        return _r.refuse(e.code, str(e))
    except (ValueError, StopIteration) as e:
        return _r.refuse("invalid", str(e) or "That could not be done. Nothing was changed.")
    except OSError:
        return _r.refuse("unreadable", "Your follow up file could not be read or written, so nothing was changed.")
    return dict(out, ok=True) if isinstance(out, dict) else {"ok": True, "result": out}


def _app(app):
    return {"application": app}


# ---- board, import, stage ----
def _blang(b, svc):
    """The language of the answer: the page's own `lang` when it sends one, else the profile's (sv14e: a Swedish profile never gets English labels from a route asked without one)."""
    from jf import i18n
    if b.get("lang"):
        return b.get("lang")
    try:
        return i18n.language(svc.control()._cfg())
    except Exception:  # deliberate: no profile yet, so the reference language   # noqa: BLE001
        return i18n.REFERENCE


def board(b, svc):
    """Applications by state, each card with its next follow-up, next interview, how many open tasks and people it has and, when the page gives the
    advert's `requirements` {job_key: [{text, must}]}, how ready the next interview is ({have, total, first_missing}; None when not read or no interview)."""
    lang = _blang(b, svc)

    def go(_, apps, ctx):
        cols = {s: [] for s in model.STATES}
        open_tasks = {}
        for t in tasks.open_tasks(apps):
            open_tasks[t.get("job_key")] = open_tasks.get(t.get("job_key"), 0) + 1
        reqs = b.get("requirements") if isinstance(b.get("requirements"), dict) else {}
        for key, a in sorted(apps["applications"].items()):
            nxt = [i for i in a.get("interviews") or [] if i.get("status") in ("booked", "moved")]
            fus = sorted((f for f in a.get("follow_ups") or [] if not f.get("done_at")), key=lambda f: f["due"])
            coming = [i for i in nxt if str(i.get("at") or "")[:10] >= date.today().isoformat()]
            soon = min(coming, key=lambda i: i["at"]) if coming else (max(nxt, key=lambda i: i["at"]) if nxt else None)     # R62-18: the round still to come, not an earlier one that is over
            ready = None
            if soon and reqs.get(key):
                ready = prepare.card(a, soon["id"], reqs[key])["ready"]
                ready = ready if ready["total"] else None
            who = set(a.get("contacts") or [])
            for i in a.get("interviews") or []:
                who |= set(i.get("with") or [])
            cols.setdefault(a.get("state", "applied"), []).append(
                {"job_key": key, "state": a.get("state"), "label": _stage_word(a.get("state"), a.get("round"), lang) if a.get("state") in model.LABELS else model.state_label(a), "round": a.get("round"), "applied_at": a.get("applied_at"),
                 "next_follow_up": fus[0] if fus else None, "next_interview": soon, "outcome": a.get("outcome"),
                 "tasks": open_tasks.get(key, 0), "people": len(who), "ready": ready})
        return {"columns": [{"state": s, "label": _stage_word(s, "", lang), "items": cols[s]} for s in model.STATES], "total": len(apps["applications"])}
    return _run(b, go, save=False)


def detail_route(b, svc):
    """tracker/detail {job_key}: the stage history, every interview with its date, and the whole note (walk R38-4). Reads only."""
    from ..tracker import detail
    return _run(b, lambda a, apps, c: detail.build(a, c["today"]), need=("job_key",), save=False)


def application_date(b, svc):
    """Correct one tracker date if the reported day is still current."""
    day = model.parse_date(b.get("date"))
    if day is None:
        return _r.refuse("date_bad", "Choose a valid application date.")
    expected = b.get("expected")
    if "expected" not in b or (expected is not None and model.parse_date(expected) is None):
        return _r.refuse("bad_request", "The date could not be checked. Open the application again.")

    def go(app, apps, ctx):
        current = model.application_day(app)
        if (current.isoformat() if current else None) != expected:
            raise model.Refused("date_conflict", "The application date changed. Review the report again.")
        app["applied_at"] = day.isoformat()
        # AZ-6.F19: the mark is the one source of truth for the day you applied (the import copies it to the tracker), so the correction is written there too
        all_marks = marks_store.load()
        mark = all_marks.get(b["job_key"])
        if isinstance(mark, dict) and mark.get("applied"):
            mark["applied_at"] = day.isoformat()
            mark["t"] = int(time.time() * 1000)
            marks_store.save(all_marks)
        return {"date": app["applied_at"]}

    return _run(b, go, need=("job_key",))


def cv_sent(b, svc):
    """tracker/cv_sent {job_key, file | unknown}: AZ-6.F20, which CV you sent, said by you; kept on the mark with a copy and its SHA-256 (jf/tracker/sent.py)."""
    from ..tracker import sent
    key = b.get("job_key")
    if not isinstance(key, str) or not key or not (isinstance(b.get("file"), str) or b.get("unknown") is True):
        return _r.refuse("bad_request", "Something was missing from that request. Nothing was changed.")
    cv_list = []
    if b.get("unknown") is not True:
        from jf.cv import manager as cvs            # this layer may read the CV list; the tracker module is handed it
        try:
            cv_list = cvs.index(load_json(paths.P("config.json"), {}))
        except Exception as e:                     # noqa: BLE001 - no CV list: the tailored file is still offered
            errlog.warn("tracker_routes.cv_sent", e, "The CV list could not be read; only the file made for this job is offered.")
    try:
        out = sent.confirm(key, file=b.get("file"), unknown=b.get("unknown") is True, cv_list=cv_list, folder=_folder())
    except OSError:
        return _r.refuse("unreadable", "Your follow up files could not be written, so nothing was changed.")
    return out if out.get("ok") else _r.refuse(out["code"], out["error"])


def application_note(b, svc):
    """tracker/application_note {job_key, text}: the note on one application (S14 E10), at most 4,000 characters; empty clears it."""
    def go(a, apps, c):
        text = str(b.get("text") or "")
        if len(text) > 4000:
            raise model.Refused("note_long", "A note holds 4,000 characters.")
        a["note"] = text
        return _app(a)
    return _run(b, go, need=("job_key",))


def import_marks(b, svc):
    try:
        from jf.core.write_lock import profile_write_lock
        with profile_write_lock():
            created, updated = importer.import_from_file(folder=_folder())
    except OSError:
        return _r.refuse("unreadable", "Your follow up file could not be read or written, so nothing was changed.")
    return {"ok": True, "created": created, "updated": updated}


def _mail_event_binding(all_marks, event_id):
    for mark_key, value in (all_marks or {}).items():
        journals = value.get("_mail_confirmations") if isinstance(value, dict) else None
        journal = journals.get(event_id) if isinstance(journals, dict) else None
        if isinstance(journal, dict):
            return str(journal.get("job_key") or mark_key), journal
    return None, None


def _field_equal(left, right, field):
    return (field in left) == (field in right) and left.get(field) == right.get(field)


def _mail_confirmation_pending(mark, key):
    return {"ok": False, "code": "confirmation_pending",
            "message": i18n.t("srv.mail_confirm_pending", i18n.REFERENCE),
            "button": "Try again", "partial": True, "mark": mark, "job_key": key}


def _adopt_true_day(mark, app):
    """Re-review H (1 Dec): an application that was un-applied and comes back through a reply e-mail has its own true day in the tracker, but the card's
    mark has none (a reply's day is never the day you applied), so the two places disagreed. When the mark has no day and the tracker holds one that is
    not an inferred day, the mark takes it. Nothing is ever replaced: a day on the mark, or an inferred one, is left alone. -> True when changed."""
    if mark.get("applied_at") or not isinstance(app, dict):
        return False
    h = app.get("history") or []
    first = h[0] if h and isinstance(h[0], dict) else {}
    if first.get("date_inferred"):
        return False
    day = model.application_day(app)
    if day is None:
        return False
    mark["applied_at"] = day.isoformat()
    return True


def mail_confirm(b, svc):
    """Commit one confirmed mail mark and its tracker row under the shared write lock.

    A per-event journal in the mark makes retry and scoped Undo safe across tabs. The
    tracker snapshot lets Undo reverse only fields this import still owns.
    """
    event_id, key, mark = b.get("event_id"), b.get("job_key"), b.get("mark")
    before_mark = b.get("before_mark") if isinstance(b.get("before_mark"), dict) else {}
    if not isinstance(event_id, str) or not event_id or len(event_id) > 200 or not isinstance(key, str) or not key or not isinstance(mark, dict):
        return _r.refuse("bad_request", "That e-mail confirmation could not be read. Nothing was changed.")
    from jf.core.write_lock import profile_write_lock
    try:
        with profile_write_lock():
            all_marks = marks_store.load()
            bound_key, bound_journal = _mail_event_binding(all_marks, event_id)
            if bound_key:
                key = bound_key
            current = deepcopy(all_marks.get(key) or {})
            journals = current.get("_mail_confirmations") if isinstance(current.get("_mail_confirmations"), dict) else {}
            journal = journals.get(event_id)
            if journal and not journal.get("undone"):
                if "after_app" not in journal:
                    try:
                        importer.import_from_file(folder=_folder())
                        journal["after_app"] = deepcopy(store.load_applications(_folder()).get("applications", {}).get(key))
                        journal["application_created"] = journal.get("before_app") is None and journal["after_app"] is not None
                        journal["application_updated"] = journal.get("before_app") is not None and journal.get("before_app") != journal["after_app"]
                        if _adopt_true_day(current, journal["after_app"]):
                            journal["mark_after"] = _without_journals(current)          # so Undo takes the day off again with the rest
                        current["_mail_confirmations"] = journals
                        all_marks[key] = current
                        marks_store.save(all_marks)
                    except OSError:
                        return _mail_confirmation_pending(current, key)
                    return {"ok": True, "mark": current, "job_key": key, "duplicate": True, "recovered": True}
                return {"ok": True, "mark": current, "job_key": key, "duplicate": True}
            apps = store.load_applications(_folder()).get("applications", {})
            before_app = deepcopy(apps.get(key))
            confirmed = deepcopy(current)
            for field in set(before_mark) | set(mark):
                if field in ("t", "_mail_confirmations") or before_mark.get(field) == mark.get(field):
                    continue
                if field in mark:
                    confirmed[field] = deepcopy(mark[field])
                else:
                    confirmed.pop(field, None)
            confirmed["applied"] = True
            confirmed["t"] = int(time.time() * 1000)
            journal = {"source_event_id": event_id, "job_key": key, "application_created": before_app is None,
                       "application_updated": False, "before_mark": _without_journals(current), "before_app": before_app,
                       "mark_after": _without_journals(confirmed), "undone": False}      # never the earlier journals: each would be copied twice more by every later e-mail
            journals = deepcopy(journals)
            journals[event_id] = journal
            confirmed["_mail_confirmations"] = journals
            all_marks[key] = confirmed
            marks_store.save(all_marks)
            try:
                importer.import_from_file(folder=_folder())
                after = store.load_applications(_folder()).get("applications", {}).get(key)
                journal["after_app"] = deepcopy(after)
                journal["application_created"] = before_app is None and after is not None
                journal["application_updated"] = before_app is not None and before_app != after
                if _adopt_true_day(confirmed, after):
                    journal["mark_after"] = _without_journals(confirmed)                # so Undo takes the day off again with the rest
                confirmed["_mail_confirmations"][event_id] = journal
                all_marks[key] = confirmed
                marks_store.save(all_marks)
            except OSError:
                return _mail_confirmation_pending(confirmed, key)
            return {"ok": True, "mark": confirmed, "job_key": key, "duplicate": False}
    except OSError:
        return _r.refuse("unreadable", "Your follow up files could not be written, so nothing was changed.")


def _without_journals(mark):
    return {k: deepcopy(v) for k, v in mark.items() if k != "_mail_confirmations"}


def mail_undo(b, svc):
    """Undo one confirmed event without removing unrelated apps or later tracker edits."""
    event_id, key = b.get("event_id"), b.get("job_key")
    if not isinstance(event_id, str) or not event_id or not isinstance(key, str) or not key:
        return _r.refuse("bad_request", "That e-mail Undo could not be read. Nothing was changed.")
    from jf.core.write_lock import profile_write_lock
    try:
        with profile_write_lock():
            all_marks = marks_store.load()
            bound_key, _ = _mail_event_binding(all_marks, event_id)
            if bound_key:
                key = bound_key
            current_mark = deepcopy(all_marks.get(key) or {})
            journals = current_mark.get("_mail_confirmations") if isinstance(current_mark.get("_mail_confirmations"), dict) else {}
            journal = journals.get(event_id)
            if not journal or journal.get("undone"):
                return {"ok": True, "mark": current_mark, "duplicate": True}
            before_mark, after_mark = journal.get("before_mark") or {}, journal.get("mark_after") or {}
            apps_data = store.load_applications(_folder())
            apps = apps_data.setdefault("applications", {})
            before_app, after_app = journal.get("before_app"), journal.get("after_app")
            current_app, home = apps.get(key), apps
            undone = apps_data.get("undone") if isinstance(apps_data.get("undone"), dict) else {}
            if current_app is None and isinstance(undone.get(key), dict):
                # review of 1 Dec, LOW 7: after an un-apply the application is set aside in apps["undone"] (AZ-6.F18), not gone; the e-mail's Undo
                # works on it there. The day it was set aside is the importer's own field, not part of what the e-mail changed.
                current_app, home = undone[key], undone
            def bare(app):
                return {f: v for f, v in app.items() if f != "undone_at"} if isinstance(app, dict) and home is undone else app
            conflict = any(
                not _field_equal(before_mark, after_mark, field)
                and not _field_equal(current_mark, after_mark, field)
                and not _field_equal(current_mark, before_mark, field)
                for field in set(before_mark) | set(after_mark) if field not in ("t", "_mail_confirmations")
            )
            if before_app is None:
                conflict = conflict or (current_app is not None and bare(current_app) != after_app)
            elif current_app is None:
                conflict = True
            elif isinstance(current_app, dict) and isinstance(after_app, dict):
                conflict = conflict or any(
                    not _field_equal(before_app, after_app, field)
                    and not _field_equal(current_app, after_app, field)
                    and not _field_equal(current_app, before_app, field)
                    for field in set(before_app) | set(after_app)
                )
            if conflict:
                return _r.refuse("undo_conflict", "This application changed after the e-mail was confirmed. Review it before deciding whether to undo.")
            for field in set(before_mark) | set(after_mark):
                if field in ("t", "_mail_confirmations"):
                    continue
                if current_mark.get(field) == after_mark.get(field):
                    if field in before_mark:
                        current_mark[field] = deepcopy(before_mark[field])
                    else:
                        current_mark.pop(field, None)
            current_mark["t"] = int(time.time() * 1000)
            if before_app is None:
                if bare(current_app) == after_app:
                    home.pop(key, None)
                    if home is undone and not undone:
                        apps_data.pop("undone", None)
            elif isinstance(current_app, dict) and isinstance(after_app, dict):
                for field in set(before_app) | set(after_app):
                    if current_app.get(field) == after_app.get(field):
                        if field in before_app:
                            current_app[field] = deepcopy(before_app[field])
                        else:
                            current_app.pop(field, None)
            journal["undone"] = True
            current_mark["_mail_confirmations"] = journals
            if before_app != after_app and (current_app is not None or before_app is None):
                store.save_applications(apps_data, _folder())
            all_marks[key] = current_mark
            marks_store.save(all_marks)
            return {"ok": True, "mark": current_mark, "job_key": key, "duplicate": False}
    except OSError:
        return _r.refuse("unreadable", "Your follow up files could not be written, so nothing was changed.")


def move(b, svc):
    return _run(b, lambda a, apps, c: (lifecycle.change_state(a, b["state"], by="user", at=c["now"], round=b.get("round")),
                                       dict(_app(a), stopped=tasks.stopped_by(apps, a), mark_stage=model.legacy_label(a.get("state"), a.get("round"))))[1], need=("job_key", "state"))


def move_undo(b, svc):
    def go(a, apps, c):
        if lifecycle.undo_last(a) is None:
            raise ValueError("There is nothing to undo on this application.")
        return dict(_app(a), mark_stage=model.legacy_label(a.get("state"), a.get("round")))
    return _run(b, go, need=("job_key",))


# ---- follow-ups (tasks) ----
def follow_list(b, svc):
    def go(_, apps, c):
        row = lambda a, f: {"job_key": a["job_key"], "follow_up": f}
        return {"due": [row(a, f) for a, f in tasks.due(apps, c["today"])], "quiet": [a["job_key"] for a in tasks.quiet(apps, c["today"])],
                "tasks_due": [{"job_key": a["job_key"] if a else None, "task": t} for a, t in tasks.due_tasks(apps, c["today"])]}
    return _run(b, go, save=False)


def _follow_route(b, fn, need):
    """AZ-6.F35: a Board follow-up change is written to the mark too (the Apply table, the notification and the tab number read the mark), in the
    same profile lock, so the two never drift and the next import does not undo it."""
    def go(a, apps, c):
        out = fn(a, apps, c)
        all_marks = marks_store.load()
        mark = all_marks.get(b["job_key"])
        if isinstance(mark, dict) and mark.get("applied") and importer.mirror_follow_up(a, mark):
            mark["t"] = int(time.time() * 1000)
            marks_store.save(all_marks)
        return out
    return _run(b, go, need=need)


def follow_add(b, svc):
    return _follow_route(b, lambda a, apps, c: {"follow_up": tasks.add_follow_up(a, b["due"], b.get("what", ""), int(b.get("step") or 1))}, ("job_key", "due"))


def follow_done(b, svc):
    nd = False if b.get("next_due") is False else (b.get("next_due") or None)
    return _follow_route(b, lambda a, apps, c: {"next": tasks.done(a, b["id"], c["today"], next_due=nd)}, ("job_key", "id"))


def follow_undo(b, svc):
    return _follow_route(b, lambda a, apps, c: (tasks.undo_done(a, b["id"]), {})[1], ("job_key", "id"))


def follow_dismiss(b, svc):
    return _follow_route(b, lambda a, apps, c: (tasks.dismiss(a, b["id"]), {})[1], ("job_key", "id"))


# ---- interviews ----
def interviews_list(b, svc):
    def go(_, apps, c):
        pair = lambda p: [{"job_key": a["job_key"], "interview": i} for a, i in p]
        return {"coming_up": pair(interviews.coming_up(apps, c["now"], b.get("within_days"))), "to_debrief": pair(interviews.to_debrief(apps, c["now"]))}
    return _run(b, go, save=False)


def interview_set(b, svc):
    def go(a, apps, c):
        iv = interviews.set_interview(a, at=model.parse_dt(b["at"]), kind=b.get("kind") or "video", round=b.get("round"), with_=b.get("with") or (), now=c["now"])
        return {"interview": iv, "mark_stage": model.legacy_label(a.get("state"), a.get("round")), **_app(a)}
    return _run(b, go, need=("job_key", "at"))


def _iv_route(fn):
    return lambda b, svc: _run(b, lambda a, apps, c: {"interview": fn(a, b, c)}, need=("job_key", "id"))


interview_move = _iv_route(lambda a, b, c: interviews.move_interview(a, b["id"], model.parse_dt(b["at"]), now=c["now"]))
interview_cancel = _iv_route(lambda a, b, c: interviews.cancel_interview(a, b["id"]))
interview_done = _iv_route(lambda a, b, c: interviews.mark_done(a, b["id"]))


def _downloads_dir():
    from pathlib import Path
    return Path.home() / "Downloads"


def interview_ics(b, svc):
    """tracker/interview_ics {job_key, interview_id, role?, employer?, where?}: saves the interview as a small calendar file in Downloads (S15 E3, F-15.4) from the date, time,
    round, kind, role, employer and the person's own place or link only; a file that is there is never overwritten. -> {file, folder, allday, moved}. Nothing is sent."""
    def go(a, apps, c):
        iv = next((i for i in a.get("interviews") or [] if i.get("id") == b["interview_id"]), None)
        if iv is None:
            raise KeyError(b["interview_id"])
        if iv.get("status") == "cancelled":
            raise model.Refused("invalid", "That interview is cancelled.")
        text = interviews.calendar_text(a, iv["id"], str(b.get("employer") or ""), role=str(b.get("role") or ""), where=str(b.get("where") or ""), stamp=c["now"])
        name = interviews.calendar_name(a, iv["id"], str(b.get("employer") or ""))
        folder = _downloads_dir()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            target, n = folder / name, 1
            while target.exists():
                n += 1
                target = folder / name.replace(".ics", f"-{n}.ics")
            target.write_bytes(text.encode("utf-8"))
        except OSError as e:
            raise model.Refused("unreadable", e.strerror or "the folder is not writable")
        start = model.parse_dt(iv["at"])
        return {"file": target.name, "folder": str(folder), "allday": (start.hour, start.minute, start.second) == (0, 0, 0), "moved": bool(iv.get("moves"))}
    return _run(b, go, need=("job_key", "interview_id"), save=False)


# ---- people ----
def people_list(b, svc):
    """tracker/people {job_key?}: the people on one application, or everyone with where they are used (links, tasks, last_interview, unlinked)."""
    def go(a, apps, c):
        if a is not None:
            return {"people": people.for_application(a, c["contacts"])}
        info = people.links(apps, c["contacts"])
        rows = [dict(v, id=k, **info[k], unlinked=not (info[k]["links"] or info[k]["tasks"])) for k, v in c["contacts"].get("contacts", {}).items()]
        return {"people": rows, "unused": people.orphans(apps, c["contacts"]), "kinds": list(model.CONTACT_KINDS)}
    return _run(b, go, save=False)


def person_add(b, svc):
    def go(a, apps, c):
        cid = people.add_contact(c["contacts"], name=people.check_name(b.get("name")), role=b.get("role", ""), kind=b.get("kind") or "other", employer_key=b.get("employer_key", ""),
                                 firm=b.get("firm"), linkedin_url=b.get("linkedin_url"), email=b.get("email"), note=b.get("note", ""))
        if b.get("job_key"):
            people.attach(a, c["contacts"], cid)
        return {"id": cid}
    return _run(b, go, contacts=True)


def person_update(b, svc):
    """tracker/person_update {id, name?, role?, kind?, note?}: the note saves as it is typed (up to 2000 characters)."""
    fields = {k: b[k] for k in ("name", "role", "kind", "note", "employer_key") if k in b}
    return _run(b, lambda a, apps, c: {"person": dict(people.update_contact(c["contacts"], b["id"], **fields), id=b["id"])}, need=("id",), contacts=True)


def person_delete(b, svc):
    """tracker/person_delete {id}: only an unlinked contact can be moved to Trash."""
    from jf.evidence import trash

    def go(a, apps, c):
        cid = b["id"]
        person = people.delete_contact(apps, c["contacts"], cid)
        tid = trash.add("contact", person["name"], {"record": "contact", "file": "tracker/contacts.json", "id": cid}, person)
        return {"person": person, "trash_id": tid}
    return _run(b, go, need=("id",), contacts=True)


def person_restore(b, svc):
    def go(a, apps, c):
        people.restore_contact(c["contacts"], b["id"], b.get("person"))
        return {}
    return _run(b, go, need=("id", "person"), contacts=True)


def person_unlink(b, svc):
    """tracker/person_unlink {id}: Remove from all applications (the person stays, shown as Not linked)."""
    def go(a, apps, c):
        if b["id"] not in (c["contacts"].get("contacts") or {}):
            raise KeyError(b["id"])
        people.unlink_everywhere(apps, b["id"])
        return {}
    return _run(b, go, need=("id",))


def person_attach(b, svc):
    def go(a, apps, c):
        (people.attach_to_interview(a, c["contacts"], b["interview_id"], b["id"]) if b.get("interview_id") else people.attach(a, c["contacts"], b["id"]))
        return _app(a)
    return _run(b, go, need=("job_key", "id"))


def person_detach(b, svc):
    return _run(b, lambda a, apps, c: (people.detach(a, b["id"]), _app(a))[1], need=("job_key", "id"))


# ---- prepare card ----
def _card(a, apps, c, b):
    return prepare.card(a, b["interview_id"], b.get("requirements") or (), employer=b.get("employer", ""), title=b.get("title", ""),
                        contacts=c["contacts"], apps=apps, now=c["now"])


def prepare_card(b, svc):
    return _run(b, lambda a, apps, c: {"card": _card(a, apps, c, b)}, need=("job_key", "interview_id"), save=False)


def prepare_text(b, svc):
    return _run(b, lambda a, apps, c: {"text": prepare.as_text(_card(a, apps, c, b))}, need=("job_key", "interview_id"), save=False)


def _prep(fn, *extra):
    def route(b, svc):
        return _run(b, lambda a, apps, c: (fn(a, b["interview_id"], *[b.get(x, "") for x in extra]), {"card": _card(a, apps, c, b)})[1],
                    need=("job_key", "interview_id"))
    return route


def prepare_story(b, svc):
    """tracker/prepare_story {job_key, interview_id, requirement, text | parts{happened,did,result}}: your words for one requirement; three boxes when `parts` is given."""
    parts = b.get("parts") if isinstance(b.get("parts"), dict) else None
    return _run(b, lambda a, apps, c: (prepare.set_story(a, b["interview_id"], b.get("requirement", ""), b.get("text", ""), parts), {"card": _card(a, apps, c, b)})[1],
                need=("job_key", "interview_id"))


def prepare_hide(b, svc):
    """tracker/prepare_hide {job_key, interview_id, requirement, hide?}: 'Not useful' on a suggested question (hide false is its Undo)."""
    return _run(b, lambda a, apps, c: (prepare.hide_likely(a, b["interview_id"], b.get("requirement", ""), b.get("hide") is not False), {"card": _card(a, apps, c, b)})[1],
                need=("job_key", "interview_id", "requirement"))
prepare_ask = _prep(prepare.add_question, "question")
prepare_unask = _prep(prepare.remove_question, "question")
prepare_debrief = _prep(prepare.set_debrief, "text")


def prepare_felt(b, svc):
    """'In a word': one of four words, stored on the interview; the same word again clears it. Never a number, never in a score (S68.33)."""
    def go(a, apps, c):
        word = b.get("word")
        if word not in FELT:
            raise ValueError("Choose one of: " + ", ".join(FELT_TEXT.values()) + ".")
        now = interviews.set_felt(a, b["interview_id"], word)
        return {"felt": now, "message": FELT_TEXT[word] if now else ""}
    return _run(b, go, need=("job_key", "interview_id", "word"))


# ---- free tasks (S68 E4, E5) ----
def task_add(b, svc):
    """tracker/task_add {text, job_key, due?, contact?, interview?}: refusals carry a code (text_empty, text_long, date_past, date_bad, app_needed); `duplicate` says an
    open task with the same words, application and date was already there (added anyway)."""
    def go(a, apps, c):
        text = tasks.clean_text(b.get("text"))
        if not b.get("job_key"):
            raise model.Refused("app_needed", "a task belongs to one application")
        due = b.get("due") or None
        if due and model.parse_date(due) and due < c["today"]:
            raise model.Refused("date_past", "a new task needs today or later")
        dup = tasks.is_duplicate(apps, text, due, b["job_key"])
        t = tasks.add_task(apps, text, due, b["job_key"], b.get("contact") or None, b.get("interview") or None)
        return {"task": t, "duplicate": dup}
    return _run(b, go)


def task_edit(b, svc):
    return _run(b, lambda a, apps, c: {"task": tasks.edit_task(apps, b["id"], b.get("text"), b.get("due") or None)}, need=("id",))


def task_list(b, svc):
    """tracker/task_list: the To do page's four groups and the counts for the status line and the tab ({open, due})."""
    def go(a, apps, c):
        return {"open": tasks.open_tasks(apps), "due": [t for _, t in tasks.due_tasks(apps, c["today"])], "groups": tasks.grouped(apps, c["today"]),
                "count": {"open": len(tasks.open_tasks(apps)), "due": len(tasks.due_tasks(apps, c["today"]))}}
    return _run(b, go, save=False)


def task_done(b, svc):
    return _run(b, lambda a, apps, c: {"task": tasks.done_task(apps, b["id"], c["today"])}, need=("id",))


def task_undo(b, svc):
    return _run(b, lambda a, apps, c: (tasks.undo_done_task(apps, b["id"]), {})[1], need=("id",))


def task_remove(b, svc):
    return _run(b, lambda a, apps, c: {"task": tasks.remove_task(apps, b["id"])}, need=("id",))


def task_restore(b, svc):
    def go(a, apps, c):
        if not isinstance(b["task"], dict) or not b["task"].get("id"):
            raise ValueError("That task cannot be put back.")
        tasks.restore_task(apps, b["task"])
        return {}
    return _run(b, go, need=("task",))


# ---- interview questions (S68 E7) ----
def _themes(svc=None):
    import json
    from jf import i18n
    try:
        lang = i18n.language(svc.control()._cfg())               # the profile's language, as export_gate._lang reads it
    except Exception as e:                                            # noqa: BLE001 - no profile yet: the reference language
        errlog.warn("tracker_routes._themes", e, "The program carried on with a default.")
        lang = i18n.REFERENCE
    try:
        d = json.loads((paths.program_dir() / "packs" / "themes" / "base.json").read_text(encoding="utf-8"))
        return [{"id": t["id"], "label": prepare.theme_name(t["id"], lang) or t["label"]} for t in d.get("themes", [])]
    except (OSError, ValueError, KeyError):
        return []


def _next_interview(apps, now):
    nxt = interviews.coming_up(apps, now)
    return {"job_key": nxt[0][0]["job_key"], "interview_id": nxt[0][1]["id"], "at": nxt[0][1]["at"]} if nxt else None


def questions(b, svc):
    """tracker/questions {theme?}: the user's own asked questions (by theme), their own to-ask questions, the themes and the next booked interview (None: Use is off)."""
    return _run(b, lambda a, apps, c: {"asked": prepare.asked_questions(apps, b.get("theme") or None), "ask": prepare.ask_rows(apps), "themes": _themes(svc),
                                       "next_interview": _next_interview(apps, c["now"])}, save=False)


def asked_add(b, svc):
    return _run(b, lambda a, apps, c: (prepare.add_asked(a, b["interview_id"], b.get("text"), b.get("theme", "")), {"card": _card(a, apps, c, b)})[1],
                need=("job_key", "interview_id", "text"))


def asked_theme(b, svc):
    return _run(b, lambda a, apps, c: (prepare.set_asked_theme(a, b["interview_id"], b["text"], b.get("theme", "")), _app(a))[1],
                need=("job_key", "interview_id", "text"))


def _tx_no_interview(b, svc):
    return outcomes.no_interview_words(_blang(b, svc))


def question_use(b, svc):
    def go(a, apps, c):
        got = prepare.use_at_next(apps, b["text"], c["now"])
        if got is None:
            raise model.Refused("no_interview", _tx_no_interview(b, svc))
        return got
    return _run(b, go, need=("text",))


MOVE_WORDS = {"mv_offer": "offer", "mv_rejected": "rejected", "mv_withdrawn": "withdrawn", "mv_declined": "declined_by_me", "mv_closed": "closed_no_reply"}      # the Move menu says the stage's own word


def follow_copy(lang=None):
    """The words of the Follow up screens (packs/follow_copy.json) in `lang`, with the stage words from ONE place: the report.file.stage rows, so the Board menu, the 'Step:' line,
    the table chips and Statistics never say one stage two ways (R129-1). The interview stage keeps its {n} for the page to fill."""
    from .. import pack_copy, i18n
    c = pack_copy.load("follow_copy", lang)
    if not c:
        return c
    word = lambda st: i18n.t("report.file.stage." + st, lang or None, n="{n}")
    for st in model.STATES:
        c["state_" + st] = word(st)
    for key, st in MOVE_WORDS.items():
        c[key] = word(st)
    return c


def copy(b, svc):
    """tracker/copy: the words of the Follow up screens; the page holds none of its own."""
    from .. import pack_copy
    from jf.core import paths
    from ..core import load_json
    c = follow_copy(pack_copy.lang_of(load_json(paths.P("config.json"), {})))
    if not c:
        return _r.refuse("unreadable", "The words for this page could not be read.")
    return {"ok": True, "copy": c}


def application(b, svc):
    """tracker/application {job_key}: what the Prepare page and the Accepted panel need about one application: its stage, the stage line (oldest first, at most 6 steps
    and how many more), its interviews (moved or not, the 'In a word'), and the other applications still open."""
    def go(a, apps, c):
        ivs = [{"id": i["id"], "round": i.get("round"), "at": i.get("at"), "kind": i.get("kind"), "status": i.get("status"), "moved": bool(i.get("moves")), "felt": i.get("felt"), "asked": i.get("asked") or [], "stories": i.get("stories") or {}, "story_parts": i.get("story_parts") or {},
                "from": (i.get("moves") or [{}])[0].get("from")} for i in a.get("interviews") or []]
        others = sorted(k for k, x in apps["applications"].items() if k != a["job_key"] and lifecycle.is_open(x))
        return {"state": a.get("state"), "round": a.get("round"), "label": model.state_label(a), "timeline": lifecycle.timeline(a), "interviews": ivs, "others_open": others}
    return _run(b, go, need=("job_key",), save=False)


# ---- outcomes ----
def outcome_set(b, svc):
    def go(a, apps, c):
        outcomes.set_outcome(a, b.get("outcome") or None)
        return _app(a)
    return _run(b, go, need=("job_key",))


def _synced(b):
    """Statistics can be opened before Follow up ever was: fold the old marks into the tracker first, as Follow up does (walk R58-1, the cause of R57-13).
    Cheap and idempotent (writes only when something changed); a file that cannot be read or written leaves the numbers as they were."""
    try:
        from jf.core.write_lock import profile_write_lock
        with profile_write_lock():
            importer.import_from_file(folder=_folder())
    except OSError:
        pass
    return b


def _mail_days():
    """The real days of rejection and interview e-mails per job (F9), read from state/mail_events.json; nothing when there is no mail file."""
    from jf.profile.state import load_state
    return outcomes.mail_reply_days(load_state("mail_events", {"events": []}).get("events", []))


def speed(b, svc):
    """tracker/speed: S20 E13, how fast employers first reply (typical, fastest, slowest in days), with its words from the copy deck."""
    _synced(b)

    def go(a, apps, c):
        res = outcomes.speed(apps, _mail_days())
        return {"speed": res, "words": outcomes.speed_words(res, _blang(b, svc))}
    return _run(b, go, save=False)


def weekly(b, svc):
    """tracker/weekly: S20 E14, applications sent and replies per week, with its words and the More numbers heading from the copy deck."""
    _synced(b)
    return _run(b, lambda a, apps, c: {"weekly": outcomes.weekly(apps, _today(b), mail_days=_mail_days()), "words": outcomes.weekly_words(_blang(b, svc))}, save=False)


def _stage_word(state, rnd, lang):
    """The words for one state in the profile's language (the report.file.stage rows); the English label when the row is missing."""
    from jf import i18n
    n = rnd if rnd == "" else (rnd or 1)
    row = i18n.t("report.file.stage." + state, lang or None, n=n)
    return model.LABELS[state].format(n=n) if row.startswith("report.file.stage.") else row


def stage_words(b, svc):
    """tracker/stage_words {stages:[old label, ...]}: the words the tracker uses for each old stage label (S20: Statistics shows the
    tracker's state labels, not the old fixed seven). Read-only; a label the tracker does not know comes back as it was."""
    words = {}
    for old in b.get("stages") or []:
        state, rnd, _ = model.normalise_stage(old)
        words[str(old)] = _stage_word(state, rnd, b.get("lang")) if str(old).strip().lower() in model.LEGACY else str(old)
    return {"ok": True, "words": words}


def outcome_funnel(b, svc):
    _synced(b)
    return _run(b, lambda a, apps, c: {"funnel": outcomes.funnel(apps)}, save=False)


def outcome_results(b, svc):
    """tracker/outcome_results: the S20 E11 table as data, with its words from the copy deck (stats.outcomes.*)."""
    _synced(b)

    def go(a, apps, c):
        res = outcomes.results_by_cv_and_angle(apps)
        words = outcomes.words(res, _blang(b, svc))
        return {"results": res, "words": words}
    return _run(b, go, save=False)


def _advice_hidden(svc):
    try:
        cfg = svc.control()._cfg()
    except (OSError, ValueError):
        cfg = {}                          # no settings file yet: nothing is hidden
    return list((((cfg.get("stats") or {}).get("advice") or {}).get("hidden")) or [])


def _advice_save(svc, hidden):
    import json
    c = svc.control()
    try:
        cfg = c._cfg()
    except (OSError, ValueError):
        cfg = {}
    new = json.loads(json.dumps(cfg))
    new.setdefault("stats", {}).setdefault("advice", {})["hidden"] = hidden
    if new != cfg:
        c._save_cfg(new)
    return hidden


def _advice_refused():
    return _r.refuse("unreadable", "Your settings could not be read or written, so nothing was changed.")


def advice_block(b, svc):
    """tracker/advice: S79 What to fix, the plain lines under Your results by CV and angle (read only; no AI, no network)."""
    from jf.tracker import advice
    try:
        hidden = _advice_hidden(svc)
    except (OSError, ValueError, AttributeError):
        hidden = []                      # settings unreadable: show the lines, hide none
    return _run(b, lambda a, apps, c: {"advice": advice.build(apps, hidden=hidden, today=c["now"], lang=_blang(b, svc))}, save=False)


def advice_hide(b, svc):
    """tracker/advice_hide {kind}: 'Not for me' hides that kind of line only; the answer carries the list before, for Undo."""
    from jf.tracker import advice
    try:
        before = _advice_hidden(svc)
        return {"ok": True, "before": before, "hidden": _advice_save(svc, advice.hide(before, str(b.get("kind") or "")))}
    except (OSError, ValueError, AttributeError):
        return _advice_refused()


def advice_show_all(b, svc):
    """tracker/advice_show_all: 'Show hidden lines'; the answer carries the list before, for Undo."""
    try:
        before = _advice_hidden(svc)
        return {"ok": True, "before": before, "hidden": _advice_save(svc, [])}
    except (OSError, ValueError, AttributeError):
        return _advice_refused()


def advice_restore(b, svc):
    """tracker/advice_restore {hidden}: Undo of either press (sets the list back to what it was)."""
    from jf.tracker import advice
    try:
        return {"ok": True, "hidden": _advice_save(svc, advice.restore(None, b.get("hidden")))}
    except (OSError, ValueError, AttributeError):
        return _advice_refused()


# ---- recruiters: keep a contact with a dated next action, and put it back (RECRUITER-01, S16) ----
def recruiter_save(b, svc):
    """tracker/recruiter_save {firm, name?, role?, email?, follow_up_on?, text}: the contact and one dated next action. Answers `undo`."""
    from jf import recruiter_find as rf

    def go(a, apps, c):
        before = set(c["contacts"].get("contacts") or {})
        cid, task = None, None
        prior = None
        try:
            existing = next((i for i, p in (c["contacts"].get("contacts") or {}).items()
                             if rf._same(p, rf._typed(b.get("firm"), "firm"), rf._typed(b.get("name"), "name") or rf._typed(b.get("firm"), "firm"))), None)
        except model.Refused:
            existing = None
        if existing and rf.own_task(apps, existing):
            prior = dict(rf.own_task(apps, existing))
        cid, task = rf.save_recruiter(c["contacts"], apps, firm=b.get("firm"), name=b.get("name"), role=b.get("role"), email=b.get("email"),
                                      follow_up_on=b.get("follow_up_on") or None, today=c["today"], text=b.get("text"))
        return {"contact_id": cid, "task": task, "undo": {"contact_id": cid, "created": cid not in before, "task_id": task["id"],
                                                          "task_before": prior}}
    return _run(b, go, need=("firm", "text"), contacts=True)


def recruiter_undo(b, svc):
    """tracker/recruiter_undo {undo}: puts back what recruiter_save changed (the old action, or none; the contact only if it was new). The token is
    checked against the files: it can only touch an action this feature made for that contact, and only delete a recruiter contact."""
    from jf import recruiter_find as rf

    def go(a, apps, c):
        u = b.get("undo") if isinstance(b.get("undo"), dict) else {}
        cid = u.get("contact_id")
        mine = next((t for t in apps.get("tasks") or [] if t.get("id") == u.get("task_id") and t.get("contact") == cid and t.get("origin") == rf.ORIGIN
                     and not t.get("job_key")), None)
        if mine is None:
            raise ValueError("That cannot be undone.")
        before = u.get("task_before")
        if before is not None and not (isinstance(before, dict) and before.get("id") == mine["id"]):
            raise ValueError("That cannot be undone.")
        if before is not None:
            tasks.edit_task(apps, mine["id"], before.get("text"), before.get("due"))
        else:
            apps["tasks"] = [t for t in apps.get("tasks") or [] if t is not mine]
            person = (c["contacts"].get("contacts") or {}).get(cid)
            if u.get("created") is True and person and person.get("kind") == "recruiter":
                people.delete_contact(apps, c["contacts"], cid)
        return {}
    return _run(b, go, need=("undo",), contacts=True)


# ---- recruiters picked from the person's own LinkedIn connections (RECRUITER-01 R2) ----
SHOW_MAX = 300


def _pick_folder():
    return _folder()


def _slim(p, follow):
    return {"key": p["pick_key"], "name": p["name"], "position": p["position"], "company": p["company"], "url": p["url"], "why": p["why"],
            "word": p["word"], "follow": follow.get(p["pick_key"]) or None}


def recruiter_people(b, svc):
    """tracker/recruiter_people: the recruiters among the person's LinkedIn connections, the counts (one function: recruiter_pick.summary), the
    words in use and the people the person said are not recruiters. Each listed person carries `follow`: the date of the next action, if one is set."""
    from ..tracker import recruiter_pick as rp

    def go(a, apps, c):
        got = rp.summary(folder=_pick_folder())
        picks = rp.load_picks(_pick_folder())
        by_key = {v.get("export_key"): k for k, v in (c["contacts"].get("contacts") or {}).items() if v.get("export_key")}
        due = {}
        for t in tasks.open_tasks(apps):
            if t.get("origin") == "recruiter" and t.get("contact"):
                due[t["contact"]] = t.get("due")
        follow = {k: due[cid] for k, cid in by_key.items() if cid in due}
        rows = [_slim(p, follow) for p in got["people"] if p["recruiter"]]
        rows.sort(key=lambda r: ((r["follow"] or "9999"), r["company"].casefold(), r["name"].casefold()))
        no = [_slim(p, follow) for p in got["people"] if p["why"] == "no"]
        langs = [{"code": k, "name": v["name"], "verified": v["verified"], "words": v["words"]} for k, v in rp.pack().items()]
        return {"counts": got["counts"], "file": got["file"], "recruiters": rows[:SHOW_MAX], "more": max(0, len(rows) - SHOW_MAX), "not_recruiters": no[:SHOW_MAX],
                "languages": langs, "own_words": picks["words"]}
    return _run(b, go, save=False)


def recruiter_search(b, svc):
    """tracker/recruiter_search {q}: up to 10 connections that are not listed as recruiters, found by name or company, so the person can add one the words missed."""
    from ..tracker import recruiter_pick as rp
    q = str(b.get("q") or "").strip().casefold()
    if len(q) < 2:
        return {"ok": True, "people": []}
    got = rp.summary(folder=_pick_folder())
    hits = [p for p in got["people"] if not p["recruiter"] and p["why"] != "no" and (q in p["name"].casefold() or q in p["company"].casefold())]
    return {"ok": True, "people": [_slim(p, {}) for p in hits[:10]]}


def _picks_change(b, change):
    """Run one change of the person's own picks file (words, yes/no) under the profile write lock; answers what Undo needs."""
    from jf.core.write_lock import profile_write_lock
    from ..tracker import recruiter_pick as rp
    try:
        with profile_write_lock():
            picks = rp.load_picks(_pick_folder())
            out = change(rp, picks)
            rp.save_picks(picks, _pick_folder())
    except model.Refused as e:
        return _r.refuse(e.code, str(e))
    except OSError:
        return _r.refuse("unreadable", "Your recruiter choices could not be read or written, so nothing was changed.")
    return dict(out, ok=True)


def recruiter_choice(b, svc):
    """tracker/recruiter_choice {key, choice: yes|no|''}: 'this one is', 'this one is not', or back to the words. Answers `was` for Undo."""
    return _picks_change(b, lambda rp, picks: {"was": rp.set_choice(picks, b.get("key"), b.get("choice", ""))})


def recruiter_word(b, svc):
    """tracker/recruiter_word {word, remove?}: add one of the person's own words, or remove it."""
    def go(rp, picks):
        if b.get("remove"):
            rp.remove_word(picks, b.get("word"))
            return {}
        had = {x.casefold() for x in picks["words"]}
        w = rp.add_word(picks, b.get("word"))
        return {"word": w, "added": w.casefold() not in had}
    return _picks_change(b, go)


def recruiter_follow(b, svc):
    """tracker/recruiter_follow {key, follow_up_on?, text}: the person is found again in the connections by `key` (never trusted from the page), kept
    as a contact and given one dated next action. Answers `undo` for recruiter_undo."""
    from jf import recruiter_find as rf
    from ..tracker import recruiter_pick as rp

    conn = next((p for p in rp.summary(folder=_pick_folder())["people"] if p["pick_key"] == b.get("key")), None) if b.get("key") else None
    if conn is None and b.get("key"):
        return _r.refuse("not_found", "That person is not in your LinkedIn contacts any more.")

    def go(a, apps, c):
        before = set(c["contacts"].get("contacts") or {})
        prior_id = next((k for k, v in (c["contacts"].get("contacts") or {}).items() if v.get("export_key") == conn["pick_key"]), None)
        prior = dict(rf.own_task(apps, prior_id)) if prior_id and rf.own_task(apps, prior_id) else None
        cid, task = rf.follow_person(c["contacts"], apps, conn, follow_up_on=b.get("follow_up_on") or None, today=c["today"], text=b.get("text"))
        return {"contact_id": cid, "task": task, "undo": {"contact_id": cid, "created": cid not in before, "task_id": task["id"], "task_before": prior}}
    return _run(b, go, need=("key", "text"), contacts=True)


ROUTES = {"tracker/recruiter_people": recruiter_people, "tracker/recruiter_search": recruiter_search, "tracker/recruiter_choice": recruiter_choice,
          "tracker/recruiter_word": recruiter_word, "tracker/recruiter_follow": recruiter_follow, "tracker/recruiter_save": recruiter_save,
          "tracker/recruiter_undo": recruiter_undo,
          "tracker/advice": advice_block, "tracker/advice_hide": advice_hide, "tracker/advice_show_all": advice_show_all,
          "tracker/advice_restore": advice_restore, "tracker/board": board, "tracker/detail": detail_route, "tracker/application_note": application_note, "tracker/import": import_marks, "tracker/move": move, "tracker/move_undo": move_undo,
          "tracker/follow_list": follow_list, "tracker/follow_add": follow_add, "tracker/follow_done": follow_done,
          "tracker/follow_undo": follow_undo, "tracker/follow_dismiss": follow_dismiss,
          "tracker/interviews": interviews_list, "tracker/interview_set": interview_set, "tracker/interview_move": interview_move,
          "tracker/interview_cancel": interview_cancel, "tracker/interview_ics": interview_ics, "tracker/interview_done": interview_done,
          "tracker/people": people_list, "tracker/person_add": person_add, "tracker/person_attach": person_attach, "tracker/person_detach": person_detach,
          "tracker/prepare": prepare_card, "tracker/prepare_text": prepare_text, "tracker/prepare_story": prepare_story, "tracker/prepare_hide": prepare_hide,
          "tracker/prepare_ask": prepare_ask, "tracker/prepare_unask": prepare_unask, "tracker/prepare_debrief": prepare_debrief,
          "tracker/prepare_felt": prepare_felt,
          "tracker/task_add": task_add, "tracker/task_list": task_list, "tracker/task_done": task_done, "tracker/task_undo": task_undo,
          "tracker/task_remove": task_remove, "tracker/task_edit": task_edit, "tracker/person_update": person_update, "tracker/person_delete": person_delete,
          "tracker/person_restore": person_restore, "tracker/person_unlink": person_unlink, "tracker/copy": copy, "tracker/application": application, "tracker/task_restore": task_restore,
          "tracker/application_date": application_date, "tracker/cv_sent": cv_sent,
          "tracker/questions": questions, "tracker/asked_add": asked_add, "tracker/asked_theme": asked_theme, "tracker/question_use": question_use,
          "tracker/mail_confirm": mail_confirm, "tracker/mail_undo": mail_undo,
          "tracker/stage_words": stage_words, "tracker/speed": speed, "tracker/weekly": weekly, "tracker/outcome_set": outcome_set, "tracker/outcome_funnel": outcome_funnel, "tracker/outcome_results": outcome_results}
