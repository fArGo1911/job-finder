"""The wizard's step list and "Step n of N" (owner, 30 Nov 2026, desktop only): one list of the steps on the person's path, in order, that drives the header
count, the list on the left of every step, 'Run setup again' and the tests.

The path's steps are jf.setup_api.START_PATHS[path] (the ones the person goes through in turn) followed by the optional steps that are not already on it
(mail, and the paid boards on the free path). N counts every one of them, optional ones included. A step is shown as done, current, upcoming or skipped:
  done      earlier on the path than the step the person is on, or an optional step that is really set up (a mailbox saved, paid boards on)
  skipped   the person pressed Skip on it (state/setup.json 'skipped', the same note the contacts step already keeps) and it is not set up since
  current   the step on screen
Routes (added to jf.setup_api.ROUTES):
  wizard/steps {at}   -> {ok, path, at, n, total, steps: [{id, title, optional, status}], next: {id, title} | null}
  wizard/skip  {step} -> {ok}   (a step of the path, remembered as skipped; nothing else changes)
Words come from packs/wizard_copy.json (step titles; common.optional, common.skipped ...)."""
import json
from datetime import datetime

from jf.core import errlog


def _setup():
    from jf import setup_api          # imported when used: setup_api imports this module for its routes
    return setup_api


def path_ids(path=None):
    """The ids of every step on a path, in order: the one list that the count, the left list and the tests read."""
    sa = _setup()
    path = path if path in sa.START_PATHS else sa.start_path()
    mine = list(sa.START_PATHS[path])
    return mine + [s for s in sa.STEPS if s not in mine]


def _words():
    sa = _setup()
    return sa._copy_in_profile_language(json.loads(json.dumps(sa.wizard.load_copy())))


def _really_set_up(sid, svc):
    """Optional steps that can be finished outside the wizard: the answer comes from the data, not from where the person stood."""
    sa = _setup()
    try:
        if sid == "mail":
            from . import better_card
            return bool(better_card.context().get("mail_done"))
        if sid == "contacts":
            from . import contacts_wizard
            return bool(contacts_wizard.current()[0])
        if sid == "linkedin":
            return bool(sa._linkedin_state(svc)[0])
    except Exception as e:      # noqa: BLE001  (an unreadable config shows the step as not done, never an error)
        errlog.warn("setup_steps._really_set_up", e, "The step is shown as not done.")
    return False


def _steps(b, svc):
    sa = _setup()
    path = sa.start_path()
    ids = path_ids(path)
    at = b.get("at") if isinstance(b.get("at"), str) else ""
    st = sa.load_state()
    sk = st.get("skipped") if isinstance(st.get("skipped"), dict) else {}
    cp = _words()
    by_id = {s["id"]: s for s in cp["steps"]}
    on_path = set(sa.START_PATHS[path])
    hub = at == "extras" or st.get("done") is True          # past the first search: every step of the path itself is behind the person
    here = ids.index(at) if at in ids else -1
    out = []
    for i, sid in enumerate(ids):
        s = by_id[sid]
        if sid == at:
            status = "current"
        elif sid not in on_path and (sid != "contacts" or hub or here >= len(on_path)) and _really_set_up(sid, svc):
            status = "done"
        elif sk.get(sid):
            status = "skipped"
        elif sid in on_path and ((here >= 0 and i < here) or hub):
            status = "done"
        else:
            status = "upcoming"
        out.append({"id": sid, "title": s["title"], "optional": bool(s.get("optional") or s.get("skippable")), "status": status})
    nxt = out[here + 1] if 0 <= here < len(on_path) - 1 else None
    return {"ok": True, "path": path, "at": at, "n": here + 1 if here >= 0 else 0, "total": len(out), "steps": out,
            "next": {"id": nxt["id"], "title": nxt["title"]} if nxt else None}


def _skip(b, svc):
    sa = _setup()
    sid = b.get("step")
    if sid not in path_ids():
        return {"ok": False, "code": "bad_step", "message": _words()["common"]["bad_step"], "button": "OK"}
    st = sa.load_state()
    sk = st.get("skipped") if isinstance(st.get("skipped"), dict) else {}
    sk[sid] = datetime.now().isoformat(timespec="seconds")
    st["skipped"] = sk
    sa.save_state(st)
    return {"ok": True}


def _found(b, svc):
    """wizard/found {} -> {ok, known, count, good}: what the first search found, from the same results file the search screen counted (jobs, and how many are
    an Excellent or Good match). known is False when there is no results file: the page then says nothing about a number it does not have."""
    sa = _setup()
    data = sa._read_results()      # through the advert store, as the search screen reads it (no module reads last_results.json itself)
    jobs = data.get("jobs", []) if isinstance(data, dict) else (data or [])
    if not isinstance(jobs, list):
        return {"ok": True, "known": False, "count": 0, "good": 0}
    rows = [j for j in jobs if isinstance(j, dict)]
    return {"ok": True, "known": data is not None, "count": len(rows), "good": sum(1 for j in rows if j.get("category") in ("Excellent match", "Good match"))}


ROUTES = {"wizard/steps": _steps, "wizard/skip": _skip, "wizard/found": _found}
