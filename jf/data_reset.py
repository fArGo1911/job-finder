"""Delete all my data (P7.2, spec S66 E6): move a profile's own data to a dated folder beside it and remove the stored keys.

Nothing here knows about screens. A screen (owned by the R.2 lane) calls plan() to show the counts and run() after the person confirms.
Safety, in the order a stranger would want it:
  * plan() and run(execute=False) only LIST; they change nothing.
  * run(execute=True) refuses the live profile (the folder jf.core.paths.profile_dir() names right now) unless allow_live=True is passed:
    tests and trials work on scratch folders and can never reach it by accident.
  * Stored keys are removed through `backend` when one is given; with none, they are removed only when the live profile is being
    reset on purpose (allow_live=True). A scratch run never touches Windows Credential Manager.
  * Data is MOVED, not deleted: the dated folder stays until the person deletes it. Backups the person made elsewhere are not touched.
  * When the profile folder is also the program folder (the older layout: a config.json beside job_finder.py), only the named data items
    move, never program files; the dated folder is made beside the program folder.
Kind: local file moves and Windows Credential Manager only; no network, no telemetry."""
import fnmatch
import hashlib
import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from jf.core import paths
from jf.profile import secrets_store
from jf.core import errlog

# What the person owns inside a profile (NOT packs/: that is the program's own folder, in the owner's layout the same folder as the profile; a test holds this) (names and patterns, matched on each top-level entry). Anything not named here is left alone when the
# profile is also the program folder.
DATA_PATTERNS = (
    "config.json", "config.backup-*", "searches.json", "searches.backup-*", "named_searches.json", "named_searches.json.tmp", "employers.json", "employers_discovered.json",
    "history.json", "history-*.json", "marks.json", "marks-*.json", "marks_exports", "learned.json", "learned-*.json",
    "recruiters.json", "answer_bank.db", "answer_bank.db-*", "adverts.db", "adverts.db-*", "adverts.db.damaged-*", "state", "cvs", "cv-tailored", "cover_letters", "last_results.json",
    "last_run.json", "results.csv", "rejected.csv", "report.html", "linkedin_alerts", "linkedin_import", "profile.txt",
    "evidence", "tracker", "lexicon.json", "trash.json", "watchlist.json", "followed_pages.json", "owner_labels.json", "backups",      # the experience bank, angles and links; applications and contacts; the profile's own lexicon; the evidence trash
)
# Keys Job Finder itself stores in Windows Credential Manager (jf/profile/vault.py, ai_providers.py, linkedin_search.py); keys named in config.json
# (a mailbox's secret_name, a source's secret) are added when a profile is read.
KNOWN_KEY_NAMES = secrets_store.KNOWN_KEY_NAMES


def _same(a, b):
    try:
        return Path(a).resolve() == Path(b).resolve()
    except OSError:
        return False


def is_live(profile):
    """True when `profile` is the folder the program is using right now."""
    return _same(profile, paths.profile_dir())


def _is_program_folder(profile):
    return _same(profile, paths.program_dir())


RECOVERY_OWNER = ".jobfinder-recovery"
NO_LEGACY_UNDO = ".jobfinder-no-legacy-undo"
PROFILE_ID = "profile_id.txt"
PROFILE_FILES = {"config.json", PROFILE_ID}


def _data_entries(profile, managed_only=False):
    profile = Path(profile)
    if not profile.is_dir():
        return []
    entries = sorted(profile.iterdir(), key=lambda p: p.name.lower())
    if managed_only or _is_program_folder(profile):
        names = DATA_PATTERNS + ((PROFILE_ID,) if managed_only else ())
        entries = [e for e in entries if any(fnmatch.fnmatch(e.name, pat) for pat in names)]
    else:
        entries = [e for e in entries if e.name not in (".venv", "__pycache__", NO_LEGACY_UNDO)]
    return entries


def _recovery_owner(profile):
    return hashlib.sha256(os.path.normcase(str(Path(profile).resolve())).encode("utf-8")).hexdigest()


def mark_recovery(folder, profile):
    """Record ownership of a directory Job Finder just created for this profile."""
    try:
        (Path(folder) / RECOVERY_OWNER).write_text(_recovery_owner(profile), encoding="ascii")
    except OSError:
        pass  # the recovery copy works; permanent deletion will leave an unverified folder alone


