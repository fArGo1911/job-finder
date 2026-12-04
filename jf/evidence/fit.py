"""The Evidence view of a job, backend half (P5.2; S10 E15/E15a, S17 E12, DATA-MODELS 'Stretch fit is COMPUTED, not stored'; J6.5).
For each requirement of an advert: is it covered by a line of the CV, by something the person confirmed in their bank, or not yet? Then "Meets 7 of 9",
"lacks 2", "unclear 0" and whether the job is a Stretch fit. BUILT: the rules are Job Finder's own; the CV test copies the 60%-of-content-words rule jf/tailor.coverage
already uses (that file is a higher layer, so the rule is repeated here, once, with this note).
Rules kept here, each with a test that goes red without it:
- Only CONFIRMED entries count (bank.confirmed(bank)). An unconfirmed one is reported as `unconfirmed` on its row ("Not confirmed yet · Confirm") and never counted.
- The bank only ever ADDS evidence: with an empty or missing bank the result is exactly the CV-only result, and with a bank no row gets worse.
- "Something similar" is a partial match, never a full one; a match on theme alone is partial too.
- Nothing is written here except by add_it()/use_existing(), which are the person's own act (Add it / Use the existing one).
Wording ("From your CV", "None yet", "Stretch fit: 7 of 9") belongs to the screen (en-GB.json); this module returns data and numbers."""
import json
import re
from pathlib import Path

from . import themes as _themes
from .. import bank as _bank
from .rules import BankError, add_checked, get as _get, unconfirmed as _unconfirmed

CV_SHARE = 0.6            # an item counts as said by the CV when this share of its content words are in it (same rule as tailor.coverage)
WORD_SHARE = 0.5          # ... and when this share of a requirement's words are in a bank entry
STRETCH_SHARE = 0.5       # GUESS (T P5 row 'Stretch fit works'): a job reads as Stretch fit when the bank lifted it and at least this share is covered
LINE_WORDS = 12           # S10 E15: the matching line is cut to 12 words with an ellipsis (29.5)
STRENGTH_RANK = {"did": 0, "led": 1, "part": 2, "similar": 3}
_STOP = frozenset("a an and are as at be been by do for from has have in into is it its of on or our the their they this to was we were will with you your "
                  "ability able good strong excellent experience experienced skills skill work working including etc other such than well plus must should can who which".split())


def content(text):
    """The meaningful words of a line: lower case, no stop words, a crude stem so 'trained', 'training' and 'train' meet. A set."""
    out = set()
    for w in re.findall(r"[a-z0-9]+", str(text or "").lower()):
        if len(w) < 3 or w in _STOP:
            continue
        for suf in ("ing", "ed", "es", "s"):
            if w.endswith(suf) and not w.endswith("ss") and len(w) - len(suf) >= 3:
                w = w[:-len(suf)]
                break
        if len(w) > 3 and w.endswith("e"):
            w = w[:-1]
        out.add(w)
    return out


def cut(text, words=LINE_WORDS):
    parts = str(text or "").split()
    return " ".join(parts[:words]) + ("…" if len(parts) > words else "")


def requirement(text, must=True, themes=None):
    return {"text": str(text), "must": bool(must), "theme": (_themes.match(text, themes, limit=1) or [""])[0]}


def requirements_from_essence(items, themes=None):
    """Turn the advert's essence items (tailor: {ask, must, ...}) into requirements. Reads only the plain fields; calls no AI."""
    return [requirement(i.get("ask") or "", i.get("must"), themes) for i in (items or []) if str(i.get("ask") or "").strip()]


_MARKER = re.compile(r"^\s*(?:[-*\u2022\u00b7\u25aa\u2023\u2013\u2014]|\d{1,2}[.)])\s+")


def plain_line(line):
    """R131-3: a CV line without its list marker (-, *, a bullet, a dash, 1. or 1)): a bullet's dash is never part of a sentence the letter or a source label quotes.
    A year, '-5 %' or '3D' at the start of a line is not a marker (a marker is followed by a space)."""
    return _MARKER.sub("", line or "", count=1).strip()


