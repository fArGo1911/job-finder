"""'Make it better' (S7, P2.5): the first-day guide. After the first free search, Decide shows one card that offers the optional extras, each with
its cost and what leaves the PC, each opening its own wizard or screen. This file is the logic only: which rows apply, when the card shows,
hide with Undo, expiry after 14 days. Nothing here switches anything on (a paid or LinkedIn feature stays off until the user's own switch).
`build()` is pure: the caller passes what it knows (a dict) and a clock. Where the choices are kept: state/setup.json key "better"."""
import time

from jf import i18n, watchlist
from jf.core import paths
from .core import load_json
from jf.core import errlog

EXPIRY_DAYS = 14
ROWS = ("mail", "employers", "linkedin", "schedule", "key", "paid", "fill")
TARGETS = {"mail": "#/setup/mail", "employers": "#/employers?focus=add", "linkedin": "#/experience?import=linkedin",
           "schedule": "#/settings/schedule?focus=add", "key": "#/settings/connections?source={source}", "paid": "#/settings/sources",
           "fill": "#/setup/looking-for?focus=roles&fill=cv"}


def copy(lang=None):
    """The words of the card's frame, in the language of the profile (every key written out so the wording standard can see it is used)."""
    return {"title": i18n.t("better.title", lang), "line": i18n.t("better.line", lang), "not_now": i18n.t("better.not_now", lang),
            "not_for_me": i18n.t("better.not_for_me", lang), "details": i18n.t("vocab.show_details", lang)}


def row_copy(lang=None):
    """row -> (title, chip, button, details), in the language of the profile."""
    t = lambda k: i18n.t(k, lang)       # noqa: E731
    return {
        "mail": (t("better.mail.title"), t("better.mail.chip"), t("better.mail.button"), t("better.mail.details")),
        "employers": (t("vocab.employers_to_watch"), t("better.employers.chip"), t("better.employers.button"), t("better.employers.details")),
        "linkedin": (t("better.linkedin.title"), t("better.linkedin.chip"), t("better.linkedin.button"), t("better.linkedin.details")),
        "schedule": (t("better.schedule.title"), t("better.schedule.chip"), t("better.schedule.button"), t("better.schedule.details")),
        "key": (t("better.key.title"), t("better.key.chip"), t("better.key.button"), t("better.key.details")),
        "paid": (t("better.paid.title"), t("better.paid.chip"), t("vocab.set_up_paid_searches"), t("better.paid.details")),
        "fill": (t("better.fill.title"), t("better.fill.chip"), t("better.fill.button"), t("better.fill.details")),
    }


def _site_names(ctx, lang=None):
    """The paid sites' names in the profile language (W4-05): the catalogue label when there is one, else the pack's own label."""
    out = []
    for key, label in zip(ctx.get("paid_keys") or [], ctx.get("paid_sites") or []):
        name = i18n.t("sources.label." + key, lang)
        out.append(label if name == "sources.label." + key else name)
    return out or list(ctx.get("paid_sites") or [])


def _fill(text, ctx, source=None, lang=None):
    return text.format(source=source or "", places=ctx.get("places") or i18n.t("better.places_default", lang),
                       paid_sites=", ".join(_site_names(ctx, lang)), service=ctx.get("paid_service") or "")


def _applicable(ctx):
    """Row ids that apply and are not done (S7.8: a row that does not apply is absent)."""
    out = []
    for r in ROWS:
        if ctx.get(r + "_done"):
            continue
        if r == "key" and not ctx.get("key_sources"):
            continue
        if r == "paid" and not ctx.get("paid_sites"):
            continue
        if r == "fill" and not ctx.get("private_ai_ready"):
            continue
        out.append(r)
    return out


def build(ctx, now=None, lang=None):
    """-> {show, rows, details}. Hidden when: legacy profile, first search not finished, 14 days gone, put away, or no row left (S7.1, 7, 9, 12)."""
    now = now if now is not None else time.time()
    hide = {"show": False, "rows": [], "details": []}
    first = ctx.get("first_search_at")
    if ctx.get("legacy") or not first or ctx.get("hidden") or now - first > EXPIRY_DAYS * 86400:
        return hide
    rows = []
    words = row_copy(lang)
    failed, started = ctx.get("failed") or {}, ctx.get("in_progress") or {}
    for r in _applicable(ctx):
        if r in set(ctx.get("rows_hidden") or []):
            continue
        for source in (ctx["key_sources"] if r == "key" else [None]):
            sid = source["id"] if source else None
            title, chip, button, details = words[r]
            label = source["label"] if source else None
            state = "failed" if r in failed else ("started" if r in started else "todo")
            rows.append({"id": f"key:{sid}" if sid else r, "row": r, "title": _fill(title, ctx, label, lang), "chip": _fill(chip, ctx, None, lang),
                         "button": i18n.t("better.try_again", lang) if state == "failed" else (i18n.t("better.carry_on", lang) if state == "started" else button), "state": state,
                         "failure": failed.get(r), "target": TARGETS[r].format(source=sid or ""), "details": _fill(details, ctx, label, lang)})
    if not rows:
        return hide
    return {"show": True, "rows": rows, "details": [x["details"] for x in rows]}


