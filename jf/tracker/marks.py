"""Your saved / rejected / reviewed marks, kept in a file next to the program so they outlast the browser.

The dashboard keeps marks in the browser. Its "Back up my marks" button writes jobfinder-marks.json to the folder
you set as dashboard.marks_folder in this profile's settings (with no setting nothing is read, so a second profile
never merges another profile's marks); on the next search Job Finder merges every such file into marks.json here, moves the file
to the marks_exports folder, and embeds the result in the new dashboard. So a cleared browser, a new
browser or a second PC loses nothing that was backed up.

Each mark is {saved, rejected, reviewed, t, job}: `t` is when it last changed (milliseconds), and the newest
change wins when two copies disagree - including 'un-saved', which is kept as a mark with every flag off.
`job` is a snapshot of a saved job, so a saved job stays in 2 Apply even after it drops out of the
search sources."""
import json
import shutil
from datetime import datetime
from pathlib import Path

from jf.core import safefile
from jf.core import paths


def marks_file():
    """marks.json in the profile, looked up at call time; a test may set marks.MARKS_FILE."""
    return globals().get("MARKS_FILE") or paths.P("marks.json")


def __getattr__(name):
    if name == "MARKS_FILE":
        return marks_file()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")



EXPORT_PATTERN = "jobfinder-marks*.json"
FLAGS = ("applied", "saved", "rejected", "reviewed")   # first one set wins as the job's status in history.json


def _bad(d):
    return not (isinstance(d, dict) and isinstance(d.get("marks", {}), dict))


def load():
    """Your marks. A marks.json that cannot be read is set aside as marks.damaged-<time>.json (jf/core/safefile.py) and
    {} is returned - it is never written over."""
    d, _ = safefile.read_json(marks_file(), _bad)
    return d.get("marks", {}) if d else {}


def save(marks):
    """Write marks.json (a dated copy of the old one goes to state\\backups first). Refuses (OSError) to write over a
    marks.json that cannot be read and could not be set aside."""
    _, ok = safefile.read_json(marks_file(), _bad)
    if not ok:
        raise OSError("marks.json cannot be read and could not be set aside, so it was not written over")
    safefile.write_atomic(marks_file(), json.dumps({"updated": datetime.now().isoformat(timespec="seconds"), "marks": marks},
                                                 ensure_ascii=False))


def _stamp(m):
    """When a mark last changed, in milliseconds. A number as it is; a time written as text ('2026-11-26T05:20:00', as the tracker importer also accepts) is read as a time;
    anything else is 0 (older than every real change), so one odd file never stops Saving your marks (R58-25)."""
    t = (m or {}).get("t") if isinstance(m, dict) else None
    if isinstance(t, bool):
        return 0
    if isinstance(t, (int, float)):
        return t
    try:
        return datetime.fromisoformat(str(t).strip().replace("Z", "+00:00")).timestamp() * 1000
    except (ValueError, TypeError, OSError, OverflowError):
        return 0


def merge(base, other, removed_fields=None):
    """Union mark snapshots by timestamp without dropping server-owned mail journals.

    Browser tabs may submit a newer partial mark that predates a mail confirmation. The
    newer user fields still win, while omitted application state and confirmation journals
    remain attached to the same job. A current client can name fields it intentionally removed;
    old clients that send no removal list keep the safer omission-means-unknown behaviour.
    """
    out = dict(base)
    removed_fields = removed_fields if isinstance(removed_fields, dict) else {}
    for key, m in (other or {}).items():
        if not isinstance(m, dict):
            continue
        current = out.get(key)
        if not isinstance(current, dict):
            out[key] = dict(m)
            continue
        newer = _stamp(m) > _stamp(current)
        winner, older = (m, current) if newer else (current, m)
        merged = dict(winner)
        removals = set()
        fields = removed_fields.get(key) if newer else None
        if isinstance(fields, (list, tuple)):
            removals = {field for field in fields
                        if isinstance(field, str) and field and not field.startswith("_") and field != "t"}
        # A client snapshot may omit fields that were added after that tab last loaded.
        # Keep the confirmed application facts when the incoming snapshot does not speak to them.
        for field in ("applied", "applied_at", "stage", "job", "info"):      # info: which job a decision was about; a partial newer mark without it must not lose it (MAIN4 fix 1)
            if field in removals:
                merged.pop(field, None)
            elif field not in merged and field in older:
                merged[field] = older[field]
        for field in removals:
            merged.pop(field, None)
        journals = {}
        # The persisted profile is the transaction authority, even when an older
        # browser tab gives its partial mark a newer timestamp. Incoming journals
        # can add events the profile has not seen, but cannot roll back a journal
        # transition such as Undo or a completed import.
        for source in (current.get("_mail_confirmations"), m.get("_mail_confirmations")):
            if isinstance(source, dict):
                for event_id, journal in source.items():
                    journals.setdefault(event_id, journal)
        if journals:
            merged["_mail_confirmations"] = journals
        # AZ-6.F20 (review of 1 Dec, MEDIUM 3): which CV went out is server-owned once you said it (jf/tracker/sent.py confirm writes it with a
        # copy and its SHA-256). A browser tab that loaded before the answer, and so sends the mark without it or with an older guess, never
        # removes or replaces it; the stored answer wins, else a confirmed answer the incoming copy carries.
        cv = next((c.get("cv_sent") for c in (current, m) if isinstance(c.get("cv_sent"), dict) and c["cv_sent"].get("confirmed") is True), None)
        if cv is not None:
            merged["cv_sent"] = cv
        out[key] = merged
    return out


