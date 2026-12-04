"""INTENT-01 (the owner, 29 Nov and 1 Dec 2026): the move a search is for. Every search starts from the move the person wants, asked in plain
words ("What move are you looking for?", catalogue rows intent.* in packs/i18n): the same level, a step up, sideways, widen my search, or a new direction.
'widen' (the owner, 1 Dec 2026: never called a step down on screen) takes in jobs one or two levels below the CV and the nearby roles that use
the same skills, without marking them down; it widens downward only, so the CV-level jobs are still found and scored as before.
'same' is the default and is what every search that never answered means, so a search saved before INTENT-01 scores as it did.

The move shapes three things, each read through this module only:
- the levels searched and scored: window() widens the person's rung range on the jf/levels.py ladder (Matcher._rung_against is the one hook
  every level check goes through): widen takes in the two rungs below the CV's level, so those adverts are at the person's level and
  never marked down; a step up takes in the rung above; a new direction the rung below (a newcomer to a field often starts one rung lower);
- the direction the scorer already knows (jf/matching: a new direction is scored as a change, its CV being the old field);
- the roles suggested from the CV (jf/role_ideas.explain move=).
Published practice: LinkedIn's Open to Work and Indeed's job preferences ask for the job wanted, not the job held; outplacement career-transition
guides (step up, lateral move, step down, career change) name these same moves. Pure; no profession, place or person is named here."""
import json
from pathlib import Path

MOVES = ("same", "step_up", "sideways", "widen", "new")
DEFAULT = "same"
PACK = Path(__file__).resolve().parent.parent / "packs" / "intent_moves.json"
LOW_RUNG, TOP_RUNG = 0, 5            # jf/levels.py ladder: entry .. top
# (rungs below the lowest, rungs above the highest) the move adds to the person's range
WIDEN = {"same": (0, 0), "sideways": (0, 0), "step_up": (0, 1), "widen": (2, 0), "new": (1, 0)}
# the scorer's direction (jf/matching) each move implies; 'starting' (no work history) is kept whatever the move
DIRECTION = {"same": "stay", "step_up": "stay", "widen": "stay", "sideways": "sideways", "new": "change"}


def move_of(looking):
    """The move of a search's 'looking' block: a known id, else 'same'."""
    m = (looking or {}).get("move") if isinstance(looking, dict) else None
    return m if m in MOVES else DEFAULT


def stated(looking):
    """True when the search answered the question (a known move is stored)."""
    return isinstance(looking, dict) and looking.get("move") in MOVES


def direction(looking):
    """The scorer's direction for a search: the stored direction whenever one is stored (Settings edits it on its own, so a later choice there
    is never overridden by an older move: Opus review), else the direction the move implies, else ''. The builder saves both together
    (setup looking_for writes the move's direction), so they agree unless the person changed one later."""
    lk = looking if isinstance(looking, dict) else {}
    d = str(lk.get("direction") or "")
    if d or not stated(lk):
        return d
    return DIRECTION[lk["move"]]


def window(move, lo, hi):
    """(lo, hi): the person's rung range widened by the move, held to the ladder. Unknown (None) stays unknown: a move never invents a level."""
    if lo is None or hi is None:
        return lo, hi
    down, up = WIDEN.get(move if move in MOVES else DEFAULT, (0, 0))
    return max(LOW_RUNG, min(int(lo), int(lo) - down)), min(TOP_RUNG, max(int(hi), int(hi) + up))


def question(lang=None):
    """{"question", "default", "choices": [{"id", "label", "hint"}]} in the catalogue language asked (en-GB, sv-SE ...; English where a row is
    missing, jf/i18n). Each catalogue row is named in full, so the unused-keys check sees it."""
    from jf import i18n
    words = {"same": (i18n.t("intent.same", lang), i18n.t("intent.same_hint", lang)),
             "step_up": (i18n.t("intent.step_up", lang), i18n.t("intent.step_up_hint", lang)),
             "sideways": (i18n.t("intent.sideways", lang), i18n.t("intent.sideways_hint", lang)),
             "widen": (i18n.t("intent.widen", lang), i18n.t("intent.widen_hint", lang)),
             "new": (i18n.t("intent.new", lang), i18n.t("intent.new_hint", lang))}
    return {"question": i18n.t("intent.question", lang), "default": DEFAULT,
            "choices": [{"id": m, "label": words[m][0], "hint": words[m][1]} for m in MOVES]}


_FIELDS = {}


def _fields():
    """{field: [ISCO prefixes]} from the pack, read once per pack version."""
    try:
        key = PACK.stat().st_mtime_ns
    except OSError:
        key = None
    if key not in _FIELDS:
        _FIELDS.clear()
        _FIELDS[key] = _read_fields()
    return _FIELDS[key]


def _read_fields():
    try:
        d = json.loads(PACK.read_text(encoding="utf-8-sig")).get("fields") or {}
    except (OSError, ValueError, AttributeError):
        d = {}
    return {k: [str(p) for p in v] for k, v in d.items() if not k.startswith("_") and isinstance(v, list)}


def starter_excludes():
    """(words, ISCO unit groups) a first job never carries (packs/intent_moves.json 'starter_excludes'; WALK-OWED R-W2-1)."""
    try:
        d = json.loads(PACK.read_text(encoding="utf-8-sig")).get("starter_excludes") or {}
    except (OSError, ValueError, AttributeError):
        d = {}
    return ({str(w).lower() for w in d.get("words") or () if str(w).strip()}, {str(c) for c in d.get("isco") or ()})


def starter_words_shown(lang):
    """(whole words, word endings, exempt endings) of rank and supervision in the name a card shows in the CV's language `lang` (starter_excludes
    'by_language'; a pack word '*x' is an ending, '!x' an ending that is never a rank: Zugbegleiter ends in -leiter). Empty for a language the
    pack does not list; the English words (starter_excludes) apply to every name."""
    try:
        d = (json.loads(PACK.read_text(encoding="utf-8-sig")).get("starter_excludes") or {}).get("by_language") or {}
    except (OSError, ValueError, AttributeError):
        d = {}
    ws = [str(w).lower() for w in (d.get(str(lang or "")[:2]) or ()) if str(w).strip()]
    return ({w for w in ws if w[0] not in "*!"}, tuple(w[1:] for w in ws if w.startswith("*")), tuple(w[1:] for w in ws if w.startswith("!")))


def field_of(isco):
    """The field family of an ISCO-08 unit group (packs/intent_moves.json 'fields', longest prefix wins), or '' when none names it."""
    s, best, bp = str(isco or ""), "", 0
    for name, prefixes in _fields().items():
        for p in prefixes:
            if s.startswith(p) and len(p) > bp:
                best, bp = name, len(p)
    return best
