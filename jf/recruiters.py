"""Recruiters and executive-search firms as a job source (recruiters.json).

Two ways to read a recruiter, both free and read-only:
  teamtailor - the firm's Teamtailor job feed (the same reader as for employers)
  page       - the firm's own vacancy page: its job links are collected with the titles shown on the page; ONLY the
               jobs whose title passes your title screen are opened in full (the normal 'fetching full adverts'
               step), and the advert's place, employer and text are read from the job page itself. Opened pages are
               cached for 7 days, so a recruiter's site is not read again and again.
  browser    - like 'page', for a vacancy page whose job list only appears with JavaScript: the page is opened in
               Brave, hidden (headless, through Playwright for Python - nothing is shown on screen and notifications
               are switched off), and its links and titles are then collected exactly as for 'page'. Job pages are
               read with plain requests as for 'page'; the browser opens one only when plain reading gives no text.
               If Playwright or Brave is missing, that firm shows the error on the Recruiters tab; the search goes on.
  none       - nothing public to read (executive search, a site that refuses automated reading): listed on the
               dashboard as a contact, never read.

Recruiters seldom name the employer. Such a job is shown as 'Confidential client (via <firm>)'. Every job keeps
the recruiter as its source ('Recruiter: Safemind'), so the dashboard can say what each firm brings.
"""
import json
import re
import threading
import time
from datetime import datetime, timedelta
from html import unescape
from pathlib import Path
from urllib.parse import urljoin

import requests

from jf.sources import ats
from jf.profile import countries
from jf.core import paths
from . import polite
from .core import TIMEOUT, NotConfigured, Result, short_err, strip_html, text_lines, vacancy
from jf.profile.state import load_state, save_state
from jf.core import errlog

def directory():
    """recruiters.json in the profile, looked up at call time; a test may set recruiters.DIRECTORY."""
    return globals().get("DIRECTORY") or paths.P("recruiters.json")


def __getattr__(name):
    if name == "DIRECTORY":
        return directory()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


READ_KINDS = ("teamtailor", "page", "browser")     # the kinds a search reads; 'none' is a contact only
CACHE_DAYS = 7
GENERIC = re.compile(r"(?i)^(read more|apply|apply now|view|view job|view role|view vacancy|see more|more|läs mer|ansök|"
                     r"se tjänst|mer info|details|find out more|more info!?|läs mer och ansök)$")
CLOSED = re.compile(r"(?i)\b(this (role|position|job|vacancy) (has been|is) (filled|closed)|position filled|"
                    r"no longer (accepting|available)|tjänsten är tillsatt|uppdraget är tillsatt|ansökningstiden har gått ut)\b")
# 'X till Axfood IT', 'X to Ongoing Warehouse': the client must start with a capital letter, so a phrase such as
# 'CTO to lead AI-native transformation' is not read as an employer called 'lead AI-native transformation'
CLIENT = re.compile(r"\s+(?i:till|to|at|for|hos|på)\s+([A-ZÅÄÖ0-9][\w&.,'’ -]{1,60})$")


def load():
    try:
        return json.loads(directory().read_text(encoding="utf-8")).get("recruiters", [])
    except FileNotFoundError:
        return []


def source_name(r):
    label = "Employer careers" if r.get("direct_employer") else "Recruiter"
    return f"{label}: {r['name']}"


def client_of(title, firm):
    """'Senior AI Engineer till Axfood IT' -> 'Axfood IT'; otherwise the employer is not named."""
    m = CLIENT.search(title or "")
    if m and len(m.group(1).split()) <= 6 and not re.search(r"(?i)\b(you|our|a|an|the|en|ett|vårt|din)\b", m.group(1)):
        return m.group(1).strip(" -,")
    return f"Confidential client (via {firm})"


BRAVE = Path("C:/Program Files/BraveSoftware/Brave-Browser/Application/brave.exe")
# hidden, quiet and without a profile of its own: no notifications, no permission questions, no sound, no first-run pages
BROWSER_ARGS = ["--disable-notifications", "--deny-permission-prompts", "--mute-audio", "--no-first-run",
                "--no-default-browser-check", "--disable-background-networking"]
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
THIN = 300               # a job page with less readable text than this was built by JavaScript: the browser reads it
_one_browser = threading.Lock()   # job pages are opened 8 at a time; only one hidden Brave runs at any moment


