"""Reports (S32 'Make a report', J7.11): the core. A report is a saved recipe in config.json `reports[]` (DATA-MODELS M1h): who it is for, due day, period, what goes in, columns, format.
Making one reads the tracker's applications for a period and gives a table: copied as text, or written as a Word file. Nothing here sends anything (D-09/D-16); every row comes from what the
person recorded; a recipient is never pre-filled (D-26). Pure functions on a config dict: each change returns a NEW dict for the caller to save, and raises ValueError with a plain sentence.
Past reports (`reports_made[]`) are a record of a make (when, period, count, format, file name), never a copy of the file or the text."""
import copy
import json
import re
from collections import Counter
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path

from . import model
from jf import i18n
from jf.core import errlog

MAX_REPORTS = 10
FORMATS = ("text", "xlsx", "pdf", "docx")
MAKEABLE = FORMATS                                  # every format is made here: text on the clipboard, the others as files written on this PC
PERIODS = ("since_last", "this_month", "last_month", "week", "dates")
INCLUDES = ("applications", "interviews", "searches", "other")
MAX_ACTIVITY = 120
COLUMN_LABELS = {"date_applied": "Date applied", "title": "Job title", "employer": "Employer", "place": "Place", "source": "Where it was advertised", "link": "Link",
                 "stage": "Stage", "last_change": "Date of last change", "contact": "Contact", "notes": "Notes", "cv_sent": "CV sent"}
DEFAULT_COLUMNS = ["date_applied", "title", "employer", "place", "source", "link", "stage"]
FIRST_REPORT_DAYS_BACK = 31
MESSAGES = {
    "limit": "You have 10 reports. Delete one to add another.",
    "recipient_empty": "Add who the report is for, or choose Me.",
    "recipient_long": "Shorten the name to 80 characters.",
    "name_empty": "A report needs a name. The last name was kept.",
    "name_duplicate": "You already have a report called {name}. Give this one another name.",
    "due_range": "Choose a day from 1 to 31.",
    "include_none": "Choose at least one thing to include.",
    "columns_none": "Keep at least one column.",
    "format": "That is not a report format.", "period": "That is not a period.", "missing": "That report is not there.",
    "none_in_period": "No applications in this period. The report will say so.",
    "swapped": "The dates were the wrong way round and were swapped.",
    "unconfirmed": "{n} job e-mails in this period are not confirmed yet, so they are not in the report.",
    "first": "This is the first report, so it starts on {date}.",
    "activity_empty": "An activity needs a few words. Nothing was added.", "activity_long": "Shorten the activity to 120 characters.",
    "nothing_here": "Nothing in this period.",
    "not_due": "This report is not due now, so there is nothing to skip.", "gone": "The file was moved or deleted.",
    "remind_days": "Choose 0 to 7 days before.", "remind_time": "Type a time like 09:00.",
}


def copy_deck():
    """Every word the page draws (packs/report_copy.json, S32 section 14); the list answer carries it so the page holds none of its own."""
    from .. import pack_copy
    return pack_copy.current("report_copy")


def _output_language(cfg):
    """Use the recipe's profile when supplied, or the current profile for direct callers."""
    from .. import pack_copy
    if cfg is None:
        from ..core import load_json, paths
        cfg = load_json(paths.P("config.json"), {})
    return pack_copy.lang_of(cfg)


def _new_id():
    return model.new_id("rp")


def _reports(cfg):
    r = (cfg or {}).get("reports")
    return [x for x in r if isinstance(x, dict)] if isinstance(r, list) else []


def new_report(for_="", recipient="", name=""):
    """A blank report with the spec's defaults: nothing chosen for who it is for, no due day, since the last report, applications only, copy as text."""
    rep = {"id": _new_id(), "name": name or _default_name({"for": for_, "recipient": recipient}), "for": for_, "recipient": recipient, "recipient_from_pack": None, "due": None, "period": "since_last", "period_dates": None,
           "include": ["applications"], "columns": list(DEFAULT_COLUMNS), "column_names": {}, "format": "text", "last_made": None, "remind": None, "created": datetime.now().isoformat(timespec="seconds")}
    return rep


def _deck_now():
    """The words in the profile's language (English when anything is unreadable)."""
    try:
        return copy_deck()
    except Exception as e:                                             # noqa: BLE001 - the English words are the fallback
        errlog.warn("reports._deck_now", e, "The program carried on with a default.")
        from .. import pack_copy
        return pack_copy.load("report_copy")


def _say_day(d):
    """A day the way the page says it: '26 okt. 2026' in Swedish (the months are in the pack, months_short), the ISO date in English (sv14d)."""
    months = str(_deck_now().get("months_short") or "iso").split("|")
    if len(months) != 12:
        return d.isoformat()
    return f"{d.day} {months[d.month - 1]} {d.year}"


def _default_name(rep, deck=None):
    d = deck or _deck_now()
    return d["default_name_for"].format(recipient=rep["recipient"]) if rep.get("for") == "other" and rep.get("recipient") else d["default_name_me"]


def _default_name_any(rep):
    """The default names in every language there is (a report named in one language keeps its name when the language changes)."""
    from .. import pack_copy
    return [_default_name(rep, pack_copy.load("report_copy", lang)) for lang in (None, "sv-SE")]


def _free_name(base, others):
    """`base`, or `base 2`, `base 3` ... the first that no other report has (names are compared without case)."""
    taken = {str(o.get("name") or "").strip().lower() for o in others}
    name, n = base, 2
    while name.lower() in taken:
        name, n = f"{base} {n}", n + 1
    return name


def _auto_name(rep, others):
    """The name a report gets until the person sets one: from who it is for, made different from every other report's. A name this already made (`base` or `base 2`) is kept, so
    editing another field never renames it."""
    base, cur = _default_name(rep), str(rep.get("name") or "").strip()
    taken = {str(o.get("name") or "").strip().lower() for o in others}
    if cur and cur.lower() not in taken and any(cur == b or (cur.startswith(b + " ") and cur[len(b) + 1:].isdigit()) for b in _default_name_any(rep)):
        return cur
    return _free_name(base, others)