def owns_recovery(folder, profile):
    """A matching recovery name alone is not proof that Job Finder owns the directory."""
    folder = Path(folder)
    marker = folder / RECOVERY_OWNER
    try:
        return (folder.resolve() == folder.absolute() and not marker.is_symlink() and marker.is_file()
                and marker.read_text(encoding="ascii") == _recovery_owner(profile))
    except (OSError, RuntimeError, UnicodeError):
        return False


def recovery_archive_stamp(archive, profile):
    """Ownership receipt for one restore safety archive, tied to its name and profile."""
    return ("Job Finder restore safety\n" + _recovery_owner(profile) + "\n" + Path(archive).name).encode("utf-8")


def recovery_profile_id(directory):
    """The ID already present in an old recovery folder, read without following a redirect."""
    path = Path(directory) / PROFILE_ID
    try:
        if path.resolve() == path.absolute() and path.is_file() and path.stat().st_size <= 64:
            value = path.read_text(encoding="ascii").strip()
            if re.fullmatch(r"[a-f0-9]{32}", value):
                return value
    except (OSError, RuntimeError, UnicodeError):
        pass
    return ""


def refuse_legacy_undo(profile):
    """Keep ambiguous pre-wipe folders out of in-app Undo across future resets and restores."""
    flag = Path(profile) / NO_LEGACY_UNDO
    try:
        with flag.open("xb"):
            pass
    except FileExistsError:
        pass


def can_undo_recovery(folder, profile):
    """Before a permanent wipe allow legacy Undo, then allow only Job Finder-owned recovery folders."""
    folder, profile = Path(folder), Path(profile)
    try:
        return (folder.resolve() == folder.absolute()
                and (not os.path.lexists(profile / NO_LEGACY_UNDO) or owns_recovery(folder, profile)))
    except (OSError, RuntimeError):
        return False


def _verify_managed_entries(entries):
    """Refuse a whole-profile wipe if a managed directory contains another profile or a redirect."""
    def fail(error):
        raise error

    for entry in entries:
        if entry.resolve() != entry.absolute():
            raise ValueError(f"{entry.name} is a redirected path")
        for root, dirs, names in os.walk(entry, onerror=fail) if entry.is_dir() else ():
            if PROFILE_FILES.issubset(names):
                raise ValueError(f"{entry.name} contains a separate Job Finder profile")
            if any((Path(root) / name).resolve() != (Path(root) / name).absolute() for name in dirs + names):
                raise ValueError(f"{entry.name} contains a redirected path")


def move_back(held, original):
    """Undo one move of `held` (now in a dated folder) to `original`. A plain move back when `original` is gone; when the failed move was a copy that
    stopped part way (a file open in another program), the files the folder lost are copied back from the full copy, then the copy is removed."""
    held, original = Path(held), Path(original)
    if not held.exists():
        return
    if not original.exists():
        shutil.move(str(held), str(original))
    elif held.is_dir() and original.is_dir():
        shutil.copytree(held, original, dirs_exist_ok=True, copy_function=lambda a, b: None if Path(b).exists() else shutil.copy2(a, b))
        shutil.rmtree(held, ignore_errors=True)


def move_all(entries, dest):
    """Move each entry into dest. A fault on one (usually a file open in another program) puts every entry back exactly as it was, then re-raises
    the OSError: nothing is left split across two folders."""
    done = []
    try:
        for e in entries:
            e = Path(e)
            done.append(e)
            shutil.move(str(e), str(Path(dest) / e.name))
    except OSError:
        for e in reversed(done):
            try:
                move_back(Path(dest) / e.name, e)
            except OSError:
                pass
        raise


def _count(entry):
    if entry.is_dir():
        return sum(1 for p in entry.rglob("*") if p.is_file())
    return 1


def key_names(profile):
    """Every key name this profile could hold: the known ones plus any named in its config.json (kept in jf.profile.secrets_store, which the logs also use)."""
    return secrets_store.key_names(profile)


