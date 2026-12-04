"""Read-only Follow up activity for a report period."""

from . import model, reports


def build(period, apps, jobs, cfg, runs, mail):
    """Use the report rows for dated activity, then add mail review status from durable evidence."""
    period = period if isinstance(period, dict) else {}
    first, last = model.parse_date(period.get("from")), model.parse_date(period.get("to"))
    if first is None or last is None or first > last:
        return {"ok": False, "code": "period"}
    columns = ["date_applied", "title", "employer"]
    applications = reports.collect(apps, jobs, first, last, columns)
    interviews = reports.collect_interviews(apps, jobs, first, last, lang="en-GB")
    events, marks = mail or ([], {})
    received = _messages(events, marks or {}, apps.get("applications") or {}, jobs, first, last)
    rows = {
        "applications": applications,
        "received": received,
        "pending": [row for row in received if row["status"] == "pending"],
        "interviews": [row for row in interviews if model.parse_date(row["cells"][0])],
        "searches": reports.collect_searches(runs, first, last),
        "other": reports.collect_other(cfg, first, last),
        "undated": reports.undated_applications(apps, jobs),
    }
    return {"ok": True, "from": first.isoformat(), "to": last.isoformat(),
            "counts": {key: len(group) for key, group in rows.items()}, "rows": rows}


def _messages(events, marks, apps, jobs, first, last):
    bindings = reports.confirmation_targets(marks, apps)
    known = set()
    rows = []
    for event in events or []:
        if not isinstance(event, dict):
            continue
        event_id = event.get("id")
        day = model.parse_date(str(event.get("date") or "")[:10])
        if not isinstance(event_id, str) or not event_id or event_id in known or day is None or not first <= day <= last:
            continue
        known.add(event_id)
        legacy = "mail:" + event_id
        mark = marks.get(legacy)
        if isinstance(mark, dict) and mark.get("ignored"):
            continue
        target = bindings.get(event_id)
        if event_id not in bindings and not event.get("same_as") and legacy in apps:
            target = legacy
        status = "confirmed" if target else "duplicate" if event.get("same_as") else "pending"
        row = {"id": event_id, "date": day.isoformat(), "title": event.get("title") or "",
               "employer": event.get("employer") or "", "subject": event.get("subject") or "",
               "status": status, "application_key": target}
        if target:
            app, listing = apps[target], jobs.get(target) or {}
            applied = model.application_day(app)
            cv = app.get("cv_sent")
            row.update(application_title=reports._job_text("title", app, listing),
                       application_employer=reports._job_text("employer", app, listing),
                       application_date=applied.isoformat() if applied else None,
                       cv_label=(cv.get("label") or "") if isinstance(cv, dict) else cv or "")
        rows.append(row)
    return sorted(rows, key=lambda row: (row["date"], row["id"]), reverse=True)
