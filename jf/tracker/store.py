"""Reading and writing tracker/applications.json and tracker/contacts.json (the one writer; screens go through the API).

BORROWED from jf/core/safefile.py (this project's own): a dated copy before each write, an atomic write, and a file that
cannot be read is set aside, never written over. Every function takes the folder, so a test can use a temporary one;
no folder given = the profile's tracker folder."""
import json

from jf.core import paths
from jf.core import safefile
from . import model


def tracker_dir(folder=None):
    from pathlib import Path
    return Path(folder) if folder else paths.P("tracker")


def _bad(d):
    return not isinstance(d, dict)


def _load(path, key):
    d, ok = safefile.read_json(path, _bad)
    if not d:
        return {"schema": model.SCHEMA, key: {}}, ok
    if not isinstance(d.get(key), dict):
        d[key] = {}
    return d, ok


def load_applications(folder=None):
    """-> {"schema": 1, "applications": {...}}; empty when there is no file yet. A file that cannot be read comes back
    empty and is set aside by safefile (marks.damaged style), so the next save never overwrites it."""
    return _load(tracker_dir(folder) / "applications.json", "applications")[0]


def load_contacts(folder=None):
    return _load(tracker_dir(folder) / "contacts.json", "contacts")[0]


def _save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    _, ok = safefile.read_json(path, _bad)
    if not ok:
        raise OSError(f"{path.name} cannot be read and could not be set aside, so it is not written over")
    safefile.write_atomic(path, json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True) + "\n")


def save_applications(data, folder=None):
    data["schema"] = model.SCHEMA
    _save(tracker_dir(folder) / "applications.json", data)


def save_contacts(data, folder=None):
    data["schema"] = model.SCHEMA
    _save(tracker_dir(folder) / "contacts.json", data)