def render(url):
    """The page as a browser shows it once its JavaScript has run: (html, final address). Brave runs hidden."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise RuntimeError("the browser reader needs Playwright for Python (not installed)") from None
    if not BRAVE.exists():
        raise RuntimeError(f"the browser reader needs Brave ({BRAVE} not found)")
    with _one_browser:
        try:
            with sync_playwright() as p:
                b = p.chromium.launch(executable_path=str(BRAVE), headless=True, args=BROWSER_ARGS)
                try:
                    ctx = b.new_context(locale="en-GB", user_agent=BROWSER_UA, permissions=[])
                    # pictures, fonts and video are not needed to read a job list
                    ctx.route("**/*", lambda rt: rt.abort() if rt.request.resource_type in ("image", "media", "font")
                              else rt.continue_())
                    pg = ctx.new_page()
                    pg.goto(url, wait_until="domcontentloaded", timeout=45000)
                    try:
                        pg.wait_for_load_state("networkidle", timeout=20000)
                    except Exception as e:
                        errlog.warn("recruiters.render", e, "The program carried on with a default.")
                        pass                     # some sites never fall quiet; what has appeared by now is read
                    pg.wait_for_timeout(2000)
                    return pg.content(), pg.url
                finally:
                    b.close()
        except Exception as e:
            raise RuntimeError(f"browser reader: {str(e).splitlines()[0][:200]}") from None


def _html(r):
    """The page's text. A server that names no character set gets UTF-8 when the bytes are UTF-8 (requests would
    guess ISO-8859-1 and turn 'Elektromobilität' into 'ElektromobilitÃ¤t')."""
    if "charset" not in r.headers.get("content-type", "").lower():
        try:
            return r.content.decode("utf-8")
        except UnicodeDecodeError:
            pass
    return r.text


def clean_title(t):
    """'L2 Security Analyst (m/f/d)' -> 'L2 Security Analyst'; 'Ledigt jobb : REGIONCHEF SYD' -> 'REGIONCHEF SYD'."""
    t = re.sub(r"(?i)\s*\((?:[mwfdxh]\s*/\s*){1,3}[mwfdxh]\)\s*", " ", t or "")
    t = re.sub(r"(?i)^\s*(?:ledigt jobb|lediga jobb|job|vacancy)\s*:\s*", "", t)
    return re.sub(r"\s{2,}", " ", t).strip()


def card_title(a_html):
    """The title inside a job card that is one big link (date, reference, title, salary, place, teaser): the link's
    'View job: ...' label, else its first heading, else an element called title/heading, else its first paragraph."""
    tag = re.match(r"(?is)<a\b[^>]*>", a_html)
    lab = re.search(r'(?i)\baria-label="(?:view job:\s*)?([^"]+)"', tag.group(0) if tag else "")
    found = [unescape(lab.group(1))] if lab else []
    for pat in (r"(?is)<h[1-6]\b[^>]*>(.*?)</h[1-6]>",
                r'(?is)<(\w+)\b[^>]*class="[^"]*(?:title|heading)[^"]*"[^>]*>(.*?)</\1>',
                r"(?is)<p\b[^>]*>(.*?)</p>"):
        found += [m.group(m.lastindex) for m in re.finditer(pat, a_html)]
    for t in found:
        t = re.sub(r"\s+", " ", strip_html(t)).strip()
        if 3 < len(t) <= 110 and not GENERIC.match(t):
            return t
    return ""


def listing(url, link_rx, html=None, cards=False, no_title=None):
    """A vacancy page -> [(job url, title shown on the page)], in page order, without repeats. 'html' is the page
    as the browser drew it (kind 'browser'); without it the page is read with plain requests.
    cards=True (kind 'browser' only): a link that is a whole job card gives the card's title element, cleaned.
    It is NOT used for kind 'page': a job's identity (and so your marks on it) is made from this title, and
    changing how the firms already read find their titles would make their jobs look new.
    no_title: a firm's own pattern for link text that is never a title (Novare: every link says 'Novare Executive
    Search'); such a job gets '' - not a title made from its address - so the job page's own title is used.
    Only firms that name a pattern in recruiters.json are affected."""
    if html is None:
        r = polite.get(url)
        r.raise_for_status()
        html = _html(r)
    rx, out, seen, untitled = re.compile(link_rx), [], set(), set()
    blank = re.compile(no_title, re.I) if no_title else None
    for m in re.finditer(r'(?is)<a\b[^>]*href="([^"#]+)"[^>]*>(.*?)</a>', html):
        href = urljoin(url, unescape(m.group(1)))
        if not href.lower().startswith(("http://", "https://")):
            continue                                 # 'mailto:?body=<job address>' (share by e-mail) is not a job link
        if not rx.search(href) or href.rstrip("/") == url.rstrip("/"):
            continue
        text = re.sub(r"\s+", " ", strip_html(m.group(2))).strip()
        text = text.split(" | ")[0].strip()          # cards often add ' | Example City | £150k' after the title
        if cards and re.search(r"(?i)<(div|p|h[1-6]|li)\b", m.group(2)):
            # a whole card (date, reference, title, salary, place): its title element; if none, the text only when
            # it is short enough to be a title, else the job page's own title
            text = card_title(m.group(0)) or (text if len(text) <= 110 else "")
            text = clean_title(text.split(" | ")[0])
        elif len(text) > 110:                        # a whole card, not a title: the job page gives the real one
            text = ""
        elif cards:
            text = clean_title(text)
        if blank and blank.fullmatch(text):
            text = ""
            untitled.add(href)
        if href in seen:
            # the same job linked twice (image + title): keep the better text
            for i, (h, t) in enumerate(out):
                if h == href and (not t or GENERIC.match(t)) and text and not GENERIC.match(text):
                    out[i] = (h, text)
            continue
        seen.add(href)
        out.append((href, "" if GENERIC.match(text or "x") else text))
    return [(h, t or ("" if h in untitled else slug_title(h))) for h, t in out]


def slug_title(url):
    """The title from the job's address ('/jobs/head-of-sales-123/' -> 'Head Of Sales'); '' when the address holds no
    title ('/project171/'). A code at the end ('/jobs/<title>/<uuid>', Digital Execs) is skipped."""
    parts = [p for p in url.rstrip("/").split("/") if p]
    s = parts[-1] if parts else ""
    if re.fullmatch(r"[0-9a-fA-F-]{20,}", s) and len(parts) > 1:
        s = parts[-2]
    s = re.sub(r"^\d+-", "", s)
    s = re.sub(r"-\d+$", "", s)
    if "-" not in s and not re.fullmatch(r"[A-Za-zÅÄÖåäö]+", s or "x") or re.fullmatch(r"(?i)project\d*|job\d*|\d+", s):
        return ""
    return " ".join(w.upper() if w in ("vp", "ceo", "cto", "cio", "cco", "emea", "uk", "it", "ai", "md") else w.capitalize()
                    for w in s.split("-"))


def _ld_jobs(html_text):
    out = []
    for m in re.finditer(r'(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html_text):
        try:
            data = json.loads(m.group(1).strip())
        except ValueError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        out += [d for d in items if isinstance(d, dict) and str(d.get("@type", "")).lower() == "jobposting"]
    return out


def _ld_place(d):
    locs = d.get("jobLocation") or []
    locs = locs if isinstance(locs, list) else [locs]
    parts = []
    for l in locs:
        a = (l or {}).get("address") or {}
        if isinstance(a, dict):
            parts.append(", ".join(str(x) for x in (a.get("addressLocality"), a.get("addressRegion"), a.get("addressCountry"))
                                   if x and not isinstance(x, dict)))
    return "; ".join(p for p in parts if p)


LOCATION_LABEL = re.compile(r"(?i)^\W*(?:locations?|placering|ort|arbetsort)\s*[:\-–]\s*(.{2,80})$")


def place_from_text(raw, geo):
    """The job's place from the advert text, when the page gives no structured place."""
    text = strip_html(raw)
    # the first place of ours named in the advert (your own cities and districts ...), else none: a job
    # whose place cannot be read is reported as outside your search area rather than guessed
    best = None
    for name, market, in_scope, rx in geo.areas:
        m = rx.search(text)
        if m and in_scope and (best is None or m.start() < best[0]):
            best = (m.start(), m.group(0))
    if best:
        return best[1]
    # no city of ours: an explicit 'Location: UK / Hybrid' (or a country name), or the country named near the top of the
    # advert, is kept so the job can go to Needs review ('the advert names only the country') - unless another
    # country (USA, Germany ...) is named first.
    # The label is read LINE BY LINE. Until 16 Nov 2026 it was read from the flattened text, where 'Location: UK /
    # Hybrid' runs straight on into the next line ('... Hybrid Sector: Executive Sales ...'), so it never counted as
    # country-only and five real Selective Search roles were rejected as 'names no place'.
    for line in text_lines(raw).splitlines():
        lab = LOCATION_LABEL.match(line.strip())
        if not lab:
            continue
        value = lab.group(1).split("|")[0].strip()
        for cand in (value, re.split(r"(?i)\s+with\s+", value)[0]):   # 'Home-Based (UK) with international travel to Japan'
            if geo.country_only(cand):
                return cand
        return ""        # the advert states its place and it is not ours ('New York, USA', 'North America')
    # the first country name in the top of the advert counts only when it is one of the profile's own countries
    own = countries.all_names(geo.countries)
    others = [w for w in ("USA", "United States", "US", "Germany", "France", "Netherlands", "Dubai", "UAE", "Singapore", "Japan", "New York") if w not in own]
    m = re.search(r"(?<!\d )(?<!\d)\b(" + "|".join(re.escape(n) for n in own + others) + r")\b", text[:800])
    return m.group(1) if m and m.group(1) in own else ""


