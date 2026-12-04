"""jobs.workable.com: one public search across every employer that recruits through Workable.
Kind: api. Terms: public search endpoint, vendor developer terms unread (BUILD-PLAN-MASTER open item 4, read 2026-11-18).
Rate: its own budget (see the function) and the shared limiter; every request goes through jf/polite.py (1 request per second per host unless said otherwise, saved 429 cooldown).
Cache: 20 h page cache with its own state file. Fixtures: tests/recorded/ and the tests named in tests/test_sources*.py (recorded pages, replayed; the suite never contacts the board)."""

from datetime import datetime, timedelta
import time

from ... import polite
from ...core import RateLimited, Result, short_err, vacancy
from ...profile.state import load_state, save_state
from ...polite import http_json
from .._common import role_queries

REPORTED_AS = "Workable job search (all employers on Workable)"     # the name this board is reported under in the search statistics


WORKABLE_URL = "https://jobs.workable.com/api/v1/jobs"
DEFAULT_SECONDS_PER_RUN = 30


# a result read now (or from today's cache) is a job open today on the employer's own Workable page: not judged by its first-posted date (AZ-AUDIT
# 1.4, job_finder.too_old). The same class as the Workable marketplace of the watch list (jf/sources/ats EMPLOYER_PAGE_SYSTEMS); a page from the older
# cache, served in a cooldown, may hold jobs closed since and is not marked (Opus review 2 of MATCH-TRUST2, item 3).
EMPLOYER_PAGE = True

