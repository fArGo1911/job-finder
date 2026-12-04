"""A small Apify API client: start one Actor run with a hard spending cap, wait for it, fetch its dataset.

Nothing here knows about LinkedIn or Job Finder. The token is sent only in the Authorization header (never in a
URL, so it cannot end up in logs), and it is read from Windows Credential Manager (jf/profile/vault.py).
Kind: api (PAID, opt-in, D-11). Terms: Apify's API terms; the user's own token and spending cap (read 2026-11-18, API terms).
Rate: one call at a time; a run is polled every 8-60 s. Cache: none here (jf/linkedin_search.py keeps each run's items in state/).
Fixtures: tests/test_apify.py and tests/test_apify_money.py run against a local stand-in server (no real call is ever made)."""
import time

import requests

from . import polite

API = "https://api.apify.com/v2"
TERMINAL = {"SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT"}


class ApifyError(Exception):
    status = None            # the HTTP status Apify answered with, when it did


class NoCredit(ApifyError):
    """Apify answered 402: no credit left or the monthly limit reached (S43: shown with the billing-page button, never as 'token refused')."""
    status = 402


class Stopped(ApifyError):
    """The user pressed Stop while a paid run was going."""


class LostContact(ApifyError):
    """AZ silent F1: every poll failed for POLL_GRACE_S seconds while the run was going. The run itself may still be going (it carries its own
    spending stop and time limit), so the caller must not abort it on this: its jobs and cost are still in the person's Apify account."""


class PartialDataset(ApifyError):
    """A later dataset page could not be fetched, but completed pages can be kept."""

    def __init__(self, rows, error):
        super().__init__(str(error))
        self.rows = rows
        self.status = getattr(error, "status", None)


POLL_GRACE_S = 300                                   # how long polls may fail in a row (a dropped connection, a 5xx) before the run is given up on
TRANSIENT = (None, 408, 429, 500, 502, 503, 504)     # None: Apify could not be reached at all


