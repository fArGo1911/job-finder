"""The 'Search for me every day' card on the wizard's What happens next page (ONBOARD2 item 3, 30 Nov 2026).
It switches the existing in-app timer (jf/schedule_timer.py, config.json `schedule`) on or off with ONE time of day. That timer runs a free search only while Job Finder is
open (D-34); no Windows Task Scheduler entry is made (D-71), so there is nothing to confirm beyond the switch: it is reversible, and it is OFF until the person switches it on.
Routes (added to jf.setup_api.ROUTES):
  daily/get {}                  -> {ok, enabled, time, words}
  daily/set {on: bool, time}    -> {ok, enabled, time, words, undo} or {ok: false, code: bad_time, message, button}
The words are packs/wizard_copy.json block 'daily' (the Settings Reminders card has its own, from packs/timer_copy.json)."""
import json
import re

_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def _setup():
    from jf import setup_api          # imported when used: setup_api imports this module for its routes
    return setup_api


def _words():
    sa = _setup()
    return sa._copy_in_profile_language(json.loads(json.dumps(sa.wizard.load_copy())))["daily"]


def _answer(cfg):
    from jf import schedule_timer
    times = schedule_timer.times_of(cfg)
    return {"ok": True, "enabled": schedule_timer.enabled(cfg), "time": times[0] if times else "", "words": _words()}


def _get(b, svc):
    return _answer(_setup()._cfg(svc))


def _set(b, svc):
    from jf import schedule_timer
    sa = _setup()
    on, t =b.get("on") is True, b.get("time")
    if on and not (isinstance(t, str) and _HHMM.match(t)):
        w = _words()
        return {"ok": False, "code": "bad_time", "message": w["bad_time"], "button": "OK"}
    cfg = sa._cfg(svc)
    was = _answer(cfg)
    new = schedule_timer.set_enabled(cfg, on, [t] if on else None)       # switching off keeps the time, so switching on again offers it back
    sa._save(svc, lambda c: c.update(schedule=new["schedule"]))          # only the timer's own section is written
    r = _answer(new)
    r["undo"] = (r["words"]["state_on"].replace("{time}", r["time"]) if r["enabled"] else r["words"]["state_off"])
    r["was"] = {"enabled": was["enabled"], "time": was["time"]}
    return r


ROUTES = {"daily/get": _get, "daily/set": _set}
