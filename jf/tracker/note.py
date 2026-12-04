"""S80 'A short note' (F-15.17, J4.8): a note of at most 300 characters to one named person at an employer about one job, from fixed lines and the person's
OWN sentences, each with where it came from. BUILT: the sentences come from jf.evidence.letter (the S72 choice of the lines that answer the advert) and the check from
jf.evidence.check and letter.unsupported_facts (the S72 sentence check), so there is one rule for letters and notes. No AI here, no network, no mail, nothing sent:
the person copies the note and sends it themselves. The optional AI sentence (ai_sentence) takes an ask() the caller passes, only after the per-task yes, and only
the advert's title, employer and requirement lines (never the CV, entries, name or contact details).

  build(name, title, employer, requirements, bank, cv_text, signoff="", chosen=None, skip=()) -> {text, count, over, lines[{text, kind, source, label}], none_fit, no_first_name, no_advert}
  candidates(bank, cv_text, requirements, room, skip=()) -> up to 5 own sentences that fit `room` characters, best match first
  check(text, bank, cv_text, title, employer, requirements, name="", ai=(), signoff="") ->{rows, blocked, blocked_lines, over, count, can_copy}
  cut(text) -> (text cut to 300 characters, was_cut)
  ai_sentence(ask, title, employer, requirements, forbidden=()) -> {ok, text} or {ok: False, code, message}
  save_draft / mark_copied / mark_sent / unmark_sent: the person's `drafts[]` in tracker/contacts.json (at most 5, removed with the person)
All the words (the three fixed lines, labels, messages) are in packs/note_copy.json."""
import json
import re

from jf import i18n
from jf.core import paths
from jf.evidence import check as _check
from jf.evidence import letter as _letter
from jf.core import errlog

MAX = 300
OWN_MAX = 150
DRAFTS_MAX = 5
SWAP_MAX = 5
TITLE_MAX, EMPLOYER_MAX, FIRST_MAX, SIGNOFF_MAX = 60, 40, 30, 60
CONTACT = re.compile(r"(?i)[\w.+-]+@[\w-]+\.[\w.-]+|linkedin\.com|https?://|www\.|(?<!\d)\+?\d[\d ()-]{8,}\d")
GREETING = re.compile(r"(?i)^\s*(hello|hi|dear|hej|hallå)\b[^.!?\n]*,\s*$")


