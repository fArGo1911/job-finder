"""Restore from a backup (S23, J11). Check first (nothing is written), then Add what is missing (merge, the default) or Replace everything.

Safety, in the order a stranger would want it:
  * inspect() only READS the zip: it checks every file and says what the backup holds. It never extracts.
  * restore() first makes a verified safety-copy zip of what is there now (none on a first start), builds the new data in `<profile>.restore-tmp`,
    and swaps it in by renames. Today's data is kept whole as `<profile>.before-restore-<stamp>`, so a fault at any step leaves it as it was and
    undo() makes it current again byte for byte (also for 30 days after, put_back_offers()).
  * Only the person's own files come back (jf.data_reset.DATA_PATTERNS plus profile.json): program files in an old whole-folder zip are ignored.
  * Add what is missing: a record only in the backup is added; a record in both keeps today's version; a file only in the backup is copied in;
    a CV or letter of the same name with other content arrives as "<name> (from backup)"; config.json keeps today's values and gains missing keys.
  * A zip with a manifest.json {created, program_version, counts, files:[{path, sha256, schema}]} is checked file by file. An older whole-folder zip
    (what jf/backup.py writes today, `JobFinder/<path>`) has no list of its files: it is read, labelled unchecked and offers Add what is missing only.
Passwords and keys are never in a backup; reenter_list() names the ones the restored config refers to.
Kind: local file reads and writes only; no network."""
import fnmatch
import hashlib
import json
import os
import shutil
import zipfile
from datetime import datetime
from pathlib import Path

from .. import backup, data_reset

MAX_FILE_BYTES = 256 * 1024 ** 2         # one member may unpack to no more than this; a header that lies is stopped while reading
MAX_TOTAL_BYTES = 4 * 1024 ** 3          # nor all of them together (jf/backup.py MAX_RESTORE_BYTES)
MAX_SCHEMA = 1                       # the newest per-file schema this program reads (R5)
PUT_BACK_DAYS = 30
DRAWN = ["report.html"]          # R118-2: the dashboard page is drawn from the data by the program that runs now; a backup's copy is the page of an older build, so it is never brought back
RECORD_DICT_FILES = ("marks.json", "learned.json")        # top-level keys ARE the records: today's record is never merged into
DATA_NAMES = tuple(data_reset.DATA_PATTERNS) + ("profile.json",)
KEEP_IN_PLACE = {"backups", backup.ID_FILE, "state"}      # backups and state stay in place; only recovery into an empty profile changes its ID
SKIP_TOP = {".git", ".venv", "__pycache__", "state"}      # a backup's own state folder (backups, logs) is not the person's data to bring back
COUNT_KINDS = ("applications", "decisions", "entries", "cvs", "letters")
TEXT = {
    "not_zip": "This is not a Job Finder backup.", "not_backup": "This is not a Job Finder backup. It has no list of its files.",
    "damaged": "This backup is damaged: {bad} files do not match. Nothing was written.",
    "cut_short": "This backup is damaged and cannot be read. Nothing was written.",
    "newer": "This backup was made by a newer Job Finder ({version}). Update Job Finder, then restore it.",
    "locked": "This file is locked with a password. Job Finder backups are never locked.",
    "unreadable": "The file could not be read to the end.", "stopped": "Stopped. Nothing was written.",
    "search": "Wait for the search to finish.",
    "too_big": "This backup is far larger than a Job Finder backup should be, so it was not used. Nothing was changed.",
}


class RestoreRefused(Exception):
    """A restore that was not started; nothing was written."""


def _is_data(top):
    return top not in SKIP_TOP and any(fnmatch.fnmatch(top, pat) for pat in DATA_NAMES)


def _norm(name, manifest):
    """The zip entry's path relative to the data folder, or '' for an entry that is not the person's data."""
    name = name.replace("\\", "/")
    if name.endswith("/"):
        return ""
    if name.startswith("JobFinder/"):                      # what jf/backup.py writes: every entry sits under JobFinder/
        name = name[len("JobFinder/"):]
    parts = [p for p in name.split("/") if p]
    if not parts or any(p in ("..", "") or ":" in p for p in parts) or not _is_data(parts[0]) or parts == DRAWN:
        return ""
    return "/".join(parts)


def _json(raw):
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeError, AttributeError):
        return None


