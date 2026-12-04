"""Shared building blocks: HTTP, a small local state store, text clean-up, the common vacancy format,
geography and de-duplication. Nothing in here decides whether a vacancy is relevant - that is
jf/matching.py only."""
import difflib
import email.utils
import hashlib
import html
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

from jf.core.errors import NoNetwork, NotConfigured, RateLimited, refuse_if_offline  # noqa: F401
from jf.core.text import key_text, unaccent  # noqa: F401

BASE = Path(__file__).resolve().parent.parent.parent

# R.2 M2: http now lives in jf.core.http. jf.core still answers to its old names, loaded on first use, so importing jf.core never
# imports requests (the scheduled start-up log needs that) and mock.patch.object(core, 'http_json', ...) still works. (M3: the
# state and Geo names moved to jf.profile and every caller was changed; core must not know a higher layer.)
_LAZY = {'http_json': 'jf.core.http', 'http_text': 'jf.core.http', 'short_err': 'jf.core.http', '_retry_after': 'jf.core.http',
         'TIMEOUT': 'jf.core.http', 'UA': 'jf.core.http', 'UAJ': 'jf.core.http'}


def __getattr__(name):
    if name == 'requests':
        import requests
        return requests
    if name in _LAZY:
        import importlib
        return getattr(importlib.import_module(_LAZY[name]), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")






FULL_ADVERT_CHARS = 700  # shorter than this is an extract, not an advert that can be judged

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # deliberate: a console that cannot be reconfigured keeps its encoding
        pass


def say(msg):
    """Print one message. In a search log (JF_LOG_TIMES set by the dashboard and the scheduled search) each line
    starts with the time, so a slow or stuck step can be seen afterwards; a command window stays as it was."""
    import os
    if os.environ.get("JF_LOG_TIMES"):
        stamp = datetime.now().strftime("%H:%M:%S ")
        msg = "\n".join(stamp + line if line.strip() else line for line in str(msg).split("\n"))
    print(msg, flush=True)




class Result:
    """What every connector returns: vacancies in the common format plus an honest account of the run."""
    def __init__(self, jobs=None, read=0, note="", problems=None, *, unfinished=False):
        self.jobs, self.read, self.note, self.problems = jobs or [], read, note, problems or []
        self.unfinished = unfinished


def load_json(path, default, *, read_only=False):
    """Read JSON. A read-only settings read can use a good copy without repairing or migrating the file."""
    from jf.core import safefile      # Windows refuses a read while another request replaces the file: it is tried again (the walk's 500 on /api/looking/save, 30 Nov 2026)
    path = Path(path)
    try:
        data = json.loads(safefile._read_retry(path))
    except FileNotFoundError:
        return default
    except ValueError:
        if path.name != "config.json":
            raise
        if read_only:
            _, saved = safefile._newest_good_config(path)
            return saved if saved is not None else default
        if not safefile.heal_config(path):     # E9-04: put back the newest good dated settings copy
            raise
        try:
            data = json.loads(safefile._read_retry(path))
        except FileNotFoundError:
            return default
    if path.name == "config.json" and not read_only:
        from jf.profile import cv_summary
        return cv_summary.migrate(path, data)
    return data






def text_lines(raw):
    """HTML or text -> plain text that keeps paragraph / list breaks as new lines."""
    t = html.unescape(raw or "")
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t)
    t = re.sub(r"(?i)<br\s*/?>|</(p|div|li|ul|ol|h\d|tr|section)>|<li[^>]*>", "\n", t)
    t = html.unescape(re.sub(r"(?s)<[^>]+>", " ", t))
    return "\n".join(re.sub(r"[ \t\xa0]+", " ", x).strip() for x in t.splitlines() if x.strip())


def advert_lines(raw):
    """The advert as written, one line per paragraph, with a list item as a line that starts with "- " (R42-5: the requirements reader and the eye both need the bullet)."""
    return text_lines(re.sub(r"(?i)<li(?: [^>]*)?>", "<li>- ", raw or ""))


ADVERT_KEEP = 15000      # characters of an advert kept for reading on the card


def strip_html(raw):
    return re.sub(r"\s+", " ", text_lines(raw)).strip()


