"""LinkedIn search automation through the configured Job Finder Search or a secondary Apify Actor.

    searches.json  ->  run (manual, cost shown first, hard spending cap)  ->  results saved in state\\  ->
    a normal Job Finder search reads the saved results as one more source  ->  the SAME de-duplication, CV
    assessment, local AI, scoring, history and dashboard as every other source.

A normal search never starts a paid run: only Search everything / check cost on the dashboard (or --linkedin-run) does, after you
confirm the estimated cost. Nothing is sent to Apify except LinkedIn search addresses and filter words: no CV, no
name, no LinkedIn login. Recruiter names and profile links in the results are dropped before anything is saved."""
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_DOWN
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from jf import apify, generic_actor, i18n, paid_actors, paid_rule, polite, searches
from jf.profile import vault
from .core import NotConfigured, Result, short_err, strip_html, vacancy
from jf.profile.state import load_state, save_state

ACTOR = "2rJKkhh7vjpX7pvjg"
VAULT_NAME = "JobFinder Apify"
SOURCE = "LinkedIn search (Apify)"
TAG = "LinkedIn search: "
# The Actor's published prices, read from its Apify page on 14 Nov 2026 (free plan; paid plans are cheaper)
PRICE_PER_JOB = 0.0007
START_FEE_PER_GB = 0.005
CAP_MIN, CAP_MAX = 0.05, 5.0
DEFAULTS = {"enabled": True, "actor": ACTOR, "published_within": "r604800", "max_items_per_run": 200,
            "max_spend_usd_per_run": 0.5, "memory_mbytes": 2048, "timeout_seconds": 1500, "searches_per_run": 20,
            "keep_days": 14, "price_per_job_usd": PRICE_PER_JOB}
# the only fields kept from a result: no recruiter name or profile, no company logo or page links
KEEP = ("jobId", "jobTitle", "location", "publishedAt", "searchString", "companyName", "jobDescription", "applyUrl",
        "applyType", "contractType", "experienceLevel", "sector", "applicationsCount")


def settings(cfg, board="linkedin"):
    """The paid-search settings. The actor is the one chosen for the board (config paid_actors, then the old linkedin_search.actor, then the first tested
    entry: jf/paid_actors.py). For a tested actor its memory and its price per job come from the pack, unless the person set their own values."""
    own = (cfg.get("linkedin_search") or {}) if isinstance(cfg, dict) else {}
    c = {**DEFAULTS, **own}
    r = paid_actors.resolve(cfg if isinstance(cfg, dict) else {}, board)
    if r["id"]:
        c["actor"] = r["id"]
    e = r["entry"]
    if e:
        if e.get("memory_mbytes") and (e.get("private_service") or "memory_mbytes" not in own):
            c["memory_mbytes"] = e["memory_mbytes"]
        if e.get("private_service"):
            c["private_service"] = True
            c["build"] = e["build"]
        if paid_actors.per_job(e) and "price_per_job_usd" not in own:
            c["price_per_job_usd"] = paid_actors.per_job(e)
        if e.get("one_search_per_run") or (e.get("generic") and "searches_per_run" not in own):
            c["searches_per_run"] = 1
        if limit := e.get("max_items_per_run"):
            wanted = c["max_items_per_run"]
            c["max_items_per_run"] = min(wanted if type(wanted) is int and wanted > 0 else DEFAULTS["max_items_per_run"], limit)
        c["start_fee_usd"] = e.get("start_fee_usd")
    cap = c["max_spend_usd_per_run"]
    if not isinstance(cap, bool) and isinstance(cap, (int, float)) and CAP_MIN <= cap <= CAP_MAX:
        # The confirmation shows cents. A legacy fractional cent must never raise the charge limit.
        c["max_spend_usd_per_run"] = float(Decimal(str(cap)).quantize(Decimal("0.01"), rounding=ROUND_DOWN))
    return c


def paid_on(cfg):
    """The on/off switch for PAID runs (settings page; linkedin_search.paid_runs in config.json). On only when it is
    explicitly true: a missing, unknown or unreadable setting is OFF. Off: nothing can be started or spent, from the
    dashboard or a command window. Results of earlier runs, already paid for, are still read by the normal search
    until they are keep_days old."""
    try:
        return (cfg.get("linkedin_search") or {}).get("paid_runs") is True
    except (AttributeError, TypeError):
        return False


PAID_OFF = ("Paid LinkedIn searches are switched off (Settings > Connections). "
            "Nothing was run and nothing was spent.")
NO_CREDIT = ("Apify says there is no credit left or the monthly limit is reached. Nothing was run and nothing was spent. "
             "Add credit on Apify's billing page, then check the cost again.")
TYPICAL_RUN_USD = 0.40          # "about" figure shown beside the cap (P2.3); the cap itself is always the number that binds


LINKEDIN_OFF = "LinkedIn is off in Settings. Switch it on in Settings > Search sources, in the LinkedIn features card. Nothing was run and nothing was spent."
def cap_problem(cfg, board="linkedin"):
    """S8-03: the stop sent with every paid run must be a real amount from $0.05 to $5. Anything else (0, negative, text, missing,
    above $5) is refused before the cost screen, in a plain line, so a damaged value can never mean a run with no stop."""
    try:
        v = settings(cfg, board)["max_spend_usd_per_run"]
    except (KeyError, TypeError, AttributeError):
        v = None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not (CAP_MIN <= v <= CAP_MAX):
        return ("The most a paid run may cost is not a number from $0.05 to $5.00 in your settings, so no paid search can start. "
                "Nothing was run and nothing was spent.")
    return ""


def linkedin_off(cfg, board="linkedin"):
    """S8-04: Settings > Connections > LinkedIn off means no LinkedIn of any kind, paid searches included."""
    try:
        f = cfg.get("features") or {}
        return board == "linkedin" and "linkedin" in f and not f["linkedin"]
    except (AttributeError, TypeError):
        return False



def wizard_gate(cfg, board="linkedin", *, lang=None):
    """Why the S35/S43 fields refuse a paid run: a list of plain reasons, empty when none. The fields live in config.json `paid`
    {terms_accepted_at, token_ok_at, sites[], cap}, written only by the paid-searches wizard. A profile with no `paid` block at all
    (set up before the wizard) is judged by paid_runs alone, so today's working setup is not switched off; once the block exists
    every field must be present, and a block that cannot be read is OFF, never ON."""
    return wizard_gate_words(_wizard_gate_reasons(cfg, board), board, lang)


WIZARD_GATE_WORDS = {
    "missing": lambda lang, site: i18n.t("paid.run.setup_missing", lang),
    "unreadable": lambda lang, site: i18n.t("paid.run.settings_unreadable", lang),
    "terms": lambda lang, site: i18n.t("paid.run.terms_missing", lang),
    "token": lambda lang, site: i18n.t("paid.run.token_untested", lang),
    "site": lambda lang, site: i18n.t("paid.run.site_unselected", lang, site=site),
    "cap": lambda lang, site: i18n.t("paid.run.cap_unreadable", lang),
}


def wizard_gate_words(reasons, board, lang):
    return [WIZARD_GATE_WORDS[reason](lang, paid_actors.LABELS.get(board, board)) for reason in reasons]


def _wizard_gate_reasons(cfg, board):
    try:
        p = cfg.get("paid") if "paid" in cfg else None
        if p is None:                      # S8-02: a profile that never did the paid set-up is asked once, never run
            return ["missing"]
    except (TypeError, AttributeError):
        return ["unreadable"]
    if not isinstance(p, dict):
        return ["unreadable"]
    why = []
    if not (isinstance(p.get("terms_accepted_at"), str) and p["terms_accepted_at"].strip()):
        why.append("terms")
    if not (isinstance(p.get("token_ok_at"), str) and p["token_ok_at"].strip()):
        why.append("token")
    sites = p.get("sites")
    if not (isinstance(sites, list) and any(str(x).strip().lower() == board for x in sites)):
        why.append("site")
    if "cap" in p and user_cap(cfg) is None:
        why.append("cap")
    return why


def user_cap(cfg):
    """The user's own spending cap for one paid run (config paid.cap, in the account's currency): a number above zero, else None.
    Absent means 'no extra cap beyond max_spend_usd_per_run'; present but unreadable (text, zero, negative, not a number) gives None
    to wizard_gate, which refuses."""
    try:
        v = cfg["paid"]["cap"]
    except (KeyError, TypeError):
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not (0 < v < float("inf")):
        return None
    return float(v)


DEFAULT_PRESS_CAP = 0.5      # what Settings shows as the cap when none is stored (jf/setup_api.py paid/get)
PRESS = "paid_press"        # state/paid_press.json: what the paid sites of ONE search press have cost so far (AZ-S-F7: the cap is for the press, not for each site)


def press_spent():
    try:
        v = load_state(PRESS, {}).get("spent", 0.0)
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 else 0.0
    except (AttributeError, TypeError, ValueError):
        return 0.0


def press_add(cost):
    """Add what a paid run really cost to the press total. Anything that is not a plain number above zero is ignored."""
    if isinstance(cost, bool) or not isinstance(cost, (int, float)) or not (0 < cost < float("inf")):
        return
    save_state(PRESS, {"spent": press_spent() + float(cost), "when": datetime.now().isoformat(timespec="seconds")})


