"""JSON routes for 'Add a firm' on the Recruiters tab (W62, S16 E4): POST /api/recruiters/<route>.
check - what Job Finder can do with a pasted page (GET requests only, writes nothing); add - saves the firm to the recruiters list after the
user said yes; undo_add - takes it out again. Answers are {ok: true, ...} or {ok: false, message}; every sentence the screen shows is built here.
BUILT because nothing in the program saved a recruiter from the screen (the list was a file the user had to edit). Reading rules stay in
jf/firms.py (what a page is) and jf/recruiters.py (how a firm is read in a search)."""
import json
import re
from urllib.parse import urlparse

from jf import firms, recruiters
from jf.core import errlog
from jf.core import paths
from .core import safefile


def _host(text):
    t = (text or "").strip()
    return urlparse(t if "//" in t else "https://" + t).netloc.lower().removeprefix("www.")


def _web_address(text):
    t = (text or "").strip()
    return bool(re.match(r"^(https?://)?[^/\s]+\.[a-z]{2,}(/\S*)?$", t, re.I))


_GENERIC_LABELS = {"www", "careers", "career", "jobs", "job", "work", "apply", "recruiting", "recruitment", "join", "vacancies", "karriar", "jobb", "hr"}


def _name_from(host):
    labels = [x for x in (host or "").split(".") if x]
    while len(labels) > 2 and labels[0] in _GENERIC_LABELS:        # R61-18: careers.example.com is the firm "Example", not "Careers"
        labels = labels[1:]
    first = (labels[0] if labels else "").strip("-")
    return first[:1].upper() + first[1:] if first else ""


def _file():
    return recruiters.directory()


def _read():
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"recruiters": []}


def _write(data):
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    safefile.write_atomic(path, json.dumps(data, indent=2, ensure_ascii=False))


def _firm_hosts(r):
    return {_host(str(r.get(k))) for k in ("feed", "website") if r.get(k)}


def _already(text):
    h = _host(text)
    for r in recruiters.load():
        if h and h in _firm_hosts(r):
            return r["name"]
    return ""


def _trial(platform, site):
    if platform != "teamtailor":
        return []
    from .sources.ats import teamtailor
    return [v["title"] for v in teamtailor(site, None)[0][:10]]


def _look(text):
    """-> (answer of firms.detect, group, one plain sentence)."""
    d = firms.detect(text, trial=_trial)
    n = len(d.get("trial_jobs") or [])
    if d["kind"] == "platform" and d.get("platform") == "teamtailor":
        return d, "auto", f"This firm uses Teamtailor. Job Finder can read its jobs: {n} found now. It will be read in every search."
    if d["kind"] in ("platform", "page"):
        return d, "manual", (f"Job Finder can see {n} {'job' if n == 1 else 'jobs'} on this page, but cannot read this kind of page by itself yet. " if n else
                             "Job Finder cannot read this kind of page by itself yet. ") + "The firm joins your weekly round as a link."
    if d["kind"] == "browser":
        return d, "manual", "This page builds its list with scripts, so Job Finder cannot read it by itself. The firm joins your weekly round as a link."
    if "answer 0)" in d.get("message", "") or "reading it failed" in d.get("message", ""):
        return d, "unreachable", "Job Finder could not open that page. Check the address and your connection, then try again."
    if "answer 40" in d.get("message", ""):
        return d, "manual", "This page asks for a sign-in or refuses automated reading. Job Finder never signs in for you. The firm joins your weekly round as a link."
    return d, "manual", "No jobs could be found on this page. The firm can still join your weekly round as a link."


def _check(b):
    text = str(b.get("text") or "").strip()
    if not text:
        return {"ok": False, "message": "Paste the firm's page first."}
    if not _web_address(text):
        return {"ok": False, "message": "That is not a web address. It starts with https://."}
    have = _already(text)
    if have:
        return {"ok": False, "message": f"{have} is already in your list."}
    d, group, line = _look(text)
    return {"ok": True, "group": group, "line": line, "name": _name_from(_host(text)), "titles": (d.get("trial_jobs") or [])[:5]}


def _add(b):
    text = str(b.get("text") or "").strip()
    if not text:
        return {"ok": False, "message": "Paste the firm's page first."}
    if not _web_address(text):
        return {"ok": False, "message": "That is not a web address. It starts with https://."}
    have = _already(text)
    if have:
        return {"ok": False, "message": f"{have} is already in your list."}
    d, group, line = _look(text)
    if group == "unreachable":
        return {"ok": False, "message": line}
    name = str(b.get("name") or "").strip()[:80] or _name_from(_host(text))
    url = text if "//" in text else "https://" + text
    row = {"name": name, "market": str(b.get("place") or "").strip()[:60], "website": url}
    if group == "auto":
        row.update(kind="teamtailor", feed=d["site"], active=True)
    else:
        row.update(kind="none", feed=url, active=False)
    data = _read()
    data.setdefault("recruiters", []).append(row)
    _write(data)
    return {"ok": True, "group": group, "firm": {"name": name, "market": row["market"]}, "undo": {"route": "undo_add", "name": name, "feed": row["feed"]}}


def _undo_add(b):
    data = _read()
    keep = [r for r in data.get("recruiters", []) if not (r.get("name") == b.get("name") and r.get("feed") == b.get("feed"))]
    if len(keep) == len(data.get("recruiters", [])):
        return {"ok": False, "message": "That firm is not on your list any more."}
    data["recruiters"] = keep
    _write(data)
    return {"ok": True}


ROUTES = {"check": _check, "add": _add, "undo_add": _undo_add}


def handle(path, body):
    fn = ROUTES.get(path.strip("/"))
    if fn is None:
        return 404, {"ok": False, "message": "not found"}
    try:
        return 200, fn(body if isinstance(body, dict) else {})
    except Exception as e:                       # noqa: BLE001 - the page gets a plain sentence, the detail goes to errors.log
        errlog.record(f"recruiters page, {path}", e)
        return 200, {"ok": False, "message": "Job Finder could not do that. Nothing was changed."}
