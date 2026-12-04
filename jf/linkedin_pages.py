"""Assisted import of job adverts that YOU open in your own browser.

Nothing here contacts LinkedIn or any other site. It reads files you put in the import folder:
  * a saved job page  - Ctrl+S in the browser (.html / .htm, or .mhtml / .mht "single file")
  * a text file       - a pasted job link, or a pasted description (the dashboard's Add a job writes these)

LinkedIn changes its page layout often, so the reader tries several layers, best first:
  1. the structured job data many job pages embed (JSON-LD "JobPosting");
  2. LinkedIn's logged-in and public job-page layouts (known element names);
  3. general clues: the page title ("Title | Employer | LinkedIn"), the "About the job" heading, the link.
It also reads saved pages from other job sites when they carry JSON-LD job data.

NOTE: built and tested against sample pages written in LinkedIn's known layouts, not yet against a page you
saved yourself. Every import is listed in the dashboard with what was found and what was missing."""
import email
import email.policy
import json
import re
from datetime import datetime, timedelta
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urlsplit

from .core import FULL_ADVERT_CHARS, parse_date
from jf.core import errlog

JOB_ID = [re.compile(r"linkedin\.com/(?:comm/)?jobs/view/(?:[\w%-]*?-)?(\d{6,})"),
          re.compile(r"[?&]currentJobId=(\d{6,})")]
SLUG = re.compile(r"/jobs/view/([a-z0-9-]+?)-at-([a-z0-9-]+?)-(\d{6,})", re.I)
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
BLOCK = {"p", "div", "br", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "section", "article", "tr", "header",
         "footer", "table", "dl", "dt", "dd", "blockquote", "li"}
SKIP = {"script", "style", "noscript", "template", "svg", "button", "head", "title"}
DESC_CLASSES = ("jobs-description__content", "jobs-description-content__text", "jobs-box__html-content",
                "show-more-less-html__markup", "description__text", "jobs-description__container")
TITLE_CLASSES = ("job-title", "top-card-layout__title", "topcard__title", "jobs-unified-top-card__job-title")
CARD_CLASSES = ("job-card-container", "job-card-list", "base-search-card", "jobs-search-results__list-item",
                "job-search-card", "scaffold-layout__list-item")
EMPLOYMENT = ["Full-time", "Part-time", "Contract", "Temporary", "Internship", "Volunteer", "Heltid", "Deltid"]
SENIORITY = ["Executive", "Director", "Mid-Senior level", "Associate", "Entry level"]
WORKPLACE = ["Remote", "Hybrid", "On-site"]
TRUNCATED = re.compile(r"(…|\.\.\.)\s*(see more|show more|more|visa mer|läs mer)?\s*$", re.I)


# ------------------------------------------------------------- a small DOM ---