def _denies(line, req_words):
    """A-02 / PA-12: True when the line negates a word of the requirement it shares ('I do not hold a driving licence', 'Jag har inget körkort'),
    read with the hard-limit path's own negation words (jf/negation.py, shared with jf/limits.py; every language it knows): such a line is no evidence for it."""
    from jf import negation
    low = (line or "").lower()
    for w in req_words:
        for m in re.finditer(re.escape(w), low):
            if negation.negated(low, m.start(), m.end()):
                return True
    return False


def _cv_line(req_words, cv_text):
    """The CV sentence that says most of the requirement, or ''. Only returns one when CV_SHARE of the words are in the WHOLE CV."""
    if not req_words or not cv_text:
        return ""
    if len(req_words & content(cv_text)) / len(req_words) < CV_SHARE:
        return ""
    best, score = "", 0                  # a line must share a word of the requirement (A-02: once a denial is skipped, a line sharing none is no evidence)
    for line in re.split(r"[\r\n]+|(?<=[.!?;])\s+", cv_text):
        n = len(req_words & content(line))
        if n and _denies(line, req_words):
            continue                     # A-02: "I do not hold a driving licence" says the opposite of the requirement
        if n > score:
            best, score = plain_line(line), n
    return best


def _bank_match(req, rwords, usable, user_ids):
    """(statement, verdict, how) best usable entry for this requirement or None. how: user | words | theme."""
    best = None
    for s in usable:
        sw = content(s["text"])
        share = len(rwords & sw) / len(rwords) if rwords else 0
        if s["id"] not in user_ids and _denies(s["text"], rwords & sw):
            continue                       # A-02 on the bank path (Opus review 2 of MATCH-TRUST2, item 5): "I have no driving licence" backs no licence
        if s["id"] in user_ids:
            how = "user"
        elif rwords and share >= WORD_SHARE and (len(rwords & sw) >= 2 or len(rwords) == 1):
            how = "words"
        elif req.get("theme") and req["theme"] in (s.get("themes") or []):
            how = "theme"
        else:
            continue
        verdict = "partly" if (s.get("strength") == "similar" or how == "theme") else "covered"
        key = ({"user": 0, "words": 1, "theme": 2}[how], 0 if verdict == "covered" else 1, STRENGTH_RANK.get(s.get("strength"), 4), -share)
        if best is None or key < best[0]:
            best = (key, s, verdict, how)
    return best and best[1:]


def evidence_for(job_key, reqs, bank=None, links=None, cv_text="", *, language_line=None):
    """The Evidence view of one job. `reqs` = [{id?, text, must, theme}] (ids from links.set_requirements; a requirement with no id gets rq_<n>).
    -> {"rows": [...], "covered", "total", "lacks", "unclear", "bank_only", "cv_only_covered", "stretch_fit"}.
    A row: {id, text, must, theme, source: cv|you|none, verdict, line, line_full, strength, statement, unconfirmed, by, unclear}."""
    # the reason-for-changing-career line is the person's intent, not something they did: it is never evidence (P5.4)
    usable = [s for s in _bank.confirmed(bank) if "career_reason" not in (s.get("themes") or [])] if bank else []
    unconfirmed = [s for s in _unconfirmed(bank) if "career_reason" not in (s.get("themes") or [])] if bank else []
    matches = links.matches(job_key) if links else {}
    rows, seen_text = [], set()
    for n, r in enumerate(reqs, 1):
        rid = r.get("id") or f"rq_{n}"
        said = " ".join(str(r.get("text") or "").lower().split())
        if said in seen_text:
            continue                                             # the same requirement twice is one row, counted once (S74.37)
        seen_text.add(said)
        m = matches.get(rid, {})
        verdict_user = m.get("verdict") if m.get("by") == "user" else None
        if verdict_user == "not_relevant":
            continue                                             # the person said it does not apply: not counted either way
        rw = content(r["text"])
        row = {"id": rid, "text": r["text"], "must": bool(r.get("must")), "theme": r.get("theme") or "", "source": "none", "verdict": "gap",
               "line": "", "line_full": "", "strength": None, "statement": None, "unconfirmed": None, "by": "", "unclear": False,
               "their_words": str(r.get("their_words") or "")}
        if not rw:
            row["unclear"], row["verdict"] = True, "unclear"
            rows.append(row)
            continue
        spoken = language_line(r["text"], cv_text) if language_line else None
        cvl = "" if verdict_user == "gap" else (_cv_line(rw, cv_text) if spoken is None else plain_line(spoken))
        user_ids = set(m.get("statements", [])) if m.get("by") == "user" and verdict_user != "gap" else set()
        candidates = usable if spoken is None else [s for s in usable if s["id"] in user_ids or language_line(r["text"], s["text"])]
        hit = None if verdict_user == "gap" else _bank_match(r, rw, candidates, user_ids)
        if cvl:
            row.update(source="cv", verdict="covered", line_full=cvl, line=cut(cvl), by="cv")
        elif hit:
            s, verdict, how = hit
            row.update(source="you", verdict=verdict, line_full=s["text"], line=cut(s["text"]), strength=s.get("strength"), statement=s["id"],
                       by="user" if how == "user" else "auto")
        else:
            waiting = [s for s in unconfirmed if (s["id"] in set(m.get("statements", []))) or
                       (len(rw & content(s["text"])) / len(rw) >= WORD_SHARE and len(rw & content(s["text"])) >= min(2, len(rw))
                        and not _denies(s["text"], rw & content(s["text"])))]       # A-02 on the waiting path too (Opus review 2, item 5)
            if waiting:
                row["unconfirmed"] = waiting[0]["id"]
        rows.append(row)
    covered = sum(1 for x in rows if x["source"] in ("cv", "you"))
    bank_only = sum(1 for x in rows if x["source"] == "you")
    total = len(rows)
    lacks = sum(1 for x in rows if x["source"] == "none" and not x["unclear"])
    unclear = sum(1 for x in rows if x["unclear"])
    return {"job": job_key, "rows": rows, "covered": covered, "total": total, "lacks": lacks, "unclear": unclear, "bank_only": bank_only,
            "cv_only_covered": covered - bank_only,
            "stretch_fit": bool(bank_only) and total > 0 and covered / total >= STRETCH_SHARE}


