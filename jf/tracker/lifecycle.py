"""Changing an application's state, and Undo of the last change (DATA-MODELS section 3).

BUILT: a dated history in which every change says who made it ("user", "page", "import", "mail"). The state and round
always equal the last history entry. Closed applications can be reopened; that is a history entry like any other."""
from . import model


def change_state(app, state, *, by, at, round=None, **extra):
    """Add one history entry and make it the current state. `at` is a datetime (naive local). A time earlier than the
    last entry is refused (history stays sorted). `interviewing` takes a round (1 if none given); any other state has none."""
    if state not in model.STATES:
        raise ValueError(f"unknown state {state!r}")
    when = model.iso(at)
    h = app.setdefault("history", [])
    if h and when < h[-1]["at"]:
        raise ValueError("that change is older than the last one on this application")
    rnd = None
    if state == "interviewing":
        rnd = round if round is not None else (app.get("round") or 1)
        if not (isinstance(rnd, int) and not isinstance(rnd, bool) and rnd >= 1):
            raise ValueError("a round is a whole number from 1")
    entry = {"at": when, "state": state, "by": by}
    if rnd is not None:
        entry["round"] = rnd
    entry.update(extra)
    h.append(entry)
    app["state"], app["round"] = state, rnd
    return entry


def undo_last(app):
    """Remove only the last history entry and go back to the one before it. Returns the removed entry, or None when
    there is nothing before it to go back to (the first entry is the application itself)."""
    h = app.get("history") or []
    if len(h) < 2:
        return None
    gone = h.pop()
    app["state"], app["round"] = h[-1]["state"], h[-1].get("round")
    return gone


def is_open(app):
    return app.get("state") in model.OPEN_STATES


def timeline(app, limit=6):
    """The stage line of an application: the history oldest first, at most `limit` steps, and how many more there are (S68 E10)."""
    h = app.get("history") or []
    steps = [{"at": e.get("at"), "state": e.get("state"), "round": e.get("round"), "label": model.LABELS.get(e.get("state"), "").format(n=e.get("round") or 1)} for e in h[:limit]]
    return {"steps": steps, "more": max(0, len(h) - limit)}
