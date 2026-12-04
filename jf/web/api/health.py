"""Problems Job Finder noted, the sites it watches, and the page's own script errors. (R.2 M6b: cut out of jf/web/server.py make_handler._post, same code.)"""

from datetime import datetime

from jf.profile import diagnostics
from jf.profile.state import load_state, save_state
from jf.web import server as S

KEEP_DISMISSED = 300


def kept():
    """state/health.json (S52, DATA-MODELS 0): {dismissed: [problem ids], last_check: {at, summary, items}}; a missing or damaged file reads as empty."""
    d = load_state("health", {})
    d = d if isinstance(d, dict) else {}
    ids = d.get("dismissed")
    return {"dismissed": [x for x in ids if isinstance(x, str)] if isinstance(ids, list) else [], "last_check": d.get("last_check") if isinstance(d.get("last_check"), dict) else None}


def keep_check(result):
    """Remember the newest Check everything answer, so another browser (or a reload) shows it."""
    d = kept()
    d["last_check"] = {"at": datetime.now().isoformat(timespec="seconds"), "summary": result.get("summary", ""), "items": result.get("items", [])}
    save_state("health", d)


# Statistics > Problems Job Finder noted (second batch item 5): read only
def problems(h, p, b, ctx):
    d = kept()
    check = d["last_check"]
    if check and isinstance(check.get("items"), list):
        from jf import checkup
        check = dict(check, items=checkup.repair_actions(check["items"]))
    return h.reply(200, {"entries": S.problem_entries(40), "paused": S.paused_sites(), "dismissed": d["dismissed"], "last_check": check,
                         "test_rows": S.errlog.test_entries()})      # Health step 15: entries Job Finder's own tests wrote, offered for removal


# Health step 15 (audit D0): the person pressed Remove them; only the entries they were shown go, and a copy of the file is kept first
def clean_test_rows(h, p, b, ctx):
    n = b.get("n")
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        return h.reply(400, {"ok": False, "code": "no_count"})
    try:
        r = S.errlog.remove_test_entries(expect=n)
    except OSError:
        return h.reply(200, {"ok": False, "code": "cannot_write"})
    return h.reply(200, dict(r, ok=not r.get("changed"), entries=S.problem_entries(40), test_rows=S.errlog.test_entries()))


# Copy details (S52 E8): one plain block for whoever is helping, scrubbed here so the page holds no words and no secrets (S52.12)
DETAILS_MAX = 4000


def copy_details(entry, cfg, profile_dir, home, version, windows, secrets=()):
    """Return a shareable diagnostic block with profile material, secrets and identifying details hidden."""
    import re
    kind = "warning" if entry.get("warning") else "problem"
    scrub = diagnostics.scrubber(cfg, secrets)
    body = chr(10).join([f"Job Finder {version}, Windows {windows}", f"{kind}, {scrub(entry.get('at')).replace('T', ' ')}",
                         scrub(entry.get("where")), "", scrub(entry.get("text")) or "(no detail)"])
    body = re.sub(r"(?i)\b(app_key|api_key|apikey|key|token|password)=[^\s&\"']+", lambda m: m.group(1) + "=<key>", body)
    for folder in sorted({str(profile_dir), str(home)}, key=len, reverse=True):
        for form in {folder, folder.replace("\\", "/")}:
            if form:
                body = re.sub(re.escape(form), "<your folder>", body, flags=re.I)
    body = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "<e-mail>", body)
    body = re.sub(r"\+?\d[\d ()./-]{7,}\d", lambda m: "<number>" if len(re.sub(r"\D", "", m.group(0))) >= 9 else m.group(0), body)   # audit 11 L5: a phone number
    for name in {str((cfg or {}).get("profile_name") or "").strip(), str(((cfg or {}).get("outreach") or {}).get("full_name") or "").strip()}:
        if len(name) >= 2:
            body = re.sub(re.escape(name), "<name>", body, flags=re.I)
    return body[:DETAILS_MAX]


def details(h, p, b, ctx):
    import platform
    from pathlib import Path
    try:
        cfg = S._cfg()
    except (OSError, ValueError):
        cfg = {}
    entry = {k: b.get(k) for k in ("at", "where", "text", "warning")} if isinstance(b, dict) else {}
    from jf import checkup
    from jf.polite import APP_VERSION
    return h.reply(200, {"ok": True, "text": copy_details(entry, cfg, S.paths.profile_dir(), Path.home(), APP_VERSION, platform.version(), checkup.stored_secrets())})


# Dismiss / Dismiss all / Show the dismissed (S52.10): kept in state/health.json, not in the browser
def dismiss(h, p, b, ctx):
    d = kept()
    if b.get("undo"):
        d["dismissed"] = []
    else:
        add = [x[:300] for x in (b.get("ids") or []) if isinstance(x, str)] if isinstance(b.get("ids"), list) else []
        d["dismissed"] = list(dict.fromkeys(d["dismissed"] + add))[-KEEP_DISMISSED:]
    save_state("health", d)
    return h.reply(200, {"ok": True, "dismissed": d["dismissed"]})


