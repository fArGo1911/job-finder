"""AI.1 / S81: the route of the paste-in AI (my own Claude or ChatGPT app). Web layer: it reads the saved settings and answers the page; every rule is in jf/ai/paste.py."""
from jf import i18n
from jf.ai import paste


def _button(code, lang):
    """The one recovery button of a refusal: another AI for a task this route cannot serve, else Not now."""
    if code == "not_for_this":
        return i18n.t("ai.paste.choose_other", lang)
    return i18n.t("ai.paste.cancel", lang)


def _route(b, svc):
    """POST /api/setup/ai/paste {action: prepare | copied, task, prompt} -> {ok, request} or {ok: false, code, message, button}. The answer is read by the task
    (accept) because only the task knows its reader; the page asks the task's own route for that."""
    from jf import setup_api
    action = str(b.get("action") or "prepare")
    task, prompt = str(b.get("task") or ""), str(b.get("prompt") or "")
    try:
        req = paste.prepare(setup_api._cfg(svc), task, prompt)
    except paste.PasteRefused as e:
        return {"ok": False, "code": e.code, "message": str(e), "button": _button(e.code, i18n.language(setup_api._cfg(svc)))}
    if action == "copied":
        paste.copied(task, prompt)
    return {"ok": True, "request": req}


ROUTES = {"ai/paste": _route}
