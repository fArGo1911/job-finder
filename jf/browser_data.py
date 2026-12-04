"""Save what only your browser knows, before an upgrade (MG.5; spec S67 element E2; DATA-MODELS U6).

Hidden employers and unsent drafts live in the browser's own storage and in no file here, so a cleared browser or an upgrade would lose
them. This module is the ENGINE side: it checks what the page sends and writes it to a NEW file, marks_exports/browser-<date>.json, and it
reads those files back for the upgrade. It never overwrites a file (a second save on the same day is browser-<date>-2.json), never touches
marks.json or any other file, and its file names cannot match the marks merge (that one takes only jobfinder-marks*.json). The button and the
route that call save() belong to the screen lane (jf/web/page.py and jf/web/server.py are not edited here).
Only counts are ever returned to the page or printed; nothing here logs a name or a draft.
BUILT here, not borrowed: no existing library does this."""
import json
import re
from datetime import date

from jf.core import paths
from jf.core import safefile

MAX_EMPLOYERS = 5000
MAX_NAME = 200
MAX_DRAFTS = 500
MAX_BYTES = 2_000_000
FOLDER = "marks_exports"
NAME = re.compile(r"^browser-\d{4}-\d{2}-\d{2}(-\d+)?\.json$")


class Refused(Exception):
    """The page sent something this module will not write. The message is plain English and holds no value from the payload."""


def clean(payload):
    """-> (hidden_employers, drafts, marks) checked and normalised, or Refused."""
    if not isinstance(payload, dict):
        raise Refused("The browser data was not in the expected form, so nothing was saved.")
    emp = payload.get("hidden_employers", [])
    if not isinstance(emp, list) or any(not isinstance(x, str) for x in emp):
        raise Refused("The list of hidden employers was not a list of names, so nothing was saved.")
    if len(emp) > MAX_EMPLOYERS:
        raise Refused("There are more hidden employers than this step can save (%d), so nothing was saved." % MAX_EMPLOYERS)
    seen, names = set(), []
    for x in emp:
        x = " ".join(x.split())[:MAX_NAME]
        if x and x.lower() not in seen:
            seen.add(x.lower())
            names.append(x)
    drafts = payload.get("drafts", [])
    if not isinstance(drafts, list) or len(drafts) > MAX_DRAFTS or any(not (isinstance(d, list) and len(d) == 2 and isinstance(d[0], str)) for d in drafts):
        raise Refused("The drafts were not in the expected form, so nothing was saved.")
    marks = payload.get("marks", {})
    if not isinstance(marks, dict):
        raise Refused("The marks copy was not in the expected form, so nothing was saved.")
    return sorted(names, key=str.lower), drafts, marks


def save(payload, folder=None, today=None):
    """Write the page's browser-only data to a new marks_exports/browser-<date>.json. -> {file, hidden_employers, drafts, marks} (counts only)."""
    names, drafts, marks = clean(payload)
    doc = {"schema": 1, "saved": (today or date.today()).isoformat(), "hidden_employers": names, "drafts": drafts, "marks": marks}
    text = json.dumps(doc, ensure_ascii=False, indent=1)
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise Refused("The browser data is too large to save in one file, so nothing was saved.")
    out = (folder if folder is not None else paths.P(FOLDER))
    out.mkdir(parents=True, exist_ok=True)
    stem = "browser-%s" % doc["saved"]
    target, n = out / (stem + ".json"), 1
    while target.exists():
        n += 1
        target = out / ("%s-%d.json" % (stem, n))
    safefile.write_atomic(target, text + "\n", newline="\n")
    return {"file": "%s/%s" % (FOLDER, target.name), "hidden_employers": len(names), "drafts": len(drafts), "marks": len(marks)}


def read_all(folder=None):
    """-> {hidden_employers: [...], drafts: [...], marks: {...}, files: n} merged over every browser-*.json (names: union; drafts: newest file wins per key;
    marks: the larger `t` wins). An unreadable file is skipped and counted in `unreadable`."""
    src = folder if folder is not None else paths.P(FOLDER)
    names, seen, drafts, marks, files, bad = [], set(), {}, {}, 0, 0
    def order(p):                                  # oldest first: browser-<date>.json, then -2, -3 (plain name sorting puts -2 before .json)
        m = re.match(r"browser-(\d{4}-\d{2}-\d{2})(?:-(\d+))?\.json$", p.name)
        return (m.group(1), int(m.group(2) or 1))
    for p in sorted((x for x in (src.iterdir() if src.is_dir() else []) if NAME.match(x.name)), key=order):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            e, dr, mk = clean(d)
        except (OSError, ValueError, Refused):
            bad += 1
            continue
        files += 1
        for x in e:
            if x.lower() not in seen:
                seen.add(x.lower())
                names.append(x)
        for k, v in dr:
            drafts[k] = v
        for k, v in mk.items():
            if not isinstance(v, dict):
                continue
            old = marks.get(k)
            if old is None or (isinstance(v.get("t"), (int, float)) and v.get("t", 0) >= (old.get("t", 0) if isinstance(old.get("t"), (int, float)) else 0)):
                marks[k] = v
    return {"hidden_employers": sorted(names, key=str.lower), "drafts": [[k, v] for k, v in drafts.items()], "marks": marks, "files": files, "unreadable": bad}