def _ids(obj):
    """How many records carry an id, anywhere in the document (applications, bank entries)."""
    if isinstance(obj, dict):
        return (1 if isinstance(obj.get("id"), str) else 0) + sum(_ids(v) for v in obj.values())
    if isinstance(obj, list):
        return sum(_ids(v) for v in obj)
    return 0


def _count_doc(rel, data):
    if data is None:
        return 0
    if rel in RECORD_DICT_FILES:
        if isinstance(data, dict) and isinstance(data.get("marks", data.get("rules")), dict):      # the real layout: {updated, marks: {job key: mark}}
            return len(data.get("marks", data.get("rules")))
        return len(data) if isinstance(data, (dict, list)) else 0
    if rel == "tracker/applications.json" and isinstance(data, dict) and isinstance(data.get("applications"), dict):
        return len(data["applications"])                 # the real layout: {applications: {job key: record}}; a record has no id of its own (R116-3)
    return _ids(data)


def counts_of(files):
    """files: {relative path: bytes-or-None}. -> {applications, decisions, entries, cvs, letters}."""
    out = dict.fromkeys(COUNT_KINDS, 0)
    for rel, raw in files.items():
        top = rel.split("/")[0]
        if rel == "tracker/applications.json":
            out["applications"] = _count_doc(rel, _json(raw))
        elif rel == "marks.json":
            out["decisions"] = _count_doc(rel, _json(raw))
        elif rel == "evidence/bank.json":
            out["entries"] = _count_doc(rel, _json(raw))
        elif top == "cvs" and rel.count("/") == 1:
            out["cvs"] += 1
        elif top == "cover_letters" and rel.count("/") == 1:
            out["letters"] += 1
    return out


def _profile_files(profile):
    out = {}
    for e in data_reset._data_entries(profile):
        for p in ([e] if e.is_file() else (q for q in e.rglob("*") if q.is_file())):
            rel = p.relative_to(profile).as_posix()
            if rel.split("/")[0] in SKIP_TOP:
                continue
            out[rel] = p.read_bytes() if rel in ("marks.json", "tracker/applications.json", "evidence/bank.json") else None
    return out


def counts_now(profile):
    return counts_of(_profile_files(Path(profile)))


def open_backup(zip_path):
    """Hold a read-only archive handle, denying write and replacement on Windows until it closes."""
    if os.name != "nt":
        return Path(zip_path).open("rb")

    import ctypes
    import msvcrt
    from ctypes import wintypes as w

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
    kernel.CreateFileW.restype = w.HANDLE
    kernel.CloseHandle.argtypes = (w.HANDLE,)
    kernel.CloseHandle.restype = w.BOOL
    generic_read, share_read, open_existing = 0x80000000, 1, 3
    handle = kernel.CreateFileW(str(zip_path), generic_read, share_read, None, open_existing, 0, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except OSError:
        kernel.CloseHandle(handle)
        raise
    return os.fdopen(fd, "rb")


def inspect(zip_path, stop=None, max_schema=MAX_SCHEMA):
    """Check a backup without writing anything. -> {ok, refused, text, kind: checked|unchecked, made, program_version, mb, counts, modes, bad}.
    `stop` is called between files; when it says True the check ends with refused='stopped'."""
    stream = zip_path if hasattr(zip_path, "read") else None
    out = {"ok": False, "refused": "", "text": "", "kind": "", "made": "", "program_version": "", "mb": 0.0,
           "counts": dict.fromkeys(COUNT_KINDS, 0), "modes": [], "bad": 0}

    def refuse(code, **kw):
        out.update(ok=False, refused=code, text=TEXT[code].format(**dict(out, **kw)))
        return out
    try:
        size = os.fstat(stream.fileno()).st_size if stream is not None else Path(zip_path).stat().st_size
        out["mb"] = round(size / 1e6, 2)
        z = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError):
        try:
            if stream is not None:
                stream.seek(0)
                zip_head = stream.read(2)
            else:
                with open(zip_path, "rb") as fh:
                    zip_head = fh.read(2)
        except OSError:
            zip_head = b""
        return refuse("cut_short" if zip_head == b"PK" else "not_zip")     # E9-12: a zip that is cut short is damaged, not someone else's file
    with z:
        if any(i.flag_bits & 0x1 for i in z.infolist()):
            return refuse("locked")
        names = z.namelist()
        try:
            mname = next((n for n in ("JobFinder/manifest.json", "manifest.json") if n in names), "")
            if mname:
                return _inspect_manifest(z, out, refuse, stop, max_schema, mname)
            sizes = [i.file_size for i in z.infolist() if _norm(i.filename, False)]
            if sizes and (max(sizes) > MAX_FILE_BYTES or sum(sizes) > MAX_TOTAL_BYTES):
                return refuse("too_big")
            files = {}
            for n in names:
                rel = _norm(n, False)
                if rel:
                    if stop and stop():
                        return refuse("stopped")
                    files[rel] = z.read(n) if rel in ("marks.json", "tracker/applications.json", "evidence/bank.json") else None
        except (zipfile.BadZipFile, OSError, EOFError, RuntimeError):
            return refuse("unreadable")
        if not files:
            return refuse("not_backup")
        newest = max((i.date_time for i in z.infolist()), default=None)
        out.update(ok=True, kind="unchecked", modes=["merge"], counts=counts_of(files),
                   made=datetime(*newest).isoformat(timespec="minutes") if newest else "")
        return out


