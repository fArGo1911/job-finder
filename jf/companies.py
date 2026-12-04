"""Each employer's own website, found the way you find it by hand (the owner, 18 Nov 2026): open the LinkedIn job advert,
follow the employer's name to its LinkedIn company page, read the website that page lists ('Visit website').

  job page  ->  https://www.linkedin.com/company/<name>   (the topcard's employer link: exact, no guessing)
  company page  ->  the website in its structured data    (what the 'Visit website' button opens)

Both pages are the public ones, readable without an account: nothing is signed in, nothing is sent but the page request,
and no search engine is asked (a search engine blocks batch lookups; it did after six in the trial). Job Finder looks
up a few employers per search, slowly, and keeps every answer in state\\company_sites.json so an employer is only ever
asked about once:

  ok         website found - kept, looked at again after REFRESH_DAYS
  no_site    the company page lists no website - tried again after NO_SITE_DAYS
  no_job     no LinkedIn job page for this employer's jobs yet (Arbetsformedlingen only, say) - tried at every search, free
  failed     a page could not be read - tried again after FAILED_DAYS
LinkedIn answering 429, 999 or 403 twice running stops the lookups for BLOCK_HOURS; the search carries on.
This never changes a score, a category or a job: it only adds two links to a card.
It reads LinkedIn, so it is a LinkedIn feature (D-01): off unless cfg.features.linkedin is on. A new profile writes it OFF; a
profile with no 'features' entry, or an entry that is not exactly true, counts as OFF (a missing setting never starts a request).
Kind: html. Terms: LinkedIn's terms do not allow automated reading, which is why this is opt-in and slow (read 2026-11-18, not allowed
by default, user's own choice). Rate: one request every PAUSE seconds, at most PER_SEARCH employers a search; a refusal stops it for
BLOCK_HOURS. Cache: state/company_sites.json, 180 days. Fixtures: tests/recorded/company_sites/ (none needed: the tests use fakes).
Requests say JobFinder/<version> like every other source (no browser User-Agent).
"""
import json
import re
from datetime import datetime, timedelta
from urllib.parse import urlparse

from jf import core, polite
from jf.core import errlog
from jf.profile import state as pstate  # noqa: E402

CACHE = "company_sites"
ENABLED = True
PER_SEARCH = 12          # employers looked up in one search (two page requests each, a pause between). The first real
PAUSE = 8.0              # search (18 Nov 2026) was refused with HTTP 999 after 4 employers at 40 / 3 s, so: fewer, slower
LOOKUP_NOW = 12          # employers one press of 'Look up now' reads (same pace as a search; never raised: LinkedIn refused at 40 / 3 s)
REFRESH_DAYS = 180
NO_SITE_DAYS = 30
FAILED_DAYS = 3
BLOCK_HOURS = 6
BLOCK_CODES = (429, 999, 403)

