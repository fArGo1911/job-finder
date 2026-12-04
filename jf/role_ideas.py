"""BORROWED from ESCO (occupation-skill links, packs/esco_skills.json) and BORROWED from O*NET (Related Occupations, Job Zones), as data.
Roles you could move to (S4.20, W56, FABLE-CV F1, PROFILE-01, CAREER-EXPLORER-01): the jobs next door to what the person has done, from occupation
data, bound to the person's level, for any profession and any CV language the packs carry.

How (published practice: O*NET Related Occupations from task, knowledge and title similarity, Dahlke et al. 2022; ESCO occupation-skill links;
CareerBERT's check against labelled CVs; details in devtools/build_role_neighbours.py):
1. The CV's own titles -> ESCO occupations (jf/occupations.resolve, every language of the name packs).
2. Their neighbours from packs/occupation_neighbours.json: occupations that share ESCO skills, with a bonus where O*NET lists them as related.
3. Level-bound: a neighbour more than one ISCO skill level below the person's own occupation is left out (unless the person chose to step down),
   and the person's seniority from the CV (jf/cv_facts.level) holds a director to management roles and keeps a starter off them.
4. The reason is what the data says: 'N shared skills', N being the ESCO skills the two occupations share, each listed by name in the CV's language
   where the pack has it. A neighbour sharing fewer than the pack's min_shared_skills is never offered.
No AI, no network, no occupation named in code (D-24): the names come from the ESCO packs. The person decides: cards are shown unticked.

packs/role_activities.json (the old hand-written activity words) is no longer used for ideas; jf/fieldfit still reads it through load()."""
import json
from pathlib import Path

from . import cv_facts, cvprofile, intent, occupations, rolephrase

PACKS = Path(__file__).resolve().parent.parent / "packs"
PACK = PACKS / "role_activities.json"               # fieldfit's activity words (load() below); not used for ideas
NEIGHBOURS = PACKS / "occupation_neighbours.json"
SKILLS = PACKS / "esco_skills.json"
SKILL_LEVEL = {"1": 4, "2": 4, "3": 3, "4": 2, "5": 2, "6": 2, "7": 2, "8": 2, "9": 1, "0": 3}   # ISCO-08 skill level per major group (ILO)
SUB_MAJOR_LEVEL = {"14": 3}      # ISCO-08: hospitality, retail and other services managers are skill level 3 (ACTOR-REVIEW: a director got shop manager)


def skill_level(isco):
    """The ISCO-08 skill level of a unit group: its sub-major group's where ISCO sets one apart, else its major group's."""
    s = str(isco or "")
    return SUB_MAJOR_LEVEL.get(s[:2], SKILL_LEVEL.get(s[:1], 3))
TOP_RUNG = 5                     # jf/titles ladder: director, chief, vice president
LEAD_RUNG = 4                    # head, lead, principal
ENTRY_RUNG = 1                   # trainee, graduate, junior, assistant
SENIOR_RUNG = 3                  # senior, deputy and up: never a first job (R-W2-1)
STARTER_LESS = 2                 # a first job in the person's own field may share this many fewer skills than the floor (never under 3): a
                                 # starter has done less of the work, so a coordinator's card sharing 4 skills is still a first job (resZ MEDIUM 3)
PER_GROUP = 2                    # cards per ISCO unit group
SHOW_SKILLS = 5                 # skills named on a card; 'shown' is that short list, 'more' how many are left out, the count n is all of them, the full list is in 'skills'
_CACHE = {}


def _read(path):
    p = Path(path)
    try:
        key = (str(p), p.stat().st_mtime_ns)
    except OSError:
        return {}
    if key not in _CACHE:
        try:
            _CACHE[key] = json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            _CACHE[key] = {}
    d = _CACHE[key]
    return d if isinstance(d, dict) else {}


def load(path=None):
    """(min_hits, roles) of the old activity pack, for jf/fieldfit only."""
    try:
        d = json.loads(Path(path or PACK).read_text(encoding="utf-8-sig"))
        return int(d.get("min_hits", 3)), [r for r in d.get("roles", []) if r.get("role") and r.get("keywords")]
    except (OSError, ValueError, AttributeError, TypeError):
        return 3, []


