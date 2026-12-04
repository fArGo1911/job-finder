"""The labelling round, "Teach Job Finder" (SEARCH-QUALITY-01, owner 30 Nov 2026): the person judges 50 to 100 of the adverts their own searches
found, one card at a time, with one press each: Suitable, one of the quick reasons of a Reject (Wrong industry / company, Pay too low, Too junior, Wrong field,
Just this job; the page's QUICK_REASONS) or Skip. The labels are the person's own, so devtools/verdict_bench.py can measure Job Finder's verdicts
against them (devtools/export_owner_labels.py writes them in the bench's shape with labelled_by: owner); the bench labels before were Claude's.

Yours: owner_labels.json in the profile, written with jf/core/safefile on each press and on Undo, never otherwise. The round never changes the
profile, marks.json or any search: a label is not a Reject of the job on Decide. Shape (to be copied into DATA-MODELS.md):
  {"schema": 1, "target": 60, "labels": [{"key", "answer": "suitable" | "reject" | "skip", "reason": "" | one of REASONS, "reason_code": what the
   reason is about (the page's reasonCode: sector, employer, salary, level or role type), "searches": [the named searches that found the job],
   "facts": {"title", "employer", "sector", "salary", "level", "role_type", "category", "score"}, "t": ISO time}]}
The order of the cards (queue()) mixes the verdicts Job Finder gave, round robin from the best category down, so the round holds both adverts it
passed and adverts it held back (a set of only passed adverts cannot show a miss). Within a category the order is fixed by the job key, so a
stopped round resumes on the same cards.
PRACTICE (researched 30 Nov 2026): one decision per card with a key per answer and Undo of the last answer (Prodigy: accept / reject / ignore and
undo, prodi.gy/docs/web-app), a visible count of done against the goal and stop-and-resume (labelling tools' progress tracking against fatigue)."""
import datetime
import hashlib
import json

from jf.core import paths, safefile
from jf.search_health import _TAG, _tags

REASONS = ("industry", "employer", "pay", "junior", "field", "this")      # the page's QUICK_REASONS, same order (the owner's: industry, company, pay, level; one pay reason and one level reason, Seat 39/40)
ANSWERS = ("suitable", "reject", "skip")
TARGET = 60                 # cards in a round; the person may go on to MOST
LEAST, MOST = 50, 100
ORDER = ("Excellent match", "Good match", "Potential match", "Manual review", "Not relevant")


def labels_file():
    return paths.P("owner_labels.json")


def _damaged(d):
    """A file whose top or any one label is not what this module writes is damaged as a whole (never thinned out quietly on the next write)."""
    return (not isinstance(d, dict) or not isinstance(d.get("labels", []), list)
            or any(not isinstance(x, dict) or not x.get("key") for x in d.get("labels") or []))


class Damaged(Exception):
    """owner_labels.json cannot be read; only looked at, so it was left as it is."""


def load(look_only=False):
    """The labels. look_only (opening the round): a damaged file raises Damaged and is left alone, so opening never writes; a press or Undo
    sets a damaged file aside first (safefile), so it is never written over."""
    if look_only:
        try:
            d = json.loads(labels_file().read_text(encoding="utf-8"))
        except FileNotFoundError:
            d = {}
        except (OSError, ValueError) as e:
            raise Damaged(str(e))
        if _damaged(d):
            raise Damaged("unexpected content")
    else:
        d, ok = safefile.read_json(labels_file(), _damaged)
        if not ok:
            raise OSError("owner_labels.json cannot be read and could not be set aside, so it was not written over")
    d = d or {}
    return {"schema": 1, "target": d.get("target") or TARGET, "labels": list(d.get("labels") or [])}


def _write(doc):
    path = labels_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    safefile.write_atomic(path, json.dumps(doc, indent=1, ensure_ascii=False))


def searches_of(job):
    """The named searches that found this job (found_by 'LinkedIn search: <name>' and the like)."""
    out = []
    for t in _tags(job):
        m = _TAG.match(str(t))
        if m and m.group(1) not in out:
            out.append(m.group(1))
    return out


