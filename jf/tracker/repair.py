"""Putting back a damaged marks.json or learned.json from its newest good backup (logging, second batch item 8).

Logging fix 2 sets a file that cannot be read aside as <name>.damaged-<time>.json and Job Finder carries on without it.
The dashboard then OFFERS to put back the newest backup in state\\backups that can be read; nothing happens until you
say yes. Marks are merged (the backup's marks, then every mark made since on top - newer wins), so nothing you did
after the backup is lost; learned.json is replaced by the backup (it is worked out from your rejections anyway). The
current file is backed up first, as at every write, and the damaged file is moved into state\\backups (kept, not
deleted), which ends the warning."""
import json
import os
import re

from jf.core import errlog
from jf.matching import learning
from jf.tracker import marks
from jf.core import safefile

STAMP = re.compile(r"-(\d{8})-(\d{6})")
RESTORABLE = ("marks", "learned")      # the tracker and bank files are set aside and named on the dashboard, but never put back by this module


def _target(kind):
    return {"marks": marks.marks_file(), "learned": learning.learned_file()}[kind]


def _good(kind, data):
    return (isinstance(data, dict) and isinstance(data.get("marks", {}), dict)) if kind == "marks" else isinstance(data, dict)


def _count(kind, data):
    return len(data.get("marks", {})) if kind == "marks" else len(data)


def _when(name):
    m = STAMP.search(name)
    if not m:
        return ""
    d, t = m.groups()
    return f"{int(d[6:])} {['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][int(d[4:6]) - 1]}, {t[:2]}:{t[2:4]}"


def good_backup(kind):
    """The newest backup of marks.json / learned.json that can be read: (path, data) or (None, None)."""
    target = _target(kind)
    folder = safefile.backups_of(target)
    found = []
    for p in sorted(folder.glob(f"{target.stem}-" + "[0-9]" * 8 + "-*" + target.suffix), reverse=True):
        try:
            data = json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if _good(kind, data):
            found.append((p, data, _count(kind, data)))
    if not found:
        return None, None
    most = max(n for _, _, n in found)
    for p, data, n in found:              # the newest one, unless it holds less than half of what an older one does (a saved wipe)
        if n * 2 >= most:
            return p, data
    return found[0][0], found[0][1]


def offers():
    """One offer per damaged file still lying beside the program: what would be put back."""
    out = []
    for name in safefile.damaged_files(marks.marks_file().parent):
        kind = name.split(".")[0]
        if kind not in RESTORABLE:
            out.append({"damaged": name, "file": f"{kind}.json", "backup": "", "when": "", "count": 0})
            continue
        p, data = good_backup(kind)
        out.append({"damaged": name, "file": f"{kind}.json", "backup": p.name if p else "",
                    "when": _when(p.name) if p else "", "count": _count(kind, data) if p else 0})
    return out


def restore(damaged):
    """Put back the newest good backup while coordinating with mark sync and tracker writes."""
    from jf.core.write_lock import profile_write_lock
    with profile_write_lock():
        return _restore_locked(damaged)


def _restore_locked(damaged):
    """Restore the selected damaged file; the caller holds the profile write lock."""
    if not isinstance(damaged, str) or not safefile.DAMAGED.match(damaged):
        return {"ok": False, "text": "That is not a damaged copy Job Finder knows."}
    kind = damaged.split(".")[0]
    if kind not in RESTORABLE:
        return {"ok": False, "text": f"{damaged} is kept as it is. Job Finder does not put this file back by itself; nothing was changed."}
    target = _target(kind)
    bad = target.parent / damaged
    if not bad.exists():
        return {"ok": False, "text": f"{damaged} is no longer there (moved or deleted already)."}
    p, data = good_backup(kind)
    if not p:
        return {"ok": False, "text": f"There is no readable copy of {kind}.json in state\\backups, so nothing was changed."}
    if kind == "marks":
        now = marks.load()                                    # what the page has sent since the file was set aside
        marks.save(marks.merge(data.get("marks", {}), now))
        text = (f"marks.json was put back from the copy of {_when(p.name)} ({len(data.get('marks', {}))} marks); "
                f"{len(now)} mark(s) made since were kept on top. Press F5 to see them.")
    else:
        learning.save(data)
        text = f"learned.json was put back from the copy of {_when(p.name)}."
    keep = safefile.backups_of(target) / damaged
    try:
        os.replace(bad, keep)
        text += f" The damaged file was moved to state\\backups\\{damaged} (kept, not deleted)."
    except OSError as e:
        text += f" The damaged file could not be moved ({type(e).__name__}); move or delete {damaged} yourself to end the warning."
    errlog.warn(f"repair: {kind}.json put back", None, text)
    return {"ok": True, "text": text}