JOB_RX = re.compile(r"linkedin\.com/jobs/view/")
ORG_LINK = re.compile(r'topcard__org-name-link[^>]*?href="(https?://[a-z.]*linkedin\.com/company/[^"?#]+)', re.S)
COMPANY_URL = re.compile(r"^https?://[a-z.]*linkedin\.com/company/([^/?#]+)", re.I)
LD_RX = re.compile(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', re.S | re.I)
SAMEAS_RX = re.compile(r'"sameAs"\s*:\s*"(https?://[^"]+)"')
NOT_A_SITE = ("linkedin.", "licdn.", "schema.org", "w3.org", "facebook.", "twitter.", "x.com", "instagram.", "youtube.")


def linkedin_on(cfg):
    """True only when features.linkedin is explicitly true. Missing, unknown or unreadable = off (D-01)."""
    try:
        return ((cfg or {}).get("features") or {}).get("linkedin") is True
    except (AttributeError, TypeError):
        return False


def employer_key(name):
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


def company_page_from_job_html(html):
    """The employer's LinkedIn company page named by a job page's topcard, as https://www.linkedin.com/company/<slug>."""
    m = ORG_LINK.search(html or "")
    c = COMPANY_URL.match(m.group(1)) if m else None
    return f"https://www.linkedin.com/company/{c.group(1)}" if c else ""


def _is_site(u):
    host = (urlparse(u).hostname or "").lower()
    return bool(host) and not any(b in host for b in NOT_A_SITE)


def website_from_company_html(html):
    """The website a company page lists, from the page's Organization record (its 'sameAs'), else any 'sameAs' that is
    a site. Never a LinkedIn or social address."""
    found = []
    for blob in LD_RX.findall(html or ""):
        try:
            data = json.loads(blob)
        except ValueError:
            continue
        stack = [data]
        while stack:
            d = stack.pop()
            if isinstance(d, list):
                stack.extend(d)
            elif isinstance(d, dict):
                stack.extend(d.get("@graph") or [])
                if "Organization" in str(d.get("@type", "")):
                    same = d.get("sameAs")
                    found.extend([same] if isinstance(same, str) else [x for x in (same or []) if isinstance(x, str)])
    found.extend(SAMEAS_RX.findall(html or ""))
    return next((u for u in found if _is_site(u)), "")


def looks_wrong(employer, site):
    """True when none of the employer's name parts appear in the website's address: a hint to check it, nothing more."""
    host = (urlparse(site).hostname or "").lower().replace("-", "").replace(".", "")
    parts = [p for p in employer_key(employer).split() if len(p) >= 3 and p not in
             ("the", "inc", "ltd", "limited", "plc", "llc", "gmbh", "group", "and", "company", "sverige", "technologies", "uk", "ab")]
    parts = parts or [p for p in employer_key(employer).split() if len(p) >= 2]
    squashed = "".join(employer_key(employer).split())
    return bool(host) and bool(parts) and not (any(p in host for p in parts) or (len(squashed) >= 3 and squashed in host))


def _is_job_page(url):
    """Audit 11 M9: the address must really be on linkedin.com, not just contain the words (an address on the home network with linkedin.com in its path)."""
    from jf.core.http import host_is
    return bool(JOB_RX.search(url or "")) and host_is(url, "linkedin.com")


def linkedin_job_url(v):
    for r in v.get("sources") or []:
        if _is_job_page(r.get("url")):
            return r["url"]
    return v.get("url") if _is_job_page(v.get("url")) else ""


class Blocked(Exception):
    pass


def _get(session, url):
    r = session.get(url, headers=polite.HEADERS, timeout=core.TIMEOUT)
    if r.status_code in BLOCK_CODES:
        raise Blocked(f"HTTP {r.status_code}")
    r.raise_for_status()
    return r.text


def lookup(session, job_url, pause=PAUSE, sleep=polite.wait_for):
    """job page -> (company page, website). Raises Blocked when LinkedIn refuses; other failures are raised as they are."""
    page = company_page_from_job_html(_get(session, job_url))
    if not page:
        return "", ""
    sleep(pause)
    return page, website_from_company_html(_get(session, page))


def _age_days(iso, now):
    try:
        return (now - datetime.fromisoformat(iso)).days
    except (TypeError, ValueError):
        return 10**6


def _due(entry, now):
    if not entry:
        return True
    st, age = entry.get("status"), _age_days(entry.get("checked"), now)
    return {"ok": age >= REFRESH_DAYS, "no_site": age >= NO_SITE_DAYS, "failed": age >= FAILED_DAYS,
            "no_job": True}.get(st, True)


def _todo(kept, cache, now):
    """The employers to look up, in the order the jobs are shown: [(key, name, LinkedIn job url or '')]."""
    todo, seen = [], set()
    for v in kept:
        k = employer_key(v.get("employer"))
        e = (v.get("employer") or "").strip()
        # Low relevance jobs are not shown by default: their employers wait (the cache still answers if one is known)
        if not k or e.lower().startswith("confidential") or k in seen or v.get("category") == "Not relevant":
            continue
        seen.add(k)
        entry = cache.get(k)
        url = linkedin_job_url(v)
        if _due(entry, now) and (url or not entry):
            todo.append((k, e, url))
    return todo


def overview(kept, now=None, cfg=None):
    """What the Company websites screen shows (the owner, 18 Nov 2026): {jobs, have, waiting, blocked_until, last}. `have` = jobs whose
    employer's website is known; `waiting` = employers with a LinkedIn job page that are due a lookup; `blocked_until` = when
    LinkedIn's pause ends ('' when it is not paused); `last` = what the most recent 'Look up now' did. Reads the cache only."""
    cache = pstate.load_state(CACHE, {}) if ENABLED else {}        # the test suite never reads the owner's cache (tests/test_aaa_isolation.py)
    now = now or datetime.now()
    until = cache.get("_blocked_until", "")
    have = sum(1 for v in kept if (cache.get(employer_key(v.get("employer"))) or {}).get("website") or v.get("company_site"))
    return {"jobs": len(kept), "have": have, "waiting": len([1 for t in _todo(kept, cache, now) if t[2]]),
            "blocked_until": until if until and until > now.isoformat(timespec="seconds") else "",
            "last": cache.get("_last") or {}, "per_run": LOOKUP_NOW, "enabled": ENABLED,
            "switched_on": bool((((cfg or {}).get("company_sites")) or {}).get("enabled", True)), "linkedin_on": linkedin_on(cfg)}


def apply_cached(kept):
    """Fill the two card fields from the cache, without any request (a redraw after 'Look up now')."""
    cache = pstate.load_state(CACHE, {})
    for v in kept:
        entry = cache.get(employer_key(v.get("employer")))
        if entry:
            apply(v, entry)


def look_up_now(kept, say=print, cfg=None, **kw):
    """'Look up now' on the screen: the same lookup as in a search, for up to LOOKUP_NOW employers, at the same slow pace
    (PAUSE seconds apart; never faster). Says what happened and keeps it as state\\company_sites.json's '_last'."""
    r = update(kept, say=say, limit=LOOKUP_NOW, ignore_block=True, cfg=cfg, **kw)   # LinkedIn's pause only guards the automatic lookups in a search
    if r.get("looked") or r.get("blocked") or r.get("waiting"):
        cache = pstate.load_state(CACHE, {})
        cache["_last"] = {"when": datetime.now().isoformat(timespec="seconds"), "looked": r["looked"], "found": r["found"],
                          "failed": r["failed"], "waiting": r["waiting"], "blocked": r["blocked"]}
        try:
            pstate.save_state(CACHE, cache)
        except OSError as x:
            errlog.warn("could not save state\\company_sites.json", x, "The result of this lookup is not shown on the screen.")
    return r


def apply(v, entry):
    """The two card fields from a cache entry (empty strings when there is nothing)."""
    v["company_page"] = (entry or {}).get("company_page", "")
    v["company_site"] = (entry or {}).get("website", "")
    v["company_site_check"] = bool(v["company_site"]) and looks_wrong(v.get("employer", ""), v["company_site"])


def update(kept, say=print, limit=PER_SEARCH, pause=PAUSE, sleep=polite.wait_for, session=None, now=None, ignore_block=False, cfg=None):
    """Fill company_page / company_site on every kept job from the cache, looking up at most `limit` new employers.
    kept is already in the order the dashboard shows it, so the jobs you see first are looked up first."""
    if not linkedin_on(cfg):     # LinkedIn features are off (D-01), and a call with no settings at all counts as off (review 25 Nov): no request, answers already kept still show
        cache = pstate.load_state(CACHE, {})
        for v in kept:
            apply(v, cache.get(employer_key(v.get("employer"))))
        say("Company websites: not looked up, because LinkedIn features are switched off.")
        return {"have": sum(bool(v["company_site"]) for v in kept), "looked": 0, "found": 0, "failed": 0, "waiting": 0, "blocked": False}
    if not ENABLED:                                  # the test suite switches this off (tests/test_aaa_isolation.py)
        for v in kept:
            apply(v, None)
        return {"have": 0, "looked": 0, "found": 0, "failed": 0, "waiting": 0, "blocked": False}
    cache = pstate.load_state(CACHE, {})
    now = now or datetime.now()
    blocked_until = cache.get("_blocked_until", "")
    blocked = bool(blocked_until) and blocked_until > now.isoformat(timespec="seconds") and not ignore_block   # 'Look up now' is the owner's call: it tries anyway
    todo = _todo(kept, cache, now)
    looked = ok = failed = 0
    stop = ""
    if session is None:
        session = polite.Session()
    streak = 0
    for k, e, url in todo:
        if not url:                                  # no LinkedIn job page for this employer yet: free to say so, no request
            cache[k] = {"employer": e, "status": "no_job", "checked": now.isoformat(timespec="seconds")}
            continue
        if blocked or looked >= limit:
            continue
        looked += 1
        entry = {"employer": e, "checked": now.isoformat(timespec="seconds"), "job": url}
        try:
            page, site = lookup(session, url, pause, sleep)
            entry.update(company_page=page, website=site, status="ok" if site else "no_site" if page else "failed")
            if not page:
                entry["error"] = "the job page names no employer page"
            streak = 0
            ok += bool(site)
        except Blocked as x:                 # LinkedIn's doing, not the employer's: not recorded against it, asked again later
            streak += 1
            failed += 1
            if streak >= 2:
                stop = str(x)
                cache["_blocked_until"] = (now + timedelta(hours=BLOCK_HOURS)).isoformat(timespec="seconds")
                break
            longer = pause * 4               # one refusal: wait much longer before the one more try
            sleep(longer)
            continue
        except Exception as x:
            failed += 1
            entry.update(status="failed", error=core.short_err(x))
        cache[k] = entry
        sleep(pause)
    if not stop and not blocked and (not ignore_block or looked > failed):      # Look up now keeps the pause unless LinkedIn answered at least once
        cache.pop("_blocked_until", None)
    try:
        pstate.save_state(CACHE, cache)
    except OSError as x:
        errlog.warn("could not save state\\company_sites.json", x, "Company websites are looked up again next search.")
    have = 0
    for v in kept:
        apply(v, cache.get(employer_key(v.get("employer"))))
        have += bool(v["company_site"])
    waiting = max(0, len([1 for t in todo if t[2]]) - looked) if not blocked else len([1 for t in todo if t[2]])
    msg = f"Company websites: {have} of {len(kept)} jobs have one; {looked} employer(s) looked up this search ({ok} found, {failed} failed)"
    if stop:
        msg += f"; LinkedIn said {stop}, so no more lookups for {BLOCK_HOURS} hours"
    elif blocked:
        msg += f"; paused until {blocked_until[11:16]} after LinkedIn refused a request"
    elif waiting:
        msg += f"; {waiting} more employer(s) next search"
    say(msg + ".")
    return {"have": have, "looked": looked, "found": ok, "failed": failed, "waiting": waiting, "blocked": bool(stop or blocked)}
