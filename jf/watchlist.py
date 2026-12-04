"""Employers to watch (S25, P2.4): the logic behind the 'Add an employer' screen. No page here; the page calls these functions.
Yours: watchlist.json (DATA-MODELS 4a). A new profile starts with any matching boards in the verified starter pack. A legacy profile's employers.json career_sites and
employers_discovered.json are READ as watched and never rewritten until the user changes something here (S25.7).
Only GET requests, only to the pasted page and the platform's public list (via jf/firms.py). `http` and `trial` are injectable."""
import json
import re
from urllib.parse import urlparse

from jf import firms, polite
from jf.sources import ats
from jf.sources.registry import starter_sites
from jf.core import paths
from jf.core import safefile
from .core import load_json
from .evidence import trash

PAGE_ONLY = "page_only"
NO_SITES = ("linkedin.com", "indeed.", "glassdoor.")                  # S25.8: never read, never an employer's own page
GENERIC_KEYS = ("career_sites", "recruiters", "rss_feeds", "linkedin", "linkedin_search", "workable_search", "smartrecruiters_search")


def board_keys():
    """Names of the job boards Job Finder already reads, from packs/sources.json (never a list in code, D-26): a pasted host that contains one is a board."""
    pack = load_json(paths.program_dir() / "packs" / "sources.json", {}) or {}
    return [s["key"].replace("_", "") for s in pack.get("sources", []) if s.get("key") and s["key"] not in GENERIC_KEYS]


REASONS = {"contact": " (it needs a sign-in)", "browser": " (it builds its list in the browser)", "robots": " (it asks programs not to read it)", "": ""}


def watchlist_file():
    return paths.P("watchlist.json")


def _now(now=None):
    return trash.now_iso(now)


def _read_file():
    data, ok = safefile.read_json(watchlist_file(), lambda d: not isinstance(d, dict) or not isinstance(d.get("employers", []), list))
    if not ok:
        raise OSError("watchlist.json cannot be read and could not be set aside, so it was not written over")
    return data


def _shipped_example():
    return ats.shipped_example()


def _legacy():
    """Employers a v1 profile already watches: employers.json career_sites + discovered, minus paused_sites and minus the shipped example boards. Read only."""
    emp = load_json(paths.P("employers.json"), {})
    example = _shipped_example()
    paused = {str(x) for x in emp.get("paused_sites", [])}
    cs = (load_json(paths.P("config.json"), {}) or {}).get("career_sites") or {}
    ticked = {str(x) for x in (cs.get("approved_discovered") or [])} if cs.get("use_discovered", True) else set()
    out, seen = [], set()
    for discovered, src in ((False, emp.get("career_sites") or {}), (True, load_json(paths.P("employers_discovered.json"), {}))):
        for platform, ids in (src or {}).items():
            for site in ids or []:
                if (platform, site) in seen or (platform, str(site)) in example:
                    continue
                seen.add((platform, site))
                # a discovered employer is only a suggestion until the user ticked it (config.json career_sites.approved_discovered): inactive otherwise,
                # so the first change on the Employers page cannot turn every one of them into a searched employer
                active = str(site) not in paused and (not discovered or f"{platform}:{site}" in ticked)
                out.append({"id": f"legacy:{platform}:{site}", "name": str(site), "careers_url": "", "platform": platform, "board": str(site),
                            "added": None, "from_seed": None, "active": active, "legacy": True,
                            "discovered": bool(discovered and str(site) not in paused)})
    return out


def employers():
    """The watched list: watchlist.json when it exists, else the legacy view (nothing is written)."""
    data = _read_file()
    if data is None:
        return _legacy()
    return list(data.get("employers", []))


def _write(items):
    path = watchlist_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    safefile.write_atomic(path, json.dumps({"schema": 1, "employers": items}, indent=1, ensure_ascii=False))


def _find(items, emp_id):
    for i, e in enumerate(items):
        if e.get("id") == emp_id:
            return i
    raise KeyError(emp_id)


def _clean(e):
    return {k: v for k, v in e.items() if k != "legacy"}


