"""Who may open Job Finder's pages (AZ privacy 15, R-23, AUDIT-11 M4 "launch word and cookie", the owner's yes 27 Nov 2026).

The page server listens on 127.0.0.1, which every program and every Windows account on this PC can reach. Before this, a plain
GET of / returned the dashboard with the API token in it, so another account or a local program could read the jobs, take the token
and call every route. Now a page is served only to a browser that holds this profile's page cookie, and the cookie is handed out only
at the one-time start address that Job Finder itself opens:

  http://<page host>.localhost:<port>/open?k=<launch key>   ->  303 to /  with  Set-Cookie: jf_session_<port>=<session>; HttpOnly; SameSite=Strict

BORROWED from Jupyter Server's design (security.rst, "Security in the Jupyter Server"): a separate token is made for launching the
browser, exchanged once for a cookie, after which the address alone works in that browser; the cookie secret is kept in a file only the
owner can read. Fetch Metadata (web.dev "Protect your resources from web attacks with Fetch Metadata"; OWASP CSRF Prevention Cheat Sheet):
actions refuse a request whose Sec-Fetch-Site or Origin says it came from another site.

Cookies are not kept apart by port, and the page holds the token, so a cookie set for 127.0.0.1 would reach every other web server on
127.0.0.1 the browser visits, which could replay it, read the page and take the token (Opus review, 1 Dec 2026). So the page lives on a
random host of this profile, http://<12 hex>.localhost:<port>/ (state/page_host), and the cookie is host-only (no Domain): the browser
sends it only to that name. Chromium, Edge and Firefox 84+ resolve every *.localhost name to loopback themselves, with no hosts-file entry
(Mozilla bug 1220810; Chromium binds localhost in its own resolver). A program would have to know the profile's host name to receive the
cookie, and that name sits in the profile folder, which the installer puts under the person's own %LOCALAPPDATA%.

The launch key is new for each start (state/launch.json, with the port and process id). The secret the cookie is made from
(state/page_secret) is drawn again at each start, so a cookie dies with its run; only a restart the page itself asked for (Settings >
Restart, an update) keeps it, for two minutes (state/page_restart), so the open tab keeps working.

Residual, said plainly: the /open?k= address can be used again while this run lasts and stays in the browser's history; a browser that
does not resolve *.localhost (none of the three above) cannot open the page.
"""
import hmac
import hashlib
import json
import os
import secrets
from http.cookies import CookieError, SimpleCookie

from jf.profile.state import state_dir

PREFIX = "jf_session_"


def _write_private(path, text):
    """Write the file whole under a temporary name, owner-only where the system has modes, then rename it in place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def key_file():
    return state_dir() / "launch.json"


def secret_file():
    return state_dir() / "page_secret"


def page_host():
    """This profile's own host label, a 'jf' prefix and 12 hex digits; made once. The page lives at http://<label>.localhost:<port>/."""
    f = state_dir() / "page_host"
    try:
        s = f.read_text(encoding="utf-8").strip()
        if len(s) == 15 and s.startswith("jf-") and all(c in "0123456789abcdef" for c in s[3:]):
            return s
    except OSError:
        pass
    s = "jf-" + secrets.token_hex(6)
    _write_private(f, s)
    return s


def new_page_secret():
    s = secrets.token_urlsafe(32)
    _write_private(secret_file(), s)
    return s


def keep_for_restart():
    """Called when the page asks for a restart: the next start keeps the secret, so the open tab's cookie still works."""
    import time
    _write_private(state_dir() / "page_restart", str(time.time()))


def start_secret():
    """At each start: a new secret (a cookie dies with its run), unless a restart was asked for in the last two minutes."""
    import time
    f = state_dir() / "page_restart"
    try:
        kept = time.time() - float(f.read_text(encoding="utf-8").strip()) < 120
        f.unlink()
    except (OSError, ValueError):
        kept = False
    return page_secret() if kept else new_page_secret()


def page_secret():
    """The lasting secret the session cookie is made from; made once per profile."""
    f = secret_file()
    try:
        s = f.read_text(encoding="utf-8").strip()
        if len(s) >= 32:
            return s
    except OSError:
        pass
    return new_page_secret()


def session_value(secret, port):
    """The cookie value for this profile at this port (never the secret itself)."""
    return hmac.new(secret.encode("utf-8"), f"page session {int(port)}".encode("utf-8"), hashlib.sha256).hexdigest()


def cookie_name(port):
    return f"{PREFIX}{int(port)}"


def set_cookie_header(secret, port):
    return f"{cookie_name(port)}={session_value(secret, port)}; Path=/; HttpOnly; SameSite=Strict"


def has_session(cookie_header, secret, port):
    """True when the request carries this profile's session cookie for this port."""
    if not cookie_header:
        return False
    try:
        c = SimpleCookie()
        c.load(cookie_header)
    except CookieError:
        return False
    m = c.get(cookie_name(port))
    return bool(m) and secrets.compare_digest(m.value, session_value(secret, port))


def new_launch_key():
    return secrets.token_urlsafe(32)


def record(port, key):
    """Written once the port is known: a second start of this profile (and the timed search's notification) reads it to open the page."""
    _write_private(key_file(), json.dumps({"pid": os.getpid(), "port": int(port), "key": key}))


def recorded(port=None):
    """{pid, port, key} of the running Job Finder of this profile, or None; with `port`, only when it is for that port."""
    try:
        d = json.loads(key_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or not d.get("key"):
        return None
    if port is not None and int(d.get("port") or 0) != int(port):
        return None
    return d


def forget():
    """At close: the start address of this run stops working (only the file this process wrote is removed)."""
    d = recorded()
    if d and int(d.get("pid") or 0) == os.getpid():
        try:
            key_file().unlink()
        except OSError:
            pass


def open_url(port, key=None):
    """The address that opens Job Finder in the browser: the start address with this run's key when it is known, else the plain one
    (which then explains how to open Job Finder)."""
    if key is None:
        d = recorded(port)
        key = d.get("key") if d else None
    if not key:
        return f"http://127.0.0.1:{int(port)}/"        # no start key known: the plain address, which says how to open Job Finder
    return f"http://{page_host()}.localhost:{int(port)}/open?k={key}"


def cross_site(headers, port):
    """True when the browser says this request came from another site (Fetch Metadata, with Origin as the fallback for browsers that
    do not send it). A request with neither header (a program, an old browser) is judged by the token alone.
    When the browser sends Sec-Fetch-Site its word decides alone: the page lives on http://<label>.localhost:<port>, and Chromium sends
    that Origin (or "null") with same-origin, so an Origin list beside it refused every action of the real page (review 0350 HIGH 1)."""
    site = (headers.get("Sec-Fetch-Site") or "").strip().lower()
    if site:
        return site not in ("same-origin", "none")
    origin = (headers.get("Origin") or "").strip().lower()
    p = int(port)
    return bool(origin) and origin not in (f"http://127.0.0.1:{p}", f"http://localhost:{p}", f"http://{page_host()}.localhost:{p}")
