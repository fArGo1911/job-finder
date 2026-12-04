"""What an application's detail shows beyond its card (walk R38-4): the stage history (each change with the words on screen and who made it),
every interview with its date, kind and state (a moved one says where it moved from), and the whole note. Reads only.
Times are the local text the tracker keeps ("2026-11-12T14:00:00"); nothing here converts them, so no timezone can shift a day (walk R44-4)."""
from datetime import date

from . import model

BY = {"user": "you", "page": "you, on the page", "import": "imported from your marks", "mail": "a job e-mail"}


def _label(state, rnd):
    return model.LABELS.get(state, str(state or "")).format(n=rnd or 1)


def build(app, today=None):
    """-> {stages: [{at, state, label, by, current}], interviews: [{id, round, at, kind, status, moved_from, coming_up}], note}. Never raises on a thin record."""
    app = app if isinstance(app, dict) else {}
    today = today or date.today().isoformat()
    hist = [h for h in app.get("history") or [] if isinstance(h, dict) and h.get("state")]
    if not hist and app.get("applied_at"):
        hist = [{"at": app["applied_at"], "state": "applied", "by": "user"}]
    hist.sort(key=lambda h: str(h.get("at") or ""))
    stages = [{"at": h.get("at"), "state": h["state"], "label": _label(h["state"], h.get("round")), "by": BY.get(h.get("by"), "you"), "current": i == len(hist) - 1}
              for i, h in enumerate(hist)]
    ivs = []
    for iv in sorted((i for i in app.get("interviews") or [] if isinstance(i, dict)), key=lambda i: str(i.get("at") or "")):
        moves = [m for m in iv.get("moves") or [] if isinstance(m, dict)]
        ivs.append({"id": iv.get("id"), "round": iv.get("round"), "at": iv.get("at"), "kind": iv.get("kind"), "status": iv.get("status"),
                    "moved_from": moves[-1].get("from") if moves else None,
                    "coming_up": iv.get("status") in ("booked", "moved") and str(iv.get("at") or "")[:10] >= today})
    return {"stages": stages, "interviews": ivs, "note": str(app.get("note") or "")}
