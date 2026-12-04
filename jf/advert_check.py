"""BM.10 / S25.4 / J8.5: the 'advert still open' check on a saved job. Re-reads the advert's own page and reports what it saw: still open, gone,
reposted or not known. An observation, never a verdict: employers remove and repost adverts, so 'gone' needs two checks in a row (S25.4).
Kind: page reader (one public advert page per saved job, the address the user saved). Nothing is sent but a plain GET.
Terms: reads only the page the user already saved; the employer's own terms for that page are not read here (BUILD-PLAN-MASTER open item 4).
Rate: jf.polite as everywhere (standard 4): User-Agent JobFinder/<version>, one request a second per host, a 429 pauses that host (Retry-After,
saved to state/source_state.json) and a pause is 'not known', never a miss. Cache: none; the caller stores the result on the job (DATA-MODELS 6).

The shape for the page (jf-r2c wires it; wording comes from the catalogue by key, never from here):
  check_saved(job, get=None, today=None) -> {
    "observation": "open"|"gone"|"reposted"|"unknown", "reason": str, "changed": bool, "posted": "YYYY-MM-DD"|"",
    "status_check": {"at", "result": "open"|"gone"|"unknown", "misses": n, "since"?}, "repost_count": n, "last_seen": date,
    "advert_sha256": hex|"", "published": date|"",
    "label_key": employers.status.open|gone|checking|unchecked, "params": {"since"?: date, "n"?: repost_count},
    "reposted_key": "employers.status.reposted" when repost_count >= 1, "why_key": "employers.status.why"}
  Route (wired in setup_api.ROUTES): POST /api/setup/advert/check {"key": <saved job key>} -> {"ok": true, "label", "button", "why", "reposted"?, "changed_text"?, + the fields above};
  the route writes status_check, repost_count, last_seen, advert_sha256 and published onto the saved job's snapshot (marks.json job{}); the card shows `label`, `reposted`, `changed_text` and `why`."""
import hashlib
import json
from functools import lru_cache
from pathlib import Path
import html as html_mod
import re
from datetime import date
from urllib.parse import urljoin, urlsplit

from jf import i18n, polite
from jf.tracker import marks
from .core import RateLimited
from jf.core import errlog

DEFAULT_GET = polite.get
MISSES_FOR_GONE = 2
MIN_TEXT = 20       # a page with less readable text than this (a script-only shell) tells us nothing
PACK = Path(__file__).resolve().parent.parent / "packs" / "advert_check.json"
SHORT_PAGE = 400    # a page with less main text than this that only asks to sign in is a sign-in page
TOP = 300           # a closed notice in the first characters of the advert body counts, wherever its box sits
# parts of a page that are not the advert: menus, side lists, banners, forms. A closed notice is a heading or a paragraph, never a list item or a link.
_CHROME = re.compile(r"(?is)<(nav|aside|footer|header|form|dialog|template|select|li|a)\b.*?</\1\s*>")
_NOISE = re.compile(r"(?is)<(div|section|ul|ol|p|span)\b[^>]*\b(?:class|id)\s*=\s*[\"'][^\"']*(?:similar|related|recommend|other-?jobs|more-?jobs|cookie|banner|alert|toast|modal|notice|session)[^\"']*[\"'][^>]*>.*?</\1\s*>")
_LOGIN_URL = re.compile(r"(?i)/(?:log-?in|sign-?in|sso|oauth2?|saml|authenticate)\b|[?&](?:login|signin)=")
_LOGIN_FORM = re.compile(r"(?i)<input\b[^>]*\btype\s*=\s*[\"']?password")
_SCRIPTS = re.compile(r"(?is)<(script|style|noscript)\b.*?</\1\s*>")
_TAGS = re.compile(r"(?s)<[^>]+>")
_SPACE = re.compile(r"\s+")
_POSTED = re.compile(r'"datePosted"\s*:\s*"(\d{4}-\d{2}-\d{2})')
_ID = re.compile(r"\d{4,}")


