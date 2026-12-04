"""'Check before sending' (P5.5; PLAN-CAREER-CHANGE F6, S12 E20, T row 'Check-before-sending list'): for the lines a tailored CV adds, say where each one came from and which parts an employer
could check (a number, a year, the employer, the job title or degree, the dates), so the person can look at them before the CV goes out. BUILT: Job Finder's own rule, no list to borrow.
Rules, each with a test that goes red without it:
- Every line that comes from the bank is listed, labelled 'From you, not from your CV'; none is left out (the T row says 100%).
- A line with no source (not a confirmed entry, not in the CV, not a fixed label) is listed FIRST, marked, and makes `blocked` true: the builder must not write it (S12.2, rule 17.7).
  An entry that is not confirmed yet is such a line too, and says so.
- Facts come from the line's own words (numbers, years) and from the job or study the entry belongs to (employer, title or degree, dates); a line from the CV gets the facts of its words.
- 'Something similar' entries are marked so the screen never presents them as done.
No AI, no network, nothing written. The plan lines of jf.evidence.angles.build_plan() can be passed as they are."""
import re
import unicodedata

from .. import bank as _bank
from .rules import STRENGTH_WORDS, checkable_of

FIXED_LABELS = ("Relevant to this role:", "Relevant f\u00f6r den h\u00e4r rollen:")       # words Job Finder itself adds (S12 E20 'Fixed label'); the screen's list, extended there
TYPED_LABEL = "Typed by you in the Tailor"


def _norm(t):
    """Lower-case words of letters and digits in any script (accents kept), so a line with no Latin letters is not an empty string (review item 32)."""
    s = unicodedata.normalize("NFKC", str(t or "")).lower()
    return " ".join(w for w in re.split(r"[^\w']+|_", s) if w)


def _in_cv(n, cv_text):
    """The line is in the CV as a whole entry (a line, or a part between commas, semicolons, bars or bullets) or, from 3 words up, as a whole phrase.
    Never as a piece of a longer word (review item 31): 'Java' is not in 'JavaScript'."""
    if not n:
        return False
    segments = {_norm(s) for s in re.split(r"[\n\r,;:|\u2022\u00b7]+", str(cv_text or ""))}
    if n in segments:
        return True
    return len(n.split()) >= 3 and f" {n} " in f" {_norm(cv_text)} "


def _period(item):
    a, b = item.get("startDate", ""), item.get("endDate", "")
    return f"{a}-{b}" if a and b else (f"{a}-now" if a else "")


def _item_facts(owner):
    """The checkable facts of the job, study or project an entry belongs to."""
    if not owner:
        return []
    name = owner.get("name") or owner.get("institution") or ""
    out = []
    if name:
        out.append({"kind": "employer", "span": name, "where": ""})
    title = owner.get("position") or owner.get("studyType") or ""
    if title:
        out.append({"kind": "degree" if owner.get("studyType") else "title", "span": title, "where": name})
    per = _period(owner)
    if per:
        out.append({"kind": "date", "span": per, "where": name})
    return out


def _typed_line(text, typed, fixed):
    """'Relevant to this role: a; b; c.' where every part is one of the wordings the person typed in the Tailor (recorded beside the file by the Tailor)."""
    mine = {_norm(w) for w in typed if str(w).strip()}
    if not mine:
        return False
    for lead in fixed:
        if str(text).startswith(lead):
            parts = [p for p in str(text)[len(lead):].split(";") if p.strip(" .;")]
            return bool(parts) and all(_norm(p) in mine for p in parts)
    return False


def check_before_sending(lines, bank, cv_text="", fixed=FIXED_LABELS, typed=()):
    """`lines` = the lines the build would ADD: strings, or dicts with `text` (and `statement` when the plan knows it, as angles.build_plan gives).
    -> {"rows": [...], "blocked": bool, "blocked_lines": [text], "from_you": n, "facts": n}.
    A row: {text, source: you|cv|fixed|none, label, statement, strength, strength_word, claims_done, unconfirmed, facts: [{kind, span, where}]}."""
    usable = {s["id"]: s for s in _bank.confirmed(bank)}
    by_text = {_norm(s["text"]): s for s in usable.values()}
    waiting = {_norm(s["text"]): s for s, _ in _bank.statements(bank) if not _bank.usable(s)}
    lead_in = tuple(fixed)
    fixed = {_norm(x) for x in fixed}
    rows = []
    for ln in lines or []:
        text = ln if isinstance(ln, str) else str(ln.get("text") or "")
        if not text.strip():
            continue
        sid = None if isinstance(ln, str) else ln.get("statement")
        n = _norm(text)
        if n not in by_text and not _in_cv(n, cv_text) and re.match(r"I\s", text.strip()) and (_norm(text.strip()[2:]) in by_text or _in_cv(_norm(text.strip()[2:]), cv_text)):
            n = _norm(text.strip()[2:])               # 'I led a team' is the source line 'Led a team' (B4, audit 18): the letter writes a line in the first person
        st = usable.get(sid) if sid and _norm((usable.get(sid) or {}).get("text")) == n else by_text.get(n)
        row = {"text": text, "source": "none", "label": "Not in your CV or your saved answers", "statement": None, "strength": None, "strength_word": "", "claims_done": True,
               "unconfirmed": False, "facts": []}
        if st is not None:
            owner = _bank.find(bank, st["id"])[1]
            row.update(source="you", label="From you, not from your CV", statement=st["id"], strength=st.get("strength"),
                       strength_word=STRENGTH_WORDS.get(st.get("strength"), ""), claims_done=st.get("strength") != "similar",
                       facts=[dict(f, where=f.get("where", "")) for f in checkable_of(text)] + _item_facts(owner))
        elif _in_cv(n, cv_text):
            row.update(source="cv", label="From your CV", facts=[dict(f, where="") for f in checkable_of(text)])
        elif n in fixed:
            row.update(source="fixed", label="Fixed label")
        elif _typed_line(text, typed, lead_in):
            row.update(source="typed", label=TYPED_LABEL, facts=[dict(f, where="") for f in checkable_of(text)])
        elif n in waiting:
            row["unconfirmed"] = True
            row["label"] = "Not confirmed yet: confirm it in Your experience first"
        rows.append(row)
    order = {"none": 0, "you": 1, "typed": 1, "cv": 2, "fixed": 3}
    rows.sort(key=lambda r: order[r["source"]])                       # stable: advert order inside each group
    bad = [r["text"] for r in rows if r["source"] == "none"]
    return {"rows": rows, "blocked": bool(bad), "blocked_lines": bad, "from_you": sum(1 for r in rows if r["source"] == "you"),
            "facts": sum(len(r["facts"]) for r in rows)}