def add(cfg, **fields):
    """-> (new cfg, report). At most MAX_REPORTS."""
    reports = _reports(cfg)
    if len(reports) >= MAX_REPORTS:
        raise ValueError(MESSAGES["limit"])
    rep = new_report()
    rep["name"] = _free_name(_default_name(rep), reports)             # R61-26: never an unnamed report
    new = dict(cfg or {})
    new["reports"] = [rep] + reports
    return update(new, rep["id"], **fields) if fields else (new, rep)


class FieldError(ValueError):
    """A refusal that belongs under one field of the form (S32.12): `field` names it."""
    def __init__(self, message, field):
        super().__init__(message)
        self.field = field


def _check(rep, others, typed_recipient=False):
    if rep["for"] == "other":
        r = str(rep.get("recipient") or "").strip()
        if not r and typed_recipient:                 # the field was left empty: say so under it. Choosing Someone else comes first and keeps the report as it is (S32.12)
            raise FieldError(MESSAGES["recipient_empty"], "recipient")
        if len(r) > 80:
            raise ValueError(MESSAGES["recipient_long"])
    name = str(rep.get("name") or "").strip()
    if not name:
        raise ValueError(MESSAGES["name_empty"])
    if any(str(o.get("name") or "").strip().lower() == name.lower() for o in others):
        raise ValueError(MESSAGES["name_duplicate"].format(name=name))
    due = rep.get("due")
    if due is not None:
        v = due.get("value") if isinstance(due, dict) else None
        if not isinstance(due, dict):
            raise FieldError(_deck_now().get("msg_due_range", MESSAGES["due_range"]), "due")
        if due.get("kind") == "month_day" and not (isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 31):
            raise FieldError(_deck_now().get("msg_due_range", MESSAGES["due_range"]), "due")
    rep["remind"] = _check_remind(rep.get("remind"))
    if not rep["include"] or any(i not in INCLUDES for i in rep["include"]):
        raise ValueError(MESSAGES["include_none"])
    if not rep["columns"] or any(c not in COLUMN_LABELS for c in rep["columns"]):
        raise ValueError(MESSAGES["columns_none"])
    if rep["format"] == "print":
        rep["format"] = "pdf"                              # a stored 'print' reads as the PDF file (S32, 18 Nov)
    if rep["format"] not in FORMATS:
        raise ValueError(MESSAGES["format"])
    if rep["period"] not in PERIODS:
        raise ValueError(MESSAGES["period"])


def _check_remind(r):
    """None (no reminder) or {days 0-7, time 'HH:MM' or ''}: a blank time means the start of the day. Raises the spec's two sentences."""
    if r in (None, "", {}):
        return None
    if not isinstance(r, dict):
        raise ValueError(MESSAGES["remind_days"])
    d = r.get("days")
    if isinstance(d, str) and d.strip().isdigit():
        d = int(d.strip())
    if isinstance(d, bool) or not isinstance(d, int) or not 0 <= d <= 7:
        raise ValueError(MESSAGES["remind_days"])
    t = str(r.get("time") or "").strip()
    if t:
        parts = t.split(":")
        if len(parts) != 2 or not all(x.isdigit() and len(x) == 2 for x in parts) or int(parts[0]) > 23 or int(parts[1]) > 59:
            raise ValueError(MESSAGES["remind_time"])
    return {"days": d, "time": t}


def update(cfg, report_id, **fields):
    """-> (new cfg, report). Only known fields change; the name is filled from who it is for until the person has set it."""
    reports = _reports(cfg)
    i = next((n for n, r in enumerate(reports) if r.get("id") == report_id), None)
    if i is None:
        raise ValueError(MESSAGES["missing"])
    rep = copy.deepcopy(reports[i])
    for k, v in fields.items():
        if k in rep and k not in ("id", "last_made", "created"):
            rep[k] = v
    if "name" not in fields and not rep.get("name_set") and "name" in rep:
        rep["name"] = _auto_name(rep, [r for n, r in enumerate(reports) if n != i])
    elif "name" in fields:
        rep["name_set"] = True
    _check(rep, [r for n, r in enumerate(reports) if n != i], typed_recipient="recipient" in fields)
    new = dict(cfg or {})
    new["reports"] = reports[:i] + [rep] + reports[i + 1:]
    return new, rep


def delete(cfg, report_id):
    """-> (new cfg, the removed report). The caller puts the removed report in the trash (jf/evidence/trash.py) so Undo can bring it back."""
    reports = _reports(cfg)
    gone = next((r for r in reports if r.get("id") == report_id), None)
    if gone is None:
        raise ValueError(MESSAGES["missing"])
    new = dict(cfg or {})
    new["reports"] = [r for r in reports if r.get("id") != report_id]
    return new, gone


# ------------------------------------------------------------------------------------------------ periods
def _first_of(d):
    return d.replace(day=1)


def period_bounds(rep, apps, today, override=None):
    """-> (from, to, note, swapped): dates (date objects). Since the last report starts the day after it was made, so nothing is counted twice; the first one starts at the first
    application recorded, at most 31 days back. `override` = (from, to) for this run only."""
    note = ""
    if override:
        a, b = override
        return (b, a, "", True) if a > b else (a, b, "", False)
    p = rep.get("period") or "since_last"
    if p == "this_month":
        return _first_of(today), today, "", False
    if p == "last_month":
        end = _first_of(today) - model.timedelta(days=1)
        return _first_of(end), end, "", False
    if p == "week":
        return today - model.timedelta(days=6), today, "", False
    if p == "dates" and isinstance(rep.get("period_dates"), dict):
        a, b = model.parse_date(rep["period_dates"].get("from")), model.parse_date(rep["period_dates"].get("to"))
        if a and b:
            return (b, a, "", True) if a > b else (a, b, "", False)
    last = model.parse_date((rep.get("last_made") or "")[:10]) if rep.get("last_made") else None
    if last:
        again = model.parse_date(str(rep.get("last_from") or "")[:10])
        if last >= today and again:               # a second make on the same day (text, then the file) covers the same days again
            return again, today, "", False
        return min(last + model.timedelta(days=1), today), today, "", False
    days = [d for d in (_applied_day(a) for a in (apps or {}).get("applications", {}).values()) if d]
    floor = today - model.timedelta(days=FIRST_REPORT_DAYS_BACK)
    start = max(min(days), floor) if days else floor
    return start, today, _deck_now().get("msg_first", MESSAGES["first"]).format(date=_say_day(start)), False


# ------------------------------------------------------------------------------------------------ the rows
def _applied_day(app):
    return model.application_day(app)


