"""The safety parts of "Upgrade from the previous version" (spec S67, criteria 7, 8, 11, 12). Engine only: no screen, no part of the real move.

What is here:
  - a backup zip that is opened again and compared file by file (sha256) BEFORE anything moves: one changed byte stops the upgrade (S67.12);
  - run_upgrade(): backup, read-back, only then the move you hand it, then the pointer file profile.txt; a failed read-back or a failed move
    leaves the old folder and the pointer exactly as they were (S67.10, S67.12);
  - undo_upgrade(): within 30 days, removes profile.txt, keeps the new folder as <name>.undone-<date>, never touches the old folder (S67.11);
  - names_missing(): every credential name the new settings refer to must already be in the vault, none re-entered (S67.7);
  - score_differences(): the frozen bench of adverts must score the same with the old and the converted settings (S67.8).
It never prints or logs a value from the person's files (names of files and counts only). The vault is passed in (a backend with load(name)), so a test
uses a fake one."""
import hashlib
import json
import os
import zipfile
from datetime import date, timedelta
from pathlib import Path
from jf.core import errlog

POINTER = "profile.txt"
RECORD = "upgrade.json"
UNDO_DAYS = 30
ROOT_IN_ZIP = "JobFinder-previous"


class UpgradeStopped(Exception):
    """The upgrade did not start or was undone; .reason is plain words, .names the files or items involved (never values)."""

    def __init__(self, reason, names=(), code=""):
        super().__init__(reason)
        self.reason = reason
        self.code = code
        self.names = list(names)


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def manifest(folder, skip=None, only=None):
    """{relative path with forward slashes: sha256} of every file under folder. `skip` is a folder that is left out (the folder the backup
    is written into, when the person chose one inside the old folder: earlier backups must not be zipped into the new one)."""
    folder = Path(folder)
    skip = Path(skip).resolve() if skip is not None else None
    out = {}
    for root, dirs, names in os.walk(folder):
        dirs.sort()
        if skip is not None:
            dirs[:] = [d for d in dirs if (Path(root) / d).resolve() != skip]
        if only is not None and Path(root) == folder:           # `only`: the top-level names that are the person's data (a program folder holds the program too)
            dirs[:] = [d for d in dirs if d in only]
            names = [n for n in names if n in only]
        for n in sorted(names):
            p = Path(root) / n
            out[p.relative_to(folder).as_posix()] = _sha(p)
    return out


def write_zip(folder, zip_path, man=None):
    """Zip every file of folder under ROOT_IN_ZIP/. Returns the manifest of what was meant to go in (taken before writing)."""
    folder = Path(folder)
    man = man if man is not None else manifest(folder)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in man:
            z.write(folder / rel, ROOT_IN_ZIP + "/" + rel)
    return man


def zip_differences(zip_path, man):
    """Open the zip again and hash every file in it. Returns the sorted names that are missing, extra or different ([] = identical)."""
    seen, bad = {}, []
    try:
        with zipfile.ZipFile(zip_path) as z:
            for info in z.infolist():
                if info.is_dir():
                    continue
                rel = info.filename[len(ROOT_IN_ZIP) + 1:] if info.filename.startswith(ROOT_IN_ZIP + "/") else info.filename
                h = hashlib.sha256()
                try:
                    with z.open(info) as f:
                        for chunk in iter(lambda: f.read(1 << 20), b""):
                            h.update(chunk)
                except (zipfile.BadZipFile, OSError, RuntimeError, EOFError):
                    bad.append(rel)
                    continue
                seen[rel] = h.hexdigest()
    except (zipfile.BadZipFile, OSError) as e:
        raise UpgradeStopped("the backup file could not be opened again: %s" % type(e).__name__, code="backup") from e
    for rel, want in man.items():
        if rel not in seen:
            bad.append(rel)
        elif seen[rel] != want:
            bad.append(rel)
    bad += [rel for rel in seen if rel not in man]
    return sorted(set(bad))