# ---- detection (E3/E4)
def classify(text, http=None, trial=None, robots=None):
    """What pasting `text` means. -> {kind, ...}; kinds: name_only, no_site, board, already, platform, page, page_only, unreachable.
    `robots(url)` -> True when the site asks programs not to read it (injectable; None means not checked)."""
    t = (text or "").strip()
    if not t:
        return {"kind": "name_only", "name": ""}
    if not re.search(r"\.[a-z]{2,}", t, re.I) or re.search(r"\s", t):
        return {"kind": "name_only", "name": t}
    host = urlparse(t if "//" in t else "https://" + t).netloc.lower()
    for s in NO_SITES:
        if s in host:
            return {"kind": "no_site", "site": host}
    if any(b in host.replace("-", "") for b in board_keys()):
        return {"kind": "board", "site": host}
    d = ats.discover(t)
    for e in employers():
        if d and e.get("platform") == d[0] and str(e.get("board")) == d[1]:
            return {"kind": "already", "name": e.get("name"), "id": e.get("id")}
        if e.get("careers_url") and e["careers_url"].rstrip("/") == t.rstrip("/"):
            return {"kind": "already", "name": e.get("name"), "id": e.get("id")}
    if robots and not d and robots(t):
        return {"kind": "page_only", "careers_url": t, "reason": REASONS["robots"], "name": host}
    r = firms.detect(t, http=http, trial=trial)
    url = t if "//" in t else "https://" + t
    if r["kind"] == "platform":
        return {"kind": "platform", "platform": r["platform"], "board": r["site"], "careers_url": url, "name": _name_of(r["site"]),
                "n": len(r["trial_jobs"]), "titles": r["trial_jobs"][:3]}
    if r["kind"] == "page":
        return {"kind": "page", "platform": "page", "board": None, "careers_url": url, "name": host, "n": len(r["trial_jobs"]), "titles": r["trial_jobs"][:3]}
    if r["kind"] == "contact" and ("answer 0)" in r["message"] or "reading it failed" in r["message"]):
        return {"kind": "unreachable", "why": r["message"]}
    reason = REASONS["browser"] if r["kind"] == "browser" else (REASONS["contact"] if "answer 40" in r["message"] else REASONS[""])
    return {"kind": "page_only", "careers_url": url, "reason": reason, "name": host}


def _name_of(board):
    return re.sub(r"[-_.]+", " ", str(board).split(":")[-1].split("/")[-1].split("|")[0].split(".")[0]).strip().title()


# ---- changes (each returns what the screen needs for its Undo)
BOARD_OK = re.compile(r"[A-Za-z0-9][A-Za-z0-9._\-/|:]{0,119}")


def _check(platform, board, careers_url=""):
    """What the page posted is not trusted: the search reads these at search time (S25). A known platform (or page / page_only), a board id made of
    letters, digits and . _ - / | : only, and an http(s) address or none. Anything else is refused, never cleaned up."""
    if platform not in ats.PLATFORMS and platform not in ("page", PAGE_ONLY):
        raise ValueError("that platform is not one Job Finder reads")
    if platform in ats.PLATFORMS and not (isinstance(board, (str, int)) and BOARD_OK.fullmatch(str(board)) and ".." not in str(board) and "//" not in str(board)):
        raise ValueError("that employer's list address is not valid")
    if careers_url and not re.match(r"https?://[^\s]+$", str(careers_url)):
        raise ValueError("the careers address must start with http:// or https://")


def watch(found, name=None, from_seed=None, now=None):
    """Add what classify() found (platform or page) to the list. page_only goes to the weekly round with active False. -> the entry."""
    if found.get("kind") not in ("platform", "page", "page_only"):
        raise ValueError("only a detected employer can be watched")
    _check(PAGE_ONLY if found["kind"] == "page_only" else found.get("platform"), found.get("board"), found.get("careers_url"))
    items = [_clean(e) for e in employers()]
    for e in items:
        if found.get("platform") and e["platform"] == found["platform"] and found.get("board") and str(e.get("board")) == str(found["board"]):
            raise ValueError("already watched")
    page_only = found["kind"] == "page_only"
    entry = {"id": trash.new_id("em"), "name": (name or found.get("name") or "").strip()[:80], "careers_url": found.get("careers_url", ""),
             "platform": PAGE_ONLY if page_only else found["platform"], "board": None if page_only else found.get("board"),
             "added": _now(now), "from_seed": from_seed, "active": not page_only}
    items.append(entry)
    _write(items)
    return entry


