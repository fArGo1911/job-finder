"""SEARCH-HEALTH-01: how useful each saved search has been. Pure: it is handed the jobs, the person's marks, the saved searches and the paid runs, and
returns one plain row per search. It reads nothing from disk except the local ESCO and country packs, and it changes nothing: a suggestion is data for the
page to show, and only the person's click (through the existing switch of a search, with Undo) changes a search.

Suitable: an advert the person saved or applied for is suitable and one they rejected is not, whatever Job Finder thought of it; for an advert they have
not decided, Job Finder's own verdict counts (Excellent, Good or Potential match, the same list jf/linkedin_search.py calls MATCH). The verdict is read, never
recomputed. Which search fetched an advert: the advert's found_by tag, 'LinkedIn search: <id>' (or 'Indeed search: <id>' and so on), which ends with the id of a saved search.
Cost: the cost of the paid runs that carried the search, only when every one of those runs recorded its cost (a part sum would be a guess); a run shared by
several searches is split by the adverts each fetched."""
import re
from itertools import zip_longest

from jf import esco_roles, searches
from jf.linkedin_search import MATCH as SUITABLE_VERDICTS
from jf.profile import countries

# The rule for a flag, in one place. A search is flagged only when it is switched on, has fetched at least MIN_ADVERTS_TO_JUDGE adverts (fewer say too little),
# and fewer than LOW_SHARE_PERCENT in every hundred of them are suitable (a share of exactly 10 is not flagged). On 28 Nov 2026 71 percent of the adverts one
# profile's searches fetched were never suitable; the worst search lost 99 percent, and the others were between 14 and 45 percent suitable.
MIN_ADVERTS_TO_JUDGE = 20
LOW_SHARE_PERCENT = 10

MAX_WORDS = 6               # the most search words one suggestion offers
_TAG = re.compile(r"^.+ search: (.+)$")


def _tags(job):
    found = job.get("found_by") or ()
    return [found] if isinstance(found, str) else list(found)


def _decision(mark):
    """True: suitable by the person's decision; False: not suitable by it; None: not decided (a job only looked at is not decided)."""
    if not isinstance(mark, dict):
        return None
    if mark.get("applied") or mark.get("saved"):
        return True
    if mark.get("rejected"):
        return False
    return None


def _number(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _costs(runs, ids, since):
    """{search id: cost in dollars or None}: the paid runs since `since` that carried the search, split by adverts fetched; None when there is no such run or any of them has no recorded cost."""
    total, unknown = {}, set()
    for r in runs or ():
        if not isinstance(r, dict) or (since and str(r.get("when") or "") < since):
            continue
        per = {k: v for k, v in (r.get("per_search") or {}).items() if isinstance(v, (int, float))}
        carried = [s for s in dict.fromkeys(list(r.get("searches") or []) + list(per)) if s in ids]
        cost, done = _number(r.get("cost_usd")), sum(per.values())
        for sid in carried:
            if cost is None:
                unknown.add(sid)
            else:
                total[sid] = total.get(sid, 0.0) + cost * (per.get(sid, 0) / done if done else 1 / max(1, len(r.get("searches") or carried)))
    return {sid: (None if sid in unknown else total.get(sid)) for sid in ids}


def _titles(query):
    """The job titles a search asks for: the quoted ones before any AND (jf/searches.py build_query); a plain short query is one title."""
    head = str(query or "").split(") AND (")[0]
    quoted = re.findall(r'"([^"]+)"', head)
    return quoted or ([head.strip()] if head.strip() and len(head) <= 80 else [])


def _market_languages(location):
    """The language codes the country packs name for the country at the end of a place ('Town, Country'); [] when the pack says none."""
    country = str(location or "").rsplit(",", 1)[-1].strip()
    return [str(x) for x in (countries.get(countries.code_any(country)) or {}).get("languages", [])]


def reword(search, lang=""):
    """Search words built from the ESCO occupation of each title in the search and its other titles, in the language of the search's market, in the person's
    language and in English (taken in turn, so no language crowds out the rest), without the search's own titles or any word twice. {"words": [...]};
    no words for a title ESCO does not hold. Offers only."""
    titles = _titles(search.get("query"))[:4]
    have = {t.casefold() for t in titles}
    langs = list(dict.fromkeys(str(x).split("-")[0].casefold() for x in _market_languages(search.get("location")) + [lang or "", "en"] if x))
    lists = []
    for lg in langs:
        names = []
        for t in titles:
            names += esco_roles.synonyms(t, lang=lg)
        lists.append(names)
    words = []
    for group in zip_longest(*lists):
        for w in group:
            if w and w.strip().casefold() not in have and w.strip().casefold() not in {x.casefold() for x in words}:
                words.append(w.strip())
    return {"words": words[:MAX_WORDS]}


def _name(s):
    """A custom search by its own words; a generated one as 'category, place'. The generated place of a titles-only search ends in '(titles only)'
    (jf/searches.py), and the page adds the form's own words after the name, so the form is taken off the place here: it was shown twice (30 Nov 2026)."""
    if s.get("origin") == "custom":
        return str(s.get("about") or s.get("query") or s.get("id") or "")
    return f"{s.get('category', '')}, {searches.place_name(s.get('geography'))}".strip(", ")


def health(jobs, marks, searches, runs=(), since="", lang=""):
    """One row per saved search, in the order of the searches:
    {id, name, category, geography, form, origin, enabled, fetched, suitable, by_decision, by_verdict, percent (None when nothing was fetched), judged, flag,
     cost_usd, cost_per_suitable (both None when not known), reword (None unless flagged)}.
    `since` is the earliest run time (ISO text) whose cost counts, matching the days the adverts are kept; `lang` is the person's language."""
    rows = {}
    for s in searches or ():
        if isinstance(s, dict) and s.get("id") and s["id"] not in rows:
            rows[s["id"]] = {"id": s["id"], "fetched": 0, "suitable": 0, "by_decision": 0, "by_verdict": 0}
    marks = marks if isinstance(marks, dict) else {}
    for job in jobs or ():
        mine = {m.group(1) for m in map(_TAG.match, _tags(job)) if m} & set(rows)
        if not mine:
            continue
        said = _decision(marks.get(job.get("key")))
        good, how = (said, "by_decision") if said is not None else (job.get("category") in SUITABLE_VERDICTS, "by_verdict")
        for sid in mine:
            rows[sid]["fetched"] += 1
            if good:
                rows[sid]["suitable"] += 1
                rows[sid][how] += 1
    costs = _costs(runs, set(rows), since)
    out = []
    for s in searches or ():
        if not isinstance(s, dict) or s.get("id") not in rows:
            continue
        r = rows.pop(s["id"])
        fetched, suitable, cost = r["fetched"], r["suitable"], costs.get(s["id"])
        judged = fetched >= MIN_ADVERTS_TO_JUDGE
        enabled = bool(s.get("enabled"))
        flag = enabled and judged and suitable * 100 < LOW_SHARE_PERCENT * fetched
        r.update(name=_name(s), category=str(s.get("category") or ""), geography=str(s.get("geography") or ""), form=str(s.get("form") or ""),
                 origin=str(s.get("origin") or ""), enabled=enabled, percent=round(100 * suitable / fetched) if fetched else None, judged=judged, flag=flag,
                 cost_usd=cost, cost_per_suitable=cost / suitable if cost is not None and suitable else None,
                 reword=reword(s, lang) if flag else None)
        out.append(r)
    return out