def _stage(app):
    """The stage in the profile's language (R94-4: the report preview said 'Applied' on a Swedish profile); English when the language or the word is unknown."""
    label = model.LABELS.get(app.get("state"), str(app.get("state") or ""))
    try:
        from .. import i18n, pack_copy
        from ..core import load_json, paths
        key = "report.file.stage." + str(app.get("state"))
        if key in i18n.load(i18n.REFERENCE):
            label = i18n.t(key, pack_copy.lang_of(load_json(paths.P("config.json"), {})))
    except Exception as e:                                             # noqa: BLE001 - the English word is the fallback
        errlog.warn("reports._stage", e, "The program carried on with a default.")
        pass
    return label.format(n=app.get("round") or 1) if "{n}" in label else label


def _last_change(app):
    h = app.get("history") or []
    return str(h[-1].get("at") or "")[:10] if h else ""


def _job_text(field, app, job):
    for source in (job, app):
        value = source.get(field)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def _cell(col, key, app, job):
    return {"date_applied": lambda: (_applied_day(app) or "") and _applied_day(app).isoformat(), "title": lambda: _job_text("title", app, job), "employer": lambda: _job_text("employer", app, job),
            "place": lambda: job.get("location") or job.get("place") or "", "source": lambda: job.get("source", ""), "link": lambda: job.get("url", ""), "stage": lambda: _stage(app),
            "last_change": lambda: _last_change(app), "contact": lambda: ", ".join(str(c) for c in app.get("contacts") or []), "notes": lambda: app.get("note") or "",
            "cv_sent": lambda: _cv_cell(app)}[col]()


def _cv_cell(app):
    """AZ-6.F22: the CV sent in plain words, never the program's raw record: the name you confirmed; "<name> (not confirmed)" for an older guess;
    "Not known" when you said you are not sure; "Not recorded" when nothing was said. In the profile's language."""
    cv = app.get("cv_sent")
    lang = None
    try:
        from .. import pack_copy
        from ..core import load_json, paths
        lang = pack_copy.lang_of(load_json(paths.P("config.json"), {}))
    except Exception as e:                                             # noqa: BLE001 - English is the fallback
        errlog.warn("reports._cv_cell", e, "The program carried on with a default.")
    main = lambda s: i18n.t("set.cvs.main_cv", lang) if s == "Main CV" else s
    label = cv if isinstance(cv, str) else (cv.get("label") or "") if isinstance(cv, dict) else ""
    if isinstance(cv, dict) and cv.get("confirmed") is True:
        return i18n.t("report.file.cv.unknown", lang) if cv.get("unknown") else main(label)
    if label.strip():
        return i18n.t("report.file.cv.unconfirmed", lang, what=main(label.strip()))
    return i18n.t("report.file.cv.not_recorded", lang)


def collect(apps, jobs, frm, to, columns=DEFAULT_COLUMNS):
    """The applications made from `frm` to `to` (both days included), oldest first: [{key, cells{column: text}}]. `jobs`: {job key: {title, employer, location, source, url}}."""
    rows = []
    for key, app in ((apps or {}).get("applications") or {}).items():
        day = _applied_day(app)
        if day is not None and frm <= day <= to:
            job = (jobs or {}).get(key) or {}
            rows.append((day, key, {c: str(_cell(c, key, app, job) or "") for c in columns}))
    rows.sort(key=lambda r: (r[0], r[1]))
    return [{"key": k, "cells": c} for _d, k, c in rows]


def headings(rep, *, lang=None):
    from .. import pack_copy
    names = rep.get("column_names") if isinstance(rep.get("column_names"), dict) else {}
    cols = (_deck_now() if lang is None else pack_copy.load("report_copy", lang)).get("columns") or {}
    return [str(names.get(c) or cols.get(c) or COLUMN_LABELS[c]) for c in rep["columns"]]


def collect_interviews(apps, jobs, frm, to, *, lang=None):
    """Dated interviews in the period, followed by separately labelled undated-stage evidence."""
    rows = []
    for key, app in ((apps or {}).get("applications") or {}).items():
        job = (jobs or {}).get(key) or {}
        identity = [_job_text("title", app, job), _job_text("employer", app, job)]
        bookings = app.get("interviews") or []
        active = [iv for iv in bookings if iv.get("status") != "cancelled"]
        dated = False
        for iv in active:
            day = model.parse_date(str(iv.get("at") or "")[:10])
            if day is not None:
                dated = True
                if frm <= day <= to:
                    rows.append((day, key, [day.isoformat(), *identity, str(iv.get("round") or "")]))
        # N7-04: retain undated evidence only when there is no effective date and the stage did not come from a cancelled-only booking.
        if dated or (bookings and not active) or app.get("state") not in ("interviewing", "offer", "accepted"):
            continue
        applied = _applied_day(app)
        if applied is None or not (frm <= applied <= to):
            continue
        label = i18n.t("report.interview.unknown_date", lang) if active else i18n.t("report.interview.stage_only", lang)
        rows.append((date.max, key, [label, *identity, str(app.get("round") or "")]))
    rows.sort(key=lambda r: (r[0], r[1]))
    return [{"key": k, "cells": c} for _d, k, c in rows]


def activities(cfg):
    """The person's own list of other things done for the search (one list for all reports), newest first."""
    items = [a for a in (cfg or {}).get("activities") or [] if isinstance(a, dict) and a.get("id") and str(a.get("text") or "").strip()]
    return sorted(items, key=lambda a: str(a.get("date") or ""), reverse=True)


def collect_other(cfg, frm, to):
    rows = []
    for a in activities(cfg):
        day = model.parse_date(str(a.get("date") or "")[:10])
        if day is not None and frm <= day <= to:
            rows.append((day, a["id"], [day.isoformat(), str(a["text"])]))
    rows.sort(key=lambda r: (r[0], r[1]))
    return [{"key": k, "cells": c} for _d, k, c in rows]


def collect_searches(runs, frm, to):
    """The searches that ran in the period (state/search_log.json lines): [{key, cells[date, adverts read, good matches]}], oldest first. A trial run (--no-history) and a line with no date are never counted."""
    rows = []
    for i, r in enumerate(runs or []):
        if not isinstance(r, dict) or r.get("trial") or r.get("paid_only"):
            continue
        day = model.parse_date(str(r.get("when") or "")[:10])
        if day is not None and frm <= day <= to:
            rows.append((str(r.get("when")), i, [day.isoformat(), str(int(r.get("read") or 0)), str(int(r.get("matches") or 0))]))
    rows.sort()
    return [{"key": f"s{i}", "cells": c} for _w, i, c in rows]