def min_shared(pack=None):
    """The least number of shared ESCO skills a card needs (pack data, chosen from the fixture measure); 3 when the pack is missing."""
    try:
        return max(1, int(_read(pack or NEIGHBOURS).get("min_shared_skills", 3)))
    except (TypeError, ValueError):
        return 3


def languages(skill_pack=None):
    """The languages the skill pack names skills in (the languages a CV can get ideas in)."""
    return [str(x) for x in _read(skill_pack or SKILLS).get("languages", [])]


def cv_language(text):
    """The CV's language code ('en' for English), or '' when it is in no language this program can read (too short counts as English)."""
    lang = cvprofile.language_of(text)
    if lang:
        return lang
    return "" if cvprofile.is_english(text) is False else "en"


def near_codes(esco_code, pack=None):
    """The ESCO codes the occupation data lists next door to one occupation (any level; at least the pack's min_shared_skills shared); empty when unknown."""
    nb = _read(pack or NEIGHBOURS).get("occupations")
    row = nb.get(str(esco_code)) if isinstance(nb, dict) else None
    floor = min_shared(pack)
    out = set()
    for x in (row.get("near") if isinstance(row, dict) else None) or []:
        try:
            if int(x[1]) >= floor:
                out.add(str(x[0]))
        except (TypeError, ValueError, IndexError):
            continue                         # a damaged row is skipped, never an error
    return out


def _in_cv(skill, cv_low):
    """True when every longer word of a skill's name is in the CV (whole words): the CV itself names the skill."""
    ws = [w for w in cvprofile._TOKEN.findall(str(skill).lower()) if len(w) > 3]
    return bool(ws) and all(" %s " % w in cv_low for w in ws)


def _own(own_titles, starter=False):
    """[(title, best occupation)] for the titles that resolve; the best option only (jf/occupations ranks the person's choice first).
    `starter` (resZ review MEDIUM 3): when the best options tie (same score), a person just starting out takes the reading that is not a
    management role ('Logistics Coordinator' ties logistics and distribution manager with forwarding operations coordinator); a clear first
    option is kept as it is."""
    out = []
    for t in own_titles or ():
        opts = occupations.resolve(t)
        if not opts:
            continue
        best = opts[0]
        if starter and str(best.get("isco") or "").startswith("1"):
            top = best.get("score") or 0
            best = next((x for x in opts if (x.get("score") or 0) >= top and not str(x.get("isco") or "").startswith("1")), best)
        out.append((str(t), best))
    return out


def _rung(text):
    try:
        f = cv_facts.level(text)
    except Exception as e:       # noqa: BLE001 - a CV the level reader cannot read gives no level, never an error
        from jf.core import errlog
        errlog.warn("role ideas: reading the CV's level", e, "No level was used; the move ideas are not held to a level.")
        f = None
    return f.get("rung") if isinstance(f, dict) else None


def _fits(isco, label, own_level, rung, step_down):
    lv = skill_level(isco)
    if lv > own_level + 1:
        return False                         # two skill levels up is a different career, not a move
    if not step_down and lv < own_level - 1:
        return False                         # more than one level down only when the person chose to step down
    manager = str(isco).startswith("1")
    if rung is not None and not step_down:
        if rung >= TOP_RUNG and (not manager or lv < 4):
            return False                     # a director is offered management roles, not shop-floor management (ISCO 14)
        if rung >= LEAD_RUNG and not manager and lv < 3:
            return False
    if rung is not None and rung <= ENTRY_RUNG and manager:
        return False                         # a starter is not offered management roles
    return rolephrase.is_role_phrase(label)   # an ESCO label that does not read as a job title is never shown (Fable's R6 rule)


