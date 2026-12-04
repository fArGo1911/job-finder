"""Made for jobs (S31, round 4 item 3): every CV and cover letter Job Finder made, one row per job, read from what is already on disk, never from a new store of documents.

Where the facts come from (all read only, except the list of rows the person removed from the list):
  marks.json `tailored` {cv, name, at}        the CV made for a job (cv-tailored/<name>, and its PDF twin when there is one)
  cover_letters/letter_versions.json          each saved letter, by job key
  cover_letters/*.txt, cv-tailored/* with no job record   old files: grouped as "Made by an earlier Job Finder"
  last_results.json (or the copy kept with the mark)   the job's title and employer
  tracker/applications.json `cv_sent`          "Sent: yes" only when it names one of the row's files (never inferred from "I applied")
  <file>.sources.json beside a file            Check before sending: each line and where it came from
  state/cv_index.json {"hidden": [...]}        rows the person took off the list (the files stay where they are; Undo puts the row back)

Only files inside cv-tailored/ and cover_letters/ are ever opened, named by a reference like `cv-tailored/A.docx` that this module hands out; a path from the page is checked
against the folders first. Nothing here goes online, uses an AI or writes a CV or letter text to a log. The page never draws a reference (S31.4)."""
import json
import os
import re
import subprocess
from jf import launch
import unicodedata
from pathlib import Path

from jf import advert_store
from jf.core import paths
from jf.core import safefile

FOLDERS = ("cv-tailored", "cover_letters")
DOC = (".docx", ".pdf", ".txt")
SKIP = ("letter_versions.json",)
INDEX = "state/cv_index.json"


def _root():
    return Path(paths.profile_dir())


def _json(name, default):
    try:
        d = json.loads((_root() / name).read_text(encoding="utf-8-sig"))
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


def _hidden():
    h = _json(INDEX, {}).get("hidden")
    return [str(k) for k in h] if isinstance(h, list) else []


def _set_hidden(keys):
    f = _root() / INDEX
    f.parent.mkdir(parents=True, exist_ok=True)
    data = _json(INDEX, {})
    data["hidden"] = list(keys)
    data.setdefault("schema", 1)
    safefile.write_atomic(f, json.dumps(data, indent=1, ensure_ascii=False))


def resolve(ref):
    """`cv-tailored/x.docx` -> the Path, or None. A path with '..', an absolute path, another folder, a temporary Word file or a missing file is not one Job Finder made."""
    rel = str(ref or "").replace("\\", "/")
    parts = rel.split("/")
    if len(parts) != 2 or parts[0] not in FOLDERS or ".." in parts or not parts[1] or parts[1].startswith("~$") or ":" in parts[1]:
        return None
    p = _root() / parts[0] / parts[1]
    return p if p.is_file() else None


def _plain(text):
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def _fits(row, text):
    words = _plain(f"{row['title']} {row['employer']}").split()
    return all(any(w.startswith(t) for w in words) for t in _plain(text).split())


def _kind(name):
    return "pdf" if name.lower().endswith(".pdf") else "cv"


def _file(ref, kind, at):
    p = _root() / ref
    return {"ref": ref, "kind": kind, "name": Path(ref).name, "exists": p.is_file(), "at": str(at or "")[:10]}


