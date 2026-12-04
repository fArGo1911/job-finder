"""trash.json: what the person deleted waits here for 30 days and can be put back exactly where it was (DATA-MODELS 4b, DESIGN-LANGUAGE 11.5).
BUILT (a 60-line file of our own shape; nothing to borrow). Item: {id "tr_<8 base32>", kind, label, deleted_at, home {file, path, index}, payload}.
The caller says where the item lived and hands over the item exactly as it was; put_back() gives it back with its home, so the owner of the
file can insert it at the same index. Items older than 30 days go on start (purge); empty() removes the rest after the dialog the screen shows."""
import json
import secrets
from datetime import datetime, timedelta, timezone

from jf.core import paths
from jf.core import safefile

KEEP_DAYS = 30
_B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"


def new_id(kind):
    """R8: '<kind>_<8 base32>', never derived from personal text."""
    return kind + "_" + "".join(secrets.choice(_B32) for _ in range(8))


def now_iso(now=None):
    return (now or datetime.now(timezone.utc).astimezone()).isoformat(timespec="seconds")


def trash_file():
    return paths.P("trash.json")


def _load(path):
    data, ok = safefile.read_json(path, lambda d: not isinstance(d, dict) or not isinstance(d.get("items", []), list))
    if not ok:
        raise OSError("trash.json cannot be read and could not be set aside, so it was not written over")
    data = data or {}
    data.setdefault("schema", 1)
    data.setdefault("items", [])
    return data


def _save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    safefile.write_atomic(path, json.dumps(data, indent=1, ensure_ascii=False))


def items(path=None):
    return list(_load(path or trash_file())["items"])


def add(kind, label, home, payload, now=None, path=None):
    """Put one deleted thing in the trash. -> the trash id."""
    path = path or trash_file()
    data = _load(path)
    tid = new_id("tr")
    data["items"].append({"id": tid, "kind": kind, "label": str(label)[:80], "deleted_at": now_iso(now), "home": home, "payload": payload})
    _save(path, data)
    return tid


def take(trash_id, path=None):
    """Remove one item from the trash and return it (the caller puts its payload back at its home). None when it is not there (already
    put back, emptied or older than 30 days)."""
    path = path or trash_file()
    data = _load(path)
    for i, it in enumerate(data["items"]):
        if it.get("id") == trash_id:
            del data["items"][i]
            _save(path, data)
            return it
    return None


def purge(now=None, path=None):
    """Remove items older than KEEP_DAYS (run on start). -> how many went."""
    path = path or trash_file()
    data = _load(path)
    limit = (now or datetime.now(timezone.utc).astimezone()) - timedelta(days=KEEP_DAYS)
    keep, gone = [], 0
    for it in data["items"]:
        try:
            when = datetime.fromisoformat(it["deleted_at"])
            if when.tzinfo is None:
                when = when.replace(tzinfo=limit.tzinfo)
            old = when < limit
        except (KeyError, ValueError, TypeError):
            old = False                      # unreadable date: keep it rather than lose something the person may want
        if old:
            gone += 1
        else:
            keep.append(it)
    if gone:
        data["items"] = keep
        _save(path, data)
    return gone


def empty(path=None):
    path = path or trash_file()
    data = _load(path)
    n = len(data["items"])
    if n:
        data["items"] = []
        _save(path, data)
    return n
