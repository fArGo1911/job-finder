"""The in-app timer for timed free searches (D-34): they run ONLY while Job Finder is open, at the times in config.json `schedule` {enabled, times["HH:MM"], last_run, asked}. Nothing is
preset for a profile. A time that passes while Job Finder is open starts the search; a time that passed while it was closed is asked about once ('Run it now?'), never run silently.
This module is the rule only (pure, with the clock passed in); the dashboard server's loop calls due() and starts the search with the Run button's runner. It never touches Windows Task
Scheduler (D-71: the owner's own task is never touched)."""
import copy
import re
from datetime import datetime, timedelta

MAX_TIMES = 4
LATE_MINUTES = 10        # B3a (audit 20): a time seen more than this long after it fell is asked about, never started unasked (sleep, a busy PC)
_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def _section(cfg):
    s = (cfg or {}).get("schedule") if isinstance(cfg, dict) else None
    return s if isinstance(s, dict) else {}


def times_of(cfg):
    """The valid 'HH:MM' times in order, no duplicates, at most four; [] when none (nothing is preset)."""
    raw = _section(cfg).get("times")
    raw = raw if isinstance(raw, list) else []
    return sorted({t for t in raw if isinstance(t, str) and _HHMM.match(t)})[:MAX_TIMES]


def enabled(cfg):
    return _section(cfg).get("enabled") is True and bool(times_of(cfg))


def set_enabled(cfg, on, times=None):
    """-> a new cfg. Switching on needs at least one time (given now or kept from before); switching off keeps the times."""
    new = copy.deepcopy(cfg or {})
    s = dict(_section(new))
    if times is not None:
        s["times"] = [t for t in times if isinstance(t, str) and _HHMM.match(t)][:MAX_TIMES]
    if on and not times_of({"schedule": s}):
        raise ValueError("Choose at least one time, like 07:00.")
    s["enabled"] = bool(on)
    new["schedule"] = s
    return new


def _stamp(cfg, key, now):
    new = copy.deepcopy(cfg or {})
    s = dict(_section(new))
    s[key] = now.isoformat(timespec="seconds")
    new["schedule"] = s
    return new


def mark_run(cfg, now):
    return _stamp(cfg, "last_run", now)


def mark_asked(cfg, now):
    return _stamp(cfg, "asked", now)


def _when(text):
    try:
        return datetime.fromisoformat(str(text))
    except (TypeError, ValueError):
        return None


def latest_slot(cfg, now):
    """The most recent scheduled moment at or before `now` (today's, else yesterday's last), or None."""
    ts = times_of(cfg)
    if not ts:
        return None
    for day in (now.date(), (now - timedelta(days=1)).date()):
        slots = [datetime(day.year, day.month, day.day, int(t[:2]), int(t[3:])) for t in ts]
        past = [s for s in slots if s <= now]
        if past:
            return max(past)
    return None


def due(cfg, now, opened_at, running):
    """-> 'run' (a time passed while Job Finder was open and nothing has run for it), 'ask' (it passed while Job Finder was closed: ask once), or None."""
    if not enabled(cfg) or running:
        return None
    slot = latest_slot(cfg, now)
    if slot is None:
        return None
    s = _section(cfg)
    last, asked = _when(s.get("last_run")), _when(s.get("asked"))
    if last is not None and last > now:      # B3c: a stamp from the future (a clock set wrong once, a restored config) counts for nothing
        last = None
    if asked is not None and asked > now:
        asked = None
    if last is not None and last >= slot:
        return None
    if slot >= opened_at and now - slot <= timedelta(minutes=LATE_MINUTES):
        return "run"
    if asked is not None and asked >= slot:
        return None
    return "ask"


# ------------------------------------------------------------------------------------------------ the loop body (the server calls tick() every ~30 s)
SEARCH_LABEL = "Timed free search"
SEARCH_ARGS = ["--scheduled"]            # the same free search, with its log and its notification, that the old Windows entry ran


def new_state(opened_at):
    """What the server keeps in memory while Job Finder is open: when it opened, and the one question waiting for an answer (the missed slot as ISO text, or None)."""
    return {"opened_at": opened_at, "ask": None, "busy_from": None}


def tick(state, cfg, now, running, start):
    """One look at the clock. `start(label, args)` is the Run button's runner (True when it started). -> a new cfg to save, or None. A missed time sets state['ask'] and starts nothing."""
    if running:                  # B3b: remember when a search began, whoever started it
        state["busy_from"] = state.get("busy_from") or now
        return None
    began, state["busy_from"] = state.get("busy_from"), None
    if began is not None:        # a search has just finished: a time that fell inside it is served by it
        slot = latest_slot(cfg, now)
        if slot is not None and slot >= began:
            state["ask"] = None
            return mark_run(cfg, now)
    d = due(cfg, now, state["opened_at"], running)
    if d == "run":
        state["ask"] = None
        return mark_run(cfg, now) if start(SEARCH_LABEL, SEARCH_ARGS) else None
    if d == "ask":
        slot = latest_slot(cfg, now)
        state["ask"] = slot.isoformat(timespec="seconds") if slot else None
        return None
    state["ask"] = None
    return None


def answer(state, cfg, now, run_now, start):
    """The person's answer to 'Run it now?': yes starts the search and counts it as run; no is remembered so the same missed time is not asked again. -> the new cfg."""
    state["ask"] = None
    if run_now and start(SEARCH_LABEL, SEARCH_ARGS):
        return mark_run(cfg, now)
    return mark_asked(cfg, now)