def sections(rep, apps, jobs, frm, to, cfg=None, runs=None):
    """The parts of the report that are ticked, in order: [(part, title, headings, rows as lists of text)]. Unticked parts are never in it (S32.23)."""
    from . import report_files
    lang = _output_language(cfg)
    cols, titles, _ = report_files._words(lang)
    inc = rep.get("include") or ["applications"]
    out = []
    if "applications" in inc:
        rows = [[r["cells"][c] for c in rep["columns"]] for r in collect(apps, jobs, frm, to, rep["columns"])]
        out.append(("applications", titles["applications"], headings(rep, lang=lang), rows))
    if "interviews" in inc:
        rows = [r["cells"] for r in collect_interviews(apps, jobs, frm, to, lang=lang)]
        out.append(("interviews", titles["interviews"], [cols[k] for k in ("date", "title", "employer", "round")], rows))
    if "searches" in inc:
        out.append(("searches", titles["searches"], [cols[k] for k in ("date", "read", "matches")], [r["cells"] for r in collect_searches(runs, frm, to)]))
    if "other" in inc:
        out.append(("other", titles["other"], [cols["date"], cols["what"]], [r["cells"] for r in collect_other(cfg, frm, to)]))
    return out


def undated_applications(apps, jobs):
    rows = []
    for key, app in ((apps or {}).get("applications") or {}).items():
        if _applied_day(app) is None:
            job = (jobs or {}).get(key) or {}
            rows.append({"key": key, "title": _job_text("title", app, job),
                         "employer": _job_text("employer", app, job)})
    return sorted(rows, key=lambda row: (row["title"].casefold(), row["employer"].casefold(), row["key"]))


def preview(rep, apps, jobs, today, override=None, unconfirmed=0, show=5, cfg=None, runs=None):
    """-> {from, to, count, rows (the first `show`), more, none, message, note, swapped, unconfirmed}. Redrawn on every change; an empty period says so (never an empty table)."""
    frm, to, note, swapped = period_bounds(rep, apps, today, override)
    rows = collect(apps, jobs, frm, to, rep["columns"])
    counts = {"applications": len(rows), "interviews": len(collect_interviews(apps, jobs, frm, to)), "searches": len(collect_searches(runs, frm, to)), "other": len(collect_other(cfg, frm, to))}
    included_counts = {p: counts[p] for p in (rep.get("include") or ["applications"]) if p in counts}
    parts = {p: {"title": t, "headings": h, "count": len(rs), "rows": [{"cells": c} for c in rs[:show]], "more": max(0, len(rs) - show)}
             for p, t, h, rs in sections(rep, apps, jobs, frm, to, cfg, runs) if p != "applications"}
    from .. import i18n
    lang = _output_language(cfg)
    undated = undated_applications(apps, jobs) if "applications" in rep["include"] else []
    return {"counts": counts, "included_counts": included_counts, "parts": parts, "undated": undated, "from": frm.isoformat(), "to": to.isoformat(), "count": len(rows), "rows": rows[:show], "more": max(0, len(rows) - show), "none": not rows,
            "message": i18n.t("report.output.preview_none", lang) if not rows else "", "note": note,
            "swapped": i18n.t("report.output.swapped", lang) if swapped else "", "headings": headings(rep, lang=lang),
            "unconfirmed": i18n.t("report.output.unconfirmed", lang, n=unconfirmed) if unconfirmed else ""}


def heading_lines(rep, frm, to, *, lang=None):
    from .. import i18n
    who = rep["recipient"] if rep.get("for") == "other" and rep.get("recipient") else i18n.t("report.file.for_me", lang)
    period = i18n.t("report.file.period", lang, **{"from": frm.isoformat(), "to": to.isoformat()})
    return [i18n.t("report.file.title", lang), who, period]


def _none_line(part, lang):
    from .. import i18n
    return i18n.t("report.file.summary_none", lang) if part == "applications" else i18n.t("report.file.part_none", lang)


def make_text(rep, apps, jobs, today, override=None, cfg=None, runs=None, *, with_counts=False):
    """The report as plain text for pasting: the recipient, the period, then each ticked part with its column names and one tab-separated line per item (a part with nothing says so).
    -> (text, count of items, frm, to). A report of applications only has no part titles."""
    frm, to, _n, _s = period_bounds(rep, apps, today, override)
    parts = sections(rep, apps, jobs, frm, to, cfg, runs)
    titled = (rep.get("include") or ["applications"]) != ["applications"]
    from .. import i18n
    lang = _output_language(cfg)
    lines = heading_lines(rep, frm, to, lang=lang) + [""]
    for i, (part, title, heads, rows) in enumerate(parts):
        if i:
            lines.append("")
        if titled:
            lines.append(title)
        if rows:
            lines.append("\t".join(heads))
            lines += ["\t".join(r) for r in rows]
        else:
            lines.append(_none_line(part, lang))
    lines += ["", i18n.t("report.file.footer", lang)]
    counts = {part: len(rows) for part, _, _, rows in parts}
    return "\n".join(lines), counts if with_counts else sum(counts.values()), frm, to


def file_name(rep, frm, to, ext):
    safe = "".join(ch for ch in rep["name"] if ch.isalnum() or ch in " -_").strip() or "report"
    return f"{safe} {frm.isoformat()} to {to.isoformat()}.{ext}"


def make_docx(path, rep, apps, jobs, today, override=None, cfg=None, runs=None, *, with_counts=False):
    """The report as a laid-out Word file written on this PC: title block, summary, a real table, footer (jf/tracker/report_files.py). -> (count, frm, to)."""
    from . import report_files
    lay = report_files.build(rep, apps, jobs, today, override, cfg, runs)
    report_files.write_docx(path, lay)
    frm, to, _n, _s = period_bounds(rep, apps, today, override)
    return lay["counts"] if with_counts else lay["count"], frm, to


