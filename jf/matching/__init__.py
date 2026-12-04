"""The one matching engine. Every vacancy from every source goes through screen() and assess() here;
connectors never decide relevance. What counts as a target role, an industry or an excluded title comes
from config.json ('matching'); employer preferences come from employers.json.

Score (0-100): executive seniority 20, team leadership 8, commercial leadership 12, strategic
responsibility 8, P&L ownership 10, international remit 12, industry relevance 20, experience from the CV
that the advert asks for 10."""
import unicodedata
import hashlib
import json
import re
import zipfile
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

import requests

from jf.profile import countries, cv_summary
from jf.profile.geo import REMOTE_OUTSIDE
from jf.core import paths
from jf.core.text import read_text_file
from jf.core import FULL_ADVERT_CHARS, employer_key, say, short_err, strip_html, text_lines


# --------------------------------------------------------------------- CV ---

def docx_text(xml):
    """The text of a Word document's body, one line per paragraph (R41-4, R41-6): the runs of one paragraph are joined without a gap (Word splits a word
    into runs at a spell-check or a format change), a tab is a space, a line break is a new line."""
    xml = re.sub(r"</w:t>\s*</w:r>\s*<w:r(?: [^>]*)?>\s*(?:<w:rPr>(?:(?!</w:rPr>).)*</w:rPr>\s*)?<w:t(?: [^>]*)?>", "", xml, flags=re.S)
    xml = re.sub(r"<w:tab\s*/>", " ", xml)
    xml = re.sub(r"<w:br\s*/>|<w:br [^>]*/>|</w:p>", "\n", xml)
    return text_lines(xml)


def read_cv(cfg, *, minimum_chars=300, profile=None):
    """Find and read the CV. Matching requires 300 characters by default. Returns (text, file name, note)."""
    base = Path(profile) if profile is not None else paths.profile_dir()
    named = cfg.get("cv_file") or ""
    cands = [base / named] if named else sorted(
        p for p in (base.iterdir() if base.is_dir() else []) if p.is_file() and p.suffix.lower() in (".pdf", ".docx", ".txt")
        and re.search(r"(?i)(^|[^a-z])(cv|resume|curriculum)([^a-z]|$)", p.stem))
    for p in cands:
        if profile is not None and not p.resolve().is_relative_to(base.resolve()):
            continue                        # migrated backup settings must not inspect a CV outside the profile being restored
        if not p.exists():
            return "", "", f"CV file '{p.name}' named in config.json was not found"
        try:
            ext = p.suffix.lower()
            if ext == ".pdf":
                try:
                    from pypdf import PdfReader
                except ImportError:
                    return "", p.name, f"found {p.name} but the PDF reader is not installed - run Install.bat again"
                text = "\n".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages)
            elif ext == ".docx":
                with zipfile.ZipFile(p) as z:
                    # one line per paragraph and per line break: a heading is not glued onto the next line (R41-6, R41-15)
                    text = docx_text(z.read("word/document.xml").decode("utf-8", "replace"))
            else:
                text = read_text_file(p)
            text = re.sub(r"[ \t]+", " ", text).strip()
            if len(text) < minimum_chars:
                return "", p.name, f"{p.name} was opened but almost no text could be read from it"
            return text, p.name, f"read {p.name} ({len(text):,} characters)"
        except Exception as e:
            return "", p.name, f"could not read {p.name}: {type(e).__name__}: {str(e)[:100]}"
    return "", "", "no CV has been added yet"


# Experience areas looked for in the CV. Only those actually present in the CV are credited when an
# advert also asks for them.
# The words the score looks for are DATA (jf/matching/lexicon.py, packs/lexicons/*.json; stage C0, 18 Nov 2026). These names keep the built-in
# pack's values for the code below that reads them directly; a Matcher uses the lexicon in force (a profile's lexicon.json wins).
from jf.matching import lexicon as _lexicon  # noqa: E402  (the real module: the jf.matching.lexicon shim imports this package)
from jf import cvprofile as _cvprofile, fieldfit as _fieldfit, levels as _levels, rolefit as _rolefit, titles as _titles, wordstats as _wordstats  # noqa: E402
from jf import limits as _limits  # noqa: E402  (the crunch's occupation and hard limits against the person: apply_crunch)
from jf import advert_facts as _advert_facts, live_words as _live_words  # noqa: E402  (the domain crunch's seniority and scope: apply_crunch)
from jf import cv_facts as _cv_facts  # noqa: E402  (PROFILE-01 part 1: the person's level from the CV)
from jf import intent as _intent  # noqa: E402  (INTENT-01: the move a search is for: its level window and direction)
from jf.core.text import key_text, other_script  # noqa: E402  (language step 0: names in any script)
from jf import sectors as _sectors  # noqa: E402  (sector fit by NACE code: LANGUAGE-DESIGN 4.6)
from jf import role_aliases as _role_aliases  # noqa: E402
from jf import pay_floor as _pay_floor, pay_stated as _pay_stated  # noqa: E402  (CV7: the person's pay floor against the pay an advert states)

PAY_BELOW_REASON = "the pay it states is below the least you accept: below the pass line"
INDUSTRY_NO_REASON = "an industry you do not want: below the pass line"
_LEX = _lexicon.pack('commercial-leadership')
SKILL_VOCAB, SV_SYNONYMS, TELECOM_ONLY_SKILLS = _LEX['skills'], _LEX['sv_synonyms'], set(_LEX['sector_only_skills'])
COMMERCIAL_TEXT, STRATEGIC_TEXT = _LEX['commercial_text'], _LEX['strategic_text']
PNL_STRONG, PNL_WEAK, INTL_STRONG, INTL_WEAK = _LEX['pnl_strong'], _LEX['pnl_weak'], _LEX['intl_strong'], _LEX['intl_weak']
GENERIC_INDUSTRY = _LEX['generic_industry']
# Your CV is in English; many adverts abroad are in another language. A Swedish phrase in an advert counts as the English
# experience area it means (added 16 Nov 2026: Swedish adverts scored lower only because their words differ).


# ------------------------------------------------------- evidence vocabulary ---

IC_TEXT = re.compile(r"\b(individual contributor|no direct reports|inga direktrapporterande)\b", re.I)
SALES_FLOOR_TEXT = re.compile(
    r"\b(call ?cent(er|re)|contact cent(er|re)|telemarketing|telefonförsäljning|outbound calls?|cold calling|"
    r"utgående samtal|mötesbokning|door[- ]to[- ]door|dörrförsäljning|provisionslön|provisionsbaserad)\b", re.I)
MGMT_TEXT = re.compile(
    r"\b(lead(ing)? (a|the|our|your) [\w -]{0,30}team|manag(e|ing) (a|the|our|your) [\w -]{0,30}team|"
    r"direct reports|leadership team|management team|executive team|build(ing)? and lead(ing)?|"
    r"line management|people management|reporting to the (ceo|board)|reports? to the (ceo|board)|"
    r"team of \d+|personalansvar|ledningsgrupp\w*|leda (ett|vårt|och|din) |leder (ett|du|vårt)|ledarskap|"
    # added 16 Nov 2026 after the audit found real leadership adverts scored as 'no team':
    # "will manage and grow a team of Business Development Managers" (Canonical), "Leda och utveckla organisationen
    # och dess medarbetare" (a VD advert), "leder och utvecklar du", "chef för 12 säljare"
    r"(lead|manage|build|grow|develop|coach)(s|ing)? and (lead|manage|build|grow|develop|coach)(s|ing)? (a|the|our|your) [\w -]{0,30}team|"
    r"team of [\w -]{0,25}(managers|directors|leads|reps|representatives|people|professionals|specialists)|"
    r"leda och utveckla|leder och utvecklar|chef för (\d+|ett team|teamet|säljteamet)|rapporterar (direkt )?till (vd|ceo|koncernchef|styrelsen)|"
    # more Swedish ways of saying 'you lead people' (16 Nov 2026)
    r"du leder|leder (\d+|ett team|teamet|säljteamet|en grupp|gruppen|avdelningen|organisationen|verksamheten|arbetet)|"
    r"ansvar för (\d+ )?(medarbetare|säljare|konsulter|chefer)|chefsroll|närmaste chef är (vd|ceo)|ingår i (bolagets |företagets )?ledning)\b", re.I)
SELLER_DIRECTOR = re.compile(r"(?i)\b(sales|account)\b.*\bdirector\b|\bdirector\b.*\bsales\b")
REGION_IN_TITLE = re.compile(r"(?i)\b(regional|region\w*|country|nordics?|norden|emea|europe\w*|international|global|"
                             r"sverige|sweden|dach|benelux|apac|mea|landschef|sverigechef|nordenchef)\b")
JUNIOR_TECH = re.compile(r"(?i)\b(associate|assistant|deputy|junior|intern|trainee|graduate|support|helpdesk|service desk|"
                         r"not looking|looking for|we'?re|we are|you are|you'?re)\b")   # last words: a sentence, not a job title
# a mid-level phrase that names selling itself ('Sales Manager', 'Key Account Director'); partner / channel / alliance
# manager does not, so a function word before it decides ('HR Business Partner Manager' is not a commercial role)
SELLING_PHRASE = re.compile(r"(?i)\b(sales|business development|bdm|commercial|revenue|account)\b")
SENTENCE_TITLE = re.compile(r"(?i)\b(not looking|looking for|we'?re|we are|you are|you'?re)\b")
RVP_TITLE = re.compile(r"(?i)\b(rvp|regional vice president|area vice president|regional vp|area vp)\b")
VENUE_TITLE = re.compile(r"(?i)\b(restaurants?|restaurang\w*|catering|caterers?|hotels?|hotell\w*|dining|caf[eé]|pub|kitchen|"
                         r"store|butik\w*|branch|gym|spa|salon|depot|warehouse|sushi|pizza|burger|bakery|bageri\w*|nightclub)\b")
TECH_CONTEXT = re.compile(r"(?i)\b(collaboration|infrastructure|systems|architecture|applications|technical|devops|"
                          r"middleware|workplace|end[- ]user)\b")
TITLE_FILLER = re.compile(r"(?i)\b(regional|senior|sr|group|of|the|for|and|uk|uki|ireland|i|m|f|d|w|x)\b|[^\w]|_")
# industry words so common that ONE of them, outside the title, says nothing about the employer's sector
# ('our platform', 'B2B', 'payments'): a pharma country manager was labelled Software and scored 79 on 'platform' alone


def _quote_names_level(quote):
    """True when the crunch's quote for a seniority reading names a level (a word of the title ladder, jf/titles.ladder, or a level of
    packs/advert_facts.json other than not stated): a quote that states no level is no evidence for a step down."""
    from jf import advert_facts as _af
    words = set(re.findall(r"[^\W\d_]+", str(quote or "").casefold()))
    levels = set(_titles.ladder()) | {x for x in _af.pack()["seniority_levels"] if x != _af.NOT_STATED}
    return bool(words & levels)


def _is_executive(title):
    """True for an executive title that is the job itself (jf/titles.executive), not one that serves the executive."""
    ex = _titles.executive(title)
    return ex is not None and not ex.serves


def _serves(title):
    """True for a title that serves an executive ('Assistant to the CEO', 'Chief of Staff'): jf/titles.executive's serves."""
    ex = _titles.executive(title)
    return ex is not None and ex.serves


def own_roles_title(title, employer):
    """The title as the own-roles reader sees it (CV5, one title reading): whole, so 'Executive Assistant to the CEO' is read by jf/titles.executive
    as serving the boss (the leadership model's OFFICE_OF strip no longer runs first and makes it 'Executive Assistant'); without the employer's own
    name ('Commercial Head of Ekco Operational Technology' at Ekco), which names no kind of work; 'Co-ordinator' is 'Coordinator' (W57)."""
    t = re.sub(r"(?i)\bco-ordinat", "coordinat", str(title or ""))
    name = " ".join(str(employer or "").split())
    if len(name) >= 3:
        cut = re.sub(r"(?i)(?<!\w)" + re.escape(name) + r"(?!\w)", " ", t)
        if re.search(r"\w", cut):
            t = cut
    return t


NEAR_ROLE_REASON = "same title word, another field: shown below the clear matches"
NEAR_LEADER_REASON = "a leader job, not one of the roles you asked for: shown below the clear matches"
LIST_ORDER = {"Excellent match": 0, "Good match": 0, "Potential match": 0, "Manual review": 1, "Not relevant": 2}


def near_role(fit):
    """CV7 (Seat 39, 30 Nov 2026): the role fit read the title as the same job word as a role the person asked for, but of another field
    (rolefit FIT['field_missing'], the 0.85 band). Measured on the bench's stand-in labels (tr7H): half of these passes were wrong while
    titles that name an asked role were right 119 of 124, so these adverts are shown below the clear matches, never hidden. To re-measure
    with the owner's own marks. False for no fit."""
    return fit is not None and abs(float(fit.R) - _rolefit.FIT["field_missing"]) < 1e-9


def near_role_reason(fit):
    """The plain card line for a near_role advert, true for the reading that gave it (Opus review of 8f7bbbc0): the title's words read as
    the same job word of another field, or the executive reading of a leader title that is not one of the asked roles (also 0.85; on the
    bench rows these were in the measured band and the gain needs them: without them top-20 stays 70/85). '' when not near."""
    if not near_role(fit):
        return ""
    return NEAR_ROLE_REASON if getattr(fit, "word_read", False) else NEAR_LEADER_REASON