@lru_cache(maxsize=1)
def _pack():
    """The word lists of packs/advert_check.json as lower-case tuples; a missing or damaged pack gives empty lists (the check then claims nothing)."""
    try:
        data = json.loads(PACK.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        data = {}
    return {k: tuple(str(x).lower() for x in (data.get(k) or []) if isinstance(x, str))
            for k in ("closed_phrases", "signin_phrases", "title_stopwords", "shared_hosts")}


def advert_text(page):
    """The readable text of a page: scripts, styles and tags removed, spaces collapsed."""
    return _SPACE.sub(" ", html_mod.unescape(_TAGS.sub(" ", _SCRIPTS.sub(" ", page or "")))).strip()


def fingerprint(text):
    """sha256 of the advert text with spaces and case ignored (DATA-MODELS 6 advert_sha256)."""
    return hashlib.sha256(_SPACE.sub(" ", text or "").strip().lower().encode("utf-8")).hexdigest()


def posted_date(page):
    m = _POSTED.search(page or "")
    return m.group(1) if m else ""


def _kept(original, final):
    """True when the page we landed on is still the advert (same host, and the job's number or path still there)."""
    a, b = urlsplit(original), urlsplit(final or original)
    if not _same_site((a.hostname or "").lower(), (b.hostname or "").lower()):
        return False
    ids = _ID.findall(a.path)
    if ids:
        return ids[-1] in b.path or ids[-1] in b.query
    return b.path.rstrip("/").startswith(a.path.rstrip("/"))


MAX_HOPS = 4
SAME_TEXT = 0.9      # share of the saved description's words that must still be found, in order, on the page
_DOMAIN = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$")
_PRIVATE_ENDS = (".local", ".localhost", ".internal", ".lan", ".home", ".corp", ".intranet", ".private", ".arpa", ".test", ".invalid")


def _public_host(url):
    """The host of a plain https address on a public-looking domain name, else ''. No other scheme, no login, no port but 443, no IP address,
    no name that is only local (localhost, .local, .internal ...). Names are not looked up here, so a name that points inside is not caught."""
    try:
        parts = urlsplit(url or "")
        port = parts.port
    except ValueError:
        return ""
    host = (parts.hostname or "").lower().rstrip(".")
    if (parts.scheme != "https" or parts.username is not None or parts.password is not None or port not in (None, 443)
            or not _DOMAIN.match(host) or host.rsplit(".", 1)[-1].isdigit() or host.endswith(_PRIVATE_ENDS)):
        return ""
    return host


_SECOND_LEVEL = {"co", "com", "org", "net", "ac", "gov", "edu", "ltd", "plc", "nhs", "sch"}


def _site(host):
    """The registrable part of a host name, by a short rule (no public-suffix list): example.com, example.co.uk."""
    labels = (host or "").split(".")
    keep = 3 if len(labels) >= 3 and labels[-2] in _SECOND_LEVEL and len(labels[-1]) == 2 else 2
    return ".".join(labels[-keep:])


def _same_site(a, b):
    """True for two hosts of one site: example.com and www.example.com, careers.example.com and jobs.example.com. Never for an empty host."""
    if not (a and b):
        return False
    shared = _pack()["shared_hosts"]
    if a.endswith(shared) or b.endswith(shared):
        return a.removeprefix("www.") == b.removeprefix("www.")
    return _site(a) == _site(b)


def _main_text(page):
    """The page's own text without menus, side lists, banners, forms, list items and links."""
    return advert_text(_NOISE.sub(" ", _CHROME.sub(" ", _SCRIPTS.sub(" ", page or ""))))


def _top_text(page):
    """The first TOP characters of the page's text with menus and lists removed but banner-styled boxes kept: a closed notice often sits in one."""
    return advert_text(_CHROME.sub(" ", _SCRIPTS.sub(" ", page or "")))[:TOP]


def _title_missing(title, page_text):
    """True when the saved title has words that say which job it is (the pack's stop-words aside) and the page shows too few of them:
    one of one or two words, two of more. A page without the title is a search page or a cookie wall, not the advert."""
    stop = set(_pack()["title_stopwords"])
    words = [w for w in dict.fromkeys(_words(title)) if len(w) >= 3 and w not in stop and not w.isdigit()]
    if not words:
        return False
    here = set(_words(page_text))
    return sum(w in here for w in words) < (1 if len(words) <= 2 else 2)


def _words(text):
    return re.sub(r"[^\w]+", " ", (text or "").lower()).split()


def _differs(saved_advert, page_text):
    """True when the page no longer carries the saved description. The page has menus, banners and a footer the description never had, so the
    saved words are looked for inside the page's words (review 83); nothing saved means nothing is claimed."""
    saved = _words(saved_advert)
    if len(saved) < 5:
        return False
    from difflib import SequenceMatcher
    blocks = SequenceMatcher(None, saved, _words(page_text), autojunk=False).get_matching_blocks()
    return sum(b.size for b in blocks) / len(saved) < SAME_TEXT


def observe(job, get=None, today=None):
    """Read the saved advert's page once. Never raises. `get` is a test hook (default: the polite reader)."""
    today = today or date.today().isoformat()
    url = (job or {}).get("url") or ""

    def out(result, reason, **more):
        return {"result": result, "reason": reason, "at": today, "changed": False, "posted": "", "advert_sha256": "", **more}

    host = _public_host(url)
    if not host:
        return out("unknown", "the saved link is not a public https address, so it is not read")
    current = url
    try:
        for _ in range(MAX_HOPS + 1):
            r = (get or DEFAULT_GET)(current, allow_redirects=False)
            if getattr(r, "status_code", 0) in (301, 302, 303, 307, 308) and (getattr(r, "headers", None) or {}).get("location"):
                nxt = urljoin(current, r.headers["location"])
                if not _same_site(_public_host(nxt), host):
                    return out("unknown", "moved: the address now leads to another site, which is not read", moved=True)
                current = nxt
                continue
            break
        else:
            return out("unknown", "the address redirects too many times")
    except RateLimited:
        return out("unknown", "the site asked us to slow down; not asked again yet")
    except Exception as exc:     # network, DNS, timeouts: nothing was learned
        return out("unknown", f"could not read the page ({type(exc).__name__})")
    status = getattr(r, "status_code", 0)
    if status in (404, 410):
        return out("gone", f"the page answers {status}")
    if status != 200:
        return out("unknown", f"the page answered {status}; not a sign the advert is gone")
    page = getattr(r, "text", "") or ""
    final = getattr(r, "url", None) or current
    if _LOGIN_URL.search(urlsplit(final).path + "?" + urlsplit(final).query) or _LOGIN_FORM.search(page):
        return out("unknown", "the page asks for a sign-in, so the advert cannot be seen")
    if not _kept(url, final):
        return out("gone", "the address now leads to a different page")
    text = advert_text(page)
    words = _pack()
    if not words["closed_phrases"]:
        return out("unknown", "the word lists (packs/advert_check.json) could not be read, so no claim is made")
    advert_here = bool((job or {}).get("advert")) and len(text) >= MIN_TEXT and not _differs(job["advert"], text)
    if not advert_here:         # the saved advert on the page proves it is live, whatever else the page says
        notice = (_main_text(page) + " " + _top_text(page)).lower()
        if any(p in notice for p in words["closed_phrases"]):
            return out("gone", "the page says the job is closed")
    if len(text) < MIN_TEXT:
        return out("unknown", "the page has no readable text (it may need a browser)")
    main = _main_text(page)
    if not advert_here and len(main) < SHORT_PAGE and any(p in main.lower() for p in words["signin_phrases"]):
        return out("unknown", "the page only asks for a sign-in, so the advert cannot be seen")
    if not advert_here and _title_missing((job or {}).get("title"), text):
        return out("unknown", "the page does not show the job's title (a search page or a cookie notice?), so it is not taken as the advert")
    # R12-1: the saved `advert` is the search result's own wording, never the page's text, so comparing the two claimed a change seconds after saving.
    # The fingerprint is of the page's own text (menus, banners and forms left out) and a change is claimed only against a fingerprint this check saved.
    sha = fingerprint(_main_text(page) or text)
    posted = posted_date(page)
    saved_sha = ((job or {}).get("advert_sha256") or "").strip().lower()
    changed = bool(saved_sha) and saved_sha != sha
    old = (job or {}).get("published") or ""
    if posted and old and posted > old[:10]:
        return out("reposted", "the page shows a later posting date than the one saved", posted=posted, changed=changed, advert_sha256=sha)
    return out("open", "the page still shows the advert", posted=posted, changed=changed, advert_sha256=sha)


def apply(prev, obs):
    """Fold one observation into what the job already records. Gone needs MISSES_FOR_GONE reads in a row; a read that learned nothing changes no
    count; a repost clears the misses and is counted once (the caller stores the new `published`, so it is not counted again)."""
    prev = prev or {}
    sc = dict(prev.get("status_check") or {})
    misses = int(sc.get("misses") or 0)
    count = int(prev.get("repost_count") or 0)
    result, at = obs["result"], obs["at"]
    rec = {"repost_count": count, "last_seen": prev.get("last_seen", ""), "advert_sha256": prev.get("advert_sha256", ""),
           "published": prev.get("published", "")}
    if result == "gone":
        misses += 1
        since = sc.get("since") if (misses > 1 and sc.get("since")) else at
        sc = {"at": at, "result": "gone" if misses >= MISSES_FOR_GONE else "unknown", "misses": misses, "since": since}
    elif result in ("open", "reposted"):
        sc = {"at": at, "result": "open", "misses": 0}
        rec["last_seen"] = at
        if obs.get("advert_sha256"):
            rec["advert_sha256"] = obs["advert_sha256"]
        if result == "reposted":
            rec["repost_count"] = count + 1
            rec["published"] = obs.get("posted") or rec["published"]
    elif not sc:
        sc = {"at": at, "result": "unknown", "misses": 0}
    rec["status_check"] = sc
    return rec


def _label(rec):
    sc = rec["status_check"]
    if sc["result"] == "open":
        return "employers.status.open", {}
    if sc["result"] == "gone":
        return "employers.status.gone", {"since": sc.get("since", "")}
    if sc.get("misses"):
        return "employers.status.checking", {}
    return "employers.status.unchecked", {}


def check_saved(job, get=None, today=None):
    """Check one saved job and return what the page shows (see the module note). Without a web link nothing is read."""
    job = job or {}
    if not (job.get("url") or "").lower().startswith(("http://", "https://")):
        obs = {"result": "unknown", "reason": "no web link saved for this job", "at": today or date.today().isoformat(), "changed": False, "posted": "",
               "advert_sha256": ""}
    else:
        obs = observe(job, get, today)
    rec = apply(job, obs)
    key, params = _label(rec)
    if rec["repost_count"] >= 1:
        params = dict(params, n=rec["repost_count"])
    out = {"observation": obs["result"], "reason": obs["reason"], "changed": obs["changed"], "posted": obs["posted"], **rec,
           "label_key": key, "params": params, "why_key": "employers.status.why"}
    if rec["repost_count"] >= 1:
        out["reposted_key"] = "employers.status.reposted"
    return out


GET = None      # test hook: the reader the route uses instead of the polite one


def _cfg(svc):
    try:
        return svc.control()._cfg()
    except Exception as e:       # noqa: BLE001 - no profile yet: the reference language
        errlog.warn("advert_check._cfg", e, "The program carried on with a default.")
        return {}


def words(out, lang):
    """The plain wording for a check_saved answer, in the user's language (catalogue rows employers.status.*)."""
    shown = {"employers.status.open": lambda: i18n.t("employers.status.open", lang),
             "employers.status.gone": lambda: i18n.t("employers.status.gone", lang, since=out["params"].get("since", "")),
             "employers.status.checking": lambda: i18n.t("employers.status.checking", lang),
             "employers.status.unchecked": lambda: i18n.t("employers.status.unchecked", lang)}
    w = {"label": shown[out["label_key"]](), "button": i18n.t("employers.status.check", lang),
         "why": i18n.t("employers.status.why", lang)}
    if out.get("reposted_key"):
        w["reposted"] = i18n.t("employers.status.reposted", lang, n=out["repost_count"])
    if out.get("changed"):
        w["changed_text"] = i18n.t("employers.status.changed", lang)
    return w


def route(b, svc):
    """POST /api/setup/advert/check {key} -> {ok, key, label, button, why, reposted?, changed_text?, + check_saved's fields}.
    Only a job the user has saved is checked (marks.json); the result is written onto its snapshot, and the mark's own time is not touched.
    A refusal is {ok: false, code: 'not_saved', message}."""
    key = (b or {}).get("key")
    lang = i18n.language(_cfg(svc))
    m = marks.load().get(key) if isinstance(key, str) and key else None
    if not (isinstance(m, dict) and (m.get("saved") or m.get("applied")) and isinstance(m.get("job"), dict)):
        return {"ok": False, "code": "not_saved", "message": i18n.t("employers.status.not_saved", lang)}
    out = check_saved(m["job"], GET)
    stored = True
    try:
        from jf.core.write_lock import profile_write_lock
        with profile_write_lock():
            all_marks = marks.load()
            all_marks[key]["job"].update({k: out[k] for k in ("status_check", "repost_count", "last_seen", "advert_sha256", "published")})
            marks.save(all_marks)
    except (OSError, KeyError):
        stored = False
    return {"ok": True, "key": key, "stored": stored, **out, **words(out, lang)}


ROUTES = {"advert/check": route}
