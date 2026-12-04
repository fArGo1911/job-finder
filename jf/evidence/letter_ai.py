"""The AI-written letter (D-34/D-37, BENCHMARK BM.5 part 1). 'Your own sentences' (jf/evidence/letter.py) stays the default; this is the other mode. The AI writes in its own
words, but only from the lines the person chose for this advert, and whatever it writes goes through letter.trace_ai(): every fact in it must be in the person's own sources,
or the letter is blocked and says which. The prompt carries the chosen lines and the job only: never the name, a phone number, an e-mail address or any other CV line.
This module sends nothing itself: `ask` is the call the route gives it (the AI on this PC, or a cloud AI after a yes for this task, jf/ai/consent.py)."""
import re

from . import letter as L
from jf.core import errlog

MODES = ("own", "ai")
MESSAGES = {
    "no_ai": "No AI is set up. Your own sentences work without one.",
    "ai_failed": "The AI did not write a letter. Your own sentences still work.",
    "private_text": "A line of yours holds a phone number or an e-mail address, so nothing was sent to the AI. Take it out of that line and try again.",
    "needs_more": "None of your answers fit this advert yet. Add something you have done, then try again.",
}
PHONE = re.compile(r"\+?\d[\d ()-]{7,}\d")


def _is_date(candidate):
    """A year range ('2018-2026', '2012 - 2018'), a run of years or a date (12-03-2019, 2019-03-12) is not a phone number (R45-11)."""
    parts = re.findall(r"\d+", candidate)
    years = all(len(p) == 4 and 1900 <= int(p) <= 2099 for p in parts)
    day_month_year = len(parts) == 3 and sorted(len(p) for p in parts) in ([1, 1, 4], [1, 2, 4], [2, 2, 4]) and any(len(p) == 4 for p in parts)
    return (len(parts) >= 2 and years) or day_month_year


def phones(text):
    """The phone numbers in a text: the long digit runs that are not dates or year ranges."""
    return [m.strip() for m in PHONE.findall(text or "") if not _is_date(m)]


def no_ai(cfg, cloud=False):
    """True when the AI asked for is not set up: AI 'none'; for a cloud letter anything but 'cloud'; for a letter on this PC neither 'local'/'private' nor the local AI switched on."""
    cfg = cfg if isinstance(cfg, dict) else {}
    ai = cfg.get("ai") if isinstance(cfg.get("ai"), dict) else {}
    mode = ai.get("mode")
    if cloud:
        return mode != "cloud"
    ollama = cfg.get("ollama") if isinstance(cfg.get("ollama"), dict) else {}
    return mode not in ("local", "private") and not ollama.get("enabled") or mode == "none"


def mode_of(cfg):
    """'ai' only when config.json says so exactly; anything else, including a damaged value, is 'own'."""
    letters = (cfg or {}).get("letters") if isinstance(cfg, dict) else None
    return "ai" if isinstance(letters, dict) and letters.get("mode") == "ai" else "own"


def build_prompt(units, bridge, title, employer, notes="", language=""):
    """`language`: a code from jf.letter_language.LANGS; blank or English = the letter as it always was (plain British English)."""
    tongue = "plain British English"
    if language and language != "en":
        from .. import letter_language as _ll
        tongue = "plain " + _ll.NAMES.get(language, "English")
    lines = "\n".join("- " + u["text"].strip() for u in units)
    return ("Write the body of a cover letter in the first person, 120 to 200 words, in " + tongue + ".\n"
            "Use ONLY the facts in the lines below. Do not add any number, year, name, employer, job title, qualification or claim that is not in them.\n"
            "Do not write a greeting, a sign-off or a name.\n\n"
            f"The job: {title}" + (f" at {employer}" if employer else "") + "\n\nThe person's own lines:\n" + lines
            + (f"\n\nWhy they want this move (their own words): {bridge.strip()}" if bridge and bridge.strip() else "")
            + (f"\n\nThings to take into account: {notes.strip()}" if notes and notes.strip() else ""))


def _holds_private(prompt, forbidden):
    """The same rule as jf.ai.providers.holds_private (letters and digits only, lower case, NFKC), kept here because the evidence layer may not
    import the AI layer (ARCHITECTURE section 2). It only refuses early: the cloud route's ask_cloud_checked() still checks again before sending."""
    import unicodedata

    def norm(s):
        return "".join(c for c in unicodedata.normalize("NFKC", str(s or "")).lower() if c.isalnum())
    p = norm(prompt)
    return any(f and norm(f) and norm(f) in p for f in forbidden)


def _forbidden(name, cv_text):
    out = [name] if name and name.strip() else []
    out += L.EMAIL.findall(cv_text or "")
    out += phones(cv_text)
    return out


def _clean(raw, name):
    """The AI's body without a greeting, sign-off, name or contact line it was told not to write."""
    keep = []
    for ln in (raw or "").splitlines():
        if not ln.strip() or L._bare(ln) or L.GREETING_LINE.match(ln) or L._contact_only(ln) or (name and ln.strip().lower() == name.strip().lower()):
            continue
        keep.append(ln.strip())
    return "\n\n".join(keep)


def write(bank, cv_text, requirements, title, employer, ask, name="", bridge="", notes="", greeting=L.GREETING, signoff=L.SIGNOFF, max_lines=4, language=""):
    """-> {ok, text, check, blocked, mode} or {ok: False, code, message}. `ask(prompt)` returns the AI's text and may raise."""
    units, _ev = L.evidence_units(bank, cv_text, requirements, max_lines)
    if not units:
        return {"ok": False, "code": "needs_more", "message": MESSAGES["needs_more"], "button": "Add something you have done"}
    if language and language != "en" and greeting == L.GREETING and signoff == L.SIGNOFF:
        from .. import letter_language as _ll
        greeting, signoff = _ll.greeting_signoff(language)
    prompt = build_prompt(units, bridge, title, employer, notes, language=language)
    if _holds_private(prompt, _forbidden(name, cv_text)):
        return {"ok": False, "code": "private_text", "message": MESSAGES["private_text"], "button": "Look at my answers"}
    try:
        raw = ask(prompt)
    except Exception as e:                                    # noqa: BLE001 - the page gets a plain sentence; the own-sentences letter is still there
        errlog.warn("letter_ai.write", e, "The program carried on with a default.")
        return {"ok": False, "code": "ai_failed", "message": MESSAGES["ai_failed"], "button": "Use my own sentences"}
    body = _clean(raw, name)
    if not body:
        return {"ok": False, "code": "ai_failed", "message": MESSAGES["ai_failed"], "button": "Use my own sentences"}
    text = "\n\n".join([greeting, body, signoff + (("\n" + name.strip()) if name and name.strip() else "")])
    check = L.trace_ai(text, bank, cv_text, extra=(notes or "") + "\n" + (bridge or ""), advert="\n".join(str(r) for r in requirements or []), title=title, employer=employer, name=name)
    return {"ok": True, "text": text, "check": check, "blocked": check["blocked"], "mode": "ai", "lines_used": len(units)}