RESP_HEAD = re.compile(r"(?i)^(key )?(responsibilit|what you.?(ll| will) (do|be doing)|the role|your role|about the role|"
                       r"your mission|what you.?ll own|duties|arbetsuppgifter|om rollen|om tjänsten|ditt uppdrag|"
                       r"dina ansvarsområden|ansvarsområden|i rollen)")
REQ_HEAD = re.compile(r"(?i)^(requirement|qualification|what you.?(ll)? (bring|need)|who you are|about you|your profile|"
                      r"skills|experience|what we.?re looking for|we are looking for|must.have|kvalifikationer|vi söker|"
                      r"din profil|om dig|vem är du|krav|erfarenhet)")
OTHER_HEAD = re.compile(r"(?i)^(benefits|we offer|what we offer|why join|about us|about the company|perks|compensation|our offer|"
                        r"vi erbjuder|om oss|om företaget|ansökan|how to apply|equal opportunit)")


def split_sections(raw):
    """Best-effort split of an advert into (responsibilities, requirements). Empty when headings are absent."""
    out = {"resp": [], "req": []}
    current = None
    for line in text_lines(raw).splitlines():
        head = line[:60]
        if len(line) < 70 and RESP_HEAD.search(head):
            current = "resp"
        elif len(line) < 70 and REQ_HEAD.search(head):
            current = "req"
        elif len(line) < 70 and OTHER_HEAD.search(head):
            current = None
        elif current:
            out[current].append(line)
    return " ".join(out["resp"])[:4000], " ".join(out["req"])[:4000]


_LEAD_BULLET = re.compile(r"^\s*(?:[-*•·–—]|\d{1,2}[.)])\s+")


def section_lines(raw, most=12, longest=220):
    """The advert's responsibilities and requirements as short lines (R42-5): {"resp": [...], "req": [...]}, one line per bullet or paragraph, the bullet mark taken off,
    each at most `longest` characters, at most `most` lines. Same section rules as split_sections; [] where the advert has no such heading."""
    out = {"resp": [], "req": []}
    current = None
    for line in text_lines(raw).splitlines():
        head = line[:60]
        if len(line) < 70 and RESP_HEAD.search(head):
            current = "resp"
        elif len(line) < 70 and REQ_HEAD.search(head):
            current = "req"
        elif len(line) < 70 and OTHER_HEAD.search(head):
            current = None
        elif current and len(out[current]) < most:
            t = _LEAD_BULLET.sub("", line).strip()
            if t:
                out[current].append(t if len(t) <= longest else t[:longest].rstrip() + "…")
    return out