# one literal catalogue key per word, so the wording standard sees every row is used (packs/i18n/*.json "note.*"; the English is packs/note_copy.json)
_ROWS = {
    "title": lambda l: i18n.t("note.title", l),
    "nothing_sent": lambda l: i18n.t("note.nothing_sent", l),
    "greeting": lambda l: i18n.t("note.greeting", l),
    "greeting_plain": lambda l: i18n.t("note.greeting_plain", l),
    "greeting_plain_said": lambda l: i18n.t("note.greeting_plain_said", l),
    "reason": lambda l: i18n.t("note.reason", l),
    "ask": lambda l: i18n.t("note.ask", l),
    "count": lambda l: i18n.t("note.count", l),
    "too_long": lambda l: i18n.t("note.too_long", l),
    "cut": lambda l: i18n.t("note.cut", l),
    "swap": lambda l: i18n.t("note.swap", l),
    "again": lambda l: i18n.t("note.again", l),
    "copy": lambda l: i18n.t("note.copy", l),
    "copied": lambda l: i18n.t("note.copied", l),
    "blocked": lambda l: i18n.t("note.blocked", l),
    "blocked_many": lambda l: i18n.t("note.blocked_many", l),
    "sent": lambda l: i18n.t("note.sent", l),
    "task": lambda l: i18n.t("note.task", l),
    "sources": lambda l: i18n.t("note.sources", l),
    "none_fit": lambda l: i18n.t("note.none_fit", l),
    "no_person_job": lambda l: i18n.t("note.no_person_job", l),
    "no_advert": lambda l: i18n.t("note.no_advert", l),
    "closed": lambda l: i18n.t("note.closed", l),
    "label_fixed": lambda l: i18n.t("note.label_fixed", l),
    "label_you": lambda l: i18n.t("note.label_you", l),
    "label_cv": lambda l: i18n.t("note.label_cv", l),
    "label_advert": lambda l: i18n.t("note.label_advert", l),
    "label_edited": lambda l: i18n.t("note.label_edited", l),
    "label_none": lambda l: i18n.t("note.label_none", l),
    "label_contact": lambda l: i18n.t("note.label_contact", l),
    "label_empty": lambda l: i18n.t("note.label_empty", l),
    "ai_ask": lambda l: i18n.t("note.ai_ask", l),
    "ai_question": lambda l: i18n.t("note.ai_question", l),
    "ai_suggested": lambda l: i18n.t("note.ai_suggested", l),
    "ai_failed": lambda l: i18n.t("note.ai_failed", l),
    "ai_private": lambda l: i18n.t("note.ai_private", l),
    "open": lambda l: i18n.t("note.open", l),
    "job": lambda l: i18n.t("note.job", l),
    "box_label": lambda l: i18n.t("note.box_label", l),
    "back": lambda l: i18n.t("note.back", l),
    "swap_pick": lambda l: i18n.t("note.swap_pick", l),
    "swap_none": lambda l: i18n.t("note.swap_none", l),
    "changed": lambda l: i18n.t("note.changed", l),
    "started_again": lambda l: i18n.t("note.started_again", l),
    "marked_sent": lambda l: i18n.t("note.marked_sent", l),
    "task_ask": lambda l: i18n.t("note.task_ask", l),
    "task_yes": lambda l: i18n.t("note.task_yes", l),
    "task_no": lambda l: i18n.t("note.task_no", l),
    "copy_first": lambda l: i18n.t("note.copy_first", l),
    "details": lambda l: i18n.t("note.details", l),
    "ai_yes": lambda l: i18n.t("note.ai_yes", l),
    "ai_no": lambda l: i18n.t("note.ai_no", l),
    "ai_local": lambda l: i18n.t("note.ai_local", l),
    "asking": lambda l: i18n.t("note.asking", l),
    "load_failed": lambda l: i18n.t("note.load_failed", l),
    "count_label": lambda l: i18n.t("note.count_label", l),
}