def _version_tuple(v):
    try:
        parts = tuple(int(x) for x in str(v).strip().split(".")[:3])
        return parts + (0,) * (3 - len(parts))
    except ValueError:
        return None


def _newer_version(v, scheme=None):
    """Public releases restarted at 1.0. Untagged backups used the internal sequence through 3.0."""
    from jf import polite
    if scheme not in (None, "public"):
        return True
    version = _version_tuple(v)
    if scheme == "public":
        return version is None or version > _version_tuple(polite.APP_VERSION)
    return bool(version and version > (3, 0, 0))


def _inspect_manifest(z, out, refuse, stop, max_schema, mname="manifest.json"):
    if z.getinfo(mname).file_size > MAX_FILE_BYTES:
        return refuse("too_big")
    prefix = mname[:-len("manifest.json")]
    man = _json(z.read(mname))
    files = man.get("files") if isinstance(man, dict) else None
    if not isinstance(files, list) or any(not isinstance(f, dict) for f in files):
        return refuse("not_backup")
    out["program_version"] = str(man.get("program_version") or "")
    out["made"] = str(man.get("created") or "")
    counts = man.get("counts") if isinstance(man.get("counts"), dict) else {}
    try:
        newer_schema = any(int(f.get("schema") or 0) > max_schema for f in files)
        counts = {k: int(counts.get(k) or 0) for k in COUNT_KINDS}
    except (ValueError, TypeError, OverflowError):
        return refuse("not_backup")
    if _newer_version(out["program_version"], man.get("version_scheme")) or newer_schema:
        return refuse("newer", version=out["program_version"] or "?")
    entries = [(prefix + str(f.get("path", "")).replace("\\", "/"), f.get("sha256")) for f in files]
    names = set(z.namelist())
    sizes = [z.getinfo(path).file_size for path, _ in entries if path in names]
    if sizes and (max(sizes) > MAX_FILE_BYTES or sum(sizes) > MAX_TOTAL_BYTES):
        return refuse("too_big")
    bad = 0
    for path, digest in entries:
        if stop and stop():
            return refuse("stopped")
        try:
            if path not in names or hashlib.sha256(z.read(path)).hexdigest() != digest:
                bad += 1
        except (zipfile.BadZipFile, OSError, EOFError):
            bad += 1
    if bad:
        out["bad"] = bad
        return refuse("damaged", bad=bad)
    out.update(ok=True, kind="checked", modes=["merge", "replace"], counts=counts)
    return out


def compare(zip_path, profile, mode="merge"):
    """The E5 table: [{what, now, backup, difference}]; for 'merge' the difference never shows a removal."""
    info = inspect(zip_path)
    now, rows = counts_now(profile), []
    for kind in COUNT_KINDS:
        n, b = now[kind], info["counts"][kind]
        diff = max(b - n, 0) if mode == "merge" else b - n
        rows.append({"what": kind, "now": n, "backup": b, "difference": diff})
    return rows


# ---- writing --------------------------------------------------------------------------------------------------------------------------

