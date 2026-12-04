"""Browser-like transport for sources that refuse plain requests (D-33: ruled by the user, used where a source needs it, no opt-in gate).
Used ONLY after a plain request was answered 403 or 406, and only by the readers that ask for it (jf/vendor/ats_scrapers/fetch.py); every
other request keeps the honest JobFinder/<version> User-Agent. It never logs in, never reuses a browser's cookies and never solves a CAPTCHA.
IMPERSONATION-SWITCH: sources.ats.impersonate (per source key, config.json sources.<key>.impersonate; ON unless the user sets it to false).
Kind: transport. Terms: each source's own terms still apply; this changes how the connection looks, not what is read (read 2026-11-18, D-33).
Rate: the same 1 request per second per host and the same saved 429 cooldown as every source (jf/polite.py): the caller runs both around it.
Cache: none. Fixtures: tests/test_impersonation.py (a fake transport; the library is never contacted).
BORROWED idea: ats-scrapers' optional httpcloak/curl engine; the library used is curl_cffi (MIT, github.com/lexiforest/curl_cffi, pinned in requirements.txt)."""
from jf.core import paths
from ..core import load_json
from jf.core import errlog

BLOCKED = (403, 406)
TARGET = "chrome"          # curl_cffi's name for the newest Chrome fingerprint it knows
TRANSPORT = None           # test hook: an object with .request(method, url, params=, json=, headers=, timeout=, allow_redirects=, impersonate=)


def enabled(key):
    """Per-source switch: config.json sources.<key>.impersonate; missing = ON (D-33: no opt-in gate)."""
    try:
        cfg = load_json(paths.P("config.json"), {})
    except Exception as e:      # noqa: BLE001 - an unreadable config must not stop reading; the default applies
        errlog.warn("impersonation.enabled", e, "The program carried on with a default.")
        cfg = {}
    value = ((cfg.get("sources") or {}).get(key) or {}).get("impersonate")
    return True if value is None else bool(value)


def available():
    if TRANSPORT is not None:
        return True
    try:
        import curl_cffi  # noqa: F401
        return True
    except ImportError:
        return False


def request(method, url, params=None, json=None, headers=None, timeout=30, allow_redirects=True):
    """One request with a real browser's connection fingerprint. The caller's JobFinder User-Agent is dropped on purpose: the
    fingerprint and the headers must agree. Returns the transport's response (status_code, text, headers, url)."""
    if TRANSPORT is not None:
        transport = TRANSPORT
    else:
        from curl_cffi import requests as transport
    keep = {k: v for k, v in (headers or {}).items() if k.lower() != "user-agent"}
    return transport.request(method, url, params=params, json=json, headers=keep, timeout=timeout,
                             allow_redirects=allow_redirects, impersonate=TARGET)
