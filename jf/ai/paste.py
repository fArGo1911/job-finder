"""AI.1 / S81: the person's own Claude or ChatGPT app, by copy and paste. Job Finder shows a request made only of an advert's words; the person copies it into their own
app and pastes the answer back. No key, no network call, no process: nothing here sends anything. The CV check is the cloud route's own (providers.private_material and
holds_private) and no yes lifts it: only tasks that send advert text alone are offered (S47 E2).

BUILT here (the logic; the route is jf/ai_paste.py): prepare (is the task offered, does the request hold CV words), copied (the log row, no text), accept (empty, too long, a code fence,
the task's own reader). NOT here: the dialog on the page, and the task that builds its request and reads its answer; both call prepare / accept (S81 §18)."""
import json
import re
import time

from jf import i18n
from jf.ai import providers
from jf.core import errlog

TASKS = ("tailor", "ask")          # tasks that send advert text alone (S47 E2); anything that needs CV, experience or answers is not offered
MAX_ANSWER = 20000
INNER_FENCE = re.compile(r"```[A-Za-z0-9_-]*[ \t]*\n(.*?)\n[ \t]*```", re.S)


class PasteRefused(ValueError):
    """The message is the catalogue key's plain sentence, shown as it is; `code` names it for the page."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _say(code, lang):
    """The plain sentence for a refusal, from the catalogue, in the profile's language (literal calls so the wording standard sees each key used)."""
    return {
        "not_for_this": lambda: i18n.t("ai.paste.not_for_this", lang),
        "private": lambda: i18n.t("ai.paste.private", lang),
        "too_long": lambda: i18n.t("ai.paste.too_long", lang),
        "unreadable": lambda: i18n.t("ai.paste.unreadable", lang),
        "empty": lambda: i18n.t("ai.paste.empty", lang),
        "no_request": lambda: i18n.t("ai.paste.no_request", lang),
    }[code]()


def _refuse(code, cfg=None):
    return PasteRefused(code, _say(code, i18n.language(cfg)))


def offered(task):
    return task in TASKS


def prepare(cfg, task, prompt):
    """-> {task, prompt, words, chars, parts}. Raises PasteRefused for a task that needs CV words or a request that holds CV or profile lines (no yes lifts it).
    If the CV layer cannot be read the request is refused too (the guard fails closed, as for a key)."""
    if not offered(task):
        raise _refuse("not_for_this", cfg)
    prompt = str(prompt or "")
    if not prompt.strip():
        raise _refuse("no_request", cfg)
    try:
        forbidden = providers.private_material(cfg)
    except ValueError as e:
        raise PasteRefused("private", str(e)) from e
    if providers.holds_private(prompt, forbidden):
        raise _refuse("private", cfg)
    return {"task": task, "prompt": prompt, "words": len(prompt.split()), "chars": len(prompt),
            "parts": ["advert title", "employer", "advert text", "the format asked for"]}


def copied(task, prompt, when=None):
    """The log row for one Copy: what was handed to the person, how big, never the text (S81.4). A failed write is never raised (the copy is not hidden by it)."""
    entry = {"when": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(when if when is not None else time.time())),
             "what": ("AI request shown to paste: " + str(task))[:80], "to": "your own app (pasted by you)", "provider": "paste", "model": "",
             "chars": len(str(prompt or "")), "words": len(str(prompt or "").split()), "cv_text": False, "ok": True, "code": "", "via": "paste",
             "sent_by_job_finder": False}
    try:
        p = providers.log_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as e:                       # noqa: BLE001
        try:
            errlog.warn("AI paste log", e, "The copy went ahead; the line in What left this PC is missing.")
        except Exception as e:                        # noqa: BLE001
            errlog.warn("paste.copied", e, "The program carried on with a default.")
            pass
    return entry


def clean(answer, cfg=None):
    """The pasted answer as the key route's reply would have been: exactly one fenced block (with or without sentences around it) is the answer, unwrapped; with none
    or several the text is kept whole for the task's reader (which finds its own JSON). Raises PasteRefused when empty or over the limit."""
    text = str(answer or "").replace("\r\n", "\n").strip()
    if not text:
        raise _refuse("empty", cfg)
    if len(text) > MAX_ANSWER:
        raise _refuse("too_long", cfg)
    blocks = INNER_FENCE.findall(text)
    if len(blocks) == 1:
        return blocks[0].strip()
    return text


def accept(answer, reader=None, cfg=None):
    """-> what the task's own reader makes of the answer (or the cleaned text with no reader). A reader that raises or returns nothing is `unreadable`: the one line and
    nothing saved (S81.6)."""
    text = clean(answer, cfg)
    if reader is None:
        return text
    try:
        out = reader(text)
    except Exception as e:                       # noqa: BLE001  (a reader's own error is not echoed: it may quote the answer)
        raise _refuse("unreadable", cfg) from e
    if out is None or out == "" or out == [] or out == {}:
        raise _refuse("unreadable", cfg)
    return out