def parse_date(value):
    """Return YYYY-MM-DD or '' from the date formats the sources use."""
    if value in (None, ""):
        return ""
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value / (1000 if value > 1e11 else 1), timezone.utc).strftime("%Y-%m-%d")
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).strftime("%Y-%m-%d")
    except Exception:  # deliberate: each date format is tried in turn; a miss is expected
        pass
    m = re.match(r"\d{4}-\d{2}-\d{2}", str(value))
    if m:
        return m.group(0)
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})$", str(value).strip())
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    for fmt in ("%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(str(value).strip(), fmt).strftime("%Y-%m-%d")
        except Exception:  # deliberate: each date format is tried in turn; a miss is expected
            pass
    try:
        return email.utils.parsedate_to_datetime(str(value)).strftime("%Y-%m-%d")
    except Exception:  # deliberate: each date format is tried in turn; a miss is expected
        return ""


# ------------------------------------------------------------------ geography ---
# ------------------------------------------------------------ common format ---

def _web_only(url):
    """Audit 11 L3: only an http or https address is kept as a job link (a javascript: or file: address becomes empty)."""
    url = url or ""
    return url if not url.strip() or url.strip().lower().startswith(("http://", "https://")) else ""


def vacancy(title, employer, location, source, url, apply_url="", published="", raw="", employment_type="",
            requirements="", found_by="", detail=None, market="", source_id="", remote=None):
    """The one common internal format. `detail` is an optional function that fetches the full advert later.
    `source_id` is the vacancy's own id at the source, when the source gives one. `remote` is what the SOURCE says about remote work
    (True, False or None for not said); it sits beside the location text, which is never altered (walk W50)."""
    resp, req = split_sections(raw)
    return {
        "title": (title or "").strip(), "employer": (employer or "").strip(), "location": (location or "").strip(),
        "country": "", "market": market, "area": "", "description": strip_html(raw), "responsibilities": resp,
        # the advert as written, with its paragraphs and lists, to read on the card (16 Nov 2026: the owner had to open
        # LinkedIn for every job because only 900 squashed characters were shown)
        "advert": advert_lines(raw)[:ADVERT_KEEP],
        "requirements": strip_html(requirements) or req, "seniority": "", "employment_type": employment_type or "",
        "source": source, "source_id": str(source_id or ""), "url": _web_only(url), "apply_url": _web_only(apply_url),
        "published": parse_date(published), "last_checked": datetime.now().strftime("%Y-%m-%d"), "intl": "",
        "found_by": {found_by} if found_by else set(), "_detail": detail, "remote": remote if isinstance(remote, bool) else None,
    }


def _short_err(e):
    from jf.core.http import short_err
    return short_err(e)


def add_detail(v, geo):
    """Run a vacancy's detail fetcher (if any) and fold the result into the common format."""
    fn = v.pop("_detail", None)
    if not fn:
        return
    try:
        d = fn() or {}
    except Exception as e:
        v["detail_error"] = _short_err(e)
        v["_detail_error_full"] = f"{type(e).__name__}: {str(e)[:300]}"     # second batch item 3 (last_run.json)
        from jf.core import errlog
        errlog.warn(f"reading a full advert ({v.get('source', '')})", e, f"{v.get('title', '')} - {v.get('url', '')}")
        return
    raw = d.get("raw") or ""
    if len(strip_html(raw)) > len(v["description"]):
        v["description"] = strip_html(raw)
        v["advert"] = advert_lines(raw)[:ADVERT_KEEP]
        v["responsibilities"], req = split_sections(raw)
        v["requirements"] = v["requirements"] or req
    original = d.get("original_listing") or d.get("closed")
    if original:
        v["_original_listing"] = True
    if "published" in d and (original or not v.get("published")):
        v["published"] = parse_date(d["published"])
    if apply_url := _web_only(d.get("apply_url")):
        if original or not v.get("apply_url"):
            v["apply_url"] = apply_url
    for field in ("employment_type", "requisition_id", "application_deadline", "_smartrecruiters_job_id"):
        if d.get(field) and (original or not v.get(field)):
            v[field] = d[field]
    if city := d.get("_smartrecruiters_city"):
        v["_smartrecruiters_city"] = city
    if d.get("closed"):
        v["closed"] = True
    if d.get("title") and len(d["title"]) > 3:
        v["title"] = d["title"]             # the job page's own title beats the text of a link on a list page
    if d.get("employer") and (original or v["employer"].startswith("Confidential client")):
        v["employer"] = d["employer"]       # use the employer named by its own posting or revealed by a recruiter
    if isinstance(d.get("remote"), bool):
        v["remote"] = d["remote"]
    if d.get("location"):
        v["location"] = d["location"]
    if geo is not None and (d.get("location") or v.get("_remote_excluded") or geo.excludes_remote(v, v.get("market", ""))):
        geo.place(v)


# ------------------------------------------------- identity and de-duplication ---

TRACKING = re.compile(r"(?i)^(utm_\w+|trackid|trackingid|refid|trk|trkemail|source|src|ref|gh_src|lever-source|promotion|"
                      r"mode|origin|lipi|midtoken|midsig|eid|otptoken|savedsearchid|alertaction)$")


_SMARTRECRUITERS_PATH = re.compile(r"/([a-z0-9][a-z0-9_-]*)/([0-9]{8,})(?:-[^/]+)?/?", re.I)


def _smartrecruiters_posting(parts):
    """The company and numeric posting are the identity; its display slug and campaign query may vary."""
    host = parts.netloc.lower().removeprefix("www.")
    if host == "jobs.smartrecruiters.com" and (match := _SMARTRECRUITERS_PATH.fullmatch(parts.path)):
        company, posting = match.groups()
        return f"{host}/{company.casefold()}/{posting}"
    return ""


def smartrecruiters_posting(v):
    """A public posting reference from either the original address or a board's direct application link."""
    for name in ("url", "apply_url"):
        url = v.get(name) or ""
        if "smartrecruiters.com/" not in url.lower():
            continue
        try:
            if posting := _smartrecruiters_posting(urlsplit(url.strip())):
                return posting
        except ValueError:
            continue
    return ""


_SMARTRECRUITERS_JOB_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)