def ordered(rows):
    """Rows as the page draws them: must-haves first, each group in advert order."""
    return [r for r in rows if r["must"]] + [r for r in rows if not r["must"]]


def add_it(bank, links, job_key, rid, text, strength, where=None, save=None):
    """E15a 'Add it': the person's own words, confirmed in one act, linked to this requirement. Raises BankError for empty text ('empty'), no strength
    ('needs_strength'), a duplicate ('duplicate': offer use_existing) and so on. -> the new statement."""
    req = next((r for r in links.requirements(job_key) if r["id"] == rid), None)
    if req is None:
        raise BankError("requirement", "That requirement is not on this job.")
    if strength not in ("did", "led", "part", "similar"):
        raise BankError("needs_strength", "Pick how much of it was yours.")
    themes = [req["theme"]] if req.get("theme") else []
    st = add_checked(bank, text, strength, work_id=where, themes=themes)
    _bank.confirm(bank, st["id"])
    if save:
        save()
    links.set_match(job_key, rid, [st["id"]], "covered" if strength != "similar" else "partly", "user")
    return _get(bank, st["id"])


def use_existing(bank, links, job_key, rid, statement_id):
    """'Use the existing one' after a duplicate: link a CONFIRMED entry to the requirement. An unconfirmed one is refused."""
    s = _get(bank, statement_id)
    if not s:
        raise BankError("missing", "That entry is not here any more.")
    if not _bank.usable(s):
        raise BankError("not_confirmed", "Confirm this entry first: only confirmed entries count.")
    links.set_match(job_key, rid, [statement_id], "partly" if s.get("strength") == "similar" else "covered", "user")
    return s