def make_verified_backup(folder, dest_dir, today=None, verify=None, only=None):
    """The backup the upgrade needs: written to a .part file, read back and compared, and only then given its real name.
    Raises UpgradeStopped (nothing left behind) when it cannot be written or one file differs. Returns {path, files}."""
    today = today or date.today()
    dest_dir = Path(dest_dir)
    if not dest_dir.is_dir():
        raise UpgradeStopped("the backup folder was not found; nothing was changed", code="backup_folder")
    final = dest_dir / ("Job Finder before upgrade %s.zip" % today.isoformat())
    n = 2
    while final.exists():
        final = dest_dir / ("Job Finder before upgrade %s (%d).zip" % (today.isoformat(), n))
        n += 1
    part = final.with_name(final.name + ".part")
    try:
        man = write_zip(folder, part, manifest(folder, skip=dest_dir, only=only))
        bad = (verify or zip_differences)(part, man)
        if bad:
            raise UpgradeStopped("the backup does not match the files it was made from (%d differ); nothing was moved" % len(bad), bad, code="backup_differs")
        part.replace(final)
    except UpgradeStopped:
        _drop(part)
        raise
    except OSError as e:
        _drop(part)
        raise UpgradeStopped("the backup could not be written: %s; nothing was moved" % type(e).__name__, code="backup") from e
    return {"path": str(final), "files": len(man)}


def _drop(path):
    try:
        Path(path).unlink()
    except OSError:
        pass


def copy_keys(names, backend, new_folder, scope_fn=None):
    """Copy each key stored under its plain vault name to the name the NEW profile folder looks under (jf.profile.secrets_store.scope, W59), so nothing has
    to be entered again (S67.7). The old entries stay (an undo needs them); a key the new name already holds is not overwritten. Answers with
    NAMES only, never values: {copied, missing (no old key), failed (could not be stored), kept (already there)}. backend: load(name) / save(secret,
    user, name) over the raw names; None = the real Credential Manager without scoping."""
    if scope_fn is None:
        from jf.profile.secrets_store import scope as scope_fn          # noqa: N813
    if backend is None:
        from jf.profile.secrets_store import KeyringBackend
        backend = KeyringBackend()
    out = {"copied": [], "missing": [], "failed": [], "kept": []}
    for name in dict.fromkeys(names or []):
        new = scope_fn(name, new_folder)
        if new == name:
            continue
        try:
            if backend.load(new):
                out["kept"].append(name)
                continue
            value = backend.load(name) or ""
            if not value:
                out["missing"].append(name)
            elif backend.save(value, "Job Finder", new) and backend.load(new) == value:
                out["copied"].append(name)
            else:
                out["failed"].append(name)
        except Exception as e:                                  # noqa: BLE001 - one key must never stop an upgrade
            errlog.warn("upgrade.copy_keys", e, "The program carried on with a default.")
            out["failed"].append(name)
    return out


def run_upgrade(program_dir, old_folder, new_folder, backup_dir, move, today=None, verify=None, vault=None, names=None, scope_fn=None, only=None):
    """Backup and read it back, then move(old_folder, new_folder), then point the program at new_folder (profile.txt).
    Nothing is written to old_folder. If the backup check or the move fails, profile.txt is not written (the old data stays in use) and the
    new folder is removed only if this call made it. verify(zip_path, manifest) may replace the read-back in a test (it must return the differing names)."""
    today = today or date.today()
    old_folder, new_folder, program_dir = Path(old_folder), Path(new_folder), Path(program_dir)
    try:
        same = new_folder.resolve() == old_folder.resolve() or old_folder.resolve() in new_folder.resolve().parents
    except OSError:
        same = True
    if same:
        raise UpgradeStopped("the new folder is the old folder or inside it; nothing was changed", code="new_inside")
    existed = new_folder.exists()
    if existed and any(new_folder.iterdir()):         # D10-10: a destination that already holds data is never merged into or removed
        raise UpgradeStopped("the new folder already holds files; nothing was changed", code="new_not_empty")
    backup = make_verified_backup(old_folder, backup_dir, today, verify, only)
    try:
        move(old_folder, new_folder)
    except Exception as e:                      # noqa: BLE001  (any failure leaves the old data in use)
        kept = new_folder.is_dir() and any(new_folder.iterdir())
        if not existed and not kept:                  # D10-10: only an empty folder this call made is removed; files already moved there are never deleted
            _remove_tree(new_folder)
        raise UpgradeStopped("the move failed (%s); the old data is still in use%s" % (type(e).__name__, ("; files already moved are kept in %s" % new_folder) if kept else ""), code="move") from e
    new_folder.mkdir(parents=True, exist_ok=True)
    (new_folder / RECORD).write_text(json.dumps({"upgraded": today.isoformat(), "old": str(old_folder), "backup": backup["path"]}, indent=1) + "\n", encoding="utf-8")
    (program_dir / POINTER).write_text(str(new_folder) + "\n", encoding="utf-8")
    out = {"backup": backup, "new": str(new_folder)}
    if names:                                   # the keys follow the data: copied to the new profile's own names, values never shown
        out["keys"] = copy_keys(names, vault, new_folder, scope_fn)
    return out