def make_xlsx(path, rep, apps, jobs, today, override=None, cfg=None, runs=None, *, with_counts=False):
    """The spreadsheet, written on this PC with no extra library: the same table with a frozen heading row, widths, filters, real dates and links. -> (count, frm, to)."""
    from . import report_files
    lay = report_files.build(rep, apps, jobs, today, override, cfg, runs)
    report_files.write_xlsx(path, lay)
    frm, to, _n, _s = period_bounds(rep, apps, today, override)
    return lay["counts"] if with_counts else lay["count"], frm, to


def make_pdf(path, rep, apps, jobs, today, override=None, converter=None, cfg=None, runs=None, *, with_counts=False):
    """The PDF: the Word file turned into a PDF by `converter(docx, pdf)` (the CV's, handed in by the app layer: this package does not import it). -> (count, frm, to) or raises ValueError('what why')."""
    if converter is None:
        raise ValueError("The PDF could not be made. No converter is available.")
    import os
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        docx = os.path.join(td, "r.docx")
        n, frm, to = make_docx(docx, rep, apps, jobs, today, override, cfg, runs, with_counts=with_counts)
        out = converter(docx, path)
        if not out.get("ok"):
            raise ValueError(f"{out.get('what') or 'The PDF could not be made.'} {out.get('why') or ''}".strip())
    return n, frm, to


_MAKERS = {"docx": make_docx, "xlsx": make_xlsx, "pdf": make_pdf}


# ------------------------------------------------------------------------------------------------ past reports (E18)
def log_made(cfg, rep, count, frm, to, fmt, file=None, now=None, *, counts=None):
    """-> new cfg: `last_made` set on the report and one `reports_made[]` row added (a record only)."""
    now = now or datetime.now()
    new = copy.deepcopy(cfg or {})
    for r in new.get("reports") or []:
        if r.get("id") == rep["id"]:
            r["last_made"] = now.isoformat(timespec="seconds")
            r["last_from"] = frm.isoformat()
    made = list(new.get("reports_made") or [])
    made.insert(0, {"report_id": rep["id"], "name": rep["name"], "recipient": rep.get("recipient") or "", "made_at": now.isoformat(timespec="seconds"), "from": frm.isoformat(),
                    "to": to.isoformat(), "count": count, "format": fmt, "file_name": file})
    if counts is not None:
        made[0]["counts"] = dict(counts)
    new["reports_made"] = made
    return new


def downloads_dir():
    """Where a browser puts a downloaded report by default (NOT VERIFIED for every browser: the person may have changed it)."""
    return Path.home() / "Downloads"


def _file_key(row):
    return str(row.get("file_name") or "").casefold()


def _available_file_name(cfg, name):
    """Choose a distinct basename against report history and files already in Downloads."""
    used = {_file_key(row) for row in (cfg or {}).get("reports_made") or [] if isinstance(row, dict)}
    downloads = downloads_dir()
    stem, suffix = name.rsplit(".", 1)
    number = 1
    candidate = name
    while candidate.casefold() in used or (downloads / candidate).exists():
        number += 1
        candidate = f"{stem} ({number}).{suffix}"
    return candidate


def _open_file(path):
    from jf import launch
    launch.open_file(path)


def _file_in_downloads(row):
    name = Path(str((row or {}).get("file_name") or "")).name
    if not name or name != str(row.get("file_name")):
        return None
    p = downloads_dir() / name
    return p if p.is_file() else None


def _with_files(rows, limit=None):
    """Mark files still in Downloads whose basename identifies just one history row."""
    counts = Counter(_file_key(row) for row in rows)
    shown = []
    for row in rows[:limit]:
        key = _file_key(row)
        if key and counts[key] > 1:
            shown.append(dict(row, file_here=False, file_ambiguous=True))
        else:
            shown.append(dict(row, file_here=_file_in_downloads(row) is not None))
    return shown


def open_past(cfg, made_at, file_name=None):
    """Open only the uniquely selected history file stored in Downloads (S32.22)."""
    history = past(cfg)
    matches = [row for row in history if str(row.get("made_at")) == made_at
               and (file_name is None or row.get("file_name") == file_name)]
    p = None
    if len(matches) == 1:
        key = _file_key(matches[0])
        if key and sum(_file_key(row) == key for row in history) == 1:
            p = _file_in_downloads(matches[0])
    if p is None:
        return {"ok": False, "code": "gone", "message": MESSAGES["gone"]}
    try:
        _open_file(p)
    except (OSError, AttributeError):
        return {"ok": False, "code": "gone", "message": MESSAGES["gone"]}
    return {"ok": True}


def migrate_legacy(cfg, marks):
    """S32.4 (DATA-MODELS M1h): the old Settings > Reminders line (marks.json `pref:report` {to, day}) becomes one report, once: recipient as typed, due day (20 when the
    old day is missing or out of range), the seven default columns. marks.json is only read. -> the new cfg, or None when there is nothing to do (no old setting with a name,
    reports already exist, or a migration was already done, even if the person deleted the report later)."""
    old = (marks or {}).get("pref:report") if isinstance(marks, dict) else None
    to = str((old or {}).get("to") or "").strip()[:80] if isinstance(old, dict) else ""
    if not to or _reports(cfg) or (cfg or {}).get("reports_migrated"):
        return None
    day = old.get("day")
    day = day if isinstance(day, int) and not isinstance(day, bool) and 1 <= day <= 28 else 20
    rep = new_report("other", to)
    rep["name"] = _default_name(rep)
    rep["due"] = {"kind": "month_day", "value": day}
    new = dict(cfg or {})
    new["reports"] = [rep]
    new["reports_migrated"] = True
    return new


def past(cfg, limit=None):
    """Newest first; the record stays when a report is deleted."""
    rows = sorted([m for m in (cfg or {}).get("reports_made") or [] if isinstance(m, dict)], key=lambda m: m.get("made_at") or "", reverse=True)
    return rows[:limit] if limit else rows


def due_phrase(rep, today):
    """'Due today' / 'Overdue since {date}' / 'Due in {n} days' / 'Due: not set' for the list. None-set reports are never due."""
    due = rep.get("due")
    if not isinstance(due, dict) or due.get("kind") not in ("month_day", "week_day") or not isinstance(due.get("value"), int):
        return "not set"
    if due["kind"] == "week_day":
        ahead = (due["value"] - today.weekday()) % 7
        return "today" if ahead == 0 else f"in {ahead} days"
    prev, nxt = _due_around(rep, today)
    if nxt == today:
        return "today"
    if prev is not None and prev < today and (prev.year, prev.month) == (today.year, today.month) and not _settled(rep, prev, today):
        return f"overdue since {prev.isoformat()}"
    return f"in {(nxt - today).days} days"


