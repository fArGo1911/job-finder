"""JSON routes for the Employers page (S25): POST /api/employers/<route>. Thin: every rule lives in jf/watchlist.py.
Answers are {ok: true, ...} or {ok: false, message}. Nothing here reads past a pasted page (detect) and nothing is sent anywhere else."""
import json

from jf import watchlist as wl
from jf.core import errlog
from jf.core import paths
from .core import load_json


def _seed():
    return load_json(paths.P("packs", "seed", "employers.json"), None) or load_json(paths.program_dir() / "packs" / "seed" / "employers.json", [])


def _row(e):
    cd = wl.cooldown_of(e)
    return {"id": e["id"], "name": e.get("name"), "platform": e.get("platform"), "careers_url": e.get("careers_url", ""), "active": e.get("active", True),
            "checked_at": e.get("checked_at"), "paused_at": e.get("paused_at"), "legacy": bool(e.get("legacy")),
            "found": bool(e.get("discovered")) and e.get("active") is False and not e.get("paused_at"),      # found by a search, never ticked: not paused, not watched (U-10)
            "cooldown_until": cd.isoformat(timespec="minutes") if cd else None}


def _state(b):
    rows = wl.employers()
    return {"ok": True, "watched": [_row(e) for e in rows if e.get("platform") != wl.PAGE_ONLY], "weekly": [_row(e) for e in wl.weekly_round()],
            "suggestions": wl.suggestions(cv_employers=b.get("cv_employers") or [], places=b.get("places") or [], seed=_seed()), "empty": not rows}


def _detect(b):
    return {"ok": True, "result": wl.classify(str(b.get("text") or ""))}


def _watch(b):
    found = b.get("result")
    if not isinstance(found, dict):
        return {"ok": False, "message": "Nothing to watch yet. Paste the employer's careers page first."}
    try:
        e = wl.watch(found, name=b.get("name"))
    except ValueError as err:
        return {"ok": False, "message": str(err)}
    return {"ok": True, "employer": _row(e), "undo": {"route": "undo_watch", "ids": [e["id"]]}}


def _tick(b):
    s = wl.suggestions(cv_employers=b.get("cv_employers") or [], places=b.get("places") or [], seed=_seed())
    added = wl.tick(s["shown"], [str(i) for i in b.get("ids") or []])
    return {"ok": True, "added": [_row(e) for e in added], "undo": {"route": "undo_watch", "ids": [e["id"] for e in added]}}


def _one(fn):
    def go(b):
        try:
            return {"ok": True, "employer": _row(fn(str(b.get("id") or"")))}
        except KeyError:
            return {"ok": False, "message": "That employer is not on your list any more."}
    return go


def _rename(b):
    try:
        return {"ok": True, "employer": _row(wl.rename(str(b.get("id") or ""), b.get("name")))}
    except (KeyError, ValueError) as e:
        return {"ok": False, "message": "That name cannot be used." if isinstance(e, ValueError) else "That employer is not on your list any more."}


def _stop(b):
    try:
        return {"ok": True, "undo": {"route": "undo_stop", "trash_id": wl.stop(str(b.get("id") or ""))}}
    except KeyError:
        return {"ok": False, "message": "That employer is not on your list any more."}


def _mark(b):
    try:
        e, prev = wl.mark_checked(str(b.get("id") or ""))
    except KeyError:
        return {"ok": False, "message": "That employer is not on your list any more."}
    return {"ok": True, "employer": _row(e), "undo": {"route": "unmark", "id": e["id"], "was": prev}}


def _unmark(b):
    try:
        wl._edit(str(b.get("id") or ""), lambda e: e.update(checked_at=b.get("was")) if b.get("was") else e.pop("checked_at", None))
    except KeyError:
        pass
    return {"ok": True}


def _undo_stop(b):
    e = wl.undo_stop(str(b.get("trash_id") or ""))
    return {"ok": True, "employer": _row(e)} if e else {"ok": False, "message": "The Trash no longer has it."}


def _undo_watch(b):
    wl.undo_watch([str(i) for i in b.get("ids") or []])
    return {"ok": True}


ROUTES = {"state": _state, "detect": _detect, "watch": _watch, "tick": _tick, "pause": _one(wl.pause), "resume": _one(wl.resume), "rename": _rename,
          "stop": _stop, "mark_checked": _mark, "unmark": _unmark, "undo_stop": _undo_stop, "undo_watch": _undo_watch}


def handle(path, body):
    """-> (status, answer), the answer's sentences said in the profile's language (jf/server_words.py; English and unknown sentences stay as they are)."""
    from . import setup_api
    code, answer = _handle(path, body)
    return code, setup_api._in_profile_language(answer)


def _handle(path, body):
    fn = ROUTES.get(path.strip("/"))
    if fn is None:
        return 404, {"ok": False, "message": "not found"}
    try:
        return 200, fn(body if isinstance(body, dict) else {})
    except Exception as e:                       # noqa: BLE001 - the page gets a plain sentence, the detail goes to errors.log
        errlog.record(f"employers page, {path}", e)
        return 200, {"ok": False, "message": "Job Finder could not do that. Nothing was changed."}
