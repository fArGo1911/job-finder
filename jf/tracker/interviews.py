"""Interview dates on an application (DATA-MODELS section 3, rev 2; S14 E6): set, move, cancel, done, and a calendar file.

BUILT: no library is needed for four fields and one small text format. Nothing is deleted: moving keeps every old date in
`moves`, cancelling only changes `status`. The calendar file is made on request from the date, round, kind and employer
name only and nothing about it is stored (the person's own calendar does the reminding; Job Finder sends nothing)."""
from datetime import timedelta

from . import lifecycle, model


def _find(app, iv_id):
    for iv in app.get("interviews") or []:
        if iv.get("id") == iv_id:
            return iv
    raise KeyError(iv_id)


def set_interview(app, *, at, kind="video", round=None, with_=(), now):
    """Book an interview. `at` and `now` are datetimes. The application moves to 'interviewing' (round n) in its history,
    by the user, unless it already is on that round. A closed application is refused (reopen it first)."""
    if kind not in model.KINDS:
        raise ValueError(f"unknown kind {kind!r}")
    if not lifecycle.is_open(app) or app.get("state") == "offer":
        raise ValueError("this application is not waiting for an interview")
    live = [i for i in app.get("interviews") or [] if i.get("status") != "cancelled"]
    rnd = round if round is not None else max([i.get("round") or 0 for i in live] + [0]) + 1
    earlier = [i for i in live if (i.get("round") or 0) < rnd and i.get("at")]
    if earlier and model.iso(at) <= max(i["at"] for i in earlier):          # a later round is dated after the one before it (R62-11)
        raise model.Refused("date_order", "a later round must be after the earlier one")
    iv = {"id": model.new_id("iv"), "round": rnd, "at": model.iso(at), "kind": kind, "with": list(with_),
          "status": "booked", "moves": [], "prep": [], "ask": [], "stories": {}, "debrief": ""}
    app.setdefault("interviews", []).append(iv)
    if not (app.get("state") == "interviewing" and app.get("round") == rnd):
        lifecycle.change_state(app, "interviewing", by="user", at=now, round=rnd)
    return iv


def move_interview(app, iv_id, new_at, *, now):
    """Every old date stays in moves[]; `at` is the latest."""
    iv = _find(app, iv_id)
    if iv["status"] in ("cancelled", "done"):
        raise ValueError("a cancelled or finished interview cannot be moved")
    iv["moves"].append({"from": iv["at"], "to": model.iso(new_at), "at": model.iso(now)})
    iv["at"], iv["status"] = model.iso(new_at), "moved"
    return iv


def cancel_interview(app, iv_id):
    iv = _find(app, iv_id)
    iv["status"] = "cancelled"
    return iv


def mark_done(app, iv_id):
    iv = _find(app, iv_id)
    if iv["status"] == "cancelled":
        raise ValueError("a cancelled interview cannot be done")
    iv["status"] = "done"
    return iv


def coming_up(apps, now, within_days=None):
    """Interviews still to happen (booked or moved, today or later), soonest first: [(application, interview)]."""
    out = []
    for a in (apps.get("applications") or {}).values():
        if a.get("state") not in model.OPEN_STATES:
            continue
        for iv in a.get("interviews") or []:
            d = model.parse_dt(iv.get("at"))
            if iv.get("status") in ("booked", "moved") and d and d.date() >= now.date():
                if within_days is None or d <= now + timedelta(days=within_days):
                    out.append((d, a, iv))
    return [(a, iv) for _, a, iv in sorted(out, key=lambda x: (x[0], x[1].get("job_key", "")))]


def to_debrief(apps, now):
    """Interviews whose day has passed with no debrief yet ('How did it go?'): [(application, interview)]."""
    out = []
    for a in (apps.get("applications") or {}).values():
        for iv in a.get("interviews") or []:
            d = model.parse_dt(iv.get("at"))
            if iv.get("status") in ("booked", "moved", "done") and d and d.date() < now.date() and not (iv.get("debrief") or "").strip():
                out.append((d, a, iv))
    return [(a, iv) for _, a, iv in sorted(out, key=lambda x: x[0])]


def _esc(text):
    return str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def calendar_text(app, iv_id, employer, hours=1, role="", where="", stamp=None):
    """A one-event .ics for the interview, from the date, time, round, kind, role, employer and the person's own 'where or link' only (no people, no notes, no CV text: S15.4).
    A date with no time (midnight) is an all-day event. With a role the title is '{role}, {employer}, round {r}, {kind}'."""
    iv = _find(app, iv_id)
    start = model.parse_dt(iv["at"])
    kind = iv["kind"].replace("_", " ")
    rnd = iv.get("round") or 1
    allday = (start.hour, start.minute, start.second) == (0, 0, 0)
    summary = f"{role}, {employer}, round {rnd}, {kind}" if role else f"Interview round {rnd}: {employer} ({kind})"
    f = "%Y%m%dT%H%M%S"
    stamp = (stamp or start).strftime(f)
    if allday:
        when = [f"DTSTART;VALUE=DATE:{start.strftime('%Y%m%d')}", f"DTEND;VALUE=DATE:{(start + timedelta(days=1)).strftime('%Y%m%d')}"]
    else:
        when = [f"DTSTART:{start.strftime(f)}", f"DTEND:{(start + timedelta(hours=hours)).strftime(f)}"]
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Job Finder//Interview//EN", "BEGIN:VEVENT", f"UID:{iv['id']}@jobfinder.local", f"DTSTAMP:{stamp}"] + when + [f"SUMMARY:{_esc(summary)}"]
    if str(where or "").strip():
        lines.append(f"LOCATION:{_esc(' '.join(str(where).split())[:200])}")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"


def calendar_name(app, iv_id, employer):
    """{employer}-round-{r}-{date}.ics, only letters, digits and dashes (a file name that is safe on every system)."""
    import re
    iv = _find(app, iv_id)
    start = model.parse_dt(iv["at"])
    emp = re.sub(r"[^\w]+", "-", str(employer or "interview"), flags=re.UNICODE).strip("-")[:40] or "interview"
    return f"{emp}-round-{iv.get('round') or 1}-{start.strftime('%Y-%m-%d')}.ics"


def set_felt(app, iv_id, word):
    """'In a word' (S68 E9): one of model.FELT stored on the interview; the same word again clears it. -> the word now stored, or None."""
    iv = _find(app, iv_id)
    if word not in model.FELT:
        raise ValueError("choose one of the four words")
    iv["felt"] = None if iv.get("felt") == word else word
    return iv["felt"]