def _starter_keeps(isco, label, own_level, shown="", lang=""):
    """WALK-OWED R-W2-1: a person just starting out is offered first jobs. No management role (ISCO-08 major group 1), no supervisor unit group,
    nothing above the skill level of the work they named, and no occupation whose ESCO English name (`label`) or the name the card shows in the
    CV's language (`shown`, `lang`; resZ review: 'Enterprise Architecture Manager/Managerin' passed on its English name 'enterprise architect')
    holds a word of rank senior or above on the level ladder (every language it holds) or a rank/supervision word of packs/intent_moves.json
    'starter_excludes' (the English words for both names, the CV language's words and word endings for the shown one).
    Any occupation, any country: only ISCO groups and the packs decide."""
    words, groups = intent.starter_excludes()
    if str(isco).startswith("1") or str(isco) in groups or skill_level(isco) > own_level:
        return False
    from . import titles
    lad = titles.ladder()
    own_words, endings, exempt = intent.starter_words_shown(lang)

    def ranked(name, extra=frozenset(), ends=(), free=()):
        return any(w in words or w in extra or (lad.get(w) or 0) >= SENIOR_RUNG or (ends and w.endswith(ends) and not (free and w.endswith(free)))
                   for w in cvprofile._TOKEN.findall(str(name or "").lower()))
    return not ranked(label) and not ranked(shown, own_words, endings, exempt)


def _move_of_direction(move, direction):
    """The move the setup's direction implies when no move was answered (the setup page sends only the direction): Move sideways is sideways.
    Change direction is handled in explain (the new-direction cards first, then the jobs next door); Stay and Just starting out add no move."""
    if move is not None:
        return move
    return {"sideways": "sideways"}.get(str(direction or ""))


def _move_keeps(move, isco, own):
    """INTENT-01: whether a neighbour suits the move. own: [(title, occupation)] of the CV's titles. None (no move answered) and sideways keep
    every neighbour that fits the level (today's cards); widen is the step_down level rule; a step up keeps roles above the CV's skill level
    and management roles for a person who does not manage yet, and general management (ISCO 11) for a manager; a new direction
    keeps only roles outside every ISCO sub-major group of the CV's occupations (another kind of work, reached by the shared skills)."""
    if move == "step_up":
        lv = skill_level(isco)
        mine = max(skill_level(o["isco"]) for _, o in own)
        if any(str(o["isco"]).startswith("1") for _, o in own):
            return str(isco).startswith("11")    # a manager's step up beyond their own title one level up (the level window) is general management
        return str(isco).startswith("1") or lv > mine
    if move == "new":
        mine = {intent.field_of(o["isco"]) for _, o in own}
        f = intent.field_of(isco)
        return str(isco)[:2] not in {str(o["isco"])[:2] for _, o in own} and not (f and f in mine)
    return True


def _siblings(o, my_skills, nb, floor):
    """resZ review MEDIUM 3: for a person just starting out, the other occupations of the CV occupation's own ISCO-08 unit group (the same kind
    of work at the same level), each as a near row [code, shared skills, overlap score] with at least `floor` skills shared: a graduate whose
    jobs next door are all managers still has first jobs in their own group (the starter rules still apply). The jobs next door to those siblings
    come too (the same kind of work, one step on), each still held to `floor` skills shared with the CV's own occupation."""
    isco, me = str(o.get("isco") or ""), str(o.get("esco_code") or "")
    sibs = [code for code, other in nb.items() if code != me and isinstance(other, dict) and str(other.get("isco") or "") == isco]
    out, seen = [], {me}
    for code in sibs + [str(r[0]) for s in sibs for r in (nb[s].get("near") or []) if isinstance(r, list) and r]:
        other = nb.get(code)
        if code in seen or not isinstance(other, dict):
            continue
        seen.add(code)
        theirs = set(x for x in (other.get("skills") or []) if isinstance(x, int))
        n = len(my_skills & theirs)
        if n >= floor:
            out.append([str(code), n, n / max(1, len(my_skills | theirs))])
    return out


def _two_steps(mine, my_skills, nb, floor):
    """INTENT-01 new direction and step up: the occupations two steps away (the neighbours of the CV occupation's neighbours), each as a near row
    [code, shared skills with the CV's occupation, overlap score]: another field is often reached through a job in between, but the card still
    rests only on the skills the person's own occupation shares with it."""
    out, seen = [], {str(r[0]) for r in mine.get("near") or [] if isinstance(r, list) and r}
    for r in mine.get("near") or []:
        mid = nb.get(str(r[0])) if isinstance(r, list) and r else None
        for r2 in (mid.get("near") if isinstance(mid, dict) else None) or []:
            code = str(r2[0]) if isinstance(r2, list) and r2 else ""
            other = nb.get(code)
            if not code or code in seen or not isinstance(other, dict):
                continue
            seen.add(code)
            theirs = set(x for x in (other.get("skills") or []) if isinstance(x, int))
            n = len(my_skills & theirs)
            if n >= floor:
                out.append([code, n, n / max(1, len(my_skills | theirs))])
    return out