def smartrecruiters_job(v):
    """The tenant's employer job UUID from an existing provider detail response, independent of public posting aliases."""
    posting, job_id = smartrecruiters_posting(v), v.get("_smartrecruiters_job_id") or ""
    if posting and isinstance(job_id, str) and _SMARTRECRUITERS_JOB_ID.fullmatch(job_id):
        return posting.rsplit("/", 1)[0], job_id.casefold()
    return None


def smartrecruiters_job_match(v):
    """Some employers reuse job UUIDs across teams and cities. Different public aliases need matching detail."""
    if job := smartrecruiters_job(v):
        title = title_key(v.get("title"))
        city = key_text(str(v.get("_smartrecruiters_city") or "").casefold())
        text = " ".join((v.get("description") or "").casefold().split())
        if title and city and len(text) >= 400 and not v.get("partial"):
            return job, city, title, hashlib.sha256(text.encode("utf-8")).digest()
    return None


def canonical_url(url):
    """The vacancy's address without tracking parameters, fragment, 'www.' or a trailing slash."""
    if not url:
        return ""
    p = urlsplit(url.strip())
    if posting := _smartrecruiters_posting(p):
        return posting
    host = p.netloc.lower().removeprefix("www.")
    query = urlencode([(k, v) for k, v in parse_qsl(p.query) if not TRACKING.match(k)])
    path = re.sub(r"/comm/jobs/view/", "/jobs/view/", p.path).rstrip("/")
    return f"{host}{path}" + (f"?{query}" if query else "")


def employer_key(name):
    c = re.sub(r"\b(ab|aktiebolag|ltd|limited|plc|inc|llc|group|gmbh|sverige|sweden|uk|publ|international|"
               r"holdings?|technologies|technology)\b", "", (name or "").lower())
    return key_text(c)


def title_key(title):
    t = re.sub(r"\((m/f/d|f/m/d|m/w/d|all genders|remote|hybrid)\)", "", (title or "").lower())
    return key_text(t)


def place_key(v):
    """Where the job is, coarse enough that 'London, UK' and 'London, England, United Kingdom' agree and
    fine enough that London, Reading and Stockholm stay apart."""
    if v.get("market") and v.get("area") == v["market"]:         # the city itself; its commuter towns keep their own key
        return v["market"].lower()
    first = re.split(r"[;,/|]", v.get("location") or "")[0]
    first = re.sub(r"(?i)\b(remote|hybrid|on-?site)\b|[-–]", " ", first)
    return key_text(first.lower()) or (v.get("area") or "").lower()


def _place_countries(v):
    """Country evidence attached before dedupe, or the country of a pre-labelled record."""
    return tuple(v.get("_location_countries") or ()) or (str(v.get("country") or "").strip().casefold(),)


def loose_title_key(v):
    """M17-11: the title with the place and the working-pattern endings taken off ('Senior Engineer - Town (Hybrid)' is 'Senior Engineer'), used only to find
    the same job listed twice. It never makes a job's key: a saved mark keeps the key it has."""
    t = (v.get("title") or "")
    place = key_text(re.split(r"[;,/|]", (v.get("location") or ""))[0].lower())
    pat = r"(?i)hybrid|remote|on-?site|home[- ]?based|flexible|office"
    t = re.sub(r"\s*[\(\[][^)\]]*[\)\]]", lambda m: "" if re.search(pat, m.group(0)) or (place and place in key_text(m.group(0).lower())) else m.group(0), t)
    parts = re.split(r"\s+[-–—|]\s+|,\s+", t)
    while len(parts) > 1:
        tail = key_text(parts[-1].lower())
        if re.search(pat, parts[-1]) or (place and tail and (tail in place or place in tail)) or not tail:
            parts.pop()
        else:
            break
    return key_text(" ".join(parts).lower())


def legacy_key(v):
    """The key used by earlier versions (title + employer). Only used to recognise old history entries."""
    return hashlib.sha1(f"{title_key(v['title'])}|{employer_key(v['employer'])}".encode("utf-8")).hexdigest()[:16]


def fallback_key(v):
    return hashlib.sha1(f"{title_key(v['title'])}|{employer_key(v['employer'])}|{place_key(v)}".encode("utf-8")).hexdigest()[:16]