def summary(evidences, themes=None):
    """S17 E12: 'Your entries cover {n} requirements in {m} saved jobs' and the top 3 kinds of requirement nothing covers yet.
    `evidences` = a list of evidence_for() results, one per saved job. -> {covered_by_bank, jobs, gaps: [{theme, label, count}]}."""
    th = _themes.load() if themes is None else themes
    names = {t["id"]: t["label"] for t in th}
    covered = sum(e["bank_only"] for e in evidences)
    jobs = sum(1 for e in evidences if e["bank_only"])
    gaps = {}
    for e in evidences:
        for r in e["rows"]:
            if r["source"] == "none" and not r["unclear"] and r["theme"]:
                gaps[r["theme"]] = gaps.get(r["theme"], 0) + 1
    top = sorted(gaps.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
    return {"covered_by_bank": covered, "jobs": jobs, "gaps": [{"theme": t, "label": names.get(t, t), "count": n} for t, n in top]}


# ------------------------------------------------------------------------------------------------ the breakdown (BM.7, S74)
GROUP_ROWS = 12           # S74 E6: more than 12 rows in the panel -> "{n} more: Show details"; every row is still counted
_KIND_PACK = Path(__file__).resolve().parent.parent.parent / "packs" / "lexicons"


def kinds_pack(lang="en", folder=None):
    """packs/lexicons/<lang>/requirement_kinds.json -> {"patterns": [regex, ...]}; a missing or damaged file gives {} (every line then reads as 'other')."""
    try:
        d = json.loads((Path(folder or _KIND_PACK) / lang / "requirement_kinds.json").read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def kind_of(text, theme="", themes=None, kinds=None):
    """'hard' (a skill or qualification) or 'other'. Computed, never stored. hard when the requirement's theme has kind 'hard' in packs/themes, or its text matches one of
    the language pack's patterns; anything else, and a line nothing can place, is 'other' (never hard by default, S74.3)."""
    th = _themes.load() if themes is None else themes
    if theme and any(t.get("id") == theme and t.get("kind") == "hard" for t in th if isinstance(t, dict)):
        return "hard"
    for pat in (kinds or {}).get("patterns", []) if isinstance(kinds, dict) else []:
        try:
            if re.search(pat, str(text or ""), re.I):
                return "hard"
        except re.error:
            continue
    return "other"


def breakdown(ev, themes=None, kinds=None, learned=None, points=None):
    """S74: the panel's data from one evidence_for() result. Pure, no I/O. -> {face{meets,lacks,unclear,total,tip}, strip{cv,you,none,unclear,similar},
    groups[{kind,meets,total,rows[]}], more, not_counted, beside{points,learned}}. `learned` is the learned line (or None); it is carried beside the counts, never into them."""
    th = _themes.load() if themes is None else themes
    rows = []
    for n, r in enumerate(ev["rows"]):
        shown = (r.get("their_words") or "").strip()
        source = "unclear" if r["unclear"] else r["source"]
        rows.append({"id": r["id"], "text": r["text"], "shown": shown or r["text"], "short_form": not shown, "must": r["must"], "kind": kind_of(r["text"], r["theme"], th, kinds),
                     "source": source, "similar": source == "you" and r["verdict"] == "partly", "line": r["line"], "line_full": r["line_full"], "strength": r["strength"],
                     "unconfirmed": r["unconfirmed"], "can_add": source == "none", "_n": n})
    groups = []
    for kind in ("hard", "other"):
        mine = sorted((x for x in rows if x["kind"] == kind), key=lambda x: (not x["must"], x["_n"]))
        if mine:
            groups.append({"kind": kind, "meets": sum(1 for x in mine if x["source"] in ("cv", "you")), "total": len(mine), "rows": mine})
    room = GROUP_ROWS
    for g in groups:
        g["rows"], room = g["rows"][:room], max(0, room - len(g["rows"]))
    for x in rows:
        x.pop("_n")
    shown_rows = sum(len(g["rows"]) for g in groups)
    by = {g["kind"]: g for g in groups}
    tip = None
    if "hard" in by:
        o = by.get("other", {"meets": 0, "total": 0})
        tip = {"hard_meets": by["hard"]["meets"], "hard_total": by["hard"]["total"], "other_meets": o["meets"], "other_total": o["total"]}
    count = lambda s: sum(1 for x in rows if x["source"] == s)
    return {"face": {"meets": ev["covered"], "lacks": ev["lacks"], "unclear": ev["unclear"], "total": ev["total"], "tip": tip},
            "strip": {"cv": count("cv"), "you": count("you"), "none": count("none"), "unclear": count("unclear"), "similar": sum(1 for x in rows if x["similar"])},
            "groups": groups, "more": len(rows) - shown_rows, "not_counted": sum(1 for x in rows if x["unconfirmed"]),
            "beside": {"points": points, "learned": learned}}