def _body(t):
    return re.sub(r"(?is)<(script|style|nav|header|footer|form)[^>]*>.*?</\1>", " ", t)


def page_detail(url, firm, geo, cache, browser=False):
    """Open one job page: (raw text, place, employer, published, closed?). Cached for CACHE_DAYS. With browser=True
    (kind 'browser') a page whose plain text is too thin to be an advert is opened in hidden Brave instead."""
    hit = cache.get(url)
    if hit and "title" in hit and hit.get("when", "") >= (datetime.now() - timedelta(days=CACHE_DAYS)).strftime("%Y-%m-%d"):
        if not hit.get("location"):       # a page cached before its place could be read is read again from the kept text
            hit["location"] = place_from_text(hit.get("raw", ""), geo)
        return hit
    from jf.core.http import public_http_url
    if not public_http_url(url):                      # audit 11 M9: never call an address on this PC or the home network
        raise ValueError("not a public web address")
    r = polite.get(url)
    r.raise_for_status()
    t = _html(r)
    if browser and len(strip_html(_body(t))) < THIN and not _ld_jobs(t):
        t = render(url)[0]
    body = _body(t)
    main = re.search(r"(?is)<(main|article)[^>]*>(.*?)</\1>", body)
    raw = main.group(2) if main and len(strip_html(main.group(2))) > 300 else body
    ld = _ld_jobs(t)
    place, employer, published, deadline, advert_place = "", "", "", "", ""
    # the job's own title: structured data, else the page's og:title / <title> without ' | Example City | £..' and ' - Firm'
    og = re.search(r'(?is)<meta[^>]+property="og:title"[^>]+content="([^"]+)"', t) or re.search(r"(?is)<title>(.*?)</title>", t)
    title = unescape((ld[0].get("title") if ld and ld[0].get("title") else (og.group(1) if og else "")) or "")
    title = unescape(unescape(title))            # some sites escape twice ('&amp;#038;' -> '&')
    title = re.split(r"\s+\|\s+", title)[0]
    title = re.sub(r"\s+[-–|]\s+" + re.escape(firm) + r".*$", "", title, flags=re.I).strip()
    # Page Executive / Michael Page job pages end their title with the reference ('Chief Digital Officer -
    # JN-082026-7083034'). Safe to drop: a job's key is made from the list title before the advert is read.
    title = re.sub(r"(?i)\s+[-–|]\s+JN-\d{6}-\d+$", "", title)
    if browser:
        title = clean_title(title)
    if ld:
        d = ld[0]
        place = _ld_place(d)
        org = d.get("hiringOrganization") or {}
        name = (org.get("name") if isinstance(org, dict) else str(org or "")) or ""
        if name and firm.lower().split()[0] not in name.lower():
            employer = name
        published = d.get("datePosted") or ""
        deadline = str(d.get("validThrough") or "")[:10]
        description = d.get("description") or ""
        labels = {match[1].strip() for line in text_lines(description).splitlines()
                  if (match := LOCATION_LABEL.match(line.strip()))}
        if len(labels) == 1:
            advert_place = labels.pop()
        if len(strip_html(description)) > len(strip_html(raw)) * 0.5:
            raw = description
    text = strip_html(raw)
    place = place or place_from_text(raw, geo)
    rec = {"when": datetime.now().strftime("%Y-%m-%d"), "title": title[:150], "raw": raw[:60000], "location": place, "employer": employer,
           "published": published, "application_deadline": deadline, "closed": bool(CLOSED.search(text[:4000])),
           "advert_location": advert_place}
    cache[url] = rec
    return rec


