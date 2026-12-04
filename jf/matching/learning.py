"""Learning from what you do with jobs: 'fewer like this' without filtering harshly.

What it learns from: your marks (marks.json, filled live by Open Job Finder.bat or by "Back up my marks").
  Rejected by you  -> evidence against the job's title words, employer and industry
  Saved / Applied  -> evidence FOR them (protects them from being learned as negative)
  The reason picked after Reject (Wrong level / Wrong field / Wrong industry / Wrong place / Employer / Just this
  job) says which part of the job was wrong, so only that part is learned. A Reject with no reason, and 'Just this
  job', teach nothing (the owner, 18 Nov 2026). 'Too junior' (3 times) lowers jobs whose title reads below the person's level;
  'Pay too low' is counted and proposes a pay floor but moves no score, since adverts carry no pay to compare (LEARN1, 30 Nov 2026).
  The words of the person's own roles and places (protected_from, read from config.json) are never learned.

What it does (soft, explained, reversible):
  * A title term counts against a job only after at least MIN_EVIDENCE rejected jobs contained it and NONE of your
    saved or applied jobs did. Words that define your target roles (director, head, sales, commercial, VP ...) are
    never learned: rejecting one 'Sales Director' must not sink every sales director.
  * The effect is a score penalty of at most MAX_PENALTY points, shown on the card ("Similar to 4 jobs you rejected:
    'clinical'"). A job is NEVER removed by learning: it can drop to 'Low relevance' at worst, which stays visible
    in the Rejected tab, and anything you saved or applied for keeps its place.
  * Positive evidence (saved / applied) adds at most MAX_BONUS points.
  * An employer you rejected with the reason 'Employer' (or rejected 3 times) is down-ranked and SUGGESTED for
    employers.json; it is never excluded without you.
  * Paid LinkedIn searches: strongly learned title terms are SUGGESTED as extra 'exclude' words (to stop paying for
    them); they are never added by themselves.
  * Each learned rule can be switched off in learned.json ("off": true); it then stays off.
"""
import json
import re
from collections import defaultdict

from jf.core import safefile
from jf.core import paths

def learned_file():
    """learned.json in the profile, looked up at call time; a test may set learning.LEARNED_FILE."""
    return globals().get("LEARNED_FILE") or paths.P("learned.json")


def __getattr__(name):
    if name == "LEARNED_FILE":
        return learned_file()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
MIN_EVIDENCE = 3          # rejected jobs needed before a title term counts
MIN_EMPLOYER = 3          # rejections of one employer (without the explicit 'Employer' reason)
MAX_PENALTY = 12
MAX_BONUS = 6
REASONS = {"level": "Wrong level", "field": "Wrong field", "industry": "Wrong industry", "place": "Wrong place",
           "employer": "Wrong company", "pay": "Pay too low", "junior": "Too junior", "this": "Just this job"}
JUNIOR_PENALTY = 4        # a job whose title reads below the person's level, once 'Too junior' was given MIN_EVIDENCE times

# Never learned in either direction, for everyone: joining words, level words that every field uses, and advert noise. No field, place or
# employer word is here: the words that name the person's OWN roles and places come from their profile (protected_from), so a person
# who rejects three jobs with their own role word for the level never sinks every such job, nor every job in their city (LEARN1, 30 Nov 2026; before,
# this list held one person's field and cities and protected nothing of anyone else's).
PROTECTED = frozenset("""
a an and the of for in to at with on or by from &
chief officer director head vp vice president svp evp senior sr lead leader manager general managing executive head-of
junior assistant associate principal staff
new team teams m f d w x all genders remote hybrid
""".split())

# config.json lists whose words name the person's own roles, fields and places
_OWN_LISTS = ("target_roles", "titles")
_OWN_LOOKING = ("roles", "places", "industries", "sectors")
_OWN_MATCHING = ("executive_titles", "technology_executive_titles", "strong_commercial_functions", "commercial_functions")


