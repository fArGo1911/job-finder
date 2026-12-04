"""Back up Job Finder: one dated zip of the whole folder on your Desktop (More > Back up Job Finder; the owner, 17 Nov 2026).

What goes in: everything in the Job Finder folder - the program, settings, your CV, history, marks, state\\, imports.
What stays out: the .git folder (the change history can hold an old key), .venv and __pycache__ (Install.bat rebuilds
them), *.pyc and half-written *.tmp files. Your mail, Apify and job-site keys are in Windows Credential Manager, not in files, so
they are never in the zip; any key still found in a settings file is blanked in the copy that goes into the zip (R-04). The zip is written under a temporary name and renamed when complete, then opened again and
checked. Nothing in the Job Finder folder is changed. How to restore: SYSTEM.md section 9."""
import datetime
import os
import re
import sqlite3
import sys
import tempfile
import zipfile
from pathlib import Path

from jf import i18n
from jf.core import errlog, paths
from jf.profile import config_secrets

SKIP_DIRS = {".venv", "__pycache__", ".pytest_cache", ".git"}      # .git: the change history holds old file versions, so it can hold an old key (R-04)
SKIP_SUFFIXES = {".pyc", ".tmp"}
DB_SUFFIXES = {".db", ".sqlite", ".sqlite3"}
CLOUD_FOLDERS = ("onedrive", "dropbox", "google drive", "googledrive", "icloud", "box sync", "pcloud", "sync.com")


def synced(folder):
    """True when the folder is inside a cloud-synced folder (OneDrive, Dropbox ...), judged from its path."""
    return any(c in str(folder).lower() for c in CLOUD_FOLDERS)


def _profile_language():
    """The language of this profile's pages (English when there is no profile or no setting)."""
    try:
        from jf.core import load_json
        return i18n.language(load_json(paths.P("config.json"), {}))
    except Exception as e:       # noqa: BLE001 - the reference language is the fallback
        errlog.warn("backup._profile_language", e, "The program carried on with a default.")
        return i18n.REFERENCE


def privacy_note(folder, lang=None):
    """The plain truth about where a backup goes (D-72). A backup is not encrypted and has no password. Said in `lang` (the profile's language; English when None).
    The English rows bk.* of the catalogue hold the sentences."""
    note = i18n.t("bk.note_head", lang, contains=i18n.t("bk.contains", lang))
    if synced(folder):
        note += i18n.t("bk.note_synced", lang, where=str(folder))
    else:
        note += i18n.t("bk.note_unsure", lang, where=str(folder)) + i18n.t("bk.note_unsure2", lang)
    return note + i18n.t("bk.note_off", lang)


def desktop():
    """Your real Desktop folder (on this PC it is under OneDrive), as Windows itself reports it."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf) == 0 and buf.value:   # CSIDL_DESKTOPDIRECTORY
                return Path(buf.value)
        except Exception as e:
            errlog.warn("backup.desktop", e, "The program carried on with a default.")
            pass
    return Path.home() / "Desktop"


BACKUPS_DIR = "backups"


def default_dir(base=None):
    """Where backups go unless the person chose a folder: a 'backups' folder INSIDE this profile (never a global Desktop or OneDrive path)."""
    return Path(base or paths.profile_dir()) / BACKUPS_DIR


def files(base=None, managed_only=False):
    """Every file to back up, as paths relative to the Job Finder folder."""
    base = base or paths.profile_dir()
    from . import data_reset
    if managed_only:
        managed = {entry.name for entry in data_reset._data_entries(base, managed_only=True)}
    for root, dirs, names in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not (Path(root) == Path(base) and d == BACKUPS_DIR))   # not earlier backups
        if managed_only:
            if Path(root) != Path(base) and data_reset.PROFILE_FILES.issubset(names):
                dirs.clear()
                continue
            dirs[:] = [d for d in dirs if (Path(root) / d).relative_to(base).parts[0] in managed
                       and (Path(root) / d).resolve() == (Path(root) / d).absolute()]
        for n in sorted(names):
            p = Path(root) / n
            rel = p.relative_to(base)
            if managed_only and (rel.parts[0] not in managed or p.resolve() != p.absolute()):
                continue
            low = p.name.lower()
            if n == data_reset.NO_LEGACY_UNDO or "vault" in low:                  # R96-5: a vault file (also the test seam's state/test_vault.json) never goes into a backup
                continue
            if p.suffix.lower() not in SKIP_SUFFIXES and not any(low.endswith(d + x) for d in DB_SUFFIXES for x in ("-wal", "-shm", "-journal")):
                yield rel


def snapshot_db(src, dst):
    """One consistent copy of a SQLite file through SQLite's own backup call (a raw copy can catch it mid-write)."""
    from urllib.parse import quote
    a = sqlite3.connect(f"file:{quote(Path(src).as_posix(), safe='/:')}?mode=ro", uri=True, timeout=10)
    try:
        b = sqlite3.connect(str(dst))
        try:
            a.backup(b)
        finally:
            b.close()
    finally:
        a.close()