def press_cost(rec, cfg, board="linkedin", *, charge_limit=None):
    """What one finished batch counts against the press cap. A run that was started but did not end as SUCCEEDED, or whose cost Apify did not tell us
    (the wait failed or timed out, the Stop could not be confirmed, the cost was not fetched), may still be billing up to its hard cap, so it counts the
    larger of the cost seen and that hard cap: the next site must not get the whole cap again. A batch whose start was clearly refused (an HTTP 4xx, nothing sent) cost nothing; one whose start answer was lost counts like an unfinished run (N1)."""
    cost = _receipt_cost(rec)
    if not rec.get("run_id") and not rec.get("start_unclear"):
        return cost or 0.0
    if cost is None or rec.get("status") != "SUCCEEDED":
        cap = settings(cfg, board)["max_spend_usd_per_run"] if charge_limit is None else charge_limit
        return max(cost or 0.0, float(cap) if isinstance(cap, (int, float)) and not isinstance(cap, bool) and cap > 0 else 0.0)
    return cost


def press_reset():
    save_state(PRESS, {"spent": 0.0, "when": datetime.now().isoformat(timespec="seconds")})


def over_cap(cfg, est, spent=0.0):
    """Reason string when the most this run can cost is above what is left of the user's cap for this press, else ''. The cap is binding (S35.6) and covers every paid site pressed together."""
    cap = user_cap(cfg)
    if cap is None and not (isinstance(cfg, dict) and isinstance(cfg.get("paid"), dict) and "cap" in cfg["paid"]):
        cap = DEFAULT_PRESS_CAP                   # L3: no cap stored is the $0.50 the screen shows, not no cap at all
    if cap is None:
        return ""
    left = max(cap - (spent or 0.0), 0.0)
    if est["most_usd"] > left + 1e-9:
        if spent:
            return (f"This run could cost up to ${est['most_usd']:.2f}, but your cap of ${cap:.2f} for this search has ${left:.2f} left after ${spent:.2f} on the other paid sites. "
                    f"Nothing was run and nothing was spent. Raise the cap or search for less.")
        return (f"This run could cost up to ${est['most_usd']:.2f}, which is more than your cap of ${cap:.2f}. "
                f"Nothing was run and nothing was spent. Raise the cap for this run or search for less.")
    return ""


# --------------------------------------------------------------------------- cost ---

def valid_search_locations(cfg, selected, board="linkedin"):
    """Keep the saved rows the selected Actor can use, and describe each row it cannot use."""
    from jf.profile import countries, places

    entry = paid_actors.resolve(cfg, board)["entry"]
    valid, skipped = [], []
    configured = (cfg.get("locations") or {}) if isinstance(cfg, dict) else {}
    configured = {name.casefold(): p for name, p in configured.items()}
    for search in selected:
        parts = [part.strip() for part in str(search.get("location") or "").split(",")]
        place = configured.get(parts[0].casefold(), {})
        country = place.get("country") or ""
        code = countries.code_any(country)
        explicit_code = paid_actors.service_scope(search)[1].lower()
        if code and len(parts) == 1 and not explicit_code:
            search = dict(search, location=f"{parts[0]}, {country}")
            explicit_code = code
        if code and code == explicit_code and (radius := places.radius_km(place)):
            search = dict(search, radius_km=radius)
        issue = "unsupported_actor" if board != "linkedin" and not entry else paid_actors.location_issue(entry, search)
        if issue:
            place = " ".join(str(search.get("location") or "").split())[:160]
            skipped.append({"id": search.get("id"), "place": place, "reason": issue})
        else:
            valid.append(search)
    return valid, skipped


def location_notices(skipped, lang):
    notices = []
    for row in skipped:
        if not isinstance(row, dict):
            continue
        place = row.get("place") or i18n.t("li.plan.location_blank", lang)
        if row.get("reason") == "missing_country":
            notices.append(i18n.t("li.plan.location_country", lang, place=place))
        elif row.get("reason") == "unsupported_country":
            notices.append(i18n.t("li.plan.location_unsupported", lang, place=place))
        elif row.get("reason") == "unsupported_radius":
            notices.append(i18n.t("li.plan.location_radius", lang, place=place))
        elif row.get("reason") == "conflicting_country":
            notices.append(i18n.t("li.plan.location_conflict", lang, place=place))
        elif row.get("reason") == "unsupported_actor":
            notices.append(i18n.t("li.plan.source_unverified", lang))
    return list(dict.fromkeys(notices))


def search_batches(selected, cfg, board="linkedin"):
    c = settings(cfg, board)
    if not c.get("private_service"):
        groups = [selected]
    else:
        locations = {}
        for search in selected:
            locations.setdefault(paid_actors.service_scope(search), []).append(search)
        groups = locations.values()
    size = c["searches_per_run"]
    return [group[i:i + size] for group in groups for i in range(0, len(group), size)]


def _charge_limit(cfg, c, runs):
    cap = c["max_spend_usd_per_run"]
    if not c.get("private_service") or isinstance(cap, bool) or not isinstance(cap, (int, float)) or not CAP_MIN <= cap <= CAP_MAX:
        return cap
    budget = user_cap(cfg)
    if budget is None:
        budget = DEFAULT_PRESS_CAP
    per_batch = (Decimal(str(budget)) / runs).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    # Below the provider's minimum, estimate the actual minimum. The existing aggregate cap check then refuses the plan.
    return min(cap, max(CAP_MIN, float(per_batch)))


