"""The people on an application (tracker/contacts.json, DATA-MODELS section 3): recruiter, hiring manager, interviewer.

BUILT: a small store of the user's own entries. LinkedIn export contacts (jf/tracker/contacts.py, read-only in memory, e-mails
ignored there) become a stored contact only when the user attaches one: `from_connection` copies name, position, firm
and profile link, never an e-mail address. Functions change the dicts given; the caller saves with store.py."""
from . import model


def add_contact(contacts, *, name, role="", kind="other", employer_key="", firm=None, linkedin_url=None, email=None,
                source="user", note=""):
    """-> the new contact's id. A name is required; the kind must be one of model.CONTACT_KINDS."""
    name = check_name(name)
    note = check_note(note)
    if kind not in model.CONTACT_KINDS:
        raise ValueError(f"unknown kind {kind!r}")
    cid = model.new_id("ct")
    contacts.setdefault("contacts", {})[cid] = {"name": name, "role": role, "employer_key": employer_key, "firm": firm,
                                                "kind": kind, "linkedin_url": linkedin_url, "email": email,
                                                "source": source, "note": note}
    return cid


def from_connection(contacts, conn, *, kind="other"):
    """Store one LinkedIn-export row (the dict jf/contacts.load returns). Never copies an e-mail address. Attaching the
    same profile link twice returns the existing contact."""
    url = conn.get("url") or None
    for cid, c in (contacts.get("contacts") or {}).items():
        if url and c.get("linkedin_url") == url:
            return cid
    return add_contact(contacts, name=conn.get("name"), role=conn.get("position", ""), kind=kind,
                       employer_key=conn.get("key", ""), firm=None, linkedin_url=url, source="linkedin_export")


def attach(app, contacts, cid):
    if cid not in (contacts.get("contacts") or {}):
        raise KeyError(cid)
    if cid not in app.setdefault("contacts", []):
        app["contacts"].append(cid)


def attach_to_interview(app, contacts, iv_id, cid):
    """A person at an interview is also a person on the application."""
    attach(app, contacts, cid)
    iv = next(i for i in app.get("interviews") or [] if i.get("id") == iv_id)
    if cid not in iv.setdefault("with", []):
        iv["with"].append(cid)


def detach(app, cid):
    """Take a person off an application and its interviews. The person stays in contacts.json (others may use them)."""
    app["contacts"] = [c for c in app.get("contacts") or [] if c != cid]
    for iv in app.get("interviews") or []:
        iv["with"] = [c for c in iv.get("with") or [] if c != cid]


def for_application(app, contacts):
    people = contacts.get("contacts") or {}
    return [dict(people[c], id=c) for c in app.get("contacts") or [] if c in people]


def orphans(apps, contacts):
    """Contacts no application uses (the page may offer to remove them; nothing is removed here)."""
    used = set()
    for a in (apps.get("applications") or {}).values():
        used |= set(a.get("contacts") or [])
        for iv in a.get("interviews") or []:
            used |= set(iv.get("with") or [])
    return sorted(set(contacts.get("contacts") or {}) - used)


NOTE_MAX = 2000


def check_name(name):
    name = " ".join(str(name or "").split())
    if not name:
        raise model.Refused("name_empty", "a person needs a name")
    return name


def check_note(note):
    note = str(note or "")
    if len(note) > NOTE_MAX:
        raise model.Refused("note_long", "a note is at most 2000 characters")
    return note


def update_contact(contacts, cid, **fields):
    """Change a stored person: name, role, kind, note, employer_key (only the ones given)."""
    c = (contacts.get("contacts") or {})[cid]
    if "name" in fields:
        c["name"] = check_name(fields["name"])
    if "note" in fields:
        c["note"] = check_note(fields["note"])
    if "kind" in fields:
        if fields["kind"] not in model.CONTACT_KINDS:
            raise ValueError(f"unknown kind {fields['kind']!r}")
        c["kind"] = fields["kind"]
    for k in ("role", "employer_key"):
        if k in fields:
            c[k] = str(fields[k] or "")
    return c


def links(apps, contacts):
    """Every person with where they are used: {id: {"links": [{job_key, state, round, interview_at}], "tasks": n, "last_interview": 'YYYY-MM-DD' or None}}.
    A person is linked when an application, an interview or an open or done task names them."""
    out = {cid: {"links": [], "tasks": 0, "last_interview": None} for cid in contacts.get("contacts") or {}}
    for key, a in sorted((apps.get("applications") or {}).items()):
        used = {}
        for cid in a.get("contacts") or []:
            used.setdefault(cid, None)
        for iv in a.get("interviews") or []:
            for cid in iv.get("with") or []:
                at = (iv.get("at") or "")[:10] if iv.get("status") != "cancelled" else None
                if at and (used.get(cid) or "") < at:
                    used[cid] = at
                else:
                    used.setdefault(cid, None)
        for cid, at in used.items():
            if cid in out:
                out[cid]["links"].append({"job_key": key, "state": a.get("state"), "round": a.get("round"), "interview_at": at})
                if at and (out[cid]["last_interview"] or "") < at:
                    out[cid]["last_interview"] = at
    for t in apps.get("tasks") or []:
        if t.get("contact") in out:
            out[t["contact"]]["tasks"] += 1
    return out


def delete_contact(apps, contacts, cid):
    """Delete a person nobody uses; refused with code `linked` while an application, an interview or a task names them. -> the person, for Undo."""
    info = links(apps, contacts)[cid]
    if info["links"] or info["tasks"]:
        raise model.Refused("linked", "this person is still linked")
    return contacts["contacts"].pop(cid)


def restore_contact(contacts, cid, person):
    if not isinstance(person, dict) or not person.get("name"):
        raise ValueError("that person cannot be put back")
    contacts.setdefault("contacts", {}).setdefault(cid, person)


def unlink_everywhere(apps, cid):
    """Take a person off every application and interview; they stay in the list as 'Not linked'."""
    for a in (apps.get("applications") or {}).values():
        detach(a, cid)
