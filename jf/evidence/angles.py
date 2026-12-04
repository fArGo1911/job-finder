"""Angles and the bridge line (P5.4; PLAN-CAREER-CHANGE F4, S12 E18-E20, DATA-MODELS cv_sent.angle, T row 'Angles').
An angle is one way to present the same person for a kind of role (Partnerships, Operations, ...): a name, the themes it leans on, which confirmed entries and which CV
sentences to bring forward, and ONE bridge line: why this role, what carries over. This module keeps angles in evidence/angles.json and turns an angle into a build PLAN
(the ordered lines, each with where it came from); it does not write a Word file (jf/cv/manager.py and jf/cv/tailor.py do that later, from the plan).
Rules, each with a test that goes red without it:
- The bridge line is the person's own words. An AI draft may be shown as a grey hint only; saving it unchanged (or with a trivial change) is refused, and a build refuses a
  bridge that is missing, unconfirmed, or still an AI draft. (T: 'build refuses an unedited AI bridge line'; F4: 'the user must edit'.)
- A plan contains only: the bridge line, confirmed entries of the bank, and sentences found in the CV text. Anything else is refused, never dropped silently.
- Every bank line is labelled 'you' ('From you, not from your CV'); every CV line 'cv'; checkable facts (numbers, years) are listed per line for 'Check before sending'.
- 'Something similar' entries keep their strength word on the line: they are never presented as done.
No AI call, no network, nothing written outside evidence/angles.json and the bank."""
import difflib
import json
import re
from pathlib import Path

from jf.core import paths
from jf.core import safefile
from . import trash as _trash
from .. import bank as _bank
from .rules import BankError, STRENGTH_WORDS, add_checked, checkable_of, clean_text, get as _get

SCHEMA = 1
BRIDGE_THEME = "career_reason"
MAX_BRIDGE_WORDS = 40
MIN_EDIT = 0.15            # GUESS: share of the words an AI draft must change before it counts as the person's edit
MAX_LINES = 6              # bank lines brought forward by an angle
MAX_ANGLES = 12


class BuildRefused(BankError):
    """The plan cannot be made. `code` says why; `lines` names what is wrong so the page can show it ('This line is not in your CV or your saved answers: ...')."""
    def __init__(self, code, message, lines=()):
        super().__init__(code, message)
        self.lines = list(lines)


def angles_file():
    return paths.P("evidence", "angles.json")


def _words(t):
    return re.findall(r"[a-z0-9']+", str(t or "").lower())


def edited_enough(draft, text):
    """Has the person really changed an AI draft? True when at least MIN_EDIT of the words differ."""
    a, b = _words(draft), _words(text)
    if not a or not b:
        return bool(b)
    return 1 - difflib.SequenceMatcher(None, a, b).ratio() >= MIN_EDIT


