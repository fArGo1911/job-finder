"""Outcome tracking, backend (P5.6; S20 E11 'Your results by CV and angle'; DATA-MODELS section 3 `outcome`).

BUILT: counting is a few dozen lines over the tracker's own history. How far each application got is read from its history
(and the user's own `outcome`, which only ever adds: offer or accepted = got an offer, rejected = heard back, nothing =
no reply). The table is hidden below 20 applications ("Small numbers prove little"). Nothing here is a recommendation:
it counts and links, the user decides what to change. Screen: S20 More numbers, built later by the R.2 lane."""
from .. import bank as _bank
from . import lifecycle, model

MIN_APPLICATIONS = 20
_HEARD = {"screening", "interviewing", "offer", "accepted", "declined_by_me", "rejected"}
_INTERVIEW = {"interviewing", "offer", "accepted"}
_OFFER = {"offer", "accepted"}
NOT_RECORDED = "Not recorded"


def set_outcome(app, outcome):
    """The user's own word on how it ended: None, offer, accepted, rejected or nothing."""
    if outcome not in model.OUTCOMES:
        raise ValueError(f"unknown outcome {outcome!r}")
    app["outcome"] = outcome


def reached(app):
    """-> the furthest step this application reached, as flags {heard, interview, offer}. Interviews that were booked and
    not cancelled count as an interview even when the state was changed later (e.g. rejected after round 1)."""
    seen = {e.get("state") for e in app.get("history") or []} | {app.get("state")}
    o = app.get("outcome")
    heard = bool(seen & _HEARD) or o in ("offer", "accepted", "rejected")
    interview = bool(seen & _INTERVIEW) or any(i.get("status") != "cancelled" for i in app.get("interviews") or [])
    offer = bool(seen & _OFFER) or o in ("offer", "accepted") or bool(app.get("offer"))
    return {"heard": heard or interview or offer, "interview": interview or offer, "offer": offer}


def results_by_cv_and_angle(apps):
    """The S20 E11 table as data: {"shown": bool, "n": applications, "min": 20, "rows": [...]}. Each row has `cv` (label or
    None), `angle` (or None), counts applied / heard / interview / offer / nothing_yet, and `ids` (the application ids behind
    each count, so every cell can link to them). Applications with neither CV label nor angle form the 'Not recorded' row."""
    items = (apps.get("applications") or {})
    n = len(items)
    out = {"shown": n >= MIN_APPLICATIONS, "n": n, "min": MIN_APPLICATIONS, "rows": []}
    if not out["shown"]:
        return out
    rows = {}
    for key in sorted(items):
        a = items[key]
        sent = a.get("cv_sent") if isinstance(a.get("cv_sent"), dict) else {}
        cv = (sent.get("label") or None) if sent.get("confirmed") is True else None      # AZ-6.F20: only the CV you said you sent; a guess counts as not recorded
        angle = ((a.get("cv_sent") or {}).get("angle") or None)
        rk = (cv, angle) if (cv or angle) else (NOT_RECORDED, None)
        r = rows.setdefault(rk, {"cv": None if rk[0] == NOT_RECORDED else cv, "angle": angle, "recorded": rk[0] != NOT_RECORDED,
                                 "ids": {"applied": [], "heard": [], "interview": [], "offer": [], "nothing_yet": []}})
        f = reached(a)
        r["ids"]["applied"].append(key)
        for name in ("heard", "interview", "offer"):
            if f[name]:
                r["ids"][name].append(key)
        if not f["heard"]:
            r["ids"]["nothing_yet"].append(key)
    for r in rows.values():
        r.update({k: len(v) for k, v in r["ids"].items()})
    out["rows"] = sorted(rows.values(), key=lambda r: (not r["recorded"], str(r["cv"]), str(r["angle"])))
    return out


def funnel(apps):
    """Plain totals for the Statistics numbers: applied, heard back, interview, offer, nothing yet, with the ids behind each."""
    ids = {"applied": [], "heard": [], "interview": [], "offer": [], "nothing_yet": []}
    for key, a in sorted((apps.get("applications") or {}).items()):
        f = reached(a)
        ids["applied"].append(key)
        for name in ("heard", "interview", "offer"):
            if f[name]:
                ids[name].append(key)
        if not f["heard"]:
            ids["nothing_yet"].append(key)
    return {**{k: len(v) for k, v in ids.items()}, "ids": ids}


# what the user can say happened, per job: kind -> (state it moves to, or None for no move; the `outcome` word, or None)
_KINDS = {"applied": (None, None), "interview": ("interviewing", None), "offer": ("offer", "offer"),
          "rejected": ("rejected", "rejected"), "no_answer": ("closed_no_reply", "nothing")}


def record(app, kind, *, at, by="user"):
    """Record what happened to one job: applied, interview, offer, rejected or no_answer. It adds one dated history entry
    (who said so, `by`) and sets the user's `outcome` word where there is one. 'applied' changes nothing: the job already is."""
    if kind not in _KINDS:
        raise ValueError(f"unknown outcome kind {kind!r}")
    state, word = _KINDS[kind]
    if state and _moves_forward(app.get("state"), state):
        lifecycle.change_state(app, state, by=by, at=at)
    if word and not (word == "offer" and app.get("outcome") == "accepted"):
        set_outcome(app, word)
    return app


