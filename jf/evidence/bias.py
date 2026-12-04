"""The 'same job again' biases as settings, with their effect measured (P5.3; PLAN-CAREER-CHANGE F5, T 'Existing scoring does not drop' and 'Stretch fit works').
Pure functions, no screen and no change to matching.py or learning.py yet: the Seat wires them in (the notes say where). BUILT: the rules are Job Finder's own.
1. Industry caps. matching.py lowers a job to at most 54 when the advert names an unrelated industry and (until BM.7, 29 Nov 2026) to at most 69 when it had no industry link at all; that cap is gone, so no_link is 100. Here
   the caps are a profile setting, `bias.industry_caps`: "on" (the default, today's numbers, nothing changes for anyone who does not touch it), "off", or "targets"
   (off only for a job whose title is one of the roles the person said they are open to).
2. Title screen. `bias.title_screen`: "strict" (the default) or "relaxed" (a title that names a role the person is open to passes; the existing `looking` setting does this
   already for sideways/change, this makes it a setting that can also be switched on for 'stay').
3. Coverage uses the CV AND the confirmed bank, not the CV alone (tailor.coverage counts only the CV's words): cover_items().
4. Learning from rejections: a bare Reject teaches nothing (learning.py already does this since 18 Nov); this adds ask_why() (the rejects waiting for a reason) and
   effective_rules(), which never lets a learned rule bite on a role or industry the person said they are open to, and never on fewer than MIN_EVIDENCE rejects.
measure() reports, per advert and in total, the share of requirements covered with and without the bank, and the cap each advert would meet, so a change is shown as numbers."""
import re

from . import fit as _fit

DEFAULT_CAPS = {"unrelated": 54, "no_link": 100}     # unrelated must equal matching.py's literal (tests/test_evidence_bias.py reads it); no_link 100 = no cap: BM.7 (29 Nov 2026), an advert naming no industry is unknown, not held down
CAP_MODES = ("on", "off", "targets")
TITLE_MODES = ("strict", "relaxed")
MIN_EVIDENCE = 3                                     # the same figure as learning.MIN_EVIDENCE (a test compares)


def settings(cfg):
    """The bias settings of a profile. Missing, damaged or unknown values mean the defaults, i.e. today's behaviour."""
    raw = (cfg or {}).get("bias")
    raw = raw if isinstance(raw, dict) else {}
    caps = raw.get("industry_caps")
    title = raw.get("title_screen")
    return {"industry_caps": caps if caps in CAP_MODES else "on", "title_screen": title if title in TITLE_MODES else "strict"}


def _phrases(roles):
    return [re.compile(r"(?i)\b" + re.escape(str(r).strip()) + r"\b") for r in (roles or []) if str(r).strip()]


def is_open_role(title, looking):
    """Does this title name a role the person said they are open to (What I'm looking for)? Whole words, case-insensitive."""
    roles = (looking or {}).get("roles") or []
    return any(p.search(title or "") for p in _phrases(roles))


def title_passes(cfg, title, strict_result):
    """Combine the existing title screen's answer (`strict_result`: True = passes) with the setting. Relaxed lets an open role through; strict changes nothing."""
    if strict_result:
        return True
    return settings(cfg)["title_screen"] == "relaxed" and is_open_role(title, (cfg or {}).get("looking"))


def industry_caps(cfg, title=""):
    """-> (unrelated cap, no-link cap) for this job. 100 means 'no cap'."""
    mode = settings(cfg)["industry_caps"]
    if mode == "off" or (mode == "targets" and is_open_role(title, (cfg or {}).get("looking"))):
        return 100, 100
    return DEFAULT_CAPS["unrelated"], DEFAULT_CAPS["no_link"]


def capped(score, kind, cfg, title=""):
    """The score after the industry cap of `kind` ('unrelated' or 'no_link')."""
    cap = industry_caps(cfg, title)[0 if kind == "unrelated" else 1]
    return min(score, cap)


