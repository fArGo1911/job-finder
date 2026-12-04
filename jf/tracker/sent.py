"""AZ-6.F20, F21 (A-to-Z audit, 1 Dec 2026; CV-SENT-01): which CV went out is what YOU say, kept with a copy and its fingerprint.

Before: "I applied" recorded the tailored file made for the job, or the CV the program suggested, as "CV sent", never asked, and kept only a name, so
a file edited or deleted later still counted as sent. Now:
  * "I applied" records nothing about the CV. Until you answer, the application says "CV sent: not recorded".
  * You answer on the Apply row: one of the CVs Job Finder lists (the main CV, the versions in the cvs folder, the file made for this job), or
    "Not sure". confirm() stores your answer on the mark (marks.json, the one source of truth; the tracker copies it on its next import):
      {"file", "label", "tailored", "confirmed": true, "confirmed_at", "sha256", "copy"}
    and keeps a copy of exactly that file in tracker/sent/<job>/ with its SHA-256, so a later edit or deletion of the CV never changes the record.
    "Not sure" is stored as {"confirmed": true, "unknown": true}: answered, and the answer is "not known".
  * Only a file from that list can be named (never a path the page sends); a file that is gone or unreadable is refused with a plain sentence.
Older applications keep what they had; their guessed name is shown as "(not confirmed)" and never counts in "which CV works" (outcomes.py, made.py).
BUILT because: hashlib and shutil from the standard library do it; the receipt idea (a copy and a fingerprint of what was sent) follows the tracker's
own mail-confirmation journal. Kind: local files only; nothing leaves the PC."""
import hashlib
import re
import shutil
import time
from datetime import datetime
from pathlib import Path

from jf import i18n, live_words
from jf.core import paths

from . import importer, marks as marks_store, model, store

CHUNK = 1 << 20


def confirmed(cv):
    """True when the person said which CV went out (or said they do not know)."""
    return isinstance(cv, dict) and cv.get("confirmed") is True


def sha256_of(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def choices(mark, cv_list=None):
    """[{file, label, tailored}] the person may name for this application: the file made for this job first, then every CV Job Finder lists.
    `cv_list` is the list of CVs ([{file, label}]) and comes from the caller (jf/data/tracker_routes.py reads it from jf.cv): the tracker does not import the cv package (layers)."""
    out = []
    tl = (mark or {}).get("tailored") if isinstance((mark or {}).get("tailored"), dict) else None
    if tl and tl.get("name"):
        out.append({"file": f"cv-tailored/{tl['name']}", "label": tl["name"], "tailored": True})
    for v in cv_list or []:
        out.append({"file": v["file"], "label": v["label"], "tailored": False})
    seen, uniq = set(), []
    for c in out:
        if c["file"] not in seen:
            seen.add(c["file"])
            uniq.append(c)
    return uniq


def _path_of(rel):
    p = Path(rel)
    return p if p.is_absolute() else paths.profile_dir() / rel


def _folder_name(key):
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(key))[:64] or "job"


def _keep_copy(src, dest, digest):
    """Make dest an exact copy of src whose SHA-256 is `digest` (review of 1 Dec, LOW 4). A copy already there is kept only when its own hash
    matches (one cut short by a crash or a full disk is made again). The copy is written under a temporary name, checked, and only then put in
    place with os.replace, so dest is never a part-written file. OSError when the copied bytes do not match (the CV changed during the copy)."""
    import os
    if dest.is_file():
        try:
            if sha256_of(dest) == digest:
                return
        except OSError:
            pass
    tmp = dest.with_name(f".{dest.name}.{os.getpid()}.part")
    try:
        shutil.copy2(src, tmp)
        if sha256_of(tmp) != digest:
            raise OSError("the CV changed while it was being copied")
        os.replace(tmp, dest)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def confirm(key, file=None, unknown=False, cv_list=None, folder=None):
    """Record the person's answer for one application. -> {"ok": True, "cv_sent": {...}} or {"ok": False, "code", "error"}.
    `file` must be one of choices(); `unknown` records "Not sure". The mark must say applied."""
    from jf.core.write_lock import profile_write_lock
    with profile_write_lock():
        all_marks = marks_store.load()
        mark = all_marks.get(key)
        if not isinstance(mark, dict) or not mark.get("applied"):
            return {"ok": False, "code": "not_applied", "error": i18n.t("tracker.cvsent.not_applied", live_words.language())}
        now = model.iso(datetime.now())
        if unknown:
            cv = {"file": None, "label": None, "tailored": False, "confirmed": True, "unknown": True, "confirmed_at": now, "sha256": None, "copy": None}
        else:
            pick = next((c for c in choices(mark, cv_list) if c["file"] == file), None)
            if pick is None:
                return {"ok": False, "code": "not_listed", "error": i18n.t("tracker.cvsent.not_listed", live_words.language())}
            src = _path_of(pick["file"])
            try:
                digest = sha256_of(src)
                tracker = store.tracker_dir(folder)
                dest_dir = tracker / "sent" / _folder_name(key)
                dest_dir.mkdir(parents=True, exist_ok=True)
                dest = dest_dir / f"{digest[:12]}-{src.name}"
                _keep_copy(src, dest, digest)
            except OSError:
                return {"ok": False, "code": "unreadable", "error": i18n.t("tracker.cvsent.unreadable", live_words.language())}
            cv = {"file": pick["file"], "label": pick["label"], "tailored": pick["tailored"], "confirmed": True, "confirmed_at": now, "sha256": digest,
                  "copy": dest.relative_to(tracker.parent).as_posix() if tracker.parent in dest.parents else dest.as_posix()}
        mark["cv_sent"] = cv
        mark["t"] = int(time.time() * 1000)
        marks_store.save(all_marks)
        importer.import_from_file(marks_store.marks_file(), folder=folder)
    return {"ok": True, "cv_sent": cv}
