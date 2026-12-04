"""Settings: your CVs and cities, connections, reminders, source and search switches, backup, check and repair. (R.2 M6b: cut out of jf/web/server.py make_handler._post, same code.)"""
import hashlib
import json
import secrets
from datetime import datetime
from pathlib import Path
from threading import Lock

from jf.web import server as S


# More > Back up Job Finder: a dated zip on the Desktop (jf/backup.py)
def backup(h, p, b, ctx):
    if ctx.runner.running() or ctx.runner.elsewhere():
        return h.reply(409, {"error": "A search is running and writing your files. Make the backup when it has finished."})
    from jf import backup
    return h.reply(200, backup.make())


# Restore previews belong to this server session; the browser gets a receipt, never a path for a picked file.
_RESTORE_PREVIEWS = Lock()
_MAX_RESTORE_PREVIEWS = 16


def _zip_of(raw):
    from jf.data.routes import _plain_local
    if not _plain_local(raw):
        return None
    try:
        p = Path(str(raw)).resolve(strict=True)
        return p if _plain_local(str(p)) and p.suffix.lower() == ".zip" and p.is_file() else None
    except (OSError, ValueError, RuntimeError):
        return None


def _preview_backup(h, z, ctx, profile_id, language):
    from jf import i18n
    from jf.setup_api import _in_profile_language as say
    from jf.data import restore as engine

    try:
        with engine.open_backup(z) as archive:
            info = engine.inspect(archive)
            if info["ok"]:
                archive.seek(0)
                digest = hashlib.file_digest(archive, "sha256").hexdigest()
    except OSError:
        return h.reply(200, {"ok": False, "text": i18n.t("set.data.rs_err_read", language)})
    if not info.get("ok"):
        return h.reply(200, say({"ok": False, "text": info["text"]}))

    c = info["counts"]
    ap, de, en_, cv = c["applications"], c["decisions"], c["entries"], c["cvs"]
    text = i18n.t("set.data.rs_preview", language, made=str(info.get("made") or "")[:10] or i18n.t("set.data.rs_unknown_day", language),
                  apps=i18n.t("set.data.rs_n_apps_one", language) if ap == 1 else i18n.t("set.data.rs_n_apps", language, n=ap),
                  decisions=i18n.t("set.data.rs_n_decisions_one", language) if de == 1 else i18n.t("set.data.rs_n_decisions", language, n=de),
                  entries=i18n.t("set.data.rs_n_entries_one", language) if en_ == 1 else i18n.t("set.data.rs_n_entries", language, n=en_),
                  cvs=i18n.t("set.data.rs_n_cvs_one", language) if cv == 1 else i18n.t("set.data.rs_n_cvs", language, n=cv))
    receipt = secrets.token_urlsafe(24)
    with _RESTORE_PREVIEWS:
        if not hasattr(ctx, "restore_previews"):
            ctx.restore_previews = {}
        previews = ctx.restore_previews
        if len(previews) >= _MAX_RESTORE_PREVIEWS:
            previews.pop(next(iter(previews)))
        previews[receipt] = (profile_id, z, digest, tuple(info["modes"]))
    return h.reply(200, {"ok": True, "text": text, "name": z.name, "receipt": receipt,
                         "unverified": info["kind"] == "unchecked", "modes": info["modes"]})


