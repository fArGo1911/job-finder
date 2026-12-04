"""Follow-up tasks on an application: add, done, next date, undo, and what is due (DATA-MODELS section 3; S13 E5).

BUILT. The page today keeps one follow_up date per mark (report.py followDue/followNext); this keeps a list with a
step 1..3, so Done can schedule the next one by the user's cadence. Nothing is sent: a follow-up is a reminder."""
from . import lifecycle, model

MAX_STEP = 3
DEFAULT_CADENCE = (7, 14)     # days after Done for step 2 and 3; Settings > Reminders will supply the user's own


def add_follow_up(app, due, what="", step=1):
    if not model.parse_date(due):
        raise ValueError("a follow-up needs a date (YYYY-MM-DD)")
    if not (isinstance(step, int) and 1 <= step <= MAX_STEP):
        raise ValueError("step is 1 to 3")
    f = {"id": model.new_id("fu"), "due": due, "what": what, "done_at": None, "step": step}
    app.setdefault("follow_ups", []).append(f)
    return f


def _find(app, fu_id):
    for f in app.get("follow_ups") or []:
        if f.get("id") == fu_id:
            return f
    raise KeyError(fu_id)


def done(app, fu_id, today, *, next_due=None, cadence=DEFAULT_CADENCE):
    """Record that you followed up on `today` (a date text). The next follow-up is `next_due` if given, else step k+1 after
    cadence[k-1] days; after the last step, or when next_due is False, none. -> the new follow-up, or None."""
    f = _find(app, fu_id)
    if f["done_at"]:
        raise ValueError("already done")
    f["done_at"] = today
    f["next_id"] = None
    step = f.get("step") or 1
    if next_due is False or (next_due is None and (step >= MAX_STEP or step > len(cadence))):
        return None
    due = next_due or model.add_days(today, cadence[step - 1])
    nxt = add_follow_up(app, due, f.get("what", ""), step + 1 if step < MAX_STEP else MAX_STEP)
    f["next_id"] = nxt["id"]
    return nxt


def undo_done(app, fu_id):
    """Put the follow-up back to open and remove the one that Done scheduled (if it was not done itself)."""
    f = _find(app, fu_id)
    nxt = f.pop("next_id", None)
    if nxt:
        app["follow_ups"] = [x for x in app["follow_ups"] if not (x["id"] == nxt and not x["done_at"])]
    f["done_at"] = None


def dismiss(app, fu_id):
    """No follow-up needed: removed, nothing recorded as followed up (the page's Dismiss)."""
    _find(app, fu_id)
    app["follow_ups"] = [x for x in app["follow_ups"] if x["id"] != fu_id]


def due(apps, today):
    """Open follow-ups due on or before `today` on a live application (not declined, rejected, withdrawn or closed),
    oldest first: [(application, follow_up)]."""
    out = []
    for a in (apps.get("applications") or {}).values():
        if not lifecycle.is_open(a):
            continue
        for f in a.get("follow_ups") or []:
            if not f.get("done_at") and f["due"] <= today:
                out.append((f["due"], a, f))
    return [(a, f) for _, a, f in sorted(out, key=lambda x: (x[0], x[1].get("job_key", "")))]


def quiet(apps, today, days=21):
    """Open applications at 'applied' with no history entry for `days` days and no open follow-up: the No reply suggestions
    (the page offers Mark as No reply; this never changes a state)."""
    limit = model.parse_dt(model.add_days(today, -days))
    out = []
    for a in (apps.get("applications") or {}).values():
        h = a.get("history") or []
        if a.get("state") == "applied" and h and model.parse_dt(h[-1]["at"]) <= limit \
                and not any(not f.get("done_at") for f in a.get("follow_ups") or []):
            out.append(a)
    return sorted(out, key=lambda a: a.get("job_key", ""))


# ---- free tasks (S68 E4/E5): apps["tasks"], a short to-do list; a task may name an application, a person and an interview but needs none ----
MAX_TEXT = 200


