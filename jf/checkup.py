"""More > Check everything (logging, second batch item 7): one press checks what Job Finder depends on and answers in
plain words - your files, disk space, the CV, Gmail, Apify (free: it only asks Apify whose token it is, nothing is
started or spent), the local AI, the scheduled searches, three free job sources (one small request each) and the
problems noted in the last day. Nothing is written except one small test file in state\\, removed at once."""
import json
import shutil
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from jf.core import errlog

OK, WARN, BAD = "ok", "warn", "bad"


def _item(name, state, text):
    return {"name": name, "state": state, "text": text}


def _registry():
    """packs/health_checks.json: [{id, applies, fix}]; [] when missing or damaged (then every check runs and no fix button is offered)."""
    try:
        d = json.loads((Path(__file__).resolve().parent.parent / "packs" / "health_checks.json").read_text(encoding="utf-8-sig"))
        return [c for c in d.get("checks", []) if isinstance(c, dict) and c.get("id")]
    except (OSError, ValueError, AttributeError):
        return []


# the rules a registry entry may name: does this check apply to this profile (S52.1: nobody is told a service they never chose is not connected)
RULES = {"always": lambda cfg: True,
         "mail_chosen": lambda cfg: (cfg.get("mail") or {}).get("provider") == "gmail",
         "paid_chosen": lambda cfg: bool((cfg.get("features") or {}).get("linkedin") or (cfg.get("features") or {}).get("paid_sources")),
         "ai_local_chosen": lambda cfg: (cfg.get("ollama") or {}).get("enabled") is not False and bool((cfg.get("ollama") or {}).get("url"))}


FILE_WORDS = {"config.json": "Your settings", "employers.json": "Employers to watch", "history.json": "Your search history",
              "marks.json": "Your saved and rejected jobs", "learned.json": "What Job Finder has learned", "searches.json": "Your searches"}


def files(base):
    out = []
    for name, needed in (("config.json", True), ("employers.json", False), ("history.json", False), ("marks.json", False),
                         ("learned.json", False), ("searches.json", False)):
        p = base / name
        if not p.exists():
            out.append(_item(FILE_WORDS[name], BAD if needed else OK, "missing - Job Finder cannot search without it" if needed
                             else "not made yet (normal until it is first needed)"))
            continue
        try:
            json.loads(p.read_text(encoding="utf-8-sig"))
            out.append(_item(FILE_WORDS[name], OK, "readable"))
        except (OSError, ValueError) as e:
            out.append(_item(FILE_WORDS[name], BAD, "cannot be read - the last good copies are in the backups folder"))
    return [_item("Your files", BAD if any(x["state"] == BAD for x in out) else OK,
                  "; ".join(f"{x['name']} {x['text']}" for x in out if x["state"] != OK) or f"all {len(out)} readable")]


def disk(base):
    try:
        free = shutil.disk_usage(base).free / 1e9
    except OSError as e:
        return _item("Disk space", WARN, f"could not be read ({type(e).__name__})")
    state = BAD if free < 0.2 else WARN if free < 1 else OK
    return _item("Disk space", state, f"{free:,.1f} GB free" + (" - free some space, or searches may fail" if state != OK else ""))


def state_folder(base):
    p = base / "state" / "check-everything.tmp"
    try:
        p.parent.mkdir(exist_ok=True)
        p.write_text("x", encoding="utf-8")
        p.unlink()
        return _item("Working folder (state)", OK, "can be written")
    except OSError as e:
        return _item("Working folder (state)", BAD, f"cannot be written ({type(e).__name__}: {str(e)[:120]}) - searches cannot save")


def cv(cfg):
    from .matching import read_cv
    try:
        text, name, note = read_cv(cfg)
    except Exception as e:      # noqa: BLE001 - any fault here is the answer
        return _item("Your CV", BAD, f"could not be read ({type(e).__name__})")
    return _item("Your CV", OK if text else WARN, note if text else (note or "no CV has been added yet") + ". Add one in Settings > Your CVs. Until then jobs are matched on what you wrote in What I'm looking for.")