def _tokens(text):
    t = re.sub(r"\((m/f/d|f/m/d|m/w/d|all genders|remote|hybrid)\)", " ", (text or "").lower())
    # letters or digits of any script, the same split as termIn() in jf/web/static/js/page.js; a number alone is no word ('5g' is)
    toks = [w for w in re.findall(r"[^\W_][\w+&.-]*", t) if len(w) > 2 and not w.isdigit()]
    return [w.strip(".-") for w in toks]


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k in ("name", "title", "market"):
            if isinstance(x.get(k), str):
                yield x[k]
        for k in ("titles", "names", "match"):         # 'match': a place's other spellings and nearby towns (jf/profile/places.py)
            yield from _strings(x.get(k))
    elif isinstance(x, (list, tuple)):
        for y in x:
            yield from _strings(y)


def protected_from(cfg):
    """The words of the person's own roles, fields and places in config.json (its roles, the roles, places and fields it looks for, its
    locations and areas, and a leadership profile's own title lists). Learning never counts these against a job."""
    cfg = cfg or {}
    lk, m = cfg.get("looking") or {}, cfg.get("matching") or {}
    texts = []
    for k in _OWN_LISTS:
        texts += _strings(cfg.get(k))
    for k in _OWN_LOOKING:
        texts += _strings(lk.get(k))
    for k in _OWN_MATCHING:
        texts += _strings(m.get(k))
    locs = cfg.get("locations") or {}
    texts += [str(k) for k in locs]
    if isinstance(locs, dict):
        texts += _strings(list(locs.values()))
    texts += _strings(cfg.get("areas"))
    return frozenset(w for t in texts for w in _tokens(t)) - PROTECTED


def words(title, protect=frozenset()):
    keep = PROTECTED | set(protect or ())
    toks = _tokens(title)
    out = {w for w in toks if w not in keep}
    out |= {f"{a} {b}" for a, b in zip(toks, toks[1:]) if not (a in keep and b in keep)}
    return out


def _job(m):
    return m.get("job") or m.get("info") or {}


def _has_pay_floor(looking):
    """looking.pay_floor as ON06 stores it: {"amount": int > 0, "currency": "ABC", "period": "year"|"month"|"hour"}; absent or damaged is no floor."""
    f = looking.get("pay_floor")
    return (isinstance(f, dict) and isinstance(f.get("amount"), int) and not isinstance(f.get("amount"), bool) and f["amount"] > 0
            and isinstance(f.get("currency"), str) and len(f["currency"]) == 3 and f["currency"].isupper()
            and f.get("period") in ("year", "month", "hour"))


def _said_no(industry, no_inds):
    """An industry the person already excludes (looking.industries_no: plain sector names): the same name, lower-case, or a shared
    NACE division through jf/sectors, read here and never written back."""
    name = industry.strip().lower()
    if name in no_inds:
        return True
    from jf import sectors
    mine = sectors.divisions(industry)
    return bool(mine) and bool(mine & sectors.divisions(sorted(no_inds)))