def _remove_tree(path):
    import shutil
    shutil.rmtree(path, ignore_errors=True)


def undo_upgrade(program_dir, today=None):
    """Put the previous version's data back in use: remove profile.txt, keep the new folder as <name>.undone-<date>. The old folder is not touched.
    Refused after 30 days or when there is no upgrade to undo. Returns the new folder's kept name."""
    today = today or date.today()
    program_dir = Path(program_dir)
    pointer = program_dir / POINTER
    if not pointer.is_file():
        raise UpgradeStopped("there is no upgrade to undo", code="no_upgrade")
    lines = [ln.strip() for ln in pointer.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
    new = Path(lines[0]) if lines else None
    if new is None or not new.is_dir():
        raise UpgradeStopped("the upgraded folder was not found; nothing was changed", code="folder_gone")
    try:
        when = date.fromisoformat(json.loads((new / RECORD).read_text(encoding="utf-8"))["upgraded"])
    except (OSError, ValueError, KeyError):
        raise UpgradeStopped("the upgrade has no date on record; nothing was changed", code="no_date")
    if today - when > timedelta(days=UNDO_DAYS):
        raise UpgradeStopped("the upgrade is older than %d days; undo is no longer offered" % UNDO_DAYS, code="too_old")
    kept = new.with_name("%s.undone-%s" % (new.name, today.isoformat()))
    n = 2
    while kept.exists():
        kept = new.with_name("%s.undone-%s (%d)" % (new.name, today.isoformat(), n))
        n += 1
    try:
        new.rename(kept)
    except OSError as e:                        # a program has the folder open
        raise UpgradeStopped("the upgraded folder could not be renamed (%s); nothing was changed" % type(e).__name__, code="rename") from e
    try:
        pointer.unlink()
    except OSError as e:
        try:
            kept.rename(new)                    # put it back so the pointer is not left pointing at nothing
        except OSError:
            pass
        raise UpgradeStopped("the pointer file could not be removed (%s); nothing was changed" % type(e).__name__, code="pointer") from e
    return str(kept)


def referenced_names(cfg, mail_names=None):
    """The vault names the settings point to: the mailbox, the Apify key, any 'secret_name' / 'secret' / 'vault_name' field at any depth.
    mail_names maps a mailbox kind to its default name (jf.mail.SECRET_NAMES)."""
    mail_names = mail_names or {"gmail": "JobFinder Gmail", "imap": "JobFinder Mail"}
    names = []

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("secret_name", "secret", "vault_name") and isinstance(v, str) and v.strip():
                    names.append(v)
                else:
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(cfg)
    mb = ((cfg.get("linkedin") or {}).get("mailbox") or {}) if isinstance(cfg, dict) else {}
    if isinstance(mb, dict) and mb.get("enabled") and not any(n for n in names if "mail" in n.lower() or "gmail" in n.lower()):
        names.append(mail_names.get(str(mb.get("provider") or "gmail"), "JobFinder Mail"))
    ls = (cfg.get("linkedin_search") or {}) if isinstance(cfg, dict) else {}
    if isinstance(ls, dict) and (ls.get("paid_runs") is True or ls.get("enabled")):      # paid_runs is what the program writes and reads
        names.append("JobFinder Apify")
    return list(dict.fromkeys(names))


def names_missing(cfg, backend, mail_names=None):
    """Names the settings refer to that the vault does not hold (empty list = every credential is found; nothing needs entering again)."""
    return [n for n in referenced_names(cfg, mail_names) if not (backend.load(n) or "")]


def score_differences(cfg_before, cfg_after, adverts, matcher_class=None, geo_class=None):
    """Titles of the bench adverts whose score differs between two settings ([] = identical). adverts: dicts with title, employer, location,
    market, area, description, source. An advert rejected by one and not by the other counts as different."""
    if matcher_class is None:
        from .matching import Matcher as matcher_class      # noqa: N813
    if geo_class is None:
        from jf.profile.geo import Geo as geo_class                  # noqa: N813

    def scores(cfg):
        m = matcher_class(cfg, {"excluded": [], "preferred": []}, geo_class(cfg), "")
        out = {}
        for i, a in enumerate(adverts):          # by position: two adverts may share a title
            v = dict(a)
            rejected = m.screen(v)
            if rejected is None:
                rejected = m.assess(v)
            out[i] = ("rejected", str(rejected)) if rejected is not None else ("score", v.get("score"))
        return out

    a, b = scores(cfg_before), scores(cfg_after)
    return sorted({adverts[i]["title"] for i in a if a[i] != b[i]})