def list_order(v):
    """The order of the kept adverts on the person's list: matches first, then the ones to check, then the rest; inside the matches an
    advert whose title is only near a role (near_role) comes after every clear one; then the score and the unrounded product (R7)."""
    return (LIST_ORDER.get(v.get("category"), 2), bool(v.get("older_posting")),
            bool(v.get("near_role")), v.get("sector_preference", 1),
            -(v.get("score") or 0), -(v.get("rank_key") or 0))


def names_employer(listed, employer):
    """Is `employer` the listed employer? Whole words in order: 'Example' names 'Example AB', 'EXAMPLE Country' and
    'Example Voice', not 'Examplero Media' (which the old 'starts with' test also excluded)."""
    wide = other_script(listed) or other_script(employer)          # language step 0: a name in Greek or Cyrillic letters has words too; both sides read alike
    tok = lambda s: key_text((s or "").lower(), " ", wide).split()
    a, b = tok(listed), tok(employer)
    return bool(a) and any(b[i:i + len(a)] == a for i in range(len(b) - len(a) + 1))


OFFICE_OF = re.compile(r"(?i)\b(ceo'?s? office|office of the (ceo|cro|cco|coo)|(reporting )?to the (ceo|cro|cco))\b")
HOME_ONLY_TITLE = re.compile(r"(?i)(\buk\s?[&/+]\s?i\b|\buki\b|\buk\b|united kingdom|great britain|\bireland\b|"
                             r"\bpublic sector\b|\bnhs\b|\blocal government\b)")


# The parts of the score and what each is worth at most. config.json 'matching' -> 'score_weights' overrides any of
# them; the Settings page (How jobs are scored) edits them. A part is scaled by weight / default, so
# setting 'team' to 4 halves what team leadership adds.
LEADERSHIP_SWITCH_KEYS = ("executive_titles", "senior_titles")      # M17-14: the config.json matching keys that switch the older leadership scorer on; nothing else does
# What the nightly local AI crunch adds to a verdict (apply_crunch; config.json matching > crunch overrides any of them). occupation: points for
# an advert whose ESCO occupation is the head of a function in one of the person's target groups ("top": a chief, director or officer, only
# for a profile that looks for executive roles), any other occupation of a target group ("same"; 0 since 29 Nov 2026: measured, a bonus for
# the whole group lifted first-line sales managers and added false passes), the same ISCO minor group ("near") or another kind of work
# ("far"), counted only when the crunch's own confidence in its pick is at least min_confidence. limits: "off", "stated" (requirement lines
# only) or "implied" (also the limits the advert implies: jf/limits.py implied_limits).
# MEASURED 29 Nov 2026 (devtools/verdict_bench.py --crunch, 339 labelled adverts, numbers chosen on the dev half, reported on the test half):
# every occupation weight is 0 by default. top +10 was best on dev (67% to 73%) and did not hold on test (65% to 64%: 7 fewer hidden good
# jobs, 9 more wrongly shown); same +6 with far -8 was worse on both (61% overall). The occupation is still read and shown on the card.
# junior: points for an advert whose basic office-software line tips it to junior (the owner's rule of 29 Nov 2026, jf/limits.py junior_signal).
# level_at, level_below, level_far: points for the advert's seniority as the domain crunch read it (jf/advert_facts.py, cleaned) set against
# the person's level (Matcher.person_rung): at it or one rung above, one rung below, two or more below (two or more above: nothing). scope_narrow, scope_wide: points for the
# advert's scope (one country or less; several countries or worldwide) for a person whose place asks for international scope. not_stated
# never counts. MEASURED 30 Nov 2026 (devtools/verdict_bench.py --facts, 338 labelled adverts, owner snapshot, limits off to isolate it):
# level_at +5 with level_below -4 took agreement from 66% to 71% (223 to 241), hidden good jobs 62 to 46, false passes 53 to 51; every
# labelled profile rose (own-exec 56 to 61%, own-it 38 to 56%, own-sales 78 to 82%, own-partnerships 60 to 64%, own-telecom 58 to 61%),
# Swedish held (6/11); it held on both halves (dev 67 to 73%, test 65 to 70%). +12/-8 scored 74% but tripled the false passes shown as Good
# or better and lowered Swedish for two profiles. level_far: no labelled advert sits two rungs below, so it is unmeasured and stays 0.
CRUNCH = {"top": 0, "same": 0, "near": 0, "far": 0, "min_confidence": 30, "limits": "implied", "implied_language_limits": False, "junior": -6,
          "level_at": 5, "level_below": -4, "level_far": 0, "scope_narrow": 0, "scope_wide": 0, "sector_other": 0, "individual_below": 1,
          "manager_below": 1}
# sector_other: points for an advert whose employer's sector (the crunch's reading with a checked quote, as NACE divisions: jf/sectors.py) is none
# of the sectors the search asks for (looking.sectors, which only the person fills). A search that marks its sectors as a must (looking.sectors_must)
# puts such a job below the pass line instead. Not known never counts (LANGUAGE-DESIGN 4.6 and 4.7: only evidence of another sector lowers a job).
# individual_below (verdict work (b), 30 Nov 2026): 1 puts an advert read as an individual level (INDIVIDUAL_LEVELS) below the person's level under the
# pass line; 0 leaves it to level_below. MEASURED on the per-search bench: see the commit that set it.
INDIVIDUAL_LEVELS = ("junior", "mid", "senior")
# manager_below (CV5, 30 Nov 2026): 1 puts an advert read at a leading level below the head-of rung (packs/advert_facts.json: the rung-3 level that is
# no INDIVIDUAL_LEVELS word) below a head-of person, whose title names no higher level, under the pass line; MEASURED: see the commit that set it
LEADING_WORDS = ("lead", "principal", "staff")    # the crunch's own word, mapped to senior by packs/advert_facts.json, may lead people: never put below the line
# Only for a person at the head-of rung or above (4): measured on the five leadership searches only (Opus review of 5cadefdc); below it, level_below.
TARGET_TITLE_KEYS = ("executive_titles", "senior_titles", "mid_level_titles", "regional_manager_titles", "general_management_titles",
                     "technology_executive_titles", "technology_director_titles")
SCORE_WEIGHTS = {"executive": 20, "director": 13, "regional": 9, "mid_level": 5, "team": 8, "commercial": 12, "strategic": 8,
                 "pnl": 10, "international": 12, "cv_match": 10, "preferred_employer": 5}
# Outside telecom (an industry marked "core"): points above 'pivot' count at 'factor', and never more than 'cap'.
OUTSIDE_CORE = {"pivot": 50, "factor": 0.6, "cap": 79}


@lru_cache(maxsize=1)
def _neighbour_groups():
    """packs/related_roles.json: a few groups of related words, as frozensets of normalised words; an absent or damaged file means none (never an error)."""
    try:
        with open(Path(__file__).resolve().parent.parent.parent / "packs" / "related_roles.json", encoding="utf-8-sig") as f:
            d = json.load(f)
        return [frozenset(_cvprofile.norm(w) for w in g.get("words", []) if isinstance(w, str) and w.strip()) for g in d.get("groups", []) if isinstance(g, dict)]
    except (OSError, ValueError):
        return []


def _role_words_pack():
    """packs/role_words.json: {groups: [{words, also}], level_words: [...]}; an absent or damaged file means no synonyms and no level words (never an error)."""
    try:
        with open(Path(__file__).resolve().parent.parent.parent / "packs" / "role_words.json", encoding="utf-8-sig") as f:
            d = json.load(f)
        lc = d.get("level_classes") if isinstance(d.get("level_classes"), dict) else {}
        return {"groups": [x for x in d.get("groups", []) if isinstance(x, dict)], "level_words": [str(x).lower() for x in d.get("level_words", []) if str(x).strip()],
                "level_classes": {k: [str(x).lower() for x in (lc.get(k) or []) if str(x).strip()] for k in ("low", "senior", "top")},
                "generic_words": [str(x).lower() for x in d.get("generic_words", []) if str(x).strip()],
                "role_nouns": {k: [str(x).lower() for x in ((d.get("role_nouns") or {}).get(k) or []) if str(x).strip()] for k in ("specific", "generic")}}
    except (OSError, ValueError, AttributeError):
        return {"groups": [], "level_words": [], "level_classes": {"low": [], "senior": [], "top": []}, "generic_words": [], "role_nouns": {"specific": [], "generic": []}}


def ai_cause(e, url=""):
    """Why the local AI (Ollama) could not be asked, in plain words (second batch item 2). The full detail goes to
    state\\errors.log; this is the line in the search log and on the dashboard."""
    if isinstance(e, requests.Timeout):
        return "Ollama did not answer within a few seconds (it may be starting or busy)"
    if isinstance(e, (requests.ConnectionError, ConnectionError)):
        return f"Ollama is not running (nothing answers at {url})" if url else "Ollama is not running"
    if isinstance(e, requests.HTTPError) and e.response is not None:
        return f"Ollama answered with an error (HTTP {e.response.status_code})"
    if isinstance(e, ValueError):
        return "Ollama gave an answer Job Finder could not read"
    return f"Ollama could not be asked ({type(e).__name__}: {str(e)[:120]})"


def ai_fix(e=None, model=""):
    """How to get the local AI going again, in plain words (second batch item 12). `e` is the error from asking
    Ollama; without one, the model is what is missing. Searches carry on without the AI either way."""
    if e is None:
        return f"Install the model: in a command window type  ollama pull {model}  (a large download, once)."
    if isinstance(e, requests.Timeout):
        return "Wait a minute and look again; if it stays, quit Ollama from its icon by the clock and start it again."
    if isinstance(e, (requests.ConnectionError, ConnectionError)):
        return ("Start Ollama from the Start menu (or type  ollama serve  in a command window); "
                "Job Finder notices within a minute.")
    return "Quit Ollama from its icon by the clock and start it again from the Start menu."


def scaled(raw, part, weights):
    return round(raw * weights[part] / SCORE_WEIGHTS[part]) if SCORE_WEIGHTS[part] else 0


def sentence(parts):
    s = "; ".join(parts)
    return (s[:1].upper() + s[1:] + ".") if s else ""


def found(terms, text):
    """Distinct terms present in text as whole words/phrases."""
    return [t for t in terms if re.search(r"(?<![\w&])" + re.escape(t) + r"(?![\w&])", text)]


def phrases_rx(phrases):
    """Config phrases -> one regex. A trailing * matches the rest of a word (for Swedish compounds)."""
    parts = [re.escape(unicodedata.normalize("NFC", p)).replace(r"\*", r"\w*").replace(r"\ ", r"[\s-]+") for p in phrases if p]
    return re.compile(r"(?i)(?<![\w&])(" + "|".join(parts or ["(?!x)x"]) + r")(?![\w&])")


# MAIN3 step 3 (BM.7, not stated is not a minus): the international points (of 12) for a full advert that says nothing about the role's
# geography. Unknown is the middle, below a stated scope (9 or 12) and above a conflict (3). Measured on the owner's labelled adverts
# (devtools/verdict_bench.py, 338): 0 gave 72% agreement and 46 good jobs hidden, 3 gave 73% and 39, 6 gave 75% and 26 (dev and test
# halves both up), 9 gave 76% and 18 but scores unknown the same as a stated scope.
INTL_NOT_STATED = 6

# ---- international scope: decided from what the advert says the ROLE covers, never from the title alone
# and never from how big the employer is.
SCOPE_STRONG = INTL_STRONG + ["international p&l", "regional p&l", "global p&l", "international operations",
                              "global operations", "multi-market", "multiple regions", "internationell expansion"]
SCOPE_VERB = re.compile(
    # a verb of responsibility followed closely by a multi-country area. 'Regional' is deliberately absent
    # (a region can lie inside one country), and so are verbs like build / grow / join / expand that
    # also describe the employer ("an expanding global team").
    r"(?i)\b(responsib\w+ for|accountab\w+ for|lead(?:ing|s)?|manag(?:e|es|ing)|own(?:s|ing)?|overs(?:ee|eeing|ight of)|"
    # Swedish 'driva / leder ... i Sverige och Europa' added 16 Nov 2026 ('Driva proaktiv försäljning i Sverige och Europa')
    r"cover(?:s|ing)?|head(?:ing)?|ansvar\w* för|leda|leder|driva|driver)\b[^.;:]{0,70}?\b(international\w*|global\w*|europe\w*|"
    r"worldwide|emea|apac|dach|benelux|latam|mena|cee|nordics?|norden|europa|skandinavien|internationell\w*|"
    r"(?:\d+|multiple|several|many)\s+(?:countries|markets))\b")
# Countries named in English and Swedish. The UK and Ireland map to one 'home' unit, so 'UK & Ireland' is never
# counted as two countries.
COUNTRIES = countries.scope_countries()        # packs/countries/*.json scope_words + the world list in _namesakes.json
COUNTRY_RX = re.compile(r"(?i)(?<![\w])(" + "|".join(re.escape(c) for c in sorted(COUNTRIES, key=len, reverse=True))
                        + r")(?![\w])")
