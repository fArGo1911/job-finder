"""'What I'm looking for' (stage C1, 18 Nov 2026): the guided answers that say what the search is for, in plain words.

Six fields (roles, seniority, places, industries, deal-breakers, pay) and a direction (stay / sideways / change). The CV draft is made by
the LOCAL AI only and checked by code: a role, level or industry the CV does not literally contain is dropped and named. This module has no
connection to any outside service; the caller passes the local AI in. preview() is pure: it reads nothing and writes nothing."""
import json
import re
from jf import intent
from jf.core import errlog

FIELDS = [
    {"key": "roles", "label": "Roles you want", "help": "Job titles you would take.", "example": "the job titles in adverts you would apply for"},
    {"key": "seniority", "label": "Level", "help": "How senior the job should be.", "example": "director or above"},
    {"key": "places", "label": "Places", "help": "Where you would work. Add the cities in Places.", "example": "Example City, Example Town, remote"},
    {"key": "industries", "label": "Industries", "help": "Fields you know, or want to move into.", "example": "the fields of the employers you like"},
    {"key": "deal_breakers", "label": "Deal-breakers", "help": "Words that make a job a no.", "example": "commission only, unpaid trial, junior"},
    {"key": "salary", "label": "Pay", "help": "The least you would accept, if you want one.", "example": "90,000 a year"},
]
DIRECTIONS = [("stay", "Stay in my field"), ("sideways", "Move sideways"), ("change", "Change direction"), ("starting", "Just starting out")]
LISTS = ("roles", "places", "industries", "deal_breakers")

MAX_CV = 6000


def _words(text):
    return re.findall(r"[^\W_]+(?:[-'&][^\W_]+)*", (text or "").lower())


def _in_cv(term, cv_low):
    t = " ".join(_words(term))
    return bool(t) and re.search(r"(?<![^\W_])" + re.escape(t).replace(r"\ ", r"[\s-]+") + r"(?![^\W_])", cv_low) is not None


def _json_of(text):
    s = str(text or "")
    a, b = s.find("{"), s.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        d = json.loads(s[a:b + 1])
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def _list(v):
    if isinstance(v, str):
        v = [x for x in re.split(r"[,;\n]", v)]
    return [str(x).strip() for x in v if str(x).strip()] if isinstance(v, list) else []


_YEAR = re.compile(r"\b(?:19|20)\d\d\b")
LEAD_LINES = 2                # lines kept above the first dated line (a section heading, the job title above its dates)
LEAD_MAX = 120                # ... when they are short (a heading or a title, not a paragraph)


def cv_part(cv_text, limit=MAX_CV):
    """FABLE-CV F4: the part of a CV the local AI reads, and how much that is. A CV within `limit` is read whole. A longer one is read from its work
    history: the first line with a year (job entries carry dates, in any language), less LEAD_LINES above it, so a long introduction does not push the jobs
    out. -> (text, {"read": characters read, "total": characters in the CV, "partial": True when part was not read})."""
    cv = str(cv_text or "")
    if len(cv) <= limit:
        return cv, {"read": len(cv), "total": len(cv), "partial": False}
    lines = cv.splitlines(True)
    from jf import cv_facts                  # Opus review: start at the first dated job title, not at any year (an introduction can name one)
    first = min((i for i, ln in enumerate(lines) for d in cv_facts.dated_titles(cv)[:20] if ln.strip() == d["line"]), default=None)
    start = first if first is not None else next((i for i, ln in enumerate(lines) if _YEAR.search(ln)), 0)
    for _ in range(LEAD_LINES):              # a heading or title line above the dates comes along; a long paragraph does not
        if start > 0 and len(lines[start - 1]) <= LEAD_MAX:
            start -= 1
    part = "".join(lines[start:])[:limit]
    return part, {"read": len(part), "total": len(cv), "partial": True}


