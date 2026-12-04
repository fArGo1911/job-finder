"""Polite web reading for EVERY source (STANDARDS.md standard 4; D-31). One shared layer, so no source needs its own:
  * identity   - every request says JobFinder/<version>; nothing pretends to be a browser.
  * pacing     - at most `per_second` requests a second to one host, whatever thread asks (polling a shared slot, no fixed sleeps).
  * cooldown   - after HTTP 429 a host gets no request until Retry-After has passed, or 15 min doubling on each further 429, up to
                 24 h. Written to state/source_state.json at once, so a restart still waits (this was only true for Workable).
  * budget     - an optional cap on requests per host in one run.
Idea source: freehire's per-host backoff (MIT, idea only, no code copied) and our own Workable cooldown, generalised.
Tests drive it with a fake clock (`clock=`, `wait=`) and never touch the network."""
import threading
import time
from datetime import datetime, timedelta
from urllib.parse import urlsplit

import requests

from .core import NotConfigured, RateLimited, TIMEOUT, refuse_if_offline
from jf.profile.state import load_state, save_state

APP_NAME = "JobFinder"
APP_VERSION = "1.0"
USER_AGENT = f"{APP_NAME}/{APP_VERSION} (personal job-search tool; reads public job pages politely)"
HEADERS = {"User-Agent": USER_AGENT, "Accept-Language": "en"}
JSON_HEADERS = dict(HEADERS, Accept="application/json")
FIRST_COOLDOWN = 15 * 60
LONGEST_COOLDOWN = 24 * 3600
STATE_NAME = "source_state"


class CoolingDown(RateLimited):
    """A host asked us to slow down and its time is not up yet: no request was made."""
    def __init__(self, host, until):
        Exception.__init__(self, f"{host} asked us to slow down; paused until {until:%d %b %H:%M}")
        self.seconds = max(0, int((until - datetime.now()).total_seconds()))
        self.host, self.until = host, until


class RequestDeadline(TimeoutError):
    """The source ran out of time before another request could start."""


_state_lock = threading.RLock()     # one writer at a time for state/source_state.json (read, change, save)
_lock = threading.Condition()
_next_slot = {}       # host -> time.monotonic() when its next request may start
_made = {}            # host -> requests made in this run (for budgets)


def host_of(url):
    return (urlsplit(url).hostname or "").lower()


def _when(text):
    try:
        return datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def cooldown_until(host, now=None):
    """-> datetime the host is blocked until, or None. Read from disk every time, so a restart (or another process) is respected."""
    with _state_lock:
        try:
            h = (load_state(STATE_NAME, {}).get("hosts") or {}).get(host) or {}
        except OSError:
            return None
    until = _when(h.get("blocked_until"))
    return until if until and until > (now or datetime.now()) else None


def check_cooldown(host, now=None):
    until = cooldown_until(host, now)
    if until:
        raise CoolingDown(host, until)


def note_429(host, retry_after=0, now=None):
    """Record a 429 and return the datetime the host is blocked until. Saved at once (a crash must not lose it)."""
    now = now or datetime.now()
    with _state_lock:
        state = load_state(STATE_NAME, {})
        h = state.setdefault("hosts", {}).setdefault(host, {})
        already = _when(h.get("blocked_until"))
        if already and already > now:          # requests that were already on their way when the first 429 came: one block, not a new level each
            return already
        level = int(h.get("consecutive_429", 0)) + 1
        wait = min(LONGEST_COOLDOWN, max(int(retry_after or 0), FIRST_COOLDOWN * 2 ** (level - 1)))
        until = (now + timedelta(seconds=wait)).replace(microsecond=0)
        h.update(consecutive_429=level, blocked_until=until.isoformat(timespec="seconds"), last_429=now.isoformat(timespec="seconds"))
        save_state(STATE_NAME, state)
    return until


def note_ok(host, now=None):
    with _state_lock:
        state = load_state(STATE_NAME, {})
        h = (state.get("hosts") or {}).get(host)
        if h and (h.get("consecutive_429") or h.get("blocked_until")):
            h.update(consecutive_429=0, blocked_until="", last_success=(now or datetime.now()).isoformat(timespec="seconds"))
            save_state(STATE_NAME, state)


def save_section(name, value):
    """Store one source's own memory (e.g. Workable's) in source_state.json WITHOUT overwriting what other threads saved since:
    read the file fresh, replace only `name`, write."""
    with _state_lock:
        state = load_state(STATE_NAME, {})
        state[name] = value
        save_state(STATE_NAME, state)


def reserve(host, per_second=1.0, clock=time.monotonic, *, deadline=None):
    """Claim the next request slot for a host; -> seconds the caller must wait before using it (0 if free). Thread safe."""
    gap = 1.0 / per_second if per_second else 0
    with _lock:
        now = clock()
        slot = max(now, _next_slot.get(host, 0))
        if deadline is not None and slot >= deadline:
            raise RequestDeadline("the next request would start after the time budget")
        _next_slot[host] = slot + gap
        return max(0.0, slot - now)


def wait_for(seconds, clock=time.monotonic, wait=None):
    """Wait until `seconds` from now by polling a condition (no fixed sleep). `wait(timeout)` and `clock` are test hooks."""
    end = clock() + seconds
    waiter = wait or (lambda t: _wait_on_condition(t))
    while True:
        left = end - clock()
        if left <= 0:
            return
        waiter(min(left, 0.25))