def clean_text(text):
    """A task's words with the spaces tidied. Empty and over 200 characters are refused with a code the page words itself."""
    text = " ".join(str(text or "").split())
    if not text:
        raise model.Refused("text_empty", "a task needs some words")
    if len(text) > MAX_TEXT:
        raise model.Refused("text_long", "a task is at most 200 characters")
    return text


def add_task(apps, text, due=None, job_key=None, contact=None, interview=None):
    text = clean_text(text)
    if due is not None and not model.parse_date(due):
        raise model.Refused("date_bad", "a task date is YYYY-MM-DD")
    t = {"id": model.new_id("tk"), "text": text, "due": due, "done_at": None, "contact": contact, "interview": interview, "job_key": job_key}
    apps.setdefault("tasks", []).append(t)
    return t


def is_duplicate(apps, text, due, job_key):
    """The same words, application and date as an open task (added anyway; the page says so)."""
    text = " ".join(str(text or "").split())
    return any(t["text"] == text and t.get("job_key") == job_key and t.get("due") == due for t in open_tasks(apps))


def edit_task(apps, tid, text, due):
    t = _find_task(apps, tid)
    text = clean_text(text)
    if due is not None and not model.parse_date(due):
        raise model.Refused("date_bad", "a task date is YYYY-MM-DD")
    t["text"], t["due"] = text, due
    return t


def _find_task(apps, tid):
    for t in apps.get("tasks") or []:
        if t.get("id") == tid:
            return t
    raise KeyError(tid)


def done_task(apps, tid, today):
    t = _find_task(apps, tid)
    if t["done_at"]:
        raise ValueError("already done")
    t["done_at"] = today
    return t


def undo_done_task(apps, tid):
    _find_task(apps, tid)["done_at"] = None


def remove_task(apps, tid):
    """Dismiss: the task leaves the list and is returned, so the page can offer Undo (restore_task)."""
    t = _find_task(apps, tid)
    apps["tasks"] = [x for x in apps["tasks"] if x["id"] != tid]
    return t


def restore_task(apps, task):
    if not any(x.get("id") == task.get("id") for x in apps.get("tasks") or []):
        apps.setdefault("tasks", []).append(task)


def open_tasks(apps):
    return [t for t in apps.get("tasks") or [] if not t.get("done_at")]


def due_tasks(apps, today):
    """Open tasks with a date on or before `today`, oldest first: [(application or None, task)]. Never on a closed application."""
    out = []
    for t in open_tasks(apps):
        if not t.get("due") or t["due"] > today:
            continue
        a = (apps.get("applications") or {}).get(t.get("job_key")) if t.get("job_key") else None
        if t.get("job_key") and (a is None or not lifecycle.is_open(a)):
            continue
        out.append((t["due"], a, t))
    return [(a, t) for _, a, t in sorted(out, key=lambda x: (x[0], x[2]["id"]))]


def grouped(apps, today):
    """Open tasks in the four groups of the To do page: overdue (before today), week (today to six days on), later, none (no date).
    Each row {task, job_key, gone}: gone when the application it names is no longer there. Oldest date first inside a group."""
    out = {"overdue": [], "week": [], "later": [], "none": []}
    have = apps.get("applications") or {}
    last = model.add_days(today, 6)
    for t in sorted(open_tasks(apps), key=lambda x: (x.get("due") or "9999", x["id"])):
        d = t.get("due")
        g = "none" if not d else "overdue" if d < today else "week" if d <= last else "later"
        out[g].append({"task": t, "job_key": t.get("job_key"), "gone": bool(t.get("job_key")) and t["job_key"] not in have})
    return out


def stopped_by(apps, app):
    """How many open tasks a closed application stops (0 while it is open): they are never due, and Undo brings them back with the application."""
    if lifecycle.is_open(app):
        return 0
    return sum(1 for t in open_tasks(apps) if t.get("job_key") == app.get("job_key"))