def _settled(rep, due_day, today):
    """True when the report was made on or after that due day, or was only added after it (a report cannot be overdue for a day before it existed). A `created` later than today is ignored."""
    made, created = _made_at(rep), _made_at({"last_made": rep.get("created")})
    return (made is not None and made.date() >= due_day) or (created is not None and due_day <= created.date() <= today)


def due_info(rep, today):
    """The due state as data for the list row: (state 'none'|'today'|'in'|'overdue', n days, the due date)."""
    p = due_phrase(rep, today)
    if p == "not set":
        return "none", 0, ""
    if p == "today":
        return "today", 0, today.isoformat()
    if p.startswith("in "):
        n = int(p.split()[1])
        return "in", n, (today + model.timedelta(days=n)).isoformat()
    d = date.fromisoformat(p.split()[-1])
    return "overdue", (today - d).days, d.isoformat()


def _clamp_day(y, m, d):
    last = 31 if m in (1, 3, 5, 7, 8, 10, 12) else 30 if m in (4, 6, 9, 11) else (29 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 28)
    return date(y, m, min(d, last))


def _due_around(rep, today):
    """-> (the latest due date before today or None, the first due date from today on or None). A 31st falls on the last day of a short month; a weekly day every 7 days."""
    due = rep.get("due")
    if not isinstance(due, dict) or not isinstance(due.get("value"), int) or isinstance(due.get("value"), bool):
        return None, None
    v = due["value"]
    if due.get("kind") == "week_day" and 0 <= v <= 6:
        return today - model.timedelta(days=(today.weekday() - v) % 7 or 7), today + model.timedelta(days=(v - today.weekday()) % 7)
    if due.get("kind") != "month_day" or not 1 <= v <= 31:
        return None, None
    this = _clamp_day(today.year, today.month, v)
    nxt_m = (today.year + (today.month == 12), today.month % 12 + 1)
    prv_m = (today.year - (today.month == 1), (today.month - 2) % 12 + 1)
    if this >= today:
        return _clamp_day(*prv_m, v), this
    return this, _clamp_day(*nxt_m, v)


def next_due(rep, today):
    """The next day this report is due (today counts), or None when no day is set."""
    return _due_around(rep, today)[1]


def remind_phrase(rep):
    """'No reminder' / 'On the day, at 08:30' / '1 day before' / '2 days before, at 09:00' (the closed summary of 'When and what goes in')."""
    r = rep.get("remind")
    w = _deck_now()
    if not isinstance(r, dict):
        return w["remind_none"]
    d, t = r.get("days") or 0, r.get("time") or ""
    head = w["remind_day"] if d == 0 else w["remind_before_one"].format(n=d) if d == 1 else w["remind_before_n"].format(n=d)
    return head + (w["remind_at"].format(time=t) if t else "")


def _remind_start(rep, due_day):
    r = rep.get("remind") if isinstance(rep.get("remind"), dict) else {}
    t = str(r.get("time") or "")
    hh, mm = (int(t[:2]), int(t[3:5])) if len(t) == 5 else (0, 0)
    return datetime.combine(due_day - model.timedelta(days=int(r.get("days") or 0)), dtime(hh, mm))


def _made_at(rep):
    try:
        return datetime.fromisoformat(str(rep.get("last_made")))
    except (TypeError, ValueError):
        return None


def bell_rows(cfg, now):
    """The reports to show in the bell and the due banner (S32.9, E17) at `now`: one row per report with a due day whose reminder time has come and that has not been made since then.
    [{id, name, state 'in'|'today'|'overdue', due_date, urgent, text}]. Overdue ones stay until the report is made. A report with no due day is never in it."""
    out = []
    today = now.date()
    for rep in _reports(cfg):
        prev, nxt = _due_around(rep, today)
        made = _made_at(rep)
        base = made or _made_at({"last_made": rep.get("created")})        # an overdue past due day is only raised for a report that already existed then
        for d, past_ in ((prev, True), (nxt, False)):
            if d is None or (past_ and d >= today):
                continue
            if rep.get("skipped") == d.isoformat():                      # S32.19: 'Not this time' hides this due day only
                continue
            start = _remind_start(rep, d)
            if now < start or (made is not None and made >= start) or (past_ and (base is None or base >= start)):
                continue
            state = "overdue" if d < today else "today" if d == today else "in"
            when = {"overdue": f"overdue since {d.isoformat()}", "today": "due today", "in": f"due {d.isoformat()}"}[state]
            out.append({"id": rep["id"], "name": rep["name"], "state": state, "due_date": d.isoformat(), "urgent": state != "in" or (d - today).days <= 1, "text": f"{rep['name']}: {when}"})
            break
    return out


def _valid_bound_application(row, key):
    return isinstance(row, dict) and row.get("job_key") == key and row.get("state") in model.STATES


def confirmation_targets(marks, apps):
    """A reviewed event points to one surviving application after a completed confirmation."""
    targets = {}
    for mark in marks.values():
        journals = mark.get("_mail_confirmations") if isinstance(mark, dict) else None
        if not isinstance(journals, dict):
            continue
        for event_id, entry in journals.items():
            if not isinstance(event_id, str) or not event_id:
                continue
            # A present but incomplete journal must not fall back to a guessed association.
            choices = targets.setdefault(event_id, set())
            if not isinstance(entry, dict) or entry.get("source_event_id") != event_id:
                continue
            target = entry.get("job_key")
            if not isinstance(target, str) or not target or entry.get("undone", False) is not False:
                continue
            snapshot = entry.get("after_app")
            current = apps.get(target)
            if (_valid_bound_application(snapshot, target)
                    and _valid_bound_application(current, target)):
                choices.add(target)
    return {event: next(iter(choices)) if len(choices) == 1 else None
            for event, choices in targets.items()}