SAFETY = "Job Finder safety copy"          # J-M9: the copy a restore makes of today's files, named so it is never taken for a backup (and still listed)
PREFIXES = ("Job Finder backup", SAFETY)


def target(dest_dir, today=None, prefix="Job Finder backup"):
    """'Job Finder backup 2026-11-17 14.05.zip' (the time is part of the name, so two backups of one day never look alike); a date given on its own
    (tests, a fixed day) names the day only, and a second one the same minute or day gets ' (2)', ' (3)' ..."""
    if today is None or isinstance(today, datetime.datetime):
        now = today or datetime.datetime.now()
        stem = f"{prefix} {now.date().isoformat()} {now:%H.%M}"
    else:
        stem = f"{prefix} {today.isoformat()}"
    out, n = Path(dest_dir) / f"{stem}.zip", 2
    while out.exists():
        out, n = Path(dest_dir) / f"{stem} ({n}).zip", n + 1
    return out


ID_FILE = "profile_id.txt"


def profile_id(base, create=False):
    """The id of this profile ('' = none yet), kept in profile_id.txt in its folder and carried in every backup. create=True makes one if missing."""
    p = Path(base) / ID_FILE
    try:
        text = p.read_text(encoding="utf-8").strip()
    except OSError:
        text = ""
    if text or not create:
        return text
    import uuid
    new = uuid.uuid4().hex
    try:
        p.write_text(new + "\n", encoding="utf-8")
    except OSError:
        return ""
    return new


