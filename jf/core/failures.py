"""Which sources failed, search by search (logging, second batch item 4).

Each search's line in state\\search_log.json gets "failed": {what failed: the problem}. "What" is a whole source when
it failed outright ("Ashby") or one site of a source ("Employer career sites (optional watch list) · klaviyo (ashby)").
streaks() then finds what has failed in each of the latest searches, e.g. "klaviyo (ashby) has failed 5 searches
running since 12 Nov" - a one-off failure is ordinary, a repeated one needs a look. Standard library only."""

import re

SEP = " · "
# Problems that are not failures of one search (Health audit D7, D8, 30 Nov 2026): a file in the LinkedIn import folder that could not be
# read is a file to look at, not the source failing; a site that asked Job Finder to slow down is handled (it waits and tries later), so it
# is kept apart as "paused" and only reported when it lasts (PAUSED_RUNS searches running over PAUSED_HOURS: meaning review of step 5).
SLOW_DOWN = re.compile(r"asked us to slow down|paused until", re.I | re.S)
PAGINATION_LIMIT = r"^(?:page limit of \d+ reached|request budget of \d+ used|time budget of [\d.]+s reached)"
NOT_A_FAILURE = re.compile(SLOW_DOWN.pattern + r"|file\(s\) could not be imported|" + PAGINATION_LIMIT, re.I | re.S)
PAUSED_RUNS, PAUSED_HOURS = 3, 24
# Sources made of many sites: one site failing is that site's failure, never the whole source not answering (D9).
MANY_SITES = ("Employer career sites", "Recruiters")


def real_problems(problems):
    """The problems that are failures, in order. A source that failed outright (FAILED ...) always is, whatever the reason."""
    return [str(p) for p in problems if str(p).startswith("FAILED") or not NOT_A_FAILURE.search(str(p))]


def _what(source, p):
    site = p.split(": ", 1)[0].strip() if ": " in p and not p.startswith("FAILED") else ""
    return f"{source}{SEP}{site}" if site else source


def paused_of_search(stats):
    """{what was paused: problem}: the sites that asked Job Finder to slow down in this search (search_log 'paused')."""
    out = {}
    for source, problems in (stats.get("source_problems") or {}).items():
        for p in problems:
            p = str(p)
            if not p.startswith("FAILED") and SLOW_DOWN.search(p):
                out[_what(source, p)] = p
    return dict(list(out.items())[:200])


def of_search(stats):
    """{what failed: problem} from one search's stats (source_problems, kept by job_finder.collect)."""
    out = {}
    for source, problems in (stats.get("source_problems") or {}).items():
        for p in real_problems(problems):
            if p.startswith("FAILED"):
                out[source] = p
            else:
                site = p.split(": ", 1)[0].strip() if ": " in p else ""
                out[f"{source}{SEP}{site}" if site else source] = p
    return dict(list(out.items())[:200])


def trouble(statuses):
    """The sources that did not answer in a search, from its status rows (name, cls, message): a source that failed
    outright, or answered with a problem. One site of the optional watch list timing out, a source that is not used or is
    switched off, is not trouble. The one rule for the page banner, the end toast and the could-not-reach box."""
    return [(n, m) for n, cls, m in statuses
            if cls == "bad" or (cls == "warn" and "problem" in m and "not used" not in m and "switched off" not in m
                                and (not n.startswith(MANY_SITES) or _no_site_answered(m)) and _real_in_status(m))]


def _no_site_answered(msg):
    """A source of many sites did not answer only when none of its sites did (PREP2 re-review of step 5: '0 vacancies' is what
    was kept, not what was read). Career sites say '<k> of <n> employer career sites read' (jf/sources/ats); the recruiters say
    '<n> recruiters read' for every firm tried (jf/recruiters.py), so none answered when every firm has a problem."""
    m = re.search(r"\b(\d+) of \d+ employer career sites read", msg)
    if m:
        return int(m.group(1)) == 0
    m, k = re.search(r"\b(\d+) recruiters read", msg), re.search(r"(\d+) problem\(s\)", msg)
    if m:
        return int(m.group(1)) > 0 and bool(k) and int(k.group(1)) >= int(m.group(1))
    return msg.startswith("0 vacancies")


def _real_in_status(msg):
    """A status line '<n> vacancies retrieved; <k> problem(s): <p1>; <p2> ...' holds a real failure (only six are listed: more
    than six listed counts as real)."""
    m = re.search(r"(\d+) problem\(s\): (.*)$", msg, re.S)
    if not m:
        return True
    shown = [x for x in m.group(2).split("; ") if x.strip()]
    if int(m.group(1)) > 6:
        return True
    return bool(real_problems(shown))


def search_down(statuses):
    """No source answered at all (none ok, at least one in trouble): no internet, say, not 'no new matches' (walks R97, R98)."""
    statuses = [tuple(s) for s in (statuses or [])]
    return bool(statuses) and not answered_sources(statuses) and bool(trouble(statuses))


