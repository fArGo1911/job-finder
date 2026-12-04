"""The facts the local AI crunch read from adverts, for the live verdict (VERDICT-OCC2, Seat 46, 1 Dec 2026).

Until now only devtools/verdict_bench.py folded the crunch's facts into a verdict (Matcher.apply_crunch); the app never did, so the measured
+5 / -4 level step and the occupation reading reached no person. This module is the one reader both use:

  content_key(v)  the advert's key by its CONTENT (title, employer, the start of the text), not by a source id: the same advert reached by
                  the bank, by a live search or reposted under a new id finds the same facts (ON-ARRIVAL-READ-DESIGN.md, "Store").
  load(path)      state/advert_facts.jsonl of the profile -> {content key: facts}. One JSON line per advert, {"ckey", "id", "facts"};
                  a later line wins, a torn line is skipped. A cache: deleting it only means the facts are read again.
  facts_line / answers_of   the parsers of the crunch's own files (crunch-domain/facts-clean.jsonl; crunch/occ2-, req2-<model>.jsonl),
                  moved here from verdict_bench so the bench, the importer and the app read them one way.
  entries(adverts, facts, answers) -> the store lines for (id, advert) pairs (devtools/import_crunch_facts.py writes them).

A missing fact is never a step: an advert with no line, or a line without seniority, gets no change (apply_crunch adds a step only for a fact
that is there). The store holds facts about adverts only, never the CV. Nothing here calls a model or the network."""
import hashlib
import json
import re
import unicodedata
from pathlib import Path

STORE = "advert_facts.jsonl"
CRUNCH_VERSION = 2            # only answers of the improved crunch code are used (local_crunch.VERSION)
TEXT_CHARS = 2000
FIELDS = ("seniority", "seniority_raw", "seniority_quote", "scope", "sector", "occupation", "isco4", "occupation_confidence", "requirements")


def _norm(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(s or "")).casefold()).strip()


def content_key(v):
    """sha1 of the normalised title | employer | first TEXT_CHARS of the advert text, 16 hex characters."""
    text = _norm(v.get("description") or v.get("advert") or "")[:TEXT_CHARS]
    raw = "|".join((_norm(v.get("title")), _norm(v.get("employer")), text))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _lines(path):
    p = Path(path)
    if not p.is_file():
        return
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue                      # a torn line (a stop while writing) is skipped
        if isinstance(r, dict):
            yield r


def facts_line(r):
    """One line of crunch-domain/facts-clean.jsonl -> {"seniority", "scope", "seniority_raw", "sector"}: the cleaned values only; a sector
    only with its checked quote."""
    # every reading is used only with its quote found in the advert (quote_ok true): a reading whose quote failed the check, or was never
    # checked, is not a fact (VERDICT-OCC2 review, blocker 1: 1,306 bank adverts had a seniority with a failed quote)
    part = lambda k: r.get(k) if isinstance(r.get(k), dict) and r[k].get("quote_ok") is True else {}
    sen, sco, sec = part("seniority"), part("scope"), part("sector")
    val = lambda d: str(d.get("value") or "")
    return {"seniority": val(sen), "scope": val(sco), "seniority_raw": str(sen.get("raw") or "") or val(sen),
            "seniority_quote": str(sen.get("quote") or ""), "sector": val(sec)}


def load_facts(path):
    """crunch-domain/facts-clean.jsonl -> {advert id: facts_line}; a later line wins."""
    return {str(r["id"]): facts_line(r) for r in _lines(path) if r.get("id") is not None}


def _latest(path):
    return {str(r["id"]): r for r in _lines(path) if r.get("id") is not None and r.get("version") == CRUNCH_VERSION}


def answers_of(folder, model):
    """The occupation and requirement answers of the crunch (occ2-/req2-<model>.jsonl) -> {advert id: {"isco4", "occupation",
    "occupation_confidence", "requirements"}}. The ISCO group of the picked ESCO occupation comes from packs/esco_roles.json by its label."""
    from jf import esco_roles
    name = re.sub(r"[^A-Za-z0-9._-]", "_", model)
    occ, req = _latest(Path(folder) / ("occ2-%s.jsonl" % name)), _latest(Path(folder) / ("req2-%s.jsonl" % name))
    isco = {str(r["role"]).casefold(): str(r.get("isco") or "") for r in esco_roles.load()}
    out = {}
    for aid in set(occ) | set(req):
        o, q = occ.get(aid) or {}, req.get(aid) or {}
        ans = o.get("answer") if isinstance(o.get("answer"), dict) else {}
        label = str(ans.get("label") or "")
        out[aid] = {"occupation": label, "isco4": isco.get(label.casefold(), ""), "occupation_confidence": o.get("confidence") if ans else None,
                    "requirements": q.get("answer") if isinstance(q.get("answer"), list) else []}
    return out


def entries(adverts, facts=None, answers=None):
    """(id, advert) pairs -> store lines for the adverts that have any fact: {"ckey", "id", "facts"}."""
    facts, answers = facts or {}, answers or {}
    out = []
    for aid, v in adverts:
        f = {**(answers.get(str(aid)) or {}), **(facts.get(str(aid)) or {})}
        f = {k: f[k] for k in FIELDS if k in f}
        if f:
            out.append({"ckey": content_key(v), "id": str(aid), "version": CRUNCH_VERSION, "facts": f})      # facts3 lines come later with their own version
    return out


def write(path, lines):
    """Append store lines (a later line wins on load)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8", newline="\n") as fh:
        for r in lines:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def load(path):
    """-> {content key: facts}; {} when the store is missing."""
    return {str(r["ckey"]): r["facts"] for r in _lines(path) if r.get("ckey") and isinstance(r.get("facts"), dict)}


def profile_store():
    from jf.profile.state import state_dir
    return Path(state_dir()) / STORE


def for_profile():
    """The person's store, or {} (no store, or it cannot be read: the verdict is then as without facts)."""
    try:
        return load(profile_store())
    except OSError:
        return {}
