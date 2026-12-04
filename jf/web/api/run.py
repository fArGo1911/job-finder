"""Starting, stopping and leaving: the run, the LinkedIn paid run, the paid switch, company look-up, quit, stop, restart. (R.2 M6b: cut out of jf/web/server.py make_handler._post, same code.)"""
import json
import os
import re
import secrets
from sys import float_info
import threading
import time

from jf.web import server as S


def li_paid_off(h, p, b, ctx):
    from jf.linkedin_search import PAID_OFF
    return h.reply(200 if p.endswith("plan") else 400, {"text": PAID_OFF, "nonce": "", "error": PAID_OFF})


def run(h, p, b, ctx):
    action = b.get("action")
    act = S.ACTIONS.get(action)
    if not act:
        return h.reply(400, {"error": "unknown action"})
    if S.files_changed():       # B6 (audit 20): the program files changed under the open page: a mix of old and new code must not start a search
        from jf import i18n
        return h.reply(409, {"error": i18n.t("dash.run.err_updated", S._profile_language())})
    label, args = act
    adjust = "adjustment" in b
    if adjust and action not in ("search", "search_noai"):
        from jf import i18n
        return h.reply(400, {"error": i18n.t("set.ns.err.invalid", S._profile_language())})
    if action in ("search", "search_noai"):
        from jf import i18n, named_searches as named
        data = named.load_or_default()
        sid = b.get("search_id") if "search_id" in b else named.active_id(data) if adjust or "active_id" in data else None
        if sid is not None or adjust:
            search = named.get(data, sid)
            if search is None or (adjust and data.get("_note")):
                return h.reply(400, {"error": i18n.t("set.ns.err.no_such_search", S._profile_language())})
            cfg = S._safe_cfg()
            change = None
            if adjust:
                try:
                    change = named.run_adjustment(cfg, search, b["adjustment"])
                except named.InvalidAdjustment as exc:
                    if str(exc) == "unchanged":
                        return h.reply(400, {"error": i18n.t("dash.adjust.unchanged", S._profile_language())})
                    keys = {"roles_missing": "set.ns.err.roles_missing", "places_missing": "set.ns.err.places_missing",
                            "unknown_place": "set.ns.err.unknown_place"}
                    return h.reply(400, {"error": i18n.t(keys.get(str(exc), "set.ns.err.invalid"), S._profile_language())})
            if (change is None or change["field"] != "cities") and named.unknown_places(cfg, search):
                return h.reply(400, {"error": i18n.t("set.ns.err.unknown_place", S._profile_language())})
            label, args = f"{label}: {search['name']}", [*args, f"--named-search={search['id']}"]
            if change is not None:
                args.append("--search-adjustment=" + json.dumps(change, ensure_ascii=False))
                label = i18n.t("dash.adjust.running", S._profile_language(), name=search["name"])
    started = ctx.runner.start(label, args)
    out = ctx.runner.status()
    if not started and ctx.runner.running():       # R128-2: a second press of a search button while one runs is answered, in the profile's language, not ignored
        from jf import i18n
        out = dict(out, refused=i18n.t("srv.a_search_is_already_running", i18n.language(S._safe_cfg())))
    return h.reply(200, out)


def _board(b):
    """The paid board the dialog was opened for: linkedin (the default), indeed or glassdoor. Anything else is refused (None)."""
    v = b.get("board", "linkedin")
    return v if v in ("linkedin", "indeed", "glassdoor") else None


def _plain_rows(text, lang):
    """R111-7: the searches that would run as plain rows (place: words). The plan number and the raw input stay in the log, never on the screen."""
    from jf import i18n
    rows = re.findall(r"(?m)^\s{2,}\S+\s+(.{24}) (.*)$", text.split("input that would be sent")[0])
    out = [i18n.t("li.plan.row", lang, place=a.strip(), query=q.strip()) for a, q in rows[:12]]
    more = re.search(r"\.\.\. and (\d+) more", text)
    if more:
        out.append(i18n.t("li.plan.more", lang, n=more.group(1)))
    return "\n".join(out)


def _without_internal_ids(text):
    """A refused or failed cost check shows the person what was said, never the plan code or a search's id (R-W5-5)."""
    keep = []
    for line in text.splitlines():
        if line.startswith("PLAN-ID ") or re.match(r"^\s{2,}\S+\s+.{24} ", line) or re.match(r"^Selected \d+ search", line):
            continue
        keep.append(line)
    return "\n".join(keep).strip()


