"""The 'prepare' card for one interview (S15): what the advert asks for, your story for each, questions to ask, a debrief.

BUILT. Pure functions over the application's interview dict; the page saves as you type through the same functions.
Requirements are given in (the page reads them from links.json, DATA-MODELS 2; they are not kept here): a list of
{"text": str, "must": bool}. Nothing here calls an AI or sends anything. Wording (headings, help) comes from the text
catalogue (P6.3); this returns data and one plain-text sheet with neutral labels."""
from . import interviews, model


def _iv(app, iv_id):
    return interviews._find(app, iv_id)


STORY_PARTS = ("happened", "did", "result")
STORY_MAX = 400


def set_story(app, iv_id, requirement, text, parts=None):
    """Your words for one requirement (the requirement's text is the key). Empty text removes the story. With `parts` ({happened, did, result}, each at most 400 characters:
    S15 E5's three boxes) the story is the three joined, and the three are kept as they were typed in story_parts; a part over 400 characters is refused (model.Refused text_long)."""
    iv = _iv(app, iv_id)
    if parts is not None:
        clean = {k: " ".join(str((parts or {}).get(k) or "").split()) for k in STORY_PARTS}
        if any(len(v) > STORY_MAX for v in clean.values()):
            raise model.Refused("text_long", "a story box holds 400 characters")
        text = " ".join(v for v in clean.values() if v)
        if text:
            iv.setdefault("story_parts", {})[requirement] = clean
        else:
            iv.setdefault("story_parts", {}).pop(requirement, None)
    else:
        iv.setdefault("story_parts", {}).pop(requirement, None)
    t = str(text or "").strip()
    if t:
        iv.setdefault("stories", {})[requirement] = t
    else:
        iv.setdefault("stories", {}).pop(requirement, None)


LIKELY_MAX = 8


def likely(iv, requirements):
    """Questions they may ask (S15 E6): one per requirement, must-haves first, from the fixed pattern 'Give me an example that shows this: {requirement}.' (the words are in the deck as
    `likely_pattern`); [{requirement, must, hidden}] with the ones the person hid last. No AI, nothing sent."""
    hidden = set(iv.get("likely_hidden") or [])
    rows = [{"requirement": r["text"], "must": bool(r.get("must")), "hidden": r["text"] in hidden} for r in requirements if r.get("text")]
    rows.sort(key=lambda r: (r["hidden"], not r["must"]))
    return rows[:LIKELY_MAX + len([r for r in rows if r["hidden"]])]


def hide_likely(app, iv_id, requirement, hide=True):
    """'Not useful' on a suggested question (and its Undo): the question is kept hidden for this interview, never deleted."""
    iv = _iv(app, iv_id)
    hidden = [h for h in iv.get("likely_hidden") or [] if h != requirement]
    if hide:
        hidden.append(requirement)
    iv["likely_hidden"] = hidden


def add_question(app, iv_id, question):
    """A question to ask them (the user's own); a repeat is ignored."""
    q = " ".join(str(question or "").split())
    iv = _iv(app, iv_id)
    if q and q not in iv.setdefault("ask", []):
        iv["ask"].append(q)


def remove_question(app, iv_id, question):
    iv = _iv(app, iv_id)
    iv["ask"] = [q for q in iv.get("ask") or [] if q != question]


def set_debrief(app, iv_id, text):
    _iv(app, iv_id)["debrief"] = str(text or "")


def carried_questions(apps, app, iv_id):
    """Questions you asked at earlier interviews (this application first, then others), not yet on this one: offered again."""
    iv = _iv(app, iv_id)
    have = set(iv.get("ask") or [])
    out = []
    ordered = [app] + [a for k, a in sorted((apps.get("applications") or {}).items()) if a is not app]
    for a in ordered:
        for other in a.get("interviews") or []:
            if other is iv:
                continue
            for q in other.get("ask") or []:
                if q not in have and q not in out:
                    out.append(q)
    return out


def card(app, iv_id, requirements=(), *, employer="", title="", contacts=None, apps=None, now=None):
    """Everything the page needs for one interview, as plain data."""
    iv = _iv(app, iv_id)
    reqs = [{"text": r["text"], "must": bool(r.get("must")), "story": (iv.get("stories") or {}).get(r["text"], ""),
             "parts": dict({k: "" for k in STORY_PARTS}, **((iv.get("story_parts") or {}).get(r["text"]) or {}))}
            for r in requirements if r.get("text")]
    reqs.sort(key=lambda r: not r["must"])            # must-haves first, the page order stays stable inside each group
    must = [r for r in reqs if r["must"]]
    people = [dict(contacts["contacts"][c], id=c) for c in iv.get("with") or [] if contacts and c in contacts.get("contacts", {})]
    when = model.parse_dt(iv.get("at"))
    return {"interview": iv["id"], "round": iv.get("round"), "at": iv.get("at"), "kind": iv.get("kind"),
            "status": iv.get("status"), "employer": employer, "title": title, "people": people,
            "requirements": reqs, "no_requirements": not reqs,
            "ready": {"have": sum(1 for r in must if r["story"]), "total": len(must),
                      "first_missing": next((r["text"] for r in must if not r["story"]), None)},
            "likely": likely(iv, requirements), "ask": list(iv.get("ask") or []), "ask_again": carried_questions(apps, app, iv_id) if apps else [],
            "after": bool(now and when and now > when), "debrief": iv.get("debrief", ""),
            "cancelled": iv.get("status") == "cancelled"}