def search_firms(starter_pages=()):
    """Combine the active profile entries and the starter pages, respecting configured overrides."""
    configured = load()
    feeds = {r.get("feed") for r in configured}
    firms = [r for r in configured if r.get("active") and r.get("kind") in READ_KINDS]
    return firms + [r for r in starter_pages if r["feed"] not in feeds]


def recruiter_jobs(c, ctx):
    """Source for the normal search: active configured recruiters and eligible public starter pages."""
    firms = search_firms(ctx.get("starter_pages", ()))
    if not firms:
        raise NotConfigured("no active recruiter or careers pages")
    geo, res = ctx["geo"], Result()
    cache = load_state("recruiter_pages", {})
    stats = load_state("recruiter_stats", {})
    now = datetime.now().isoformat(timespec="seconds")
    max_pages = int(c.get("max_pages_per_recruiter", 40))
    for r in firms:
        name, src = r["name"], source_name(r)
        st = stats.setdefault(name, {})
        try:
            if r["kind"] == "teamtailor":
                jobs, listed = ats.teamtailor(r["feed"], ctx)
                for v in jobs:
                    v["source"], v["employer"] = src, client_of(v["title"], name)
                    v["found_by"].add(src)
            else:
                use_browser = r["kind"] == "browser"
                html = render(r["feed"])[0] if use_browser else None
                links = listing(r["feed"], r["link"], html, cards=use_browser, no_title=r.get("no_title"))[:max_pages]
                listed, jobs = len(links), []
                for url, title in links:
                    if not title:       # neither the list nor the address gives a title: the job page's own (kept 7 days)
                        try:
                            title = page_detail(url, name, geo, cache, use_browser).get("title", "")
                        except Exception as e:      # this one job is left out; the firm's other jobs are still read
                            errlog.warn(f"recruiter {name}: reading a job page for its title", e, f"Left out: {url}")
                            continue
                        if not title:
                            continue
                    def detail(url=url, firm=name, use_browser=use_browser, advert_location=r.get("advert_location", False)):
                        d = page_detail(url, firm, geo, cache, use_browser)
                        location = (d.get("advert_location") if advert_location else None) or d["location"]
                        return {"raw": d["raw"], "location": location, "published": d["published"], "closed": d["closed"],
                                "employer": d["employer"], "title": d.get("title", ""),
                                "application_deadline": d.get("application_deadline")}
                    employer = name if r.get("direct_employer") else client_of(title, name)
                    v = vacancy(title, employer, "", src, url, url, found_by=src, detail=detail)
                    v["geo_pending"] = True                 # the place is read from the job page if the title passes
                    v["_recruiter_page"] = True
                    jobs.append(v)
            res.jobs += jobs
            res.read += listed
            st.update(last_run=now, listed=listed, error="", last_success=now)
        except Exception as e:
            st.update(last_run=now, error=short_err(e))
            res.problems.append(f"{name}: {short_err(e)}")
    save_state("recruiter_stats", stats)
    ctx["_recruiter_cache"] = cache
    noun = "recruiter and employer pages" if any(r.get("direct_employer") for r in firms) else "recruiters"
    res.note = f"{len(firms)} {noun} read, {res.read} vacancies listed"
    return res


def save_cache(ctx):
    cache = ctx.get("_recruiter_cache")
    if cache is not None:
        cutoff = (datetime.now() - timedelta(days=CACHE_DAYS * 2)).strftime("%Y-%m-%d")
        save_state("recruiter_pages", {k: v for k, v in cache.items() if v.get("when", "") >= cutoff})


def panel_rows(kept):
    """For the dashboard: each recruiter with what it brought in the last search."""
    stats = load_state("recruiter_stats", {})
    rows = []
    for r in load():
        src = source_name(r)
        mine = [v for v in kept if any(x.get("source") == src for x in v.get("sources", [])) or v.get("source", "").startswith(src)]
        st = stats.get(r["name"], {})
        rows.append({**r, "listed": st.get("listed"), "error": st.get("error", ""), "last_success": st.get("last_success", ""),
                     "kept": len(mine), "matches": sum(1 for v in mine if v["category"][0] in "EGP"),
                     "also_elsewhere": sum(1 for v in mine if len(v.get("sources", [])) > 1)})
    return rows