class Angles:
    def __init__(self, path=None):
        self.path = Path(path) if path else angles_file()
        self.read_only = False
        self.data = {"schema": SCHEMA, "angles": [], "chosen": {}}
        data, ok = safefile.read_json(self.path, lambda d: not isinstance(d, dict) or not isinstance(d.get("angles", []), list))
        if not ok:
            self.read_only = True
        elif data:
            if isinstance(data.get("schema"), int) and data["schema"] > SCHEMA:
                self.read_only = True
            data.setdefault("angles", [])
            if not isinstance(data.get("chosen"), dict):
                data["chosen"] = {}
            self.data = data

    @property
    def trash_path(self):
        return self.path.parent.parent / "trash.json"

    def save(self):
        if self.read_only:
            raise BankError("newer_version", "This file was saved by a newer Job Finder. You can read it, not change it.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        safefile.write_atomic(self.path, json.dumps(self.data, indent=1, ensure_ascii=False))

    def all(self):
        return list(self.data["angles"])

    def get(self, angle_id):
        for a in self.data["angles"]:
            if a.get("id") == angle_id:
                return a
        return None

    def _need(self, angle_id):
        a = self.get(angle_id)
        if a is None:
            raise BankError("missing", "That angle is not here any more.")
        return a

    def create(self, name, themes=(), statements=(), cv_lines=()):
        name = clean_text(name)[0]
        if not name:
            raise BankError("empty", "Give the angle a name.")
        if len(name) > 40:
            raise BankError("too_long", "Keep the name under 40 characters.")
        if any(a["name"].lower() == name.lower() for a in self.data["angles"]):
            raise BankError("duplicate", "You already have an angle with this name.")
        if len(self.data["angles"]) >= MAX_ANGLES:
            raise BankError("too_many", f"Up to {MAX_ANGLES} angles.")
        a = {"id": _trash.new_id("an"), "name": name, "themes": list(dict.fromkeys(themes)), "statements": list(dict.fromkeys(statements)),
             "cv_lines": [clean_text(x)[0] for x in cv_lines if clean_text(x)[0]], "bridge": {"statement": None, "draft": ""}}
        self.data["angles"].append(a)
        self.save()
        return a

    def update(self, angle_id, **fields):
        a = self._need(angle_id)
        for k in ("themes", "statements", "cv_lines"):
            if k in fields:
                a[k] = list(dict.fromkeys(fields[k]))
        if "name" in fields:
            n = clean_text(fields["name"])[0]
            if not n:
                raise BankError("empty", "Give the angle a name.")
            a["name"] = n
        self.save()
        return a

    def choose(self, job_key, angle_id):
        """Remember which angle the person picked for one job ('' = none). Only the person's pick is stored (job card, S12 E18)."""
        if angle_id and self.get(angle_id) is None:
            raise BankError("missing", "That angle is not here any more.")
        if angle_id:
            self.data["chosen"][str(job_key)] = angle_id
        else:
            self.data["chosen"].pop(str(job_key), None)
        self.save()

    def chosen_for(self, job_key):
        """The angle picked for this job, or '' (also when that angle has since gone)."""
        aid = self.data["chosen"].get(str(job_key), "")
        return aid if aid and self.get(aid) else ""

    def delete(self, angle_id):
        """To the trash with its place; the bridge line stays in the person's entries."""
        a = self._need(angle_id)
        i = self.data["angles"].index(a)
        tid = _trash.add("angle", a["name"], {"file": "evidence/angles.json", "path": "angles", "index": i}, a, path=self.trash_path)
        del self.data["angles"][i]
        self.data["chosen"] = {k: v for k, v in self.data["chosen"].items() if v != angle_id}
        self.save()
        return tid

    # ---- the bridge line
    def set_bridge(self, angle_id, bank, text, ai_draft="", save=None):
        """Save the bridge line the person wrote or edited. `ai_draft` = the grey suggestion they were shown, if any: the text must differ from it enough to be theirs.
        The line is kept in the bank as a 'not tied to a job' entry with the theme career_reason (S12 E18), confirmed because the person wrote it. -> the statement."""
        a = self._need(angle_id)
        text, _ = clean_text(text)
        if not text:
            raise BankError("empty", "Write your reason in your own words, or leave it out.")
        if len(text.split()) > MAX_BRIDGE_WORDS:
            raise BankError("bridge_long", f"Keep it to one sentence (at most {MAX_BRIDGE_WORDS} words).")
        if ai_draft and not edited_enough(ai_draft, text):
            raise BankError("untouched_draft", "This is the suggestion, not your words yet. Change it so it says what you mean.")
        sid = a["bridge"].get("statement")
        if sid and _get(bank, sid):
            _bank.edit(bank, sid, text)
        else:
            sid = add_checked(bank, text, "did", themes=[BRIDGE_THEME])["id"]
        _bank.confirm(bank, sid)
        if save:
            save()
        a["bridge"] = {"statement": sid, "draft": clean_text(ai_draft)[0] if ai_draft else ""}
        self.save()
        return _get(bank, sid)

    def bridge_statement(self, angle_id, bank):
        """Return the confirmed bridge statement when it uses the person's own words."""
        a = self._need(angle_id)
        sid = a["bridge"].get("statement")
        s = next((x for x in _bank.confirmed(bank) if x["id"] == sid), None)
        if not s:
            return None
        draft = a["bridge"].get("draft", "")
        return s if not draft or edited_enough(draft, s["text"]) else None

    def bridge_text(self, angle_id, bank):
        """The bridge line if it is usable, else an empty string."""
        return (self.bridge_statement(angle_id, bank) or {}).get("text", "")


def suggest_statements(angle, bank):
    """The confirmed entries that lean on this angle's themes, strongest first ('did', 'led', 'part', 'similar'), at most MAX_LINES. A suggestion only: the person ticks."""
    rank = {"did": 0, "led": 1, "part": 2, "similar": 3}
    want = set(angle.get("themes") or [])
    hits = [s for s in _bank.confirmed(bank) if BRIDGE_THEME not in (s.get("themes") or []) and want & set(s.get("themes") or [])]
    hits.sort(key=lambda s: (rank.get(s.get("strength"), 4), -len(want & set(s.get("themes") or [])), s["created"]))
    return hits[:MAX_LINES]


def _norm(t):
    return " ".join(_words(t))


def build_plan(angles, angle_id, bank, cv_text="", require_bridge=True):
    """The plan for a CV built with this angle: {"angle", "name", "lines": [{kind, text, source, label, statement, strength, strength_word, claims_done, facts}], "from_you",
    "from_cv", "facts"}. Raises BuildRefused (code: bridge_missing, bridge_unconfirmed, bridge_ai_draft, not_confirmed, missing_entry, not_in_cv) listing the lines at fault."""
    a = angles._need(angle_id)
    lines = []
    sid = a["bridge"].get("statement")
    if require_bridge or sid:
        if not sid or not _get(bank, sid):
            raise BuildRefused("bridge_missing", "Write your reason for this direction in your own words first.")
        s = _get(bank, sid)
        if not _bank.usable(s):
            raise BuildRefused("bridge_unconfirmed", "Your reason for this direction is not confirmed yet.", [s["text"]])
        if not angles.bridge_text(angle_id, bank):
            raise BuildRefused("bridge_ai_draft", "This reason is still the suggestion. Change it so it is your own words.", [s["text"]])
        lines.append({"kind": "bridge", "text": s["text"], "source": "you", "label": "From you, not from your CV", "statement": sid, "strength": None,
                      "strength_word": "", "claims_done": False, "facts": checkable_of(s["text"])})
    usable = {s["id"]: s for s in _bank.confirmed(bank)}
    bad_missing, bad_unconfirmed = [], []
    for st_id in a.get("statements", []):
        s = _get(bank, st_id)
        if s is None:
            bad_missing.append(st_id)
        elif st_id not in usable:
            bad_unconfirmed.append(s["text"])
    if bad_missing:
        raise BuildRefused("missing_entry", "An entry of this angle is not in your experience any more.", bad_missing)
    if bad_unconfirmed:
        raise BuildRefused("not_confirmed", "These entries are not confirmed yet: only confirmed entries can go into a CV.", bad_unconfirmed)
    for st_id in a.get("statements", []):
        s = usable[st_id]
        lines.append({"kind": "entry", "text": s["text"], "source": "you", "label": "From you, not from your CV", "statement": st_id, "strength": s.get("strength"),
                      "strength_word": STRENGTH_WORDS.get(s.get("strength"), ""), "claims_done": s.get("strength") != "similar", "facts": checkable_of(s["text"])})
    cv = _norm(cv_text)
    missing = [x for x in a.get("cv_lines", []) if not cv or _norm(x) not in cv]
    if missing:
        raise BuildRefused("not_in_cv", "These lines are not in your CV: it was changed, or they were typed here.", missing)
    for x in a.get("cv_lines", []):
        lines.append({"kind": "cv", "text": x, "source": "cv", "label": "From your CV", "statement": None, "strength": None, "strength_word": "", "claims_done": True,
                      "facts": checkable_of(x)})
    facts = [{"line": ln["text"], **f} for ln in lines for f in ln["facts"]]
    return {"angle": angle_id, "name": a["name"], "lines": lines, "from_you": sum(1 for ln in lines if ln["source"] == "you"),
            "from_cv": sum(1 for ln in lines if ln["source"] == "cv"), "facts": facts}


def untraceable(plan, bank, cv_text=""):
    """Lines of a plan that trace to neither the CV text nor a confirmed entry (T 'Evidence traceability': must be empty). Run on any plan, also one edited by hand."""
    usable = {s["id"]: s["text"] for s in _bank.confirmed(bank)}
    cv = _norm(cv_text)
    bad = []
    for ln in plan["lines"]:
        if ln["source"] == "you" and usable.get(ln.get("statement")) == ln["text"]:
            continue
        if ln["source"] == "cv" and cv and _norm(ln["text"]) in cv:
            continue
        bad.append(ln["text"])
    return bad


def label_for_application(angles, angle_id):
    """The angle name stored on an application as cv_sent.angle (D: tracker); '' for none."""
    a = angles.get(angle_id) if angle_id else None
    return a["name"] if a else ""