def source_family(v):
    return v["source"].split(" (")[0].split(" + ")[0]


def _merge_search_ids(keep, other):
    """ON-05: an advert found by two named searches keeps both ids, in order (only adverts of a run with several searches carry them)."""
    a, b = list(keep.get("_search_ids") or []), list(other.get("_search_ids") or [])
    if b:
        keep["_search_ids"] = a + [i for i in b if i not in a]


def _adopt_advert_link(keep, other):
    """Keep the advertised address and its provider metadata together when the primary listing changes."""
    keep.update(url=other["url"], source=other["source"], source_id=other.get("source_id", ""))


def _original_listing(v):
    return bool(v.get("employer_page") or v.get("_original_listing"))


def _direct_ref(v):
    """The host and identifiable requisition of a direct link, never a generic careers or quick-apply page."""
    if posting := smartrecruiters_posting(v):
        return tuple(posting.rsplit("/", 1))
    url = v.get("apply_url") or (v.get("url") if _original_listing(v) else "")
    if not url:
        return None
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").casefold().removeprefix("www.")
        listed_host = (urlsplit(v.get("url") or "").hostname or "").casefold().removeprefix("www.")
    except ValueError:
        return None
    if not host or (host == listed_host and not _original_listing(v)):
        return None   # a board's quick-apply id need not be the employer's requisition
    query_id = next((value for name, value in parse_qsl(parts.query)
                     if name.casefold() in {"jobid", "job_id", "requisitionid", "requisition_id", "gh_jid"}), "")
    tail = parts.path.rstrip("/").rsplit("/", 1)[-1].casefold()
    path_id = re.fullmatch(r"[a-z]{0,8}[-_]?\d[a-z0-9-]*|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", tail)
    return (host, (query_id or tail).casefold()) if query_id or path_id else None


def distinct_requisitions(a, b):
    """An explicit mismatch on the employer's requisition or the same application host defeats fuzzy text matching."""
    x, y = smartrecruiters_job(a), smartrecruiters_job(b)
    if x and y:
        left, right = place_key(a), place_key(b)
        if x != y or (left and right and left != right):
            return True
        if smartrecruiters_posting(a) != smartrecruiters_posting(b):
            signature = smartrecruiters_job_match(a)
            return not signature or signature != smartrecruiters_job_match(b)
        return False
    x, y = smartrecruiters_posting(a), smartrecruiters_posting(b)
    if x and y and x != y:
        return True
    x, y = a.get("requisition_id"), b.get("requisition_id")
    employer = employer_key(a.get("employer"))
    if x and y and employer and employer == employer_key(b.get("employer")):
        return str(x).strip().casefold() != str(y).strip().casefold()
    x, y = _direct_ref(a), _direct_ref(b)
    return bool(x and y and x[0] == y[0] and x[1] != y[1])


def cross_listing_match(a, b):
    """Support title-only mirrors, but require corroboration if both listings describe a job in detail."""
    if distinct_requisitions(a, b):
        return False
    direct = _direct_ref(a)
    if direct and direct == _direct_ref(b):
        return True
    x, y = a.get("description") or "", b.get("description") or ""
    return min(len(x), len(y)) < 200 or x == y or same_advert_text(x, y)