def _paid_refusal_text(record, lang):
    from jf import i18n, linkedin_search

    fallback = i18n.t("li.plan.refused", lang)
    if not isinstance(record, dict):
        return fallback
    refusal = record.get("refusal")
    if refusal == "src.no_searches":
        return i18n.t("src.no_searches", lang)
    if refusal == "paid.run.linkedin_off":
        return i18n.t(refusal, lang) + ". " + i18n.t("paid.run.linkedin_off_where", lang) + ". " + fallback
    if refusal == "paid.run.invalid_cap":
        return i18n.t("li.plan.invalid_cap", lang) + ". " + fallback
    if refusal == "locations" and isinstance(record.get("skipped"), list):
        return "\n".join([*linkedin_search.location_notices(record["skipped"], lang), fallback])
    if refusal != "paid.run.setup_incomplete":
        return fallback
    reasons = record.get("reasons")
    estimate = record.get("estimate")
    if (not isinstance(reasons, list) or not reasons
            or any(not isinstance(reason, str) or reason not in linkedin_search.WIZARD_GATE_WORDS for reason in reasons)
            or not isinstance(estimate, dict)):
        return fallback
    most, cap, worst = (estimate.get(key) for key in ("most_usd", "cap_usd", "worst_usd"))
    if any(type(value) not in (int, float) or not 0 <= value <= float_info.max for value in (most, cap, worst)):
        return fallback
    why = "; ".join(linkedin_search.wizard_gate_words(reasons, "linkedin", lang))
    return "\n".join((
        i18n.t(refusal, lang, reasons=why) + ". " + fallback,
        i18n.t("li.plan.most", lang, most=f"{most:.2f}", cap=f"{cap:.2f}"),
        i18n.t("li.plan.list", lang, worst=f"{worst:.2f}"),
    ))


def _cost_detail(estimate):
    estimated, limit = estimate.get("worst_usd"), estimate.get("cap_usd")
    if (type(estimated) in (int, float) and 0 <= estimated <= float_info.max
            and type(limit) in (int, float) and 0 < limit <= float_info.max):
        return {"estimated_usd": estimated, "limit_usd": limit}
    return None


def _plan_feedback(cfg, selected, board, lang, spent):
    from jf import i18n, linkedin_search as ls

    eligible, skipped = ls.valid_search_locations(cfg, selected, board)
    issues = [{"id": row["id"], "place": row["place"], "notice": ls.location_notices([row], lang)[0]}
              for row in skipped if row.get("id") and row["reason"] in {"missing_country", "unsupported_country", "conflicting_country"}]
    gate = ls._wizard_gate_reasons(cfg, board)
    invalid_cap = bool(ls.cap_problem(cfg, board))
    estimate = ls.estimate(len(eligible), cfg, board, batches=len(ls.search_batches(eligible, cfg, board))) if eligible and not invalid_cap else {}
    blocking_cap = i18n.t("li.plan.invalid_cap", lang) if invalid_cap else ""
    if estimate and not gate:
        blocking_cap = ls.over_cap(cfg, estimate, spent) if 0 <= spent <= float_info.max else i18n.t("li.plan.press_limit_refused", lang)
    if blocking_cap and not invalid_cap and lang != i18n.REFERENCE:
        blocking_cap = i18n.t("li.plan.press_limit_refused", lang)
    repair = ["limit"] if gate or invalid_cap or blocking_cap else []
    # A metered private Actor has a verified ceiling but no verified price-list estimate.
    cost = None if ls.settings(cfg, board).get("private_service") else _cost_detail(estimate)
    return {"repair": repair, "places": issues, "cost": cost}, blocking_cap