def as_text(c):
    """The prepare sheet as plain text for Copy and Print: the interview line, requirements with stories, questions.
    No other data (no notes, no history, no e-mail addresses)."""
    who = ", ".join(p["name"] for p in c["people"])
    lines = [f"Interview round {c['round'] or 1}: {c['title']} at {c['employer']}".strip(),
             f"{c['at'] or ''} - {str(c['kind'] or '').replace('_', ' ')}" + (f" - with {who}" if who else ""), ""]
    for r in c["requirements"]:
        lines.append(f"{'Must have' if r['must'] else 'Nice to have'}: {r['text']}")
        lines.append(f"  Story: {r['story'] or '(none yet)'}")
    if c["ask"]:
        lines += ["", "Questions to ask them:"] + [f"- {q}" for q in c["ask"]]
    return "\n".join(lines) + "\n"


# ---- questions you were asked (S68 E7): interviews[].asked[] {text, theme}, written from the debrief; only your own words ----
def add_asked(app, iv_id, text, theme=""):
    q = " ".join(str(text or "").split())
    if not q:
        raise ValueError("a question needs some words")
    iv = _iv(app, iv_id)
    if not any(a.get("text") == q for a in iv.setdefault("asked", [])):
        iv["asked"].append({"text": q, "theme": str(theme or "")})


def set_asked_theme(app, iv_id, text, theme):
    for a in _iv(app, iv_id).get("asked") or []:
        if a.get("text") == text:
            a["theme"] = str(theme or "")
            return
    raise KeyError(text)


def asked_questions(apps, theme=None):
    """Every question asked in a debrief, newest interview first: [{text, theme, job_key, interview_id, at}]; `theme` filters."""
    rows = []
    for key, app in sorted((apps.get("applications") or {}).items()):
        for iv in app.get("interviews") or []:
            for q in iv.get("asked") or []:
                if theme is None or q.get("theme") == theme:
                    rows.append({"text": q["text"], "theme": q.get("theme", ""), "job_key": key, "interview_id": iv["id"], "at": iv.get("at")})
    return sorted(rows, key=lambda r: r["at"] or "", reverse=True)


def ask_rows(apps):
    """Your own questions to ask them, with their interview: [{text, job_key, interview_id, at}]."""
    return [{"text": q, "job_key": k, "interview_id": iv["id"], "at": iv.get("at")}
            for k, a in sorted((apps.get("applications") or {}).items()) for iv in a.get("interviews") or [] for q in iv.get("ask") or []]


def use_at_next(apps, text, now):
    """Add a question to the next booked interview's `ask` once. -> {job_key, interview_id} or None when no interview is booked."""
    nxt = interviews.coming_up(apps, now)
    if not nxt:
        return None
    a, iv = nxt[0]
    add_question(a, iv["id"], text)
    return {"job_key": a["job_key"], "interview_id": iv["id"]}


def theme_name(tid, lang):
    """The theme's name in the profile's language (R104-1); None when the catalogue has none (the pack's English label is then used)."""
    from jf import i18n
    return {
        "work_tasks": lambda: i18n.t("theme.work_tasks", lang),
        "people": lambda: i18n.t("theme.people", lang),
        "results": lambda: i18n.t("theme.results", lang),
        "clients": lambda: i18n.t("theme.clients", lang),
        "outside_work": lambda: i18n.t("theme.outside_work", lang),
        "volunteering": lambda: i18n.t("theme.volunteering", lang),
        "languages": lambda: i18n.t("theme.languages", lang),
        "education": lambda: i18n.t("theme.education", lang),
        "negotiating": lambda: i18n.t("theme.negotiating", lang),
        "rules_risk": lambda: i18n.t("theme.rules_risk", lang),
        "analysis": lambda: i18n.t("theme.analysis", lang),
        "career_reason": lambda: i18n.t("theme.career_reason", lang),
        "projects": lambda: i18n.t("theme.projects", lang),
    }.get(tid, lambda: None)()