def _merge_posting(keep, other, prefer_other=False):
    """Keep provenance for dates and links independently of which copy had the richest description."""
    own, incoming = _original_listing(keep), _original_listing(other)
    incoming_direct = not (own or incoming) and not _direct_ref(keep) and _direct_ref(other)
    if last_published := max(keep.get("last_published") or "", other.get("last_published") or ""):
        keep["last_published"] = last_published
    listed = [job["source_listed"] for job in (keep, other) if job.get("source_listed")]
    if listed:
        keep["source_listed"] = min(listed)
    if own == incoming:
        known = [v["published"] for v in (keep, other) if v.get("published")]
        keep["published"] = min(known, default="")
        keep_deadline = keep.get("application_deadline") or ""
        other_deadline = other.get("application_deadline") or ""
        if keep_deadline or other_deadline:
            keep["application_deadline"] = max(keep_deadline, other_deadline)
    elif incoming:
        keep["published"] = other.get("published", "")
        if original_deadline := other.get("application_deadline"):
            keep["application_deadline"] = original_deadline
        else:
            keep.pop("application_deadline", None)

    if other.get("url") and (not keep.get("url") or incoming and not own or own == incoming and prefer_other):
        _adopt_advert_link(keep, other)
    if incoming and not own:
        keep["apply_url"] = other.get("apply_url") or other.get("url") or ""
    elif own:
        keep["apply_url"] = keep.get("apply_url") or keep.get("url") or ""
        if incoming and (prefer_other or not keep["apply_url"]):
            keep["apply_url"] = other.get("apply_url") or other.get("url") or keep["apply_url"]
    elif incoming_direct or not keep.get("apply_url"):
        keep["apply_url"] = other.get("apply_url", "")

    if own or incoming:
        keep["_original_listing"] = True
    if other.get("employer_page"):
        keep["employer_page"] = True
    if other.get("closed"):
        keep["closed"] = True
    if other.get("_board_closed"):
        keep["_board_closed"] = True
    for field in ("requisition_id", "_smartrecruiters_job_id", "_smartrecruiters_city"):
        if not keep.get(field) and other.get(field):
            keep[field] = other[field]


def keep_original_posting(job, earlier):
    """Reuse an earlier employer link and date without treating the earlier listing as live now."""
    if not _original_listing(earlier):
        return
    _merge_posting(job, {**earlier, "_original_listing": True, "employer_page": False})
    refs = job.setdefault("sources", [])
    refs.extend(ref for ref in earlier.get("sources") or [] if ref not in refs)
    names = [name for name in job["source"].split(" + ")] + [ref["source"] for ref in refs]
    job["source"] = " + ".join(dict.fromkeys(names))
    linked = next((ref["url"] for ref in refs if source_family(ref) == "LinkedIn search results"), "")
    if linked and linked != job["url"]:
        job["linkedin_url"] = linked


def merge_late(jobs):
    """A second duplicate pass once every place is known (after full adverts were fetched). Found by the audit of
    16 Nov 2026: a Workday job whose place was only known after its advert was read ('Head of IT Smelters', Boliden),
    and LinkedIn listing the same job under two ids with only a title ('Head of Sales', Siemens, 'United Kingdom' and
    'England'). A title-only copy can match on employer and place. If both contain a full text, require agreeing
    content or direct reference. Conflicting employer requisitions stay separate."""
    out, by, by_job = [], {}, {}
    fam = lambda x: {r["source"].split(" (")[0].split(" + ")[0] for r in x["sources"]}

    def bucket(v):
        return title_key(v["title"]), v.get("market") or "", _place_countries(v)

    def same_employer(a, b):
        """'Boliden' and 'Boliden Mineral AB', 'Zachary Daniels' and 'Zachary Daniels Recruitment': one name is the
        start of the other (second audit of 16 Nov 2026: any difference in the name used to stop the merge)."""
        a, b = employer_key(a["employer"]), employer_key(b["employer"])
        return bool(a and b) and (a == b or (min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a))))

    def same_text(a, b):
        """One advert posted under two names (Trifork / Trifork UK / Erlang Solutions, Connexity / Skimlinks) or twice
        by one employer with a word changed: the texts are all but identical. Title and market already agree."""
        x, y = (key_text(sep=" ", s=d["description"].lower())[:4000] for d in (a, b))
        if min(len(x), len(y)) < 500:
            return False
        if x == y:
            return True
        s = difflib.SequenceMatcher(None, x, y, autojunk=False)
        return s.real_quick_ratio() >= 0.93 and s.quick_ratio() >= 0.93 and s.ratio() >= 0.93

    for v in jobs:
        k = bucket(v)
        if not (k[0] and employer_key(v["employer"]) and k[1]) or v.get("details_needed"):
            out.append(v)
            continue
        job = smartrecruiters_job_match(v)
        identity = (job, place_key(v), k[2]) if job else None
        g = by_job.get(identity)
        if g is None:
            g = next((c for c in by.get(k, []) if not distinct_requisitions(c, v) and (
                same_text(c, v) or (same_employer(c, v) and (not (fam(c) & fam(v))
                or len(c["description"]) < 200 or len(v["description"]) < 200) and cross_listing_match(c, v)))), None)
        if g is None:
            by.setdefault(k, []).append(v)
            if identity:
                by_job[identity] = v
            out.append(v)
            continue
        keep, other = (g, v) if len(g["description"]) >= len(v["description"]) else (v, g)
        for r in other["sources"]:
            if not any(r["source"] == x["source"] and r["url"] == x["url"] for x in keep["sources"]):
                keep["sources"].append(r)
        keep["found_by"] |= other["found_by"]
        _merge_search_ids(keep, other)
        _merge_posting(keep, other)
        for f in ("employment_type", "alert_keyword", "linkedin_url"):
            keep[f] = keep.get(f) or other.get(f, "")
        names = [n.strip() for n in keep["source"].split(" + ")]
        keep["source"] = " + ".join(dict.fromkeys(names + [r["source"] for r in keep["sources"]]))
        if identity:
            by_job[identity] = keep
        if keep is v:                        # the newcomer is richer: it takes the earlier one's place
            out[out.index(g)] = v
            old_bucket = bucket(g)
            if old_bucket == k:
                by[k][by[k].index(g)] = v
            else:
                by[old_bucket].remove(g)
                by.setdefault(k, []).append(v)
            if old_job := smartrecruiters_job_match(g):
                by_job[(old_job, place_key(g), old_bucket[2])] = v
    return out