def words(lang=None):
    """The words of the note in the language in force: packs/note_copy.json (English), and, for another language, its catalogue rows (note.*) over them."""
    try:
        out = json.loads((paths.program_dir() / "packs" / "note_copy.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    if lang and lang != i18n.REFERENCE:
        for k, row in _ROWS.items():
            text = row(lang)
            if text and text != "note." + k:
                out[k] = text
    return out


def first_name(name):
    """The first word of a name of two or more words; '' for one word or an initial (the greeting is then plain)."""
    parts = str(name or "").split()
    first = parts[0] if parts else ""
    if len(parts) < 2 or len(first.rstrip(".")) < 2:
        return ""
    return first[:FIRST_MAX]


def cut(text):
    text = str(text or "")
    return (text[:MAX], True) if len(text) > MAX else (text, False)


def _short(text, limit):
    """Cut at a word and end with '...' (in the box only, never in the stored job)."""
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    return (text[:limit - 3].rsplit(" ", 1)[0] or text[:limit - 3]).rstrip(" ,;:-") + "..."


def _signoff(text):
    """The person's own sign-off: its lines kept, at most 80 characters in all."""
    lines = [" ".join(ln.split()) for ln in str(text or "").splitlines() if ln.strip()]
    joined = "\n".join(lines)
    return joined if len(joined) <= SIGNOFF_MAX + 20 else _short(" ".join(lines), SIGNOFF_MAX + 20)


def _end(s):
    s = s.strip()
    return s if s[-1:] in ".!?" else s + "."


def _fixed(title, employer, first, w=None):
    w = w or words()
    greeting = w.get("greeting", "").replace("{first}", first) if first else w.get("greeting_plain", "")
    reason = w.get("reason", "").replace("{title}", _short(title, TITLE_MAX)).replace("{employer}", _short(employer, EMPLOYER_MAX))
    if not employer.strip():
        reason = reason.replace(" at .", ".")
    return greeting, reason, w.get("ask", "")


def candidates(bank, cv_text, requirements, room, skip=()):
    """Up to five of the person's own sentences (confirmed entries and CV lines that answer the advert, S72 choice) of at most min(150, room) characters, best match first.
    [{text (ends with a full stop), source 'you'|'cv', statement}]"""
    reqs = [str(r) for r in requirements or [] if str(r).strip()]
    if not reqs:
        return []
    units, _ev = _letter.evidence_units(bank, cv_text, reqs, max_lines=40)
    skipped = {_check._norm(s) for s in skip}
    out = []
    for u in units:
        text = _end(u["text"])
        if len(text) <= min(OWN_MAX, room) and _check._norm(text) not in skipped:
            out.append({"text": text, "source": u["source"], "statement": u.get("statement")})
        if len(out) >= SWAP_MAX:
            break
    return out


def build(name, title, employer, requirements, bank, cv_text, signoff="", chosen=None, skip=(), lang=None):
    w = words(lang)
    first = first_name(name)
    greeting, reason, ask = _fixed(str(title or ""), str(employer or ""), first, w)
    tail = _signoff(signoff)
    base = len(greeting) + 1 + len(reason) + 1 + len(ask) + (1 + len(tail) if tail else 0)
    room = MAX - base - 1
    reqs = [str(r) for r in requirements or [] if str(r).strip()]
    own = None
    cands = candidates(bank, cv_text, reqs, room, skip)
    if chosen:
        own = next((c for c in cands if _check._norm(c["text"]) == _check._norm(chosen)), None)
    own = own or (cands[0] if cands else None)
    lbl = lambda k: w.get("label_" + k, "")
    lines = [{"text": greeting, "kind": "fixed", "source": "fixed", "label": lbl("fixed")}, {"text": reason, "kind": "fixed", "source": "fixed", "label": lbl("fixed")}]
    if own:
        lines.append({"text": own["text"], "kind": "own", "source": own["source"], "label": lbl(own["source"]), "statement": own.get("statement")})
    lines.append({"text": ask, "kind": "fixed", "source": "fixed", "label": lbl("fixed")})
    if tail:
        lines.append({"text": tail, "kind": "signoff", "source": "fixed", "label": lbl("edited")})
    body = " ".join(x["text"] for x in lines[1:] if x["kind"] != "signoff")
    text = greeting + "\n" + body + (("\n" + tail) if tail else "")
    return {"text": text, "count": len(text), "over": len(text) > MAX, "lines": lines, "none_fit": own is None and bool(reqs), "no_first_name": not first,
            "no_advert": not reqs, "room": room}


def _contact_in(text):
    return bool(CONTACT.search(text or ""))


def check(text, bank, cv_text, title, employer, requirements, name="", ai=(), signoff="", lang=None):
    """The sentence check (S72 rules) on the note as it now stands. A sentence is a fixed line, an exact sentence of the person's confirmed entries or CV, an AI sentence
    or an edit whose facts (figures, dates, names, job words) are all in the person's sources, the advert, the title or the employer; anything else is a red line
    ('none') and so is a contact address. -> {rows[{text, source, label}], blocked, blocked_lines, over, count, can_copy}"""
    w = words(lang)
    text = str(text or "")
    first = first_name(name)
    fixed = {_check._norm(x) for x in _fixed(str(title or ""), str(employer or ""), first, w)}
    ai_norm = {_check._norm(s) for s in ai or []}
    corpus = "\n".join([s["text"] for s in _check._bank.confirmed(bank)] + [cv_text or "", "\n".join(str(r) for r in requirements or []), str(title or ""), str(employer or "")])
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if lines and GREETING.match(lines[0]):
        lines = lines[1:]
    mine = {_check._norm(x) for x in str(signoff or "").splitlines() if x.strip()}      # the person's own sign-off lines are theirs, not claims
    while len(lines) > 1 and (_letter.GREETING_LINE.match(lines[-1]) or _check._norm(lines[-1]) in mine):
        lines = lines[:-1]
    rows = []
    for s in (x for ln in lines for x in _letter.sentences(ln)):
        n = _check._norm(s)
        row = {"text": s, "source": "none", "label": ""}
        if _contact_in(s):
            row["label"] = w.get("label_contact", "")
        elif n in fixed:
            row.update(source="fixed", label=w.get("label_fixed", ""))
        else:
            got = _check.check_before_sending([s], bank, cv_text, fixed=())["rows"][0]
            if got["source"] in ("you", "cv"):
                row.update(source=got["source"], label=w.get("label_" + got["source"], ""))
            else:
                miss = _letter.unsupported_facts(s, corpus)
                if miss:
                    row["label"] = w.get("label_none", "").replace("{facts}", ", ".join(miss[:4]))
                elif n in ai_norm:
                    row.update(source="ai", label=w.get("ai_suggested", ""))
                else:
                    row.update(source="edited", label=w.get("label_edited", ""))
        rows.append(row)
    bad = [r["text"] for r in rows if r["source"] == "none"]
    over = len(text) > MAX
    return {"rows": rows, "blocked": bool(bad), "blocked_lines": bad, "over": over, "count": len(text), "too_long_by": max(0, len(text) - MAX),
            "can_copy": bool(text.strip()) and not over and not bad}


# ------------------------------------------------------------------------------------------------ the optional AI sentence (E10)
def ai_prompt(title, employer, requirements):
    lines = "\n".join("- " + str(r).strip() for r in requirements or [] if str(r).strip())
    return ("Write ONE sentence, at most 25 words, in plain British English, saying what this role is about, for a short note from a person interested in it.\n"
            "Use only the advert text below. Do not add any number, year, name or claim that is not in it. Do not write a greeting or a name.\n\n"
            f"The job: {title}" + (f" at {employer}" if employer else "") + "\n\nThe advert asks for:\n" + lines)


def _norm_private(s):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKC", str(s or "")).lower() if c.isalnum())


def ai_sentence(ask, title, employer, requirements, forbidden=(), lang=None):
    """-> {ok, text} (one sentence of at most 150 characters; the caller shows it as 'Suggested, from the advert' and runs check()) or {ok: False, code, message}.
    `ask(prompt)` is passed in and is only called with the advert's own words; a prompt holding any `forbidden` text (the person's name, e-mail, phone) is not sent."""
    w = words(lang)
    prompt = ai_prompt(title, employer, requirements)
    p = _norm_private(prompt)
    if any(f and _norm_private(f) and _norm_private(f) in p for f in forbidden or []):
        return {"ok": False, "code": "private_text", "message": w.get("ai_private", "")}
    try:
        raw = ask(prompt)
    except Exception as e:                                    # noqa: BLE001 - the note is kept as it was; the page shows one plain line
        errlog.warn("note.ai_sentence", e, "The program carried on with a default.")
        return {"ok": False, "code": "ai_failed", "message": w.get("ai_failed", "")}
    sentences = _letter.sentences(" ".join(str(raw or "").split()))
    one = next((s for s in sentences if not _contact_in(s)), "")
    one = _end(one)[:OWN_MAX] if one else ""
    if not one:
        return {"ok": False, "code": "ai_failed", "message": w.get("ai_failed", "")}
    return {"ok": True, "text": one}


# ------------------------------------------------------------------------------------------------ drafts on the person (tracker/contacts.json)
def _draft(person, job_key):
    return next((d for d in person.get("drafts") or [] if d.get("job_key") == job_key), None)


def save_draft(person, job_key, text, sources, today):
    """One draft per person and job; at most 5 per person (the oldest goes first)."""
    drafts = [d for d in person.get("drafts") or [] if d.get("job_key") != job_key]
    old = _draft(person, job_key) or {}
    drafts.append({"job_key": job_key, "text": str(text)[:MAX], "sources": list(sources or []), "copied_at": old.get("copied_at"), "sent_at": old.get("sent_at"), "saved_at": today})
    person["drafts"] = drafts[-DRAFTS_MAX:]
    return person["drafts"][-1]


def mark_copied(person, job_key, text, today):
    d = _draft(person, job_key) or save_draft(person, job_key, text, [], today)
    d["text"], d["copied_at"] = str(text)[:MAX], today
    return d


def mark_sent(person, job_key, today):
    """-> the earlier sent_at (None if none), for Undo."""
    d = _draft(person, job_key)
    if d is None:
        raise KeyError(job_key)
    before, d["sent_at"] = d.get("sent_at"), today
    return before


def unmark_sent(person, job_key, before=None):
    d = _draft(person, job_key)
    if d is not None:
        d["sent_at"] = before