# ---- what the user chose (kept in state/setup.json)
def _state():
    from . import setup_api
    st = setup_api.load_state()
    return st, st.setdefault("better", {"hidden": False, "rows_hidden": []})


def hide_row(row):
    from . import setup_api
    st, b = _state()
    if row not in b["rows_hidden"]:
        b["rows_hidden"].append(row)
    setup_api.save_state(st)
    return {"route": "better/show_row", "row": row}


def show_row(row):
    from . import setup_api
    st, b = _state()
    b["rows_hidden"] = [r for r in b["rows_hidden"] if r != row]
    setup_api.save_state(st)


def put_away(on=True):
    from . import setup_api
    st, b = _state()
    b["hidden"] = bool(on)
    setup_api.save_state(st)
    return {"route": "better/put_away", "on": not on}


def _covers(source_id, cfg):
    """False only when the source's country packs are known and none of them is a country of the person's places; True when the places or the packs are unknown (nothing is hidden by a guess)."""
    try:
        from jf.profile import countries
        have = {countries.code((p or {}).get("country")) for p in (cfg.get("locations") or {}).values() if isinstance(p, dict)} - {""}
        want = set(countries.source_countries(source_id))
        return not have or not want or bool(have & want)
    except Exception:       # deliberate: a card that cannot tell shows the row
        return True


def context():
    """Gather what the card needs from the profile: nothing is changed, nothing is sent."""
    from . import setup_api
    st = setup_api.load_state()
    b = st.get("better") or {}
    cfg = load_json(paths.P("config.json"), {}) or {}
    pack = load_json(paths.program_dir() / "packs" / "sources.json", {}) or {}
    paid = [s for s in pack.get("sources", []) if s.get("paid")]
    keyed = [s for s in pack.get("sources", []) if s.get("needs_key") and not s.get("paid")
             and not ((cfg.get("sources") or {}).get(s["key"]) or {}).get("secret")]
    keyed = [s for s in keyed if _covers(s["key"], cfg)]               # J-H5: no key offered for a board that does not cover the person's country
    return {"legacy": bool(st.get("had_config")), "first_search_at": st.get("first_search_at"), "hidden": b.get("hidden"),
            "rows_hidden": b.get("rows_hidden"), "mail_done": bool((cfg.get("mail_tracking") or {}).get("enabled")) or str((cfg.get("mail") or {}).get("provider") or "none") in ("gmail", "imap", "microsoft"),   # R53-1: the mail card writes the mail section
            "employers_done": bool(watchlist.employers()), "schedule_done": bool((cfg.get("schedule") or {}).get("times")),
            "linkedin_done": bool(st.get("linkedin_imported")), "key_sources": [{"id": s["key"], "label": s.get("label", s["key"])} for s in keyed],
            "paid_sites": [s.get("label", s["key"]) for s in paid], "paid_keys": [s["key"] for s in paid], "paid_service": "Apify" if paid else "",
            "private_ai_ready": (cfg.get("ai") or {}).get("mode") == "local" and bool((cfg.get("ollama") or {}).get("enabled"))}


def _lang(svc):
    try:
        return i18n.language(svc.control()._cfg())
    except Exception as e:       # noqa: BLE001 - no profile services (tests): the reference language
        errlog.warn("better_card._lang", e, "The program carried on with a default.")
        return None


def _card(b, svc):
    lang = _lang(svc)
    return dict(build(context(), lang=lang), ok=True, copy=copy(lang))


def _hide_row(b, svc):
    """Not now hides a row TYPE (every key row at once), so the answer names what was put away (walk R57-2, R58-12)."""
    row = str(b.get("row") or "")
    lang = _lang(svc)
    try:
        titles = [x["title"] for x in build(context(), lang=lang)["rows"] if x["row"] == row]
    except Exception as e:       # noqa: BLE001 - the message is a courtesy; the hide still happens
        errlog.warn("better_card._hide_row", e, "The program carried on with a default.")
        titles = []
    undo = hide_row(row)
    if not titles:
        return {"ok": True, "undo": undo}
    text = i18n.t("better.away_one", lang, list=titles[0]) if len(titles) == 1 else i18n.t("better.away_many", lang, list=", ".join(titles))
    return {"ok": True, "undo": undo, "message": text}


def _show_row(b, svc):
    show_row(str(b.get("row") or ""))
    return {"ok": True}


def _put_away(b, svc):
    return {"ok": True, "undo": put_away(b.get("on", True) is not False),
            "message": i18n.t("better.put_away", _lang(svc))}


ROUTES = {"better/card": _card, "better/hide_row": _hide_row, "better/show_row": _show_row, "better/put_away": _put_away}