# a problem's 'Try again now': read that one site once (nothing is saved)
def site_retry(h, p, b, ctx):
    return h.reply(200, S.retry_site(b.get("site")))


# a problem's 'Stop watching this site' / 'Watch again' (employers.json paused_sites)
def site_pause(h, p, b, ctx):
    if ctx.runner.running():
        return h.reply(409, {"error": "A search is running: change the watch list when it has finished."})
    return h.reply(200, S.pause_site(b.get("site"), b.get("pause") is not False))


# logging fix 4: the page's own script errors, written to state\errors.log
def clienterror(h, p, b, ctx):
    if ctx.client_errors[0] < 200:            # a page stuck in a loop cannot fill the disk
        ctx.client_errors[0] += 1
        scrub = diagnostics.scrubber(S._safe_cfg() or {})
        f = lambda k, n=600: scrub(b.get(k))[:n]     # scrub first so a truncated CV line or password cannot slip through
        if b.get("kind") == "warning":    # second batch item 1: a failure the page carried on from
            S.errlog.warn(f"dashboard page: {f('message', 300)}", None,
                        detail=f"tab {f('tab', 40) or '-'}\n{f('stack', 3000)}".rstrip())
            return h.reply(200, {"ok": True})
        S.errlog.record("dashboard page (script error in the browser)",
                      detail=f"{f('message')}\nat {f('source', 200)} line {f('line', 12)}, column {f('col', 12)};"
                             f" tab {f('tab', 40) or '-'}\n{f('stack', 3000)}")
    return h.reply(200, {"ok": True})


# Health step 7: the "needs you" rows (jf/health_conditions.py) and their count, for the bell and Health: the local re-check only
def needs(h, p, b, ctx):
    from jf import health_conditions as hc
    from jf.web.api import settings
    cfg = S._safe_cfg() or {}         # no or a damaged config.json: the other conditions are still checked
    rows = hc.needs_you(hc.gather(cfg, backup_state=settings._backup_state, timed_on=S.schedule_timer.enabled(cfg)))
    from jf import health_actions as ha
    from jf.core.failures import SEP
    from jf.sources import registry
    rows = [r for r in rows if not (r["kind"] == "source_failing" and (ha.source_target(r["id"].split(":", 1)[1], cfg) or {}).get("off"))]   # switched off: the row goes now, not at the next search
    for r in rows:                    # step 8 part 2: a failing source offers only the buttons that work for it (a whole source: Switch it off)
        if r["kind"] == "source_failing":
            what = r["id"].split(":", 1)[1]
            r["acts"] = ha.source_actions(what, cfg)
            t = ha.source_target(what, cfg)
            if t and t["type"] != "source":
                r["args"]["name"] = t["name"]      # the name on the person's own list ('Gigs'), not the site's id in the log ('gigs')
            if not r["acts"]:
                source = what.split(SEP, 1)[0]
                r["acts"] = ["review_employers" if source == registry.reported_as("career_sites") else
                             "review_recruiters" if source == registry.reported_as("recruiters") else "open_connections"]
    return h.reply(200, {"rows": rows, "count": hc.count(rows)})


# Health step 8: a "needs you" row's buttons. Part 1, the import-file row: show the file, move it out of the folder, put it back
def act(h, p, b, ctx):
    from jf import health_actions as ha
    cfg = S._safe_cfg() or {}
    a = b.get("action")
    if a == "show_file":
        return h.reply(200, ha.show_file(cfg, b.get("file")))
    if a == "remove_file":
        return h.reply(200, ha.remove_file(cfg, b.get("file")))
    if a == "undo_remove":
        return h.reply(200, ha.undo_remove(cfg, b.get("undo")))
    if a == "open_folder":             # part 3, the disk-space row: the folder Job Finder keeps the person's files in
        return h.reply(200, ha.open_profile_folder())
    # part 2, the failing-source row: "what" is the row's search log key; a whole source is switched in config.json by the Statistics toggle
    toggle = lambda key, on: S.toggle_source(key, on)
    if a == "switch_off":
        return h.reply(200, ha.switch_off(cfg, b.get("what"), toggle=toggle))
    if a == "try_again":
        return h.reply(200, ha.try_again(cfg, b.get("what")))
    if a == "change_address":
        return h.reply(200, ha.change_address(cfg, b.get("what"), b.get("address")))
    if a == "undo_source":
        return h.reply(200, ha.undo_source(cfg, b.get("undo"), toggle=toggle))
    return h.reply(400, {"ok": False, "code": "unknown"})


ROUTES = {
    "/api/problems": problems,
    "/api/health/act": act,
    "/api/health/needs": needs,
    "/api/health/dismiss": dismiss,
    "/api/health/details": details,
    "/api/health/clean_test_rows": clean_test_rows,
    "/api/site/retry": site_retry,
    "/api/site/pause": site_pause,
    "/api/clienterror": clienterror,
}
PREFIXES = {}
