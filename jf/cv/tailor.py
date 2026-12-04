"""Tailor the CV to one job (the owner, 18 Nov 2026): the essence of an advert, your answers, a bank of those answers, a new CV.

  1. ESSENCE   essence(): an AI reads ONE ADVERT (nothing of yours) and lists the 8-10 things the employer most wants, each as a short
               'Have you ...?' item. The local AI (Ollama) does it; if it is down, a button offers Claude instead (your own Anthropic
               key in Windows Credential Manager, one click per use, the advert's text only - never your CV).
  2. ASK       the dashboard asks you one item at a time: Yes / Yes, something similar / No / Skip. For Yes, a box is pre-filled with the
               item in the CV's voice: it is only a suggestion; whatever is in the box when you press the key is YOUR wording.
  3. BANK      every answer is kept in answer_bank.db (SQLite, this folder, git-ignored, inside the Back up Job Finder zip). A question
               asked in exactly the same words comes back answered; a NEAR match is only a suggestion that shows the question you
               answered and needs a press (a team of 5 is not a team of 50, Europe is not Asia).
  4. BUILD     build(): a new .docx made from a copy of your own CV file in cv-tailored\\ - your formatting is kept because only two
               things are changed in it: a line 'Relevant to this role' is added at the end of the profile, made of YOUR wordings, and the
               bullets under each job are re-ordered so the ones that share two or more content words with what you confirmed come
               first (none is removed or reworded).
WHO WRITES THE CV: nobody. Every word in the new CV is from your CV file or from the wording you confirmed in the box (the box may start
as the AI's suggestion; the CV gets what you left in it). A one-shot AI rewrite of the profile was tried on 18 Nov 2026 and dropped: the
model either returned the paragraph unchanged or copied the advert's own specifics (team sizes, regions) into it as if they were yours.
Your answers are final: nothing here checks whether they are true."""
import base64
import hashlib
import html
import json
import re
import sqlite3
import zipfile
from pathlib import Path
from datetime import datetime
from xml.etree import ElementTree

from jf import core, i18n, negation
from jf.core import errlog
from jf.core import paths
from jf.profile import state as pstate  # noqa: E402

ENABLED = True           # the test suite switches this off for the page build (tests/test_aaa_isolation.py): it would read the real bank
def bank():
    """answer_bank.db in the profile, looked up at call time; a test may set tailor.BANK."""
    return globals().get("BANK") or paths.P("answer_bank.db")


def out_dir():
    """cv-tailored in the profile, looked up at call time; a test may set tailor.OUT."""
    return globals().get("OUT") or paths.P("cv-tailored")


def __getattr__(name):
    if name == "BANK":
        return bank()
    if name == "OUT":
        return out_dir()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
CACHE = "tailor_essence"
ANSWERS = ("yes", "similar", "no", "skip")
ANSWER_SOURCES = ("typed", "saved", "suggestion", "tailor_answer")
MAX_ITEMS = 10
MAX_STRENGTHS = 6
VAULT = "JobFinder Anthropic"
CLAUDE_MODEL = "claude-haiku-5-5"
SOFT = re.compile(r"integrity|transparen|communicat|passion|motivat|team player|self-start|fast-paced|enthusias|positive attitude|low-ego|hard-working|detail-oriented", re.I)
STOP = set("""the and for with that this from are was were has have had but you your our their they them his her its who which will would can could may
might also into over under per than then more most such other any all each both between within across through about after before during while where when what
how why been being able including include includes etc new years year work working experience ability strong proven demonstrated track record""".split())
GENERIC = set("""led lead leading manage managed managing build built building run ran running sold sell selling drove drive driven grown grow growing own owned
deliver delivered develop developed develope used use using worked work team teams sales sale business client customer customers revenue commercial
senior global international strategic strategy""".split())       # verbs and words every CV bullet has: they alone never move a bullet


# The common questions answered once on Settings > Your CVs fill the bank before the first advert. They are DATA (packs/common_questions.json: plain work
# questions that name no industry, R13-1); up to three of the last slots follow the roles the person is looking for.
COMMON_PACK = Path(__file__).resolve().parent.parent.parent / "packs" / "common_questions.json"
SEED_SIZE = 12