def _merge_json(today, backup, record_dict=False, top=True):
    """-> (merged, added). Records match by id; today's version always wins."""
    if isinstance(today, dict) and isinstance(backup, dict):
        out, added = dict(today), 0
        for k, v in backup.items():
            if k not in out:
                out[k] = v
                added += 1
            elif record_dict and top and k in ("marks", "rules"):       # the wrapper of marks.json: its entries are the records
                out[k], n = _merge_json(out[k], v, True, True)
                added += n
            elif not (record_dict and top):
                out[k], n = _merge_json(out[k], v, record_dict, False)
                added += n
        return out, added
    if isinstance(today, list) and isinstance(backup, list):
        have = {r.get("id") for r in today if isinstance(r, dict) and isinstance(r.get("id"), str)}
        extra = [r for r in backup if isinstance(r, dict) and isinstance(r.get("id"), str) and r["id"] not in have]
        return today + extra, len(extra)
    return today, 0


def _from_backup_name(rel, taken):
    p = Path(rel)
    n, name = 1, f"{p.stem} (from backup){p.suffix}"
    while (p.parent / name).as_posix() in taken:
        n += 1
        name = f"{p.stem} (from backup {n}){p.suffix}"
    return (p.parent / name).as_posix()


def _members(z, checked):
    """{relative path: zip entry name} of what may be restored: for a checked backup ONLY the files its manifest lists (and so verified)."""
    if not checked:
        return {rel: n for n in z.namelist() if (rel := _norm(n, False))}
    mname = next(n for n in ("JobFinder/manifest.json", "manifest.json") if n in z.namelist())
    prefix = mname[:-len("manifest.json")]
    man = _json(z.read(mname)) or {}
    out = {}
    for f in man.get("files", []):
        rel = _norm(prefix + str(f.get("path", "")), True)
        if rel and prefix + str(f.get("path", "")).replace("\\", "/") in z.namelist():
            out[rel] = prefix + str(f.get("path", "")).replace("\\", "/")
    return out


def _read(z, name):
    """One member's bytes, stopped when it unpacks to more than it says or more than the cap."""
    info = z.getinfo(name)
    cap = min(info.file_size, MAX_FILE_BYTES)
    with z.open(info) as f:
        raw = f.read(cap + 1)
    if len(raw) > cap:
        raise OSError("a file in the backup unpacks to more than it says")
    return raw


def _write(base, rel, raw):
    p = Path(base) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(raw)


def _safety_zip(profile, safety_dir, now):
    """A verified zip of the person's data as it is now; '' when there is none (first start)."""
    files = [(e, rel) for rel, e in ((q.relative_to(profile).as_posix(), q) for p in data_reset._data_entries(profile)
                                     for q in ([p] if p.is_file() else p.rglob("*")) if q.is_file()) if rel.split("/")[0] not in SKIP_TOP | KEEP_IN_PLACE]
    if not files:
        return ""
    safety_dir = Path(safety_dir)
    new_managed_folder = safety_dir == profile.with_name(profile.name + ".restore-safety") and not safety_dir.exists()
    safety_dir.mkdir(parents=True, exist_ok=True)
    out = safety_dir / f"Job Finder before restore {now:%Y-%m-%d %H%M%S}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.comment = data_reset.recovery_archive_stamp(out, profile)
        from ..profile import config_secrets
        for p, rel in files:
            if p.suffix.lower() == ".json" and (p.name == "config.json" or p.name.startswith("config.backup-")):
                raw = p.read_bytes()
                text = raw.decode("utf-8-sig")
                clean = config_secrets.redacted_text(text)
                z.writestr(rel, raw if clean == text else clean.encode("utf-8"))
            else:
                z.write(p, rel)
    with zipfile.ZipFile(out) as z:
        if z.testzip() or len(z.namelist()) != len(files):
            out.unlink()
            raise OSError("the check of the safety copy failed")
    if new_managed_folder:
        data_reset.mark_recovery(safety_dir, profile)
    return str(out)