def _when(text):
    try:
        return datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def workable_search(c, ctx, fetch_page=None, now=None, *, clock=time.monotonic):
    """jobs.workable.com: one public search across every employer that recruits through Workable.

    Workable blocks an address for 24 hours after too many requests, so this connector is deliberately
    cautious and keeps its own memory on disk (state/source_state.json, state/workable_cache.json):
      * cooldown  - after an HTTP 429 no request is made until the time the service asked for
                    (Retry-After), or 15 min doubling on each further 429, up to 24 h. Survives restarts.
      * cache     - every page fetched is kept; a page younger than cache_hours is reused without a request.
      * budget    - at most max_requests_per_run and max_seconds_per_run per run, seconds_between_requests apart.
      * fallback  - in cooldown, over budget or on an error, older cached pages (up to cache_keep_days) are
                    served, clearly reported. It never raises: other sources are unaffected.
    fetch_page, now and clock allow tests without contacting Workable."""
    now = now or datetime.now()
    seconds = c.get("max_seconds_per_run", DEFAULT_SECONDS_PER_RUN)
    if type(seconds) not in (int, float) or not 0 < seconds <= 180:
        seconds = DEFAULT_SECONDS_PER_RUN
    began = clock()
    deadline = began + seconds
    time_limit = f"time budget of {seconds:g}s reached"
    fetch_page = fetch_page or (lambda params: http_json(WORKABLE_URL, params, on_429="raise", deadline=deadline))
    state = load_state("source_state", {})
    ws = state.setdefault("workable", {})
    cache = load_state("workable_cache", {})
    ttl, keep = timedelta(hours=c.get("cache_hours", 20)), timedelta(days=c.get("cache_keep_days", 7))
    budget, pause = c.get("max_requests_per_run", 40), c.get("seconds_between_requests", 2.0)
    max_pages = c.get("max_pages", 3)
    blocked = _when(ws.get("blocked_until"))
    stop = f"in cooldown until {blocked:%d %b %H:%M}" if blocked and now < blocked else ""
    made = fresh_pages = stale_pages = errors = 0
    res, seen = Result(), {}
    unfinished = page_capped = 0

    queries = dict.fromkeys((r, t) for market, t in ctx["places"] for r in role_queries(ctx, market) + c.get("extra_queries", []))
    for role, place in queries:
        token = None
        complete, stale_query, cached_parent_at = False, False, None
        continuations = set()
        for page in range(max_pages):
            ck = f"{role}|{place}|{page}"
            entry = cache.get(ck)
            if page and entry and entry.get("requested_token", token if cached_parent_at == entry.get("at") else None) != token:
                entry = None
            age = (now - _when(entry["at"])) if entry and _when(entry.get("at")) else None
            live = bool(entry and age is not None and age < ttl)
            if live:
                fresh_pages += 1
            else:
                fetched = None
                if not stop and made >= budget:
                    stop = f"request budget of {budget} used"
                if not stop and clock() + (pause if made else 0) >= deadline:
                    stop = time_limit
                if not stop and made and pause:
                    polite.wait_for(pause)
                    if clock() >= deadline:
                        stop = time_limit
                if not stop and (page == 0 or token):
                    params = {"query": role, "location": place}
                    if token:
                        params["pageToken"] = token
                    made += 1
                    try:
                        d = fetch_page(params)
                        fetched = {"at": now.isoformat(timespec="seconds"), "next": d.get("nextPageToken"), "requested_token": token,
                                   "jobs": [{k: h.get(k) for k in ("id", "title", "company", "location", "url",
                                                                 "created", "description", "employmentType",
                                                                 "requirementsSection")} for h in d.get("jobs", [])]}
                        for j in fetched["jobs"]:
                            j["company"] = {"title": (j.get("company") or {}).get("title")}
                        cache[ck] = fetched
                        ws.update(consecutive_429=0, blocked_until="", last_success=fetched["at"])
                        errors = 0
                    except polite.RequestDeadline:
                        made -= 1        # the request did not start while waiting for a shared host slot
                        stop = time_limit
                    except RateLimited as e:
                        level = ws.get("consecutive_429", 0) + 1
                        wait = max(e.seconds, min(24 * 3600, 900 * 2 ** (level - 1)))
                        until = now + timedelta(seconds=wait)
                        ws.update(consecutive_429=level, blocked_until=until.isoformat(timespec="seconds"),
                                  last_429=now.isoformat(timespec="seconds"))
                        polite.save_section("workable", ws)   # at once, so a crash or restart still remembers it
                        stop = f"rate-limited by Workable; in cooldown until {until:%d %b %H:%M}"
                    except Exception as e:
                        errors += 1
                        if clock() >= deadline:
                            stop = time_limit
                        else:
                            res.problems.append(f"'{role} {place}': {short_err(e)}")
                        if not stop and errors >= 3:
                            stop = f"Workable unavailable ({short_err(e)})"
                if fetched:
                    entry, live = fetched, True
                elif entry and age is not None and age < keep:
                    stale_pages += 1
                    stale_query = True
                else:
                    break
            for h in entry["jobs"]:
                res.read += 1
                tag = f"Workable job search: {role} / {place}"
                if h["id"] in seen:
                    seen[h["id"]]["found_by"].add(tag)
                    if live and EMPLOYER_PAGE:
                        seen[h["id"]]["employer_page"] = True
                    continue
                l = h.get("location") or {}
                v = vacancy(h.get("title"), (h.get("company") or {}).get("title"),
                            ", ".join(x for x in (l.get("city"), l.get("subregion"), l.get("countryName")) if x),
                            "Workable job search", h.get("url"), h.get("url"), h.get("created"), h.get("description"),
                            h.get("employmentType") or "", requirements=h.get("requirementsSection"),
                            source_id=h["id"])
                v["found_by"].add(tag)
                v["_original_listing"] = EMPLOYER_PAGE
                if live and EMPLOYER_PAGE:
                    v["employer_page"] = True
                seen[h["id"]] = v
            token = entry.get("next")
            cached_parent_at = entry.get("at")
            if not token:
                complete = not stale_query
                break
            if not isinstance(token, str) or token in continuations:
                res.problems.append(f"'{role} {place}': source returned an invalid or repeated page token")
                break
            continuations.add(token)
        else:
            page_capped += 1
        unfinished += not complete

    for k in [k for k, e in cache.items() if not _when(e.get("at")) or now - _when(e["at"]) > keep]:
        del cache[k]
    save_state("workable_cache", cache)
    polite.save_section("workable", ws)
    res.jobs = list(seen.values())
    res.unfinished = bool(unfinished)
    outcome = f"Unfinished: {unfinished} of {len(queries)} queries stopped before the last page" if unfinished else (
        "Exhausted available pages" if queries else "No location queries available")
    request_word = "request" if made == 1 else "requests"
    res.note = (f"{outcome}; {made} {request_word} made (limit {budget}), {fresh_pages} pages from today's cache, "
                f"{stale_pages} from older cache; {clock() - began:.1f}s elapsed, {seconds:g}s time budget")
    if page_capped:
        res.problems.insert(0, f"page limit of {max_pages} reached before the last page")
    if stop:
        res.problems.insert(0, stop)
    return res