def learn(marks, previous=None, protect=frozenset(), looking=None):
    """marks -> the learned model (dict). Rules switched off earlier stay off. protect: the person's own words (protected_from(cfg)),
    kept in the model so apply() reads titles the same way. looking: config.json 'looking' (its pay_floor and industries_no are read)."""
    previous = previous or {}
    protect = frozenset(protect or ())
    words_ = lambda t: words(t, protect)
    off = {(r["kind"], r["value"]) for r in previous.get("rules", []) if r.get("off")}
    neg, pos = defaultdict(set), defaultdict(set)
    emp_neg, emp_pos, emp_explicit, ind_neg, ind_pos = defaultdict(set), defaultdict(set), set(), defaultdict(set), defaultdict(set)
    titles, by_reason = {}, defaultdict(set)
    looking = looking or {}
    no_inds = {str(x).strip().lower() for x in (looking.get("industries_no") or []) if isinstance(x, str)}
    for key, m in marks.items():
        j = _job(m)
        title, employer, industry = j.get("title", ""), (j.get("employer") or "").strip(), j.get("industry", "")
        if not title:
            continue
        titles[key] = title
        good = m.get("saved") or m.get("applied")
        reason = m.get("reason", "")
        if good:
            for w in words_(title):
                pos[w].add(key)
            if employer:
                emp_pos[employer.lower()].add(key)
            if industry:
                ind_pos[industry].add(key)
        elif m.get("rejected"):
            # 18 Nov 2026 (the owner): a Reject with no reason, or with 'Just this job', is only a no to THAT job and teaches
            # nothing; the ranking learns only from a reason, and only from the part the reason names. It used to learn
            # the title, employer and industry from every bare Reject, so one lukewarm click skewed later searches.
            if reason in ("level", "field"):
                for w in words_(title):
                    neg[w].add(key)
            if employer and reason == "employer":
                emp_neg[employer.lower()].add(key)
                emp_explicit.add(employer.lower())
            if industry and reason == "industry":
                ind_neg[industry].add(key)
            if reason in ("pay", "junior"):
                by_reason[reason].add(key)
    rules = []
    for w, ks in neg.items():
        if len(ks) >= MIN_EVIDENCE and not pos.get(w):
            rules.append({"kind": "title", "value": w, "rejected": len(ks), "examples": sorted(titles[k] for k in ks)[:4]})
    # a two-word phrase is only kept when neither of its words is a rule by itself ('clinical' covers 'clinical trials')
    singles = {r["value"] for r in rules if " " not in r["value"]}
    rules = [r for r in rules if " " not in r["value"] or not (set(r["value"].split()) & singles)]
    for e, ks in emp_neg.items():
        if (e in emp_explicit or len(ks) >= MIN_EMPLOYER) and not emp_pos.get(e):
            rules.append({"kind": "employer", "value": e, "rejected": len(ks), "explicit": e in emp_explicit,
                          "examples": sorted(titles[k] for k in ks)[:4]})
    for i, ks in ind_neg.items():
        if len(ks) >= MIN_EVIDENCE + 1 and not ind_pos.get(i) and not _said_no(i, no_inds):      # one the person already said no to is their setting's work
            rules.append({"kind": "industry", "value": i, "rejected": len(ks), "examples": sorted(titles[k] for k in ks)[:4]})
    # 'Too junior': jobs whose title reads below the person's own level lose JUNIOR_PENALTY points (apply()). Nothing of the title is learned.
    if len(by_reason["junior"]) >= MIN_EVIDENCE:
        ks = by_reason["junior"]
        rules.append({"kind": "junior", "value": "below your level", "rejected": len(ks), "examples": sorted(titles[k] for k in ks)[:4]})
    # 'Pay too low': adverts carry no pay the app can compare, so this changes no score. It is counted and, while the person has set no
    # pay floor (looking.pay_floor), proposes setting one; with a floor set it says nothing more.
    if len(by_reason["pay"]) >= MIN_EVIDENCE:
        ks = by_reason["pay"]
        rules.append({"kind": "pay", "value": "pay too low", "rejected": len(ks), "suggest": "" if _has_pay_floor(looking) else "pay_floor",
                      "examples": sorted(titles[k] for k in ks)[:4]})
    for w, ks in pos.items():
        if len(ks) >= 2 and not neg.get(w):
            rules.append({"kind": "title+", "value": w, "kept": len(ks), "examples": sorted(titles[k] for k in ks)[:4]})
    for r in rules:
        r["off"] = (r["kind"], r["value"]) in off
    rules.sort(key=lambda r: (r["kind"], -(r.get("rejected") or r.get("kept") or 0), r["value"]))
    return {"rules": rules, "from_marks": len(titles), "manual_excludes": previous.get("manual_excludes", []), "protected": sorted(protect),
            "rejected": sum(1 for m in marks.values() if m.get("rejected") and _job(m).get("title")),
            "kept": sum(1 for m in marks.values() if (m.get("saved") or m.get("applied")) and _job(m).get("title"))}