def _swap(profile, newdir, keepdir, replace_profile_id=False):
    """Today's data entries move into keepdir, then the entries of newdir move into the profile. A fault (usually a file open in another program)
    puts everything back exactly as it was, including an entry whose move stopped part way."""
    profile, newdir, keepdir = Path(profile), Path(newdir), Path(keepdir)
    retained = KEEP_IN_PLACE - {backup.ID_FILE} if replace_profile_id else KEEP_IN_PLACE
    old = [e for e in (data_reset._data_entries(profile) if profile.is_dir() else []) if e.name not in retained]
    keepdir.mkdir(parents=True, exist_ok=False)
    try:
        profile.mkdir(parents=True, exist_ok=True)
        data_reset.move_all(old, keepdir)
        try:
            data_reset.move_all(sorted(newdir.iterdir()), profile)
        except OSError:
            for e in reversed(old):
                try:
                    data_reset.move_back(keepdir / e.name, e)
                except OSError:
                    pass
            raise
        data_reset.mark_recovery(keepdir, profile)
    except Exception:
        try:
            keepdir.rmdir()
        except OSError:
            pass
        raise


def reenter_list(profile, has_secret=None):
    """One row per secret the restored config refers to: [{name, label, entered}]."""
    try:
        cfg = json.loads((Path(profile) / "config.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        cfg = {}
    names = []
    if isinstance(cfg, dict):
        mail = cfg.get("mail")
        if isinstance(mail, dict) and isinstance(mail.get("secret_name"), str):
            names.append(mail["secret_name"])
        srcs = cfg.get("sources")
        for src in (srcs.values() if isinstance(srcs, dict) else ()):
            if isinstance(src, dict) and isinstance(src.get("secret"), str):
                names.append(src["secret"])
    return [{"name": n, "label": n.replace("JobFinder ", "", 1), "entered": bool(has_secret(n)) if has_secret else False}
            for n in dict.fromkeys(x for x in names if x.strip())]


def _search_running():
    from .. import search_lock
    return bool(search_lock.holder())


def _zip_profile_id(zip_path):
    """The profile id a backup carries (jf/backup.py writes it), or ''."""
    try:
        with zipfile.ZipFile(zip_path) as z, z.open(f"JobFinder/{backup.ID_FILE}") as stored:
            return stored.read(200).decode("utf-8", "replace").strip()
    except (KeyError, OSError, zipfile.BadZipFile):
        return ""


def _can_recover_profile(profile, current_id, checked):
    """Only a profile without user records may adopt another ID during recovery."""
    if not profile.is_dir():
        return True
    if not checked:
        return not current_id and all(p.name == backup.ID_FILE for p in profile.iterdir())
    startup_files = KEEP_IN_PLACE | {"config.json", *DRAWN}
    return all(p.name in startup_files or (p.is_dir() and not p.is_symlink() and _is_data(p.name) and not any(p.iterdir()))
               for p in profile.iterdir())


def restore(zip_path, profile, mode="merge", safety_dir=None, search_running=None, now=None, has_secret=None):
    """Check, then restore. mode: 'merge' (Add what is missing) or 'replace' (Replace everything). Raises RestoreRefused when nothing was started;
    a fault after that returns {ok: False, text} with today's data untouched. -> {ok, mode, added, nothing_to_add, counts, safety_zip, before_dir,
    reenter, made, text}."""
    now, profile = now or datetime.now(), Path(profile)
    info = inspect(zip_path)
    if not info["ok"]:
        raise RestoreRefused(info["text"])
    if mode not in info["modes"]:
        raise RestoreRefused("Replace everything is not offered for a backup that cannot be checked." if mode == "replace" else "Unknown way to restore.")
    source_id = _zip_profile_id(zip_path)
    current_id = backup.profile_id(profile) if source_id else ""
    adopt_id = bool(source_id and source_id != current_id)
    if adopt_id and not _can_recover_profile(profile, current_id, info["kind"] == "checked"):
        raise RestoreRefused("This backup was made from another Job Finder profile, so it was not used. Nothing was changed.")
    if _search_running() if search_running is None else search_running:      # both ways swap the live files: a search writing meanwhile would lose its writes
        raise RestoreRefused(TEXT["search"])
    tidy(profile, now)
    tmp = profile.with_name(profile.name + ".restore-tmp")
    stamp = f"{now:%Y%m%d-%H%M%S}"
    keep = profile.with_name(f"{profile.name}.before-restore-{stamp}")
    if tmp.exists() or keep.exists():
        raise RestoreRefused("A restore is already running.")
    result = {"ok": False, "mode": mode, "added": 0, "nothing_to_add": False, "counts": {}, "safety_zip": "", "before_dir": "",
              "reenter": [], "made": info["made"], "text": ""}
    zf = None
    try:
        zf = zipfile.ZipFile(zip_path)
        incoming = _members(zf, info["kind"] == "checked")
        result["safety_zip"] = _safety_zip(profile, safety_dir or profile.with_name(profile.name + ".restore-safety"), now) if profile.is_dir() else ""
        tmp.mkdir(parents=True)
        added = 0
        if mode == "replace":
            for rel, name in incoming.items():
                _write(tmp, rel, _read(zf, name))
            if (profile / DRAWN[0]).is_file():                 # R118-2: today's page stays until the page redraws it from the restored data
                shutil.copy2(profile / DRAWN[0], tmp / DRAWN[0])
        else:
            taken = {q.relative_to(profile).as_posix() for q in profile.rglob("*") if q.is_file()} if profile.is_dir() else set()
            for e in (x for x in (data_reset._data_entries(profile) if profile.is_dir() else []) if x.name not in KEEP_IN_PLACE):
                (shutil.copytree if e.is_dir() else shutil.copy2)(e, tmp / e.name)
            for rel, name in incoming.items():
                raw = _read(zf, name)
                if rel not in taken:
                    _write(tmp, rel, raw)
                    added += 1
                    continue
                mine = (profile / rel).read_bytes()
                if mine == raw:
                    continue
                if rel.endswith(".json") and (a := _json(mine)) is not None and (b := _json(raw)) is not None:
                    merged, n = _merge_json(a, b, record_dict=Path(rel).name in RECORD_DICT_FILES and "/" not in rel)
                    if n:
                        _write(tmp, rel, json.dumps(merged, indent=1, ensure_ascii=False).encode("utf-8"))
                        added += n
                elif rel.split("/")[0] in ("cvs", "cv-tailored", "cover_letters"):
                    _write(tmp, _from_backup_name(rel, taken), raw)
                    added += 1
        if mode == "merge" and not added:
            zf.close()
            shutil.rmtree(tmp, ignore_errors=True)
            result.update(ok=True, nothing_to_add=True, text="Nothing to add: everything in the backup is already here.")
            return result
        zf.close()
        if adopt_id:
            _write(tmp, backup.ID_FILE, (source_id + "\n").encode("utf-8"))
        from ..profile import cv_summary
        cv_summary.migrate(tmp / "config.json", scrub_history=True)
        _swap(profile, tmp, keep, replace_profile_id=adopt_id)
    except Exception as e:      # noqa: BLE001 - whatever failed, today's data was not changed
        if zf is not None:
            zf.close()
        shutil.rmtree(tmp, ignore_errors=True)
        result["text"] = f"The restore stopped: {e}. Your information was not changed."
        return result
    shutil.rmtree(tmp, ignore_errors=True)
    note = ""
    try:                                   # after the swap: a failure here must not say the data was not changed
        (keep / "restore.json").write_text(json.dumps({"made": now.isoformat(timespec="seconds"), "mode": mode,
                                                      "backup": info["made"], "replaced_profile_id": adopt_id}), encoding="utf-8")
    except OSError:
        note = " The note for the 30-day put-back could not be saved, but Undo works now."
    c = counts_now(profile)
    if mode == "replace":
        from jf.tracker import marks as marks_store
        marks_store.generation(profile, renew=True)    # AZ-6.F43: marks changed in the browser since the backup do not flow back over the restored ones
    result.update(ok=True, added=added, counts=c, before_dir=str(keep), reenter=reenter_list(profile, has_secret),
                  text=(f"Restored from {info['made'][:10] or 'the backup'}: {c['applications']} applications, {c['decisions']} decisions, "
                        f"{c['entries']} entries, {c['cvs']} CVs." if mode == "replace" else f"Added {added} items from the backup of {info['made'][:10] or 'the backup'}.") + note)
    return result


def undo(profile, before_dir, search_running=None):
    """Make what the person had before the restore current again, byte for byte. The restored data is kept beside it (so undo can itself be undone).
    Refused while a search runs: the swap moves the live files and the search would lose its writes (the same rule as restore)."""
    profile, before = Path(profile), Path(before_dir)
    if _search_running() if search_running is None else search_running:
        return {"ok": False, "code": "search", "text": TEXT["search"]}
    tidy(profile, exclude=before)
    if (not before.is_dir() or before.parent != profile.parent or not before.name.startswith(profile.name + ".before-restore-")
            or not data_reset.can_undo_recovery(before, profile)):
        return {"ok": False, "text": "There is nothing to put back."}
    aside = profile.with_name(profile.name + ".after-undo-" + f"{datetime.now():%Y%m%d-%H%M%S-%f}")
    stage = profile.with_name(profile.name + ".restore-tmp")
    if stage.exists():
        return {"ok": False, "text": "A restore is already running."}
    try:
        metadata = before / "restore.json"
        note = _json(metadata.read_bytes()) if metadata.is_file() else None
        replace_profile_id = (before / backup.ID_FILE).is_file() or (isinstance(note, dict) and bool(note.get("replaced_profile_id")))
        stage.mkdir()
        for e in before.iterdir():
            if e.name not in ("restore.json", data_reset.RECOVERY_OWNER):
                shutil.move(str(e), str(stage / e.name))
        try:
            _swap(profile, stage, aside, replace_profile_id=replace_profile_id)
        except Exception:
            for e in stage.iterdir():
                shutil.move(str(e), str(before / e.name))
            raise
        shutil.rmtree(stage, ignore_errors=True)
        shutil.rmtree(before, ignore_errors=True)
    except Exception as e:      # noqa: BLE001
        shutil.rmtree(stage, ignore_errors=True)
        return {"ok": False, "text": f"Putting it back stopped: {e}. Nothing was changed."}
    return {"ok": True, "kept_restored": str(aside), "text": "Put back what you had before the restore."}


def tidy(profile, now=None, exclude=None):
    """Expire verified recovery copies, keeping the copy currently being put back."""
    from jf.core import prune
    prune.sweep_safety(profile, days=PUT_BACK_DAYS, now=now, exclude=exclude)


def put_back_offers(profile, now=None):
    """'Put back what you had before the restore ({date})' for PUT_BACK_DAYS: [{before_dir, made, mode, days_left}], newest first."""
    profile, now, out = Path(profile), now or datetime.now(), []
    if not profile.parent.is_dir():
        return out
    for d in profile.parent.glob(glob_escape(profile.name) + ".before-restore-*"):
        if not data_reset.can_undo_recovery(d, profile):
            continue
        try:
            rec = json.loads((d / "restore.json").read_text(encoding="utf-8"))
            made = datetime.fromisoformat(rec["made"])
        except (OSError, ValueError, KeyError):
            continue
        left = PUT_BACK_DAYS - (now - made).days
        if left > 0:
            out.append({"before_dir": str(d), "made": rec["made"], "mode": rec.get("mode", ""), "days_left": left})
    return sorted(out, key=lambda o: o["made"], reverse=True)


def glob_escape(name):
    return "".join(f"[{c}]" if c in "*?[" else c for c in name)


def find_backups(extra_dirs=(), limit=10, profile=None):
    """E13: backups found on this PC, newest first: [{path, name, made, mb}]. Looks in the profile's backups folder (and its automatic one) or in `extra_dirs`."""
    from .. import backup
    groups = [(False, [Path(d) for d in extra_dirs])] if extra_dirs else [
        (False, [backup.default_dir(profile), backup.default_dir(profile) / backup.AUTO_DIR]), (True, backup.legacy_folders())]
    seen, rows = set(), []
    for legacy, dirs in groups:                  # the old Desktop folders are listed too (read-only, marked legacy) so no existing backup is lost sight of
        for d in dirs:
            try:
                for p in (q for pre in backup.PREFIXES for q in d.glob(pre + " *.zip")):      # J-M9: the safety copies a restore makes are listed too
                    if p.resolve() not in seen and (not legacy or backup.belongs_here(p, profile)):      # U-11: an old Desktop backup is offered only if it is THIS profile's
                        seen.add(p.resolve())
                        st = p.stat()
                        rows.append({"path": str(p), "name": p.name, "made": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="minutes"),
                                     "mb": round(st.st_size / 1e6, 1), "legacy": legacy})
            except OSError:
                continue
    return sorted(rows, key=lambda r: r["made"], reverse=True)[:limit]
