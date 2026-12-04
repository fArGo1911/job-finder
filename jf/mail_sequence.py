"""Mail sequences (the owner, 25 Nov 2026): you usually get an acknowledgement first and a follow-up later, so the order makes the tracking more precise.

What it does, on the events jf/mail_track keeps (no e-mail text is read here):
- an acknowledgement ('applied') carries the employer, the job, the sender's domain and the thread; a repeat acknowledgement for the same job (same thread, same
  saved job, or same employer and title) is marked `same_as` the first and makes no second entry;
- a later rejection or interview is linked to the acknowledgement it follows: first by thread, else by the employer's name or the job title, else (only for an
  address that is the employer's own) by the sender's domain. A shared hiring-system or private-mail domain (packs/mail_phrases.json 'shared_domains') never
  links by domain alone. Several acknowledgements that fit equally (two applications to one employer) are never paired without a title or a thread;
- a follow-up that follows an acknowledgement is trusted more: a read that was only 'unsure' (no job word, no saved job) becomes its likely kind, with confidence
  'high' for a thread or an employer plus title, 'medium' otherwise. A follow-up with no acknowledgement and no job word stays 'Check this e-mail'.
The words and domains are data in the pack, not code (D-24)."""
import json
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent / "packs" / "mail_phrases.json"
FOLLOW = ("rejected", "interview")


