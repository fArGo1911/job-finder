"""Made for jobs (S31): the page's calls /api/made/<action>. The logic is jf/made.py; this only reads the body and answers. Nothing is sent anywhere."""
import json

from jf import made
from jf.core import paths

ACTIONS = ("list", "open", "open_folder", "remove", "undo", "details")


def _copy():
    from jf import pack_copy
    return pack_copy.current("made_copy")


def handle(h, p, b, ctx):
    action = p.rsplit("/", 1)[1]
    if action not in ACTIONS:
        return h.reply(404, {"error": "not found"})
    b = b if isinstance(b, dict) else {}
    if action == "list":
        r = made.build(find=str(b.get("find") or ""), cv=str(b.get("cv") or ""), sort=str(b.get("sort") or "newest"))
        return h.reply(200, dict(r, copy=_copy()))
    if action == "open":
        return h.reply(200, made.open_file(b.get("ref")))
    if action == "open_folder":
        return h.reply(200, made.open_folder(b.get("ref")))
    if action == "remove":
        return h.reply(200, made.remove(b.get("key")))
    if action == "undo":
        return h.reply(200, made.undo(b.get("key")))
    return h.reply(200, made.details(b.get("ref")))


ROUTES = {}
PREFIXES = {"/api/made/": handle}