def cover_items(items, cv_text="", bank=None):
    """Which of an advert's items the CV and the confirmed bank say. items = [{ask}] or [str]. -> {"by_cv": n, "by_bank_only": k, "covered": n+k, "total": m,
    "rows": [{"ask", "source": cv|you|none}]}. With no bank this equals the CV-only count."""
    reqs = [_fit.requirement(i if isinstance(i, str) else i.get("ask", ""), True) for i in items if (i if isinstance(i, str) else i.get("ask", "")).strip()]
    ev = _fit.evidence_for("coverage", reqs, bank, None, cv_text)
    return {"by_cv": ev["cv_only_covered"], "by_bank_only": ev["bank_only"], "covered": ev["covered"], "total": ev["total"],
            "rows": [{"ask": r["text"], "source": r["source"]} for r in ev["rows"]]}


def ask_why(marks):
    """Rejected jobs with no reason yet, newest first as given: the page asks 'why?' for these. marks = {key: mark}; a mark with `reason` is answered."""
    return [k for k, m in marks.items() if m.get("rejected") and not m.get("reason")]


def effective_rules(rules, cfg):
    """The learned rules that may be applied for this person: never on fewer than MIN_EVIDENCE rejects (title and industry rules), and never a title word or an industry
    inside a role the person is open to. 'title+' (kept) rules and employer rules are left as they are."""
    looking = (cfg or {}).get("looking") or {}
    opening = looking.get("direction") in ("sideways", "change", "starting")
    open_words = set()
    for r in looking.get("roles") or []:
        open_words |= set(re.findall(r"[a-z0-9]+", str(r).lower()))
    open_inds = {str(i).strip().lower() for i in looking.get("industries") or []}
    out = []
    for r in rules or []:
        kind, val = r.get("kind"), str(r.get("value", "")).lower()
        if kind in ("title", "industry") and int(r.get("rejected", 0)) < MIN_EVIDENCE:
            continue
        if opening and kind == "title" and set(val.split()) & open_words:
            continue
        if opening and kind == "industry" and val in open_inds:
            continue
        out.append(r)
    return out


def measure(adverts, cfg=None, cv_text="", bank=None, titles=None):
    """The table for one change. adverts = [[requirement text, ...]]; titles = [title per advert] for the cap column. -> {"rows": [...], "mean_without": x, "mean_with": y,
    "lifted": n, "worse": n, "with_evidence_share": z}. A row: {i, covered_without, covered_with, total, unrelated_cap, no_link_cap}."""
    rows, lifted, worse, shares_w, shares_wo = [], 0, 0, [], []
    for i, texts in enumerate(adverts):
        items = [{"ask": t} for t in texts]
        a, b = cover_items(items, cv_text, None), cover_items(items, cv_text, bank)
        title = (titles or [""] * len(adverts))[i]
        uc, nl = industry_caps(cfg, title)
        rows.append({"i": i, "covered_without": a["covered"], "covered_with": b["covered"], "total": b["total"], "unrelated_cap": uc, "no_link_cap": nl})
        lifted += 1 if b["covered"] > a["covered"] else 0
        worse += 1 if b["covered"] < a["covered"] else 0
        if b["total"]:
            shares_w.append(b["covered"] / b["total"])
            shares_wo.append(a["covered"] / a["total"])
    mean = lambda xs: round(sum(xs) / len(xs), 3) if xs else 0.0
    return {"rows": rows, "mean_without": mean(shares_wo), "mean_with": mean(shares_w), "lifted": lifted, "worse": worse,
            "with_evidence_share": mean(shares_w)}


def render(table):
    """The table as plain lines (for devtools/bench output and the review)."""
    lines = ["advert  without  with  of   unrelated-cap  no-link-cap"]
    for r in table["rows"]:
        lines.append(f"{r['i']:>6}  {r['covered_without']:>7}  {r['covered_with']:>4}  {r['total']:>2}   {r['unrelated_cap']:>13}  {r['no_link_cap']:>11}")
    lines.append(f"share covered: {table['mean_without']:.0%} without the bank, {table['mean_with']:.0%} with it; lifted {table['lifted']}, worse {table['worse']}")
    return "\n".join(lines)