PRESENCE_SV = re.compile(r"(?i)\b(verksamhet|kontor|kunder|medarbetare|närvaro)\s+i\b[^.]{0,40}")
ROLE_CUE = re.compile(r"(?i)\b(you|your|role|position|responsib\w+|accountab\w+|lead\w*|manag\w*|own\w*|remit|scope|"
                      r"territor\w+|report\w*|ansvar\w*|rollen|du)\b")
EMPLOYER_PRESENCE = re.compile(
    r"(?i)\b(offices?|customers?|clients?|employees|colleagues|users|people|presence|operations?|locations?|sites|"
    r"teams?|countries)\b[^.]{0,40}\b(in|across|spanning|around|over)\b[^.]{0,25}\b(\d+\+?|many|several)\s+"
    r"(countries|markets|cities|continents|offices)|"
    r"\b(a|an|the|our|one of|world'?s|leading|fast[- ]growing)\b[^.]{0,40}\b(global|international|worldwide|multinational|"
    r"european)\b[^.]{0,30}\b(company|leader|provider|organi[sz]ation|business|brand|group|firm|player|network|bank|"
    r"platform|employer|enterprise|scale-?up|start-?up)|\b(headquartered|founded|listed) in\b|"
    r"\b(globally|worldwide|around the world|across the globe)\b")
LEADING_ADJECTIVE = re.compile(r"(?i)\b(a|an|the|as|world'?s|europe'?s|market|industry|uk'?s)\s+(\w+\s+)?leading\b")
UK_DOMESTIC = re.compile(
    r"(?i)(\buk\s?(?:and|&|/|\+)\s?(?:i\b|ireland|roi)|\buki\b|\buk market\b|\buk[- ]wide\b|\b(?:across|throughout|within|"
    r"around) the uk\b|\buk (?:customers|clients|accounts|sales|business|territory|region|regions|public sector|"
    r"enterprise|mid-?market|retailers?)\b|\bnationwide\b|\bnational accounts?\b|\bdomestic market\b|\bbritish market\b|"
    r"\bengland and wales\b|\b(?:south east|south west|north west|north east|the midlands|home counties) "
    r"(?:of england|region|territory)\b|\bnhs trusts?\b|\blocal authorit\w+\b)")


P_AND_L_WORDS = re.compile(r"(?i)(p\s?&\s?l|profit|budget|revenue|turnover|ebit|margin|quota|target|resultatansvar|budgetansvar|"
                           r"omsättning|lönsamhet|resultat)")
NOT_A_TERRITORY = re.compile(r"(?i)\s*(students?|championships?|standards?|law|travel|shipping|schools?|baccalaureate|"
                             r"transfers?|experience|exposure|reputation|best practices?|cuisine|relations degree)\b")
BASED_IN = re.compile(r"(?i)\b(based|located|headquartered|offices?)\s+(in|out of|across)\b[^.;]{0,80}")


def international_scope(title, description, needs_intl):
    """Returns (status, points, evidence, note).  status is one of
         'Confirmed'    - the advert text says the role itself covers several countries / a region / the globe
         'Unclear'      - nothing decisive either way, or there is no advert text to check
         'UK-domestic'  - the advert (or its title, with nothing in the text to the contrary) limits the role
                          to the UK / Ireland home market.  Only used where international scope is required.
    A global-sounding title alone is 'Unclear'. A UK-sounding title does not override international
    responsibility stated in the text. Sentences that only describe the employer's size are ignored."""
    full = len(description) >= FULL_ADVERT_CHARS
    # First remove what only describes the employer ("a leading global company", "offices in 30 countries",
    # "customers worldwide"); what is left has to state the role's own responsibility.
    text = re.sub(r"\s+", " ", description)
    role_text = PRESENCE_SV.sub(" ", EMPLOYER_PRESENCE.sub(" ", LEADING_ADJECTIVE.sub(" ", text)))

    def around(m, before=60, after=90):
        """The words around a match, cut at word boundaries (never mid-word)."""
        a, b = max(0, m.start() - before), min(len(role_text), m.end() + after)
        while a > 0 and role_text[a - 1].isalnum():
            a -= 1
        while b < len(role_text) and role_text[b].isalnum():
            b += 1
        return role_text[a:b].strip(" ,;:")
    # direct: "responsible for ... EMEA", "lead ... across 6 markets"
    # ... unless the 'international' thing is not a territory: "manage international students recruitment", "manage the
    # European Championship sponsorship" were read as international responsibility (audit of 16 Nov 2026)
    direct = [around(m, 20) for m in SCOPE_VERB.finditer(role_text) if not NOT_A_TERRITORY.match(role_text[m.end():m.end() + 30])]
    # a sentence about the role that names two or more countries: 'Rollen har ett operativt ansvar för kommersiell
    # utveckling i Sverige, Danmark och Norge' (seen in a real advert). Sentences about the company itself
    # ('Vi säljer till återförsäljare i Sverige, Danmark ...') carry no role word and do not count.
    # Not counted (audit of 16 Nov 2026): a run-on block of company facts with no full stops ('Tide is available for UK,
    # German and French SMEs Over 2 million members ...'), and where the job is based ('reports to the Cluster Head
    # and is based in Denmark/Sweden').
    for s in re.split(r"(?<=[.!?])\s+|\n", role_text):
        if len(s) > 350:
            continue
        s = BASED_IN.sub(" ", s)
        if ROLE_CUE.search(s) and len({COUNTRIES[c.lower()] for c in COUNTRY_RX.findall(s)}) >= 2:
            direct.append(s.strip()[:200])
    # indirect: a multi-country term with a word about the role close in front of it ("this role ... the Nordics")
    indirect = []
    for t in SCOPE_STRONG:
        for m in re.finditer(r"(?i)(?<![\w&])" + re.escape(t) + r"(?![\w&])", role_text):
            if ROLE_CUE.search(role_text[max(0, m.start() - 140):m.start()]):
                indirect.append(around(m))
    title_terms = found(INTL_STRONG, title.lower()) + [t for t in found(INTL_WEAK, title.lower())
                                                      if t not in ("regional", "region")]
    dom_text = UK_DOMESTIC.search(description) if needs_intl else None
    dom_title = bool(needs_intl and HOME_ONLY_TITLE.search(title) and not title_terms)
    evidence = (direct + indirect)[:3]
    conflict = "the advert mentions wider markets but also limits the role to the UK / Ireland"
    if direct and not (dom_title and dom_text):
        return "Confirmed", (12 if len(direct) + len(indirect) >= 2 else 9), evidence, ""
    if direct:
        return "Unclear", 3, [], conflict
    if indirect and not dom_title and not dom_text:
        return "Confirmed", (12 if len(indirect) >= 2 else 9), evidence, ""
    if indirect and not (dom_title and dom_text):
        return "Unclear", 3, [], conflict
    if needs_intl and full:
        if dom_text and title_terms:
            # 'Global Director of Sales' whose advert also says "UK customers" (Monzo, audit of 16 Nov 2026): one home-market
            # phrase must not reject a role whose own title is international - you decide
            return "Unclear", 3, [], (f"title says '{title_terms[0]}' but the advert also speaks of the home market "
                                      f"(\"{dom_text.group(0)}\")")
        if dom_text:
            return "UK-domestic", 0, [], f"the advert limits the role to the home market (\"{dom_text.group(0)}\")"
        if dom_title:
            return "UK-domestic", 0, [], "the title names the UK / Ireland and the advert gives no wider responsibility"
    if title_terms:                                # a title's claim the text does not confirm is no less than saying nothing (review of step 3)
        return "Unclear", INTL_NOT_STATED if full else 3, [], (f"title says '{title_terms[0]}' but "
                                  + ("the advert text does not confirm it" if description else "there is no advert text to confirm it"))
    if full:                                       # MAIN3 step 3 (BM.7): a full advert that does not state its scope is unknown, the middle
        return "Unclear", INTL_NOT_STATED, [], "the advert does not state the role's geographical responsibility"
    return "Unclear", 0, [], "no full advert text to check"