GENERATION_FILE = ("state", "marks_generation.txt")


def generation(base=None, renew=False):
    """AZ-6.F42, F43: which generation of this profile's marks the page is talking to. The page keeps a copy of the marks in the browser and sends it
    back on load; after "Delete all my data" or "Replace everything" that copy must not flow back. The served profile id carries this token, and the
    page already sets its stored marks aside (never deletes them) when the id changes. A short random token in state/marks_generation.txt: a delete
    moves state away (a new token is made on the next read), a replace keeps state in place and renews it (renew=True). '' when it cannot be kept."""
    import secrets
    from jf.core.write_lock import profile_write_lock
    p = Path(base or paths.profile_dir()).joinpath(*GENERATION_FILE)

    def read():
        if p.is_file():
            got = p.read_text(encoding="utf-8").strip()
            if got:
                return got[:32]
        return ""
    try:
        if not renew:
            got = read()
            if got:
                return got
        with profile_write_lock():                 # re-review G: two first requests at the upgrade make one token, not two
            if not renew:
                got = read()
                if got:
                    return got
            token = secrets.token_hex(4)
            p.parent.mkdir(parents=True, exist_ok=True)
            safefile.write_atomic(p, token)
            return token
    except (OSError, TimeoutError):
        return ""


def status_of(m):
    return next((f for f in FLAGS if (m or {}).get(f)), "")


def carried(marks, live_keys):
    """Snapshots of saved jobs that the latest search did not return, so they stay in 2 Apply (the saved jobs)."""
    return [m["job"] for m in marks.values()
            if (m.get("saved") or m.get("applied")) and isinstance(m.get("job"), dict) and m["job"].get("key") not in live_keys]


def read_exports(folder):
    """Merge every jobfinder-marks*.json in `folder`, then move each to marks_exports/. Returns
    (merged marks, files merged, problems)."""
    merged, used, problems = {}, 0, []
    folder = Path(folder)
    if not folder.is_dir():
        return merged, used, problems
    keep = paths.P("marks_exports")
    for f in sorted(folder.glob(EXPORT_PATTERN)):
        try:
            d = json.loads(f.read_text(encoding="utf-8-sig"))
            marks = d.get("marks") if isinstance(d, dict) else None
            if not isinstance(marks, dict):
                raise ValueError("not a Job Finder marks file")
        except (ValueError, OSError) as e:
            problems.append(f"{f.name}: {e}")
            continue
        merged = merge(merged, marks)
        used += 1
        try:
            keep.mkdir(parents=True, exist_ok=True)
            dest = keep / f.name
            if dest.exists():
                dest = keep / f"{f.stem}-{datetime.now():%Y%m%d-%H%M%S}{f.suffix}"
            shutil.move(str(f), str(dest))
        except OSError as e:
            problems.append(f"{f.name} was read but could not be moved: {e}")
    return merged, used, problems


def sync(cfg):
    """Merge marks backed up from the dashboard into marks.json. Returns a one-line note ('' if nothing new)."""
    folder = ((cfg.get("dashboard", {}) or {}).get("marks_folder") or "").strip()
    if not folder:
        return ""   # no setting = no sync: never read a shared folder such as Downloads, another profile's file could be in it
    marks = load()
    new, used, problems = read_exports(folder)
    if used:
        marks = merge(marks, new)
        save(marks)
    bits = []
    if used:
        bits.append(f"{used} marks backup file(s) merged from {folder} - {len(marks)} marks in total")
    bits += [f"marks backup problem: {p}" for p in problems]
    return "; ".join(bits)