def stored_key_names(profile, backend=None):
    """R61-30: of key_names(), the ones this profile really has in the key store (read, never shown). The dialog counts these, not the names Job Finder knows."""
    out = []
    try:
        be = secrets_store._backend(backend)
    except Exception as e:                                    # noqa: BLE001 - no key store here: none are stored
        errlog.warn("data_reset.stored_key_names", e, "The program carried on with a default.")
        return out
    for name in key_names(profile):
        try:
            if be.load(secrets_store._scoped(name, backend, profile)):
                out.append(name)
        except Exception as e:                                # noqa: BLE001 - an unreadable store counts as nothing stored
            errlog.warn("data_reset.stored_key_names", e, "The program carried on with a default.")
            continue
    return out


def destination(profile, now=None):
    """The dated folder the data moves to, beside the profile folder."""
    profile = Path(profile)
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    return profile.parent / f"{profile.name} - data removed {stamp}"


def plan(profile=None, now=None, backend=None, managed_only=False):
    """What a reset would do, changing nothing: {'profile', 'destination', 'items': [{name, files}], 'files', 'keys': [names], 'keys_stored': [names really stored], 'live'}."""
    profile = Path(profile) if profile is not None else paths.profile_dir()
    items = [{"name": e.name, "files": _count(e)} for e in _data_entries(profile, managed_only)]
    return {"profile": str(profile), "destination": str(destination(profile, now)), "items": items,
            "files": sum(i["files"] for i in items), "keys": key_names(profile), "keys_stored": stored_key_names(profile, backend), "live": is_live(profile)}


def run(profile=None, execute=False, allow_live=False, backend=None, now=None, managed_only=False):
    """Plan, and with execute=True do it. Returns the plan plus {'executed', 'moved', 'keys_removed', 'keys_skipped', 'refused'}.
    Never raises for a refusal: the reason is in 'refused' and nothing was changed."""
    profile = Path(profile) if profile is not None else paths.profile_dir()
    out = dict(plan(profile, now, backend, managed_only), executed=False, moved=[], keys_removed=[], keys_skipped="", refused="")
    if not execute:
        return out
    if out["live"] and not allow_live:
        out["refused"] = "this is the profile Job Finder is using now; it is reset only when asked for on purpose (allow_live)"
        return out
    if not Path(profile).is_dir():
        out["refused"] = "there is no such profile folder"
        return out
    dest = Path(out["destination"])
    if dest.exists():
        out["refused"] = "the dated folder already exists; nothing was moved"
        return out
    entries = _data_entries(profile, managed_only)
    if managed_only:
        try:
            _verify_managed_entries(entries)
        except (OSError, RuntimeError, ValueError) as error:
            out["refused"] = str(error)
            return out
    dest.mkdir(parents=True)
    try:
        move_all(entries, dest)
    except OSError:
        try:
            dest.rmdir()
        except OSError:
            pass
        out["refused"] = "a file could not be moved, probably because it is open in another program (close your CV or letter and try again); everything was put back"
        return out
    out["moved"] = [e.name for e in entries]
    out["executed"] = True
    if backend is None and not (out["live"] and allow_live):
        out["keys_skipped"] = "keys were not touched: this was not the live profile and no key store was given"
        return out
    for name in out["keys"]:
        if secrets_store.delete(name, backend=backend, profile=profile):     # the keys of THIS profile only (scoped by its folder, W59)
            out["keys_removed"].append(name)
    return out


def elsewhere_words(lang):
    """ELSEWHERE said in `lang` (R116-5): the catalogue rows hold the English words of ELSEWHERE and their Swedish."""
    from . import i18n
    return [{"what": i18n.t("set.data.yd_else_mail_what", lang), "where": i18n.t("set.data.yd_else_mail_where", lang)},
            {"what": i18n.t("set.data.yd_else_ms_what", lang), "where": i18n.t("set.data.yd_else_ms_where", lang)},
            {"what": i18n.t("set.data.yd_else_apify_what", lang), "where": i18n.t("set.data.yd_else_apify_where", lang)}]


def kept_words(lang):
    """The sentence that says what Delete all my data leaves where it is, in `lang`."""
    from . import i18n
    return i18n.t("set.data.yd_kept", lang)
