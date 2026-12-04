"""Keep a recruiter as a contact with a dated next action (RECRUITER-01, S16).

A recruiter is a contact (tracker/contacts.json, kind recruiter) and its next action is a free task with a date and the contact's id
(tracker/tasks.py), so it appears with the person's other follow-ups (Follow up > To do). Nothing is ever sent. Two ways in:
`follow_person` for a recruiter picked from the person's own LinkedIn connections (the Recruiters tab), and `save_recruiter` for a firm or a
person the user typed. Only what the user typed or LinkedIn's own export holds is stored (name, position, firm, profile link; never an
e-mail address from the export). The firm directory and its finder are a separate, later row (kept on branch parked/firm-picker).
BORROWED: jf/tracker/people.py and tasks.py (the stores). BUILT: the rules around them (one open action of this kind per person, never
rewriting an application's task, limits on what is typed)."""
import re

from jf.tracker import model, people, tasks

ORIGIN = "recruiter"      # marks a next action made here, so a later save never rewrites a task of an application
DEFAULT_DAYS = 7          # the person picks the date; published advice varies from 5 to 14 days


def _same(c, firm, name):
    return c.get("kind") == "recruiter" and (c.get("firm") or "").casefold() == firm.casefold() \
        and (c.get("name") or "").casefold() == name.casefold()


MAX_WORDS = 120           # the longest a firm, name, role or e-mail address may be
EMAIL = re.compile(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+")


def _typed(value, what):
    """What the person typed, tidied; anything but text, or text that is too long, is refused (code `<what>_bad`)."""
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > 4 * MAX_WORDS:
        raise model.Refused(what + "_bad", "That cannot be kept. Shorten it.")
    out = " ".join(value.split())
    if len(out) > MAX_WORDS:
        raise model.Refused(what + "_bad", "That cannot be kept. Shorten it.")
    return out


MAILISH = re.compile(r"\S*@\S*")


def _no_mail(text, limit=MAX_WORDS):
    """Text from the export with anything that looks like an e-mail address taken out (a position such as 'mail me at x@y' must not store the address)."""
    return " ".join(MAILISH.sub("", str(text or "")).split())[:limit]


def own_task(apps, cid):
    """The one open next action this feature set for a recruiter (never a task of an application), or None."""
    return next((t for t in tasks.open_tasks(apps) if t.get("contact") == cid and t.get("origin") == ORIGIN and not t.get("job_key")), None)


def save_recruiter(contacts, apps, *, firm, name="", role="", email="", follow_up_on=None, today, text):
    """Keep a recruiter (or just the firm) as a contact and set one dated next action. `name` blank = the firm itself and the contact is then
    marked as coming from the directory; a typed name is the user's own. The same recruiter saved again keeps one contact and moves the one
    open action of this kind to the new date. Only what the user typed is stored, as text of limited length. -> (contact id, task).
    The caller saves contacts and applications. A bad value or a date in the past raises model.Refused before anything changes."""
    firm, typed_name = _typed(firm, "firm"), _typed(name, "name")
    role, email = _typed(role, "role"), _typed(email, "email")
    if not firm:
        raise model.Refused("firm_empty", "A recruiter needs a firm.")
    if email and not EMAIL.fullmatch(email):
        raise model.Refused("email_bad", "That is not an e-mail address.")
    name = typed_name or firm
    due = follow_up_on or model.add_days(today, DEFAULT_DAYS)
    if not isinstance(due, str) or not model.parse_date(due):
        raise model.Refused("date_bad", "A date looks like 2026-12-04.")
    if due < today:
        raise model.Refused("date_past", "The date cannot be in the past.")
    text = tasks.clean_text(text)
    cid = next((i for i, c in (contacts.get("contacts") or {}).items() if _same(c, firm, name)), None)
    if cid is None:
        cid = people.add_contact(contacts, name=name, role=role, kind="recruiter", firm=firm, email=email or None,
                                 source="user" if typed_name else "directory")
    task = own_task(apps, cid)
    if task:
        tasks.edit_task(apps, task["id"], text, due)
    else:
        task = tasks.add_task(apps, text, due=due, contact=cid)
        task["origin"] = ORIGIN
    return cid, task


def follow_person(contacts, apps, conn, *, follow_up_on=None, today, text):
    """Keep a recruiter picked from the person's own LinkedIn connections (`conn`: a row of jf.tracker.contacts.load, found again by the server, never
    taken from the page) as a contact and set one dated next action; the same rules as save_recruiter (one open action of this kind per person,
    no date in the past). Stores name, position, firm and profile link only, never an e-mail address. -> (contact id, task)."""
    due = follow_up_on or model.add_days(today, DEFAULT_DAYS)
    if not isinstance(due, str) or not model.parse_date(due):
        raise model.Refused("date_bad", "A date looks like 2026-12-04.")
    if due < today:
        raise model.Refused("date_past", "The date cannot be in the past.")
    text = tasks.clean_text(text)
    pk = str(conn.get("pick_key") or "")
    cid = next((i for i, x in (contacts.get("contacts") or {}).items() if pk and x.get("export_key") == pk), None)
    if cid is None:
        clean = dict(conn, name=_no_mail(conn.get("name"), 80) or "Contact", position=_no_mail(conn.get("position")), company=_no_mail(conn.get("company")))
        cid = people.from_connection(contacts, clean, kind="recruiter")
    c = contacts["contacts"][cid]
    if pk:
        c["export_key"] = pk
    if not c.get("firm") and conn.get("company"):
        c["firm"] = _no_mail(conn["company"])
    task = own_task(apps, cid)
    if task:
        tasks.edit_task(apps, task["id"], text, due)
    else:
        task = tasks.add_task(apps, text, due=due, contact=cid)
        task["origin"] = ORIGIN
    return cid, task