def explain(text, own_titles=(), limit=8, pack=None, evidence=(), step_down=False, skill_pack=None, floor=None, move=None, direction=None):
    """{"ideas": [cards], "empty": "" | "language" | "no_occupation" | "no_pack" | "same", "language": the CV's language}. A card:
    {"role", "esco_code", "isco", "skills": [every shared skill], "n", "because", "with": the own title it is next to, "related": O*NET lists it}.
    'empty' says why there are none: the CV's language has no pack, no title names an occupation, or the pack is missing.
    `evidence` (confirmed bank statements) is kept for the callers' signature; the data, not words, decides now.
    `move` (INTENT-01, jf/intent.MOVES): 'same' gives no move ideas (the CV's own titles are the search; empty 'same'); 'widen' is step_down (level-below roles and the
    jobs next door);
    'step_up', 'sideways' and 'new' keep the neighbours that suit the move (_move_keeps). None: as before INTENT-01.
    `direction` (the setup's 'stay' | 'sideways' | 'change' | 'starting'; WALK-OWED R-W2-1): with no move answered, Change direction leads with
    the new-direction cards (another field) and fills with the jobs next door, Move sideways is the sideways move, and Just starting out keeps
    first jobs only (_starter_keeps) and may go below the CV's level. An answered move always wins over the direction."""
    if move is None and str(direction or "") == "change":
        # Change direction: another field first (the new-direction move), then the jobs next door fill the cards, so a career changer whose
        # occupation data reaches no other field still gets ideas (W56); the other-field cards always lead
        first = explain(text, own_titles, limit, pack, evidence, step_down, skill_pack, floor, move="new")
        if len(first["ideas"]) >= limit or first["empty"] in ("no_pack", "no_occupation", "language"):
            return first
        rest = explain(text, own_titles, limit, pack, evidence, step_down, skill_pack, floor)
        seen = {c["role"].casefold() for c in first["ideas"]}
        got = (first["ideas"] + [c for c in rest["ideas"] if c["role"].casefold() not in seen])[:max(0, int(limit))]
        return {"ideas": got, "empty": "" if got else rest["empty"], "language": first["language"]}
    starter = str(direction or "") == "starting"
    move = _move_of_direction(move, direction)
    if move == "same":
        return {"ideas": [], "empty": "same", "language": cv_language(text)}
    if move is not None:
        step_down = move == "widen"         # the level-below rule, beside the jobs next door
    if starter:
        step_down = True                    # a first job may sit below the level of the work named (a graduate's first role, a clerk's)
    lang = cv_language(" ".join([str(text or "")] + [str(e) for e in evidence or ()]))
    nb = _read(pack or NEIGHBOURS).get("occupations")
    names = _read(skill_pack or SKILLS)
    if not isinstance(nb, dict) or not nb:
        return {"ideas": [], "empty": "no_pack", "language": lang}
    own = _own(own_titles, starter)
    if not own:
        known = lang and lang in [str(x) for x in names.get("languages", [])]
        return {"ideas": [], "empty": "no_occupation" if known else "language", "language": lang}
    floor = min_shared(pack) if floor is None else max(1, int(floor))     # a floor passed in is for the measure (devtools/role_ideas_bench.py) only
    need = max(min(3, floor), floor - STARTER_LESS) if starter else floor     # a starter's cards are also held to their own field below
    own_codes = {o["esco_code"] for _, o in own}
    own_labels = {str(o["label"]).casefold() for _, o in own} | {str(t).casefold() for t in own_titles or ()}
    own_level = max(skill_level(o["isco"]) for _, o in own)
    rung = _rung(text)
    if rung is None and any(str(o["isco"]).startswith("1") for _, o in own):
        # Opus review: a manager whose title the level reader misses (another language) is held to management roles; a shop or hotel manager
        # (ISCO 14, skill level 3) to its own level
        rung = TOP_RUNG if any(str(o["isco"]).startswith("1") and skill_level(o["isco"]) >= 4 for _, o in own) else LEAD_RUNG
    cv_low = " " + " ".join(cvprofile._TOKEN.findall(str(text or "").lower())) + " "
    skill_names = names.get("skills") if isinstance(names.get("skills"), list) else []
    best = {}
    for title, o in own:
        mine = nb.get(o["esco_code"])
        mine = mine if isinstance(mine, dict) else {}
        my_skills = set(x for x in (mine.get("skills") or []) if isinstance(x, int))
        rows = list(mine.get("near") or [])
        stepped = set()
        if move == "new" or starter or (move == "step_up" and str(o["isco"]).startswith("1")):     # another field, general management above a
            # manager, or a starter's first job (R-W2-1: the jobs next door are often all managers) is often reached through a job in
            # between; a non-manager's step up stays with the jobs next door (two steps drifted)
            two = _two_steps(mine, my_skills, nb, floor) + (_siblings(o, my_skills, nb, need) if starter else [])
            stepped = {str(r[0]) for r in two}
            rows += two
        own_fields = {intent.field_of(x["isco"]) for _, x in own} - {""}
        for row in rows:
            try:
                code, shared_n, score = str(row[0]), int(row[1]), float(row[2])
            except (TypeError, ValueError, IndexError):
                continue                     # a damaged row is skipped, never an error
            if code in own_codes or shared_n < need:
                continue
            other = nb.get(code)
            other = other if isinstance(other, dict) else {}
            isco = str(other.get("isco") or "")
            if len(isco) != 4 or not isco.isdigit():
                continue                     # a neighbour with no ISCO group cannot be held to a level: never offered
            label = occupations.label_of(code, lang)
            if not label or label.casefold() in own_labels or not _fits(isco, occupations.label_of(code), own_level, rung, step_down):
                continue
            if not _move_keeps(move, isco, own):
                continue
            if starter and not _starter_keeps(isco, occupations.label_of(code), own_level, label, lang):
                continue
            if starter and own_fields and intent.field_of(isco) not in own_fields:
                continue                     # resZ review: a first job stays in the CV's own field families, next door or two steps away ('rail project
                                             # engineer', an engineering professional, for a supply chain starter); Change direction is for another field
            shared = sorted(my_skills & set(x for x in (other.get("skills") or []) if isinstance(x, int)))
            words = []
            for i in shared:
                s = skill_names[i] if 0 <= i < len(skill_names) and isinstance(skill_names[i], dict) else {}
                w = str(s.get(lang) or s.get("en") or "").strip()
                if w and w not in words:
                    words.append(w)
            words.sort(key=lambda w: not _in_cv(w, cv_low))    # Opus review: the skills the CV itself names come first
            if len(words) < need:
                continue
            if code not in best or score > best[code][0]:
                best[code] = (score, {"role": label, "esco_code": code, "isco": isco, "skills": words, "n": len(words), "shown": words[:SHOW_SKILLS], "more": max(0, len(words) - SHOW_SKILLS),
                                      "because": "because: %d shared skills with jobs like yours: %s" % (len(words), ", ".join(words[:SHOW_SKILLS])),
                                      "with": title, "related": len(row) > 3 and bool(row[3])})
    seen, ideas, per_group = set(), [], {}
    for score, card in sorted(best.values(), key=lambda t: (-t[0], t[1]["role"])):
        k = card["role"].casefold()
        if k in seen or per_group.get(card["isco"], 0) >= PER_GROUP:
            continue                         # a few cards per ISCO unit group: eight specialised forms of one job are one idea, not eight
        seen.add(k)
        per_group[card["isco"]] = per_group.get(card["isco"], 0) + 1
        ideas.append(card)
    ideas = ideas[:max(0, int(limit))]
    return {"ideas": ideas, "empty": "" if ideas else "none_fit", "language": lang}


def suggest(text, own_titles=(), limit=8, pack=None, evidence=(), step_down=False):
    """The cards of explain() (see there), best first."""
    return explain(text, own_titles, limit, pack, evidence, step_down)["ideas"]


def ideas(text, own_titles=(), limit=8, pack=None, evidence=(), step_down=False):
    """-> role names only (see suggest())."""
    return [x["role"] for x in suggest(text, own_titles, limit, pack, evidence, step_down)]