def _pack(pack=None):
    try:
        d = json.loads(Path(pack or COMMON_PACK).read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def starting_out(level="", stage="", pack=None):
    """True when the person is starting out (the pack names the levels and stages): they get the pack's starting questions, not the management ones (R30-4)."""
    d = _pack(pack)
    return bool(level and level in (d.get("starting_levels") or [])) or bool(stage and stage in (d.get("starting_stages") or []))


def common_notes(has_cv, pack=None, lang=None):
    """The words over the common questions: the pack's note, or note_no_cv for a person with no CV yet (R30-4)."""
    d = _pack(pack)
    if lang and lang != i18n.REFERENCE:
        return i18n.t("cq.note", lang) if has_cv else i18n.t("cq.note_no_cv", lang)
    return str(d.get("note" if has_cv else "note_no_cv") or "")


def common_questions(roles=(), pack=None, level="", stage=""):
    """The twelve question texts: the pack's plain questions (its starting_questions for someone starting out), the last ones replaced by 'done the
    everyday work of a <role>' (starting out: starting_role_question) for each role the person named (at most max_role_questions, each role once).
    A missing or damaged pack gives []."""
    try:
        d = json.loads(Path(pack or COMMON_PACK).read_text(encoding="utf-8-sig"))
        first = starting_out(level, stage, pack) and bool(d.get("starting_questions"))
        skilled = not first and bool(level and level in (d.get("skilled_levels") or [])) and bool(d.get("skilled_questions"))      # G4: skilled work, not management
        plain = [str(q).strip() for q in d.get("starting_questions" if first else "skilled_questions" if skilled else "questions", []) if str(q).strip()][:SEED_SIZE]
        template, most = str(d.get("starting_role_question" if first else "role_question") or ""), max(0, int(d.get("max_role_questions", 0)))
    except (OSError, ValueError, AttributeError, TypeError):
        return []
    seen, named = set(), []
    for r in roles or ():
        r = re.sub(r"\s+", " ", str(r or "")).strip()[:80]
        if r and r.casefold() not in seen and "{role}" in template:
            seen.add(r.casefold())
            named.append(re.sub(r"\ba (?=\{role\})", "an " if r[:1].lower() in "aeiou" else "a ", template).replace("{role}", r))        # 'a Operations Coordinator' -> 'an' (R58-24)
    named = named[:most]
    return plain[:len(plain) - len(named)] + named if named else plain



# The twelve questions in the profile's language (R89-1): the pack holds the English text and its order, the catalogue the words for each language.
_MGMT = (
    lambda lg: i18n.t("cq.m1", lg),
    lambda lg: i18n.t("cq.m2", lg),
    lambda lg: i18n.t("cq.m3", lg),
    lambda lg: i18n.t("cq.m4", lg),
    lambda lg: i18n.t("cq.m5", lg),
    lambda lg: i18n.t("cq.m6", lg),
    lambda lg: i18n.t("cq.m7", lg),
    lambda lg: i18n.t("cq.m8", lg),
    lambda lg: i18n.t("cq.m9", lg),
    lambda lg: i18n.t("cq.m10", lg),
    lambda lg: i18n.t("cq.m11", lg),
    lambda lg: i18n.t("cq.m12", lg),
)
_STARTING = (
    lambda lg: i18n.t("cq.s1", lg),
    lambda lg: i18n.t("cq.s2", lg),
    lambda lg: i18n.t("cq.s3", lg),
    lambda lg: i18n.t("cq.s4", lg),
    lambda lg: i18n.t("cq.s5", lg),
    lambda lg: i18n.t("cq.s6", lg),
    lambda lg: i18n.t("cq.s7", lg),
    lambda lg: i18n.t("cq.s8", lg),
    lambda lg: i18n.t("cq.s9", lg),
    lambda lg: i18n.t("cq.s10", lg),
    lambda lg: i18n.t("cq.s11", lg),
    lambda lg: i18n.t("cq.s12", lg),
)
_SKILLED = (
    lambda lg: i18n.t("cq.k1", lg),
    lambda lg: i18n.t("cq.k2", lg),
    lambda lg: i18n.t("cq.k3", lg),
    lambda lg: i18n.t("cq.k4", lg),
    lambda lg: i18n.t("cq.k5", lg),
    lambda lg: i18n.t("cq.k6", lg),
    lambda lg: i18n.t("cq.k7", lg),
    lambda lg: i18n.t("cq.k8", lg),
    lambda lg: i18n.t("cq.k9", lg),
    lambda lg: i18n.t("cq.k10", lg),
    lambda lg: i18n.t("cq.k11", lg),
    lambda lg: i18n.t("cq.k12", lg),
)


def _role_of(ask, template):
    """The role typed into a pack role question (the pack's text with a role typed in gives that role back), or None when the question is not that one."""
    head, _, tail = template.partition("{role}")
    stem = re.sub(r"\ba $", "", head)
    m = re.match(re.escape(stem) + r"(?:an? )?(.+?)" + re.escape(tail) + "$", ask)
    return m.group(1) if m else None


def shown_ask(ask, lang=None):
    """The question as the person reads it: the catalogue words for a pack question, the role question with the role kept as typed; the text itself for the reference language or a question that is not the pack's."""
    if not lang or lang == i18n.REFERENCE:
        return ask
    d = _pack()
    head, sep, tail = str(d.get("advert_question") or "").partition("{need}")
    if sep and head and ask.startswith(head) and ask.endswith(tail):
        return i18n.t("cq.advert", lang, need=ask[len(head):len(ask) - len(tail) if tail else None])
    for words, deck in ((_MGMT, d.get("questions") or []), (_STARTING, d.get("starting_questions") or []), (_SKILLED, d.get("skilled_questions") or [])):
        if ask in deck[:len(words)]:
            return words[deck.index(ask)](lang)
    role = _role_of(ask, str(d.get("role_question") or ""))
    if role:
        return i18n.t("cq.role", lang, role=role)
    role = _role_of(ask, str(d.get("starting_role_question") or ""))
    if role:
        return i18n.t("cq.starting_role", lang, role=role)
    return ask


NEED_WORDS = 16
_BREAK = frozenset("and or but while och eller men samt".split())          # a phrase can end before these
_DANGLING = frozenset("""and or but to of in with for the a an by on that who as at from into over under about than och eller men att av i på för med som samt till från om hos""".split())


NEED_MOST = 30            # a need with a list in it is kept whole up to this many words (R137-19)


def _list_spans(words):
    """[(first, last)] word places of each comma list ('feedback, reviews, NPS and complaints'): a comma word followed within a few words by another comma word or by 'and' / 'or',
    up to two words after that 'and' / 'or'. A cut inside one would end the line mid-list."""
    out, i = [], 0
    commas = [k for k, w in enumerate(words) if w.endswith(",")]
    while i < len(commas):
        j = i
        while j + 1 < len(commas) and commas[j + 1] - commas[j] <= 4:
            j += 1
        conj = next((k for k in range(commas[j] + 1, min(len(words), commas[j] + 5)) if words[k].lower() in _BREAK), None)
        if j > i or conj is not None:
            out.append((commas[i], (conj if conj is not None else commas[j]) + 2))
        i = j + 1
    return out


def _cut_at(words, limit, lists_ok):
    """The words kept when `words` is cut at a phrase boundary within `limit` words: after a comma, semicolon or colon, else before the last 'and' / 'or'. A cut that falls inside a comma
    list is not allowed unless `lists_ok`. 0 when there is no such place."""
    spans = [] if lists_ok else _list_spans(words)
    for i in range(min(limit, len(words) - 1), 3, -1):
        if (words[i - 1][-1:] in ",;:" or words[i].lower() in _BREAK) and not any(a < i <= b for a, b in spans):
            return i
    return 0


def short_need(text, limit=NEED_WORDS):
    """R137-16, R137-19: one advert need as a short line, cut at a phrase boundary (a comma, semicolon or colon, else before the last 'and' / 'or'), never in the middle of a phrase and never
    inside a comma list; a need of `limit` words or fewer is kept whole, and a need whose cut would fall in a list is kept whole up to NEED_MOST words. The words are the advert's own."""
    words = str(text or "").split()
    if len(words) <= limit:
        return " ".join(words).rstrip(".;,:")
    cut = _cut_at(words, limit, False)
    if not cut and len(words) <= NEED_MOST:
        keep = words
    else:
        cut = cut or _cut_at(words, NEED_MOST if len(words) > NEED_MOST else limit, True)
        keep = words[:cut] if cut else words[:limit]
    while len(keep) > 1 and keep[-1].lower().rstrip(".;,:") in _DANGLING:
        keep = keep[:-1]
    return " ".join(keep).rstrip(".;,:")


def advert_needs(job, most=9):
    """J-H2: the advert's own needs for the no-AI questions: the same list as the letter box (jf.evidence.reader.asks), each trimmed to a short phrase."""
    from jf.evidence import reader
    advert = (job or {}).get("advert") or (job or {}).get("description") or ""        # the advert as written has its lines; the squashed description has none
    got = reader.asks(cached_items(job) if job else None, advert, most)
    return [short_need(t) for t in got]


def job_questions(job, roles=(), level="", stage="", pack=None):
    """J-H2: the questions for ONE job without AI: what the advert asks for (from its own lines), then the job's own title and the roles the person named, each as
    'done the everyday work of a <role>'. None when the advert gives fewer than min_advert_questions needs: the pack's plain questions are then the fallback."""
    d = _pack(pack)
    template, ask_tpl = str(d.get("role_question") or ""), str(d.get("advert_question") or "")
    first = starting_out(level, stage, pack) and bool(d.get("starting_questions"))
    if first:
        template = str(d.get("starting_role_question") or template)
    needs = advert_needs(job, int(d.get("max_advert_questions", 9)))
    if "{need}" not in ask_tpl or len(needs) < int(d.get("min_advert_questions", 4)):
        return None
    out = [ask_tpl.replace("{need}", n) for n in needs]
    seen, named = set(), []
    for r in [(job or {}).get("title", "")] + list(roles or ()):
        r = re.sub(r"\s+", " ", str(r or "")).strip()[:80]
        if r and r.casefold() not in seen and "{role}" in template:
            seen.add(r.casefold())
            named.append(re.sub(r"\ba (?=\{role\})", "an " if r[:1].lower() in "aeiou" else "a ", template).replace("{role}", r))
    most = max(0, int(d.get("max_role_questions", 3)))
    return (out[:SEED_SIZE - min(len(named), most)] + named[:most])[:SEED_SIZE]


def seed_items(roles=(), level="", stage="", lang=None, job=None):
    # the fixed questions end with 'done the everyday work of a <role>': the job's own title comes first, then the person's roles (R113-2)
    own = [(job or {}).get("title")] if job and (job or {}).get("title") else []
    asks = (job_questions(job, roles, level, stage) if job else None) or common_questions(own + list(roles or ()), level=level, stage=stage)
    return [{"ask": a, "shown": shown_ask(a, lang), "must": False, "their_words": "", "saved": lookup(a)} for a in asks]


# ---------------------------------------------------------------------------------------------------------- the bank
def _norm(text):
    """The words that make a question what it is. Numbers and 'no/not/without' are kept: they change the meaning."""
    out = []
    for w in re.findall(r"[a-zåäö0-9][a-zåäö0-9+&/%-]*", (text or "").lower()):
        keep = w.isdigit() or w[0].isdigit() or w in ("no", "not", "non")
        if (len(w) < 3 and not keep) or w in STOP:
            continue
        if not keep:
            for suf in ("ing", "ed", "es", "s"):
                if w.endswith(suf) and len(w) - len(suf) >= 4:
                    w = w[: -len(suf)]
                    break
        out.append(w)
    return out


def _key(text):
    return " ".join(sorted(set(_norm(text))))


# REQUIREMENT THEMES (stage A, 18 Nov 2026). Measured on 24 real adverts: not one of 228 questions had the same words as a question on
# another advert, so a saved answer never came back (and Claude words the same advert differently every time). Each question is therefore
# also given ONE theme from this fixed list - the first that fits, most specific first - and a saved answer on the same theme is OFFERED for
# the new question. It is only ever an offer: the page shows the question you answered and waits for a press (never 'exact', never part of
# 'Use all saved answers'), and the wording that reaches a CV is still the wording you typed. Numbers and no/not/without keep their meaning:
# a Yes to 'a team of 5' is not offered for 'a team of 50' (theme_fits).
THEMES = [(name, re.compile(rx, re.I)) for name, rx in [
    ("travelled for work", r"\btravel"),
    ("mergers and acquisitions", r"\bm&a\b|acquisition|merger|buy-and-build"),
    ("pricing and packaging", r"\bpric(?:e|ing)\b|packaging|moneti[sz]"),
    ("hired people", r"\b(?:recruit|hir)(?:ed|ing)\b"),
    ("coached and developed people", r"\b(?:coach|mentor)|develop(?:ed|ing)? (?:people|talent|leaders)"),
    ("owned a P&L or budget", r"p&l|profit and loss|\bbudgets?\b|ebitda|\bmargins?\b"),
    ("forecast and pipeline", r"forecast|pipeline"),
    ("met sales targets", r"\b(?:targets?|quotas?)\b|overperform|over-?achiev"),
    ("negotiated contracts", r"negotiat|\bcontracts?\b|commercial terms|\bagreements?\b"),
    ("won new customers", r"new[- ](?:business|logos?|customers?|clients?|accounts?)|net[- ]new"),
    ("grew existing accounts", r"upsell|cross-sell|renewals?|retention|account (?:growth|expansion)|existing (?:accounts?|clients?|customers?)|expansion opportunit"),
    ("managed key accounts", r"(?:key|strategic|large|global|major|named) accounts?|account plan"),
    ("senior relationships", r"(?:executive|c-level|c-suite|cxo|senior|board)[^,;]{0,40}(?:relationship|engagement|network|contacts)"
                             r"|(?:relationship|engagement|network)s?[^,;]{0,40}(?:executive|c-level|c-suite|cxo|senior)|trusted advis"),
    ("complex deals", r"complex[^,;]{0,30}(?:deal|sale|cycle|procurement)|multi-stakeholder|(?:large|enterprise|multi-year)[^,;]{0,20}deals?"),
    ("solution selling", r"(?:solution|value-based|value|consultative)[- ]sell|solution sales"),
    ("cross-functional work", r"cross-functional|across (?:functions|product|engineering|marketing|departments)|matrix"),
    ("led a team", r"\b(?:led|lead|leading|managed|managing|built|scaled|ran|run|headed|developed|grown)\b[^;]{0,60}\b(?:teams?|organi[sz]ations?|managers|direct reports)\b"),
    ("enterprise sales", r"enterprise (?:sales|customers?|clients?|accounts?|business)|sold[^;]{0,30}enterprise|b2b sales"),
    ("channels and dealers", r"\b(?:channels?|dealers?|resellers?|distributors?|indirect)\b"),
    ("partnerships and alliances", r"partner(?:ship)?s?\b|allianc"),
    ("go-to-market", r"go-to-market|\bgtm\b"),
    ("entered new markets", r"market entry|new markets?|priority markets|expan(?:d|ded|ding|sion)[^;]{0,30}(?:market|countr|region|presence|international)|from the ground up"),
    ("sales process", r"sales (?:process|motion|method|playbook|operations|cadence)|repeatable|commercial (?:plays|cadence)|meddic|challenger"),
    ("revenue growth", r"(?:revenue|sales|business|organic) growth|grow(?:n|th)? (?:revenue|sales|the business)"),
    ("transformation and change", r"transformation|change (?:program|management|initiative)"),
    ("product strategy", r"product (?:strategy|roadmap|launch|portfolio|leadership|management)|roadmaps?"),
    ("data and KPIs", r"data-driven|\bkpis?\b|analytics|insights?|metrics"),
    ("presented and represented", r"present(?:ed|ations?)|workshops?|represent(?:ed|ing)|public speaking|forums?\b|conferences?"),
    ("customer success", r"customer (?:success|service|experience|satisfaction)|after-sales"),
    ("reported to senior management", r"report(?:ed|ing)[^;]{0,30}(?:management|board|leadership|executive)"),
    ("programmes and projects", r"program(?:me)?s?\b|projects?\b"),
    ("senior stakeholders", r"stakeholders?"),
    ("ran a business", r"\b(?:run|ran|led|built|scaled)\b(?: and \w+)? (?:a|an|the)\b[^;]{0,30}\bbusiness(?:es)?\b"),
    ("strategy", r"strateg"),
    ("operations", r"operation(?:s|al)\b|processes"),
    ("telecom and operators", r"telecom|telco|operators?\b|carriers?\b|\bmnos?\b|cpaas|messaging"),
    ("SaaS and software", r"\bsaas\b|software"),
    ("fintech and payments", r"fintech|payments?\b|\bbank"),
    ("AI", r"\bai\b|machine learning|artificial intelligence"),
    ("cloud", r"\bcloud\b"),
]]
THEMES_ON = True
NUMBER_WORDS = set("two three four five six seven eight nine ten twenty thirty forty fifty hundred thousand million billion dozen".split())
NEGATIONS = {"no", "not", "non", "without", "never"}


def theme(ask):
    """The requirement theme of a question ('led a team', 'negotiated contracts' ...) or '' when none of the fixed list fits."""
    t = str(ask or "")
    return next((name for name, rx in THEMES if rx.search(t)), "")


def _quals(ask):
    """(numbers, negations) of a question: what a theme must never blur."""
    words = re.findall(r"[a-z0-9][a-z0-9+&/%.,-]*", str(ask or "").lower())
    return ({w.strip(".,") for w in words if w[0].isdigit() or w in NUMBER_WORDS}, {w for w in words if w in NEGATIONS or w.startswith("non-")})


def quals_fit(new_ask, saved_ask, saved_answer):
    """May an answer saved for `saved_ask` be OFFERED for `new_ask` as far as numbers and no/not/without go? The negations must be the same,
    and there must be no number the answer did not cover: a Yes covers a question that names no other number than it did ('a team of 5' ->
    'sales teams', never 'a team of 50'); a No covers a question that asks at least as much ('a team of 50' -> 'a team of 50 in EMEA')."""
    (n_new, neg_new), (n_old, neg_old) = _quals(new_ask), _quals(saved_ask)
    if neg_new != neg_old:
        return False
    return n_old <= n_new if saved_answer == "no" else n_new <= n_old


def theme_fits(new_ask, saved_ask, saved_answer):
    """Same requirement theme, and quals_fit."""
    th = theme(new_ask)
    return bool(th) and th == theme(saved_ask) and quals_fit(new_ask, saved_ask, saved_answer)


def _connect(path=None):
    path = path or bank()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(path), timeout=5)
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS answers (key TEXT PRIMARY KEY, ask TEXT NOT NULL, answer TEXT NOT NULL, wording TEXT NOT NULL DEFAULT '',
                      asked INTEGER NOT NULL DEFAULT 1, created TEXT NOT NULL, last_used TEXT NOT NULL)""")
        db.commit()
    except Exception:
        db.close()                                         # never leave the file locked for the life of the process
        raise
    return db


def _db():
    """The bank, ready. A file that is not a database is set aside (answer_bank.damaged-<time>.db) and a new bank is started."""
    try:
        return _connect()
    except sqlite3.DatabaseError as e:
        code = getattr(e, "sqlite_errorcode", 0) & 0xFF
        if code not in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
            raise
        aside = bank().with_name(f"answer_bank.damaged-{datetime.now():%Y%m%d-%H%M%S}.db")
        try:
            bank().replace(aside)
        except OSError:
            raise e
        errlog.warn("answer_bank.db could not be read", e, f"Set aside as {aside.name}; a new, empty bank was started.")
        from jf.core import safefile
        safefile.NOTICES.append({"kind": "answers_set_aside", "name": aside.name})        # B11 (audit 20): the page says so once, until OK
        return _connect()


def lookup(ask):
    """The saved answer for this question: {ask, answer, wording, exact[, theme]}. exact = the same words; otherwise it is only an offer
    (the page shows the question you answered and waits for a press): first a near match in words, else the newest answer on the same
    requirement theme (theme_fits). A Skip is not an answer. None when nothing fits or the bank is unreadable."""
    mine = set(_norm(ask))
    if not mine:
        return None
    try:
        db = _db()
        try:
            rows = db.execute("SELECT key, ask, answer, wording FROM answers WHERE answer != 'skip' ORDER BY last_used DESC, rowid DESC").fetchall()
        finally:
            db.close()
    except sqlite3.Error as e:
        errlog.warn("reading answer_bank.db", e, "Questions are asked again.")
        return None
    best, score = None, 0.0
    for key, a, answer, wording in rows:
        theirs = set(key.split())
        if theirs == mine:
            return {"ask": a, "answer": answer, "wording": wording, "exact": True}
        shared = len(mine & theirs)
        if not shared or not quals_fit(ask, a, answer):      # 'budgets over 1 million' is not offered for 'over 50 million', 'with' not for 'without'
            continue
        s = shared / len(mine | theirs)
        if s > score and (s >= 0.6 or (shared >= 3 and shared / min(len(mine), len(theirs)) >= 0.8)):
            best, score = {"ask": a, "answer": answer, "wording": wording, "exact": False}, s
    if best is None and THEMES_ON:
        for key, a, answer, wording in rows:                 # newest first
            if theme_fits(ask, a, answer):
                return {"ask": a, "answer": answer, "wording": wording, "exact": False, "theme": theme(ask)}
    return best


def save(ask, answer, wording="", count=True):
    """Keep (or change) one answer. Asking again with the same words updates it; an empty wording keeps the old one; a Skip never replaces a real answer.
    count=False (build re-saving what the panel already saved) does not add to 'times asked', so each press counts once."""
    answer = str(answer or "").lower()
    ask = str(ask or "")
    if answer not in ANSWERS or not _key(ask):
        return False
    wording = re.sub(r"\s+", " ", str(wording or "")).strip()[:400]
    now = datetime.now().isoformat(timespec="seconds")
    try:
        db = _db()
        try:
            with db:
                old = db.execute("SELECT answer, wording FROM answers WHERE key = ?", (_key(ask),)).fetchone()
                if old and answer == "skip" and old[0] != "skip":
                    db.execute("UPDATE answers SET last_used = ? WHERE key = ?", (now, _key(ask)))
                    return True
                # an empty wording with a yes / similar is a deliberate clear (the panel starts the box with the saved wording of the SAME question,
                # so keeping the old one here would bring back wording the person removed, e.g. an AI phrase saved by an earlier version)
                if answer in ("no", "skip"):
                    wording = ""
                db.execute("""INSERT INTO answers (key, ask, answer, wording, asked, created, last_used) VALUES (?, ?, ?, ?, 1, ?, ?)
                              ON CONFLICT(key) DO UPDATE SET answer = excluded.answer, wording = excluded.wording, asked = asked + ?, last_used = excluded.last_used""",
                           (_key(ask), ask[:200], answer, wording, now, now, 1 if count else 0))
        finally:
            db.close()
    except sqlite3.Error as e:
        errlog.warn("saving an answer in answer_bank.db", e, "The answer was not kept.")
        return False
    return True


def forget(ask, keep=None):
    try:
        db = _db()
        try:
            with db:
                if keep is not None:
                    db.execute("BEGIN IMMEDIATE")
                    row = db.execute("SELECT key, ask, answer, wording, asked, created, last_used FROM answers WHERE key = ?", (_key(ask),)).fetchone()
                    if row is not None:
                        keep(row)
                db.execute("DELETE FROM answers WHERE key = ?", (_key(ask),))
        finally:
            db.close()
    except (sqlite3.Error, OSError) as e:
        errlog.warn("deleting an answer from answer_bank.db", e)
        return False
    return True


def restore_answer(path, row, restore=True):
    """Restore the exact saved answer, or revert a restore only while that same row is unchanged."""
    db = _connect(path)
    fields = "key, ask, answer, wording, asked, created, last_used"
    try:
        with db:
            if restore:
                return bool(db.execute(f"INSERT OR IGNORE INTO answers ({fields}) VALUES (?, ?, ?, ?, ?, ?, ?)", row).rowcount)
            return bool(db.execute("DELETE FROM answers WHERE key = ? AND ask = ? AND answer = ? AND wording = ? AND asked = ? AND created = ? AND last_used = ?", row).rowcount)
    finally:
        db.close()


def everything():
    try:
        db = _db()
        try:
            return [{"ask": a, "answer": b, "wording": c, "asked": d, "last_used": e}
                    for a, b, c, d, e in db.execute("SELECT ask, answer, wording, asked, last_used FROM answers ORDER BY last_used DESC")]
        finally:
            db.close()
    except sqlite3.Error as e:
        errlog.warn("reading answer_bank.db", e)
        return []


def must_summary(job_key):
    """For the job card: {musts, no, yes} from the cached essence of that job and the saved answers, or None (no essence yet, nothing answered)."""
    if not ENABLED:
        return None
    entry = pstate.load_state(CACHE, {}).get(job_key)
    if not entry:
        return None
    musts = [i for i in entry.get("items", []) if i.get("must")]
    answers = [a if a and a["exact"] else None for a in (lookup(i["ask"]) for i in musts)]    # an offer you have not pressed is not your answer
    no = sum(1 for a in answers if a and a["answer"] == "no")
    yes = sum(1 for a in answers if a and a["answer"] in ("yes", "similar"))
    return {"musts": len(musts), "no": no, "yes": yes} if musts and (no or yes) else None


# --------------------------------------------------------------------------------------------------- the AI (advert only)
AI_SEED = 7                                                  # a fixed seed + temperature 0 so the same advert gives the same questions (18 Nov stability test)


def _ask_ai(cfg, prompt, temperature=0.0):
    from jf import ai        # the ONE way to the local AI: it refuses an address that is not on this PC before any request (R.2 M5)
    c = cfg.get("ollama") or {}
    model = c.get("tailor_model") or c.get("model", "")      # ollama > tailor_model in config.json
    return ai.ask_local(cfg, [{"role": "user", "content": prompt}], model=model, temperature=temperature, seed=AI_SEED, extra_timeout=60)


NO_AI = ("No AI is set up, so this advert is not read for you. Answer the common questions instead: they need no AI and your own answers go into the CV.")


def cloud_info(cfg):
    """The connected cloud service as the page names it: {label, cost}. It is the one chosen on the Cloud AI card, else Claude (the Claude card's key)."""
    from jf.ai import providers as ai_providers
    s = ai_providers.setting_from_cfg(cfg)
    return {"label": s.get("label") or "your cloud AI", "cost": ai_providers.cost_phrase(s)}


CLOUD_ONLY = ("The AI on this computer is off. You can have this advert read by your cloud AI instead (it asks you first), or answer the common questions: "
              "they need no AI and your own answers go into the CV.")


def local_ai_off(cfg):
    """True when the person has turned the AI off (ai.mode none) or the local AI off with no local mode chosen. An unconfigured profile is not off."""
    ai = (cfg or {}).get("ai") if isinstance((cfg or {}).get("ai"), dict) else {}
    ol = (cfg or {}).get("ollama") if isinstance((cfg or {}).get("ollama"), dict) else {}
    mode = ai.get("mode")
    return mode == "none" or (ol.get("enabled") is False and mode not in ("local", "private", "cloud"))


def local_ai_off_hard(cfg):
    """The person chose no AI at all (ai.mode none): nothing is offered, local or cloud (R45-7)."""
    return ((cfg or {}).get("ai") or {}).get("mode") == "none" if isinstance((cfg or {}).get("ai"), dict) else False


def local_ai_unused(cfg):
    """R56-1: the person connected a cloud AI (ai.mode cloud) and the AI on this PC is off or not chosen: Tailor does not try the local AI first, it offers the cloud one."""
    ai = (cfg or {}).get("ai") if isinstance((cfg or {}).get("ai"), dict) else {}
    ol = (cfg or {}).get("ollama") if isinstance((cfg or {}).get("ollama"), dict) else {}
    return ai.get("mode") == "cloud" and ol.get("enabled") is not True


def _busy(e):
    """R56-10: a 'busy' answer (HTTP 429) is not a missing connection."""
    return getattr(e, "status_code", None) == 429 or "rate" in type(e).__name__.lower()


def cloud_key(cfg):
    """The key of the ONE connected cloud AI (ai.cloud, else the older Claude setting); '' when none is stored."""
    from jf.ai import providers as ai_providers
    setting = ai_providers.setting_from_cfg(cfg)
    return ai_providers.load_key(setting["secret"]) or (claude_key() if setting.get("provider") == "claude" else "")


def claude_key():
    from jf.ai import providers as ai_providers
    return ai_providers.load_key(VAULT)                # the secrets store's public load(); '' with no Windows or no key


def _ask_claude(cfg, prompt, temperature=0.2):
    """The connected cloud AI (the one provider setting: ai.cloud, else Claude) with your own key. Only `prompt` leaves the PC: the advert's title, employer and text."""
    # No temperature: claude-haiku-5-5 answers HTTP 400 "temperature is deprecated for this model" (found by the first real call, 18 Nov 2026).
    from jf.cv import manager  # noqa: F401  (registers the CV reader, so the never-send list is never empty; reviewer items 33/43)
    from jf.ai import providers as ai_providers          # the ONE way to a cloud AI: it refuses a prompt that holds your CV lines or name BEFORE any network call (18 Nov 2026, D-04)
    setting = ai_providers.setting_from_cfg(cfg)
    key = cloud_key(cfg)
    if not key:
        raise RuntimeError("no key is stored for the cloud AI (Settings > Connections)")
    return ai_providers.ask_cloud_checked(setting, prompt, cfg, key, timeout=90, task="tailor")     # advert only: no consent token, so the CV check always applies


def _json_of(text):
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b < a:
        raise ValueError("no JSON in the answer")
    return json.loads(text[a:b + 1])


LEAD = re.compile(r"^(?:(?:have|do|did|are|can|could)\s+you\s+(?:ever\s+)?(?:have\s+|had\s+)?(?:experience\s+(?:in|of|with)\s+)?)", re.I)


def clean_items(data):
    """The AI's answer -> [{ask, must, their_words}], at most MAX_ITEMS, nothing empty, repeated or soft ('communicated effectively')."""
    out, seen = [], set()
    for it in (data.get("items") if isinstance(data, dict) else None) or []:
        if not isinstance(it, dict):
            continue
        ask = LEAD.sub("", re.sub(r"\s+", " ", str(it.get("ask") or "")).strip().rstrip("?.")).strip()[:140]
        k = _key(ask)
        if len(ask) < 6 or not k or k in seen or SOFT.search(ask):
            continue
        seen.add(k)
        out.append({"ask": ask, "must": it.get("must") is not False, "their_words": re.sub(r"\s+", " ", str(it.get("their_words") or "")).strip()[:80]})
    out.sort(key=lambda x: not x["must"])
    return out[:MAX_ITEMS]


def _plain(text):
    return " ".join(re.sub(r"[^\w]+", " ", str(text or "").lower()).split())


MUST_SHARE_CAP = 0.9

# 'They insist on this' comes from the ADVERT'S OWN WORDS, never from the AI (stage A, 18 Nov 2026: the local AI marked 98% of items as
# must on 12 Nov's prompt and 0% on the next one; neither says anything). An item is found in the advert by its word-for-word quote (or, with
# no quote, by the line that shares most of its content words). It is a must when its sentence says so (required, essential, must, you will,
# responsible for ...) or it stands under a heading such as Responsibilities, Requirements, Qualifications, About you; it is NOT when its
# sentence or heading says preferred, ideally, a plus, bonus, nice to have, desirable - or when it cannot be found in the advert at all.
NICE_HEAD = re.compile(r"(?i)^\W*(?:nice.to.haves?|preferred|desirable|desired|bonus|good to have|a plus|pluses|plus points|ideally|advantageous|"
                       r"meriterande|det är (?:ett )?plus|extra credit)")
OFF_HEAD = re.compile(r"(?i)^\W*(?:benefits|perks|what we offer|what .{0,24} offer|why |about (?!you\b|the role|the job|the position)|our |who we are|"
                      r"company description|equal opportunit|how to apply|practical details|additional information|compensation|salary|vi erbjuder|"
                      r"om oss|om företaget|ansökan|varför|du får|join us|learn more|reasonable accommodation|accommodations|your privacy|show more)")
NEED_HEAD = re.compile(r"(?i)\b(?:responsibilit\w*|duties|functions|requirements?|required|essential|qualifications?|must.haves?|role|"
                       r"about the (?:job|position)|what you|work you|you will|you.ll|you have|you need|day.to.day|your day|mission|"
                       r"opportunity for you|to excel|to be successful|who you are|looking for|about you|you bring|critically|profile|experience|"
                       r"skills|attributes|education|job description|arbetsuppgifter|rollen|om tjänsten|ditt uppdrag|ansvarsområden|kvalifikationer|"
                       r"vi söker|vi ser att du|din profil|om dig|vem är du|krav|skallkrav|erfarenhet)\b")
NICE_WORDS = re.compile(r"(?i)\b(?:preferred|preferably|ideally|a plus|bonus|nice to have|desirable|desired but|advantage|advantageous|beneficial|"
                        r"would be (?:great|helpful|an? )|not required|not essential|optional|meriterande|gärna|ett plus)\b")
MUST_WORDS = re.compile(r"(?i)\b(?:required|require[sd]?|requirements?|essential|must|mandatory|minimum|at least|need(?:s|ed)? to|you will|you.ll|"
                        r"will be (?:responsible|expected|accountable)|responsible for|responsibilit\w+|accountable for|expected to|critical(?:ly)?|"
                        r"krav|måste|ska|skall|ansvarar|ansvara|du kommer)\b")


def _sections(lines):
    """For every line of an advert: 'need', 'nice', 'off' or '' (no heading above it yet), from the short heading lines."""
    out, now = [], ""
    for line in lines:
        t = line.strip()
        w = [x for x in t.split() if x[:1].isalpha()]
        if w and len(t) < 70 and t[-1:] not in ".;,":
            # a heading for certain: ends with a colon, or up to 8 words in Title Case / CAPITALS. A plain line of up to 4 words may be a
            # heading or a bullet ('SaaS sales experience'): it can open any section except that it never ends a 'nice' one as 'need'.
            strong = t.endswith(":") or (len(w) <= 8 and sum(1 for x in w if x[0].isupper()) / len(w) >= 0.6)
            if strong or len(w) <= 4:
                new = "nice" if NICE_HEAD.search(t) else "off" if OFF_HEAD.search(t) else "need" if NEED_HEAD.search(t) else now
                now = now if (new == "need" and now == "nice" and not strong) else new
        out.append(now)
    return out


def _advert_requirement_status(items, advert):
    """Match each item to its clause in the advert. The AI's own flag is not read."""
    lines = [x for x in str(advert or "").splitlines() if x.strip()]
    sect = _sections(lines)
    plains = [" " + _plain(x) + " " for x in lines]
    words = [_content(x) for x in lines]
    clauses = {}
    out = []
    for i in items:
        q, n = _plain(i.get("their_words")), None
        if q:
            hits = [k for k, p in enumerate(plains) if " " + q + " " in p]
            n = next((k for k in hits if sect[k] in ("need", "nice")), hits[0] if hits else None)
        want = _content(i.get("ask"))
        if n is None and len(want) >= 2:
            best = max(range(len(lines)), key=lambda k: len(want & words[k]), default=None)
            if best is not None and len(want & words[best]) >= 2 and len(want & words[best]) / len(want) >= 0.5:
                n = best
        if n is None:
            out.append("")
            continue
        if n not in clauses:
            clauses[n] = list(negation.requirement_clauses(lines[n])) or [(lines[n], "")]
        parts = clauses[n]
        quoted = [(s, status) for s, status in parts if q and " " + q + " " in " " + _plain(s) + " "]
        clause, status = max(quoted or parts, key=lambda part: len(want & _content(part[0])))
        if not status and not NICE_WORDS.search(clause) and (MUST_WORDS.search(clause) or sect[n] == "need"):
            status = "inferred"
        out.append(status)
    return out


def must_from_advert(items, advert):
    """Whether the advert makes each item mandatory."""
    return [status in ("required", "inferred") for status in _advert_requirement_status(items, advert)]


def finish_items(items, advert):
    """18 Nov benchmark (24 real adverts): only 74% of 'their_words' were in the advert (0 of 8 on four adverts) and 98% of items were 'must'.
    A quote that is not in the advert word for word is blanked (never shown as the advert's words). 'must' is set from the advert's own words
    (must_from_advert), must-haves first. When more than 90% are mandatory, only explicit requirements keep the flag. `advert` with its line breaks
    finds headings; a flat text still works by clause."""
    adv = " " + _plain(advert) + " "
    out = []
    for i in items:
        q = _plain(i.get("their_words"))
        out.append(dict(i, their_words=i["their_words"] if q and " " + q + " " in adv else ""))
    labelled = [(i, s) for i, s in zip(out, _advert_requirement_status(out, advert)) if s != "not_required"]
    too_many = bool(labelled) and sum(s in ("required", "inferred") for _, s in labelled) / len(labelled) > MUST_SHARE_CAP
    ordered = [dict(i, must=s == "required" or (s == "inferred" and not too_many)) for i, s in labelled]
    return sorted(ordered, key=lambda i: not i["must"])


_CV_TOKENS = {}


def _cv_tokens(path):
    k = (str(path), path.stat().st_mtime_ns)
    if k not in _CV_TOKENS:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
        _CV_TOKENS.clear()
        _CV_TOKENS[k] = set(_norm(" ".join(_text(p) for p in PARA.findall(xml))))
    return _CV_TOKENS[k]


def coverage(items):
    """{'cvs/<file>.docx': how many of this advert's items the CV already says} for every Word CV in the cvs folder: an item counts when 60% of its
    content words are in that CV. Used to default the base CV of a new tailored CV to the one that already covers more of the advert (benchmark, 24 adverts:
    the word-count recommender agreed with this on 4 of 12 jobs where one CV covered more)."""
    out = {}
    folder = paths.P("cvs")
    for f in sorted(folder.glob("*.docx")) if folder.is_dir() else []:
        try:
            toks = _cv_tokens(f)
        except (OSError, KeyError, zipfile.BadZipFile) as e:
            errlog.warn(f"Tailor CV could not read {f.name} to count what it covers", e, "That CV is not counted.")
            continue
        out["cvs/" + f.name] = sum(1 for i in items if (lambda w: w and len(w & toks) / len(w) >= 0.6)(set(_norm(i["ask"]))))
    return out


def recommend_cv(items, labels=None):
    """Which Word CV already says more of this advert's requirements (17 Nov 2026: 'which CV should I send?').
    -> {'pick': file or None, 'why': 'says 5 of this advert's 9 requirements; Telecom says 3', 'tie': bool}. A tie (or fewer than two CVs)
    gives pick None and tie True: the caller then keeps the word-count recommender's pick (cvs.recommend). `labels` = {file: name shown}.
    Fewer than two Word CVs also sets 'few': True, so the page does not say 'your CVs say about the same' when one of them is a PDF
    that was never counted (P0 review, 18 Nov)."""
    cover = coverage(items)
    labels = labels or {}
    nm = lambda f: labels.get(f) or f.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    if len(cover) < 2:
        return {"pick": None, "why": "", "tie": True, "few": True}
    ranked = sorted(cover.items(), key=lambda kv: (-kv[1], kv[0]))
    (best, n), (second, m) = ranked[0], ranked[1]
    if n == m:
        return {"pick": None, "why": "", "tie": True}
    rest = "; ".join(f"{nm(f)} says {c}" for f, c in ranked[1:])
    return {"pick": best, "why": f"says {n} of this advert's {len(items)} requirements; {rest}", "tie": False}


def cached_items(job):
    """The kept reading of this advert (state/tailor_essence.json) when it is still the same advert, else None. Reads only: no AI, nothing written (S74 'get')."""
    advert = (job.get("description") or job.get("advert") or "")
    h = hashlib.sha1((job.get("title", "") + advert[:6000]).encode("utf-8")).hexdigest()
    got = pstate.load_state(CACHE, {}).get(job.get("key")) or {}
    lined = job.get("advert") if "\n" in (job.get("advert") or "") else advert
    return finish_items(got["items"], lined) if got.get("h") == h and got.get("items") else None


def essence_prompt(job):
    """The request that asks an AI to pick out the essence of ONE advert: the advert's title, employer and text, and the format asked for. Nothing of the person's."""
    advert = (job.get("description") or job.get("advert") or "")
    return (f"JOB ADVERT\nTitle: {job.get('title', '')}\nEmployer: {job.get('employer', '')}\nAdvert: {advert[:6000]}\n\n"
              f"Pick out the ESSENCE of this advert: the {MAX_ITEMS - 4} to {MAX_ITEMS} things the employer most wants from the person, most important first. "
              "Skip company boilerplate, benefits and anything generic. Write every item in English, whatever language the advert is in. "
              "Give the items in the order the advert lists them. Answer ONLY with JSON:\n"
              '{"items": [{"ask": "<what the person must have done or know, as a short plain phrase that completes \'Have you ...\' and starts with a past participle '
              'such as led, sold, negotiated, built, managed, run; at most 14 words; keep it general: do not copy the advert\'s team sizes, numbers or place lists>", '
              '"must": true only when the advert says it is required, essential or a responsibility; false when it says preferred, ideally, a plus or bonus, '
              '"their_words": "<2 to 6 words copied EXACTLY, letter for letter, from the advert (in its own language); an empty string if you cannot copy them exactly>"}]}')


def paste_mode(cfg):
    """AI.1 / S81: the person chose to use their own Claude or ChatGPT app by copy and paste. Nothing is asked of any AI from here, and no cloud key is used or offered."""
    return isinstance((cfg or {}).get("ai"), dict) and cfg["ai"].get("mode") == "paste"


def _paste_step(cfg, job, lined, pasted):
    """The paste route for one advert: {'paste': request} while no answer is in, the items once the answer is read, or {'paste': request, 'paste_error': plain line} for an
    answer the reader cannot use (nothing is kept). A request holding CV or profile lines is not shown (no yes lifts that). jf/ai/paste.py holds every rule."""
    from jf.ai import paste
    from jf.cv import manager  # noqa: F401  (registers the CV reader, so the never-send list is never empty)
    try:
        req = paste.prepare(cfg, "tailor", essence_prompt(job))
    except paste.PasteRefused as e:
        return {"error": str(e), "common": True, "can_claude": False, "claude_possible": False}
    if pasted is None:
        return {"paste": req}
    try:
        return paste.accept(pasted, lambda text: finish_items(clean_items(_json_of(text)), lined), cfg)
    except paste.PasteRefused as e:
        return {"paste": req, "paste_error": str(e)}


def essence(cfg, job, use_claude=False, pasted=None):
    """{'items': [{ask, must, their_words, saved}], 'cover': {cv file: items it covers}} for one job, or {'error', 'can_claude'}. Kept per advert.
    use_claude = ask Claude instead of the local AI. In paste mode (ai.mode "paste") no AI is asked: the result is {'paste': request} until `pasted` (the person's own app's answer) is given."""
    advert = (job.get("description") or job.get("advert") or "")
    if len(advert) < 400:
        return {"error": "only the title or a short extract of this advert is known: open it, save it with Add a job and try after the next search"}
    lined = job.get("advert") if "\n" in (job.get("advert") or "") else advert      # the copy that kept its line breaks: headings can be found in it
    h = hashlib.sha1((job.get("title", "") + advert[:6000]).encode("utf-8")).hexdigest()
    cache = pstate.load_state(CACHE, {})
    items = (cache.get(job.get("key")) or {}).get("items") if (cache.get(job.get("key")) or {}).get("h") == h else None
    pasting = paste_mode(cfg)
    if pasting:
        use_claude = False                                 # the cloud key is never used while the person has chosen their own app
    if use_claude:
        items = None                                      # the person asked for Claude's reading: a kept reading by the local AI is not an answer to that
    if not items and pasting:
        got = _paste_step(cfg, job, lined, pasted)
        if isinstance(got, dict):
            return got
        items = got
        cache[job.get("key")] = {"h": h, "items": items, "at": datetime.now().isoformat(timespec="seconds")}
        try:
            pstate.save_state(CACHE, dict(list(cache.items())[-200:]))
        except OSError as e:
            errlog.warn("could not save state\tailor_essence.json", e, "The advert is read again next time.")
    if not items and local_ai_off(cfg):                        # R45-7: AI off means nothing is asked of any AI, local or cloud
        from jf import i18n
        lg = i18n.language(cfg)
        return {"error": i18n.t("tlp.no_ai_1", lg) + " " + i18n.t("tlp.no_ai_2", lg), "common": True, "can_claude": False, "claude_possible": False}
    if not items and not use_claude and local_ai_unused(cfg) and cloud_key(cfg):
        return {"error": CLOUD_ONLY, "common": True, "can_claude": True, "claude_possible": True, "cloud_first": True, "cloud": cloud_info(cfg)}
    if not items:
        prompt = essence_prompt(job)
        try:
            items = finish_items(clean_items(_json_of((_ask_claude if use_claude else _ask_ai)(cfg, prompt))), lined)
        except Exception as e:                 # noqa: BLE001
            who = "the cloud AI" if use_claude else "the local AI"
            if isinstance(e, ValueError) and str(e).startswith("Nothing was sent"):          # the privacy check said no: say so in its own words
                return {"error": str(e), "can_claude": False, "claude_possible": False}
            errlog.warn("reading an advert for Tailor CV with " + who, e, "The panel tells the user in plain words.")
            if isinstance(e, (ValueError, KeyError, TypeError)):          # an answer came but could not be read (bad JSON): not a missing AI
                msg, common = f"{who} did not give a usable answer. Try again, or answer the common questions instead.", True
            elif use_claude and isinstance(e, RuntimeError) and str(e).startswith("no key"):
                msg, common = "No key is stored for the cloud AI. Add one under Settings > Connections, or answer the common questions instead.", True
            elif use_claude and isinstance(e, PermissionError):
                msg, common = "The cloud AI is switched off. Turn it on under Settings > AI help, or answer the common questions instead.", True
            elif use_claude and _busy(e):
                msg, common = "Your cloud AI asks Job Finder to wait. Try again in a minute, or answer the common questions instead.", True
            elif use_claude:
                msg, common = "The cloud AI could not be reached just now. Check your connection and key (Settings > Connections), try again, or answer the common questions instead.", True
            else:                                   # no AI on this PC, not running, or no model chosen: say what to do, never an exception name (R11-3)
                msg = ("The local AI (Ollama) is not running or not set up, so this advert cannot be read for you. Start Ollama and try again, "
                       "or answer the common questions instead: they need no AI and your own answers go into the CV.")
                common = True
            offer = (not use_claude) and bool(cloud_key(cfg))
            return dict({"error": msg, "common": common, "can_claude": offer, "claude_possible": not use_claude}, **({"cloud": cloud_info(cfg)} if offer else {}))
        if not items:
            return {"error": "the AI found nothing to ask about in this advert"}
        cache[job.get("key")] = {"h": h, "items": items, "at": datetime.now().isoformat(timespec="seconds")}
        try:
            pstate.save_state(CACHE, dict(list(cache.items())[-200:]))
        except OSError as e:
            errlog.warn("could not save state\\tailor_essence.json", e, "The advert is read again next time.")
    items = finish_items(items, lined)                       # also for an essence kept before 18 Nov
    offer = (not use_claude) and not pasting and not local_ai_off_hard(cfg) and bool(cloud_key(cfg))
    return dict({"items": [dict(i, saved=lookup(i["ask"])) for i in items], "cover": coverage(items), "can_claude": offer}, **({"cloud": cloud_info(cfg)} if offer else {}))      # option A: Claude is offered whenever a key is saved, never used by itself


# ----------------------------------------------------------------------------------------------------------- the CV
PARA = re.compile(r"<w:p[ >].*?</w:p>", re.S)
BAD_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def _text(p):
    return html.unescape("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p)))


def _clean(text):
    return re.sub(r"\s+", " ", BAD_XML.sub("", str(text or ""))).strip()


def _with_text(p, text):
    """The paragraph with its words replaced, keeping its first run's formatting (the CV's own paragraphs are one run each)."""
    esc = html.escape(_clean(text), quote=False)
    done = []

    def one(m):
        if not done:
            done.append(1)
            return f'<w:t xml:space="preserve">{esc}</w:t>'
        return '<w:t xml:space="preserve"></w:t>'
    out = re.sub(r"<w:t(?:\s[^>]*)?>[^<]*</w:t>", one, p)
    if not done:                                           # an empty paragraph: put the words in a run of its own
        out = out.replace("</w:p>", f'<w:r><w:t xml:space="preserve">{esc}</w:t></w:r></w:p>')
    return out


def _content(text):
    return {w for w in _norm(text) if w not in GENERIC and len(w) > 2}


# The headings a CV usually has, in English and Swedish, in any capitals: the summary headings (where the Tailor's lines go) and the other usual section headings (where they stop).
SUMMARY_HEADINGS = frozenset(("EXECUTIVE PROFILE", "PROFILE", "PROFESSIONAL PROFILE", "SUMMARY", "PERSONAL PROFILE", "PROFIL", "PERSONLIG PROFIL", "PROFESSIONELL PROFIL", "YRKESPROFIL", "SAMMANFATTNING", "OM MIG"))
OTHER_HEADINGS = frozenset(("EXPERIENCE", "WORK EXPERIENCE", "EDUCATION", "SKILLS", "LANGUAGES", "REFERENCES", "ERFARENHET", "ARBETSLIVSERFARENHET", "YRKESERFARENHET", "ARBETSERFARENHET",
                            "UTBILDNING", "KOMPETENSER", "KOMPETENS", "FÄRDIGHETER", "SPRÅK", "REFERENSER"))


# The fixed lead-in of the one added line, by the language of the CV (B8, audit 18): a Swedish CV (its profile heading is a Swedish word) gets a Swedish label.
# The same table is repeated in jf/evidence/check.py FIXED_LABELS and jf/cv/pdf.py fact_check (a test keeps the three equal).
RELEVANT_LABELS = {"en": "Relevant to this role:", "sv": "Relevant f\u00f6r den h\u00e4r rollen:"}
SWEDISH_SUMMARY_HEADINGS = frozenset(("PROFIL", "PERSONLIG PROFIL", "PROFESSIONELL PROFIL", "YRKESPROFIL", "SAMMANFATTNING", "OM MIG"))


def relevant_label(profile_heading):
    return RELEVANT_LABELS["sv" if str(profile_heading or "").strip().upper() in SWEDISH_SUMMARY_HEADINGS else "en"]


def _is_heading(text):
    t = text.strip()
    return (2 < len(t) <= 40 and t == t.upper() and any(c.isalpha() for c in t)) or t.upper() in SUMMARY_HEADINGS or t.upper() in OTHER_HEADINGS


def _unique(path):
    if not path.exists():
        return path
    for n in range(2, 100):
        p = path.with_name(f"{path.stem} ({n}){path.suffix}")
        if not p.exists():
            return p
    return path.with_name(f"{path.stem} ({datetime.now():%H%M%S}){path.suffix}")


def provenance(base, out, wordings, extra=(), label=None):
    """The honesty gate (INVESTIGATION-CV-TAILORING, items 1-2): every paragraph of the new CV is either a paragraph of the base CV, unchanged
    (they may move, none may be reworded or lost), or the ONE fixed line 'Relevant to this role: ...' made only of the person's own wordings.
    -> a list of plain problems; empty = the new CV only says what the CV and the person's words say."""
    from collections import Counter
    b, o = Counter(base), Counter(out)
    problems = [f"a line of your CV would be changed or lost: '{t[:60]}'" for t in (b - o).elements() if t.strip()]
    joined = "; ".join(w.rstrip(".;") for w in wordings) + "."
    labels = [label] if label else list(RELEVANT_LABELS.values())
    allowed = Counter([lb + " " + joined for lb in labels]) if wordings else Counter()
    allowed.update(x for x in extra if x)           # the person's own confirmed bridge line (S12 E18): one fixed extra line, passed in by the build, never taken from the page
    problems += [f"a line that is not from your CV or your own words would be added: '{t[:60]}'" for t in ((o - b) - allowed).elements() if t.strip()]
    return problems


TEXT_CV = (".txt", ".pdf")
_CT = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
       '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
       '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
         '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')


def _text_cv_parts(base):
    """A .txt or .pdf CV as the parts of a plain Word file: one paragraph per line of the CV's own text, nothing reworded (U-13).
    -> (document.xml text, part names, other parts) or None when no text could be read (a scanned PDF, an empty file)."""
    from jf.matching import read_cv
    text = read_cv({"cv_file": str(base.relative_to(paths.profile_dir())).replace("\\", "/")})[0]
    lines = [_clean(ln) for ln in str(text or "").splitlines()]
    lines = [ln for ln in lines if ln]
    if not lines:
        return None
    body = "".join('<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % html.escape(ln, quote=False) for ln in lines)
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f'<w:body>{body}<w:sectPr/></w:body></w:document>')
    blobs = {"[Content_Types].xml": _CT.encode("utf-8"), "_rels/.rels": _RELS.encode("utf-8")}
    return xml, ["[Content_Types].xml", "_rels/.rels", "word/document.xml"], blobs


def _write_sources(out, answers, line, bridge=None):
    """Keep the wording and its origin beside the built CV for the later file review."""
    sentences = [{"text": bridge["text"], "source": "you", "statement": bridge["id"]}] if bridge else []
    answer_sources = [{"text": a["wording"], "source": a["wording_source"]} for a in answers] if line else []
    if line:
        source = "typed" if all(part["source"] == "typed" for part in answer_sources) else "you"
        sentences.append({"text": line, "source": source})
    rec = {"made_by": "tailor", "typed": [part["text"] for part in answer_sources], "answer_sources": answer_sources,
           "sentences": sentences, "bridge": bridge["text"] if bridge else ""}
    try:
        import os
        target = out.with_suffix(".sources.json")
        tmp = target.with_name(f"{target.name}.{os.getpid()}.tmp")       # B8 (audit 20): through a temporary file, so a stop never leaves a cut-off record
        tmp.write_text(json.dumps(rec, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(target)
    except OSError:
        pass


def _bridge_source_for(job):
    """The confirmed bridge statement for this job, read from the person's saved experience."""
    try:
        from jf import bank as _bank
        from jf.evidence import angles as _angles
        key = str((job or {}).get("key") or "")
        angles = _angles.Angles()
        chosen = angles.chosen_for(key) if key else ""
        if not chosen:
            return None
        path = paths.P("evidence", "bank.json")
        return angles.bridge_statement(chosen, _bank.load(path) if path.exists() else _bank.new())
    except Exception as e:      # noqa: BLE001 - no bridge line is the safe answer
        errlog.record("reading the bridge line for the CV", e)
        return None


def build(cfg, job, base_file, answers, now=None, use_bridge=True, dry=False):
    """-> {'file', 'name', 'b64', 'changes', 'preview'} or {'error': ...}. `answers` = [{ask, answer, wording, their_words}]. `use_bridge`: add the job's confirmed bridge line under the profile (the person can leave it off)."""
    from jf import i18n
    _lg = i18n.language(cfg)
    folder = paths.P("cvs").resolve()
    base = paths.P(str(base_file or "")).resolve()
    if base.parent != folder or base.suffix.lower() not in (".docx",) + TEXT_CV or not base.is_file():
        return {"error": "the base CV must be a Word, PDF or text file in the cvs folder"}
    clean = []
    for a in answers or []:
        if isinstance(a, dict) and str(a.get("answer", "")).lower() in ANSWERS:
            source = a.get("wording_source")
            clean.append({"ask": str(a.get("ask") or ""), "answer": str(a["answer"]).lower(), "wording": _clean(a.get("wording")),
                          "their_words": str(a.get("their_words") or ""), "wording_source": source if source in ANSWER_SOURCES else "typed"})
    yes = [a for a in clean if a["answer"] == "yes"]
    sim = [a for a in clean if a["answer"] == "similar"]
    for a in clean:
        save(a["ask"], a["answer"], a["wording"], count=False)            # a bank that cannot be written never stops the build (save() logs it)
    if base.suffix.lower() in TEXT_CV:
        parts = _text_cv_parts(base)
        if not parts:
            return {"error": "no text could be read from that CV (a scanned PDF?): add a Word (.docx) version in Settings > CVs"}
        xml, names, blobs = parts
    else:
        with zipfile.ZipFile(base) as z:
            xml = z.read("word/document.xml").decode("utf-8")
            names = z.namelist()
            blobs = {n: z.read(n) for n in names if n != "word/document.xml"}
    spans = [(m.start(), m.end()) for m in PARA.finditer(xml)]
    if not spans:
        return {"error": "no paragraphs found in that CV"}
    paras = [xml[a:b] for a, b in spans]
    gaps = [xml[spans[i][1]:spans[i + 1][0]] for i in range(len(spans) - 1)]
    head, tail = xml[:spans[0][0]], xml[spans[-1][1]:]
    texts = [_text(p) for p in paras]
    base_texts = list(texts)                                 # for the provenance gate below
    changes, shown = [], []
    included = [a for a in clean if a["answer"] in ("yes", "similar") and a["wording"]][:MAX_STRENGTHS]     # in question order: the first six
    strengths = [a["wording"] for a in included]
    wanted = set()
    for a in yes + sim:
        wanted |= _content(a["ask"]) | _content(a["wording"]) | _content(a["their_words"])

    # 0. the person's own bridge line (confirmed, S12 E18): ONE line right under the summary
    bridge_source = _bridge_source_for(job) if use_bridge else None
    bridge = bridge_source["text"] if bridge_source else ""
    i = next((k for k, t in enumerate(texts) if t.strip().upper() in SUMMARY_HEADINGS), None)
    if bridge and i is not None and i + 1 < len(paras):
        j = i + 2
        while j < len(paras) and gaps[j - 1] == "" and not _is_heading(texts[j]):
            j += 1
        paras.insert(j, _with_text(paras[i + 1], bridge))
        texts.insert(j, bridge)
        gaps.insert(j - 1, "")
        shown.append(bridge)
        changes.append(i18n.t("tlp.chg_bridge", _lg))
    elif bridge:
        bridge = ""
        changes.append(i18n.t("tlp.chg_bridge_none", _lg))

    # 1. 'Relevant to this role': one line at the end of the profile, made of YOUR wordings
    if i is not None and i + 1 < len(paras) and strengths:
        j = i + 2                                           # after the LAST profile paragraph (and the bridge line): before the next heading or the end of the cell
        while j < len(paras) and gaps[j - 1] == "" and not _is_heading(texts[j]):
            j += 1
        label = relevant_label(texts[i])
        line = label + " " + "; ".join(s.rstrip(".;") for s in strengths) + "."
        paras.insert(j, _with_text(paras[i + 1], line))
        texts.insert(j, line)
        gaps.insert(j - 1, "")
        shown.append(line)
        changes.append(i18n.t("tlp.chg_line", _lg, n=len(strengths)))
    elif strengths:
        changes.append(i18n.t("tlp.chg_line_none", _lg))
    elif yes or sim:
        changes.append(i18n.t("tlp.chg_noline", _lg))

    # 2. the bullets under each job: the ones that match come first (nothing removed or reworded)
    moved = 0
    k = 0
    while k < len(paras):
        if "<w:numPr>" not in paras[k]:
            k += 1
            continue
        e = k
        while e + 1 < len(paras) and "<w:numPr>" in paras[e + 1] and gaps[e] == "":
            e += 1
        block = list(range(k, e + 1))
        score = {x: len(_content(texts[x]) & wanted) for x in block}
        order = sorted(block, key=lambda x: -(score[x] if score[x] >= 2 else 0))     # a bullet moves up only when it shares two content words with what you confirmed
        if order != block and wanted:
            new_p = [paras[x] for x in order]
            new_t = [texts[x] for x in order]
            for pos, x in enumerate(block):
                paras[x], texts[x] = new_p[pos], new_t[pos]
            moved += sum(1 for pos, x in enumerate(order) if x != block[pos])
        k = e + 1
    if moved:
        changes.append(i18n.t("tlp.chg_moved", _lg, moved=moved))
    if not shown and not moved:                    # J-H3: nothing would change, so no copy is made and none is called a new CV
        return {"unchanged": True, "said_nothing": not (yes or sim), "changes": changes or [i18n.t("tlp.chg_same", _lg)], "base": base.name}      # said_nothing: no Yes or Similar answer at all, so no match is claimed
    if not changes:
        changes.append(i18n.t("tlp.chg_same", _lg))

    body = head + paras[0]
    for g, p in zip(gaps, paras[1:]):
        body += g + p
    body += tail
    try:
        ElementTree.fromstring(body.encode("utf-8"))        # the new document must be well-formed or Word will refuse it
    except ElementTree.ParseError as e:
        return {"error": f"the new CV would not open in Word ({e}); nothing was saved. Take out any odd characters from your wording and try again"}
    bad = provenance(base_texts, [_text(p) for p in paras], strengths, extra=[bridge], label=relevant_label(texts[i]) if i is not None else None)      # read back from the paragraphs that will be written
    if bad:                                                  # nothing is written: the new CV may only say what your CV or your own typed wording says
        return {"error": "nothing was saved, because the new CV would not only say what your CV and your own words say: " + bad[0]}
    if dry:                                                  # the check before building: it changes, nothing is written
        return {"unchanged": False, "changes": changes}
    try:
        out_dir().mkdir(parents=True, exist_ok=True)
        stamp = (now or datetime.now()).strftime("%Y-%m-%d")
        safe = re.sub(r"[^\w .&()-]+", "", f"{job.get('employer', '') or 'Employer'} - {job.get('title', '') or 'Job'}")[:90].strip() or "Job"
        owner = re.sub(r"\s*\([^)]*\)\s*$", "", base.stem).strip() or "CV"       # the CV's own file name without its bracket label ("Anna Berger - CV")
        if not re.search(r"(?i)\bcv\b", owner):
            owner += " - CV"
        out = _unique(out_dir() / f"{owner} - {safe} - {stamp}.docx")
        tmp = out.with_suffix(".tmp")
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zo:
                for n in names:
                    zo.writestr(n, body.encode("utf-8") if n == "word/document.xml" else blobs[n])
            tmp.replace(out)
        finally:
            if tmp.exists():
                tmp.unlink()
    except OSError as e:
        return {"error": f"the CV could not be saved ({type(e).__name__}): close any tailored CV that is open in Word and build again"}
    _write_sources(out, included, next((x for x in shown if x != bridge), ""), bridge_source if bridge else None)
    return {"file": str(out.relative_to(paths.profile_dir())).replace("\\", "/"), "name": out.name, "b64": base64.b64encode(out.read_bytes()).decode("ascii"),
            "changes": changes, "preview": shown}