def watch_many(founds, now=None):
    """The ticked suggestions: exactly those, one write. -> the entries."""
    for f in founds:
        _check(f.get("platform"), f.get("board"), f.get("careers_url"))
    items = [_clean(e) for e in employers()]
    added = []
    for f in founds:
        entry = {"id": trash.new_id("em"), "name": f["name"][:80], "careers_url": f.get("careers_url", ""), "platform": f["platform"],
                 "board": f.get("board"), "added": _now(now), "from_seed": f.get("from_seed"), "active": True}
        items.append(entry)
        added.append(entry)
    _write(items)
    return added


def _edit(emp_id, change):
    items = [_clean(e) for e in employers()]
    i = _find(items, emp_id)
    before = dict(items[i])
    change(items[i])
    _write(items)
    return before, items[i]


def pause(emp_id, now=None):
    return _edit(emp_id, lambda e: e.update(active=False, paused_at=_now(now)))[1]


def resume(emp_id):
    return _edit(emp_id, lambda e: (e.update(active=True), e.pop("paused_at", None)))[1]


def rename(emp_id, name):
    name = (name or "").strip()[:80]
    if not name:
        raise ValueError("a name is needed")
    return _edit(emp_id, lambda e: e.update(name=name))[1]


def mark_checked(emp_id, now=None):
    """Weekly round (page-only rows): 'Mark as checked today'. -> (entry, previous date) so Undo can put the old date back."""
    before, after = _edit(emp_id, lambda e: e.update(checked_at=_now(now)))
    return after, before.get("checked_at")


def stop(emp_id, now=None):
    """Stop watching: the entry goes to Trash (30 days) with its place in the list. It only stops watching: the employer's jobs and the
    leave-out list are not touched (S25.14). -> the trash id."""
    items = [_clean(e) for e in employers()]
    i = _find(items, emp_id)
    gone = items.pop(i)
    tid = trash.add("employer", gone.get("name") or "employer", {"file": "watchlist.json", "path": "employers", "index": i}, gone, now=now)
    _write(items)
    return tid


def undo_stop(trash_id):
    """Put the employer back in the same position with the same fields. -> the entry, or None when the trash no longer has it."""
    it = trash.take(trash_id)
    if not it:
        return None
    items = [_clean(e) for e in employers()]
    items.insert(min(it["home"]["index"], len(items)), it["payload"])
    _write(items)
    return it["payload"]


def undo_watch(emp_ids):
    """Undo of 'Watch it' / 'Watch the ticked ones': remove exactly those entries (no Trash: they were just added)."""
    ids = set(emp_ids)
    _write([e for e in (_clean(x) for x in employers()) if e["id"] not in ids])


# ---- lists the screen shows
def weekly_round():
    """E7: page-only employers. Nothing is fetched for these (S25.5)."""
    return [e for e in employers() if e.get("platform") == PAGE_ONLY]


def read_sites():
    """What a search reads: {platform: [board, ...]} for active, readable employers. Page-only rows never appear here."""
    out = {}
    for e in employers():
        if e.get("active", True) and e.get("platform") in ats.PLATFORMS and e.get("board"):
            out.setdefault(e["platform"], []).append(e["board"])
    return out


def search_sites(employers, discovered, cfg, excluded):
    """The sites a search reads, {platform: [board, ...]}. A profile with watchlist.json reads ONLY that list (active rows: a paused or
    stopped employer is not read, an added one is). A profile without one keeps the old rule: employers.json career_sites minus
    paused_sites, plus the discovered ones the user ticked in config.json and any matching starter boards. Employers on the leave-out list are never read."""
    from .core import employer_key
    out_of = lambda i: any(x in employer_key(i) for x in excluded)
    if watchlist_file().exists():
        return {p: [i for i in ids if not out_of(i)] for p, ids in read_sites().items()}
    paused = {str(x) for x in employers.get("paused_sites", [])}
    example = _shipped_example()      # a new profile's employers.json is a copy of the invented example list: placeholders are never searched (walk V-9)
    watch = {p: [i for i in ids if i not in paused and not out_of(i) and (p, str(i)) not in example] for p, ids in (employers.get("career_sites") or {}).items()}
    ticked = {str(x) for x in ((cfg.get("career_sites") or {}).get("approved_discovered") or [])}
    if (cfg.get("career_sites") or {}).get("use_discovered", True):
        for p, ids in (discovered or {}).items():
            watch.setdefault(p, [])
            watch[p] += [i for i in ids if f"{p}:{i}" in ticked and i not in watch[p] and i not in paused and not out_of(i)]
    for platform, boards in starter_sites(cfg, excluded, paused).items():
        existing = watch.setdefault(platform, [])
        existing.extend(board for board in boards if board not in existing)
    return watch


