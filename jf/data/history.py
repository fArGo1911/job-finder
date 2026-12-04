"""Settings history (S28, J14.3): the dated copies of a settings file, what each changed, and putting one back with Undo.

Copies are the ones jf/core/safefile.py already makes before every write (state/backups/<name>-<stamp>.json; for config.json also the older
config.backup-<stamp>.json beside it). Nothing here writes a copy by itself except the fresh copy made just before a put back.
  versions()     newest first, at most 10 per file; "changed" = the keys that differ from the NEXT NEWER version (the newest is compared with now)
  diff()         what putting a version back would change; for decisions and learned rules also what was decided after the version
  put_back()     mode "all" (the whole version), "keep_later" (decisions: entries made after the version stay), "exact" (decisions: as it was)
  put_back_one() one setting only
  undo()         the copy made just before the put back goes back, byte for byte
Secrets are never written back from an old copy. A copy with a newer schema than the program reads is listed and cannot be put back.
Kind: local files only."""
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

from jf.core import safefile

FILES = {"config": ("config.json", "All settings"), "employers": ("employers.json", "Employers to watch"), "recruiters": ("recruiters.json", "Recruiters"),
         "marks": ("marks.json", "Decisions"), "learned": ("learned.json", "Learned rules")}
SECRET_KEYS = ("api_key", "secret", "password", "token", "app_password", "client_secret")
MAX_SCHEMA = 1
LIMIT = safefile.KEEP
_STAMP = re.compile(r"(\d{8}-\d{6})")
_ISSUED = set()          # the copies a put back made just before it wrote: only these can be undone (an older copy would bring old keys back, A2 #15)
DECISION_FILES = ("marks", "learned")


def _file(profile, name):
    if name not in FILES:
        raise KeyError(name)
    return Path(profile) / FILES[name][0]


def _read(path):
    try:
        path = Path(path)
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
        if (path.name == "config.json" or path.name.startswith(("config-", "config.backup-"))) and isinstance(doc, dict):
            doc.pop("profile_summary", None)
        return doc
    except (OSError, ValueError):
        return None


def _entries(name, doc):
    """The dict whose keys are compared: the settings themselves, or the decisions inside marks.json / learned.json."""
    if isinstance(doc, dict) and name in DECISION_FILES and isinstance(doc.get("marks", doc.get("rules")), dict):
        return doc.get("marks", doc.get("rules"))
    return doc if isinstance(doc, dict) else {}


def _stamp_ms(stamp):
    return datetime.strptime(stamp, "%Y%m%d-%H%M%S").timestamp() * 1000


def _t(entry):
    t = entry.get("t") if isinstance(entry, dict) else None
    if not isinstance(t, (int, float)):
        return 0
    return t if t > 1e11 else t * 1000          # seconds or milliseconds


def files_present(profile):
    """The choices for 'What to put back': [{name, label}] for every file that has copies (All settings first)."""
    return [{"name": n, "label": lab} for n, (_, lab) in FILES.items() if versions(profile, n)]


def versions(profile, name, max_schema=MAX_SCHEMA):
    """-> [{id, stamp, when, changed, newer}] newest first (at most 10)."""
    path, profile = _file(profile, name), Path(profile)
    stem = path.stem
    found = list((profile / "state" / "backups").glob(f"{stem}-*.json"))
    if name == "config":
        found += list(profile.glob("config.backup-*.json"))
    rows = []
    for f in found:
        m = _STAMP.search(f.name)
        if m:
            rows.append((m.group(1), f.name, f))
    rows.sort(reverse=True)
    out, newer_doc = [], _entries(name, _read(path))
    for stamp, _, f in rows[:LIMIT]:
        doc = _read(f)
        cur = _entries(name, doc)
        keys = sorted(k for k in set(cur) | set(newer_doc) if cur.get(k) != newer_doc.get(k))
        out.append({"id": f.relative_to(profile).as_posix(), "stamp": stamp, "when": datetime.strptime(stamp, "%Y%m%d-%H%M%S").isoformat(timespec="minutes"),
                    "changed": keys[:6] if name not in DECISION_FILES else [], "changed_count": len(keys),
                    "newer": isinstance(doc, dict) and isinstance(doc.get("schema"), int) and doc["schema"] > max_schema})
        newer_doc = cur
    return out


def _version(profile, name, vid):
    f = Path(profile) / vid
    rows = {r["id"]: r for r in versions(profile, name)}
    if vid not in rows or not f.is_file():
        return None, None, None
    return f, rows[vid], _read(f)


def diff(profile, name, vid):
    """-> {same, lines:[{key, then, now}], all:[...], later:{total, saved, rejected, applied}|None}; {} when the version is not there."""
    f, row, doc = _version(profile, name, vid)
    if row is None:
        return {}
    then, now = _entries(name, doc), _entries(name, _read(_file(profile, name)))
    keys = sorted(k for k in set(then) | set(now) if then.get(k) != now.get(k))
    lines = [{"key": k, "then": then.get(k), "now": now.get(k)} for k in keys]
    later = None
    if name in DECISION_FILES:
        t0 = _stamp_ms(row["stamp"])
        new = [e for e in now.values() if _t(e) > t0]
        later = {"total": len(new), "saved": sum(1 for e in new if isinstance(e, dict) and e.get("saved")),
                 "rejected": sum(1 for e in new if isinstance(e, dict) and e.get("rejected")),
                 "applied": sum(1 for e in new if isinstance(e, dict) and e.get("applied"))}
    return {"same": not keys, "lines": lines[:6], "all": lines, "later": later, "newer": row["newer"]}