def load():
    """learned.json. One that cannot be read is set aside as learned.damaged-<time>.json (jf/core/safefile.py), never
    written over; {} is returned."""
    d, _ = safefile.read_json(learned_file(), lambda d: not isinstance(d, dict))
    return d or {}


def save(model):
    """Via a temporary file, after a dated copy of the old one in state\\backups. Refuses (OSError) to write over a
    learned.json that cannot be read and could not be set aside."""
    _, ok = safefile.read_json(learned_file(), lambda d: not isinstance(d, dict))
    if not ok:
        raise OSError("learned.json cannot be read and could not be set aside, so it was not written over")
    safefile.write_atomic(learned_file(), json.dumps(model, indent=1, ensure_ascii=False))


def apply(v, model, marked=False):
    """Adjust one assessed vacancy. Returns the points changed (0 = untouched). Never rejects."""
    if marked or not model:
        return 0
    tw, emp, ind = words(v["title"], model.get("protected")), (v.get("employer") or "").strip().lower(), v.get("industry", "")
    down, up, why = 0, 0, []
    for r in model.get("rules", []):
        if r.get("off"):
            continue
        k, val = r["kind"], r["value"]
        if k == "title" and val in tw:
            down += 3 + min(3, r["rejected"] - MIN_EVIDENCE)          # 3..6 per term
            why.append(f"'{val}' ({r['rejected']} rejected)")
        elif k == "employer" and val == emp:
            down += 10 if r.get("explicit") else 6
            why.append(f"employer {v.get('employer')} ({r['rejected']} rejected)")
        elif k == "industry" and val == ind:
            down += 4
            why.append(f"industry {val} ({r['rejected']} rejected)")
        elif k == "junior" and isinstance(v.get("advert_rank"), int) and isinstance(v.get("person_rank"), int) \
                and v["advert_rank"] < v["person_rank"]:
            down += JUNIOR_PENALTY
            why.append(f"below your level ({r['rejected']} rejected as too junior)")
        elif k == "title+" and val in tw:
            up += 3
    down, up = min(MAX_PENALTY, down), min(MAX_BONUS, up)
    delta = up - down
    if not delta:
        return 0
    before = v["score"]
    v["score"] = max(0, min(100, v["score"] + delta))
    v["learned"] = delta
    v.setdefault("calc", {"parts": [], "steps": []})["steps"].append(["learned from your marks", before, v["score"]])
    if down:
        v["gaps"] = ((v.get("gaps") or "") + ("; " if v.get("gaps") else "")
                     + "similar to jobs you rejected: " + ", ".join(why[:3])).strip()
    if up:
        v["good"] = (v.get("good") or "") + "; similar to jobs you saved or applied for"
    return delta


def manual_hit(title, model):
    """Your own exclude words ('Words I never want'): a whole-word, case-insensitive match in the title."""
    for w in (model or {}).get("manual_excludes", []):
        w = (w or "").strip()
        if w and re.search(r"(?<![\wåäö])" + re.escape(w) + r"(?![\wåäö])", title or "", re.I):
            return w
    return ""


def set_manual(words_):
    """Replace the list of your exclude words (from the dashboard). Cleans, de-duplicates, keeps your spelling."""
    model = load()
    seen, out = set(), []
    for w in words_ or []:
        w = re.sub(r"\s+", " ", str(w)).strip()[:60]
        if w and w.lower() not in seen:
            seen.add(w.lower())
            out.append(w)
    model["manual_excludes"] = out[:200]
    save(model)
    return out


def search_suggestions(model, title_excludes):
    """Title terms worth adding to the paid LinkedIn searches' exclude list (suggestions only)."""
    have = {t.lower() for t in title_excludes or []}
    return [r["value"] for r in model.get("rules", [])
            if r["kind"] == "title" and not r.get("off") and r["rejected"] >= MIN_EVIDENCE + 2 and r["value"] not in have][:10]