def unconfirmed_count(events, marks, apps, frm, to):
    """Job e-mails dated in the period that suggest an application not yet confirmed: an 'applied' e-mail, not a duplicate, not set aside by the person, whose job is not already an application.
    These are never rows of the report (S32.17)."""
    n = 0
    marks = marks or {}
    have = (apps or {}).get("applications") or {}
    bindings = confirmation_targets(marks, have)
    for e in events or []:
        if not isinstance(e, dict) or e.get("same_as") or e.get("kind") != "applied":
            continue
        d = model.parse_date(str(e.get("date") or "")[:10])
        if d is None or not (frm <= d <= to):
            continue
        event_id = str(e.get("id") or "")
        legacy_key = "mail:" + event_id
        legacy_mark = marks.get(legacy_key) or {}
        if legacy_mark.get("ignored"):
            continue
        if event_id in bindings:
            # The journal is authoritative even when the scan still suggests an applied job.
            if not bindings[event_id]:
                n += 1
            continue
        if event_id and (legacy_key in have or legacy_mark.get("applied")):
            continue
        key = e.get("job_key") or ""
        if key and (key in have or (marks.get(key) or {}).get("applied")):
            continue
        n += 1
    return n


# ------------------------------------------------------------------------------------------------ the page's calls
def _answer_list(cfg, today):
    reps = sorted(_reports(cfg), key=lambda r: (_due_sort(r, today), str(r.get("name") or "").lower()))
    def row(r):
        st, n, d = due_info(r, today)
        return dict(r, remind_phrase=remind_phrase(r), due_phrase=due_phrase(r, today), due_state=st, due_n=n, due_date=d, made=r.get("last_made"), skipped=_skipped_mark(r, today))
    history = past(cfg)
    return {"ok": True, "reports": [row(r) for r in reps], "past": _with_files(history, 5), "past_total": len(history), "limit": MAX_REPORTS, "columns": COLUMN_LABELS, "activities": activities(cfg), "copy": copy_deck()}


def _skipped_mark(rep, today):
    """The due day that 'Not this time' hid, while it is still the last or the next due day; else None (the row says 'Skipped {date}')."""
    s = rep.get("skipped")
    if not s:
        return None
    prev, nxt = _due_around(rep, today)
    return s if s in {d.isoformat() for d in (prev, nxt) if d is not None} else None


def _skip(cfg, rep, on, today, now):
    """S32.19: hide this report's due row until its next due day (`skip`), or bring it back (`unskip`). Never sets last_made. -> (answer, new cfg)."""
    if on:
        row = next((x for x in bell_rows(cfg, now) if x["id"] == rep["id"]), None)
        if row is None:
            return {"ok": False, "message": MESSAGES["not_due"]}, None
        value = row["due_date"]
        after = _due_around(rep, model.parse_date(value) + timedelta(days=1))[1]
    else:
        value, after = None, None
    new = dict(cfg or {})
    new["reports"] = [dict(r, skipped=value) if r.get("id") == rep["id"] else r for r in _reports(cfg)]
    return dict(_answer_list(new, today), skipped={"id": rep["id"], "name": rep["name"], "until": after.isoformat() if after else ""}, until=after.isoformat() if after else "", selected=rep["id"]), new


def _due_sort(rep, today):
    p = due_phrase(rep, today)
    return 0 if p == "today" or p.startswith("overdue") else 1 if p != "not set" else 2


def suggestions_from_packs(packs):
    """Names (and the columns that recipient asks for) a country's data OFFERS for the recipient field, for the countries the person has a place in: [{id, name, country, columns, column_names}].
    A pack's `employment_service.report_suggestions[]` is read as it is; the old flag `unemployment_report` is read as one suggestion with no columns. Never filled in for the person (D-26)."""
    out, seen = [], set()
    for pack in (packs or {}).values():
        es = (pack or {}).get("employment_service") or {}
        code, country = str(pack.get("code") or ""), (pack.get("names") or [""])[0]
        items = [s for s in es.get("report_suggestions") or [] if isinstance(s, dict) and s.get("id") and s.get("name")]
        if not items and es.get("unemployment_report") and es.get("name"):
            items = [{"id": f"{code}-legacy", "name": es["name"]}]
        for s in items:
            if s["id"] not in seen:
                seen.add(s["id"])
                out.append({"id": s["id"], "name": s["name"], "country": country, "columns": s.get("columns") or None, "column_names": s.get("column_names") or {}})
    return out


def call(action, b, cfg, apps, jobs, today, suggestions=None, now=None, **kw):
    """The page's one entry (see _call); the answers that carry the list also carry the country suggestions for the recipient field."""
    ans, new = _call(action, b, cfg, apps, jobs, today, now=now or datetime.combine(today, datetime.now().time()), **kw)
    if isinstance(ans, dict) and "reports" in ans:
        ans["suggestions"] = list(suggestions or [])
        ans["banner"] = bell_rows(new if new is not None else cfg, now or datetime.combine(today, datetime.now().time()))
    if action == "bell":
        ans = {"ok": True, "reports": len(_reports(cfg)), "rows": bell_rows(cfg, now or datetime.combine(today, datetime.now().time()))}
    return ans, new


def _made_answer(cfg, rep, counts, frm, to, fmt, *, name=None, **payload):
    from .. import pack_copy
    deck = pack_copy.load("report_copy", pack_copy.lang_of(cfg))
    n = sum(counts.values())
    unit = "past_count" if counts.keys() == {"applications"} else "past_items"
    amount = deck[unit + ("_one" if n == 1 else "")].format(n=n)
    message = (deck["receipt_file"].format(file=name, count=amount) if name else
               deck["receipt_copy"].format(count=amount, recipient=rep["recipient"] or deck["receipt_you"]))
    return (dict(payload, ok=True, count=n, counts=counts, format=fmt, message=message),
            log_made(cfg, rep, n, frm, to, fmt, file=name, counts=counts))