def _wait_on_condition(timeout):
    with _lock:
        _lock.wait(timeout)


def before_request(url, per_second=1.0, budget=None, clock=time.monotonic, wait=None, *, deadline=None):
    """Everything that must happen before one request to `url`: cooldown check, budget check, pacing. Raises CoolingDown/RateLimited."""
    host = host_of(url)
    check_cooldown(host)
    if budget is not None:
        with _lock:
            if _made.get(host, 0) >= budget:
                raise RateLimited(0)
            _made[host] = _made.get(host, 0) + 1
    delay = reserve(host, per_second, clock, deadline=deadline)
    if delay:
        wait_for(delay, clock, wait)
        check_cooldown(host)                   # a 429 may have arrived while this request was queued: then it must not go out
    return host


def after_response(host, status, retry_after=0):
    """Remember what the host said. 429 -> cooldown (RateLimited is raised for the caller); success -> forget past 429s."""
    if status == 429:
        until = note_429(host, retry_after)
        raise CoolingDown(host, until)
    if 200 <= status < 300:
        note_ok(host)


def retry_after_of(response):
    value = ""
    for k, v in dict(response.headers).items():          # header names are case-insensitive
        if k.lower() == "retry-after":
            value = str(v).strip()
    try:
        return max(0, int(value))
    except ValueError:
        pass
    try:                                                 # the HTTP-date form
        from email.utils import parsedate_to_datetime
        d = parsedate_to_datetime(value)
        now = datetime.now(d.tzinfo) if d.tzinfo else datetime.now()
        return max(0, int((d - now).total_seconds()))
    except (TypeError, ValueError):
        return 0


def reset_run():
    """Start of a search run: the per-run request counts and slots begin again (cooldowns are NOT cleared, they live on disk)."""
    with _lock:
        _made.clear()
        _next_slot.clear()


def request(method, url, params=None, json_body=None, headers=None, per_second=1.0, budget=None, timeout=TIMEOUT, session=None, *, deadline=None):
    """One polite request. The caller gets the requests.Response of a 2xx; 429 raises CoolingDown (a RateLimited), others
    raise requests.HTTPError. `session` is a test hook (an object with .request). With JOBFINDER_NO_NETWORK set (a test running the whole
    program, tests/test_no_network_in_tests.py) nothing leaves the PC: the source is reported as not used."""
    if session is None:
        refuse_if_offline()
    host = before_request(url, per_second, budget, deadline=deadline)
    if deadline is not None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RequestDeadline("the time budget ended before the request started")
        timeout = min(timeout, remaining)
    r = (session or requests).request(method, url, params=params, json=json_body, headers=headers or HEADERS, timeout=timeout)
    after_response(host, r.status_code, retry_after_of(r))
    r.raise_for_status()
    return r


def get(url, headers=None, per_second=1.0, budget=None, timeout=TIMEOUT, allow_redirects=True):
    """One polite GET of a page that is not an API (an employer's own page). Same identity, pacing and saved 429 cooldown as request(),
    but the Response is returned as it came (the caller decides about other error codes). A 429 raises CoolingDown."""
    host = before_request(url, per_second, budget)
    r = requests.get(url, headers=headers or HEADERS, timeout=timeout, allow_redirects=allow_redirects)
    after_response(host, r.status_code, retry_after_of(r))
    return r


def get_json(url, params=None, headers=None, **kw):
    return request("GET", url, params=params, headers=headers or JSON_HEADERS, **kw).json()


def post_json(url, body=None, params=None, headers=None, **kw):
    return request("POST", url, params=params, json_body=body, headers=headers or JSON_HEADERS, **kw).json()


def get_text(url, params=None, headers=None, **kw):
    return request("GET", url, params=params, headers=headers or HEADERS, **kw).text


def http_json(url, params=None, method="GET", body=None, headers=None, on_429="raise", per_second=1.0, *, deadline=None):
    """Drop-in for core.http_json that every source can use: polite identity, pacing and the saved 429 cooldown. One retry after a
    momentary network hiccup. `on_429` is kept so old calls still read; a 429 now always starts the cooldown and raises."""
    def once():
        options = {"deadline": deadline} if deadline is not None else {}
        return request(method, url, params=params, json_body=body, headers=headers or JSON_HEADERS, per_second=per_second, **options)
    try:
        r = once()
    except (requests.ConnectionError, requests.Timeout):
        if deadline is not None:
            raise                         # bounded callers count each transport attempt themselves
        wait_for(2)
        r = once()
    if "maintenance" in str(r.url):
        raise RuntimeError("the platform is down for maintenance")
    return r.json()


class Session:
    """A plain requests session for code that must pace itself (the LinkedIn company lookup keeps its own slow pace and refusal
    handling). Only .get is offered; callers pass headers=polite.HEADERS."""
    def __init__(self):
        self._s = requests.Session()

    def get(self, url, headers=None, timeout=TIMEOUT, **kw):
        refuse_if_offline()
        return self._s.get(url, headers=headers or HEADERS, timeout=timeout, **kw)


def http_text(url, params=None):
    return get_text(url, params=params)


__all__ = ["NotConfigured", "CoolingDown"]