_ORDER = ("applied", "screening", "interviewing", "offer", "accepted")


def _moves_forward(current, new):
    """Never backwards: a job that is closed (rejected, accepted, withdrawn, ...) keeps its state; 'interview' or 'offer' only
    moves a job that is earlier on the way (applied, screening, interviewing, offer). Rejected / no answer end any open job."""
    if current == new or current not in model.OPEN_STATES:
        return False
    if new in _ORDER:
        return _ORDER.index(new) > _ORDER.index(current)
    return True


def link_statements(app, ids, bank):
    """Remember which bank statements the CV sent for this job used: ids only, never their text, and only statements the
    bank lets a CV use (confirmed; the provenance gate). Unknown or unconfirmed ids are dropped; order kept, no repeats."""
    usable = {s.get("id") for s in _bank.confirmed(bank)}
    keep = []
    for i in ids or []:
        if i in usable and i not in keep:
            keep.append(i)
    cv = app.get("cv_sent")
    if not isinstance(cv, dict):
        cv = app["cv_sent"] = {"file": None, "label": None, "tailored": False, "angle": None}
    cv["statements"] = keep
    return keep


def results_by_statement(apps):
    """Counts per bank statement id, over the applications whose CV used it (aggregate only: ids, no text). Same 20-application
    wait and same counting as the CV and angle table. Rows are sorted by id so the order never implies a ranking."""
    items = apps.get("applications") or {}
    out = {"shown": len(items) >= MIN_APPLICATIONS, "n": len(items), "min": MIN_APPLICATIONS, "rows": []}
    if not out["shown"]:
        return out
    rows = {}
    for key in sorted(items):
        a = items[key]
        f = reached(a)
        for sid in dict.fromkeys((a.get("cv_sent") or {}).get("statements") or []):
            r = rows.setdefault(sid, {"statement": sid, "ids": {"applied": [], "heard": [], "interview": [], "offer": [], "nothing_yet": []}})
            r["ids"]["applied"].append(key)
            for name in ("heard", "interview", "offer"):
                if f[name]:
                    r["ids"][name].append(key)
            if not f["heard"]:
                r["ids"]["nothing_yet"].append(key)
    for r in rows.values():
        r.update({k: len(v) for k, v in r["ids"].items()})
    out["rows"] = [rows[k] for k in sorted(rows)]
    return out


def summary(apps):
    """The few plain numbers and lines the page shows later. Counts only: no advice, no 'best'."""
    f = funnel(apps)
    n = f["applied"]
    shown = n >= MIN_APPLICATIONS
    lines = [f"{f['heard']} of {n} applications heard back."] if n else ["No applications yet."]
    if n and not shown:
        lines.append(f"Shown from {MIN_APPLICATIONS} applications; you have {n}.")
    if n:
        lines.append("Small numbers prove little.")
    return {"applied": n, "heard": f["heard"], "interview": f["interview"], "offer": f["offer"], "nothing_yet": f["nothing_yet"],
            "reply_rate": (f["heard"] / n) if n else None, "table_shown": shown, "min": MIN_APPLICATIONS, "lines": lines}


def words(res, lang=None):
    """The words of the E11 table from the copy deck (stats.outcomes.*), so the page types none of them."""
    from .. import i18n
    return {"title": i18n.t("stats.outcomes.title", lang), "small": i18n.t("stats.outcomes.small", lang),
            "col.cv": i18n.t("stats.outcomes.col.cv", lang), "col.angle": i18n.t("stats.outcomes.col.angle", lang),
            "col.applied": i18n.t("stats.outcomes.col.applied", lang), "col.heard": i18n.t("stats.outcomes.col.heard", lang),
            "col.interview": i18n.t("stats.outcomes.col.interview", lang), "col.offer": i18n.t("stats.outcomes.col.offer", lang),
            "col.nothing": i18n.t("stats.outcomes.col.nothing", lang), "not_recorded": i18n.t("stats.outcomes.not_recorded", lang),
            "wait": i18n.t("stats.outcomes.wait", lang, min=res["min"], n=res["n"]),
            "of": i18n.t("stats.outcomes.of", lang, k="{k}", a="{a}")}


MIN_REPLIES = 3


def mail_reply_days(events):
    """F9 (stats truth audit, 30 Nov 2026): {job key: [the days real rejection or interview e-mails about that job arrived]}, from state/mail_events.json. The mail's own
    date is the day the reply came, which an import-time history entry is not, so an application whose only reply entries are undated is dated by its mail."""
    out = {}
    for e in events or []:
        if isinstance(e, dict) and e.get("kind") in ("rejected", "interview") and e.get("job_key"):
            d = model.parse_dt(e.get("date"))
            if d:
                out.setdefault(e["job_key"], []).append(d)
    return out