def _dump(doc, like):
    m = re.search(r"\n( +)\S", like)
    return json.dumps(doc, indent=len(m.group(1)) if m else None, ensure_ascii=False)


def _write(path, text):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _no_old_secrets(version, current):
    """The version with today's secret values (or none) in place of the old ones, at every depth (sources.x.api_key, mail.app_password)."""
    if isinstance(version, list):
        return [_no_old_secrets(v, None) for v in version]
    if not isinstance(version, dict):
        return version
    cur = current if isinstance(current, dict) else {}
    out = {}
    for k, v in version.items():
        if k in SECRET_KEYS:
            continue
        out[k] = _no_old_secrets(v, cur.get(k))
    for k in SECRET_KEYS:
        if k in cur:
            out[k] = cur[k]
    return out


def _guard(profile, name, vid, max_schema):
    f, row, doc = _version(profile, name, vid)
    if row is None:
        return None, {"ok": False, "text": "That version is not there any more."}
    if row["newer"] or (isinstance(doc, dict) and isinstance(doc.get("schema"), int) and doc["schema"] > max_schema):
        return None, {"ok": False, "text": "Made by a newer Job Finder: it cannot be put back."}
    if not isinstance(doc, dict):
        return None, {"ok": False, "text": "That version could not be read."}
    return (f, row, doc), None


def put_back(profile, name, vid, mode="all", max_schema=MAX_SCHEMA):
    """-> {ok, text, undo, removed}. A fresh copy of what is there now is made FIRST; `undo` is its path (give it to undo())."""
    got, err = _guard(profile, name, vid, max_schema)
    if err:
        return err
    f, row, doc = got
    path = _file(profile, name)
    current = _read(path)
    if diff(profile, name, vid)["same"]:
        return {"ok": False, "text": "This version is the same as now."}
    removed = 0
    if name in DECISION_FILES:
        key = "marks" if isinstance(doc.get("marks"), dict) else "rules"
        later = diff(profile, name, vid)["later"]["total"]
        mine = dict(doc.get(key, {}))
        if mode == "keep_later" and isinstance(current, dict):
            t0 = _stamp_ms(row["stamp"])
            mine.update({k: e for k, e in _entries(name, current).items() if _t(e) > t0})
        else:
            removed = later
        new_doc = dict(doc, **{key: mine})
        text = _dump(new_doc, f.read_text(encoding="utf-8-sig"))
    else:
        raw = f.read_text(encoding="utf-8-sig")
        clean = _no_old_secrets(doc, current)
        text = raw if clean == json.loads(raw) else _dump(clean, raw)
    kept = diff(profile, name, vid)["later"]["total"] if mode == "keep_later" and name in DECISION_FILES else 0
    copy = safefile.backup(path, force=True)
    _issue(copy)
    _write(path, text)
    return {"ok": True, "text": f"Settings put back to {row['when']}.", "undo": str(copy) if copy else "", "removed": removed,
            "kept_later": kept}


def put_back_one(profile, name, vid, key, max_schema=MAX_SCHEMA):
    """Put back only `key` from the version; every other key stays as it is now."""
    got, err = _guard(profile, name, vid, max_schema)
    if err:
        return err
    f, row, doc = got
    if key in SECRET_KEYS:
        return {"ok": False, "text": "Keys and passwords are never put back from an old copy."}
    if name == "config" and key == "profile_summary":
        return {"ok": False, "text": "CV text is no longer stored in settings."}
    path = _file(profile, name)
    current = _read(path)
    if not isinstance(current, dict) or current.get(key) == doc.get(key):
        return {"ok": False, "text": "This setting is the same as now."}
    if key in doc:
        current[key] = _no_old_secrets(doc[key], current.get(key))
    else:
        current.pop(key, None)
    copy = safefile.backup(path, force=True)
    _issue(copy)
    _write(path, _dump(current, path.read_text(encoding="utf-8-sig")))
    return {"ok": True, "text": f"{key} put back to {row['when']}.", "undo": str(copy) if copy else ""}


def _issue(copy):
    if copy:
        try:
            _ISSUED.add(str(Path(copy).resolve()).lower())
        except OSError:
            pass


def undo(profile, name, copy):
    """The copy made just before the put back becomes current again, byte for byte (what is there now is copied aside first)."""
    path, copy = _file(profile, name), Path(copy)
    try:
        real, prof = copy.resolve(), Path(profile).resolve()
        ok = (real.is_file() and real.name.startswith((path.stem + "-", path.stem + ".backup-")) and real.suffix == ".json"
              and (real.parent == prof / "state" / "backups" or (name == "config" and real.parent == prof and real.name.startswith("config.backup-"))))
    except OSError:
        ok = False
    if ok and str(real).lower() not in _ISSUED:                 # only a copy a put back made just before it wrote: an older dated copy would bring old keys and passwords back
        ok = False
    if not ok:                      # only one of this file's own dated copies: never any other file
        return {"ok": False, "text": "There is nothing to undo."}
    safefile.backup(path, force=True)
    tmp = path.with_name(path.name + ".tmp")
    shutil.copyfile(copy, tmp)
    tmp.replace(path)
    return {"ok": True, "text": "Put back as it was."}