def _call(action, b, cfg, apps, jobs, today, unconfirmed=0, trash_add=None, mail=None, trash_take=None, pdf_converter=None, runs=None, now=None):
    """The page's one entry: -> (answer dict, new cfg or None). Actions: list, add, update, delete, restore, preview, make, past. `mail` = (job e-mail events, marks) for the unconfirmed line. Every refusal is {ok: False, message}; nothing is sent anywhere.
    `make` with format text gives {text}; with docx gives {file_name, b64} (the browser saves it); xlsx and pdf are not built yet and say so. Each make is recorded."""
    try:
        if action == "overview":
            from . import report_overview
            return report_overview.build(b.get("period"), apps or {}, jobs or {}, cfg, runs, mail), None
        if action == "list":
            return _answer_list(cfg, today), None
        if action == "bell":
            return {"ok": True}, None
        if action == "past":
            return {"ok": True, "past": _with_files(past(cfg))}, None
        if action == "open_past":
            return open_past(cfg, str(b.get("made_at") or ""), b.get("file_name")), None
        if action == "add":
            new, rep = add(cfg, **(b.get("fields") or {}))
            return dict(_answer_list(new, today), selected=rep["id"]), new
        if action in ("activity_add", "activity_update", "activity_remove"):
            return _activity(action, b, cfg, today, trash_add)
        rid = str(b.get("id") or "")
        if action == "restore":
            return _restore(cfg, b, today, trash_take, trash_add)
        rep = next((r for r in _reports(cfg) if r.get("id") == rid), None)
        if rep is None:
            return {"ok": False, "message": MESSAGES["missing"]}, None
        if action in ("skip", "unskip"):
            return _skip(cfg, rep, action == "skip", today, now)
        if action == "update":
            new, rep = update(cfg, rid, **(b.get("fields") or {}))
            return dict(_answer_list(new, today), selected=rid), new
        if action == "delete":
            new, gone = delete(cfg, rid)
            tid = trash_add("report", gone["name"] or _default_name(gone), {"file": "config.json", "path": "reports", "index": 0}, gone) if trash_add else None
            return dict(_answer_list(new, today), deleted=gone["name"], trash_id=tid), new
        override = _override(b)
        if action == "preview":
            if mail is not None:
                frm, to, _n, _s = period_bounds(rep, apps, today, override)
                unconfirmed = unconfirmed_count(mail[0], mail[1], apps, frm, to)
            return dict(preview(rep, apps, jobs, today, override, unconfirmed, cfg=cfg, runs=runs), ok=True, unconfirmed_n=unconfirmed), None
        if action == "make":
            fmt = str(b.get("format") or rep["format"])
            if fmt == "print":
                fmt = "pdf"
            if fmt not in MAKEABLE:
                return {"ok": False, "message": MESSAGES["format"]}, None
            if rep["for"] == "other" and not str(rep.get("recipient") or "").strip():
                return {"ok": False, "message": MESSAGES["recipient_empty"], "field": "recipient"}, None
            if fmt == "text":
                text, counts, frm, to = make_text(rep, apps, jobs, today, override, cfg, runs, with_counts=True)
                return _made_answer(cfg, rep, counts, frm, to, fmt, text=text)
            import base64
            import os
            import tempfile
            frm, to, _n, _s = period_bounds(rep, apps, today, override)
            name = _available_file_name(cfg, file_name(rep, frm, to, fmt))
            with tempfile.TemporaryDirectory() as td:
                path = os.path.join(td, "r." + fmt)
                try:
                    counts, frm, to = _MAKERS[fmt](path, rep, apps, jobs, today, override, cfg=cfg, runs=runs, with_counts=True,
                                                   **({"converter": pdf_converter} if fmt == "pdf" else {}))
                except ValueError as e:                  # the converter could not make it: say so, offer the text, record nothing
                    return {"ok": False, "message": str(e), "button": "text"}, None
                with open(path, "rb") as fh:
                    data = fh.read()
            return _made_answer(cfg, rep, counts, frm, to, fmt, name=name, file_name=name, b64=base64.b64encode(data).decode("ascii"))
        return {"ok": False, "message": "Unknown action."}, None
    except ValueError as e:
        return dict({"ok": False, "message": str(e)}, **({"field": e.field} if isinstance(e, FieldError) else {})), None


def _activity(action, b, cfg, today, trash_add):
    """Other activity I added (E19): one list for all reports. Empty or over-long text is refused with a sentence; the date defaults to today; Remove goes to the trash."""
    items = [dict(a) for a in (cfg or {}).get("activities") or [] if isinstance(a, dict)]
    new = dict(cfg or {})
    if action == "activity_remove":
        gone = next((a for a in items if a.get("id") == b.get("id")), None)
        if gone is None:
            return {"ok": False, "message": MESSAGES["missing"]}, None
        tid = trash_add("activity", gone.get("text", ""), {"file": "config.json", "path": "activities", "index": 0}, gone) if trash_add else None
        new["activities"] = [a for a in items if a.get("id") != gone["id"]]
        return dict(_answer_list(new, today), trash_id=tid), new
    text = str(b.get("text") or "").strip()
    if not text:
        return {"ok": False, "message": MESSAGES["activity_empty"]}, None
    if len(text) > MAX_ACTIVITY:
        return {"ok": False, "message": MESSAGES["activity_long"]}, None
    day = model.parse_date(str(b.get("date") or "")[:10]) or today
    if action == "activity_add":
        items.insert(0, {"id": model.new_id("ac"), "date": day.isoformat(), "text": text})
    else:
        hit = next((a for a in items if a.get("id") == b.get("id")), None)
        if hit is None:
            return {"ok": False, "message": MESSAGES["missing"]}, None
        hit.update(text=text, date=day.isoformat())
    new["activities"] = items
    return _answer_list(new, today), new


def _restore(cfg, b, today, trash_take, trash_add=None):
    """Undo of Delete: the report goes back at the top of the list, as it was, and leaves the trash."""
    item = trash_take(str(b.get("trash_id") or "")) if trash_take else None
    gone = (item or {}).get("payload")
    if not isinstance(gone, dict) or not gone.get("id"):
        return {"ok": False, "message": MESSAGES["missing"]}, None
    new = dict(cfg or {})
    if (item or {}).get("kind") not in ("report", "activity"):
        if item and trash_add:
            trash_add(item.get("kind", ""), item.get("label", ""), item.get("home") or {}, item.get("payload"))    # not ours: it goes back where it was
        return {"ok": False, "message": MESSAGES["missing"]}, None
    if (item or {}).get("kind") == "activity":
        new["activities"] = [gone] + [a for a in (cfg or {}).get("activities") or [] if a.get("id") != gone["id"]]
        return _answer_list(new, today), new
    new["reports"] = [gone] + [r for r in _reports(cfg) if r.get("id") != gone["id"]]
    return dict(_answer_list(new, today), selected=gone["id"]), new


def _override(b):
    o = b.get("period")
    if isinstance(o, dict):
        a, c = model.parse_date(o.get("from")), model.parse_date(o.get("to"))
        if a and c:
            return a, c
    return None