def build(find="", cv="", sort="newest"):
    """-> {ok, jobs, count_jobs, count_documents, count_missing, total_jobs, filter_cv, sort}. One row per job, newest first (or by employer, then newest)."""
    marks = _json("marks.json", {}).get("marks")
    marks = marks if isinstance(marks, dict) else {}
    try:
        results = advert_store.last_jobs(_root() / "last_results.json")     # ADVERT-STORE-01 part 2: from the store when it holds exactly that file
    except (OSError, ValueError, AttributeError):
        results = None
    results = {j.get("key"): j for j in results if isinstance(j, dict)} if isinstance(results, list) else {}
    versions = _json("cover_letters/letter_versions.json", {}).get("jobs")
    versions = versions if isinstance(versions, dict) else {}
    apps = _json("tracker/applications.json", {}).get("applications")
    apps = apps if isinstance(apps, dict) else {}
    hidden = set(_hidden())
    rows, used = {}, set()

    def row(key):
        if key not in rows:
            job = results.get(key) or ((marks.get(key) or {}).get("job") if isinstance((marks.get(key) or {}).get("job"), dict) else None) or {}
            rows[key] = {"key": key, "title": str(job.get("title") or ""), "employer": str(job.get("employer") or ""), "job_gone": not job, "orphan": False, "from_cv": None, "from_cv_name": None,
                         "from_entries": False, "made_at": "", "made_date": "", "sent": None, "files": []}
        return rows[key]

    for key, m in marks.items():
        t = (m or {}).get("tailored") if isinstance(m, dict) else None
        if not isinstance(t, dict) or not t.get("name") or str(t["name"]).startswith("~$"):
            continue
        r = row(str(key))
        ref = "cv-tailored/" + Path(str(t["name"])).name
        r["files"].append(_file(ref, "cv", t.get("at")))
        used.add(ref)
        twin = str(Path(ref).with_suffix(".pdf")).replace("\\", "/")
        if ref.lower().endswith(".docx") and resolve(twin):
            r["files"].append(_file(twin, "pdf", t.get("at")))
            used.add(twin)
        if not r["title"]:                                             # R101-3: the job is no longer listed: the name kept with the made file
            r["title"], r["employer"] = str(t.get("title") or ""), str(t.get("employer") or "")
        r["from_cv"] = str(t.get("cv") or "") or None
        r["from_cv_name"] = cv_name(r["from_cv"]) or None
        r["from_entries"] = not r["from_cv"]
        r["made_at"] = max(r["made_at"], str(t.get("at") or "")[:10])
        r["made_date"] = str(t.get("at") or "")[:10]            # the Made line says when the CV was made; a later letter only moves the row up the list
    for key, vs in versions.items():
        for v in vs if isinstance(vs, list) else []:
            ref = str((v or {}).get("file") or "")
            if not ref or ref in used:
                continue
            r = row(str(key))
            if not r["title"] and isinstance(v, dict):                  # R58-8: a letter whose job is not in the results still names its job
                r["title"], r["employer"] = str(v.get("title") or ""), str(v.get("employer") or "")
            r["files"].append(_file(ref, "letter", v.get("time")))
            used.add(ref)
            r["made_at"] = max(r["made_at"], str(v.get("time") or "")[:10])
            r["made_date"] = r["made_date"] or str(v.get("time") or "")[:10]
    for folder in FOLDERS:                                              # old files with no job record, one row per file stem (a Word file and its PDF together)
        d = _root() / folder
        if not d.is_dir():
            continue
        for p in sorted(d.iterdir()):
            ref = f"{folder}/{p.name}"
            if not p.is_file() or p.name.startswith("~$") or p.name in SKIP or p.suffix.lower() not in DOC or ref in used or p.name.endswith(".sources.json"):
                continue
            kind = "letter" if folder == "cover_letters" else _kind(p.name)
            r = row(f"orphan:{folder}/{p.stem}")
            r.update(orphan=True, title=p.stem, job_gone=False)
            r["files"].append(_file(ref, kind, ""))
            r["made_at"] = max(r["made_at"], __import__("datetime").datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d"))
            r["made_date"] = r["made_at"]
    for key, r in rows.items():                                         # sent: only when an application's cv_sent names one of this row's files
        rec = (apps.get(key) or {}).get("cv_sent") if isinstance(apps.get(key), dict) else None
        sent = rec.get("file") if isinstance(rec, dict) and rec.get("confirmed") is True else None      # AZ-6.F20: only what you confirmed you sent
        if sent and sent in {f["ref"] for f in r["files"]}:
            r["sent"] = str((apps[key] or {}).get("applied_at") or "")[:10] or None
        r["files"].sort(key=lambda f: {"cv": 0, "pdf": 1, "letter": 2}[f["kind"]])
    shown = [r for k, r in rows.items() if k not in hidden]
    total = len(shown)
    if cv:
        shown = [r for r in shown if r["from_cv"] == cv]
    if find and str(find).strip():
        shown = [r for r in shown if _fits(r, find)]
    shown.sort(key=lambda r: r["made_at"], reverse=True)
    if sort == "employer":
        shown.sort(key=lambda r: _plain(r["employer"] or "~"))
    shown.sort(key=lambda r: r["orphan"])                          # files of an earlier Job Finder come last, in the order above
    docs = sum(len(r["files"]) for r in shown)
    missing = sum(1 for r in shown for f in r["files"] if not f["exists"])
    return {"ok": True, "jobs": shown, "count_jobs": len(shown), "count_documents": docs, "count_missing": missing, "total_jobs": total, "filter_cv": cv or "", "sort": sort if sort == "employer" else "newest"}


def _start(path):
    launch.open_file(path)


def _select(path):
    launch.reveal(path)


def _refuse(code):
    return {"ok": False, "code": code}


def open_file(ref):
    p = resolve(ref)
    if not p:
        return _refuse("missing")
    try:
        _start(p)
    except (OSError, AttributeError):
        return _refuse("open")
    return {"ok": True}


def open_folder(ref):
    p = resolve(ref)
    if not p:
        return _refuse("missing")
    try:
        _select(p)
    except (OSError, AttributeError):
        return _refuse("open_folder")
    return {"ok": True}


def remove(key):
    """Take one row off the list. The files stay where they are. -> {ok, undo}."""
    key = str(key or "")
    if not key:
        return _refuse("bad_key")
    h = _hidden()
    if key not in h:
        _set_hidden(h + [key])
    return {"ok": True, "undo": key}


def undo(key):
    key = str(key or "")
    h = _hidden()
    if key not in h:
        return _refuse("nothing_to_undo")
    _set_hidden([k for k in h if k != key])
    return {"ok": True}


def cv_name(ref):
    """The CV's name for a person: what is in brackets in its file name (the CV manager's label), else the file name without folder or ending. Never a path (S31: no folder is drawn)."""
    stem = Path(str(ref or "").replace("\\", "/")).stem
    m = re.search(r"\(([^)]+)\)", stem)
    return (m.group(1).strip() if m else stem).strip()


def _sentences_of(path):
    """The lines recorded beside a file: [{text, source}], or None when nothing was recorded. A record the Tailor wrote with no added line is []."""
    src = Path(path).with_name(Path(path).stem + ".sources.json")
    try:
        d = json.loads(src.read_text(encoding="utf-8-sig"))
        rows = d.get("sentences") if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None
    if not isinstance(rows, list):
        return None
    return [{"text": str(x.get("text") or ""), "source": str(x.get("source") or "")} for x in rows if isinstance(x, dict)]


def details(ref):
    """Check before sending for one file: the lines saved beside it and where each came from; lines is None when it was not recorded for this file."""
    p = resolve(ref)
    if not p:
        return _refuse("missing")
    return {"ok": True, "lines": _sentences_of(p)}