def restore(h, p, b, ctx):
    """Preview and restore the chosen backup through the existing verified staging and Undo engine."""
    from jf import backup, i18n, launch
    from jf.setup_api import _in_profile_language as say
    from jf.data import restore as engine

    route = p[len("/api/backup/restore/"):].strip("/")
    if route == "pick":
        return h.reply(200, {"ok": True, "backups": backup.list_backups()})
    if route == "undo":
        if ctx.runner.running() or ctx.runner.elsewhere():
            return h.reply(409, {"ok": False, "busy": True, "text": "A search is running and writing your files, so nothing was put back. Try again when it has finished."})
        return h.reply(200, engine.undo(S.paths.profile_dir(), str(b.get("before_dir") or "")))
    lg = backup._profile_language()

    def refuse(text, code=""):
        return h.reply(200, {"ok": False, "code": code, "text": text})

    if route in ("check", "choose"):
        if route == "choose":
            try:
                raw = launch.choose_backup(i18n.t("set.data.rs_choose", lg), i18n.t("set.data.rs_zip_label", lg))
            except OSError:
                return refuse(i18n.t("set.data.rs_chooser_unavailable", lg))
            if raw is None:
                return h.reply(200, {"ok": False, "cancelled": True})
        else:
            raw = b.get("path")
        z = _zip_of(raw)
        if z is None:
            return h.reply(200, say({"ok": False, "text": "Choose a Job Finder backup file. Nothing was changed."}))
        profile = S.paths.profile_dir().resolve()
        return _preview_backup(h, z, ctx, (profile, backup.profile_id(profile)), lg)
    if route != "run":
        return h.reply(404, {"ok": False})
    if ctx.runner.running() or ctx.runner.elsewhere():
        return h.reply(409, {"ok": False, "busy": True, "text": "A search is running and writing your files, so nothing was restored. Try again when it has finished."})
    preview_again = i18n.t("set.data.rs_preview_again", lg)
    file_changed = i18n.t("set.data.rs_file_changed", lg)
    with _RESTORE_PREVIEWS:
        picked = getattr(ctx, "restore_previews", {}).pop(str(b.get("receipt") or ""), None)
    if not picked:
        return refuse(preview_again, "preview")
    expected_profile, z, digest, modes = picked
    mode = {"add": "merge"}.get(str(b.get("mode") or ""), str(b.get("mode") or ""))
    try:
        with S._WRITE_LOCK:
            profile = S.paths.profile_dir().resolve()
            if (profile, backup.profile_id(profile)) != expected_profile or mode not in modes:
                return refuse(preview_again, "preview")
            with engine.open_backup(z) as archive:
                if hashlib.file_digest(archive, "sha256").hexdigest() != digest:
                    return refuse(file_changed, "changed")
                r = engine.restore(archive, profile, mode, has_secret=backup._in_vault)
    except engine.RestoreRefused as e:
        return h.reply(200, say({"ok": False, "code": "preview", "text": str(e)}))
    except OSError:
        return refuse(file_changed, "changed")
    if isinstance(r.get("reenter"), list):
        r["reenter"] = [x for x in r["reenter"] if not (isinstance(x, dict) and x.get("entered"))]      # a key that is Connected is not asked for again (R96-7)
    return h.reply(200, say(r))


# More > Check everything (second batch item 7): reads and asks, spends nothing
def _backup_state():
    from jf import backup
    from jf.data import restore
    found = restore.find_backups(profile=S.paths.profile_dir(), limit=1)
    made = found[0]["made"] if found else None
    tried = backup.last_attempt() or {}
    attempted_at = str(tried.get("at") or "")
    made_for_check = made
    found_path = found[0].get("path") if found else None
    if found_path and len(attempted_at) > 16 and found_path != tried.get("path"):
        try:
            made_for_check = datetime.fromtimestamp(Path(found_path).stat().st_mtime).isoformat(timespec="seconds")
        except OSError:
            pass
    # AZ silent C2: "failed" when the last automatic attempt failed and no backup was made since (before, nothing ever set it)
    failed = bool(tried) and not tried.get("ok") and (not made_for_check or attempted_at >= made_for_check)
    return {"hours": backup.every_hours(), "made": made, "failed": failed, "why": tried.get("text", "") if failed else "", "tried": tried.get("at"),
            "fails": tried.get("fails", 1) if failed else 0, "failing_since": (tried.get("failing_since") or tried.get("at")) if failed else None}


def _say_in_language(result, cfg):
    """R97-9: a check's own English sentence is shown in the profile's language when it has a catalogue row (the kept result stays as it was)."""
    from jf import i18n
    lang = i18n.language(cfg)
    if lang == i18n.REFERENCE:
        return
    known = {i18n.t("chk.timed_off", i18n.REFERENCE): lambda: i18n.t("chk.timed_off", lang)}
    for x in result.get("items") or []:
        for english, said in known.items():
            if x.get("text") == english:
                x["text"] = said()