def cooldown_of(e, now=None):
    """E5: when the employer's host last asked us to slow down, else None. The 429 memory is polite's (saved in state/source_state.json)."""
    host = polite.host_of(e.get("careers_url") or "") if e.get("careers_url") else ""
    return polite.cooldown_until(host, now) if host else None


def suggestions(cv_employers=(), places=(), seed=None, discovered=None, limit=10):
    """E6: unticked suggestions with their source. `seed` = list of seed-pack employers {id,name,platform,board,careers_url,place}.
    From the user's CVs, near their places, and 'found in your searches'; never ones already watched. Nothing is chosen for the user."""
    have = {(e.get("platform"), str(e.get("board"))) for e in employers()}
    names = {str(e.get("name", "")).casefold() for e in employers()}
    out, cv = [], {str(n).casefold(): p for n, p in cv_employers}
    for s in seed or []:
        key = (s.get("platform"), str(s.get("board")))
        if key in have or s.get("name", "").casefold() in names or s.get("platform") not in ats.PLATFORMS:
            continue
        low = s["name"].casefold()
        if low in cv:
            out.append(dict(s, source="cv", why=f"Your CV: {cv[low]}"))
        elif any(str(p).casefold() == str(s.get("place", "")).casefold() for p in places):
            out.append(dict(s, source="near", why=f"Near {s['place']}"))
    shown = {(o["platform"], str(o.get("board"))) for o in out}
    for platform, ids in (discovered if discovered is not None else load_json(paths.P("employers_discovered.json"), {})).items():
        for site in ids or []:
            if (platform, str(site)) not in have and (platform, str(site)) not in shown and platform in ats.PLATFORMS:
                out.append({"id": f"found:{platform}:{site}", "name": _name_of(site), "platform": platform, "board": str(site),
                            "careers_url": "", "source": "found", "why": "Found in your searches"})
    return {"shown": out[:limit], "more": max(0, len(out) - limit)}


def tick(suggested, ids, now=None):
    """Watch exactly the ticked suggestions (S25.2). Unknown ids are ignored."""
    chosen = [dict(s, from_seed=s.get("id") if s.get("source") != "found" else None) for s in suggested if s.get("id") in set(ids)]
    return watch_many(chosen, now=now)


# ---- is a saved job still there (E8, S25.4)
def observe(record, present, now=None):
    """Update one job record from one check of its employer's page. `present` = the job was listed. Gone only after two misses in a row;
    a job found again after a miss streak raises repost_count. -> the record."""
    stamp = _now(now)
    record.setdefault("first_seen", stamp)
    sc = record.setdefault("status_check", {"at": None, "result": "unknown", "misses": 0})
    if present:
        if sc.get("result") == "gone":
            record["repost_count"] = int(record.get("repost_count", 0)) + 1
        record["last_seen"] = stamp
        sc.update(at=stamp, result="open", misses=0)
    else:
        sc["misses"] = int(sc.get("misses", 0)) + 1
        sc["at"] = stamp
        if sc["misses"] >= 2:
            if sc.get("result") != "gone":
                sc["gone_since"] = stamp
            sc["result"] = "gone"
    return record


def status_words(record):
    """E8 words for a saved job. -> {first, last, reposted, state, line}."""
    sc = record.get("status_check") or {}
    result = sc.get("result", "unknown")
    state = {"open": "Still open", "gone": f"Gone from their page since {(sc.get('gone_since') or '')[:10]}"}.get(result, "Not checked yet")
    return {"first": (record.get("first_seen") or "")[:10], "last": (record.get("last_seen") or "")[:10],
            "reposted": int(record.get("repost_count", 0)), "state": state,
            "line": "An observation, not a verdict: employers sometimes remove and repost adverts."}


MARKER = "From an employer you watch"


def marker_for(job):
    """E9: the card marker text, or None. A job is from a watched employer when its source is the employer career sites reader."""
    return MARKER if str(job.get("source", "")).startswith("Employer career sites") or job.get("from_watch") else None