def _related_role(title, line, cv_low):
    """FABLE-CV F4: a role the AI proposes that is not in the CV word for word is still offered, as 'suggested', when the CV line it quotes is in the
    CV and names a title of the same occupation, or of a neighbouring one in the occupation data (jf/role_ideas). -> 'same' | 'near' | ''."""
    words = " ".join(_words(line))
    cv_lines = {" ".join(_words(ln)) for ln in cv_low.splitlines()}
    if not words or len(words) < 3 or words not in cv_lines:     # the quote is a WHOLE line of the CV (punctuation and spacing aside), not a fragment
        return ""
    from jf import occupations, role_ideas, rolephrase
    mine = occupations.resolve(title, 1)
    if not mine:
        return ""
    theirs = occupations.resolve(rolephrase.title_part(line) or line, 1)     # the line's best occupation only: a weaker option may be a manager's
    if not theirs:
        return ""
    # Opus review: never a step up the AI makes on its own: the proposed occupation is held to the level of the occupation the line names
    own_level = max(role_ideas.skill_level(o["isco"]) for o in theirs)
    own_manager = any(str(o["isco"]).startswith("1") for o in theirs)
    m = mine[0]
    if role_ideas.skill_level(m["isco"]) > own_level + 1 or (str(m["isco"]).startswith("1") and not own_manager):
        return ""
    if m["esco_code"] in {o["esco_code"] for o in theirs}:
        return "same"
    return "near" if any(m["esco_code"] in role_ideas.near_codes(o["esco_code"]) for o in theirs) else ""


def draft_from_cv(cv_text, ask):
    """-> {'ok': True, 'answers': {...}, 'suggested': [{'role', 'line', 'how'}], 'dropped': [terms the CV does not contain], 'read': {...}} or
    {'ok': False, 'reason', 'fallback': 'own', 'read': {...}}.
    `ask` = the local AI: prompt -> text. Level and industries are CLAIMS about the person: only what the CV literally says survives. A role is a WISH:
    one the CV holds word for word is an answer; one it does not hold is kept as 'suggested' when the AI quotes the CV line it came from and that line
    names the same or a neighbouring occupation (FABLE-CV F4), so the spelled-out form of a title the CV abbreviates is not lost. Deal-breakers are the
    person's own wishes, not claims about the CV, so they are kept. 'read' says how much of a long CV the AI read (cv_part)."""
    cv, read = cv_part(cv_text)
    prompt = ("CV TEXT\n" + cv + "\n\nFrom this CV only, suggest what this person is probably looking for. Level and industries: use only words that "
              "appear in the CV. Roles: job titles this person could search for, each with the CV line it rests on, copied exactly. "
              'Answer ONLY with JSON: {"roles": [{"title": "job title", "line": "the CV line"}], "seniority": "level word", "industries": [fields], '
              '"deal_breakers": [words]}')
    fail = lambda why: {"ok": False, "fallback": "own", "reason": why, "read": read}
    try:
        raw = ask(prompt)
    except Exception as e:                     # noqa: BLE001 - any failure of the local AI: say so plainly, never crash the page
        errlog.warn("drafting what you are looking for from the CV with the local AI", e, "The page asks the user to type the roles instead.")
        return fail("The local AI (Ollama) is not running or not set up, so Job Finder could not suggest roles from your CV. Type the roles you want in the boxes instead.")
    d = _json_of(raw)
    if not d:
        return fail("The local AI gave an answer Job Finder could not read. Type the roles you want in the boxes instead.")
    low = cv.lower()
    dropped, suggested, answers = [], [], {k: ([] if k in LISTS else "") for k in ("roles", "seniority", "places", "industries", "deal_breakers", "salary")}
    for t in _list(d.get("industries")):
        (answers["industries"] if _in_cv(t, low) else dropped).append(t)
    raw_roles = d.get("roles") if isinstance(d.get("roles"), list) else _list(d.get("roles"))
    for r in raw_roles:
        title, line = (str(r.get("title") or "").strip(), str(r.get("line") or "").strip()) if isinstance(r, dict) else (str(r).strip(), "")
        if not title:
            continue
        if _in_cv(title, low):
            answers["roles"].append(title)
            continue
        how = _related_role(title, line, low)
        if how and title.casefold() not in {x["role"].casefold() for x in suggested}:
            suggested.append({"role": title, "line": line, "how": how})
        else:
            dropped.append(title)
    s = str(d.get("seniority") or "").strip()
    if s:
        (answers.__setitem__("seniority", s) if _in_cv(s, low) else dropped.append(s))
    answers["deal_breakers"] = _list(d.get("deal_breakers"))[:12]
    if not (answers["roles"] or answers["industries"] or answers["seniority"] or suggested):
        return fail("Nothing the local AI suggested is in your CV. Type the roles you want in the boxes instead.")
    items = [{"text": x["role"], "kind": "title", "source": "ai", "from": "local_ai", "evidence": x["line"], "state": "offered"} for x in suggested]
    return {"ok": True, "answers": answers, "suggested": suggested, "items": items, "dropped": dropped, "read": read}     # items: the shared shape (ON06)