def _manifest_entry(rel, src, data=None):
    """{path, sha256, schema} for one of the person's data files (not the program, .git or state), hashed over the bytes that went into the zip: `data` when the file was
    changed on the way in (a key blanked), else the file itself."""
    import hashlib
    from .data import restore
    if not restore._is_data(rel.parts[0]):
        return None
    h = hashlib.sha256()
    if data is not None:
        h.update(data)
    else:
        with open(src, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    return {"path": rel.as_posix(), "sha256": h.hexdigest(), "schema": 1}


def _manifest_text(listed, base):
    """manifest.json (S23, DATA-MODELS 5): when it was made, by which version, what it holds, and a hash per data file, so a restore can check it."""
    import json
    from . import polite
    from .data import restore
    held = {}
    for e in listed:
        try:
            held[e["path"]] = (Path(base) / e["path"]).read_bytes() if e["path"] in ("marks.json", "tracker/applications.json", "evidence/bank.json") else None
        except OSError:
            held[e["path"]] = None
    return json.dumps({"created": datetime.datetime.now().isoformat(timespec="seconds"), "program_version": polite.APP_VERSION, "version_scheme": "public",
                       "counts": restore.counts_of(held), "files": listed}, indent=1)


def _is_log(rel):
    from .data import restore
    if restore._is_data(rel.parts[0]):          # the person's own data keeps its bytes (the manifest holds their hash)
        return False
    low = rel.name.lower()
    return low.endswith((".log", ".jsonl")) or bool(re.search(r"\.log\.\d+$", low))


def _searching_elsewhere():
    """A search in ANOTHER process holds the lock and may be rewriting the files. The lock's own holder is not 'a search writing': job_finder.main
    takes the lock for its own search and asks for the backup while still holding it (AZ silent C1: make() refused its own search before)."""
    from . import search_lock
    held = search_lock.holder()
    if not held:
        return False
    try:
        return int(held.get("pid", 0)) != os.getpid()
    except (TypeError, ValueError):
        return True


def make(dest_dir=None, base=None, today=None, prefix="Job Finder backup", *, managed_only=False):
    """Write the zip. Returns {ok, path, files, mb, text} in plain words."""
    if base is None and _searching_elsewhere():
        return {"ok": False, "busy": True, "text": "A search is running and writing your files, so no backup was made. Try again when it has finished."}
    base = base or paths.profile_dir()
    if managed_only and Path(base).resolve() != Path(base).absolute():
        return {"ok": False, "text": "Open the profile directly before downloading its data."}
    dest_dir = Path(dest_dir) if dest_dir else default_dir(base)
    if dest_dir == default_dir(base):
        try:
            dest_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
    if not dest_dir.is_dir():
        return {"ok": False, "text": f"The folder {dest_dir} was not found. Nothing was written."}
    profile_id(base, create=True)           # the backup says whose it is (review 47); a folder that cannot be written to just has none
    out = target(dest_dir, today, prefix)
    part = out.with_name(out.name + ".part")
    count, skipped, listed = 0, [], []
    try:
        from .profile import cv_summary
        cv_summary.migrate(Path(base) / "config.json")
        with tempfile.TemporaryDirectory() as tmpdb, zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for rel in files(base, managed_only):
                try:
                    src = base / rel
                    if rel.suffix.lower() in DB_SUFFIXES:      # a database goes in as one consistent copy
                        copy = Path(tmpdb) / "db"
                        try:
                            snapshot_db(src, copy)
                            src = copy
                        except sqlite3.DatabaseError as e:
                            if isinstance(e, sqlite3.OperationalError) and "lock" in str(e).lower():
                                raise
                            # not a readable database (a damaged copy set aside, or a file that only has a .db name): kept as it is
                    member, data = str(Path("JobFinder") / rel).replace("\\", "/"), None
                    if rel.suffix.lower() == ".json" and (rel.name.lower() == "config.json" or rel.name.lower().startswith(("config.backup-", "config-"))):     # a key still in a settings file stays out of the zip
                        raw = Path(src).read_bytes()
                        text = raw.decode("utf-8-sig")
                        clean = config_secrets.redacted_text(text)
                        data = raw if clean == text else clean.encode("utf-8")      # no key: the file byte for byte (CRLF kept; the manifest hash is of these bytes)
                        z.writestr(member, data)
                    elif _is_log(rel):                          # audit 11 H3: a key that reached a log stays out of the zip
                        data = errlog.scrub(Path(src).read_bytes().decode("utf-8", errors="replace")).encode("utf-8")      # bytes, not text mode: line ends are kept
                        z.writestr(member, data)
                    else:
                        z.write(src, Path("JobFinder") / rel)
                    count += 1
                    entry = _manifest_entry(rel, src, data)
                    if entry:
                        listed.append(entry)
                except (OSError, sqlite3.Error):          # a file another program holds open; named in the answer
                    skipped.append(str(rel))
                    try:
                        (Path(tmpdb) / "db").unlink()
                    except OSError:
                        pass
            z.writestr(ZIP_ROOT + "manifest.json", _manifest_text(listed, base))      # last: it lists what was really written
        with zipfile.ZipFile(part) as z:  # check it before it gets its real name
            bad = z.testzip()
            if bad or len(z.namelist()) != count + 1:
                raise OSError(f"the check after writing failed ({bad or 'file count'})")
        part.replace(out)
    except Exception as e:
        try:
            part.unlink()
        except OSError:
            pass
        return {"ok": False, "text": f"The backup could not be made: {e}. Nothing was left behind."}
    mb = out.stat().st_size / 1e6
    lg = _profile_language()
    where = i18n.t("bk.where_default", lg) if dest_dir == default_dir(base) else i18n.t("bk.where_in", lg, place=dest_dir)     # C5: not 'folder', t()'s own argument
    saved = (i18n.t("bk.saved_one", lg, name=out.name, where=where, mb=f"{mb:.1f}") if count == 1
             else i18n.t("bk.saved", lg, name=out.name, where=where, mb=f"{mb:.1f}", count=count))
    text = (saved + "\n" +i18n.t("bk.keys_note", lg) + " " + i18n.t("bk.keys_note2", lg)
            + f"\n{privacy_note(dest_dir, lg)}")
    if skipped:
        text += "\n" + i18n.t("bk.skipped", lg, files=", ".join(skipped[:5]))
    # review 0425 B1: a file another program held open is not in the zip, so this backup is partial (the zip is kept: it holds the rest)
    return {"ok": True, "partial": bool(skipped), "path": str(out), "files": count, "mb": round(mb, 1), "skipped": skipped, "text": text}


# ---- Automatic backup (the owner, 17 Nov 2026: "it should be an automatic one ... Default should be 24 hours"). No Windows
# task of its own (rule 2): it is checked after every search (the scheduled ones run twice a day), when the dashboard
# starts and once an hour while it is open; a backup is made only when the newest automatic one is older than the
# setting (Settings > 4. Reminders, kept in marks.json as 'pref:backup'; 0 = off). The newest AUTO_KEEP are kept, in
# their own folder on the Desktop; the manual backups (More > Back up Job Finder) are never touched.
AUTO_DIR = "Job Finder automatic backups"
AUTO_KEEP = 7
DEFAULT_HOURS = 24
_auto_lock = __import__("threading").Lock()


def every_hours():
    """The setting: hours between automatic backups (0 = off)."""
    from jf.tracker import marks
    try:
        h = float((marks.load().get("pref:backup") or {}).get("hours", DEFAULT_HOURS))
    except (TypeError, ValueError):
        h = DEFAULT_HOURS
    return max(0.0, min(h, 24 * 30))


def _autos(folder):
    try:
        return sorted(Path(folder).glob("Job Finder backup *.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return []


def last_auto(dest_root=None, base=None):
    """The newest automatic backup: {"at": "2026-11-17T07:03", "name", "mb"} or None - for Settings."""
    found = _autos((Path(dest_root) if dest_root else default_dir(base)) / AUTO_DIR)
    if not found:
        return None
    st = found[0].stat()
    return {"at": datetime.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="minutes"), "name": found[0].name,
            "mb": round(st.st_size / 1e6, 1)}


def auto(dest_root=None, base=None, now=None, hours=None):
    """Make an automatic backup if one is due. Returns the make() answer, or None when none was due (or it is off,
    or another check is making one now). A failure is written to state\\errors.log, never raised."""
    import time
    hours = every_hours() if hours is None else hours
    # a search holding the lock blocks the backup, unless the holder is THIS process (its own search: _searching_elsewhere)
    if not hours or (base is None and _searching_elsewhere()) or not _auto_lock.acquire(blocking=False):
        return None                                    # off, or a search is writing: asked again after it
    try:
        folder = (Path(dest_root) if dest_root else default_dir(base)) / AUTO_DIR
        found = _autos(folder)
        now = now or time.time()
        if found and now - found[0].stat().st_mtime < hours * 3600:
            return None
        folder.mkdir(parents=True, exist_ok=True)
        r = make(folder, base)
        if not r.get("busy"):
            _keep_attempt(r, base)
        if r["ok"] and not r.get("partial"):            # B1: a partial backup never makes room by deleting a complete one
            for old in _autos(folder)[AUTO_KEEP:]:       # only automatic backups, in their own folder
                try:
                    old.unlink()
                except OSError:
                    pass
        elif not r.get("busy"):         # a search was running: it is asked again after it, and not a problem to report (walk R57-3)
            errlog.record("automatic backup", None, r["text"])
        if r.get("partial"):
            errlog.record("automatic backup", None, r["text"].splitlines()[-1])
        return r
    except Exception as e:      # noqa: BLE001 - a backup must never stop a search or the dashboard
        errlog.record("automatic backup", e)
        try:
            _keep_attempt({"ok": False, "text": str(e) or type(e).__name__}, base)          # the cause as Python gives it: the card says the backup did not work
        except Exception as e2:  # noqa: BLE001 - the record of the attempt must not stop the caller either
            errlog.record("automatic backup (keeping the attempt)", e2)
        return None
    finally:
        _auto_lock.release()


ATTEMPT = "backup_last"      # state\backup_last.json: the last automatic attempt {at, ok, text, path} (AZ silent C2)


def _keep_attempt(r, base=None):
    """Keep the last automatic attempt, so Health and the Settings card can say a backup failed and why (before: errors.log only).
    A backup put off because another program was searching is not an attempt (walk R57-3)."""
    if base is not None:              # a backup of another folder (a test, a private copy) is not this profile's
        return
    from jf.profile.state import save_state
    before, ok = last_attempt() or {}, bool(r.get("ok")) and not r.get("partial")      # review 0425 B1: a partial backup is not a good one
    now = datetime.datetime.now().isoformat(timespec="seconds")
    was_failing = before.get("ok") is False
    lines = str(r.get("text") or "").splitlines()
    said = (lines[-1] if r.get("partial") else lines[0])[:400] if lines else ""        # B1: the sentence that names the files left out
    save_state(ATTEMPT, {"at": now, "ok": ok, "text": said, "path": r.get("path") or "", "skipped": list(r.get("skipped") or [])[:20],
                         # S52 E9: failures in a row and since when (the bell takes it after 3 in a row or 24 hours)
                         "fails": 0 if ok else (int(before.get("fails") or 1) + 1 if was_failing else 1),
                         "failing_since": None if ok else ((before.get("failing_since") or before.get("at")) if was_failing else now)})


def last_attempt():
    """The last automatic attempt {at, ok, text, path}, or None when none was kept."""
    from jf.profile.state import load_state
    a = load_state(ATTEMPT, None)
    return a if isinstance(a, dict) and a.get("at") else None


# ---- Restore from a backup (W13, S23). Backend only: the page calls these; nothing here is reached by a timer or a search.
# A zip is checked first (inspect), a safety copy of today's files is made, then 'add' (only files missing now) or 'replace' (the zip's
# data files win; files only today has are never deleted). The program's own files in an old whole-folder zip are never put back.
ZIP_ROOT = "JobFinder/"
PROGRAM_DIRS = {".git", ".venv", "jf", "packs", "tests", "vendor", "devtools", "installer", "docs", "__pycache__"}
PROGRAM_SUFFIXES = {".py", ".bat", ".iss", ".md", ".toml", ".pyc"}
MAX_RESTORE_BYTES = 4 * 1024 ** 3        # refuse a zip that would unpack to more than this (a damaged or planted file)


def legacy_folders():
    """Where backups were kept before they moved into the profile: the Desktop and its automatic backups folder. Listed read-only, never written to."""
    return [desktop(), desktop() / AUTO_DIR]


def belongs_here(zip_path, base=None):
    """U-11 (privacy): True only when the zip carries THIS profile's id (profile_id.txt inside it equals this profile's). A backup with no id, or another profile's id,
    is not this profile's: an old Desktop folder (on the owner's PC under OneDrive) must never be offered to a different profile for Restore."""
    mine = profile_id(Path(base or paths.profile_dir()))
    if not mine:
        return False
    try:
        with zipfile.ZipFile(zip_path) as z:
            if ZIP_ROOT + ID_FILE not in z.namelist():
                return False
            return z.read(ZIP_ROOT + ID_FILE)[:200].decode("utf-8", "replace").strip() == mine
    except (OSError, zipfile.BadZipFile, KeyError):
        return False


def list_backups(folders=None, base=None):
    """Backups found on this PC, newest first: [{path, name, mb, when, legacy}]. Defaults include this profile's backup folders and restore-safety
    sibling plus (marked legacy=True) the old Desktop folders. A list of folders given is used exactly as given."""
    profile = Path(base or paths.profile_dir()).resolve()
    here = [Path(f) for f in folders] if folders else [default_dir(profile), default_dir(profile) / AUTO_DIR]
    safety, safety_root = [], None
    if not folders:
        safety_dir = profile.with_name(profile.name + ".restore-safety")
        try:
            resolved_dir = safety_dir.resolve(strict=True)
            if safety_dir.is_dir() and not safety_dir.is_symlink() and resolved_dir == safety_dir:
                safety, safety_root = [safety_dir], resolved_dir
        except (OSError, RuntimeError):
            pass
    old = [] if folders else legacy_folders()
    found, seen = [], set()
    groups = ((False, here, PREFIXES, None), (False, safety, ("Job Finder before restore",), safety_root),
              (True, old, PREFIXES, None))
    for legacy, group, prefixes, contained_in in groups:
        for f in group:
            try:
                for p in (q for pre in prefixes for q in f.glob(pre + " *.zip")):
                    if contained_in is not None:
                        try:
                            resolved = p.resolve(strict=True)
                            resolved.relative_to(contained_in)
                        except (OSError, RuntimeError, ValueError):
                            continue
                    else:
                        if not p.is_file():
                            continue
                        resolved = p.resolve()
                    if p.is_file() and resolved not in seen and (not legacy or belongs_here(p, base)):
                        seen.add(resolved)
                        found.append((p, legacy))
            except (OSError, RuntimeError):
                continue
    found.sort(key=lambda t: t[0].stat().st_mtime, reverse=True)
    return [{"path": str(p), "name": p.name, "mb": round(p.stat().st_size / 1e6, 1), "legacy": legacy,
             "when": datetime.datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="minutes")} for p, legacy in found]


def _is_program(rel):
    parts = rel.split("/")
    return parts[0] in PROGRAM_DIRS or (len(parts) == 1 and Path(rel).suffix.lower() in PROGRAM_SUFFIXES) or Path(rel).suffix.lower() == ".pyc"


def _safe_rel(name):
    """The path under the Job Finder folder, or None for an unsafe name (.., absolute, drive letter, backslash tricks)."""
    rel = name[len(ZIP_ROOT):]
    if not rel or rel.endswith("/") or "\\" in rel or rel.startswith("/") or ":" in rel:
        return None
    if any(p in ("", ".", "..") for p in rel.split("/")):
        return None
    return rel


def _same_bytes(path, z, info, chunk=1 << 20):
    """True when the file on disk equals the zip member, compared a piece at a time (never a whole file in memory)."""
    with open(path, "rb") as a, z.open(info) as b:
        while True:
            x, y = a.read(chunk), b.read(chunk)
            if x != y:
                return False
            if not x:
                return True


def _declared_cap(info):
    """How many bytes a member may unpack to: what its header declares (a header that lies is stopped while writing)."""
    return info.file_size


def inspect(zip_path, base=None):
    """Check a backup and say what restoring it would do, writing nothing. -> {ok, files, mb, add: [paths missing now], replace: [paths that differ],
    same, text}. ok False with a plain text when it is not a Job Finder backup, is damaged, or holds an unsafe name."""
    base = Path(base) if base else paths.profile_dir()
    try:
        with zipfile.ZipFile(zip_path) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            if not infos or not all(i.filename.startswith(ZIP_ROOT) for i in infos):
                return {"ok": False, "text": "This file is not a Job Finder backup. Nothing was changed."}
            if any(_safe_rel(i.filename) is None for i in infos):
                return {"ok": False, "text": "This backup holds a file name that is not safe, so it was not used. Nothing was changed."}
            if sum(i.file_size for i in infos) > MAX_RESTORE_BYTES:
                return {"ok": False, "text": "This backup is far larger than a Job Finder backup should be, so it was not used. Nothing was changed."}
            bad = z.testzip()
            if bad:
                return {"ok": False, "text": "This backup is damaged (%s could not be read). Nothing was changed." % bad.split("/")[-1]}
            zid = ""
            if ZIP_ROOT + ID_FILE in z.namelist():
                zid = z.read(ZIP_ROOT + ID_FILE)[:200].decode("utf-8", "replace").strip()
            mine = profile_id(base)
            has_data = base.is_dir() and any(p.name != ID_FILE for p in base.iterdir())
            if zid and (mine != zid if mine else has_data):
                return {"ok": False, "foreign": True, "text": "This backup was made from another Job Finder profile, so it was not used. Nothing was changed."}
            add, replace, same = [], [], 0
            for i in infos:
                rel = i.filename[len(ZIP_ROOT):]
                if _is_program(rel) or rel == "manifest.json":
                    continue
                here = base / rel
                if not here.exists():
                    add.append(rel)
                elif here.is_file() and here.stat().st_size == i.file_size and _same_bytes(here, z, i):
                    same += 1
                else:
                    replace.append(rel)
            mb = Path(zip_path).stat().st_size / 1e6
    except (OSError, zipfile.BadZipFile) as e:
        return {"ok": False, "text": "This file could not be read as a backup (%s). Nothing was changed." % type(e).__name__}
    return {"ok": True, "files": len(add) + len(replace) + same, "mb": round(mb, 1), "add": add, "replace": replace, "same": same,
            "unverified": not zid,      # an older backup has no profile id: it cannot be checked as this person's
            # R57-15 low: the count comes after its label, so 1 never reads '1 files'; the English row itself (server_words turns it back into the key)
            "text": i18n.t("srv.data_backup_would_add", add=len(add), replace=len(replace)) + ("" if not replace else " Add what is missing keeps the %d you have; only Replace everything uses the backup's version of them." % len(replace))}


SIDECARS = ("-wal", "-shm", "-journal")


def _sidecars_aside(db):
    """Move the -wal, -shm and -journal files beside a database about to be replaced to '<name>.restoring-old', so the restored file is not given the old
    rows on top of it. -> the [(aside, original)] moved, for _sidecars_back if the swap then fails. A file that cannot be moved (another program has the
    database open) stops the restore for this file with an OSError, which restore() reports; what was already moved is put back first."""
    moved = []
    try:
        for tail in SIDECARS:
            side = db.with_name(db.name + tail)
            if side.exists():
                aside = side.with_name(side.name + ".restoring-old")
                os.replace(side, aside)
                moved.append((aside, side))
    except OSError:
        _sidecars_back(moved)
        raise
    return moved


def _sidecars_back(moved):
    for aside, side in moved:
        try:
            os.replace(aside, side)
        except OSError:
            pass


def _sidecars_drop(moved):
    for aside, _ in moved:
        try:
            aside.unlink()
        except OSError:
            pass


def restore(zip_path, mode="add", base=None, safety_dir=None, today=None):
    """Put a backup's data files back. mode 'add' (recommended): only files missing now; 'replace': the backup's version wins.
    Order: check the zip, refuse while a search runs, make a safety copy of today's files (no copy = nothing written), then write each file under a
    temporary name and rename it. -> {ok, added, replaced, safety, reenter, text}; reenter = the vault names the restored settings refer to."""
    if mode not in ("add", "replace"):
        return {"ok": False, "text": "Choose Add what is missing or Replace everything. Nothing was changed."}
    from . import search_lock
    if base is None and search_lock.holder():
        return {"ok": False, "busy": True, "text": "A search is running and writing your files, so nothing was restored. Try again when it has finished."}
    base = Path(base) if base else paths.profile_dir()
    plan = inspect(zip_path, base)
    if not plan["ok"]:
        return plan
    todo = plan["add"] + (plan["replace"] if mode == "replace" else [])
    if not todo:       # R43-5: nothing to put back is not worth a safety copy (it only added a zip the Restore list did not show)
        return {"ok": True, "added": [], "replaced": [], "safety": "", "reenter": [], "text": "Nothing was missing, so nothing was restored and no safety copy was made."}
    safety_dir = Path(safety_dir) if safety_dir else default_dir(base)
    made = make(safety_dir, base=base, today=today, prefix=SAFETY) if base.is_dir() else {"ok": True, "path": ""}
    if not made.get("ok"):
        return {"ok": False, "text": "No safety copy of what you have now could be made, so nothing was restored. " + made.get("text", "")}
    done = []
    try:
        with zipfile.ZipFile(zip_path) as z:
            for rel in todo:
                dest = base / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                tmp = dest.with_name(dest.name + ".restoring")
                try:
                    info = z.getinfo(ZIP_ROOT + rel)
                    cap, written = _declared_cap(info), 0
                    with z.open(info) as src, open(tmp, "wb") as out:
                        while True:
                            chunk = src.read(1 << 20)
                            if not chunk:
                                break
                            written += len(chunk)
                            if written > cap:
                                raise OSError("a file in the backup unpacks to more than it says")
                            out.write(chunk)
                    moved = _sidecars_aside(dest) if dest.suffix.lower() in DB_SUFFIXES else []     # an old -wal or -shm beside the restored file would be applied on top of it
                    try:
                        os.replace(tmp, dest)
                    except OSError:
                        _sidecars_back(moved)            # the old file stays, with its own -wal: nothing it had committed is lost
                        raise
                    _sidecars_drop(moved)
                    done.append(rel)
                finally:
                    try:
                        tmp.unlink()
                    except OSError:
                        pass
    except OSError as e:
        return {"ok": False, "safety": made.get("path", ""),
                "text": "The restore stopped part way (%s). Your earlier information is in %s." % (type(e).__name__, Path(made.get("path") or "the safety copy").name)}
    added = [r for r in done if r in plan["add"]]
    replaced = [r for r in done if r in plan["replace"]]
    return {"ok": True, "added": added, "replaced": replaced, "safety": made.get("path", ""), "reenter": _reenter(base, has_secret=_in_vault),
            "text": "Restored files: %d added, %d replaced. Today's information was kept first in %s." % (len(added), len(replaced), Path(made.get("path") or "").name)}


def _in_vault(name):
    """True when this PC's vault already holds a key of that name (the test seam's vault in a test, Windows Credential Manager otherwise). Never raises."""
    try:
        from .profile import secrets_store
        return bool(secrets_store.load(name))
    except Exception as e:                                  # noqa: BLE001  (no backend, locked store: treated as missing)
        errlog.warn("backup._in_vault", e, "The program carried on with a default.")
        return False


def _reenter(base, has_secret=None):
    """The passwords and keys to enter again on this PC: the vault names the restored settings refer to that this PC's vault does not hold (never their values)."""
    import json
    from . import upgrade
    try:
        cfg = json.loads((Path(base) / "config.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    names = upgrade.referenced_names(cfg) if isinstance(cfg, dict) else []
    return [n for n in names if not (has_secret and has_secret(n))]          # R96-7: a key that is Connected is not asked for again