def _reply_days(app, mail=()):
    """-> (dated, any): the dates of the application's reply entries whose day is KNOWN, and whether it has any reply entry at all. An entry the importer made from an
    old stage word (date_inferred) is dated by the day the mark last changed, which is not the day the reply came, so it is not a date here: a reply known only that way
    counts as a reply but has no day (30 Nov 2026: seven rejections read from the old marks all landed in one week and made "Typically 24 days")."""
    entries = [e for e in app.get("history") or [] if e.get("state") in _HEARD]
    # an entry by "import" is always the mark's last-change day (applications imported before the flag existed carry no date_inferred)
    dated = [d for d in (model.parse_dt(e.get("at")) for e in entries if not (e.get("date_inferred") or e.get("by") == "import")) if d]
    dated = dated or list(mail)
    return dated, bool(entries) or bool(dated)


def speed(apps, mail_days=None):
    """S20 E13 How fast you hear back, as data: days from the applied date to the first reply (the first history entry in a
    replied state), for every application that has both. {"n", "shown" (from 3 replies), "typical" (the middle value, rounded),
    "fastest", "slowest", "ids": {"fastest": [...], "slowest": [...]}}. Below 3 replies nothing is shown: never 0 days."""
    days, heard = [], 0
    for key, a in sorted((apps.get("applications") or {}).items()):
        start = model.parse_dt(a.get("applied_at"))
        firsts, any_reply = _reply_days(a, (mail_days or {}).get(key, ()))
        heard += bool(any_reply)
        if start and firsts:
            days.append((max(0, (min(firsts).date() - start.date()).days), key))
    out = {"n": len(days), "heard": heard, "shown": len(days) >= MIN_REPLIES, "typical": None, "fastest": None, "slowest": None, "ids": {"fastest": [], "slowest": []}}
    if not out["shown"]:
        return out
    ds = sorted(d for d, _ in days)
    mid = len(ds) // 2
    out["typical"] = round(ds[mid] if len(ds) % 2 else (ds[mid - 1] + ds[mid]) / 2)
    out["fastest"], out["slowest"] = ds[0], ds[-1]
    out["ids"] = {"fastest": [k for d, k in days if d == ds[0]], "slowest": [k for d, k in days if d == ds[-1]]}
    return out


def speed_words(res, lang=None):
    """The words of E13 from the copy deck (stats.speed.*)."""
    from .. import i18n
    return {"title": i18n.t("stats.speed.title", lang), "typically": i18n.t("stats.speed.typically", lang),
            "fastest": i18n.t("stats.speed.fastest", lang), "slowest": i18n.t("stats.speed.slowest", lang),
            "days": i18n.t("stats.speed.days", lang, n="{n}"), "day": i18n.t("stats.speed.day", lang, n="{n}"),
            "unknown": i18n.t("stats.speed.undated", lang, n=res["n"], heard=res["heard"]) if res.get("heard", res["n"]) > res["n"]       # F9: replies exist but not all have a day
            else i18n.t("stats.speed.unknown_one", lang, n=res["n"]) if res["n"] == 1 else i18n.t("stats.speed.unknown", lang, n=res["n"])}


def weekly(apps, today=None, max_weeks=26, mail_days=None):
    """S20 E14 as data: one row per week (Monday, local date) from the first application to this week, newest last, at most `max_weeks`:
    {"week", "sent", "replies", "ids": {"sent": [...], "replies": [...]}}. Sent = applied date; replies = the first reply (first history entry in a replied state)."""
    from datetime import date as _date, timedelta
    mon = lambda d: d - timedelta(days=d.weekday())
    sent, rep, undated = {}, {}, []
    for key, a in sorted((apps.get("applications") or {}).items()):
        start = model.parse_dt(a.get("applied_at"))
        if start:
            sent.setdefault(mon(start.date()), []).append(key)
        firsts, any_reply = _reply_days(a, (mail_days or {}).get(key, ()))
        if firsts:
            rep.setdefault(mon(min(firsts).date()), []).append(key)
        elif any_reply:
            undated.append(key)          # heard back, but the day is not known: its own count, never a week
    if not sent and not rep:
        return {"rows": [], "undated_replies": undated}
    end = mon(model.parse_date(today) or _date.today())
    first = min(list(sent) + list(rep))
    weeks, d = [], first
    while d <= end:
        weeks.append(d)
        d += timedelta(days=7)
    weeks = weeks[-max_weeks:]
    return {"rows": [{"week": w.isoformat(), "sent": len(sent.get(w, [])), "replies": len(rep.get(w, [])),
                      "ids": {"sent": sent.get(w, []), "replies": rep.get(w, [])}} for w in weeks], "undated_replies": undated}


def weekly_words(lang=None):
    """The words of E14 from the copy deck (stats.weekly.*)."""
    from .. import i18n
    return {"title": i18n.t("stats.weekly.title", lang), "sent": i18n.t("stats.weekly.sent", lang),
            "replies": i18n.t("stats.weekly.replies", lang), "empty": i18n.t("stats.weekly.empty", lang), "more": i18n.t("stats.more", lang)}


def no_interview_words(lang):
    """The refusal when a question is used with no interview booked, in the profile's language (sv14e)."""
    from .. import i18n
    return i18n.t("stat.no_interview_booked", lang)