def _has(term, text):
    return re.search(r"(?<![^\W_])" + re.escape(" ".join(_words(term))).replace(r"\ ", r"[\s-]+") + r"(?![^\W_])", text.lower()) is not None if _words(term) else False


def preview(answers, jobs):
    """Which of `jobs` (dicts with title, text and city or location) would match these answers. Pure: nothing is read or written.
    A job matches when a wanted role is in its title, it is in one of the places (when places are given) and no deal-breaker word is in its
    title or text. -> {'checked', 'would_match', 'match': [titles], 'left_out': [{'title', 'why'}]}"""
    a = answers or {}
    roles, places, breakers = _list(a.get("roles")), _list(a.get("places")), _list(a.get("deal_breakers"))
    match, left = [], []
    from ..levels import advert_level, user_rung
    from .. import titles
    rung = user_rung(a.get("level"))
    for j in jobs or []:
        title, text = str(j.get("title") or ""), f"{j.get('title') or ''} . {j.get('text') or j.get('description') or ''}"
        where = f"{j.get('city') or ''} {j.get('location') or ''}"
        if not any(_has(r, title) for r in roles):
            left.append({"title": title, "why": "its title is none of the roles you want"})
            continue
        hit = next((b for b in breakers if _has(b, text)), None)
        if hit:
            left.append({"title": title, "why": f"it says '{hit}', one of your deal-breakers"})
            continue
        if places and not any(p.lower() in where.lower() for p in places):
            left.append({"title": title, "why": "it is not in one of your places"})
            continue
        if rung is not None:
            try:
                r = advert_level(titles.read_title(title, []), str(j.get("text") or j.get("description") or "")).rank
            except Exception as e:                              # one odd job must not blank the preview
                errlog.warn("looking_for.preview", e, "The program carried on with a default.")
                r = None
            if r is not None and r < rung:                 # the same test as the "hides n" on the level step: a job that states no level is never left out
                left.append({"title": title, "why": "it asks for a lower level than the one you chose"})
                continue
        match.append(title)
    return {"checked": len(jobs or []), "would_match": len(match), "match": match, "left_out": left}


def hidden_by_leave_out(jobs, words, employers):
    """How many of `jobs` (dicts with title, text or description, employer) the Leave out lists hide: a left-out word in the title or text, or a left-out employer. Each job counts once."""
    from ..core import employer_key
    words, bad = _list(words), {employer_key(e) for e in (employers or []) if employer_key(e)}
    n = 0
    for j in jobs or []:
        text = f"{j.get('title') or ''} . {j.get('text') or j.get('description') or ''}"
        if (bad and employer_key(str(j.get("employer") or "")) in bad) or any(_has(w, text) for w in words):
            n += 1
    return n


def clean_answers(a):
    """What a page sends, made safe to store: known keys only, short lists of short strings."""
    a = a if isinstance(a, dict) else {}
    out = {k: [x[:120] for x in _list(a.get(k))][:400] for k in LISTS}      # as many as the title lists allow: a Save never cuts your titles
    out["seniority"] = str(a.get("seniority") or "").strip()[:60]
    out["salary"] = str(a.get("salary") or "").strip()[:40]
    out["direction"] = a.get("direction") if a.get("direction") in dict(DIRECTIONS) else ""      # nothing is chosen for a person who has not chosen (S4 E2)
    if "move" in a and (a["move"] in intent.MOVES or a["move"] is None):
        out["move"] = a["move"]          # INTENT-01: the move this search is for; null clears it; not sent = the stored move stays (a save merges)
    return out