def facts_of(job):
    """What the label keeps of the advert, so the label stays readable after the job has left last_results.json."""
    return {"title": job.get("title") or "", "employer": job.get("employer") or "", "sector": job.get("industry") or "",
            "salary": job.get("salary") or "", "level": job.get("seniority") or "", "role_type": job.get("role_type") or "",
            "category": job.get("category") or "", "score": job.get("score")}


def _stable(key):
    return hashlib.sha256(str(key).encode("utf-8")).hexdigest()


def queue(jobs, labels, n=None):
    """The keys still to label, in card order: round robin over the categories (best first), fixed order inside one. A job already labelled
    (skipped included) is not offered again. n: at most this many."""
    groups = {}
    for j in jobs:
        k = j.get("key")
        if k:
            groups.setdefault(j.get("category") if j.get("category") in ORDER else "", []).append(k)
    lists = [sorted(set(groups.get(c, [])), key=_stable) for c in ORDER + ("",)]
    order = []                       # the round robin over EVERY job, so the order stays mixed however many are judged (Opus review, 30 Nov 2026)
    while any(lists):
        for lst in lists:
            if lst:
                order.append(lst.pop(0))
    done = {x["key"] for x in labels}
    out = [k for k in order if k not in done]
    return out[:n] if n else out


def this_round(jobs, labels):
    """The labels of the adverts in this search (last_results.json): what the count, the limit of MOST and Undo are about. Labels of adverts of
    earlier searches are kept and exported, but a new search starts a new count."""
    keys = {j.get("key") for j in jobs}
    return [x for x in labels if x["key"] in keys]


def counts(labels):
    """{done, suitable, reject, skip}: done counts every press that is not a Skip (a skipped card teaches nothing)."""
    c = {a: sum(1 for x in labels if x.get("answer") == a) for a in ANSWERS}
    return dict(c, done=c["suitable"] + c["reject"])


def press(key, answer, reason, reason_code, job, now=None):
    """Keep one answer. A job answered before is answered again (its earlier label is replaced, not doubled). -> the labels."""
    if answer not in ANSWERS:
        raise ValueError("bad_answer")
    if answer == "reject" and reason not in REASONS:
        raise ValueError("bad_reason")
    if job is None:
        raise KeyError(key)
    doc = load()
    doc["labels"] = [x for x in doc["labels"] if x["key"] != key]
    doc["labels"].append({"key": key, "answer": answer, "reason": reason if answer == "reject" else "",
                          "reason_code": str(reason_code or "") if answer == "reject" else "", "searches": searches_of(job),
                          "facts": facts_of(job), "t": (now or datetime.datetime.now()).isoformat(timespec="seconds")})
    _write(doc)
    return doc["labels"]


def undo(keys=None):
    """Take back the last answer, only when it is about an advert of this search (keys; None: any), so Undo never removes a label whose card
    cannot be shown again. -> (its key or None, the labels)"""
    doc = load()
    if not doc["labels"] or (keys is not None and doc["labels"][-1]["key"] not in keys):
        return None, doc["labels"]
    last = doc["labels"].pop()
    _write(doc)
    return last["key"], doc["labels"]


def export(doc):
    """The labels in devtools/verdict_bench.py's shape: {"labelled_by": "owner", "labels": {"owner": {job key: {"suitable", "mandatory_unmet",
    "reason", "reason_code", "searches"}}}}. Skips are left out. All of one person's labels sit under one labelled profile, 'owner', because
    the person judged each advert for themselves, not for one search; the searches that found it are kept on each label."""
    rows = {}
    for x in doc.get("labels") or []:
        if not isinstance(x, dict) or not x.get("key") or x.get("answer") not in ("suitable", "reject"):
            continue
        rows[x["key"]] = {"suitable": x["answer"] == "suitable", "mandatory_unmet": 0, "reason": x.get("reason") or "",
                          "reason_code": x.get("reason_code") or "", "searches": list(x.get("searches") or []), "facts": x.get("facts") or {}}
    return {"format": "owner-labels-1", "labelled_by": "owner", "labels": {"owner": dict(sorted(rows.items()))}}
