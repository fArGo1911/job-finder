"""HTTP with one retry, one Retry-After rule and short error words (R.2 M2: split out of jf/core/__init__.py; jf.core still
answers to http_json, http_text, short_err, TIMEOUT, UA and UAJ). The per-host backoff is jf/polite.py."""
import re
import time
from datetime import datetime, timedelta

import requests

from jf.core.errors import NotConfigured, RateLimited, refuse_if_offline


TIMEOUT = 25


def public_http_url(url):
    """Audit 11 M9: True only for an http or https address of a public web site: a host name with a dot, no IP address, no localhost, no .local or
    .internal name, port 80 or 443. A job feed or a typed list must not make this PC call a device on the home network."""
    import ipaddress
    from urllib.parse import urlsplit
    try:
        u = urlsplit(str(url or "").strip())
        host, port = (u.hostname or "").lower().rstrip("."), u.port
    except ValueError:
        return False
    if u.scheme not in ("http", "https") or not host or "." not in host or port not in (None, 80, 443) or u.username or u.password:
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    return not host.endswith((".local", ".localhost", ".internal", ".lan", ".home", ".corp", ".intranet"))


def host_is(url, domain):
    """True when the address is a public one whose host is `domain` or a sub-domain of it."""
    from urllib.parse import urlsplit
    if not public_http_url(url):
        return False
    host = (urlsplit(url.strip()).hostname or "").lower().rstrip(".")
    return host == domain or host.endswith("." + domain)
UA = {"User-Agent": "JobFinder/3.0 (personal job-search tool; reads public job pages politely)", "Accept-Language": "en-GB,en"}
UAJ = dict(UA, Accept="application/json")


def _retry_after(r):
    try:
        return max(0, int(r.headers.get("Retry-After", "0")))
    except ValueError:
        return 0


def http_json(url, params=None, method="GET", body=None, headers=None, on_429="wait"):
    """GET/POST returning JSON, with one retry for a momentary network hiccup.
    on_429='wait'  : wait as the service asks (at most 40 s, twice), then give up with a clear message.
    on_429='raise' : raise RateLimited at once, for connectors that keep their own cooldown."""
    def once():
        refuse_if_offline()
        if method == "POST":
            return requests.post(url, params=params, json=body, headers=headers or UAJ, timeout=TIMEOUT)
        return requests.get(url, params=params, headers=headers or UAJ, timeout=TIMEOUT)
    try:
        r = once()
    except (requests.ConnectionError, requests.Timeout):
        time.sleep(2)
        r = once()
    for _ in range(2):
        if r.status_code != 429:
            break
        asked = _retry_after(r)
        if on_429 == "raise":
            raise RateLimited(asked)
        if asked > 40:
            until = (datetime.now() + timedelta(seconds=asked)).strftime("%d %b %H:%M")
            raise RuntimeError(f"rate-limited by the service until about {until} (too many requests)")
        time.sleep(max(5, asked or 15))
        r = once()
    if r.status_code == 429 and on_429 == "raise":
        raise RateLimited(_retry_after(r))
    if "maintenance" in r.url:
        raise RuntimeError("the platform is down for maintenance")
    r.raise_for_status()
    return r.json()


def http_text(url, params=None):
    refuse_if_offline()
    r = requests.get(url, params=params, headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    return r.text


def short_err(e):
    if isinstance(e, requests.HTTPError) and e.response is not None:
        return f"HTTP {e.response.status_code}"
    if isinstance(e, requests.exceptions.RetryError):         # 'too many 503 error responses' sits at the end of a long message: keep the status, not the cut text
        m = re.search(r"too many (\d{3}) error responses", str(e))
        if m:
            return f"HTTP {m.group(1)}"
    if isinstance(e, requests.ConnectionError):
        return "could not connect"
    if isinstance(e, requests.Timeout):
        return "timed out"
    if isinstance(e, (RuntimeError, NotConfigured, RateLimited)):
        return str(e)[:300]
    if isinstance(e, OSError):
        return f"could not connect: {str(e)[:80]}"
    return f"{type(e).__name__}: {str(e)[:120]}"
