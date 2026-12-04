"""Follow this website (EXEC-SEARCH-01): POST /api/follow/<add|list|read|confirm|remove|undo|schedule|mode|checked>, answered by jf/follow.py.
No page uses these yet. Every answer is {ok, ...} with a plain sentence from the wording catalogue in the profile's language."""
from jf import follow, i18n
from jf.core import load_json, paths


def _lang():
    return i18n.language(load_json(paths.P("config.json"), {}))


def _row(e, lang):
    return dict({k: v for k, v in e.items() if k != "seen"}, words=follow.message(e, lang))


def _said(key):
    return {"ok": False, "message": follow._say("follow.msg." + key, _lang())}


def _guard(fn):
    def route(h, p, b, ctx):
        b = b if isinstance(b, dict) else {}
        try:
            return h.reply(200, fn(b, _lang()))
        except KeyError:
            return h.reply(200, _said("gone"))
        except ValueError as e:
            return h.reply(200, _said(str(e) if str(e) in ("bad_address", "bad_schedule", "already") else "bad_address"))
    return route


def _add(b, lang):
    return {"ok": True, "page": _row(follow.follow(b.get("address"), b.get("schedule"), name=b.get("name")), lang)}


def _list(b, lang):
    return {"ok": True, "pages": [_row(e, lang) for e in follow.pages()]}


def _read(b, lang):
    r = follow.read(str(b.get("id") or ""), cfg=load_json(paths.P("config.json"), {}))
    return dict(r, page=_row(r["page"], lang))


def _confirm(b, lang):
    return {"ok": True, "adverts": follow.confirm(str(b.get("id") or ""), b.get("accepted") or [])}


def _remove(b, lang):
    return {"ok": True, "undo": {"route": "undo", "trash_id": follow.unfollow(str(b.get("id") or ""))}}


def _undo(b, lang):
    e = follow.undo_unfollow(str(b.get("trash_id") or ""))
    return {"ok": True, "page": _row(e, lang)} if e else _said("gone")


def _schedule(b, lang):
    return {"ok": True, "page": _row(follow.set_schedule(str(b.get("id") or ""), b.get("schedule")), lang)}


def _mode(b, lang):
    return {"ok": True, "page": _row(follow.set_mode(str(b.get("id") or ""), b.get("mode")), lang)}


def _checked(b, lang):
    e, was = follow.mark_checked(str(b.get("id") or ""))
    return {"ok": True, "page": _row(e, lang), "was": was}


ROUTES = {"/api/follow/" + name: _guard(fn) for name, fn in (("add", _add), ("list", _list), ("read", _read), ("confirm", _confirm), ("remove", _remove),
                                                             ("undo", _undo), ("schedule", _schedule), ("mode", _mode), ("checked", _checked))}
PREFIXES = {}