AGENCY = re.compile(r"(?i)\b(recruit\w*|rekryter\w*|search|talent|staffing|bemanning\w*|resourcing|executive|partners|"
                    r"associates|consulting group|headhunt\w*|personnel|careers?)\b|^confidential client")


def flag_possible_duplicates(jobs):
    """The same title in the same city from two differently named employers, at least one of which looks like a
    recruitment firm ('Head of Enterprise Sales, EMEA': Vanta and Talentful). The adverts are worded differently, so
    they are NOT merged - it may be two jobs. Each card is told about the other so you can compare them yourself."""
    by = {}
    for v in jobs:
        k = (title_key(v["title"]), v.get("market") or "", _place_countries(v))
        if k[0] and k[1] and len(k[0]) >= 12:           # short generic titles ('Sales Director') prove nothing
            by.setdefault(k, []).append(v)
    n = 0
    for group in by.values():
        if len(group) < 2 or len(group) > 4:
            continue
        agency = lambda v: bool(AGENCY.search(v["employer"] or "")) or v["source"].startswith("Recruiter:")
        for v in group:
            others = [o for o in group if o is not v and employer_key(o["employer"]) != employer_key(v["employer"])
                      and (agency(v) or agency(o))]
            if others:
                v["maybe_same"] = "; ".join(dict.fromkeys(o["employer"] or "employer not stated" for o in others))[:160]
                n += 1
    return n


def same_advert_text(a, b, at=0.9):
    """Are two advert texts the same advert, one of them lightly edited (a repost)? The words of the shorter one are found in the longer in order for at least
    `at` of them (difflib on words), so a changed date or an added line passes; the first fifteen words must agree, so two different openings of one employer that share a long boilerplate do not."""
    x, y = str(a or "").lower().split(), str(b or "").lower().split()
    if not x or not y:
        return False
    if abs(len(x) - len(y)) > 0.2 * max(len(x), len(y)):
        return False
    if x[:15] != y[:15]:                 # a repost opens with the same words; two openings of one employer differ in how they start (the role itself)
        return False
    return difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() >= at


