"""S79 'What to fix': at most three plain lines under Your results by CV and angle (S20 E11, element E15; F-15.16, P5.8).

Each line is a fixed sentence from the copy deck (stats.advice.*) filled with the person's own counts. No AI, no network, no score: it
says what the numbers show, never why, and never tells anyone what to do. Shown only from 20 applications. Thresholds (8 applications
a group, 25 points, 60%) are GUESS in the spec and fixed here until measured. A line never claims what it cannot know: a CV with no
saved read-back, an application with no place or an unreadable file simply gives no line.

Rules: A1 the better CV (reply rate by CV label), A2 the same for what the person led with (not repeated when A1 compares the same
applications), A3 a CV whose last read-back had a problem (sent 5 or more times), A4 a place that holds most of the applications with no
reply. Hidden kinds live in config.json stats.advice.hidden (the person's own display choice, with Undo)."""
from datetime import datetime

from .. import i18n
from . import model, outcomes

KINDS = ("better", "read", "place")
MIN_GROUP = 8
MIN_POINTS = 25
MIN_SENT_FOR_READ = 5
MIN_NO_REPLY_PLACE = 8
MIN_SHARE_PERCENT = 60
NO_REPLY_DAYS = 14
MAX_LINES = 3


def hide(hidden, kind):
    """The hidden list with `kind` added (only a known kind; never twice)."""
    out = [k for k in (hidden or []) if k in KINDS]
    if kind in KINDS and kind not in out:
        out.append(kind)
    return out


def restore(current, previous):
    """Undo: the list as it was before the press."""
    return [k for k in (previous or []) if k in KINDS]


def _groups(items, field):
    """{label: {"ids": [...], "heard": [...]}} for the applications that carry `field` of cv_sent; one label is one group."""
    out = {}
    for key in sorted(items):
        a = items[key]
        label = ((a.get("cv_sent") or {}).get(field) or "").strip() if isinstance(a.get("cv_sent"), dict) else ""
        if not label:
            continue
        g = out.setdefault(label, {"ids": [], "heard": [], "file": None})
        g["ids"].append(key)
        if outcomes.reached(a)["heard"]:
            g["heard"].append(key)
        if field == "label" and not g["file"]:
            g["file"] = (a.get("cv_sent") or {}).get("file") or None
    return out


def _better(items, field, lang):
    """-> (line or None, the two sets of ids compared). Integer arithmetic, so exactly 25 points counts."""
    g = {k: v for k, v in _groups(items, field).items() if len(v["ids"]) >= MIN_GROUP}
    if len(g) < 2:
        return None, None
    rate = lambda v: (len(v["heard"]), len(v["ids"]))
    best = max(g, key=lambda k: (len(g[k]["heard"]) / len(g[k]["ids"]), k))
    worst = min(g, key=lambda k: (len(g[k]["heard"]) / len(g[k]["ids"]), k))
    (r1, a1), (r2, a2) = rate(g[best]), rate(g[worst])
    if best == worst or 100 * (r1 * a2 - r2 * a1) < MIN_POINTS * a1 * a2:
        return None, None
    text = i18n.t("stats.advice.better", lang, cv=best, r=r1, a=a1, cv2=worst, r2=r2, a2=a2)
    return ({"kind": "better", "text": text, "ids": list(g[best]["ids"]), "heard_ids": list(g[best]["heard"])},
            (frozenset(g[best]["ids"]), frozenset(g[worst]["ids"])))


def _default_readback(file):
    """The saved Check-the-files result for a CV file, from the profile's state folder; None when there is none."""
    import json
    from pathlib import Path
    from ..core import paths
    name = Path(str(file)).name
    for folder in ("readback", "checks"):
        p = paths.P("state", folder, name + ".json")
        if p.is_file():
            return json.loads(p.read_text(encoding="utf-8"))
    return None


def _problem(readback, file):
    """The first plain problem of a CV's last read-back, or ''. Anything unreadable or clean gives ''."""
    try:
        res = readback(file)
        for p in (res or {}).get("problems") or []:
            text = str((p or {}).get("text") or "").strip().rstrip(".")
            if text:
                return text
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        pass
    return ""


def _read_line(items, readback, lang):
    groups = _groups(items, "label")
    for label in sorted(groups, key=lambda k: (-len(groups[k]["ids"]), k)):
        g = groups[label]
        if len(g["ids"]) < MIN_SENT_FOR_READ or not g["file"]:
            continue
        reason = _problem(readback, g["file"])
        if reason:
            return {"kind": "read", "text": i18n.t("stats.advice.read", lang, cv=label, reason=reason), "ids": list(g["ids"]), "file": g["file"]}
    return None


def _start(a):
    d = model.parse_dt(a.get("applied_at"))
    if d:
        return d
    firsts = [model.parse_dt(e.get("at")) for e in a.get("history") or []]
    firsts = [x for x in firsts if x]
    return min(firsts) if firsts else None


def _place_line(items, places, today, lang):
    silent = []
    for key in sorted(items):
        a = items[key]
        start = _start(a)
        if outcomes.reached(a)["heard"] or start is None or (today - start).days < NO_REPLY_DAYS:
            continue
        silent.append(key)
    by = {}
    for key in silent:
        place = str((places or {}).get(key) or items[key].get("place") or "").strip()
        if place:
            by.setdefault(place, []).append(key)
    if not by:
        return None
    place = max(by, key=lambda p: (len(by[p]), p))
    n, m = len(by[place]), len(silent)
    if n < MIN_NO_REPLY_PLACE or 100 * n < MIN_SHARE_PERCENT * m:
        return None
    return {"kind": "place", "text": i18n.t("stats.advice.place", lang, n=n, m=m, place=place), "ids": by[place]}


def build(apps, hidden=(), places=None, readback=None, today=None, lang=None):
    """The block as data: {"shown", "n", "min", "head", "none", "lines": [{kind, text, ids, ...}], "hidden": [kinds]}."""
    items = (apps or {}).get("applications") or {}
    hidden = [k for k in (hidden or []) if k in KINDS]
    n = len(items)
    out = {"shown": n >= outcomes.MIN_APPLICATIONS, "n": n, "min": outcomes.MIN_APPLICATIONS, "lines": [], "hidden": hidden,
           "head": i18n.t("stats.advice.head", lang), "none": i18n.t("stats.advice.none", lang)}
    if not out["shown"]:
        return out
    today = today or datetime.now()
    found = []
    line, compared = _better(items, "label", lang)
    if line:
        found.append(line)
    line2, compared2 = _better(items, "angle", lang)
    if line2 and compared2 != compared:
        found.append(line2)
    read = _read_line(items, readback or _default_readback, lang)
    if read:
        found.append(read)
    place = _place_line(items, places, today, lang)
    if place:
        found.append(place)
    out["lines"] = [x for x in found if x["kind"] not in hidden][:MAX_LINES]
    if not out["lines"] and hidden and found:
        out["none"] = i18n.t("stats.advice.all_hidden", lang)
    elif not out["lines"] and len(hidden) == len(KINDS):
        out["none"] = i18n.t("stats.advice.all_hidden", lang)
    out["words"] = {"see": i18n.t("stats.advice.see", lang), "hide": i18n.t("stats.advice.hide", lang), "hidden_undo": i18n.t("stats.advice.hidden_undo", lang),
                    "shown_undo": i18n.t("stats.advice.shown_undo", lang), "followup_link": i18n.t("stats.advice.followup_link", lang)}
    out["words"]["show_hidden"] = i18n.t("stats.advice.show_hidden", lang, n=len(hidden))
    return out