def contacts(info=None):
    """Your LinkedIn contacts (the setup wizard's LinkedIn step, ONBOARD). Skipped there = a visible reminder here; never added and never skipped = a plain 'not added' that is not a fault."""
    info = info or {}      # {"count", "skipped"}: handed in by the web layer, which owns the contacts file code (this module sits below it)
    if info.get("count"):
        return _item("Your LinkedIn contacts", OK, f"{info['count']} contacts read from your LinkedIn file")
    if info.get("skipped"):
        return _item("Your LinkedIn contacts", WARN, "not added. Jobs cannot show who you know at a company, and the Recruiters page cannot list the recruiters among your contacts. Add your LinkedIn file in Settings > Your data.")
    return _item("Your LinkedIn contacts", OK, "not added yet (optional). Add your LinkedIn file in Settings > Your data to see who you know at a company.")


def gmail():
    from .setup.connect import connect_gmail
    r = connect_gmail("test")
    lines = (r.get("text") or "").strip().splitlines()
    # the test's first line is the answer ("It works: 57 alert emails found ..."); the job titles after it are not needed
    text = (lines[0].strip() if r.get("ok") and lines else " ".join(x.strip() for x in lines))[:240] or "no answer"
    return _item("Gmail (job alerts and job e-mails)", OK if r.get("ok") else WARN,
                 text + ("" if r.get("ok") or "Settings" in text else " - connect it in Settings > 5. Connections"))


def paid_service(cfg, info=None):
    """Job Finder's own paid search (the Apify step of the wizard). Local only: no call to Apify here (the 'paid' check below is the one that tests the key).
    Skipped in the wizard and never chosen = a visible reminder; never offered = a plain 'not set up' that is not a fault."""
    info = info or {}      # {"words", "skipped"}: handed in by the web layer (the words and the wizard note live above this module)
    w = info.get("words") or {}
    from . import paid_rule
    from .paid_service import mode
    if "linkedin" in paid_rule.SITES and mode(cfg) == "service":
        return _item("Paid search", OK, w.get("health_set", ""))
    if any(paid_rule.on(cfg, board) for board in paid_rule.SITES):
        return _item("Paid search", OK, w.get("health_tools", ""))      # a tested key and paid runs on: paid searches do run, through the tested tools
    return _item("Paid search", WARN if info.get("skipped") else OK, w.get("health_not_set", ""))


def apify():
    from .setup.connect import connect_apify
    r = connect_apify("test")
    text = " ".join((r.get("text") or "").split())[:240] or "no answer"
    return _item("Apify (paid LinkedIn searches; nothing is spent by this check)", OK if r.get("ok") else WARN,
                 text + ("" if r.get("ok") or "Settings" in text else " - connect it in Settings > 5. Connections"))


def local_ai(cfg):
    import requests
    from .matching import ai_cause, ai_fix
    c = cfg.get("ollama") or {}
    if c.get("enabled") is False:
        return _item("Local AI", WARN, "switched off in your settings - jobs are matched without the AI reading them")
    url = (c.get("url") or "").rstrip("/")
    try:
        r = requests.get(url + "/api/tags", timeout=4)
        r.raise_for_status()
        models = [m.get("name") for m in r.json().get("models", [])]
    except Exception as e:      # noqa: BLE001
        return _item("Local AI", WARN, ai_cause(e, url) + " - searches still work, without the AI reading. " + ai_fix(e))
    model = c.get("model", "")
    if model not in models:
        return _item("Local AI", WARN, f"running, but the model '{model}' is not installed (installed: {', '.join(models[:5]) or 'none'}). "
                     + ai_fix(None, model))
    return _item("Local AI", OK, f"running, with {model}")


RECENT_HOURS = 36        # a timed run this recent counts as 'still running on a timer' (twice daily, or once daily with a late start)


def _recent(at, now=None):
    """True when `at` ('YYYY-MM-DD HH:MM', jf/morning.last_run) is within RECENT_HOURS of now."""
    from datetime import datetime, timedelta
    try:
        when = datetime.strptime(str(at or ""), "%Y-%m-%d %H:%M")
    except ValueError:
        return False
    now = now or datetime.now()
    return timedelta(0) <= now - when <= timedelta(hours=RECENT_HOURS)


