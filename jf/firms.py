"""'Add a firm': work out HOW Job Finder can read one employer's jobs from a web address the user pastes. Read-only.

Answer kinds (plain words for the screen):
  platform  - a known recruitment platform (Greenhouse, Lever, Teamtailor ...): reads cleanly, a trial list is shown.
  page      - an ordinary page whose HTML lists jobs (schema.org JobPosting data or job links): readable, trial list from the page.
  browser   - the page builds its list with scripts, so a plain read sees almost nothing: needs a real browser (not built yet).
  contact   - refused, login needed, or nothing job-like found: ask the firm for a feed, or add jobs by hand.
Nothing is saved here and only GET requests are made; saving the firm is the caller's job (after the user presses Add).
`http` and `trial` are injectable so tests never touch the network."""
import csv
import json
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse

from jf.sources import ats

JOB_WORDS = re.compile(r"(?i)/(jobs?|careers?|vacanc(?:y|ies)|positions?|openings?|stellen|karriere|lediga-jobb|jobb)(?:/|$|\?|-)")
LD_JSON = re.compile(r'(?is)<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>')
LINK = re.compile(r'(?is)<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>')
TAGS = re.compile(r"(?s)<[^>]+>")
MAX_TRIAL = 10


def _text(html):
    return re.sub(r"\s+", " ", TAGS.sub(" ", re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", html or ""))).strip()


def _postings(node, out):
    if isinstance(node, list):
        for n in node:
            _postings(n, out)
    elif isinstance(node, dict):
        t = node.get("@type")
        if t == "JobPosting" or (isinstance(t, list) and "JobPosting" in t):
            out.append(str(node.get("title") or "").strip())
        for v in node.values():
            if isinstance(v, (list, dict)):
                _postings(v, out)


def _from_page(url, html):
    """Titles from JobPosting data, else from links that look like job links."""
    titles = []
    for m in LD_JSON.finditer(html or ""):
        try:
            _postings(json.loads(m.group(1)), titles)
        except ValueError:
            continue
    titles = [t for t in titles if t]
    if titles:
        return titles[:MAX_TRIAL], "page data (schema.org JobPosting)"
    found = []
    for href, label in LINK.findall(html or ""):
        words = _text(label)
        if JOB_WORDS.search(urljoin(url, href)) and 8 <= len(words) <= 120 and words.lower() not in found:
            found.append(words)
    return found[:MAX_TRIAL], "links on the page"


def detect(url, http=None, trial=None):
    """-> {kind, platform, site, trial_jobs, message, button}. `http(url)` returns (status, html); `trial(platform, site)` returns titles."""
    url = (url or "").strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url if "." in url else url
    from jf.core.http import public_http_url
    if not re.match(r"^https?://[^/\s]+\.[^/\s]+", url, re.I) or not public_http_url(url):
        return {"kind": "contact", "platform": "", "site": "", "trial_jobs": [],
                "message": "That does not look like a web address. Copy the address of the firm's jobs page from your browser.",
                "button": "Try another address"}
    d = ats.discover(url)
    if d:
        return _platform(d, trial)
    status, html = (http or _default_http)(url)
    if status in (401, 403, 429, 999) or status >= 500 or not html:
        return {"kind": "contact", "platform": "", "site": "", "trial_jobs": [],
                "message": f"The site did not let Job Finder read it (answer {status}). Ask the firm for a job feed, or add their jobs by hand.",
                "button": "Add jobs by hand"}
    embedded = ats.discover_in_page(html)      # the firm's own careers page shows a Greenhouse, Lever, Ashby ... board: read that board (30 Nov 2026)
    if embedded:
        return _platform(embedded, trial)
    titles, how = _from_page(url, html)
    if titles:
        return {"kind": "page", "platform": "", "site": urlparse(url).netloc, "trial_jobs": titles,
                "message": f"Job Finder can read this page ({how}). {len(titles)} jobs found in the trial.", "button": "Add this firm"}
    if len(_text(html)) < 400 or re.search(r"(?i)enable javascript|__NEXT_DATA__|id=[\"']root[\"']|ng-app", html):
        return {"kind": "browser", "platform": "", "site": urlparse(url).netloc, "trial_jobs": [],
                "message": "This page builds its job list with scripts, so Job Finder cannot see the jobs by reading it. Add jobs by hand, or ask the firm which job platform it uses.",
                "button": "Add jobs by hand"}
    return {"kind": "contact", "platform": "", "site": urlparse(url).netloc, "trial_jobs": [],
            "message": "No jobs could be found on this page. Open the firm's jobs page in your browser and paste that address instead.",
            "button": "Try another address"}


def _platform(d, trial):
    """The answer for a known platform board (from the pasted address or from the page it opened), with its trial list."""
    platform, site = d
    try:
        titles = list(trial(platform, site)) if trial else []
    except Exception as e:  # noqa: BLE001 - a failing trial is an answer, not a crash
        return {"kind": "contact", "platform": platform, "site": site, "trial_jobs": [],
                "message": f"This is a {platform} jobs site, but reading it failed ({type(e).__name__}). Try again later, or add jobs by hand.",
                "button": "Try again"}
    return {"kind": "platform", "platform": platform, "site": site, "trial_jobs": titles[:MAX_TRIAL],
            "message": f"This firm uses {platform}. Job Finder can read it directly." + ("" if titles else " It lists no jobs right now."),
            "button": "Add this firm"}


LISTS = Path(__file__).resolve().parent.parent / "packs" / "firm_lists"
LIST_PLATFORMS = ("varbi", "softgarden")     # BORROWED from ats-scrapers company lists (MIT; see THIRD-PARTY-LICENSES.md)


def _load_lists(folder=None):
    """[(name, platform, site)] from packs/firm_lists/<platform>.csv. A missing or damaged file gives no rows for that platform."""
    rows = []
    for platform in LIST_PLATFORMS:
        try:
            with open(Path(folder or LISTS) / f"{platform}.csv", encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f):
                    name, slug = (r.get("name") or "").strip(), (r.get("slug") or "").strip()
                    if name and re.fullmatch(r"[A-Za-z0-9-]+", slug):
                        rows.append((name, platform, slug))
        except (OSError, ValueError, csv.Error):
            continue
    return rows


def suggest(text, limit=8, folder=None):
    """Firms whose name contains what the user typed (2 or more letters), from the borrowed company lists. Read-only; nothing is requested
    from the network. -> [{name, platform, site}], names that start with the text first. Candidates only: 'Add this firm' still runs detect()."""
    q = (text or "").strip().casefold()
    if len(q) < 2:
        return []
    hits = [(0 if n.casefold().startswith(q) else 1, n.casefold(), n, p, s) for n, p, s in _load_lists(folder) if q in n.casefold()]
    out, seen = [], set()
    for _, _, n, p, s in sorted(hits):
        if (p, s) not in seen:
            seen.add((p, s))
            out.append({"name": n, "platform": p, "site": s})
    return out[:limit]


def _default_http(url):
    import requests
    from . import polite
    try:
        r = polite.get(url, timeout=15)
        return r.status_code, r.text
    except polite.RateLimited:      # the host asked us to slow down (now or earlier): the screen says the site did not let us read it
        return 429, ""
    except requests.RequestException:
        return 0, ""