def estimate(n_searches, cfg, board="linkedin", *, batches=None):
    """Worst case for one run, plus what past runs actually cost per job (once there are any)."""
    c = settings(cfg, board)
    gb = max(1, round(c["memory_mbytes"] / 1024))
    start = c["start_fee_usd"] if isinstance(c.get("start_fee_usd"), (int, float)) else START_FEE_PER_GB * gb
    runs = max(1, batches if batches is not None else -(-n_searches // c["searches_per_run"]))
    charge_limit = _charge_limit(cfg, c, runs)
    cap = charge_limit * runs
    if c.get("private_service"):
        # Usage is metered. The actual configured hard stop is the estimate's known upper bound.
        return {"runs": runs, "max_jobs": min(c["max_items_per_run"], 10_000) * runs, "start_fee": 0,
                "worst_usd": cap, "observed_per_job": None, "cap_usd": cap, "most_usd": cap}
    worst = round(c["max_items_per_run"] * runs * c["price_per_job_usd"] + start * runs, 4)
    done = [r for r in load_state("apify_log", {"runs": []})["runs"]
            if r.get("board", "linkedin") == board and r.get("actor") in (None, c["actor"])
            and r.get("n_items") and _receipt_cost(r) is not None]
    per_job = (sum(r["cost_usd"] for r in done) / sum(r["n_items"] for r in done)) if done else None
    # most_usd is the number shown to the user: the HARD STOP Apify is given (maxTotalChargeUsd per run), the most that can be billed.
    # worst_usd is only the price-list estimate for a full run and can be lower than the stop (it was shown as the limit: $0.15 v $0.50).
    return {"runs": runs, "max_jobs": c["max_items_per_run"] * runs, "start_fee": start * runs, "worst_usd": worst,
            "observed_per_job": per_job, "cap_usd": cap, "most_usd": max(cap, worst)}


def real_run_refusal(program=None, env=None, testing=None):
    """Health 4c (30 Nov 2026): why this copy of Job Finder may not start a REAL paid run, or "". A git worktree (its .git is a
    file: a development copy beside the installed program) and a test run never spend on the person's account; both are refused
    whatever the test stub setting says (a paid run never goes to the stub: Opus review). On 28 Nov two benchmark runs ($0.81) went
    through the owner's own profile and key."""
    from jf.core import paths
    env = os.environ if env is None else env
    program = Path(program) if program else paths.program_dir()
    if (program / ".git").is_file():
        return "this is a development copy of Job Finder (a git worktree): paid searches run only from the installed program"
    if env.get("JF_UNDER_TEST") == "1" or (paths.under_test() if testing is None else testing):
        return "this is a test or development run: paid searches never run from one"
    return ""


NOT_HIS = ("bench-", "test: ")      # search names that only a benchmark or test run ever uses (28 Nov bench-berlin-1, 16 Nov "test: 5 ...")


def _local(base):
    """True only for an address on this computer (a test's stub). Every other address may be, or lead to, the real Apify: the
    host in another case, with a trailing dot, over http, or through a proxy (Opus re-review of 4c)."""
    if "@" in str(base) or "\\" in str(base):        # userinfo or a backslash: the parser and the sender may read different hosts
        return False
    try:
        host = (urlsplit(str(base)).hostname or "").rstrip(".").lower()
    except ValueError:
        return False
    return host in ("localhost", "127.0.0.1", "::1")


def own_run(r):
    """True for a paid run the person started: marked origin "app" (started from the dashboard after its cost check), or any other
    run none of whose searches is a benchmark or test search. Judged by the run alone, never by today's saved searches, so deleting
    or renaming a search keeps his past runs and money (Health 4c, Opus review)."""
    if not isinstance(r, dict):
        return False
    if r.get("origin") == "app":
        return True
    return not any(isinstance(sid, str) and sid.startswith(NOT_HIS) for sid in (r.get("searches") or []))


def own_runs(runs):
    """The person's own paid runs of `runs` (see own_run): a benchmark or test run is left out of every number."""
    return [r for r in (runs or []) if own_run(r)]


def logged_runs():
    """The person's own paid runs from state\\apify_log.json (see own_runs)."""
    return own_runs(load_state("apify_log", {"runs": []}).get("runs", []))


def spent_so_far():
    """Confirmed charges in USD from the person's own paid runs."""
    return receipt_totals(logged_runs())["known_cost_usd"]


def _receipt_cost(rec):
    if rec.get("charge_pending_since") is not None:
        return None
    cost = rec.get("cost_usd")
    return float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) and 0 <= cost < float("inf") else None


CHARGE_PENDING = "Charge pending while Apify settles it."
CHARGE_SETTLEMENT_DELAY = 10.0


def charge_amount(value, places=2):
    """Show fractional cents without rounding away an Apify event charge."""
    whole, _, fraction = f"{value:.8f}".rstrip("0").partition(".")
    return f"{whole}.{fraction.ljust(places, '0')}"


def _record_terminal_charge(rec, run):
    model = (run.get("pricingInfo") or {}).get("pricingModel")
    if "PAY_PER_EVENT" in (model, rec.get("pricing_model")) or isinstance(run.get("chargedEventCounts"), dict):
        if rec.get("pricing_model") == "PAY_PER_EVENT" and _receipt_cost(rec) is not None:
            return
        rec["pricing_model"] = "PAY_PER_EVENT"
        rec["cost_usd"] = None
        rec.setdefault("charge_pending_since", time.time())
    else:
        rec["cost_usd"] = run.get("usageTotalUsd")


def _refresh_charge(rec, client, *, wait=False):
    """Apify's first terminal response can be provisional. Re-read the same run after its accounting delay."""
    pending_since = rec.get("charge_pending_since")
    if pending_since is None:
        return False
    remaining = CHARGE_SETTLEMENT_DELAY - (time.time() - pending_since)
    if remaining > 0:
        if not wait:
            return False
        polite.wait_for(remaining)
    try:
        run = client.call("GET", f"/actor-runs/{rec['run_id']}").get("data") or {}
    except (apify.ApifyError, ValueError):
        return False
    cost = _receipt_cost({"cost_usd": run.get("usageTotalUsd")})
    if run.get("status") not in apify.TERMINAL or cost is None:
        return False
    charged = run.get("chargedEventCounts") or {}
    accounted = run.get("accountedChargedEventCounts") or {}
    if any(accounted.get(event, 0) < count for event, count in charged.items()):
        return False
    events = run.get("eventUsage") or {}
    expected = rec.get("expected_job_result_events")
    if events and expected is not None and accounted.get("job-result", 0) < expected:
        return False
    event_totals = [_receipt_cost({"cost_usd": event.get("eventTotalUsd")}) for event in events.values()]
    if None in event_totals or sum(Decimal(str(value)) for value in event_totals) > Decimal(str(cost)):
        return False
    rec["cost_usd"] = cost
    rec.pop("charge_pending_since")
    return True


def receipt_totals(runs):
    """Count jobs and confirmed charges. An attempted charge without a receipt leaves the total unknown."""
    items, known_cost, pending = 0, 0.0, False
    for rec in runs:
        items += rec.get("n_items") or 0
        cost = _receipt_cost(rec)
        if cost is not None:
            known_cost += cost
        if rec.get("start_unclear") or (rec.get("run_id") and cost is None):
            pending = True
    return {"items": items, "known_cost_usd": known_cost, "cost_usd": None if pending else known_cost}


def _plan_actor(cfg, c, board):
    actor = paid_actors.resolve(cfg, board)
    name = actor["label"] or actor["id"] or c["actor"]
    return f"{name} (build {c['build']})" if c.get("private_service") else name


def plain_plan(cfg, selected, excluded_employers=(), title_excludes=(), board="linkedin"):
    """The cost check in plain English, for the dashboard: what would run, the most it can cost, where it stops."""
    from collections import Counter
    from jf.matching import learning
    lang = i18n.language(cfg if isinstance(cfg, dict) else {})
    selected, skipped = valid_search_locations(cfg, selected, board)
    notices = location_notices(skipped, lang)
    if not selected and notices:
        return "\n".join(notices)
    c = settings(cfg, board)
    est = estimate(len(selected), cfg, board, batches=len(search_batches(selected, cfg, board)))
    places = Counter(s["location"] for s in selected)
    words = list(title_excludes or []) + list(learning.load().get("manual_excludes", []))
    spent = spent_so_far()                        # Health 4c: the person's own runs only
    t = lambda k, **f: i18n.t(k, lang, **f)
    log_runs = logged_runs()
    lines = [t("li.plan.run", n=len(selected), site=paid_actors.LABELS.get(board, board), places=", ".join(f"{n} {p}" for p, n in places.most_common()), jobs=f"{est['max_jobs']:,}")]
    lines.append(t("li.plan.actor", name=_plan_actor(cfg, c, board)))
    if c.get("private_service"):
        lines.append(t("li.plan.private_most", most=f"{est['most_usd']:.2f}",
                       cap=f"{_charge_limit(cfg, c, est['runs']):.2f}", runs=est["runs"]))
    else:
        lines.append(t("li.plan.most", most=f"{est['most_usd']:.2f}", cap=f"{est['cap_usd']:.2f}"))
        lines.append(t("li.plan.list", worst=f"{est['worst_usd']:.2f}")
                     + (" " + t("li.plan.observed", seen=f"{est['observed_per_job'] * est['max_jobs'] + est['start_fee']:.2f}") if est["observed_per_job"] else ""))
    lines.append(t("li.plan.spent", runs=len(log_runs), spent=f"{spent:.2f}"))
    if words:
        lines.append(t("li.plan.words", n=len(words), words=", ".join(sorted(set(words), key=str.lower))))
    if excluded_employers:
        lines.append(t("li.plan.employers", names=", ".join(sorted(set(excluded_employers)))))
    if isinstance(cfg.get("remote_in_country"), bool):
        lines.append(remote_location_notice(cfg, lang))
    if note := _secondary_date_notice(c, board, lang):
        lines.append(note)
    return "\n".join(lines + notices)


def remote_location_notice(cfg, lang):
    if cfg.get("remote_in_country") is True:
        return i18n.t("li.plan.remote_included", lang)
    return i18n.t("li.plan.remote_excluded", lang)


def _secondary_date_notice(c, board, lang):
    days = paid_actors._days(c["published_within"])
    if board == "indeed" and days and days not in paid_actors.INDEED_DATE_WINDOWS:
        return i18n.t("li.plan.indeed_date_unavailable", lang)
    if board == "glassdoor" and not days:
        return i18n.t("li.plan.glassdoor_date_default", lang)
    return ""


# ------------------------------------------------------------------------- input ---

def build_input(selected, cfg, excluded_employers=(), title_excludes=(), board="linkedin", *, known_linkedin_ids=None):
    """The input for the actor chosen for this board (jf/paid_actors.py). A stored actor outside the pack keeps today's input."""
    e = paid_actors.resolve(cfg, board)["entry"]
    if e:
        return paid_actors.build_input(e, selected, cfg, excluded_employers, title_excludes, known_linkedin_ids=known_linkedin_ids)
    if board != "linkedin":
        raise ValueError(i18n.t("li.plan.source_unverified", i18n.language(cfg)))
    return _build_cheap_input(selected, cfg, excluded_employers, title_excludes)


_LINKEDIN_JOB_PATH = re.compile(r"/(?:comm/)?jobs/view/(?:[^/]*-)?([0-9]{6,})/?")
_MAX_KNOWN_LINKEDIN_IDS = 20_000


def _linkedin_listing_id(item):
    """Only numeric LinkedIn job IDs, never another board's numeric identifier or a profile URL."""
    url = item.get("listingUrl") or item.get("url")
    if isinstance(url, str) and url:
        try:
            parts = urlsplit(url)
            host = parts.hostname or ""
        except ValueError:
            return ""
        match = _LINKEDIN_JOB_PATH.fullmatch(parts.path)
        if match and (host == "linkedin.com" or host.endswith(".linkedin.com")):
            return match.group(1)
        return ""
    jid = str(item.get("jobId") or "")
    return jid if item.get("_source") in (None, "linkedin") and re.fullmatch(r"[0-9]{6,}", jid) else ""


def _known_linkedin_ids(cfg, board):
    entry = paid_actors.resolve(cfg, board)["entry"] or {}
    if board != "linkedin" or entry.get("exclude_known_linkedin_ids") is not True:
        return None
    from jf import advert_store
    try:
        recent = advert_store.last_jobs()
    except (OSError, ValueError, AttributeError):
        recent = []
    ids = dict.fromkeys(jid for row in recent or [] if isinstance(row, dict) and (jid := _linkedin_listing_id(row)))
    cutoff = window_cutoff(cfg.get("linkedin_search") or {})
    for run in reversed(logged_runs()):
        if len(ids) >= _MAX_KNOWN_LINKEDIN_IDS:
            break
        if run.get("board", "linkedin") != "linkedin" or run.get("when", "") < cutoff or not run.get("run_id"):
            continue
        data = load_state(f"apify_run_{run['run_id']}", {})
        for row in (data.get("items") or []) if isinstance(data, dict) else []:
            if isinstance(row, dict) and (jid := _linkedin_listing_id(row)):
                ids.setdefault(jid)
    return sorted(list(ids)[:_MAX_KNOWN_LINKEDIN_IDS])


def _build_cheap_input(selected, cfg, excluded_employers=(), title_excludes=()):
    """The Actor's input for these searches. Each search is one LinkedIn search address (startUrls), the same
    address that is shown on the dashboard for manual review. The only pre-filters sent are the Actor's
    unbilled ones (job titles that are never senior commercial roles, and employers you excluded)."""
    c = settings(cfg)
    from jf.matching import learning                 # your 'Words I never want' are excluded before you pay for them
    title_excludes = list(title_excludes or []) + list(learning.load().get("manual_excludes", []))
    inp = {"startUrls": [{"url": searches.linkedin_url(s["query"], s["location"], c["published_within"])} for s in selected],
           "maxItems": c["max_items_per_run"], "saveOnlyUniqueItems": True, "enrichCompanyData": False}
    if title_excludes:
        inp["jobTitleExclude"] = sorted(set(title_excludes))
    if excluded_employers:
        inp["companyExclude"] = sorted(set(excluded_employers))
    return inp


def _norm(s):
    return re.sub(r"\s+", " ", (s or "").lower()).strip()


def attribute(item, selected):
    """Which search found this job? With one search the answer is certain. With several it relies on the label
    the Actor puts on each job ('searchString'); how it labels address-based searches is NOT yet verified."""
    if len(selected) == 1:
        return selected[0]["id"]
    for field in ("searchString", "inputUrl", "startUrl"):
        raw = (item.get(field) or "").strip()
        if not raw:
            continue
        if raw.startswith("http"):
            q = parse_qs(urlsplit(raw).query)
            kw, loc = (q.get("keywords") or [""])[0], (q.get("location") or [""])[0]
        else:
            kw, _, loc = raw.rpartition(" - ")
        for s in selected:
            if _norm(s["query"]) == _norm(kw) and _norm(s["location"]) == _norm(loc):
                return s["id"]
    return ""


def clean_item(item):
    out = {k: item[k] for k in KEEP if item.get(k) not in (None, "")}
    flag = paid_actors.remote_flag(item)
    if flag is not None:
        out["remote"] = flag
    return out


# --------------------------------------------------------------------------- run ---

def plan_id(cfg, selected, excluded_employers=(), title_excludes=(), board="linkedin", *, known_linkedin_ids=None):
    """A short fingerprint of exactly what a cost check priced: the searches and what is sent for them, the spending stop, the memory.
    The dashboard hands it to the run step; a run whose fingerprint differs (searches changed in between) is refused."""
    import hashlib
    c = settings(cfg, board)
    selected, skipped = valid_search_locations(cfg, selected, board)
    if not selected and skipped:
        raise ValueError("\n".join(location_notices(skipped, i18n.language(cfg if isinstance(cfg, dict) else {}))))
    if known_linkedin_ids is None:
        known_linkedin_ids = _known_linkedin_ids(cfg, board)
    batches = search_batches(selected, cfg, board)
    blob = json.dumps({"inputs": [build_input(b, cfg, excluded_employers, title_excludes, board, known_linkedin_ids=known_linkedin_ids)
                                 for b in batches], "actor": c["actor"],
                       "cap": _charge_limit(cfg, c, max(1, len(batches))), "memory": c["memory_mbytes"], "timeout": c["timeout_seconds"],
                       "remote_in_country": (cfg or {}).get("remote_in_country"),
                       **({"build": c["build"]} if c.get("private_service") else {})},
                      sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


STOP_FLAG = "apify_stop"        # state/apify_stop.json is non-empty while the user has pressed Stop on a paid run
STOP_UNCONFIRMED = "STOP UNCONFIRMED"
ACTIVE = "apify_active"         # state/apify_active.json is non-empty while a paid run is going at Apify: {"run_id": ...}


def stop_requested():
    return bool(load_state(STOP_FLAG, {}))


def request_stop():
    save_state(STOP_FLAG, {"when": datetime.now().isoformat(timespec="seconds")})


def clear_stop():
    save_state(STOP_FLAG, {})


def paid_run_active():
    return bool(load_state(ACTIVE, {}))


def run(cfg, selected, excluded_employers=(), title_excludes=(), client=None, approve=None, dry_run=False, out=print, expect_plan=None, board="linkedin", *, plan_refusal=None, alive=None, started=None):
    """Run the chosen searches. Returns a summary dict; never raises for Apify problems (they are reported).
    expect_plan: the plan_id the cost check showed; when given, a run of anything else is refused before any money is at stake.
    plan_refusal: optional dashboard dry-run callback for the guard result.
    alive: the process check (search_lock._alive, from the app layer) that tells a closed program's paid run from one still being run.
    started: when a process started (search_lock.process_start): kept in the marker, so a reused process number is told apart (SAFETY3 N1)."""
    if board not in paid_rule.SITES:
        message = i18n.t("paid.run.board_paused", i18n.language(cfg))
        out(message)
        if dry_run and plan_refusal is not None:
            plan_refusal({"refusal": "paid.run.board_paused"})
        return {"approved": False, "error": message}
    # with no key stored nothing can be spent, and the run says so further down ("no Apify token")
    real_host = client is None or (isinstance(client, apify.Client) and not _local(client.base))   # a fake or a local stub spends nothing
    refusal = "" if dry_run or not real_host or (client is None and not vault.load(VAULT_NAME)) else real_run_refusal()
    if refusal:                                   # Health 4c: before any setting, key or client is touched
        out("Not run: " + refusal + ". Nothing was spent.")
        return {"approved": False, "error": refusal}
    if not dry_run and not paid_on(cfg):         # the last line of defence: no caller can spend while the switch is off
        out(PAID_OFF)
        return {"approved": False, "error": "paid searches are switched off"}
    if not dry_run:                              # review 0425 M1: what earlier paid runs owe is settled before a new one can write its marker
        held = _settle_earlier(cfg, client, out, alive, started)
        if held:
            return {"approved": False, "error": held}
    lang = i18n.language(cfg)
    if linkedin_off(cfg, board):                  # S8-04
        out(LINKEDIN_OFF)
        if dry_run and plan_refusal is not None:
            plan_refusal({"refusal": "paid.run.linkedin_off"})
        return {"approved": False, "error": i18n.t("paid.run.linkedin_off", lang)}
    bad_cap = cap_problem(cfg, board)             # S8-03
    if bad_cap:
        out(bad_cap)
        if dry_run and plan_refusal is not None:
            plan_refusal({"refusal": "paid.run.invalid_cap"})
        return {"approved": False, "error": i18n.t("paid.run.invalid_cap", lang)}
    why_reasons = _wizard_gate_reasons(cfg, board)    # also for the cost check: no Spend button for a set-up that is not finished (S8-02)
    why = wizard_gate_words(why_reasons, board, i18n.REFERENCE)
    setup_error = ""
    if why:
        reasons = why if lang == i18n.REFERENCE else wizard_gate_words(why_reasons, board, lang)
        setup_error = i18n.t("paid.run.setup_incomplete", lang, reasons="; ".join(reasons))
    if why and not dry_run:                       # the S35 fields: terms, tested token, chosen site, readable cap
        out("Paid searches cannot start: " + "; ".join(why) + ". Nothing was run and nothing was spent.")
        return {"approved": False, "error": setup_error}
    selected, skipped = valid_search_locations(cfg, selected, board)
    if skipped:
        notices = location_notices(skipped, lang)
        for notice in notices:
            out(notice)
        if not selected:
            if dry_run and plan_refusal is not None:
                plan_refusal({"refusal": "locations", "skipped": skipped})
            return {"approved": False, "error": "\n".join(notices)}
    c = settings(cfg, board)
    batches = search_batches(selected, cfg, board)
    est = estimate(len(selected), cfg, board, batches=len(batches))
    charge_limit = _charge_limit(cfg, c, est["runs"])
    out(i18n.t("li.plan.actor", lang, name=_plan_actor(cfg, c, board)))
    if dry_run and isinstance(cfg.get("remote_in_country"), bool):
        out(remote_location_notice(cfg, lang))
    if dry_run and (note := _secondary_date_notice(c, board, lang)):
        out(note)
    out(f"{len(selected)} searches in {len(batches)} run(s). Most jobs: {est['max_jobs']:,}. "
        f"Cost estimate - most it can cost ${est['most_usd']:.3f} (Apify's hard stop)"
        + ("" if c.get("private_service") else f"; price-list estimate for a full run ${est['worst_usd']:.3f}")
        + (f"; at the cost per job seen so far (${est['observed_per_job']:.5f}) about "
           f"${est['observed_per_job'] * est['max_jobs'] + est['start_fee']:.3f}" if est["observed_per_job"] else "")
        + f". Hard cap per run: ${charge_limit:.2f} (Apify stops the run there).")
    if dry_run and why:                           # the cost is still shown, but there is nothing to approve: a non-zero answer, so no Spend button (S8-02)
        out("Paid searches cannot start: " + "; ".join(why) + ". Nothing was run and nothing was spent.")
        if plan_refusal is not None:
            plan_refusal({"refusal": "paid.run.setup_incomplete", "reasons": why_reasons,
                          "estimate": {key: est[key] for key in ("most_usd", "cap_usd", "worst_usd")}})
        return {"approved": False, "dry_run": True, "estimate": est, "error": setup_error}
    known_linkedin_ids = _known_linkedin_ids(cfg, board)
    if dry_run:
        if c.get("private_service") and (refusal := over_cap(cfg, est)):
            out(refusal)
            return {"approved": False, "dry_run": True, "estimate": est, "error": refusal}
        for b in batches:
            run_input = build_input(b, cfg, excluded_employers, title_excludes, board, known_linkedin_ids=known_linkedin_ids)
            out("  input that would be sent: " + str(run_input)[:600])
        return {"dry_run": True, "estimate": est}
    refusal = over_cap(cfg, est, press_spent())
    if refusal:
        out(refusal)
        return {"approved": False, "error": "the most this run can cost is above your cap", "estimate": est}
    if expect_plan is not None and expect_plan != plan_id(cfg, selected, excluded_employers, title_excludes, board,
                                                         known_linkedin_ids=known_linkedin_ids):
        out("The searches changed since the cost was shown, so nothing was run and nothing was spent. Check the cost again.")
        return {"approved": False, "error": "the plan changed since its cost was shown", "estimate": est}
    if approve and not approve(est):
        out("Not approved - nothing was run and nothing was spent.")
        return {"approved": False, "estimate": est}
    if os.environ.get("JF_BY") != "the dashboard":
        clear_stop()                         # the dashboard clears stale Stop before launching its paid child
    try:
        client = client or apify.Client(vault.load(VAULT_NAME))
        user, plan, used, limit = client.whoami()
        out(f"Apify account: {user} (plan {plan})"
            + (f"; used ${used:.2f} of ${limit:.2f} this month" if used is not None and limit else ""))
    except apify.NoCredit as e:
        out(NO_CREDIT)
        return {"error": str(e), "no_credit": True, "estimate": est}
    except apify.ApifyError as e:
        out("Cannot start: " + str(e))
        return {"error": str(e), "estimate": est}
    if isinstance(used, (int, float)) and isinstance(limit, (int, float)) and limit - used < est["most_usd"] - 1e-9:
        out(f"Apify's monthly limit leaves ${max(limit - used, 0):.2f}, which cannot cover a run that could cost ${est['most_usd']:.2f}. "
            "Nothing was run and nothing was spent.")        # the limit was shown before and never checked (R-02)
        return {"error": "the monthly limit cannot cover this run", "estimate": est}
    summary = {"runs": [], "errors": []}
    attempt_id = os.environ.get("JF_PAID_ATTEMPT_ID") or secrets.token_hex(16)
    for n, batch in enumerate(batches, 1):
        if stop_requested():
            out("Stopped by you: the remaining runs were not started.")
            break
        if (load_state(ACTIVE, {}) or {}).get("run_id"):       # M1: an earlier run of this batch may still be going (lost contact): one marker, one run
            out(HELD)
            summary["errors"].append(HELD)
            break
        try:
            run_input = build_input(batch, cfg, excluded_employers, title_excludes, board, known_linkedin_ids=known_linkedin_ids)
        except ValueError as e:                    # e.g. the country of an Indeed search is not known: nothing is sent
            summary["errors"].append(str(e))
            out("  not run: " + str(e))
            continue
        r = _run_batch(client, cfg, batch, run_input, n, len(batches), out, board, origin="app" if expect_plan else "cli",
                       started=started, charge_limit=charge_limit, attempt_id=attempt_id)
        summary["runs"].append(r)
        press_add(press_cost(r, cfg, board, charge_limit=charge_limit))
        if r.get("error"):
            summary["errors"].append(r["error"])
        if r.get("start_unclear"):
            out("Apify did not confirm whether it started the last run. No remaining runs were started.")
            break
        if r.get("no_credit"):
            summary["no_credit"] = True
            out(NO_CREDIT)
            break
        if r.get("source_issue"):
            break
    summary.update(receipt_totals(summary["runs"]))
    if summary["cost_usd"] is None:
        confirmed = summary["known_cost_usd"]
        charge_note = CHARGE_PENDING if any(r.get("charge_pending_since") is not None for r in summary["runs"]) else "The total cost is unknown."
        out(f"Done: {summary['items']} jobs retrieved. {charge_note}"
            + (f" Confirmed charges: ${charge_amount(confirmed, 4)}." if confirmed else ""))
    else:
        out(f"Done: {summary['items']} jobs retrieved, cost ${charge_amount(summary['cost_usd'], 4)}"
            + (f" (${summary['cost_usd'] / summary['items']:.5f} per job)" if summary["items"] else "") + ".")
    return summary


HELD = ("A paid run started earlier may still be going at Apify and is not settled yet, so no new paid run was started and nothing more was "
        "spent. Try again once it has ended.")


def _settle_earlier(cfg, client, out, alive, started=None):
    """Review 0425 M1: before a paid run starts, the runs of a closed program and results still owed are settled (recover). While a run that
    started earlier is still unsettled (still going at Apify, or its process cannot be told to be gone), no new run starts: its marker
    would be written over and its cost and jobs never recorded. Returns the refusal, or "" when the way is clear. SAFETY3 N1: recover gives
    the marker up after Apify's 7 days or when Apify does not know the run, so this hold always ends."""
    try:
        recover(cfg, client=client, out=out, alive=alive, started=started)
    except Exception as e:          # noqa: BLE001 - the marker check below still holds the run back
        out("What an earlier paid run still owes could not be settled this time (" + short_err(e) + ").")
    rid = (load_state(ACTIVE, {}) or {}).get("run_id")
    if not rid:
        return ""
    out(HELD[:-1] + " (run " + str(rid) + ").")
    return HELD


FETCH_TRIES = 3


def _fetch_items(client, dataset_id, tries=None, pause=2.0):
    """A run's results, tried again: one dropped connection after a billed run must not leave what was paid for owed (AZ-S-F2, from 0be3f209)."""
    tries = tries or FETCH_TRIES
    partial = None
    for n in range(tries):
        try:
            return client.items(dataset_id)
        except apify.ApifyError as error:
            if isinstance(error, apify.PartialDataset) and (partial is None or len(error.rows) > len(partial.rows)):
                partial = error
            if n + 1 >= tries:
                if partial is None or partial is error:
                    raise
                raise partial from error
            polite.wait_for(pause)


_RATE_LIMIT = re.compile(r"\b(?:HTTP|status|answered)\s+429\b|\b429\s+too many requests\b|\brate[ -]limit(?:ed|ing)?\b", re.I)
_FAILED_SOURCES = re.compile(r"\bsource(?:s)? blocked or failed:\s*([^.(\r\n]+)", re.I)


def source_issue_message(rec):
    """The paid source's outcome, independent of the Actor status on the receipt."""
    issue = rec.get("source_issue") or ("rate_limited" if rec.get("rate_limited") else "")
    reason = {"rate_limited": "rate-limited this search", "blocked": "blocked this search",
              "error": "reported a problem with this search"}.get(issue)
    if not reason:
        return ""
    name = paid_actors.LABELS.get(rec.get("board", "linkedin"), "The source")
    n = rec.get("n_items") or 0
    if issue == "rate_limited" and n == 0 and rec.get("board", "linkedin") == "linkedin":
        return f"{name} {reason}. No new jobs were found in this attempt."
    return f"{name} {reason}. {n} {'job' if n == 1 else 'jobs'} kept."


def _read_source_issue(rec, client, run):
    """Read a terminal Actor's structured source outcome, leaving its transport status intact."""
    if not run or run.get("status") not in apify.TERMINAL:
        return
    board = rec.get("board", "linkedin")
    status = run.get("statusMessage")
    if not isinstance(status, str):
        return
    issue = ""
    if board in status.lower():
        failure = _FAILED_SOURCES.search(status)
        if _RATE_LIMIT.search(status):
            issue = "rate_limited"
        elif failure and board in {name.strip().lower() for name in failure[1].split(",")}:
            issue = "error"
    rid = run.get("id")
    if "RUN_SUMMARY" in status and isinstance(rid, str) and re.fullmatch(r"[a-zA-Z0-9]+", rid):
        try:
            summary = client.call("GET", f"/actor-runs/{rid}/key-value-store/records/RUN_SUMMARY")
        except (apify.ApifyError, ValueError):
            summary = None       # keep the advertised source failure and preserve the dataset
        if isinstance(summary, dict) and rec.get("actor") == (paid_actors.service_entry() or {}).get("id"):
            expected = (summary.get("totals") or {}).get("charged")
            if type(expected) is int and expected >= 0:
                rec["expected_job_result_events"] = expected
        boards = summary.get("boards") if isinstance(summary, dict) else None
        if isinstance(boards, list):
            for row in boards:
                if isinstance(row, dict) and row.get("source") == board and row.get("status") in ("blocked", "error"):
                    msg = row.get("message")
                    issue = "rate_limited" if isinstance(msg, str) and _RATE_LIMIT.search(msg) else row["status"]
                    break
    if issue:
        rec["source_issue"] = issue
        if issue == "rate_limited":
            rec["rate_limited"] = True          # saved-run compatibility


def _run_batch(client, cfg, batch, run_input, n, total, out, board="linkedin", origin="cli", started=None, charge_limit=None, attempt_id=None):
    c = settings(cfg, board)
    entry = paid_actors.resolve(cfg, board)["entry"]
    rec = {"run_id": "", "when": datetime.now().isoformat(timespec="seconds"), "status": "NOT STARTED", "searches": [b["id"] for b in batch],
           "n_items": 0, "cost_usd": None, "error": "", "per_search": {}, "board": board,
           "origin": origin, "actor": c["actor"], "attempt_id": attempt_id, "batch_no": n}      # Health 4c: "app" = from the dashboard after its cost check
    items, run_obj, abort_failed, lost = [], None, False, False
    try:
        out(f"Starting run {n} of {total} ({len(batch)} searches) ...")
        build = {"build": c["build"]} if c.get("private_service") else {}
        if attempt_id:                         # a process can close after dispatch and before receiving or logging the receipt
            log = load_state("apify_log", {"runs": []})
            _put_row(log, {**rec, "start_unclear": True})
            save_state("apify_log", log)
        run_obj = client.start(c["actor"], run_input, c["max_spend_usd_per_run"] if charge_limit is None else charge_limit,
                               c["memory_mbytes"], c["timeout_seconds"], **build)
        if not (isinstance(run_obj, dict) and run_obj.get("id")):      # a started run with no id cannot be tracked or stopped (review #3)
            raise apify.ApifyError("Apify did not say which run it started, so it cannot be stopped from here: check the Runs page of your Apify account")
        rec["run_id"] = run_obj["id"]
        out(f"  run {run_obj['id']} started; waiting (this usually takes a few minutes) ...")
        save_state(ACTIVE, {"run_id": rec["run_id"], "since": rec["when"], "pid": os.getpid(), "board": board,      # AZ silent F3: which process runs it,
                            "searches": rec["searches"], "origin": origin, "actor": c["actor"],                    # so a later start can tell a closed program
                            "attempt_id": attempt_id, "batch_no": n,
                            "pstart": started(os.getpid()) if started else None})                                    # SAFETY3 N1: and when it started (reused numbers)
        run_obj = client.wait(run_obj["id"], c["timeout_seconds"] + 120, should_stop=stop_requested)
        rec["status"] = run_obj.get("status", "?")
        if rec["status"] != "SUCCEEDED":
            rec["error"] = f"run ended with status {rec['status']}" + (
                " - stopped by the spending cap or the time limit; the jobs found so far were kept" if rec["status"] in ("ABORTED", "TIMED-OUT") else "")
    except (KeyboardInterrupt, apify.Stopped):
        rec["user_stop"] = True
        rid = rec["run_id"]
        if not rid:
            rec["error"] = "stopped by you before the paid run started"
        else:
            accepted = client.abort(rid)
            try:
                status_after_stop = client.call("GET", f"/actor-runs/{rid}", params={"waitForFinish": 20}, timeout=25)["data"]
                run_obj = status_after_stop or run_obj
            except apify.ApifyError:
                pass
            status = run_obj.get("status")
            abort_failed = status not in apify.TERMINAL
            rec["status"] = STOP_UNCONFIRMED if abort_failed else status
            if status == "ABORTED":
                rec["error"] = "stopped by you; Apify confirmed cancellation"
            elif not abort_failed:
                rec["error"] = f"the Apify run had already ended ({status}) when you pressed Stop"
            elif accepted:
                rec["error"] = "Apify accepted Stop but has not confirmed the run ended; it may still be running and billed"
            else:
                rec["error"] = "Apify could not be told to stop the run; it may still be running and billed"
    except apify.LostContact as e:
        # AZ silent F1: contact was lost while the run was going. It is NOT aborted (that would bill a cut-short run); it carries its own spending
        # stop and time limit, and stays remembered (ACTIVE keeps its id) as maybe still going.
        rec["error"] = (str(e) + "; the run was not stopped and may still be going within its spending stop: see its jobs and cost on the Runs "
                        "page of your Apify account (run " + rec["run_id"] + ")")
        rec["status"], abort_failed, lost = "LOST CONTACT", True, True      # review 0350 #4: never "NOT STARTED", never a final cost
    except apify.ApifyError as e:
        rec["error"] = str(e)
        if not rec["run_id"] and (getattr(e, "status", None) is None or e.status >= 500):
            rec["start_unclear"] = True            # N1: the start may have reached Apify with the answer lost (no answer, no run id, a 5xx): only a 4xx is a clear refusal
        rec["no_credit"] = isinstance(e, apify.NoCredit)
        if rec["run_id"] and not client.abort(rec["run_id"]):
            # the same words as the Stop path, and the run stays remembered (ACTIVE keeps its run_id) so the next start can say it may still be billed
            rec["error"] += "; Apify could not be told to stop the run: it may still be running and billed (run " + rec["run_id"] + ")"
            abort_failed = True
    cost_known = rec["status"] != STOP_UNCONFIRMED
    if cost_known and rec["run_id"] and not (isinstance(run_obj, dict) and run_obj.get("status") in apify.TERMINAL):
        try:       # AZ silent F1: the run as Apify sees it now, for its dataset and its cost so far (the start answer's usage is about 0)
            run_obj = client.call("GET", f"/actor-runs/{rec['run_id']}")["data"] or run_obj
        except apify.ApifyError:
            cost_known = False       # unknown, never 0: "Nothing was spent" must not follow from a cost that could not be read
    still_going = lost and not (isinstance(run_obj, dict) and run_obj.get("status") in apify.TERMINAL)
    if lost and not still_going:     # it ended while contact was lost: its own status and final cost, and nothing is left to settle
        rec["status"] = run_obj["status"]
        rec["error"] = rec["error"].split("; the run was not stopped")[0] + "; it ended meanwhile, and its jobs and cost were read"
        abort_failed = False
    if run_obj and run_obj.get("defaultDatasetId"):
        rec["dataset_id"] = run_obj["defaultDatasetId"]
        try:
            items = _fetch_items(client, run_obj["defaultDatasetId"])      # also after a failed or capped run: it was billed
        except apify.ApifyError as e:
            some = "some " if isinstance(e, apify.PartialDataset) else ""
            _add_error(rec, some + "results could not be fetched: " + str(e) + OWED)
            rec["items_pending"] = True                             # AZ silent F2: fetched again at the next start (recover)
            if isinstance(e, apify.PartialDataset):
                items = e.rows
                out(f"  Kept {len(items):,} records from completed dataset pages. The rest are pending.")
    if run_obj and cost_known and run_obj.get("status") not in apify.TERMINAL:      # only terminal receipts report final charges
        so_far = run_obj.get("usageTotalUsd")
        rec["cost_so_far_usd"] = so_far
        if isinstance(so_far, (int, float)):
            rec["error"] += f" (${so_far:.2f} so far)"      # its marker stays: recover() fetches all its jobs and its cost once it has ended
    elif run_obj and cost_known:
        _record_terminal_charge(rec, run_obj)
    _read_source_issue(rec, client, run_obj)
    _keep_items(rec, items, entry, batch)
    if rec.get("without_body"):
        out("  " + i18n.t("li.results.without_body", i18n.language(cfg), n=rec["without_body"]))
    if note := source_issue_message(rec):
        if not rec["n_items"] and not rec.get("error"):
            rec["error"] = note
        out("  " + note)
    if rec.get("user_stop") and rec["status"] == "ABORTED" and rec.get("dataset_id") and not rec.get("items_pending"):
        rec["error"] += " and the jobs found so far were kept"
    log = load_state("apify_log", {"runs": []})
    _put_row(log, rec)
    save_state("apify_log", log)
    if rec.get("charge_pending_since") is not None:
        out(CHARGE_PENDING)
        settled = _refresh_charge(rec, client, wait=True)
        if not settled:
            polite.wait_for(5.0)
            settled = _refresh_charge(rec, client)
        if settled:
            log = load_state("apify_log", {"runs": []})
            _put_row(log, rec)
            save_state("apify_log", log)
    if not abort_failed:
        save_state(ACTIVE, {})
    charge = (f"${charge_amount(rec['cost_usd'], 4)}" if rec["cost_usd"] is not None else
              "pending" if rec.get("charge_pending_since") is not None else "unknown")
    out(f"  {rec['status']}: {rec['n_items']} jobs, cost {charge}"
        + (f". PROBLEM: {rec['error']}" if rec["error"] else ""))
    return rec


# ------------------------------------------- results owed and runs cut off (AZ silent F2, F3) ---

OWED = "; they are fetched again at the next search"
KEPT_DAYS = 7          # Apify keeps an unnamed run's results for 7 days (its storage retention), then they are gone


def _has_description(item):
    description = item.get("jobDescription")
    return isinstance(description, str) and bool(strip_html(description))


def _keep_items(rec, items, entry, batch, *, keep_larger=False):
    """The run's jobs, cleaned (no recruiter names or profile links), counted per search and saved as state\\apify_run_<id>.json."""
    saved, positions = [], {}
    linkedin_board = rec.get("board", "linkedin") == "linkedin"
    secondary = rec.get("board") in {"indeed", "glassdoor"}
    observed_on = None
    if rec.get("when"):
        try:
            observed_on = datetime.fromisoformat(rec["when"]).date()
        except (ValueError, TypeError):
            pass
    missing_descriptions = set()
    for it in items:
        if not isinstance(it, dict):
            continue
        d = paid_actors.read_item(entry, it, observed_on=observed_on) if entry else clean_item(it)
        if not (d and d.get("jobId")):
            continue
        if (secondary or rec.get("source_issue") or rec.get("rate_limited")) and not _has_description(d):
            missing_descriptions.add(d["jobId"])
            continue
        d["_search"] = attribute(it, batch)
        if not d["_search"] and entry and entry.get("private_service") and isinstance(it.get("searchKeyword"), str):
            d["_search"] = next((s["id"] for s in batch if _norm(s.get("query")) == _norm(it["searchKeyword"])), "")
        jid = _linkedin_listing_id(d) if linkedin_board else d["jobId"] if secondary else ""
        position = positions.get(jid) if jid else None
        if position is None:
            if jid:
                positions[jid] = len(saved)
            saved.append(d)
        elif not _has_description(saved[position]) and _has_description(d):
            saved[position] = d
    if keep_larger and len(saved) < (rec.get("n_items") or 0):
        return
    without_body = len(missing_descriptions.difference(positions))
    if without_body and secondary:
        rec["without_body"] = without_body
    else:
        rec.pop("without_body", None)
    from collections import Counter
    per = dict(Counter(d["_search"] or "(not attributed)" for d in saved))
    rec["n_items"], rec["per_search"] = len(saved), per
    if rec.get("run_id"):
        save_state(f"apify_run_{rec['run_id']}", {"items": saved})


def _put_row(log, rec):
    """Replace a recovered run in place and keep the latest attempt's receipts together."""
    runs = list(log.get("runs", []))
    rid, attempt, batch = rec.get("run_id"), rec.get("attempt_id"), rec.get("batch_no")
    at = None
    if attempt and batch:
        at = next((i for i, r in enumerate(runs) if isinstance(r, dict) and (r.get("attempt_id"), r.get("batch_no")) == (attempt, batch)), None)
    if at is None and rid:
        at = next((i for i, r in enumerate(runs) if isinstance(r, dict) and r.get("run_id") == rid), None)
    if at is None:
        runs.append(rec)
    else:
        runs[at] = rec                 # in its place: a run completed later does not become "the last run"
    latest = runs[-1]
    latest_attempt = latest.get("attempt_id") if isinstance(latest, dict) else None
    # Keep every receipt of the latest attempt, even if it produced more than 30 batches.
    current_batches = sum(isinstance(r, dict) and r.get("attempt_id") == latest_attempt for r in runs) if latest_attempt else 0
    log["runs"] = runs[-max(30, current_batches):]


def _pid_alive(pid):
    """Unknown here (the process check lives in the app layer: job_finder passes search_lock._alive): a marker is then taken to be in use."""
    return True


START_SLACK = 2.0      # seconds: two readings of one process's start time agree to within this (as search_lock.START_SLACK)
NOT_SETTLED = ("this run could not be settled from Job Finder ({why}), so its cost and jobs are not recorded here: see the Runs page of your "
               "Apify account")


def _marker_old(marker):
    """SAFETY3 N1: a marker older than Apify's 7 days. No paid run lasts that long (each has a time limit), and Apify no longer keeps its results."""
    try:
        return datetime.fromisoformat(str(marker.get("since"))) < datetime.now() - timedelta(days=KEPT_DAYS)
    except ValueError:
        return False


def _marker_in_use(marker, alive, started):
    """True while the program that wrote the marker is still running the run. SAFETY3 N1: a process number now held by a process that started at
    another time is a closed program whose number was reused (Windows reuses numbers quickly); an old marker is never in use."""
    pid = marker.get("pid")
    if not pid or _marker_old(marker) or not (alive or _pid_alive)(pid):
        return False
    then, now_ = marker.get("pstart"), (started(pid) if started else None)
    if isinstance(then, (int, float)) and isinstance(now_, (int, float)) and abs(then - now_) > START_SLACK:
        return False
    return True


def _give_up_marker(log, marker, rid, why, say):
    """SAFETY3 N1: a marker that can never be settled (Apify does not know the run, or 7 days passed with no ended answer) is written down with
    a plain note and cleared, so paid searches are not held back for good. Its cost stays unknown (never 0)."""
    rec = next((r for r in log.get("runs", []) if isinstance(r, dict) and r.get("run_id") == rid), None)
    if rec is None:
        rec = {"run_id": rid, "when": str(marker.get("since") or datetime.now().isoformat(timespec="seconds")), "status": "NOT SETTLED",
               "searches": list(marker.get("searches") or []), "n_items": 0, "cost_usd": None, "error": "", "per_search": {},
               "board": marker.get("board") or "linkedin", "origin": marker.get("origin") or "app",
               "attempt_id": marker.get("attempt_id"), "batch_no": marker.get("batch_no")}
    rec.pop("items_pending", None)
    _add_error(rec, NOT_SETTLED.format(why=why))
    _put_row(log, rec)
    save_state(ACTIVE, {})
    say(f"A paid run from before (run {rid}) could not be settled ({why}); see the Runs page of your Apify account for its cost and jobs.")


def _batch_of(ids):
    """The saved searches a run was made of, for telling which search found which job; a search deleted since is a bare id."""
    known = {s.get("id"): s for s in ((searches.load() or {}).get("searches") or []) if isinstance(s, dict)}
    return [known.get(i) or {"id": i, "query": "", "location": ""} for i in (ids or [])]


def _add_error(rec, text):
    rec["error"] = ((rec.get("error") or "").replace(OWED, "") + "; " if rec.get("error") else "") + text


def recover(cfg, client=None, out=print, alive=None, started=None):
    """AZ silent F2, F3: what a paid run still owes the person, settled at the start of a search. A run whose program was closed while it was going
    (state\\apify_active.json names it and its process is gone) is looked up: once Apify says it has ended, its status, cost and jobs are recorded
    (a row in apify_log, or F1's row completed) and the marker cleared; while it is still going it is left alone. Results whose download failed
    (rows with items_pending) are fetched again; after Apify's 7 days they are given up with a plain note. Returns the lines said.
    Nothing owed: no token is read and nothing is asked of Apify. Never from a development copy or a test run (the person's account), and not
    while paid searches are switched off (kept for when they are on). Only the token and the run or dataset id are sent.
    SAFETY3 N1: `started` (search_lock.process_start) tells a reused process number from the marker's own program; a marker Apify does not
    know (404), or one older than 7 days that cannot be looked up, is written down as not settled and cleared."""
    marker = load_state(ACTIVE, {}) or {}
    log = load_state("apify_log", {"runs": []}) or {"runs": []}
    rid = str(marker.get("run_id") or "")
    active_rid = rid if rid and _marker_in_use(marker, alive, started) else ""
    if active_rid:
        rid = ""                                      # its own program is still running it and will record it
    owed = [r for r in log.get("runs", []) if isinstance(r, dict) and r.get("items_pending") and r.get("dataset_id")]
    charges = [r for r in log.get("runs", []) if isinstance(r, dict) and r.get("run_id") and r["run_id"] != active_rid
               and r.get("charge_pending_since") is not None]
    if not (rid or owed or charges) or not paid_on(cfg):
        return []
    if client is None:
        if real_run_refusal():
            return []
        token = vault.load(VAULT_NAME)
        if not token:
            return []
        client = apify.Client(token)
    said = []

    def say(line):
        said.append(line)
        out(line)

    if rid:
        try:
            run_obj = client.call("GET", f"/actor-runs/{rid}").get("data") or {}
        except apify.ApifyError as e:
            run_obj = None
            if getattr(e, "status", None) == 404:
                _give_up_marker(log, marker, rid, "Apify does not know this run: it was deleted, or the token is of another account", say)
            elif _marker_old(marker):
                _give_up_marker(log, marker, rid, f"it still could not be looked up after {KEPT_DAYS} days: {e}", say)
            else:
                say(f"A paid run from before (run {rid}) could not be looked up ({e}); it is tried again at the next search.")
        if run_obj is not None and run_obj.get("status") not in apify.TERMINAL:
            say(f"A paid run from before (run {rid}) is still going at Apify within its spending stop; its cost and jobs are recorded when it has ended.")
        elif run_obj is not None:
            rec = next((r for r in log.get("runs", []) if isinstance(r, dict) and r.get("run_id") == rid), None)
            if rec is None:
                rec = {"run_id": rid, "when": str(marker.get("since") or datetime.now().isoformat(timespec="seconds")), "searches": list(marker.get("searches") or []),
                       "n_items": 0, "cost_usd": None, "error": "", "per_search": {}, "board": marker.get("board") or "linkedin",
                       "origin": marker.get("origin") or "app", "attempt_id": marker.get("attempt_id"), "batch_no": marker.get("batch_no")}
                _add_error(rec, "Job Finder was closed while this run was going; its cost and jobs were recorded at the next search")
            else:
                _add_error(rec, "looked up again at the next search")
            rec["status"] = run_obj.get("status")
            _record_terminal_charge(rec, run_obj)
            rec["actor"] = rec.get("actor") or marker.get("actor") or run_obj.get("actId")
            _read_source_issue(rec, client, run_obj)
            if run_obj.get("defaultDatasetId"):
                rec["dataset_id"], rec["items_pending"] = run_obj["defaultDatasetId"], True
                if rec not in owed:
                    owed.append(rec)
            _put_row(log, rec)
            save_state(ACTIVE, {})
            cost = (f"${charge_amount(rec['cost_usd'])}" if _receipt_cost(rec) is not None else
                    "pending" if rec.get("charge_pending_since") is not None else "not reported by Apify")
            say(f"A paid run from before (run {rid}) ended while Job Finder was closed: {rec['status']}, cost {cost}.")
    for rec in owed:
        board = rec.get("board") or "linkedin"
        entry = paid_actors.entry_for_actor(board, rec["actor"]) if rec.get("actor") else paid_actors.resolve(cfg, board)["entry"]
        try:
            items = _fetch_items(client, rec["dataset_id"])
        except apify.ApifyError as e:
            if isinstance(e, apify.PartialDataset):
                _keep_items(rec, e.rows, entry, _batch_of(rec.get("searches")), keep_larger=True)
            try:
                too_old = datetime.fromisoformat(str(rec.get("when"))) < datetime.now() - timedelta(days=KEPT_DAYS)
            except ValueError:
                too_old = False
            if too_old:
                rec.pop("items_pending", None)
                _add_error(rec, "Apify no longer keeps the results of this run (it keeps them 7 days), so its jobs could not be fetched")
                say(f"The jobs of paid run {rec.get('run_id')} could not be fetched and Apify no longer keeps them.")
            else:
                say(f"The jobs of paid run {rec.get('run_id')} could not be fetched yet ({e}); tried again at the next search.")
            continue
        _keep_items(rec, items, entry, _batch_of(rec.get("searches")))
        rec.pop("items_pending", None)
        rec["error"] = (rec.get("error") or "").replace(OWED, "; fetched at a later search")
        say(f"The jobs of paid run {rec.get('run_id')} were fetched: {rec['n_items']} jobs.")
    for rec in charges:
        if _refresh_charge(rec, client):
            say(f"Apify settled the charge for run {rec['run_id']}: ${charge_amount(rec['cost_usd'])}.")
    save_state("apify_log", log)
    return said


# ----------------------------------------------------- saved results as a source ---

def item_to_vacancy(it):
    jid = str(it["jobId"])
    board = it.get("_source")
    generic = board == generic_actor.GENERIC_SOURCE          # an Actor added by settings (SOURCE-PLUGINS-01): its own address and name, never LinkedIn's
    other = board in ("indeed", "glassdoor") or generic
    url = it.get("listingUrl", "") if other else f"https://www.linkedin.com/jobs/view/{jid}/"
    name = str(it.get("_label") or "Apify").strip()
    source = f"{name} search (Apify)" if generic else {"indeed": paid_actors.INDEED_SOURCE, "glassdoor": paid_actors.GLASSDOOR_SOURCE}.get(board, SOURCE)
    v = vacancy(it.get("jobTitle"), it.get("companyName"), it.get("location"), source, url, it.get("applyUrl", ""),
                it.get("publishedAt"), it.get("jobDescription"), it.get("contractType", ""), source_id=jid, remote=paid_actors.remote_flag(it))
    tag = f"{name} search: " if generic else {"indeed": "Indeed search: ", "glassdoor": "Glassdoor search: "}.get(board, TAG)
    v["found_by"].add(tag + (it.get("_search") or "(not attributed)"))
    if it.get("experienceLevel"):
        v["listed_seniority"] = it["experienceLevel"]
    if isinstance(it.get("sector"), str) and it["sector"].strip():
        v["listed_sector"] = it["sector"].strip()[:120]          # the board's own sector words for the employer (LEARN1): the job's industry when the profile names none
    return v


def window_cutoff(c, now=None):
    """The oldest run time whose results a search still reads: now minus keep_days. One search takes it once (job_finder puts it in
    ctx["paid_cutoff"]) and both apify_results and update_stats use it, so what is read and what is counted are the same runs."""
    return ((now or datetime.now()) - timedelta(days=settings({"linkedin_search": c}).get("keep_days", 14))).isoformat()


def apify_results(c, ctx):
    """Source for the normal search: jobs from saved runs (never starts a paid run)."""
    log = logged_runs()                           # Health 4c: never a benchmark or development run
    if not log:
        raise NotConfigured("optional, no runs yet - press 'check cost' on the dashboard (More menu; costs are shown first)")
    cutoff = (ctx or {}).get("paid_cutoff") or window_cutoff(c)
    res, seen, used = Result(), set(), 0
    for r in reversed(log):                         # newest run first: its copy of a job wins
        if r["when"] < cutoff or not r.get("n_items"):
            continue
        used += 1
        for it in load_state(f"apify_run_{r['run_id']}", {}).get("items", []):
            res.read += 1
            same = (it["_source"],) + tuple(_norm(it.get(k)) for k in ("companyName", "jobTitle", "location")) if it.get("_source") in ("indeed", "glassdoor", generic_actor.GENERIC_SOURCE) else None
            if it["jobId"] not in seen and (same is None or same not in seen):      # Indeed and Glassdoor repeat an advert under new ids: one per employer, title and city
                seen.add(it["jobId"])
                if same:
                    seen.add(same)
                res.jobs.append(item_to_vacancy(it))
    last = log[-1]
    res.note = f"{len(res.jobs)} jobs from {used} saved run(s); last run {last['when'][:16]}"
    if (issue := source_issue_message(last)) and issue != last.get("error"):
        res.problems.append("last run: " + issue)
    if last.get("error"):
        res.problems.append("last run: " + last["error"])
    return res


# ----------------------------------------------------- results per search + learning ---

MATCH = ("Excellent match", "Good match", "Potential match")


def update_stats(kept, now=None, keep_days=14, cutoff=None):
    """After a normal search: for every search, what its jobs became. Kept in state\\apify_stats.json.
    Every number counts the same window: the runs whose results are still kept (the last keep_days, as apify_results reads them).
    Discovered is what those runs fetched for the search; Kept, New, Duplicates and Matches are the kept jobs it found, so Kept is
    never above Discovered. A search with no run in the window has no row (Health audit D1, 30 Nov 2026: 'Discovered 9, Kept 89'
    was the latest run against two weeks of kept jobs, and rows of searches long gone stayed for ever)."""
    log = logged_runs()                           # Health 4c: never a benchmark or development run
    if not log:
        return {}
    stats = {k: v for k, v in load_state("apify_stats", {}).items() if k.startswith("_")}
    now = now or datetime.now().isoformat(timespec="seconds")
    cutoff = cutoff or (datetime.fromisoformat(now) - timedelta(days=keep_days)).isoformat()
    fresh, ids = {}, {}
    for r in log:                                   # chronological: last_run ends as the newest run that carried the search
        if r.get("when", "") < cutoff or not r.get("n_items"):
            continue
        # the run's saved items, the very list apify_results reads (not the run's own tally, which never named '(not attributed)')
        for it in load_state(f"apify_run_{r.get('run_id')}", {}).get("items", []):
            sid = it.get("_search") or "(not attributed)"
            s = fresh.setdefault(sid, {"discovered": 0, "last_run": "", "kept": 0, "new": 0, "matches": 0, "duplicates": 0})
            ids.setdefault(sid, set()).add(it.get("jobId"))       # one advert fetched again by a later run is one job (review of step 4)
            s["discovered"] = len(ids[sid])
            s["last_run"] = r["when"]
    titles = []
    for v in kept:
        mine = {f[len(TAG):] for f in v["found_by"] if f.startswith(TAG)}
        for sid in mine:
            s = fresh.setdefault(sid, {"discovered": 0, "last_run": "", "kept": 0, "new": 0, "matches": 0, "duplicates": 0})
            s["kept"] += 1
            s["new"] += 1 if v.get("fresh", v["new"]) else 0
            s["matches"] += 1 if v["category"] in MATCH else 0
            s["duplicates"] += 1 if (v["found_by"] - {TAG + x for x in mine} or len(mine) > 1) else 0
        if mine and v["category"] in MATCH:
            titles.append({"title": v["title"], "employer": v["employer"], "score": v["score"]})
    stats.update(fresh)
    stats["_window_days"] = keep_days
    paid = [v for v in kept if any(f.startswith(TAG) for f in v["found_by"])]      # each job once, however many searches found it
    stats["_unique"] = {"matches": sum(1 for v in paid if v["category"] in MATCH),
                        "duplicates": sum(1 for v in paid if len(v["found_by"]) > 1),
                        "new": sum(1 for v in paid if v.get("fresh", v["new"]))}
    stats["_titles"] = sorted(titles, key=lambda t: -t["score"])[:25]
    stats["_updated"] = now
    save_state("apify_stats", stats)
    return stats


def suggestions(data, stats):
    """Suggestions only. Nothing is switched off, narrowed or removed because of them."""
    out, by = [], {s["id"]: s for s in (data or {}).get("searches", [])}
    for sid, s in stats.items():
        if sid.startswith("_") or sid not in by:
            continue
        name = searches.label(by[sid])
        if s["discovered"] >= 20 and s["matches"] == 0:
            out.append(f"{name} returned {s['discovered']} jobs and no match. Consider different wording - it stays on.")
        elif s["matches"] >= 2:
            out.append(f"{name} is productive: {s['matches']} matches from {s['discovered']} jobs.")
    covered = " ".join(x.lower() for c in (data or {}).get("categories", {}).values() for x in c["titles"])
    for t in (stats.get("_titles") or [])[:12]:
        words = [w for w in re.findall(r"[a-z]{3,}", t["title"].lower()) if w not in ("and", "the", "for", "emea", "europe")]
        if words and sum(1 for w in words if w in covered) < len(words) / 2:
            out.append(f"A match was titled '{t['title']}' ({t['employer']}) - consider adding similar titles to a category.")
    return out[:8]


def suggestion_actions(data, stats):
    """The suggestions with what you can do about each (18 Nov 2026): [{text, id, action}]. A search that returned jobs and
    no match gets 'off' (a Switch it off button, with undo); a match whose title the categories do not cover gets 'titles'
    (opens the job titles on the settings page). A productive search is no longer a suggestion: it is a chip in the table.
    Nothing is ever applied by itself."""
    out, by = [], {s["id"]: s for s in (data or {}).get("searches", [])}
    for sid, s in stats.items():
        if sid.startswith("_") or sid not in by:
            continue
        if s["discovered"] >= 20 and s["matches"] == 0 and by[sid].get("enabled"):
            name = searches.label(by[sid])
            out.append({"text": f"{name} returned {s['discovered']} jobs and no match.", "id": sid, "action": "off"})
    covered = " ".join(x.lower() for c in (data or {}).get("categories", {}).values() for x in c["titles"])
    for t in (stats.get("_titles") or [])[:12]:
        words = [w for w in re.findall(r"[a-z]{3,}", t["title"].lower()) if w not in ("and", "the", "for", "emea", "europe")]
        if words and sum(1 for w in words if w in covered) < len(words) / 2:
            out.append({"text": f"A match was titled '{t['title']}' ({t['employer']}): similar titles are not in a category.", "id": "", "action": "titles"})
    return out[:8]


def panel_data():
    """Everything the dashboard section shows."""
    data = searches.load()
    log = logged_runs()                           # Health 4c: never a benchmark or development run
    stats = load_state("apify_stats", {})
    return {"data": data, "log": log, "stats": stats, "suggestions": suggestions(data, stats),
            "suggestion_actions": suggestion_actions(data, stats)}