def scheduled(timer_status=None, scheduled_last=None):
    """timer_status() is the in-app timer's state ({'enabled': ..., 'times': [...], 'last_run': ...}, jf/schedule_timer.py, D-34: timed searches run only while
    Job Finder is open) and scheduled_last() the newest scheduled run: both come from higher layers (jf/web/server.py), so the dashboard passes them in
    (R.2 M3). Without them the check says it was not asked. Nothing here asks Windows Task Scheduler."""
    if timer_status is None:
        return _item("Free searches on their own", WARN, "not checked here")
    s = timer_status() or {}
    last = (scheduled_last() if scheduled_last else None) or {}
    if not s.get("enabled"):
        if _recent(last.get("at")):        # Health audit D11 (traced 30 Nov 2026): an older install's Windows task still runs `--scheduled` while the in-app timer is off
            return _item("Free searches on their own", BAD if last.get("ok") is False else OK,
                         f"switched off in Job Finder, but a timed search still ran at {last.get('at')} ({last.get('result', '')}); an older Windows timed task "
                         f"may still be running it, see Settings > Reminders"[:240])
        return _item("Free searches on their own", WARN, "switched off - switch them on in Settings > Reminders (they run only while Job Finder is open)")
    if last and last.get("ok") is False:
        return _item("Free searches on their own", BAD, f"on, but the last run failed ({last.get('at', '')}: {last.get('result', '')})"[:240])
    times = ", ".join(s.get("times") or [])
    return _item("Free searches on their own", OK, "on, only while Job Finder is open" + (f" ({times})" if times else "")
                 + (f"; last run {last.get('at')}: {last.get('result')}" if last.get("at") else ""))