def li_plan(h, p, b, ctx):
    from jf import i18n, linkedin_search as _lsm, paid_rule
    from jf.profile import vault as _vault

    with ctx.runner.lock:
        ctx.runner.nonce = ""  # Every cost check supersedes the last approval, including an early refusal.
        ctx.runner.cost_seq += 1
        serial = ctx.runner.cost_seq
    board = _board(b)
    if board is None:
        return h.reply(200, {"text": "That site cannot be searched with a paid search.", "nonce": ""})
    if ctx.runner.running():
        return h.reply(200, {"text": "Something is already running. Wait for it to finish.", "nonce": ""})
    lang = i18n.language(S._safe_cfg())
    if board not in paid_rule.SITES:
        return h.reply(200, {"text": i18n.t("paid.run.board_paused", lang), "nonce": ""})
    if not _vault.load(_lsm.VAULT_NAME):
        return h.reply(200, {"text": i18n.t("li.plan.no_token", lang), "nonce": "", "repair": ["key"]})
    if not S.paid_enabled():
        return h.reply(200, {"text": _lsm.PAID_OFF, "error": _lsm.PAID_OFF, "nonce": "", "repair": ["limit"]})
    if board != "linkedin":
        from jf import linkedin_search as _ls, search_menu as _sm
        why = _ls.wizard_gate(_sm._profile()[0], board)
        if why:
            return h.reply(200, {"text": "Paid " + board.title() + " searches cannot start: " + "; ".join(why) + ". Nothing was run and nothing was spent.", "nonce": "", "repair": ["limit"]})
    args = ["--linkedin-run", "enabled", "--dry-run"] + ([] if board == "linkedin" else ["--board", board])
    spent = 0.0 if b.get("first") is True else _lsm.press_spent()
    refusal = None
    if board == "linkedin" and lang != i18n.REFERENCE:
        code, text, refusal = ctx.runner.capture_paid_plan(args)
    else:
        code, text = ctx.runner.capture(args)
    if code != 0:
        from jf import search_menu, searches
        try:
            cfg, _ = search_menu._profile()
            feedback, _ = _plan_feedback(cfg, searches.enabled(searches.load() or {}), board, lang, spent)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            feedback = {}
        if board == "linkedin" and lang != i18n.REFERENCE:
            return h.reply(200, {"text": _paid_refusal_text(refusal, lang), "nonce": "", **feedback})
        if search_menu.NO_SEARCHES in text:         # R95-5: in the person's language, no file name
            return h.reply(200, {"text": i18n.t("src.no_searches", lang), "nonce": "", **feedback})
        return h.reply(200, {"text": _without_internal_ids(text)[-3000:], "nonce": "", **feedback})
    fingerprint = re.search(r"(?m)^PLAN-ID ([0-9a-f]{16})$", text)
    refused = {"text": i18n.t("li.plan.refused", lang), "nonce": ""}
    if not fingerprint:
        return h.reply(200, refused)
    plan_id = fingerprint.group(1)
    try:
        from jf import search_menu, searches
        cfg, cv = search_menu._profile()
        data = searches.ensure(cfg, cv)
        details = (cfg, searches.enabled(data), search_menu._excluded(),
                   data.get("settings", {}).get("title_excludes", []), board)
        if _lsm.plan_id(*details) != plan_id:
            return h.reply(200, refused)
        feedback, blocking_cap = _plan_feedback(cfg, details[1], board, lang, spent)
        if blocking_cap:
            return h.reply(200, {"text": blocking_cap, "nonce": "", **feedback})
        plain = _lsm.plain_plan(*details)
    except Exception:
        return h.reply(200, refused)
    nonce = secrets.token_hex(16)
    with ctx.runner.lock:
        if ctx.runner.running() or ctx.runner.cost_seq != serial:
            return h.reply(200, refused)
        if b.get("first") is True:
            _lsm.press_reset()                 # never for a refused plan or while a run is going
        ctx.runner.plan_id = plan_id
        ctx.runner.plan_board = board
        ctx.runner.nonce, ctx.runner.nonce_at = nonce, time.time()
    return h.reply(200, {"text": plain + "\n" + i18n.t("li.plan.unspent", lang) + "\n\n" + i18n.t("li.plan.detail", lang) + "\n" + _plain_rows(text, lang),
                         "nonce": nonce, **feedback})


def li_run(h, p, b, ctx):
    from jf import i18n, paid_rule

    if not S.paid_enabled():
        return li_paid_off(h, p, b, ctx)
    n = b.get("nonce")
    with ctx.runner.lock:
        if not (isinstance(n, str) and n and ctx.runner.nonce and ctx.runner.plan_id
                and secrets.compare_digest(n, ctx.runner.nonce) and time.time() - ctx.runner.nonce_at < S.NONCE_TTL):
            return h.reply(400, {"error": "check the cost first"})
        if ctx.runner.running() or ctx.runner.elsewhere():       # S8-07: the yes stays unused, and the page is told so
            return h.reply(409, {"error": "Another search is running. Nothing was spent. Check the cost again when it has finished."})
        ctx.runner.nonce = ""        # one use
        board = ctx.runner.plan_board
        if board not in paid_rule.SITES:
            return h.reply(400, {"error": i18n.t("paid.run.board_paused", S._profile_language())})
        plan_args = ["--plan-id", ctx.runner.plan_id] + ([] if board == "linkedin" else ["--board", board])
    if b.get("then_search"):     # Paid search first, then the full search
        ctx.runner.start("Paid search, step 1 of 2: paid LinkedIn searches", ["--linkedin-run", "enabled", "--yes", "--no-search"] + plan_args,
                     then=[("Paid search, step 2 of 2: full search with the local AI", S.ACTIONS["search"][1])])
    elif b.get("then_paid"):     # S8-16: Free sources unticked: the fetched paid jobs are assessed, no free source is asked
        step1 = "Paid search, step 1 of 2: paid LinkedIn searches" if board == "linkedin" else "Paid search, step 1 of 2: " + board.title() + " searches"       # a whole label, so label_words can say it in the profile's language
        ctx.runner.start(step1, ["--linkedin-run", "enabled", "--yes", "--no-search"] + plan_args,
                     then=[("Paid search, step 2 of 2: assess the paid results with the local AI", ["--paid-only"])])
    else:
        ctx.runner.start("LinkedIn searches (Apify)" if board == "linkedin" else board.title() + " searches (Apify)", ["--linkedin-run", "enabled", "--yes", "--no-search"] + plan_args)
    return h.reply(200, ctx.runner.status())