@lru_cache(maxsize=1)
def shared_domains():
    """Hiring-system and private-mail domains: many employers write from them, so a domain alone says nothing about the employer."""
    try:
        data = json.loads(PACK.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return frozenset()
    return frozenset(str(d).lower() for d in data.get("shared_domains") or [] if isinstance(d, str))


@lru_cache(maxsize=None)
def pack_list(key):
    """A list of strings from the pack (D-24: the words and domains are data)."""
    try:
        data = json.loads(PACK.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return ()
    return tuple(str(x).lower() for x in data.get(key) or [] if isinstance(x, str) and x)


def domain_of(addr):
    return (addr or "").rsplit("@", 1)[-1].strip().lower()


def _shared(domain):
    s = shared_domains()
    return not domain or domain in s or any(domain.endswith("." + x) for x in s)


def _job_id(a):
    return a.get("job_key") or (a.get("title") or "").lower() or a["id"]


def _days(a, b):
    try:
        return abs((datetime.fromisoformat(a) - datetime.fromisoformat(b)).days)
    except ValueError:
        return 99


def link(events, same_employer, title_overlap):
    """Apply the rules above to `events` in place and return them."""
    order = sorted(events, key=lambda e: (e.get("date") or "", e["id"]))
    acks = []
    for e in order:
        if e["kind"] != "applied":
            continue
        twin = next((a for a in acks if (e.get("thread") and a.get("thread") == e.get("thread"))
                     or (e.get("job_key") and a.get("job_key") == e["job_key"])
                     or (same_employer(a.get("employer", ""), e.get("employer", "")) and a.get("title") and e.get("title")
                         and title_overlap(a["title"], e["title"]) >= 0.7)
                     # two acknowledgements that name the employer but no job, a few days apart: one application (which job it was cannot be told apart anyway)
                     or (a.get("employer") and same_employer(a["employer"], e.get("employer", "")) and not (a.get("title") or e.get("title"))
                         and not (a.get("job_key") or e.get("job_key")) and _days(a.get("date", ""), e.get("date", "")) <= 7)), None)
        if twin and not e.get("same_as"):
            e["same_as"] = twin["id"]
        if not e.get("same_as"):
            acks.append(e)
    for e in order:
        e.pop("after_ack", None)
        likely = e.get("likely") if e["kind"] == "unsure" else e["kind"]
        if likely not in FOLLOW:
            continue
        before = [a for a in acks if (a.get("date") or "") <= (e.get("date") or "")]
        by_thread = [a for a in before if e.get("thread") and a.get("thread") == e["thread"]]
        by_employer = [a for a in before if e.get("employer") and same_employer(a.get("employer", ""), e["employer"])]
        # a title alone links only when one side names no employer: 'Data Analyst' at Globex is not 'Data Analyst' at Acme (audit a2, 26 Nov)
        by_title = [a for a in before if e.get("title") and a.get("title") and title_overlap(a["title"], e["title"]) >= 0.7
                    and not (e.get("employer") and a.get("employer"))]
        by_name = by_employer or by_title
        dom = e.get("domain", "")
        by_domain = [] if _shared(dom) else [a for a in before if a.get("domain") == dom]
        pool, strong = (by_thread, True) if by_thread else ((by_name, False) if by_name else (by_domain, False))
        if not pool:
            continue
        if e.get("title"):      # the title the mail names picks among several applications
            titled = [a for a in pool if a.get("title") and title_overlap(a["title"], e["title"]) >= 0.7]
            pool = titled or pool
        if len({_job_id(a) for a in pool}) > 1 and len(pool) > 1:
            pool = [a for a in pool if _days(a.get("date", ""), e.get("date", "")) == min(_days(x.get("date", ""), e.get("date", "")) for x in pool)] if strong else pool
        if len({_job_id(a) for a in pool}) == 1:
            a = max(pool, key=lambda x: x.get("date") or "")
            e["after_ack"] = a["id"]
            for k in ("job_key", "job_title", "employer", "title"):
                if not e.get(k) and a.get(k):
                    e[k] = a[k]
            if strong and e.get("title") and not a.get("title") and not a.get("job_key"):
                # a reply in the acknowledgement's own thread names the job it did not: one application, not two 'Add' rows. Only the thread
                # proves it: by employer alone the rejection may answer another application there whose acknowledgement never came (Opus review 2)
                a["title"] = e["title"]
            e["confidence"] = "high" if (strong or (e.get("title") and e.get("employer"))) else "medium"
        elif e["kind"] == "unsure":
            e["trusted_employer"] = True        # an acknowledgement from this employer exists, which job it was is unknown
        if e["kind"] == "unsure" and (e.get("after_ack") or e.get("trusted_employer")):
            e["kind"] = likely
            e["raised"] = True       # the reader was unsure; the sequence made it this kind. A later read may still judge it away (mail_track.update)
            e.pop("likely", None)
            e.pop("trusted_employer", None)
            if not e.get("after_ack"):
                e["confidence"] = "medium"
    _one_row_per_event(order, acks, same_employer, title_overlap)
    return events


# 'Re:', 'Sv:', 'AW:', 'Fwd:', 'Antw:' (any language): a reply or forward is about the same thing as the mail it answers
REPLY_PREFIX = re.compile(r"^(?:\s*[^\W\d_]{2,5}\s*:\s*)+")


def _topic(subject):
    return re.sub(r"\s+", " ", REPLY_PREFIX.sub("", subject or "")).strip().lower()


FOLD_DAYS = 3      # a resend or a reply about the same event comes within days; a later mail in the same thread is a new event ('Second interview')


def _one_row_per_event(order, acks, same_employer, title_overlap):
    """Several e-mails about one event are one row (the first is kept, the rest are `same_as` it). A fold may hide a real event, so it needs
    proof that the two are one (Opus review 1, 30 Nov 2026); when in doubt both stay, and the person sees one row too many, never one too few:
    - an 'unsure' thank-you that is most likely an acknowledgement, within 3 days of the acknowledgement of the one application at that employer
      it can belong to (the same title, or no other title; two applications there that it could belong to: it stays a row);
    - a rejection or invitation (or an 'unsure' one) within 3 days of an earlier one of the same kind, in the same thread, or from the same
      employer with the same subject (reply and forward prefixes left out) and proof it is the same application: the same title, or, when a
      title is missing, the same acknowledgement it follows (none on either side only when that employer has at most one application)."""
    near = lambda a, b: _days(a.get("date", ""), b.get("date", "")) <= FOLD_DAYS
    other_job = lambda a, b: bool(a.get("title") and b.get("title") and title_overlap(a["title"], b["title"]) < 0.7)     # one form letter, two jobs
    same_job = lambda a, b: bool(a.get("title") and b.get("title") and title_overlap(a["title"], b["title"]) >= 0.7)
    jobs_at = lambda emp: len({_job_id(a) for a in acks if same_employer(a.get("employer", ""), emp)})
    for e in order:
        if e["kind"] == "unsure" and e.get("likely") == "applied" and not e.get("same_as") and e.get("employer"):
            cands = [a for a in acks if a is not e and same_employer(a.get("employer", ""), e["employer"]) and near(a, e)]
            titled = [a for a in cands if same_job(a, e)]
            if titled:
                e["same_as"] = titled[0]["id"]
            elif cands and len({_job_id(a) for a in cands}) == 1 and not other_job(cands[0], e):
                e["same_as"] = cands[0]["id"]
    firsts = []

    def one_application(a, b):
        if same_job(a, b):
            return True
        if other_job(a, b):
            return False
        if a.get("after_ack") or b.get("after_ack"):
            return a.get("after_ack") == b.get("after_ack")
        return jobs_at(b.get("employer", "")) <= 1        # neither follows an acknowledgement: one only when the employer has one application

    for e in order:
        kind = e.get("likely") if e["kind"] == "unsure" else e["kind"]
        if kind not in FOLLOW or e.get("same_as"):
            continue
        first = next((f for f in firsts if f["_k"] == kind and near(f["e"], e) and not other_job(f["e"], e) and (
            (e.get("thread") and f["e"].get("thread") == e["thread"])
            or (e.get("employer") and same_employer(f["e"].get("employer", ""), e["employer"]) and _topic(f["e"]["subject"]) == _topic(e.get("subject"))
                and one_application(f["e"], e)))), None)
        if first:
            e["same_as"] = first["e"]["id"]
        else:
            firsts.append({"_k": kind, "e": e})