# One cheap, keyless address per source that has one, asked with no search words at all. Which of them are tried comes from the
# country packs of the places the user searches (packs/countries/<cc>.json "sources"), so nobody is probed for a country they do not use.
def _pack_probes():
    """{source key: (label, address, params)} for every source in packs/sources.json that has a `probe` ({"path", "params"}: no search words, S52.2); {} when the pack cannot be read."""
    try:
        d = json.loads((Path(__file__).resolve().parent.parent / "packs" / "sources.json").read_text(encoding="utf-8-sig"))
        return {s["key"]: (s.get("label") or s["key"], s["probe"]["path"], dict(s["probe"].get("params") or {}))
                for s in d.get("sources", []) if isinstance(s, dict) and s.get("key") and isinstance(s.get("probe"), dict) and s["probe"].get("path")}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def sources(employers, cfg=None):
    from jf import polite
    from jf.profile import countries
    from .core import short_err
    from jf.profile.geo import Geo
    codes = set()
    try:
        codes = {countries.code(c) for c in getattr(Geo(cfg or {}), "countries", [])} - {""}
    except Exception as e:      # noqa: BLE001 - no places yet: then only the user's own watched employers are probed
        errlog.warn("checkup.sources", e, "The program carried on with a default.")
        pass
    known, keys = _pack_probes(), []
    for cc in sorted(codes):
        keys += [k for k in ((countries.get(cc) or {}).get("sources") or []) if k in known and k not in keys]
    probes = [known[k] for k in keys]
    from jf.sources import ats as _ats      # the invented example boards of a new profile are not a source to check (jf-res15 R41-2)
    example = _ats.shipped_example()
    board = next((b for b in ((employers.get("career_sites") or {}).get("greenhouse") or []) if ("greenhouse", str(b)) not in example), "")
    if board:
        probes.append((f"Greenhouse ({board})", f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs", {}))
    if not probes:
        return _item("Job sources", OK, "none to check yet (add a place and an employer to watch)")
    out = []
    for name, url, params in probes:
        try:
            polite.get_json(url, params=params, timeout=12)      # honest User-Agent, paced, and no request while a host is cooling down
            out.append((name, None))
        except Exception as e:      # noqa: BLE001
            out.append((name, short_err(e)))
    bad = [f"{n}: {err}" for n, err in out if err]
    return _item(f"Job sources (a sample of {len(out)})", OK if not bad else WARN if len(bad) < len(out) else BAD,
                 f"{len(out) - len(bad)} of {len(out)} answer" + (" - " + "; ".join(bad) if bad else "")
                 + (" (if all fail, check the internet connection)" if len(bad) == len(out) else ""))


def backups(backup_state=None, now=None):
    """S52 Backups: the newest good backup must be younger than twice the interval the person chose (30 days when automatic backup is off). `backup_state()` comes from a higher
    layer (jf/web/api/settings.py: jf.backup.every_hours and jf.data.restore.find_backups) -> {"hours": h, "made": "2026-11-17T07:03" or None}."""
    from datetime import datetime
    name = "Backups"
    s = (backup_state() if backup_state else None)
    if s is None:
        return _item(name, WARN, "could not be checked here")
    hours = float(s.get("hours") or 0)
    limit = 2 * hours if hours else 30 * 24
    made = s.get("made")
    if not made:
        return _item(name, WARN, "no backup yet" + ("" if hours else " (automatic backup is off)"))
    try:
        age = ((now or datetime.now()) - datetime.fromisoformat(str(made)[:19])).total_seconds() / 3600
    except ValueError:
        return _item(name, WARN, "the date of the last backup could not be read")
    days = int(age // 24)
    when = "today" if age < 24 else f"{days} day{'s' if days != 1 else ''} ago"
    return _item(name, OK if age <= limit else WARN, f"last backup {when}" + ("" if hours else " (automatic backup is off)"))


def stored_secrets():
    """The values stored in the PC's vault for the keys Job Finder keeps; never raises."""
    from jf.core import known_secrets      # audit 11 H3: the names this used to ask for ("" and "apify") are not the names the keys are stored under
    return known_secrets.known_secrets()


def problems():
    n = len(errlog.errors_since(24))
    return _item("Problems noted in the last day", OK if not n else WARN,
                 "none" if not n else f"{n} - see Health > Diagnostics and history")


def repair_actions(items, registry=None):
    """Use current repair links even when showing a previously saved check."""
    reg = {entry["id"]: entry for entry in _registry()} if registry is None else registry
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        item = {key: value for key, value in item.items() if key != "fix"}
        fix = (reg.get(item.get("id")) or {}).get("fix")
        if fix and item.get("state") != OK:
            item["fix"] = {key: fix.get(key, "") for key in ("action", "target", "label")}
        out.append(item)
    return out


def run(base, cfg, employers, timer_status=None, scheduled_last=None, backup_state=None, setup_info=None):
    """Every check, side by side; returns {"items": [...], "summary": one plain line}. The last two are passed in by the dashboard (see scheduled())."""
    jobs = {"files": lambda: files(base), "disk": lambda: disk(base), "folder": lambda: state_folder(base), "backups": lambda: backups(backup_state), "cv": lambda: cv(cfg), "contacts": lambda: contacts((setup_info or {}).get("contacts")), "paid_service": lambda: paid_service(cfg, (setup_info or {}).get("paid_service")), "mail": gmail, "paid": apify,
            "ai_local": lambda: local_ai(cfg), "timed": lambda: scheduled(timer_status, scheduled_last), "source": lambda: sources(employers, cfg), "problems": problems}
    reg = {c["id"]: c for c in _registry()}
    jobs = {k: fn for k, fn in jobs.items() if RULES.get((reg.get(k) or {}).get("applies", "always"), RULES["always"])(cfg or {})}

    def safe(fn):
        try:
            r = fn()
            return r if isinstance(r, list) else [r]
        except Exception as e:      # noqa: BLE001 - one check failing must not hide the others
            errlog.warn("Check everything: one of the checks", e)
            return [_item("A check", WARN, f"could not be done ({type(e).__name__}: {str(e)[:120]})")]
    with ThreadPoolExecutor(len(jobs)) as pool:
        parts = list(pool.map(safe, jobs.values()))
    items = []
    for key, part in zip(jobs, parts):
        for x in part:
            x["id"] = key if x["name"] != "A check" else "check"
            items.append(x)
    items = repair_actions(items, reg)
    bad = [x["name"] for x in items if x["state"] == BAD]
    warn = [x["name"] for x in items if x["state"] == WARN]
    summary = ("Everything checked is working." if not bad and not warn else
               (f"{len(bad)} need{'s' if len(bad) == 1 else ''} fixing: {', '.join(bad)}. " if bad else "")
               + (f"{len(warn)} to look at: {', '.join(warn)}." if warn else ""))
    return {"items": items, "summary": summary.strip()}