class Matcher:
    def __init__(self, cfg, employers, geo, cv_text):
        m = cfg.get("matching") or {}                  # an empty profile has none yet (stage C0): nothing here may crash on it
        self.cfg, self.geo, self.m = cfg, geo, m
        self.lex = _lexicon.current()                  # the words the score looks for: the profile's lexicon.json, else the built-in pack
        # M17-14: THERE ARE TWO SCORERS. The leadership scorer (this file: SCORE_WEIGHTS executive, director, regional, commercial; UK_DOMESTIC; the 'commercial-leadership' lexicon) was written for
        # one kind of search, a senior commercial leadership search, and runs ONLY for a profile that carries level words in config.json matching.executive_titles or matching.senior_titles
        # (LEADERSHIP_SWITCH_KEYS). The own-roles scorer (_assess_own_roles, jf/rolefit.py, jf/fieldfit.py, jf/levels.py) is for everyone else. No setup path writes the switch keys.
        # A profile with level words never takes the own-roles branch, so its results do not change.
        self.leadership_scorer = any(m.get(k) for k in LEADERSHIP_SWITCH_KEYS)
        self.roles = phrases_rx(cfg.get("target_roles") or []) if not self.leadership_scorer else None
        roles_l = [r for r in (cfg.get("target_roles") or []) if isinstance(r, str)]
        lk = cfg.get("looking") or {}
        self.move = _intent.move_of(lk)                # INTENT-01: the move this search is for ('same' when never answered); widens the level window
        self.open_roles = phrases_rx(list(lk.get("roles") or [])) if _intent.direction(lk) in ("sideways", "change", "starting") and lk.get("roles") else None
        self.top = phrases_rx(m.get("executive_titles", []))
        self.tech_top = phrases_rx(m.get("technology_executive_titles", []))   # CIO / CTO / VP technology ...
        self.tech_mid = phrases_rx(m.get("technology_director_titles", []))    # IT director / head of IT ...
        self.mid = phrases_rx(m.get("senior_titles", []))
        self.reg = phrases_rx(m.get("regional_manager_titles", []))
        # mid-level commercial titles (the owner, 17 Nov 2026: "Mid-level is okay as well"): Sales Manager, Business Development
        # Manager, Partner Manager, Account Director ... let through at a lower seniority score
        self.low = phrases_rx(m.get("mid_level_titles", []))
        self.gm = phrases_rx(m.get("general_management_titles", []))
        self.strong = phrases_rx(m.get("strong_commercial_functions", []))
        self.commercial = phrases_rx(m.get("strong_commercial_functions", []) + m.get("commercial_functions", []))
        self.other_function = phrases_rx(m.get("other_functions", []))
        self.excluded_title = phrases_rx(m.get("excluded_titles", []))
        self.industries = m.get("industries", [])
        self.core_names = [g["name"] for g in self.industries if g.get("core") and g.get("name")]     # D-26: named by the profile, not here
        self.other_names = [g["name"] for g in self.industries if not g.get("core") and g.get("name")]
        self.unrelated = m.get("unrelated_industry_terms", [])
        self.commercial = phrases_rx(m.get("strong_commercial_functions", []) + m.get("commercial_functions", []) + ["new business"])
        self.generic_industry = set(m.get("generic_industry_terms", self.lex["generic_industry"]))
        self.w = {**SCORE_WEIGHTS, **{k: v for k, v in (m.get("score_weights") or {}).items() if k in SCORE_WEIGHTS}}
        self.outside = {**OUTSIDE_CORE, **{k: v for k, v in (m.get("outside_core") or {}).items() if k in OUTSIDE_CORE}}
        self.excluded_employers = [employer_key(e) for e in employers.get("excluded", []) if employer_key(e)]
        self.preferred_employers = [employer_key(e) for e in employers.get("preferred", []) if employer_key(e)]
        self.excluded_names = [e for e in employers.get("excluded", []) if employer_key(e)]
        self.preferred_names = [e for e in employers.get("preferred", []) if employer_key(e)]
        self.cv_text = cv_text
        background = cv_text or cv_summary.fallback(cfg)
        self.cv_terms = found(self.lex["skills"] + m.get("extra_cv_terms", []), background.lower())
        self.own_level = str((cfg.get("looking") or {}).get("level") or "")
        self.cv_rung = _levels.cv_rung(cv_text)            # J-M3: the level the CV shows; the chosen level is only the lowest the person would take
        self.direction = ""
        self.profile = None                            # scoring S3: the CV profile of a profile that names its own roles
        self.rolefit = None                            # scoring S5: role fit R of a profile that names its own roles (one reader, one answer: P8)
        self.asked_roles = []
        self.reviewed_senior_roles = False
        if self.roles is not None:
            asked = [r for r in roles_l] + [r for r in (lk.get("roles") or []) if isinstance(r, str)]
            self.asked_roles = list(dict.fromkeys(asked))
            self.reviewed_senior_roles = _role_aliases.has_reviewed_roles(self.asked_roles)
            self.direction = _intent.direction(lk)     # INTENT-01: a new direction is scored as a change; no move answered: the stored direction
            lenient = self.direction in ("starting", "change", "sideways")      # no history to account against: a short CV is not held against the title's words
            acts = _fieldfit.activities_for(asked) if lenient else []       # S6: a person changing direction or starting out is also ranked on the roles' own activities
            prof = _cvprofile.build(background, roles=asked, target_activities=acts, places=sorted(self._own_places()))
            self.profile = prof
            pk = _role_words_pack()
            self.rolefit = _rolefit.RoleFit(asked, prof, pk["groups"], pk["generic_words"], sorted(self._own_places()), lenient)
            if self.direction in ("change", "sideways"):                      # M17-12: the jobs next door are shown lower, not turned away
                self.rolefit.neighbour_groups = _neighbour_groups()
            self.rolefit.listed_counts = self.direction not in ("change", "starting")      # R2: off for change/starting (their CV is the old field)
            self.rolefit.specific = lambda word: self.specific(word)          # R2: the batch's word weights, read when the title is judged
        self.crunch = {**CRUNCH, **{k: v for k, v in (m.get("crunch") or {}).items() if k in CRUNCH}}
        looking = cfg.get("looking") or {}
        self.search_sectors = _sectors.divisions(looking.get("sectors") or [])      # the sectors this search asks for: only the person's own choice
        self.sector_must = bool(looking.get("sectors_must")) and bool(self.search_sectors)
        names = {k.lower(): k for k in _sectors.pack()["sectors"]}                       # a name typed in any case is the pack's sector
        self.sectors_no = _sectors.divisions([names.get(str(x).strip().lower(), str(x).strip()) for x in (looking.get("industries_no") or []) if isinstance(x, str)])      # CV7: industries the person does not want (the setup step 'What decides a no'), as NACE divisions
        self.person = _limits.person_facts(background)     # languages and licences in the person's own words
        self.cv_level = None                            # PROFILE-01 part 1: the CV's level line, read only when the typed roles state no level
        self.person_top = None
        self.roles_ranked = False
        self.person_rung = self._person_rung(cfg, roles_l)
        if self.person_top is None:
            self.person_top = self.person_rung
        self._targets = None
        self.stats = _wordstats.WordStats()            # scoring S4: the word statistics of the search being scored (the starting prior until prepare() runs)

    def _person_rung(self, cfg, roles):
        """The person's level on the jf/levels.py ladder, one answer for the own-roles level fit and the advert's seniority (MAIN3 step 1): the
        lowest level the roles the person typed state (their own words about the lowest level they would take: a VP who also looks for head-of
        roles is judged at head-of), else the CV's present title (the J-M3 reader, then jf/cv_facts.py, PROFILE-01 part 1), else the level they
        chose, else None (unknown is not mid). For a career change without a ranked target title, a chosen level takes precedence over the old CV.
        The chosen level is the lowest the person would take, so it is a floor under both (MATCH-TRUST,
        Seat 42): a lower typed role (a first job the suggester added) or an older 'Junior' line cannot pull the level under it; a level chosen
        above every typed role marks those roles' own level down too, as the person asked. An old low default can never lower anything (max)."""
        asked = list(roles) + [r for r in ((cfg.get("looking") or {}).get("roles") or []) if isinstance(r, str)]
        typed = [(_levels.advert_level(_titles.read_title(r, []), "").rank, r) for r in asked]
        own = [(k, r) for k, r in typed if not _serves(r)] or typed     # beside leader roles, 'Assistant to the CEO' (rank 1) does not stretch the range to
                                                                        # junior (Opus review pass 2); an executive assistant's own roles still give their rank
        ranks = [k for k, _ in own if k is not None]
        floor = _levels.user_rung(self.own_level)
        if ranks:
            lo = min(ranks) if floor is None else max(min(ranks), floor)      # MATCH-TRUST (ONBOARD-AUDIT-B persona 2, Seat 42): the chosen lowest level is a floor,
            # also under a lower role among the typed ones (the role suggester added a first job, 'Audit Associate', to a Senior finance manager's roles, and an
            # 'Assistant Finance Manager' advert got level fit 100). A person who chose no level keeps the level their roles state.
            self.person_top = max(max(ranks), lo)           # the top of the range the typed roles state (head of to chief: CV5)
            # the manager rule (apply_crunch) only for a search like the measured ones (Opus review, passes 1 and 2): every typed role a leader's
            # (head of or above, or an executive title such as Country Manager: not a typed 'Sales Manager' or 'Assistant to the CEO'), and one of
            # them a head-of or executive role (not only 'Account Director', 'Art Director': director words that lead no function)
            self.roles_ranked = (all((k is not None and k >= _levels.HEAD_RUNG) or _is_executive(r) for k, r in typed)
                                 and any(k == _levels.HEAD_RUNG or _is_executive(r) for k, r in own))
            return lo
        if self.direction == "change" and floor is not None:
            return floor
        cv = self.cv_rung
        if cv is None:
            self.cv_level = _cv_facts.level(self.cv_text)
            cv = self.cv_level["rung"] if self.cv_level else None
        if cv is None:
            return floor
        return cv if floor is None else max(cv, floor)      # the chosen level is the lowest the person would take: an older 'Junior' job is not below it

    def prepare(self, vacancies):
        """Measure which words are specific in THIS batch of adverts (S4). Call once with every advert of the search before screen()/assess(); it changes no score."""
        self.stats = _wordstats.WordStats.from_vacancies(vacancies)

    def specific(self, word):
        return self.stats.weight(word)

    def stats_snapshot(self):
        """The word statistics as plain data, to be saved with the results of the search so a re-score is exact."""
        return self.stats.snapshot()

    def restore_stats(self, snapshot):
        self.stats = _wordstats.WordStats.from_snapshot(snapshot)

    # ---- stage 1: title and employer only (cheap; decides which adverts are worth fetching in full)
    def screen(self, v, force=False):
        """The title screen: None keeps the vacancy, else the reason. force=True (a job the person added by hand, G2): the title and level words never turn it away,
        only an excluded employer does, so the job is scored instead of waiting for ever."""
        if any(names_employer(x, v["employer"]) for x in self.excluded_names):
            return "excluded employer (employers.json)"
        if self.geo.excludes_remote(v, v.get("market", "")):
            return REMOTE_OUTSIDE
        title = re.sub(r"(?i)\bco-ordinat", "coordinat", OFFICE_OF.sub(" ", v["title"]))     # 'Project Co-ordinator' is a Coordinator (W57)
        if self.roles is not None:                      # a profile with no level words: its own roles decide, by one reader and one fit (stage C0, S5)
            title = own_roles_title(v["title"], v.get("employer"))
            if self.excluded_title.search(title) and not force:
                return "junior, team-leader or individual-contributor title"
            read = _titles.read_title(title, self.rolefit.places)
            exact = read._replace(scope=(), dropped=()) in self.rolefit.named_titles
            minimum = _levels.user_rung(self.own_level)
            explicit_entry = any(_titles.ladder().get(word, 9) < 2 for word in read.level)
            if not (force or exact) and minimum is not None and minimum >= 3 and explicit_entry and self.reviewed_senior_roles:
                return "junior, team-leader or individual-contributor title"
            if self.reviewed_senior_roles and not force and _role_aliases.another_reviewed_function(read.fields, self.asked_roles):
                return "not one of the roles you are looking for"
            fit = self.rolefit.fit(title)
            if fit.R < 0.95 and _role_aliases.reviewed_match(title, self.asked_roles):
                fit = _rolefit.Fit(0.95, True, False, (), "the title is an equivalent role")
            if fit.R < _rolefit.FIT["screen_at"] and self.move == "widen" and _role_aliases.reviewed_related_match(title, self.asked_roles):
                fit = _rolefit.Fit(0.9, False, False, (), "the title is a related senior role in your wider search")
            if fit.R < _rolefit.FIT["screen_at"] and not force:
                return "not one of the roles you are looking for"
            v["_tier"], v["_gm"], v["_roles"], v["_rolematch"], v["_fit"] = "mid", True, True, ("exact" if fit.own_role else "head"), fit
            if self.open_roles is not None and self.open_roles.search(title):
                v["_open"] = True
            return None
        if self.open_roles is not None and self.open_roles.search(title) and not self.excluded_title.search(title):
            v["_tier"], v["_gm"], v["_open"] = "mid", True, True
            return None
        # technology leadership (CIO, CTO, VP technology, IT director, head of IT ...): accepted on the title alone, as a
        # leadership role rather than a commercial one. The function filters below (which reject 'it', 'engineering',
        # 'data', 'digital' etc. in a title) do not apply to these exact phrases, but junior words still do
        # ('Associate Director of Technology', 'Assistant CIO'), and so do the excluded employers (above).
        tech = "top" if self.tech_top.search(title) else "mid" if self.tech_mid.search(title) else ""
        if tech:
            rest = self.tech_top.sub(" ", self.tech_mid.sub(" ", title))
            if self.excluded_title.search(rest) or JUNIOR_TECH.search(title):
                return "junior, team-leader or individual-contributor title"
            v["_tier"], v["_gm"], v["_tech"] = tech, False, True
            return None
        # a mid-level phrase is taken out before the junior check, so 'Key Account Director' and 'Account Director' pass
        # while 'Assistant Commercial Manager' and 'Key Account Manager' (not on the list) are still turned away
        lows = list(self.low.finditer(title))
        low = bool(lows)
        rest = self.low.sub(" ", title) if low else title
        # an excluded phrase counts unless it lies wholly inside a mid-level phrase ('account director' inside 'Key
        # Account Director'); one that only overlaps it still rejects ('Inside Sales Manager': 'inside sales')
        if any(not any(l.start() <= x.start() and x.end() <= l.end() for l in lows)
               for x in self.excluded_title.finditer(title)):
            return "junior, team-leader or individual-contributor title"
        for l in lows:
            # 'HR Business Partner Manager', 'Marketing Channel Manager': a non-commercial function just before a
            # mid-level phrase that has no commercial word of its own (partner / channel / alliance manager)
            before = re.split(r"[-–—|,(/:]", title[:l.start()])[-1]
            if (self.other_function.search(before) and not self.commercial.search(before)
                    and not SELLING_PHRASE.search(l.group(0))):
                return "non-commercial function (HR, finance, product, marketing etc.)"
        if SENTENCE_TITLE.search(title):          # the same rule as for technology titles (it used to apply only there)
            return "the title is a sentence, not a job title"
        gm = bool(self.gm.search(title))
        # a mid-level phrase (Account Director, Partner Manager ...) is a commercial title in itself
        commercial = bool(self.commercial.search(title)) or low
        top =bool(self.top.search(title) or RVP_TITLE.search(title))
        if top and VENUE_TITLE.search(title):
            # 'BM Caterers - General Manager', 'Restaurant General Manager', 'General Manager till Sticks'n'Sushi'
            return "site or venue manager (restaurant, catering, hotel, store), not an executive role"
        if top and not (gm or commercial) and REGION_IN_TITLE.search(title):
            # 'Vice President, EMEA', 'Regional Vice President (RVP) - EMEA', 'Regional Vice President, UKI': an executive
            # title plus a region and nothing else is a regional general-management role (audit of 16 Nov 2026)
            rest = TITLE_FILLER.sub(" ", REGION_IN_TITLE.sub(" ", RVP_TITLE.sub(" ", self.top.sub(" ", title))))
            gm = not re.search(r"\w", rest)
        if commercial and not gm and not low and not self.strong.search(title) and TECH_CONTEXT.search(title):
            # 'Head of Messaging & Collaboration' (an e-mail and Teams role at a bank) passed because 'messaging' is one
            # of your related areas, and was the second-highest card of a whole search
            return "technology or operations function, not a commercial one"
        if top:
            tier = "top"
        elif self.mid.search(rest):              # 'Head of Enterprise Sales (Sales Manager)' is still a head-of role
            tier = "mid"
        elif low:
            tier = "low"
        elif self.reg.search(title) and REGION_IN_TITLE.search(title) and commercial:
            tier = "reg"
        else:
            return "not a senior management title"
        if not (gm or commercial):
            return "no commercial or general-management responsibility in title"
        if self.other_function.search(title) and not (gm or low or self.strong.search(title)):
            return "non-commercial function (HR, finance, product, marketing etc.)"
        v["_tier"], v["_gm"] = tier, gm
        return None

    # ---- stage 2: the full assessment
    def assess(self, v):
        """Returns None if the vacancy is kept (score, category and reasons set on v) or the rejection reason."""
        if self.geo.excludes_remote(v, v.get("market", "")):
            return REMOTE_OUTSIDE
        title = OFFICE_OF.sub(" ", v["title"])
        tl = title.lower()
        desc = v["description"].lower()
        text = tl + " . " + desc
        # a description that an import marked as cut off is never treated as a complete advert
        info = "full" if len(desc) >= FULL_ADVERT_CHARS and not v.get("partial") else ("extract" if desc else "none")
        tier, top = v["_tier"], v["_tier"] == "top"
        needs_intl = self.geo.needs_international(v["market"])
        low = tier == "low"          # a mid-level title: no team needed, scored lower (the owner, 17 Nov 2026)
        if IC_TEXT.search(desc) and not low and not v.get("_roles"):
            return "individual-contributor role (the advert says so)"
        good, gaps = [], []
        unknown = []                 # BM.7: what the advert does not say (shown as unknown on the card, never a minus)
        if IC_TEXT.search(desc):
            gaps.append("the advert says individual contributor (no direct reports)")

        seniority = {"top": self.w["executive"], "mid": self.w["director"], "reg": self.w["regional"],
                     "low": self.w.get("mid_level", 5)}[tier]
        good.append({"top": "executive-level title", "mid": "senior (director / head-of) title",
                     "reg": "regional manager / lead title", "low": "mid-level commercial title"}[tier])

        has_team = bool(MGMT_TEXT.search(desc))
        team = scaled(8 if has_team else (3 if top and info == "full" else 0), "team", self.w)
        if has_team:
            good.append("leads a team / sits in leadership")
        elif info == "full":
            gaps.append("no team leadership described")

        c_hits = found(self.lex["commercial_text"], desc)
        commercial = scaled(min(12, 6 + 2 * len(c_hits)), "commercial", self.w)
        if c_hits:
            good.append("commercial leadership (" + ", ".join(c_hits[:3]) + ")")

        s_hits = found(self.lex["strategic_text"], text)
        strategic = scaled(min(8, 2 * len(s_hits)), "strategic", self.w)
        if len(s_hits) >= 2:
            good.append("strategic responsibility (" + ", ".join(s_hits[:3]) + ")")
        elif info == "full":
            gaps.append("little strategic responsibility described")

        if found(self.lex["pnl_strong"], desc):
            pnl = 10
            good.append("P&L ownership")
        elif found(self.lex["pnl_weak"], desc):
            pnl = 6
            good.append("budget / revenue-target ownership")
        else:
            pnl = 0
            if info == "full":
                # BM.7: not stated is unknown, not a fault; it earns no points and takes none off
                gaps.append("unknown: the advert does not say whether the role owns a P&L or budget")
                unknown.append("P&L or budget")

        # international scope: Confirmed / Unclear / UK-domestic, from the advert text (see international_scope)
        v["intl"], intl, i_evidence, i_note = international_scope(title, v["description"], needs_intl)
        v["intl_points"], v["intl_basis"] = intl, ("advert text" if i_evidence else "")
        if v["intl"] == "Confirmed":
            q = i_evidence[0] if len(i_evidence[0]) <= 170 else i_evidence[0][:170].rsplit(" ", 1)[0] + "..."
            good.append(f"international responsibility stated in the advert (\"...{q.rstrip('.')}...\")")
        else:
            gaps.append(f"international scope {'unclear' if v['intl'] == 'Unclear' else 'UK-domestic'}: {i_note}")
            if v["intl"] == "Unclear" and not i_evidence and intl == INTL_NOT_STATED and info == "full":
                unknown.append("international scope")

        # industry relevance: the best-matching industry group from config.json
        industry, ind_name, telecom = 0, "", False
        core_one = None                 # the core industry (telecom) named once, by a word that is not generic
        for g in self.industries:
            hits = found(g["terms"], text)
            # one hit outside the title counts for half - unless it is a word found in almost any advert ('platform')
            pts = g["points"] if (len(hits) >= 2 or found(g["terms"], tl)) else (
                g["points"] * 0.55 if hits and hits[0] not in self.generic_industry else 0)
            if not pts:
                hits = []
            if g.get("core") and pts and pts < g["points"]:
                core_one = (g, hits)
            if pts > industry:
                industry, ind_name, ind_hits = pts, g["name"], hits
            telecom = telecom or (g.get("core") and bool(hits))
        if core_one and ind_name != core_one[0]["name"] and industry < core_one[0]["points"]:
            # Stage A, 18 Nov 2026 (the owner's own decisions): One large employer's 'Head of Cloud and Solution Sales' says 'Telecom' once and 'software',
            # 'cloud' often; it was labelled Software, scored 52 (not relevant) and the owner saved it. One clear telecom word TOGETHER WITH a
            # full match in another technology group is a telecom-technology employer: the core industry counts in full.
            industry, ind_name, ind_hits = core_one[0]["points"], core_one[0]["name"], core_one[1] + ind_hits
        industry = round(industry)
        bad_ind = found(self.unrelated, text) if not industry else []
        if industry:
            good.append(f"industry: {ind_name} ({', '.join(ind_hits[:3])})")
            if not telecom and self.outside["factor"] < 1:
                gaps.append(f"outside your core industries ({', '.join(self.core_names[:3]) or 'none named'}) - scored a little lower than a core role "
                            f"(points above {self.outside['pivot']:g} count at {self.outside['factor'] * 100:.0f}%)")
        elif info == "full" and bad_ind:
            gaps.append(f"industry outside your core sectors ({bad_ind[0]})")
        elif info == "full" and self.industries:
            # BM.7 (measured 29 Nov 2026): an advert that names no industry was held to 69, multiplied by 0.65 and counted as outside your
            # core industries, three minuses for something it does not say. It is unknown: no industry points, nothing taken off.
            gaps.append("unknown: the advert does not name its industry")
            unknown.append("industry")
        ind_unknown = "industry" in unknown
        # LEARN1 (30 Nov 2026): a profile made by today's setup names no industry groups, so ind_name is always empty and the 'Wrong industry'
        # reject reason taught nothing. The board's own sector for the employer (listed_sector) is the job's industry then; it gives no points.
        v["industry"] = ind_name or str(v.get("listed_sector") or "")

        hits = set(found(self.cv_terms, text))
        hits |= {t for t in self.cv_terms if t not in hits and found(self.lex["sv_synonyms"].get(t, []), text)}   # Swedish wording
        cv_hits = [t for t in self.cv_terms if t in hits and (telecom or t not in self.lex["sector_only_skills"])]
        transfer = scaled(min(10, 2 * len(cv_hits)), "cv_match", self.w) if self.cv_text or cv_hits else 0
        pnl = scaled(pnl, "pnl", self.w)
        intl_pts = scaled(intl, "international", self.w)
        v["cv_hits"] = cv_hits
        if cv_hits:
            good.append("matches your CV: " + ", ".join(cv_hits[:6]))
        elif info == "full":
            gaps.append("advert names none of the experience areas in your CV")

        if v.get("_roles"):
            return self._assess_own_roles(v, own_roles_title(v["title"], v.get("employer")), info, cv_hits)
        # rules that need the real advert
        if needs_intl and v["intl"] == "UK-domestic":
            return "confirmed UK-domestic scope: " + i_note
        if info == "full" and not low and not v.get("_roles"):       # mid-level roles seldom lead a team: shown as a gap, not rejected; a profile whose own roles are the gate (P6.4) has no leadership rule
            if not top and not has_team and not s_hits:
                return "director/manager title but no team or strategic responsibility in the advert"
            if not top and not has_team and (SELLER_DIRECTOR.search(title) or tier == "reg"):
                return "ordinary sales execution: sales title with no team to lead in the advert"
        if info == "full" and SALES_FLOOR_TEXT.search(desc) and not top:
            return "sales-floor / call-centre team management, not senior management"
        if info != "full":
            gaps.insert(0, "advert text not available - title only, no CV-based assessment possible" if info == "none"
                        else (v.get("partial_reason") or "only a short extract of the advert was available"))
        if v.get("user_import") and not v["location"]:
            gaps.append("location not known - check it in the advert")

        # every part and every later step is recorded, so the card can show how the number was reached
        sen_label = {"top": "executive title", "mid": "director / head-of title", "reg": "regional lead title",
                     "low": "mid-level title"}[tier]
        parts = [[f"seniority ({sen_label})", seniority], ["team leadership", team], ["commercial leadership", commercial],
                 ["strategic responsibility", strategic], ["P&L or budget", pnl], ["international scope", intl_pts],
                 [f"industry ({ind_name})" if ind_name else "industry (none found)", industry], ["matches your CV", transfer]]
        steps = []
        score = sum(p for _, p in parts)

        def step(label, new):
            nonlocal score
            if new != score:
                steps.append([label, score, new])
                score = new
        if info == "full" and not top and not has_team:
            step("no team in the advert: at most 69", min(score, 69))
        if bad_ind:
            step(f"unrelated industry ({bad_ind[0]}): at most 54", min(score, 54))
        # BM.7: no industry named is unknown, so neither the old cap at 69 for a missing industry, nor the outside-core factor, nor the
        # times-0.65 step below applies to it; an industry the advert does name still counts for or against.
        if info == "full" and not telecom and not bad_ind and not ind_unknown and not v.get("_open"):
            # Telecom, CPaaS and messaging are where the CV is credible (16 Nov 2026: 28 of the top 30 matches were
            # outside telecom, a risk-data GM at Dow Jones on top). Outside telecom every point above the pivot (50)
            # counts at the factor (60%): the order among such roles is kept, they sit clearly below a telecom role of
            # the same strength, the weak ones fall to low relevance. A plain cap at 79 made the best SaaS roles tie
            # with the best telecom roles. All three numbers are in config.json (matching > outside_core).
            o = self.outside
            new = round(o["pivot"] + (score - o["pivot"]) * o["factor"]) if score > o["pivot"] else score
            step(f"outside your core industries: points above {o['pivot']:g} count at {o['factor'] * 100:.0f}%, at most {o['cap']:g}",
                 min(new, round(o["cap"])))
        v["preferred"] = any(names_employer(x, v["employer"]) for x in self.preferred_names)
        if v["preferred"]:
            step("preferred employer", score + self.w["preferred_employer"])
            good.insert(0, "preferred employer")
        v["calc"] = {"parts": parts, "steps": steps}
        v["unknown"] = unknown
        v["role_type"] = ("Technology leadership" if v.get("_tech") else
                          "Executive responsibility" if top else
                          "Mid-level commercial role" if tier == "low" else
                          "Regional commercial leadership" if (REGION_IN_TITLE.search(title) or tier == "reg") else
                          "Senior functional leadership")
        v["seniority"] = {"top": "Executive", "mid": "Director / Head of", "reg": "Regional manager / lead",
                          "low": "Mid-level"}[tier]
        v["info"], v["score"], v["rule_score"] = info, max(0, min(100, score)), max(0, min(100, score))
        # upper-case only the first letter: str.capitalize() would lower-case the rest, including quotes
        # from the advert ("EMEA" became "emea")
        v["good"] = sentence(good)
        v["gaps"] = sentence(gaps) if gaps else ""
        v["ai"] = ""
        v["cv_assessed"] = bool(self.cv_text) and info == "full"
        # how this vacancy was assessed - shown in the report, never overstated
        v["basis"] = "Rule-based" if info == "full" else "Insufficient information"
        self._pay_floor(v)
        self.categorise(v)
        return None

    def _rung_against(self, rank):
        """The person's rung an advert of this rank is judged against: a search whose typed roles span head-of to chief asks for every rung between
        them, so an advert inside that range is at the person's level; above it, the top; below it, the lowest (CV5)."""
        lo, hi = self.person_rung, self.person_top
        if rank is None or lo is None or hi is None:
            return lo
        lo, hi = _intent.window(self.move, lo, hi)     # INTENT-01: widen takes in the two rungs below, a step up the rung above
        return min(max(rank, lo), hi)

    def _title_rung(self, title):
        """The rung the title's own words state (jf/levels.py ladder; the person's own level words count here, a title's rank is its rank), or None."""
        return _levels.advert_level(_titles.read_title(title, sorted(self._own_places())), "").rank

    def _own_places(self):
        """Lower-cased names of the places this profile looks in (its locations and areas)."""
        names = {str(k).lower() for k in (self.cfg.get("locations") or {})}
        for a in self.cfg.get("areas") or []:
            if isinstance(a, dict):
                names |= {str(a.get("name") or "").lower(), str(a.get("market") or "").lower()}
        return {n for n in names if n}

    def _assess_own_roles(self, v, title, info, _builtin_hits):
        """The score of a profile that names its own roles (stage C0, P6.4), made of the answers to the questions a person asks of an advert and multiplied, so that
        one bad answer sinks it: score = 100 x R x F x L x C. R role fit (jf/rolefit.py): is the title my kind of job. F field fit (jf/fieldfit.py): does the advert
        talk about what I have done. L level fit (jf/levels.py): is its level near mine. C how much of the advert was read (1 full text, 0.84 a short extract).
        Place is a gate, not points: a place the person did not choose scores 0. Every factor carries one plain reason line made by the rule that fired.
        Nothing here knows a profession, a city or an employer; the leadership model (team, P&L, international scope, industry) does not apply to this profile."""
        fit = v.get("_fit")                              # set by screen(): the role fit of this title
        R = fit.R if fit is not None else 1.0
        ff = _fieldfit.field_fit(self.profile, v["description"], self.specific, _fieldfit.CHANGE_FLOOR if self.direction in ("change", "starting") else None)      # the advert's own text: the title is already judged by the role fit
        read = _titles.read_title(title, self.rolefit.places)
        # A rank in a title the person asked for by name leads. Unmarked titles still use the advert's years.
        named = read._replace(scope=(), dropped=()) in self.rolefit.named_titles
        al = _levels.advert_level(read, v["description"], None if named else self.profile)
        lf = _levels.level_fit(al.rank, self._rung_against(al.rank))
        C = 1.0 if info == "full" else 0.84
        market = str(v.get("market") or "").strip().lower()
        places = self._own_places()
        place_ok = (not places) or (not market) or market in places or market == "remote" or any(p in market for p in places)
        good, gaps = [], []
        (good if (fit is None or fit.R >= 0.999) else gaps).append(fit.reason if fit is not None and fit.reason else "the title names a role you asked for")
        v["near_role"] = near_role(fit)
        if fit is not None and fit.R < 0.999 and fit.same_head and not fit.unaccounted and not v["near_role"]:      # MATCH-TRUST (audit id 86): a near-role title
            good.append("the title is close to a role you asked for")                                                # has its caution below; it is not also praised
        if v["near_role"]:
            gaps.append(near_role_reason(fit))
        # MATCH-TRUST (audit id 84): an advert whose text could not be compared with the CV (another language) says so as a caution, not as a reason it fits
        (good if ((ff.F >= 0.6 or ff.thin) and ff.reason != _fieldfit.OTHER_LANGUAGE) else gaps).append(ff.reason)
        if lf.reason and lf.L < 1:
            gaps.append(lf.reason)
        if place_ok:
            good.append("in a country you chose; the advert names no town" if v.get("place_unclear") else
                        "in a place you chose" if market and market != "remote" else "remote or no place stated")
        else:
            gaps.append("not in a place you chose (%s)" % v.get("market"))
        if info != "full":
            gaps.insert(0, "advert text not available - title only, no CV-based assessment possible" if info == "none"
                        else (v.get("partial_reason") or "only a short extract of the advert was available"))
        parts = [["role fit", round(100 * R)], ["field fit", round(100 * ff.F)], ["level fit", round(100 * lf.L)], ["how much of the advert was read", round(100 * C)]]
        score = round(100 * R * ff.F * lf.L * C)
        steps = [["role fit %.2f x field fit %.2f x level fit %.2f x advert read %.2f" % (R, ff.F, lf.L, C), 100, score]]
        sector_limited = False
        v["_sector_uncertain"] = False
        if self.search_sectors and not self.sector_must and info == "full":
            evidence = _sectors.divisions(v.get("listed_sector")) or _sectors.described_work(v["title"], v["description"])
            v["sector_preference"] = 0 if evidence & self.search_sectors else 2 if evidence else 1
        else:
            v.pop("sector_preference", None)
            v.pop("older_posting", None)
        if self.sector_must:
            declared = _sectors.divisions(v.get("listed_sector"))
            evidence = declared or _sectors.described_work(v["title"], v["description"] if info == "full" else "")
            if evidence and evidence.isdisjoint(self.search_sectors):
                cap = (self.cfg.get("scores") or {}).get("potential", 55) - 1
                reason = "the advert describes work outside your required sectors"
                steps.append([reason, score, min(score, cap)])
                gaps.append(reason)
                score = min(score, cap)
                sector_limited = True
            elif not evidence:
                v["_sector_uncertain"] = True
                gaps.append("the advert does not confirm one of your required sectors")
        if not place_ok:
            steps.append(["not in a place you chose: not shown as a match", score, 0])
            score = 0
        extract_only = info == "extract"
        v["calc"] = {"parts": parts, "steps": steps}
        # LEARN1 (30 Nov 2026): the industry is the board's own sector for the employer when it gave one (it was always empty here, so the
        # 'Wrong industry' reason taught nothing on a profile made by today's setup); it gives no points. The advert's level and the person's
        # are kept so the 'Too junior' reason can act on jobs below the person's level (jf/matching/learning.py).
        v["intl"], v["intl_points"], v["intl_basis"], v["preferred"] = "Unclear", 0, "", False
        v["industry"] = str(v.get("listed_sector") or "")
        v["advert_rank"], v["person_rank"] = al.rank, self._rung_against(al.rank)
        v["role_type"], v["seniority"] = "Your own roles", ("Level in the title" if al.source == "title" else "Level from the years asked" if al.source == "years" else "Not stated")
        v["info"], v["score"], v["rule_score"] = info, max(0, min(100, score)), max(0, min(100, score))
        v["rank_key"] = (float(score) if sector_limited else round(100 * R * ff.F * lf.L * C, 4)) if place_ok else 0.0
        v["cv_hits"] = list(ff.shared)
        v["good"], v["gaps"], v["ai"] = sentence(good), (sentence(gaps) if gaps else ""), ""
        v["cv_assessed"] = bool(self.cv_text) and info == "full"
        v["basis"] = "Rule-based" if info == "full" else ("Rule-based, short extract only" if extract_only else "Insufficient information")
        self._pay_floor(v)
        self.categorise(v)
        if extract_only and not v.get("review_reason"):
            v["review_reason"] = "scored from a short extract: the full advert text was not read"
        return None

    def _advert_country(self, v):
        """The advert's country as a two-letter code, '' when not known: the advert's own country field, else the country of the
        person's place it was found in (config locations). Used only to tell which currency 'kr' or '$' means."""
        for k in ("address_country", "country"):
            c = str(v.get(k) or "").strip()
            if len(c) == 2 and c.isalpha():
                return c.lower()
            if c and countries.code_any(c):
                return countries.code_any(c)
        loc = (self.cfg.get("locations") or {}).get(str(v.get("market") or ""))
        return countries.code_any(str((loc or {}).get("country") or "")) if isinstance(loc, dict) else ""

    def _pay_floor(self, v):
        """CV7 (Seat 39 / the owner, 30 Nov 2026): a pay the advert STATES below the person's floor (looking.pay_floor, jf/pay_floor) puts it
        below the pass line and says so; an advert that states no pay, or states it in another currency, is never moved (no guess)."""
        if not _pay_floor.floor(self.cfg):
            return
        got = _pay_stated.stated(str(v.get("title") or "") + "\n" + str(v.get("description") or ""), self._advert_country(v))
        v["pay_stated"] = got
        if not got or not _pay_floor.below(got["amount"], got["currency"], got["period"], self.cfg):
            return
        potential = ({"potential": 55, **(self.cfg.get("scores") or {})})["potential"]
        new = min(v["score"], potential - 1)
        why = PAY_BELOW_REASON
        if new != v["score"]:
            v.setdefault("calc", {"parts": [], "steps": []}).setdefault("steps", []).append([why, v["score"], new])
            v["score"] = v["rule_score"] = new
        v["gaps"] = sentence([g for g in [v.get("gaps", "").rstrip(".")] if g] + [why])

    def placeholder(self, v):
        """A job you imported as a bare link: there is no title or advert to judge, so it waits in
        'Needs review' with a note on how to complete it. It is not scored."""
        v.update(info="none", score=0, rule_score=0, intl="Unclear", intl_points=0, intl_basis="", industry="",
                 cv_hits=[], preferred=False, role_type="Not known yet", seniority="", ai="", cv_assessed=False,
                 basis="Insufficient information", category="Manual review",
                 review_reason="details needed: only the link was imported",
                 good="", gaps="Only the link was imported - open the advert and save the page (Ctrl+S) into the "
                              "import folder, or add its description with Add a job on the dashboard, to have it assessed.")
        v["title"] = v["title"] or f"LinkedIn job {v.get('source_id') or ''}".strip()

    def categorise(self, v):
        floor = {"excellent": 85, "good": 70, "potential": 55, "borderline_floor": 40, **(self.cfg.get("scores") or {})}   # defaults = today's config.json values
        if v["info"] != "full" and not (v["info"] == "extract" and v.get("_roles")):      # a profile with its own roles ranks an extract (W66)
            v["category"] = "Manual review"
            v["review_reason"] = "insufficient information"
        elif self.geo.needs_international(v["market"]) and v["intl"] == "Unclear" and floor.get("unclear_scope_to_review", False) and (
                v["score"] + 9 - v.get("intl_points", 0) >= floor["potential"] or not floor.get("review_only_possible_matches", True)):
            # Off since 16 Nov 2026 (the owner: 'why is Needs review still so high'): a role in a big city assessed in full whose
            # advert does not say whether it is international is now ranked like any other job, with the orange chip
            # 'International scope unclear' on its card. Needs review is kept for jobs that could not be judged.
            # Set "unclear_scope_to_review": true under "scores" in config.json to go back.
            # Needs review only if confirming the scope (worth 9 points) would make it a match. Before 16 Nov 2026 every
            # London role with unclear scope came here - 118 of 211 cards in one search - most of them too weak to
            # matter whatever the answer. The weaker ones are now 'Low relevance' (Rejected tab), still visible.
            v["category"] = "Manual review"
            v["review_reason"] = "international scope unclear"
        elif v.get("_sector_uncertain") and v["score"] >= floor["potential"]:
            v["category"] = "Manual review"
            v["review_reason"] = "the advert does not confirm one of your required sectors"
        elif v.get("intl_disputed"):
            v["category"] = "Manual review"
            v["review_reason"] = "international scope disputed: the advert text suggests yes, the AI reading says UK-domestic"
        else:
            s = v["score"]
            v["category"] = ("Excellent match" if s >= floor["excellent"] else "Good match" if s >= floor["good"]
                             else "Potential match" if s >= floor["potential"] else "Not relevant")
            # No 'benefit of the doubt' lift for unclear scope: tried on 16 Nov 2026, it added 39 weak jobs to New
            # matches. Such a job is ranked on its own score; below 'potential' it is under Low relevance, chip and all.
            v["review_reason"] = ""
        if v.get("place_other") and v["category"] != "Not relevant":      # M17-10: the advert's own place line names a town that is none of the person's places
            v["category"] = "Manual review"
            v["review_reason"] = "the advert says %s: check it is in or near one of your places" % v["place_other"]
        # 'UK / Hybrid', 'Sweden' in a country the person searches (v["place_unclear"], jf/profile/geo.py): the town is not stated, which is unknown,
        # not a fault (missing-fact-never-rejects). MATCH-TRUST (Seat 41, 1 Dec 2026, ONBOARD-AUDIT 8.2): the advert keeps the group its score gives it and the
        # card says "Only the country is named" (page.js, job_record country_only). Until then it went to Needs review, so the 20 jobs of the person's own kind that
        # named only Spain sat under Needs review while two off-field jobs with the same score were Good matches. A country outside the person's places is no place_unclear.

    def apply_ai(self, v, a, model):
        """Fold one local-AI reading into a vacancy. The model's verdicts can confirm the rule-based score or
        lower it (by at most 15) - never raise it, because in testing it was generous to almost every advert.
        The one thing it can add is international scope, and only by quoting a phrase that really is in the
        advert; the quote is checked here before it counts."""
        def get(k):
            return str(a.get(k, "")).strip().lower()

        def items(k):
            x = a.get(k) or []
            return [str(i).strip()[:170] for i in (x if isinstance(x, list) else [x]) if str(i).strip()][:3]
        role, fit, ind, seniority, ai_intl = get("role_type"), get("fit"), get("industry_fit"), get("seniority"), get("international_scope")
        rule = v["rule_score"]
        quote = re.sub(r"\s+", " ", str(a.get("international_evidence") or "")).strip(" \"'.")
        advert = re.sub(r"\s+", " ", v["description"]).lower()
        # 'regional' / 'region' alone is not multi-country (a region can lie inside one country) - same rule as above
        terms = SCOPE_STRONG + [t for t in INTL_WEAK if t not in ("regional", "region")]
        verified = len(quote) >= 12 and quote.lower() in advert and (
            bool(found(terms, quote.lower())) or len({COUNTRIES[c.lower()] for c in COUNTRY_RX.findall(quote)}) >= 2)
        v["intl_disputed"] = False
        if v["intl"] == "Unclear" and ai_intl == "confirmed" and verified:
            v["intl"], v["intl_basis"] = "Confirmed", "local AI reading, quote checked against the advert"
            # the same points the rules give confirmed scope (9 of 12), at the weight set under Scoring
            rule += scaled(9, "international", self.w) - scaled(v.get("intl_points", 0), "international", self.w)
            v["good"] = v["good"].rstrip(".") + f"; international responsibility found by the local AI and checked in the advert (\"{quote[:110]}\")."
            v["gaps"] = "; ".join(g for g in v["gaps"].rstrip(".").split("; ") if not g.lower().startswith("international scope")) or ""
            v["gaps"] = (v["gaps"] + ".") if v["gaps"] else ""
        elif v["intl"] == "Confirmed" and ai_intl in ("domestic", "uk_domestic") and self.geo.needs_international(v["market"]):
            v["intl_disputed"] = True
        # P&L: only believed with a phrase that really is in the advert and really is about a P&L / budget / revenue number
        pq = re.sub(r"\s+", " ", str(a.get("p_and_l_evidence") or "")).strip(" \"'.")
        pnl_ok = len(pq) >= 6 and pq.lower() in advert and bool(P_AND_L_WORDS.search(pq))
        pnl = get("p_and_l")
        if pnl == "explicit" and not pnl_ok:
            pnl = "claimed, but no phrase in the advert supports it"
        # seniority: 'executive' is only believed when the advert names a top-management reporting line or the title is one
        top_title = v.get("_tier") == "top"
        rep_to = str(a.get("reports_to") or "").lower()
        if seniority == "executive" and not top_title and not re.search(r"\b(ceo|chief|board|president|managing director|vd|koncernchef|styrelse)", rep_to):
            seniority = "senior_leadership"
        delta = {"partial": -5, "weak": -12}.get(fit, 0) + {"transferable": -3, "unrelated": -8}.get(ind, 0) \
            + {"middle_management": -6}.get(seniority, 0)
        score = max(rule - 15, rule + delta)
        note = ""
        if (role in ("sales_execution", "individual_contributor") or seniority == "individual_contributor") \
                and v.get("_tier") == "low":
            # you accept mid-level roles (17 Nov 2026): said on the card, not pushed down to not relevant
            note = " The AI reads this as an individual-contributor / sales-execution role (accepted: mid-level title)."
        elif role in ("sales_execution", "individual_contributor") or seniority == "individual_contributor":
            score = min(score, ({"potential": 55, **(self.cfg.get("scores") or {})})["potential"] - 1)
            note = " The AI reads this as an individual-contributor / sales-execution role, so it is ranked not relevant."
        before = v["score"]
        v["score"] = max(0, min(100, score))
        if v["score"] != before:
            v.setdefault("calc", {"parts": [], "steps": []})["steps"].append(
                ["local AI reading" + (f" ({fit} fit" + (f", {ind.replace('_', ' ')} industry" if ind else "") + ")" if fit else ""),
                 before, v["score"]])
        v["ai_role"] = role.replace("_", " ")
        pos, neg = items("positive_evidence"), items("negative_evidence")
        v["ai"] = (f"Local AI ({model}) read the full advert against {'your CV' if self.cv_text else 'the profile text'}. "
                   f"Fit: {fit or '?'}. Seniority: {seniority.replace('_', ' ') or '?'}; leads a team: {get('leads_team') or '?'}; "
                   f"commercial responsibility: {get('commercial_responsibility') or '?'}; P&L: {pnl or '?'}"
                   + (f" (\"{pq[:90]}\")" if pnl_ok else "") + "; "
                   + (f"reports to: {str(a.get('reports_to'))[:60]}; " if a.get("reports_to") else "")
                   + (f"manages: {str(a.get('team'))[:70]}; " if a.get("team") else "") +
                   f"international scope: {ai_intl.replace('_', '-') or '?'}; industry: {ind or '?'}. "
                   f"For: {'; '.join(pos) or 'nothing specific'}. Against: {'; '.join(neg) or 'nothing specific'}.{note}")
        v["basis"] = "Local AI + rules"
        self.categorise(v)

    # ---- the nightly crunch (devtools/local_crunch.py tasks occ2 and req2): occupation fit and hard limits (MATCHING-ALGORITHM steps 1, 2, 6)
    @property
    def occupation_targets(self):
        """The ISCO-08 groups of the occupations this person looks for: config.json matching > occupation_targets when given, else, only
        while occupation fit earns points (crunch settings top, same, near or far not 0), the groups the ESCO registry gives the profile's
        own titles (jf/limits.isco_groups). While the points are 0, the default since the 29 Nov measurement, the registry is not read, so
        it cannot feed scoring while some of its labels still fail the role-phrase rule (the registry guard test). An empty set switches
        the occupation step off. Worked out once, on first use, not for every search."""
        if self._targets is None:
            m = self.m
            given = {re.sub(r"\D", "", str(t))[:4] for t in (m.get("occupation_targets") or [])}
            if given:
                self._targets = {t for t in given if len(t) == 4}
            elif any(self.crunch.get(k) for k in ("top", "same", "near", "far")):
                titles = [t for t in (self.cfg.get("target_roles") or []) if isinstance(t, str)]
                titles += [t for k in TARGET_TITLE_KEYS for t in (m.get(k) or []) if isinstance(t, str)]
                self._targets = _limits.isco_groups(titles)
            else:
                self._targets = set()
        return self._targets

    def apply_crunch(self, v, crunch):
        """Fold what the local AI crunch read from this advert into its verdict, after the rules (and any kept AI reading).
        crunch: {"isco4", "occupation", "occupation_confidence", "requirements": [{"line", "class", "kind"}, ...]}, any part missing.
          - Hard limits first: a real requirement of a hard kind that the person's own CV contradicts (a language it does not name, a
            licence it says is missing) puts the job below the pass line and says why. Unknown never counts against a job; a wish never
            limits; a driving licence only counts where the work is driving or outside professional and office work (jf/limits.py).
            With limits "implied" the limits the advert implies are judged too; one that is only probable is shown, not counted.
          - Occupation fit: points for the advert's ESCO occupation against the person's target groups.
          - Basic office tools (the owner's rule, 29 Nov 2026): a line asking for MS Office, Excel or PowerPoint is never a gap and never
            hides a job on its own; it lowers the level only when the rest of the advert agrees (jf/limits.py junior_signal), and is
            ignored as boilerplate in a senior advert.
        Every change is a step in v["calc"], so the card shows it. -> the judged limits (also kept in v["hard_limits"])."""
        c, crunch = self.crunch, crunch or {}
        potential = ({"potential": 55, **(self.cfg.get("scores") or {})})["potential"]
        steps = v.setdefault("calc", {"parts": [], "steps": []})["steps"]
        # a second call (a re-score) starts again from the verdict the rules gave, so no step is counted twice (independent review); only
        # while the job is as this method left it: when the rules or an AI reading changed it since, their newer verdict is the start
        pre = v.get("_pre_crunch")
        if pre and [v.get(k) for k in ("score", "gaps", "basis", "category")] == list(pre.get("left") or ()):
            del steps[pre["steps"]:]
            for k in ("score", "gaps", "basis", "category", "review_reason"):
                if pre.get(k) is None:
                    v.pop(k, None)
                else:
                    v[k] = pre[k]
        else:
            v["_pre_crunch"] = {"steps": len(steps), **{k: v.get(k) for k in ("score", "gaps", "basis", "category", "review_reason")}}
        score = v["score"]
        isco4 = str(crunch.get("isco4") or "")
        conf = crunch.get("occupation_confidence")
        fit = _limits.occupation_fit(isco4, self.occupation_targets, crunch.get("occupation"), self.leadership_scorer) \
            if (conf is None or conf >= c["min_confidence"]) else ""
        v["occupation"], v["occupation_isco"], v["occupation_fit"] = str(crunch.get("occupation") or ""), isco4, fit
        if fit and c.get(fit):
            new = max(0, min(100, score + c[fit]))
            steps.append(["occupation read by the local AI (%s): %s" % (v["occupation"] or isco4,
                          {"top": "the head of a function you look for", "same": "one of the occupations you look for", "near": "close to the occupations you look for",
                           "far": "another kind of work than you look for"}[fit]), score, new])
            score = new
        # the advert's seniority as the domain crunch read it, against the person's level (not_stated or an unknown person level: nothing)
        sen = _advert_facts.seniority(crunch.get("seniority"))
        rung = _advert_facts.seniority_rung(sen)
        v["advert_seniority"] = sen if rung is not None else ""
        if rung is not None and self.person_rung is not None:
            d = rung - self._rung_against(rung)              # CV5 (Opus review): the same range as the own-roles level fit, so the card's two level lines agree
            # at the level or one rung above earns level_at; two or more above earns nothing (a junior is not lifted towards director
            # adverts: independent review, 30 Nov 2026; unmeasured, so 0 rather than a guess)
            key = "level_at" if d in (0, 1) else "level_below" if d == -1 else "level_far" if d <= -2 else ""
            # a step DOWN needs evidence (VERDICT-OCC2 review, blocker 2; BM.7: only a quoted conflict marks down): the reading's quote must name
            # a level, and a title at the head-of rung is believed over a lower reading ('Head of Charity Sales' read as manager, 'Industry Head').
            # A director or chief title read lower keeps the measured individual_below rule ('Sales Director' for a team of one), with its quote.
            title_r = self._title_rung(v.get("title", ""))
            down_ok = _quote_names_level(crunch.get("seniority_quote")) and not (title_r == _levels.HEAD_RUNG and rung < title_r)
            if d < 0 and not down_ok:
                key = ""
            if key and c.get(key):
                new = max(0, min(100, score + c[key]))
                say = _live_words.level_at if d == 0 else _live_words.level_above if d == 1 else _live_words.level_below
                steps.append([say(sen), score, new])
                score = new
            # verdict work (b): an advert read as an individual level (junior, mid, senior: no people to lead) below the person's level is not
            # their job, whatever its title says ('Sales Director' for a team of one); below the pass line, as an unmet hard limit is. An executive
            # title (CEO, COO, chief, VP: jf/titles.executive) is believed over the reading: 'CEO Through Acquisition' read as senior is still a CEO;
            # one that only serves the executive is not ('Assistant to the VP of Sales')
            ex = _titles.executive(v.get("title", ""))
            raw = str(crunch.get("seniority_raw") or crunch.get("seniority") or "").strip().lower()     # the AI's own word, kept beside the mapped one (devtools/verdict_bench.py load_facts)
            if (c.get("individual_below") and d < 0 and down_ok and self.person_rung >= 4 and sen in INDIVIDUAL_LEVELS and raw not in LEADING_WORDS
                    and (ex is None or ex.serves)):
                new = min(score, potential - 1)
                steps.append([_live_words.level_below_line(sen), score, new])
                score = new
            # CV5 (cause table B1): an advert read as a manager (rung 3) below a head-of person, whose title names no level of its own at the
            # person's rung or above ('Sales Manager', 'Commercial Manager'; not 'Head of Sales' or 'Sales Director', which the labels split both
            # ways), is below the pass line too. A manager leads people, so this is its own line, not 'leads no one'. Executive titles are believed.
            # only for a search the bench measured: typed leadership roles that all state their rank and reach director or above (not a typed
            # 'Sales Manager', a level from the CV or a choice, a Head Planner search: Opus review of 5d406aac)
            elif (c.get("manager_below") and d < 0 and down_ok and self.person_rung >= 4 and self.roles_ranked and (self.person_top or 0) >= _levels.TOP_RUNG
                    and sen not in INDIVIDUAL_LEVELS and rung < _levels.HEAD_RUNG and (ex is None or ex.serves)
                    and self._title_rung(v.get("title", "")) in (None,) + tuple(range(self.person_rung))):
                new = min(score, potential - 1)
                steps.append([_live_words.manager_below_line(sen), score, new])
                score = new
        # the advert's scope, for a person whose place asks for international scope
        sc = str(crunch.get("scope") or "")
        v["advert_scope"] = sc if sc in _advert_facts.pack()["scope_levels"] and sc != _advert_facts.NOT_STATED else ""
        if v["advert_scope"] and self.geo.needs_international(v.get("market")):
            wide = v["advert_scope"] in (_advert_facts.REGIONAL, "global")
            key = "scope_wide" if wide else "scope_narrow"
            if c.get(key):
                new = max(0, min(100, score + c[key]))
                steps.append([(_live_words.scope_wide if wide else _live_words.scope_narrow)(v["advert_scope"]), score, new])
                score = new
        # the owner's basic-tools rule: an everyday office-software line lowers the level only when the rest of the advert agrees
        # senior: the leadership model's tier where it applies; for a profile that names its own roles every advert that passes is tier
        # 'mid', so there the title's own level (jf/levels: senior or above) decides (independent review, 30 Nov 2026)
        if self.leadership_scorer:
            senior_title = v.get("_tier") in ("top", "mid")
        else:
            rank = _levels.advert_level(_titles.read_title(v.get("title", ""), sorted(self._own_places())), "", self.profile).rank
            senior_title = (rank or 0) >= 3
        senior = (senior_title or bool(MGMT_TEXT.search(str(v.get("description") or "").lower()))
                  or "P&L ownership" in str(v.get("good") or ""))
        v["junior_signal"] = _limits.junior_signal(crunch.get("requirements"), v.get("title", ""), isco4, senior)
        if v["junior_signal"] and c.get("junior"):
            new = max(0, min(100, score + c["junior"]))
            steps.append([v["junior_signal"], score, new])
            score = new
        # the employer's sector as the domain crunch read it (a checked quote only), against the sectors this search asks for: only 'other' counts; after every point step, so a must holds like a hard limit
        sec = str(crunch.get("sector") or "")
        v["sector_fit"] = _sectors.fit(self.search_sectors, sec)
        if v.get("_sector_uncertain") and v["sector_fit"]:
            v["_sector_uncertain"] = False
            self.categorise(v)
        v["advert_sector"] = sec if _sectors.divisions(sec) else ""
        if not v.get("industry") and v["advert_sector"]:
            # LEARN1 (30 Nov 2026): a profile made by today's setup has no industry groups, so the job's industry stayed empty and the
            # 'Wrong industry' reason taught nothing. The employer's sector as the crunch read it (a checked quote) is the job's industry then.
            v["industry"] = v["advert_sector"]
        if v["sector_fit"] == "other":
            new = min(score, potential - 1) if self.sector_must else max(0, min(100, score + c["sector_other"]))
            if new != score:
                steps.append([_live_words.sector_other(sec), score, new])
                score = new
        if self.sectors_no and _sectors.divisions(sec) and _sectors.divisions(sec) <= self.sectors_no:      # every division of the advert's sector is unwanted: a sector that only shares one (banking and insurance share 66) is not (Opus review)          # CV7: the employer's sector (a checked quote) is one the person does not want: below the pass line; a sector not read never is
            new = min(score, potential - 1)
            if new != score:
                steps.append([INDUSTRY_NO_REASON, score, new])
                score = new
        pay = v.get("pay_stated")                     # CV7 (Opus pass 2): the crunch's points above never lift a stated pay below the floor back over the line
        if pay and _pay_floor.below(pay["amount"], pay["currency"], pay["period"], self.cfg) and score > potential - 1:
            steps.append([PAY_BELOW_REASON, score, potential - 1])
            score = potential - 1
        res = {"unmet": [], "probable": [], "unknown": [], "not_counted": [], "met": 0}
        if c["limits"] != "off":
            lines = [x for x in (crunch.get("requirements") or []) if isinstance(x, dict)]
            if c["limits"] == "implied":
                lines = lines + _limits.implied_limits(v.get("title", ""), v.get("description", ""), [x.get("line") for x in lines
                                                       if x.get("class") == "real" and x.get("kind") in _limits.HARD_KINDS])
            res = _limits.judge(lines, self.person, isco4, v.get("title", ""), c["implied_language_limits"])
        v["hard_limits"] = res
        notes = []
        if res["unmet"]:
            why = "; ".join(dict.fromkeys(x["why"] for x in res["unmet"]))
            new = min(score, potential - 1)
            steps.append(["hard limit not met (%s): below the pass line" % why, score, new])
            score = new
            notes.append("hard limit not met: " + why)
        for x in res["probable"]:
            notes.append("check the language: " + (x["why"] or x["line"]))
        if v["junior_signal"]:
            notes.append(v["junior_signal"])
        # the advert's language: a fact on the card, never a filter and never points (the owner, 30 Nov 2026; adverts are never translated).
        # Noted only when the CV lists its languages and this one is not among them.
        lang = _limits.text_language(v.get("description", ""))
        v["advert_language"] = lang
        v["advert_language_unlisted"] = bool(lang and self.person["languages_listed"] and lang not in self.person["languages"])
        if v["advert_language_unlisted"]:
            notes.append(_live_words.advert_written_in(_limits.LANGUAGE_NAMES.get(lang, lang)))
        if notes:
            v["gaps"] = sentence(notes + [g for g in str(v.get("gaps") or "").rstrip(".").split("; ") if g])
        if score != v["score"]:
            v["score"] = score
            v["basis"] = (v.get("basis") or "Rule-based") + " + local AI crunch"
            self.categorise(v)
        v["_pre_crunch"]["left"] = [v.get(k) for k in ("score", "gaps", "basis", "category")]    # how this method left the job (see the start)
        return res

    # ---- local AI readings kept between searches (state/ai_readings.json, a cache: deleting it only means re-reading)
    # Before 16 Nov 2026 a reading lasted one search: at the next search the job was no longer 'fresh', was not read
    # again and went back to its rule score. Now the model's ANSWER is kept and folded in again through apply_ai, so
    # every check (quoted P&L, reporting line, scope quote) runs on today's advert text and rule score.
    def ai_fingerprint(self, v, model):
        """Changes when the advert text, the CV or the model changes; the old reading is then not used."""
        raw = "\n".join((model, self.cv_text or cv_summary.fallback(self.cfg), v.get("title", ""), v.get("description", "")))
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]

    def apply_stated_languages(self, v, requirements):
        """Keep a known mandatory-language mismatch below the match line after all ranking adjustments."""
        if self.crunch["limits"] == "off":
            return
        result = _limits.stated_languages(requirements, self.person)
        if not (result["met"] or result["unmet"] or result["probable"] or result["unknown"]):
            return
        stored = v.get("hard_limits")
        if stored:
            for status in ("unmet", "probable", "unknown", "not_counted"):
                stored[status] = list({(item["kind"], item["line"]): item
                                       for item in stored[status] + result[status]}.values())
        else:
            v["hard_limits"] = result
        unmet = result["unmet"]
        if not unmet:
            return
        why = "; ".join(dict.fromkeys(item["why"] for item in unmet))
        before = v["score"]
        v["score"] = min(before, (self.cfg.get("scores") or {}).get("potential", 55) - 1)
        if v["score"] != before:
            v["calc"]["steps"].append(["hard limit not met (%s): below the pass line" % why, before, v["score"]])
        note = "hard limit not met: " + why
        if note not in (v.get("gaps") or "").lower():
            v["gaps"] = sentence([note, v.get("gaps") or ""])
        self.categorise(v)

    def apply_saved_facts(self, jobs, table=None):
        """The live verdict reads the crunch's saved facts (jf/crunch_facts.py), the way devtools/verdict_bench.py folds them in: after the
        rules and any AI reading, apply_crunch for each job whose content has a line in the store. A job with no line is left as it is
        (a missing fact never marks down). table: {content key: facts}, default the profile's store. -> the keys of the jobs changed."""
        from jf import crunch_facts
        table = crunch_facts.for_profile() if table is None else table
        done = []
        if not table:
            return done
        for v in jobs:
            f = table.get(crunch_facts.content_key(v))
            if f:
                self.apply_crunch(v, f)
                done.append(v.get("key"))
        return done

    def reuse_ai(self, jobs, store, today):
        """Fold in the kept readings that still fit the advert, CV and configured model. -> keys reused."""
        model = (self.cfg.get("ollama") or {}).get("model", "")
        used = set()
        for v in jobs:
            e = store.get(v["key"])
            if not e or v.get("info") != "full" or e.get("model") != model or e.get("h") != self.ai_fingerprint(v, model):
                continue
            try:
                self.apply_ai(v, e["a"], model)
            except Exception as err:    # a damaged entry is simply read again
                from jf.core import errlog
                errlog.warn("local AI: using a kept reading (state\\ai_readings.json)", err,
                            f"{v.get('title', '')} - {v.get('employer', '')}: the advert is read again.")
                continue
            try:
                d = datetime.fromisoformat(e["when"])
                when = f"{d.day} {d:%b %Y}"
            except (KeyError, TypeError, ValueError):
                when = "an earlier search"
            v["ai"] += f" (Read on {when}.)"
            e["seen"] = today
            used.add(v["key"])
        return used

    def remember_ai(self, jobs, store, today, keep_days=120):
        """Keep this search's new readings; forget readings of jobs not seen for keep_days. -> number kept now."""
        n = 0
        for v in jobs:
            got = v.pop("_ai_answer", None)
            if got:
                a, model = got
                store[v["key"]] = {"h": self.ai_fingerprint(v, model), "model": model, "a": a, "when": today, "seen": today}
                n += 1
        cutoff = (datetime.fromisoformat(today) - timedelta(days=keep_days)).date().isoformat()
        for k in [k for k, e in store.items() if (e.get("seen") or "") < cutoff]:
            del store[k]
        return n

    def industry_guide(self):
        """The industry_fit rule of the AI prompt, from the profile's own industry groups (matching > industries): 'core' groups are core,
        the others adjacent, anything else the CV can serve transferable. No industry is named in code (ST.10, D-26)."""
        core = [g.get("name", "") for g in self.industries if g.get("core") and g.get("name")]
        adjacent = [g.get("name", "") for g in self.industries if not g.get("core") and g.get("name")]
        return ("core = " + (", ".join(core) if core else "the industry the CV mainly shows")
                + "; adjacent = " + (", ".join(adjacent) if adjacent else "a closely related industry")
                + "; transferable = any other industry the CV can credibly serve; unrelated = none of these.")

    def ai_prompt(self, v, background):
        """The text sent to the local model for one advert."""
        return (
            f"{background}\n\nVACANCY\nTitle: {v['title']}\nEmployer: {v['employer']}\nLocation: {v['location']}\n"
            f"Advert: {v['description'][:5000]}\n\n"
            "You are screening this vacancy for the candidate. Compare what the ROLE actually does (its "
            "responsibilities) with what the CV actually shows. Shared keywords are NOT evidence. Answer ONLY "
            "with JSON:\n"
            '{"seniority": "executive" | "senior_leadership" | "middle_management" | "individual_contributor",\n'
            ' "role_type": "executive" | "senior_functional_leadership" | "regional_commercial_leadership" | '
            '"sales_execution" | "individual_contributor",\n'
            ' "leads_team": "yes" | "no" | "unclear",\n'
            ' "commercial_responsibility": "owns" | "contributes" | "none",\n'
            ' "reports_to": "<who the role reports to, copied from the advert; empty if the advert does not say>",\n'
            ' "team": "<who the role manages, copied from the advert, e.g. \'a team of 8 account executives\'; empty if nobody>",\n'
            ' "p_and_l": "explicit" | "implied" | "none",\n'
            ' "p_and_l_evidence": "<the phrase, copied word for word from the advert, that gives the role a P&L, a budget or '
            'a revenue number it is accountable for; empty if there is none>",\n'
            ' "international_scope": "confirmed" | "unclear" | "domestic",\n'
            ' "international_evidence": "<a phrase copied word for word from the advert that states the role\'s '
            'multi-country, regional or global responsibility; empty if there is none>",\n'
            ' "industry_fit": "core" | "adjacent" | "transferable" | "unrelated",\n'
            ' "fit": "strong" | "good" | "partial" | "weak",\n'
            ' "positive_evidence": ["<specific: a responsibility in the advert and the CV experience that matches '
            'it>", "..."],\n'
            ' "negative_evidence": ["<specific: something the advert requires that the CV does not show, or a way '
            'the role is below or outside the candidate\'s level>", "..."]}\n'
            "Rules. seniority - decide it from reports_to and team, never from the job title: executive = sits in the "
            "company's or country's top management (C-level, managing director, country head, or reports to the CEO or "
            "board); senior_leadership = runs a whole function or region and manages other managers; middle_management = "
            "manages a team of individual contributors, one site, one shop or one sales team (a store manager, a team "
            "manager and most 'regional sales managers' are middle_management); individual_contributor = manages nobody. "
            "Most adverts are NOT executive. p_and_l = 'explicit' only with a phrase in p_and_l_evidence; a sales target "
            "alone is 'implied'; otherwise 'none'. "
            "sales_execution = carries a personal quota and manages no team. A role selling as an "
            "individual is 'weak' whatever its title says. 'strong' requires ALL of: leads a team or business "
            "unit, owns commercial results, and an industry the CV shows. international_scope describes the "
            "role's own responsibility, not the size or footprint of the employer. industry_fit: " + self.industry_guide() + " At most 3 short items per list. "
            "Judge only from what is written. British English.")

    # ---- optional: local AI reading of the advert against the CV
    def ai_review(self, jobs, stats):
        """Asks the local Ollama model to classify each advert against the CV. It returns categories, not a
        score (in testing its scores were 70-85 for almost everything). A failure never stops the search."""
        c = self.cfg.get("ollama") or {}
        stats["ai"] = {"model": "", "reviewed": 0, "failed": 0, "cv_used": bool(self.cv_text)}
        if not c.get("enabled", True):
            return "switched off in your settings"
        url = c["url"].rstrip("/")
        from jf.ai import providers as ai_providers          # reviewer item 39: the one gate for every call that carries CV text
        if not ai_providers.local_url(url):
            return "skipped - the Ollama address in config.json is not on this PC"
        if not ai_providers.local_model(c.get("model")):
            return "skipped - the Ollama model in config.json is a cloud model, so it is not on this PC"
        try:
            r = requests.get(url + "/api/tags", timeout=4)
            r.raise_for_status()
            models = [x["name"] for x in r.json().get("models", [])]
        except Exception as e:      # second batch item 2: the real cause, not always "not running"
            from jf.core import errlog
            errlog.warn("local AI: asking Ollama for its models", e, f"Address {url}; rule-based assessment used.")
            return f"{ai_cause(e, url)} - rule-based assessment used. To use it: {ai_fix(e)}"
        model = c.get("model", "")
        if model not in models:
            return (f"model '{model}' is not installed in Ollama - rule-based assessment used "
                    f"(installed: {', '.join(models[:6]) or 'none'}). {ai_fix(None, model)}")
        stats["ai"]["model"] = model
        background = (f"CANDIDATE CV (full text):\n{self.cv_text[:9000]}" if self.cv_text
                      else f"CANDIDATE PROFILE:\n{cv_summary.fallback(self.cfg)}")
        todo = jobs[: c.get("max_jobs", 25)]
        streak = 0
        for n, v in enumerate(todo, 1):
            say(f"    AI reading {n}/{len(todo)}: {v['title'][:60]}")
            prompt = self.ai_prompt(v, background)
            try:
                from jf import ai         # R.2 M5: every call to the local AI goes through jf.ai.ask_local
                a = json.loads(ai.ask_local({"ollama": c}, [{"role": "user", "content": prompt}], model=model, temperature=0, json_format=True))
                self.apply_ai(v, a, model)
                v["_ai_answer"] = (a, model)        # kept by remember_ai, so the reading outlasts this search
                stats["ai"]["reviewed"] += 1
                streak = 0
            except Exception as e:
                stats["ai"]["failed"] += 1
                streak += 1
                say(f"      AI reading failed ({short_err(e)}) - keeping the rule-based assessment")
                from jf.core import errlog
                errlog.warn("local AI: reading an advert", e, f"Model {model}; {v.get('title', '')} - {v.get('employer', '')}")
                if streak >= 3:
                    say("      three failures in a row - skipping the remaining AI readings")
                    break
        a = stats["ai"]
        return (f"{a['reviewed']} of {len(todo)} vacancies read locally by {model} "
                f"{'together with your CV' if self.cv_text else 'with the profile text (no CV read)'}"
                + (f"; {a['failed']} failed and kept their rule-based assessment" if a["failed"] else ""))