def li_place(h, p, b, ctx):
    from jf import i18n, paid_actors, searches
    from jf.core import safefile

    board = _board(b)
    place = " ".join(str(b.get("place") or "").split())[:100]
    lang = S._profile_language()
    invalid = {"error": i18n.t("li.plan.fix_place_invalid", lang)}
    if not board or not place:
        return h.reply(400, invalid)
    if ctx.runner.running() or ctx.runner.elsewhere():
        return h.reply(409, {"error": i18n.t("set.searches_busy", lang)})
    with S._WRITE_LOCK:
        data = searches.load() or {}
        enabled = searches.enabled(data)
        entry = paid_actors.resolve(S._safe_cfg(), board)["entry"]
        row = next((s for s in enabled if s.get("id") == b.get("id")), None)
        if not row or not paid_actors.location_issue(entry, row):
            return h.reply(400, invalid)
        corrected = dict(row, location=place, country="")
        if paid_actors.location_issue(entry, corrected):
            return h.reply(400, invalid)
        if any(s is not row and s.get("query") == row.get("query") and str(s.get("location") or "").casefold() == place.casefold() for s in enabled):
            return h.reply(400, {"error": i18n.t("lis.add_have", lang)})
        safefile.backup(searches.searches_file())
        row.update(location=place, country="", place_override=place)
        if row.get("origin") == "custom":
            row["geography"] = place
        searches.save(data)
    with ctx.runner.lock:
        ctx.runner.nonce = ""
        ctx.runner.cost_seq += 1
    return h.reply(200, {"ok": True})


# the Run bar's paid switch
def paid_toggle(h, p, b, ctx):
    if ctx.runner.running() or ctx.runner.elsewhere():
        return h.reply(409, {"error": "A search is running: switch paid searches when it has finished."})
    return h.reply(200, S.set_paid(b.get("on") is True, confirmed=b.get("confirmed") is True))


# Statistics > Company websites, 'Look up now': refused while any search runs
def companies_lookup(h, p, b, ctx):
    if ctx.runner.running() or ctx.runner.elsewhere():
        return h.reply(409, {"error": "A search is running: look up company websites when it has finished."})
    ctx.runner.start(S.ACTIONS["companies"][0], S.ACTIONS["companies"][1])
    return h.reply(200, ctx.runner.status())


def companies_switch(h, p, b, ctx):
    if ctx.runner.running() or ctx.runner.elsewhere():
        return h.reply(409, {"error": "A search is running: change this when it has finished."})
    return h.reply(200, S.set_company_sites(b.get("on") is True))


def quit(h, p, b, ctx):
    h.reply(200, {"ok": True})
    threading.Thread(target=ctx.stop, daemon=True).start()
    return


# the Search everything button is Stop while a search runs
def stop(h, p, b, ctx):
    return h.reply(200, {"ok": True, "stopped": ctx.runner.stop()})


# pick up changed code without Quit, reopen, F5
def restart(h, p, b, ctx):
    # never while a search or a paid run is working (it would be cut off), and only when Open Job Finder.bat
    # started us: its loop starts the new copy in the same window when it sees exit code RESTART_CODE
    if ctx.runner.running():
        return h.reply(409, {"error": "A search is running. Wait until it has finished, then restart."})
    if os.environ.get("JF_LAUNCHER") != "1":
        return h.reply(409, {"error": "Restart works only when Job Finder was opened with Open Job Finder.bat "
                                         "or its shortcut. Press Quit, then open it again."})
    S.RESTART[0] = True
    h.reply(200, {"ok": True})
    threading.Thread(target=ctx.stop, daemon=True).start()
    return


ROUTES = {
    "/api/run": run,
    "/api/li/plan": li_plan,
    "/api/li/run": li_run,
    "/api/li/place": li_place,
    "/api/paid/toggle": paid_toggle,
    "/api/companies/lookup": companies_lookup,
    "/api/companies/switch": companies_switch,
    "/api/quit": quit,
    "/api/stop": stop,
    "/api/restart": restart,
}
PREFIXES = {}
