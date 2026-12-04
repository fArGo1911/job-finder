"""The shapes of the tracker (DATA-MODELS section 3): states, the old stage labels, ids, dates and one validator.

BUILT (no library does this: the shapes are Job Finder's own). Times are kept as local naive ISO text
("2026-11-10T14:00:00"; a date alone is read as midnight) so that text order is time order."""
import re
import secrets
from datetime import date, datetime, timedelta

SCHEMA = 1
STATES = ("applied", "screening", "interviewing", "offer", "accepted", "declined_by_me", "rejected", "withdrawn",
          "closed_no_reply", "job_closed")
OPEN_STATES = ("applied", "screening", "interviewing", "offer")
LABELS = {"applied": "Applied", "screening": "Screening", "interviewing": "Interview round {n}", "offer": "Offer",
          "accepted": "Accepted: I got the job", "declined_by_me": "Declined by me", "rejected": "Rejected by employer",
          "withdrawn": "Withdrawn by me", "closed_no_reply": "No reply", "job_closed": "Job closed"}
# the page's old stage labels (report.py ST) -> (state, round); matching ignores case and spaces at the ends. Every open state has one
# (tests/test_screening_stage.py): a state without one leaves the mark's stage as it was, so the table and Statistics read "Applied".
LEGACY = {"applied": ("applied", None), "screening": ("screening", None), "interview": ("interviewing", 1), "second interview": ("interviewing", 2),
          "offer": ("offer", None), "declined by me": ("declined_by_me", None), "withdrawn by me": ("withdrawn", None),
          "rejected by employer": ("rejected", None), "closed": ("closed_no_reply", None)}
KINDS = ("video", "phone", "on_site", "assessment_centre")
INTERVIEW_STATUSES = ("booked", "moved", "cancelled", "done")
CONTACT_KINDS = ("recruiter", "hiring_manager", "interviewer", "referral", "other")
FELT = ("well", "mixed", "not_well", "unsure")           # S68 "In a word": one word on an interview, never a number
OUTCOMES = (None, "offer", "accepted", "rejected", "nothing")
_ID_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


class Refused(ValueError):
    """A refusal the page words from its own deck: `code` says which (text_empty, text_long, date_past, linked ...); the sentence is only for logs."""

    def __init__(self, code, message=""):
        super().__init__(message or code)
        self.code = code


def new_id(prefix):
    return f"{prefix}_" + "".join(secrets.choice(_ID_ALPHABET) for _ in range(8))


def state_label(app):
    """The words on screen for an application's state ('Interview round 2')."""
    return LABELS.get(app.get("state"), "").format(n=app.get("round") or 1)


def legacy_label(state, rnd=None):
    """The page's old stage word for a state (what a mark's `stage` holds), or None when the old list has no word for it (accepted, job_closed)."""
    for word, (st, r) in LEGACY.items():
        if st == state and (state != "interviewing" or r == (rnd or 1)):
            return word[:1].upper() + word[1:]
    return None


def normalise_stage(text):
    """An old stage label -> (state, round, legacy_label). Blank = applied. A label that is not one of the seven maps to
    applied and is kept whole in legacy_label: never dropped."""
    t = " ".join(str(text or "").split())
    if not t:
        return "applied", None, None
    hit = LEGACY.get(t.lower())
    if hit:
        return hit[0], hit[1], t
    return "applied", None, t


def parse_dt(value):
    """Text, or milliseconds since 1970, -> a naive local datetime; None when it is neither."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value / 1000)
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(value, str) or not value.strip():
        return None
    s = value.strip().replace("Z", "+00:00")
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    return d.replace(tzinfo=None)


def iso(d):
    return d.replace(microsecond=0).isoformat() if isinstance(d, datetime) else None


def parse_date(value):
    """'2026-11-21' (a date alone, nothing else) -> date, else None."""
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value.strip()):
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


def application_day(app):
    """The recorded application day, including a genuine older applied history entry."""
    day = parse_date(str(app.get("applied_at") or "")[:10])
    if day:
        return day
    for event in app.get("history") or []:
        if event.get("state") == "applied" and not event.get("date_inferred"):
            return parse_date(str(event.get("at") or "")[:10])
    return None


def add_days(day, n):
    return (parse_date(day) + timedelta(days=n)).isoformat()


def empty_application(job_key):
    return {"job_key": job_key, "state": "applied", "round": None, "applied_at": None, "cv_sent": None,
            "history": [], "follow_ups": [], "interviews": [], "contacts": [], "outcome": None, "note": "",
            "legacy_label": None, "added": "job_finder", "offer": None}


def validate(apps, contacts=None, known_job_keys=None):
    """-> (errors, warnings), both lists of plain sentences. Errors: state not in the list, round wrong, history out of order or
    not ending in the state, a person that does not exist, a follow-up date that is not a date, an unknown outcome.
    Warnings: a job key found nowhere (kept), the same employer and title applied for twice within 90 days."""
    errors, warnings = [], []
    people = (contacts or {}).get("contacts", {}) if contacts is not None else None
    for key, a in (apps.get("applications") or {}).items():
        who = f"application {key}"
        if a.get("state") not in STATES:
            errors.append(f"{who}: unknown state {a.get('state')!r}")
        r = a.get("round")
        if a.get("state") == "interviewing":
            if not (isinstance(r, int) and not isinstance(r, bool) and r >= 1):
                errors.append(f"{who}: an interviewing application needs a round of 1 or more")
        elif r is not None:
            errors.append(f"{who}: a round belongs only to interviewing")
        h = a.get("history") or []
        ats = [parse_dt(e.get("at")) for e in h]
        if any(x is None for x in ats):
            errors.append(f"{who}: a history entry has no readable time")
        elif ats != sorted(ats):
            errors.append(f"{who}: history is not in time order")
        if h and h[-1].get("state") != a.get("state"):
            errors.append(f"{who}: the last history entry is not the current state")
        for f in a.get("follow_ups") or []:
            if not parse_date(f.get("due")):
                errors.append(f"{who}: follow-up {f.get('id')} has no valid date")
        for iv in a.get("interviews") or []:
            if iv.get("felt") not in (None,) + FELT:
                errors.append(f"{who}: interview {iv.get('id')} has an unknown felt word {iv.get('felt')!r}")
            for q in iv.get("asked") or []:
                if not (isinstance(q, dict) and str(q.get("text") or "").strip()):
                    errors.append(f"{who}: interview {iv.get('id')} has an asked question with no text")
        if a.get("outcome") not in OUTCOMES:
            errors.append(f"{who}: unknown outcome {a.get('outcome')!r}")
        if people is not None:
            ids = set(a.get("contacts") or [])
            for iv in a.get("interviews") or []:
                ids |= set(iv.get("with") or [])
            for cid in sorted(ids - set(people)):
                errors.append(f"{who}: person {cid} is not in contacts.json")
        if known_job_keys is not None and a.get("job_key") not in known_job_keys:
            warnings.append(f"{who}: the job is in neither marks nor history (kept)")
    for t in apps.get("tasks") or []:
        if t.get("due") is not None and not parse_date(t.get("due")):
            errors.append(f"task {t.get('id')} has no valid date")
        if people is not None and t.get("contact") and t["contact"] not in people:
            errors.append(f"task {t.get('id')}: person {t['contact']} is not in contacts.json")
    return errors, warnings