def check(h, p, b, ctx):
    from jf import checkup
    try:
        cfg = S._cfg()
    except (OSError, ValueError):
        cfg = {}
    try:
        emps = json.loads((S.paths.P("employers.json")).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        emps = {}               # the file check reports it
    S._conn["value"] = None      # the checks test Gmail and Apify: the status pill looks again at the next poll
    from jf import contacts_wizard, paid_service      # the wizard's own modules sit in this layer; the check (a lower layer) is handed what it shows
    people, _ = contacts_wizard.current()
    setup_info = {"contacts": {"count": len(people), "skipped": contacts_wizard.skipped()},
                  "paid_service": {"words": paid_service._words(), "skipped": paid_service.skipped()}}
    result = checkup.run(S.paths.profile_dir(), cfg, emps, S.timer_status, S.scheduled_last, _backup_state, setup_info)
    from jf.web.api import health
    health.keep_check(result)           # S52: the last result is kept in state/health.json
    _say_in_language(result, cfg)
    return h.reply(200, result)


# second batch item 8: only after you said yes on the page
def repair(h, p, b, ctx):
    from jf.tracker import repair
    return h.reply(200, repair.restore(b.get("damaged")))


# Statistics > Sources: a source's Switch off / Switch on (config.json)
def source_toggle(h, p, b, ctx):
    if ctx.runner.running() or ctx.runner.elsewhere():
        return h.reply(409, {"error": "A search is running: change the sources when it has finished."})
    return h.reply(200, S.toggle_source(str(b.get("key") or ""), b.get("enabled") is True))


def _searches_busy():
    """'A search is running: change the searches when it has finished.' in the profile's language (a catalogue row, not an English literal)."""
    from jf import i18n
    try:
        lang = i18n.language(S._cfg())
    except (OSError, ValueError):
        lang = None
    return i18n.t("set.searches_busy", lang)


# LinkedIn Search Automation: a search's On/Off button (searches.json)
def search_toggle(h, p, b, ctx):
    if ctx.runner.running() or ctx.runner.elsewhere():
        return h.reply(409, {"error": _searches_busy()})
    return h.reply(200, S.toggle_search(str(b.get("id") or ""), b.get("enabled") is True))


# Health step 12: the searches panel's 'Add a search' and 'Make them again from my profile' (searches.json; nothing is run or spent)
def search_add(h, p, b, ctx):
    if ctx.runner.running() or ctx.runner.elsewhere():
        return h.reply(409, {"error": _searches_busy()})
    return h.reply(200, S.add_search(b.get("words"), b.get("place")))


def search_regenerate(h, p, b, ctx):
    if ctx.runner.running() or ctx.runner.elsewhere():
        return h.reply(409, {"error": _searches_busy()})
    return h.reply(200, S.regenerate_searches())


# Settings > 4. Reminders, 'Read the log' (logging fix 5): read only
def schedlog(h, p, b, ctx):
    from jf import morning
    return h.reply(200, {"text": morning.log_tail()})


# Settings > Reminders: the timed free searches (in-app timer, D-34) on or off, times, and removing this install's own old Windows entry
def schedule(h, p, b, ctx):
    if not isinstance(b.get("on"), bool):
        return h.reply(400, {"error": "on must be true or false"})
    return h.reply(200, S.schedule_set(b))


def schedule_ask(h, p, b, ctx):          # the answer to 'Run it now?' for a timed search missed while Job Finder was closed
    if not isinstance(b.get("run"), bool):
        return h.reply(400, {"error": "run must be true or false"})
    return h.reply(200, S.timer_answer(b["run"]))


def schedule_cleanup(h, p, b, ctx):      # 'Remove it': this install's own Windows entry from an earlier version, never the owner's task
    return h.reply(200, S.schedule_cleanup())


# Settings > 5. Connections (key never echoed)
def connect_gmail(h, p, b, ctx):
    fn = S.connect_gmail if p.endswith("gmail") else S.connect_claude if p.endswith("claude") else S.connect_apify
    if p.endswith("gmail"):
        return h.reply(200, fn(str(b.get("action") or ""), b.get("key") or "", str(b.get("address") or "")))
    return h.reply(200, fn(str(b.get("action") or ""), b.get("key") or ""))


# Settings > Your CVs / Your cities (a change waits while a search runs)
def cvs_and_places(h, p, b, ctx):
    kind, act = p[5:].split("/", 1)
    if ctx.runner.running() and act != "list":
        from jf import i18n
        return h.reply(409, {"error": i18n.t("cvs.err.search_running", i18n.language(S._cfg() if S.paths.P("config.json").is_file() else {}))})
    return h.reply(200, S.cvs_api(act, b) if kind == "cvs" else S.places_api(act, b))


# Job Finder's language (S53 E2, P6.3): the page's switch. Only a complete catalogue is accepted; the choice is config `profile.ui_language`, saved like every Settings change
# (a dated copy of config.json first); choosing the language already in force writes nothing. The answer carries the catalogue so the page redraws without a reload.
def language(h, p, b, ctx):
    from jf import i18n
    want = str((b or {}).get("language") or "").strip()
    if want not in [c["code"] for c in i18n.choices()]:
        return h.reply(200, {"ok": False, "text": "That language is not available."})
    cfg = S._cfg() if S.paths.P("config.json").is_file() else {}
    before = i18n.language(cfg, complete=True)
    blocks = {}
    if before != want:
        new = dict(cfg)
        new["profile"] = dict(cfg.get("profile") or {}, ui_language=want)
        S._save_cfg(new)
        cfg = new
        runner = getattr(ctx, "runner", None)
        if runner is None or (not runner.running() and not runner.elsewhere()):       # never while a search is writing the page
            blocks = S.redraw_report_blocks()
    from jf import pack_copy
    cat = i18n.page_catalogue(cfg)
    # the pages whose words are drawn once from the dashboard's own data (Health) get theirs again in the new language; the others ask their route on the next draw
    return h.reply(200, dict(cat, ok=True, previous=before, health_copy=pack_copy.load("health_copy", cat["language"]), diagnostics=blocks.get("diagnostics", ""),
                                 drawn_once=blocks))


_search_profiles_lock = Lock()


def search_profiles(h, p, b, ctx):
    """Keep the saved free searches separate from paid provider configuration."""
    from jf import named_searches as named

    cfg = S._safe_cfg()
    action = b.get("action", "list")
    if action not in ("list", "select", "save"):
        return h.reply(400, {"ok": False, "code": "invalid"})
    with _search_profiles_lock:
        data = named.load_or_default()
        if action != "list":
            if data.get("_note"):
                return h.reply(409, {"ok": False, "code": "unreadable"})
            sid = b.get("id")
            if action == "save":
                data, entry = _save_search_profile(named, data, cfg, sid, b)
                if entry is None:
                    return h.reply(400, {"ok": False, "code": data["_refused"]})
                sid = entry["id"]
            if named.get(data, sid) is None:
                return h.reply(400, {"ok": False, "code": "no_such_search"})
            data["active_id"] = sid
            named.save(data)

    def row(search):
        c = named.criteria(cfg, search)
        return {"id": search["id"], "name": search["name"], "main": bool(search.get("from_config")),
                "roles": c["roles"], "cities": c["places"]["cities"], "remote": c["places"]["remote_in_country"],
                "exclude": c["exclusions"]["titles"], "missing": named.unknown_places(cfg, search)}

    return h.reply(200, {"ok": True, "readonly": bool(data.get("_note")), "active": named.active_id(data),
                         "searches": [row(s) for s in data["searches"]], "cities": list(cfg.get("locations") or {})})


def _save_search_profile(named, data, cfg, sid, body):
    roles, cities, excluded = body.get("roles"), body.get("cities"), body.get("exclude")
    if not isinstance(body.get("name"), str) or not all(isinstance(items, list) and all(isinstance(item, str) for item in items) for items in (roles, cities, excluded)):
        return dict(data, _refused="invalid"), None
    roles = [role.strip() for role in roles if role.strip()]
    if not roles:
        return dict(data, _refused="roles_missing"), None
    if not cities:
        return dict(data, _refused="places_missing"), None
    if any(city not in (cfg.get("locations") or {}) for city in cities):
        return dict(data, _refused="unknown_place"), None
    created = not sid
    if created:
        data, search = named.create_from(data, cfg, named.MAIN_ID, body.get("name"))
    else:
        data, search = named.rename(data, sid, body.get("name"))
    if search is None:
        return data, None
    if search.get("from_config"):
        return data, search
    c = named.criteria(cfg, search)
    fields = {"roles": roles, "places": {"cities": cities, "remote_in_country": body.get("remote") is True},
              "exclusions": {**c["exclusions"], "titles": excluded}}
    if {r.casefold() for r in roles} != {r.casefold() for r in c["roles"]}:
        fields.update(occupations=None, occupations_for=[])
    if created:
        search["enabled"] = False          # manual searches do not multiply scheduled requests
        fields["provider_queries"] = {}
    return named.update(data, search["id"], fields, cfg)


ROUTES = {
    "/api/language": language,
    "/api/backup": backup,
    "/api/check": check,
    "/api/repair": repair,
    "/api/source/toggle": source_toggle,
    "/api/search/toggle": search_toggle,
    "/api/search/add": search_add,
    "/api/search/profiles": search_profiles,
    "/api/search/regenerate": search_regenerate,
    "/api/schedlog": schedlog,
    "/api/schedule": schedule,
    "/api/schedule/ask": schedule_ask,
    "/api/schedule/cleanup": schedule_cleanup,
    "/api/connect/gmail": connect_gmail,
    "/api/connect/apify": connect_gmail,
    "/api/connect/claude": connect_gmail,
}
PREFIXES = {"/api/backup/restore/": restore, "/api/cvs/": cvs_and_places,"/api/places/": cvs_and_places}