class Client:
    def __init__(self, token, base=API, timeout=40):
        if not token:
            raise ApifyError("no Apify token - connect Apify first in Settings > 5. Connections")
        self.base, self.timeout = base.rstrip("/"), timeout
        self.s = requests.Session()
        self.s.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/json",
                               "User-Agent": "JobFinder/3.0"})

    def call(self, method, path, **kw):
        try:
            r = self.s.request(method, self.base + path, timeout=kw.pop("timeout", self.timeout), **kw)
        except requests.RequestException as e:
            raise ApifyError(f"could not reach Apify ({type(e).__name__})") from e
        if kw.get("allow_redirects") is False and 300 <= r.status_code < 400:
            raise ApifyError("Apify redirected the run request, so Job Finder did not follow it")
        if r.status_code >= 400:
            try:
                msg = (r.json().get("error") or {}).get("message", "")
            except ValueError:
                msg = r.text[:150]
            hint = {401: "the token was refused - create a new one and enter it in Settings > 5. Connections",
                    402: "not enough Apify credit or the monthly limit was reached",
                    403: "the token does not allow this", 429: "Apify says too many requests - wait a minute"}.get(r.status_code, "")
            e = (NoCredit if r.status_code == 402 else ApifyError)(
                f"Apify answered HTTP {r.status_code}: {msg or hint or 'error'}" + (f" ({hint})" if hint and msg else ""))
            e.status = r.status_code
            raise e
        return r.json() if r.content else {}

    def whoami(self):
        """(username, plan, used this month USD, monthly limit USD) - limits may be unknown (None)."""
        me = self.call("GET", "/users/me")["data"]
        used = limit = None
        try:
            lim = self.call("GET", "/users/me/limits")["data"]
            used = (lim.get("current") or {}).get("monthlyUsageUsd")
            limit = (lim.get("limits") or {}).get("maxMonthlyUsageUsd")
        except ApifyError:
            pass
        plan = me.get("plan") or {}
        return me.get("username", "?"), (plan.get("id") if isinstance(plan, dict) else plan) or "?", used, limit

    def start(self, actor, run_input, max_charge_usd, memory_mb, timeout_s, *, build=None):
        from jf.core import outbound
        params = {"memory": memory_mb, "timeout": timeout_s, "restartOnError": "false"}
        if isinstance(max_charge_usd, bool) or not isinstance(max_charge_usd, (int, float)) or not (0.05 <= max_charge_usd <= 5):
            raise ValueError("no valid spending stop: the run was not started")   # S8-03: a run always carries a stop
        params["maxTotalChargeUsd"] = max_charge_usd
        if build:
            params["build"] = build
        outbound.log_event("Paid run: " + str(actor)[:40], self.base, "paid run")   # actor and host only
        # A redirect can repeat the POST and start a second paid run.
        try:
            receipt = self.call("POST", f"/acts/{actor}/runs", params=params, json=run_input, allow_redirects=False)
        except ValueError as exc:
            raise ApifyError("Apify did not return a readable run ID") from exc
        run = receipt.get("data") if isinstance(receipt, dict) else None
        run_id = run.get("id") if isinstance(run, dict) else None
        if not isinstance(run_id, str) or not run_id.strip():
            raise ApifyError("Apify did not return a run ID")
        return run

    def wait(self, run_id, give_up_after_s, should_stop=None):
        """Long-polls the run (the server holds each request open up to 60 s, 8 s when a Stop button can be pressed) until it
        ends. should_stop() returning True raises Stopped, so the caller can abort the run at Apify and keep what it found."""
        deadline, lost_since = time.time() + give_up_after_s, None
        while True:
            if should_stop and should_stop():
                raise Stopped("stopped by you")
            t0 = time.time()
            try:
                run = self.call("GET", f"/actor-runs/{run_id}", params={"waitForFinish": 8 if should_stop else 60}, timeout=90)["data"]
            except ApifyError as e:                  # AZ silent F1: one dropped connection or a 5xx is a blip, not the end of a paid run
                if getattr(e, "status", None) not in TRANSIENT:
                    raise
                lost_since = lost_since or time.time()
                if time.time() - lost_since > POLL_GRACE_S:
                    raise LostContact(f"lost contact with Apify for {max(POLL_GRACE_S, 0) // 60} minutes while the run was going ({e})") from e
                polite.wait_for(5)
                continue
            lost_since = None
            if run.get("status") in TERMINAL:
                return run
            if time.time() > deadline:
                raise ApifyError(f"the run did not finish within {give_up_after_s // 60} minutes")
            if time.time() - t0 < 1:
                polite.wait_for(2)   # only if the server answered at once, so a fast server is not hammered

    def abort(self, run_id, tries=3, pause=1.0):
        """Ask Apify to stop the run (it keeps the items found so far and bills only what ran). True when Apify accepted it.
        A run that is still going is billed, so a refused or lost request is tried again (3 times, a second apart) before giving up."""
        for n in range(max(1, tries)):
            try:
                self.call("POST", f"/actor-runs/{run_id}/abort")
                return True
            except ApifyError:
                if n + 1 < tries:
                    polite.wait_for(pause)
        return False

    def items(self, dataset_id):
        out, offset = [], 0
        while True:
            try:
                page = self.call("GET", f"/datasets/{dataset_id}/items",
                                 params={"format": "json", "clean": "true", "offset": offset, "limit": 1000}, timeout=120)
                rows = page.get("items") if isinstance(page, dict) else page
                if not isinstance(rows, list):
                    raise ApifyError("Apify did not return a readable dataset page")
            except (ApifyError, ValueError) as error:
                if out:
                    raise PartialDataset(out, error) from error
                if isinstance(error, ApifyError):
                    raise
                raise ApifyError("Apify did not return a readable dataset page") from error
            out += rows
            if len(rows) < 1000:
                return out
            offset += 1000


def stub_client_factory():
    """R54-3: a client factory that asks the local test stub (jf/test_seam.py) when the seam is on, else None (the real host). Free whoami calls only."""
    from jf import test_seam
    base = test_seam.stub_base()
    if not base:
        return None

    def make(token):
        c = Client(token, base=base + "/v2")
        c.s.headers["X-Stub-Original-Host"] = "api.apify.com"
        return c
    return make


def test_token(token, client_factory=None):
    """Ask Apify who the token belongs to (free; nothing is started or spent). Returns (ok, line to show, user).
    Used by --connect-apify and by Settings > Connections on the dashboard; the token is never part of the line."""
    try:
        client = client_factory(token) if client_factory else Client(token)
        user, plan, used, limit = client.whoami()
    except ApifyError as e:
        return False, f"Apify did not accept it: {str(e).replace(token, '...') if token else e}", ""
    except Exception as e:   # a network error etc.: a plain answer, never a traceback that could carry the token
        said = str(e).replace(token, "...") if token else str(e)
        return False, f"Could not reach Apify: {type(e).__name__}: {said[:200]}", ""
    line = (f"It works: account '{user}', plan {plan}"
            + (f", ${used:.2f} of ${limit:.2f} used this month" if used is not None and limit else "") + ".")
    if used is not None and limit and used >= limit:          # AZ-S-F8: the key is good but the month's credit is gone; Apify refuses runs until credit is added
        line += " This month's credit is used up: paid searches will be refused until credit is added."
    return True, line, user