def answered_sources(statuses):
    """Names of sources that finished or returned usable adverts before an interruption."""
    return {name for name, status, message in statuses if status == "ok"
            or (status == "warn" and re.match(r"^[1-9][\d,]* vacancies retrieved\b", message))}


# a problem that is the site's own answer (an HTTP status): the site was reached, so the internet works
# and only a fault that is the site's to mend (5xx, or 429 busy): a 401/403/404 (key, block, moved address) is not cured by trying later, and a 407 is the person's own proxy
_ANSWERED = re.compile(r"\b(?:HTTPError|HTTP(?:\s*Error)?|status(?:\s*code)?)\s*:?\s*(?:5\d\d|429)\b|\b(?:5\d\d|429)\s+(?:Server|Client)\s+Error\b"
                       r"|too many (?:5\d\d|429) error responses", re.I)
# a problem where nothing answered: the connection itself
_NOT_REACHED = re.compile(r"could not connect|connect(?:ion)?\s*error|connecttimeout|readtimeout|timed out|timeout|name ?resolution|getaddrinfo|"
                          r"unreachable|no route|network is|ssl|proxy", re.I)
_GATEWAY = re.compile(r"gateway time-?out", re.I)        # 504's own name: the site's gateway answered, not a connection that timed out


def down_kind(statuses):
    """Why a search is down (search_down): "sites" when every source in trouble answered with a fault of its own (503 ...) and none
    was out of reach, so the internet works; "internet" otherwise (the words that say check your internet). None when the search is not down."""
    if not search_down(statuses):
        return None
    probs = [str(m) for _n, m in trouble([tuple(s) for s in statuses])]
    if all(_ANSWERED.search(p) and not _NOT_REACHED.search(_GATEWAY.sub("", _ANSWERED.sub("", p))) for p in probs):
        return "sites"
    return "internet"


def advice(what, problem):
    """What to try, in plain words, for something that keeps failing (second batch item 11)."""
    p, w = str(problem).lower(), what.lower()
    site = "the employer's careers page" if "career sites" in w else "the recruiter's vacancy page" if "recruiter" in w else "the site"
    fix_where = ("Settings > Employers to watch" if "career sites" in w else "Settings > Connections")       # E9-14: the screens that edit it, not a file name
    if "404" in p or "410" in p:
        return (f"{site[0].upper()}{site[1:]} is no longer at the address Job Finder uses - it has probably moved "
                f"(as Klaviyo did from Ashby to Greenhouse). Look it up and change it in {fix_where}, or switch it off there.")
    if any(x in p for x in ("403", "429", "rate-limited", "blocked", "captcha", "slow down")):
        return (f"{site[0].upper()}{site[1:]} is refusing automated reading. It often passes on its own; if it lasts a week, "
                f"switch it off in {fix_where} and check it by hand.")
    if any(x in p for x in ("could not connect", "timed out", "timeout", "connection")):
        return ("The site did not answer. If only this one fails, it was down or slow - try again later; "
                "if many fail, check the internet connection.")
    if any(x in p for x in ("500", "502", "503", "504")):
        return "The site itself has a fault. Nothing to do on your side unless it lasts more than a week."
    if "browser reader" in p or "playwright" in p or "brave" in p:
        return "The hidden browser could not start. Run Install.bat again, or check that Brave is installed."
    return "See Health check > Search details for the full message."


def streaks(runs, least=2):
    """What failed in the latest search and in the searches just before it, newest search first:
    [{"what", "runs", "since", "problem"}], longest streak first. Searches recorded before this was added (no
    "failed" key) end a streak."""
    runs = [r for r in runs if isinstance(r, dict) and not r.get("trial")]      # a trial search (--no-history) is not one of his searches
    if not runs or "failed" not in runs[-1]:
        return []
    out = []
    for what, problem in (runs[-1].get("failed") or {}).items():
        n, since = 0, runs[-1].get("when", "")
        for r in reversed(runs):
            if what not in (r.get("failed") or {}):
                break
            n, since = n + 1, r.get("when", since)
        if n >= least and not SLOW_DOWN.search(str(problem)):     # an older search's failed list may still hold a slow-down
            out.append({"what": what, "runs": n, "since": since, "problem": problem, "advice": advice(what, problem)})
    for what, problem in (runs[-1].get("paused") or {}).items():          # a site that keeps asking us to wait: reported once it lasts
        if any(o["what"] == what for o in out):
            continue                                                       # this site already has a failure row: one row per site
        n, since = 0, runs[-1].get("when", "")
        for r in reversed(runs):
            if what not in (r.get("paused") or {}) and what not in (r.get("failed") or {}):
                break
            n, since = n + 1, r.get("when", since)
        hours = _hours(since, runs[-1].get("when", ""))
        if n >= max(least, PAUSED_RUNS) and (hours is None or hours >= PAUSED_HOURS):     # no readable time: the count of searches decides
            out.append({"what": what, "runs": n, "since": since, "problem": problem, "advice": advice(what, problem)})
    return sorted(out, key=lambda x: (-x["runs"], x["what"]))


def _hours(a, b):
    from datetime import datetime
    try:
        return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 3600
    except (TypeError, ValueError):
        return None