class Node:
    __slots__ = ("tag", "attrs", "kids", "parent")

    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.kids, self.parent = tag, attrs, [], parent

    @property
    def cls(self):
        return self.attrs.get("class") or ""

    def walk(self):
        for k in self.kids:
            if isinstance(k, Node):
                yield k
                yield from k.walk()

    def raw(self):
        return "".join(k if isinstance(k, str) else k.raw() for k in self.kids)

    def text(self, with_buttons=False):
        out = []
        self._text(out, with_buttons)
        lines = (re.sub(r"[ \t\xa0​]+", " ", x).strip() for x in "".join(out).split("\n"))
        return "\n".join(x for x in lines if x)

    def _text(self, out, with_buttons):
        if (self.tag in SKIP and not (with_buttons and self.tag == "button")) or "visually-hidden" in self.cls \
                or self.attrs.get("aria-hidden") == "true" and self.tag not in ("div", "section"):
            return
        if self.tag == "li":
            out.append("\n• ")
        elif self.tag in BLOCK:
            out.append("\n")
        for k in self.kids:
            out.append(k) if isinstance(k, str) else k._text(out, with_buttons)
        if self.tag in BLOCK:
            out.append("\n")
        elif self.tag in ("span", "a", "strong", "b", "em", "i", "label", "time", "small"):
            out.append(" ")   # '<span>Hybrid</span><span>Full-time</span>' must not read 'HybridFull-time'


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root", {}, None)
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        n = Node(tag, {k: (v or "") for k, v in attrs}, self.cur)
        self.cur.kids.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        self.cur.kids.append(Node(tag, {k: (v or "") for k, v in attrs}, self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not self.root and n.tag != tag:
            n = n.parent
        if n is not self.root:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.kids.append(data)


def build(html_text):
    b = _Builder()
    b.feed(html_text)
    b.close()
    return b.root


def first(root, pred):
    return next((n for n in root.walk() if pred(n)), None)


def has_cls(n, parts):
    return any(p in n.cls for p in parts)


# ------------------------------------------------------------------ helpers ---

def job_id_from(*urls):
    for u in urls:
        for rx in JOB_ID:
            m = rx.search(u or "")
            if m:
                return m.group(1)
    return ""


def linkedin_url(job_id):
    return f"https://www.linkedin.com/jobs/view/{job_id}/" if job_id else ""


def from_slug(url):
    """'.../jobs/view/commercial-director-at-acme-ltd-4012345678' -> ('Commercial Director', 'Acme Ltd')."""
    m = SLUG.search(url or "")
    if not m:
        return "", ""
    words = lambda s: " ".join(w.upper() if w.lower() in ("vp", "svp", "evp", "ceo", "cco", "cro", "coo", "emea", "apac",
                                                          "uk", "uki", "eu", "gm", "md", "b2b", "saas", "it") else w.capitalize()
                               for w in s.split("-"))
    return words(m.group(1)), words(m.group(2))


def relative_date(text, reference):
    """'Reposted 2 weeks ago' -> a date counted back from when the page was saved (approximate)."""
    m = re.search(r"(\d+)\s+(minute|hour|day|week|month|year)s?\s+ago", text or "", re.I)
    if not m or not reference:
        return ""
    n, unit = int(m.group(1)), m.group(2).lower()
    days = {"minute": 0, "hour": 0, "day": n, "week": 7 * n, "month": 30 * n, "year": 365 * n}[unit]
    return (reference - timedelta(days=days)).strftime("%Y-%m-%d")


def title_parts(title):
    """Page title -> (title, employer, location). Handles 'Title | Employer | LinkedIn' and
    'Employer hiring Title in Location | LinkedIn'."""
    t = re.sub(r"^\(\d+\)\s*", "", unescape(title or "")).strip()
    t = re.sub(r"\s*[|–-]\s*LinkedIn\s*$", "", t)
    m = re.match(r"(?i)^(.+?) hiring (.+?) in (.+)$", t)
    if m:
        return m.group(2).strip(), m.group(1).strip(), m.group(3).strip()
    parts = [p.strip() for p in t.split("|") if p.strip()]
    return (parts[0] if parts else ""), (parts[1] if len(parts) > 1 else ""), ""


META_LINE = re.compile(r"(?i)·.*\b(ago|applicants?|clicked apply|reposted|posted)\b|"
                       r"\b(ago|applicants?|clicked apply)\b.*·")


def meta_block(root):
    """The job's header area, found from its STRUCTURE rather than style names (LinkedIn's logged-in pages
    use scrambled class names): start at the employer's company link and go up until the block also holds
    the 'Location · 5 days ago · 58 people clicked apply' line. Seen in a real page saved 14 Nov 2026."""
    a = first(root, lambda n: n.tag == "a" and "/company/" in n.attrs.get("href", "") and n.text())
    n, steps = a, 0
    while n is not None and steps < 14:
        if any(META_LINE.search(line) for line in n.text().split("\n")):
            return n
        n, steps = n.parent, steps + 1
    return None


def apply_link(root):
    """'Apply on company website' points through LinkedIn's safety redirect; the real address is in ?url=."""
    from urllib.parse import parse_qs, unquote
    for n in root.walk():
        href = n.attrs.get("href", "")
        if n.tag == "a" and "/safety/go" in href and "apply" in (n.attrs.get("aria-label", "") + n.text()).lower():
            target = parse_qs(urlsplit(unquote(href) if "%3A" in href[:200] and "?url=" not in href else href).query).get("url", [""])[0]
            if target.startswith("http"):
                return target
    return ""


def json_ld_jobs(root):
    out = []
    for n in root.walk():
        if n.tag == "script" and "ld+json" in n.attrs.get("type", ""):
            try:
                data = json.loads(n.raw())
            except ValueError:
                continue
            for d in (data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []):
                if isinstance(d, dict) and str(d.get("@type", "")).lower() == "jobposting":
                    out.append(d)
    return out


def ld_location(d):
    locs = d.get("jobLocation") or []
    locs = locs if isinstance(locs, list) else [locs]
    parts = []
    for l in locs:
        a = (l or {}).get("address") or {}
        if isinstance(a, dict):
            parts.append(", ".join(str(x) for x in (a.get("addressLocality"), a.get("addressRegion"), a.get("addressCountry"))
                                   if x and not isinstance(x, dict)))
    if not any(parts) and str(d.get("jobLocationType", "")).upper() == "TELECOMMUTE":
        parts = ["Remote"]
    return "; ".join(p for p in parts if p)


def completeness(desc, raw_with_buttons=""):
    """(is_partial, reason). A description is only 'complete' if it is long enough and does not end in an
    ellipsis / 'see more' - the sign that the page held only the collapsed start of the advert."""
    if not desc:
        return True, "no job description was found in the saved page"
    tail = (raw_with_buttons or desc)[-60:]
    if TRUNCATED.search(desc) or re.search(r"(…|\.\.\.)\s*(see more|show more|visa mer)\s*$", tail, re.I):
        return True, "the saved page holds only the start of the description (it ends with '…see more')"
    if len(desc) < FULL_ADVERT_CHARS:
        return True, f"the description is very short ({len(desc)} characters) and may be incomplete"
    return False, ""


# --------------------------------------------------------------- saved pages ---

def read_saved_file(path):
    """Saved page file -> (html text, address it was saved from, when it was saved)."""
    data = path.read_bytes()
    saved_at = datetime.fromtimestamp(path.stat().st_mtime)
    if path.suffix.lower() in (".mhtml", ".mht"):
        msg = email.message_from_bytes(data, policy=email.policy.default)
        where = str(msg.get("Snapshot-Content-Location") or "")
        try:
            saved_at = msg["Date"].datetime.replace(tzinfo=None) if msg["Date"] else saved_at
        except Exception as e:
            errlog.warn("linkedin_pages.read_saved_file", e, "The program carried on with a default.")
            pass
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                return part.get_content(), where or str(part.get("Content-Location") or ""), saved_at
        return "", where, saved_at
    m = re.search(rb'charset=["\']?([\w-]+)', data[:3000])
    try:
        text = data.decode(m.group(1).decode() if m else "utf-8", errors="replace")
    except LookupError:
        text = data.decode("utf-8", errors="replace")
    saved = re.search(r"<!--\s*saved from url=\(\d+\)(\S+)\s*-->", text[:500])
    return text, (saved.group(1) if saved else ""), saved_at


def parse_page(html_text, where="", saved_at=None, file_name=""):
    """One saved page -> {'job': fields or None, 'list': [title-only fields], 'kind', 'problems'}."""
    root = build(html_text)
    metas = {(n.attrs.get("property") or n.attrs.get("name") or "").lower(): n.attrs.get("content", "")
             for n in root.walk() if n.tag == "meta"}
    canonical = next((n.attrs.get("href", "") for n in root.walk()
                      if n.tag == "link" and "canonical" in n.attrs.get("rel", "")), "")
    page_title = (first(root, lambda n: n.tag == "title") or Node("x", {}, None)).raw()
    is_linkedin = "linkedin.com" in (where + canonical + metas.get("og:url", "") + html_text[:20000])
    top = first(root, lambda n: "top-card" in n.cls and first(n, lambda x: x.tag in ("h1", "h2")) is not None) or root
    data_id = next((n.attrs.get("data-job-id") for n in root.walk() if n.attrs.get("data-job-id", "").isdigit()), "")
    current = re.search(r"currentJobId(?:=|%3D|\":\")(\d{6,})", html_text)
    job_id = job_id_from(canonical, metas.get("og:url", ""), where) or data_id or (current.group(1) if current else "")
    page_url = canonical or metas.get("og:url", "") or where
    kind = "search page" if re.search(r"/jobs/(search|collections)", page_url + where) else "job page"
    out = {"job": None, "list": [], "kind": kind, "problems": [], "is_linkedin": is_linkedin}

    ld = json_ld_jobs(root)
    ld = ld[0] if ld else {}
    t_title, t_emp, t_loc = title_parts(page_title or metas.get("og:title", "") or re.sub(r"\.\w+$", "", file_name))

    # title
    h = first(top, lambda n: n.tag in ("h1", "h2") and has_cls(n, TITLE_CLASSES)) or first(top, lambda n: n.tag == "h1")
    title = (h.text().split("\n")[0] if h else "") or ld.get("title", "") or t_title
    if kind == "search page" and not job_id:
        title = ""
    # employer
    comp = first(top, lambda n: has_cls(n, ("company-name", "topcard__org-name", "top-card-layout__second-subline")))
    employer = ""
    if comp:
        a = first(comp, lambda n: n.tag == "a") or comp
        employer = a.text().split("\n")[0]
    if not employer:
        a = first(top, lambda n: n.tag == "a" and "/company/" in n.attrs.get("href", "") and n.text())
        employer = a.text().split("\n")[0] if a else ""
    org = ld.get("hiringOrganization") or {}
    employer = employer or (org.get("name", "") if isinstance(org, dict) else str(org)) or t_emp
    # top-card line: 'Employer · Location · 2 weeks ago · 40 applicants'
    bits = []
    for n in top.walk():
        if has_cls(n, ("primary-description", "tertiary-description", "topcard__flavor", "subtitle", "bullet",
                       "top-card-layout__second-subline", "job-details-jobs-unified-top-card__")):
            bits += [b.strip() for b in re.split(r"·|\n", n.text()) if b.strip()]
    noise = re.compile(r"(?i)\b(ago|applicant|clicked|promoted|reposted|responses|people|over \d+|easy apply|"
                       r"actively recruiting|be an early|save|apply|share|show more)\b")
    location = next((b for b in bits if b != employer and b != title and not noise.search(b) and len(b) < 80
                     and re.search(r"[A-Za-zÅÄÖåäö]{3}", b) and not re.fullmatch(r"(?i)(%s)" % "|".join(
                         EMPLOYMENT + SENIORITY + WORKPLACE), b)), "")
    location = location or ld_location(ld) or t_loc
    published = parse_date(ld.get("datePosted", "")) or relative_date(" ".join(bits) + " " + top.text()[:600], saved_at)
    # description: the longest of the known containers, the JSON-LD text and the 'About the job' section
    cands = []
    for n in root.walk():
        if n.attrs.get("id") == "job-details" or has_cls(n, DESC_CLASSES):
            cands.append((n.text(), n.text(with_buttons=True)))
    for n in ([] if cands else root.walk()):   # last resort when no known container was found
        if n.tag in ("h2", "h3", "strong", "span", "div") and re.fullmatch(r"(?i)\s*(about the job|om jobbet)\s*", n.text()):
            box, steps = n.parent, 0
            while box is not None and len(box.text()) < 300 and box.parent is not None and box.parent.tag != "body" \
                    and steps < 3:
                box, steps = box.parent, steps + 1
            if box is not None and box.tag != "body":
                t = re.sub(r"(?i)^\s*(about the job|om jobbet)\s*\n", "", box.text())
                cands.append((t, box.text(with_buttons=True)))
            break
    if ld.get("description"):
        ld_text = build(unescape(ld["description"])).text()
        cands.append((ld_text, ld_text))
    desc, desc_btn = max(cands, key=lambda c: len(c[0])) if cands else ("", "")
    desc = re.sub(r"(?i)^\s*(about the job|om jobbet)\s*\n", "", desc)
    if kind == "search page" and not job_id:
        desc, desc_btn = "", ""
    # small facts LinkedIn shows as 'insights' or 'criteria'
    facts = " | ".join(n.text() for n in root.walk()
                       if has_cls(n, ("insight", "job-criteria", "preferences", "fit-level", "workplace-type")))[:3000]
    seniority = next((s for s in SENIORITY if re.search(r"(?<![\w-])" + re.escape(s) + r"(?![\w-])", facts)), "")
    crit = re.search(r"(?i)seniority level\s*\n\s*([^\n]+)", facts.replace(" | ", "\n"))
    seniority = crit.group(1).strip() if crit else seniority
    employment = ld.get("employmentType", "") if isinstance(ld.get("employmentType"), str) else ""
    employment = employment.replace("_", "-").title() if employment else next(
        (s for s in EMPLOYMENT if re.search(r"(?<![\w-])" + re.escape(s) + r"(?![\w-])", facts)), "")
    workplace = next((s for s in WORKPLACE if re.search(r"(?<![\w-])" + re.escape(s) + r"(?![\w-])", facts)), "")
    if workplace == "Remote" and location and "remote" not in location.lower():
        location += " (Remote)"

    # the structural reading of the header (works with scrambled class names): it fills what is still missing
    mb = meta_block(root) if is_linkedin else None
    if mb is not None:
        lines = mb.text().split("\n")
        meta = next((l for l in lines if META_LINE.search(l)), "")
        segs = [s.strip() for s in meta.split("·") if s.strip()]
        if segs and not noise.search(segs[0]) and segs[0] not in (title, employer):
            location = location or segs[0]
        published = published if ld.get("datePosted") else (relative_date(meta, saved_at) or published)
        chips, up = {l.strip() for l in lines}, mb.parent
        for _ in range(3):   # 'On-site' / 'Full-time' sit just beside the header block, before the advert
            if up is None or re.search(r"(?im)^\s*(about the job|om jobbet)\s*$", up.text()):
                break
            chips |= {l.strip() for l in up.text().split("\n")}
            up = up.parent
        employment = employment or next((s for s in EMPLOYMENT if s in chips), "")
        workplace = workplace or next((s for s in WORKPLACE if s in chips), "")
        if workplace == "Remote" and location and "remote" not in location.lower():
            location += " (Remote)"

    url = linkedin_url(job_id) if job_id and is_linkedin else page_url
    # a job is only recognised with real evidence of one: advert text, structured job data, or a LinkedIn
    # job page with its heading or link - a page title alone ('My bank') is not enough
    if desc or ld or (is_linkedin and title and (h is not None or job_id)):
        partial, why = completeness(desc, desc_btn)
        out["job"] = {"job_id": job_id if is_linkedin else "", "url": url, "apply_url": apply_link(root) if is_linkedin else "",
                      "title": title, "employer": employer,
                      "location": location, "published": published, "description": desc,
                      "employment_type": employment, "seniority": seniority, "workplace": workplace,
                      "partial": partial, "partial_reason": why}
    elif kind == "job page":
        out["problems"].append("no job advert was found in this page (is it a saved job page?)")
    if is_linkedin and not job_id and out["job"]:
        out["problems"].append("the LinkedIn link of the job was not found in the saved page")

    if kind == "search page":   # the result list on a saved search page: title-only entries
        seen = {job_id}
        # only the result list itself - not 'similar jobs' or adverts elsewhere on the page
        results = first(root, lambda n: has_cls(n, ("scaffold-layout__list", "jobs-search-results-list",
                                                    "jobs-search__results-list", "jobs-search-results__list"))) or root
        for card in results.walk():
            if not has_cls(card, CARD_CLASSES):
                continue
            a = first(card, lambda n: n.tag == "a" and job_id_from("linkedin.com" + n.attrs.get("href", "")))
            if not a:
                continue
            cid = job_id_from("linkedin.com" + a.attrs["href"])
            if cid in seen:
                continue
            seen.add(cid)
            sub = first(card, lambda n: has_cls(n, ("subtitle", "company-name", "primary-description")))
            loc = first(card, lambda n: has_cls(n, ("metadata", "location", "caption")))
            out["list"].append({"job_id": cid, "url": linkedin_url(cid), "title": a.text().split("\n")[0],
                                "employer": sub.text().split("\n")[0] if sub else "",
                                "location": loc.text().split("\n")[0] if loc else "", "published": "",
                                "description": "", "employment_type": "", "seniority": "", "workplace": "",
                                "partial": True, "partial_reason": "listed on a saved search page - title only"})
        if not out["job"] and not out["list"]:
            out["problems"].append("no jobs could be read from this saved search page")
    return out


# ---------------------------------------------------------------- text files ---

HEADER = re.compile(r"^\s*(url|link|title|job title|employer|company|location|published)\s*:\s*(.*)$", re.I)
ANY_URL = re.compile(r"https?://\S+")


def parse_text(text, saved_at=None):
    """A pasted link, several links, or a pasted advert (optionally headed 'Title: … / Employer: … / URL: …',
    then a line '---'). Returns a list of field dicts."""
    text = (text or "").replace("\r\n", "\n").strip()
    if not text:
        return []
    lines = text.split("\n")
    head, body = {}, lines
    if "---" in [l.strip() for l in lines]:
        i = [l.strip() for l in lines].index("---")
        for l in lines[:i]:
            m = HEADER.match(l)
            if m:
                head[m.group(1).lower()] = m.group(2).strip()
        body = lines[i + 1:]
    else:
        while body and (HEADER.match(body[0]) or not body[0].strip()):
            m = HEADER.match(body[0])
            if m:
                head[m.group(1).lower()] = m.group(2).strip()
            body = body[1:]
    body_text = "\n".join(body).strip()
    urls = [u.rstrip(").,;>]'\"") for u in ANY_URL.findall(body_text)]
    only_links = urls and not ANY_URL.sub("", body_text).strip()
    if only_links and not head:
        out = []
        for u in dict.fromkeys(urls):
            jid = job_id_from(u)
            t, e = from_slug(u)
            out.append({"job_id": jid, "url": linkedin_url(jid) or u, "title": t, "employer": e, "location": "",
                        "published": "", "description": "", "employment_type": "", "seniority": "", "workplace": "",
                        "partial": True, "partial_reason": "only the link was imported", "from_slug": bool(t)})
        return out
    url = head.get("url") or head.get("link") or (urls[0] if urls else "")
    about = re.search(r"(?im)^\s*(about the job|om jobbet)\s*$", body_text)
    desc = body_text[about.end():].strip() if about else body_text
    if urls and len(desc) < 40:
        desc = ""
    jid = job_id_from(url)
    t, e = from_slug(url)
    partial, why = completeness(desc)
    return [{"job_id": jid, "url": linkedin_url(jid) or url, "title": head.get("title") or head.get("job title") or t,
             "employer": head.get("employer") or head.get("company") or e, "location": head.get("location", ""),
             "published": parse_date(head.get("published", "")) or (saved_at.strftime("%Y-%m-%d") if saved_at and desc else ""),
             "description": desc, "employment_type": "", "seniority": "", "workplace": "",
             "partial": partial, "partial_reason": "only the link was imported" if not desc else why}]


def site_name(url):
    host = urlsplit(url or "").netloc.lower().removeprefix("www.")
    return host or "unknown site"