def dedupe(jobs):
    """One entry per vacancy. Two records are the same vacancy when, in this order:
      1. they carry the same id from the same source;
      2. they have the same canonical vacancy URL;
      3. employer, title and place agree and their cross-source listing evidence agrees.
    Records from the SAME source with different ids stay separate even if employer, title and place agree
    (two openings with the same title) - unless their advert text is the same (word for word, or edited by a line or two: one
    advert posted again). A different place always means a different vacancy.
    Every source that listed the vacancy is kept in v['sources']; the fullest advert text wins."""
    by_id, by_url, by_fb, groups, by_loose = {}, {}, {}, [], {}
    used_fallbacks = set()
    for v in jobs:
        sid = f"{source_family(v)}|{v['source_id']}" if v.get("source_id") else ""
        curl = canonical_url(v["url"])
        fb = fallback_key(v)
        country = _place_countries(v)
        match_key = (fb, country)
        posting = smartrecruiters_posting(v)
        urls = [curl] if curl and curl != posting else []
        if posting:
            urls.append((posting, country))
        ref = {"source": v["source"], "url": v["url"], "id": v.get("source_id", "")}
        g = by_id.get(sid) if sid else None
        if g is not None and posting and distinct_requisitions(g, v):
            g = None
        if g is None:
            g = next((c for url in urls for c in by_url.get(url, []) if not distinct_requisitions(c, v)), None)
        if g is None:
            fam = source_family(v)
            g = next((c for c in by_fb.get(match_key, []) if fam not in c["_families"] and cross_listing_match(c, v)), None)
        if g is None and len(v["description"]) >= 200:
            # the same advert text posted twice by the same source is one vacancy, not two openings; a repost with a new id and a line or two added or
            # changed ("Posted again") is the same advert (W31, scoring S10)
            g = next((c for c in by_fb.get(match_key, [])
                      if c["description"] == v["description"] and not distinct_requisitions(c, v)), None)
            if g is None:
                g = next((c for c in by_fb.get(match_key, []) if len(c["description"]) >= 200
                          and not distinct_requisitions(c, v) and same_advert_text(c["description"], v["description"])), None)
        loose = (loose_title_key(v), place_key(v), country)
        if g is None and loose[0] and len(v["description"]) >= 200:
            # M17-11: the same title once written with the place or '(Hybrid)' after it, or the same advert under a recruiter's name: the same job in the same place with almost the same text
            g = next((c for c in by_loose.get(loose, []) if len(c["description"]) >= 200
                          and not distinct_requisitions(c, v) and same_advert_text(c["description"], v["description"])), None)
            if g is not None and employer_key(g["employer"]) != employer_key(v["employer"]):
                g["also_listed_by"] = sorted(set(g.get("also_listed_by") or ()) | {v["employer"]})
        if g is None:
            v["sources"], v["_families"], v["_ids"], v["_urls"] = [ref], {source_family(v)}, set(), set()
            v["legacy_key"] = legacy_key(v)
            identity = sid or curl or "|".join(country)
            v["key"] = fb if fb not in used_fallbacks else hashlib.sha1(f"{fb}|{identity}".encode("utf-8")).hexdigest()[:16]
            used_fallbacks.add(fb)
            by_fb.setdefault(match_key, []).append(v)
            by_loose.setdefault(loose, []).append(v)
            groups.append(v)
            g = v
        else:
            richer = (len(v["description"]), bool(v.get("_detail"))) > (len(g["description"]), bool(g.get("_detail")))
            # The employer detail can establish a date or closure even if the board copy has more text.
            if v.get("_detail") and ((richer and not _original_listing(g)) or _original_listing(v) or not g.get("_detail")):
                g["_detail"] = v["_detail"]
            if richer:  # take the fuller record's content, keep the group's identity and provenance
                for f in ("description", "advert", "responsibilities", "requirements", "title",
                          "employer", "location", "area", "market", "country", "_location_countries", "geo_pending"):
                    if f in v:
                        g[f] = v[f]
                    elif f == "geo_pending":
                        g.pop(f, None)
            if v.get("remote") is True and g.get("remote") is None:
                g["remote"] = True
            _merge_posting(g, v, prefer_other=richer)
            for f in ("employment_type", "alert_keyword"):
                g[f] = g.get(f) or v.get(f, "")
            if not any(r["source"] == ref["source"] and r["url"] == ref["url"] for r in g["sources"]):
                g["sources"].append(ref)
            g["found_by"] = set(g.get("found_by") or ()) | set(v.get("found_by") or ())
            _merge_search_ids(g, v)
            g["_families"].add(source_family(v))
        if sid:
            g["_ids"].add(sid)
            by_id[sid] = g
        for url in urls:
            if url not in g["_urls"]:
                g["_urls"].add(url)
                by_url.setdefault(url, []).append(g)
    for g in groups:
        names = list(dict.fromkeys(r["source"] for r in g["sources"]))
        g["source"] = " + ".join([g["source"]] + [n for n in names if n != g["source"]])
        li = next((r["url"] for r in g["sources"] if "linkedin.com" in r["url"]), "")
        if li and "linkedin.com" not in g["url"]:
            g["linkedin_url"] = li
        for f in ("_families", "_ids", "_urls"):
            g.pop(f, None)
    return groups
