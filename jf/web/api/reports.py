"""Make a report (S32): the page's calls /api/reports/<action>. The logic is jf/tracker/reports.py; this reads the settings, the tracker's applications and each job's details, answers, and saves
the settings when a report changed. Nothing is sent anywhere (D-09/D-16)."""
import contextlib
from datetime import date

from jf.tracker import marks as marks_store
from jf.cv import pdf as cv_pdf
from jf.evidence import trash
from jf.profile.state import load_state
from jf.tracker import reports as R, store
from jf.web import server as S

ACTIONS = ("list", "past", "overview", "add", "update", "delete", "restore", "preview", "make", "bell") + ('activity_add', 'activity_update', 'activity_remove', 'skip', 'unskip', 'open_past')


def reports(h, p, b, ctx):
    action = p.rsplit("/", 1)[1]
    if action not in ACTIONS:
        return h.reply(404, {"error": "not found"})
    if action in ("add", "update", "delete", "restore", "make") + ('activity_add', 'activity_update', 'activity_remove', 'skip', 'unskip') and ctx.runner.running():
        return h.reply(409, {"error": "A search is running: change your reports when it has finished."})
    writes = action in ("add", "update", "delete", "restore", "make", "activity_add", "activity_update", "activity_remove", "skip", "unskip", "list")       # list may copy the old setting once (S32.4)
    with (S._WRITE_LOCK if writes or action == "overview" else contextlib.nullcontext()):           # R61-28: read, change and save one report at a time, so two requests cannot overwrite each other
        cfg = S._cfg()
        if action == "list":
            moved = R.migrate_legacy(cfg, marks_store.load())            # S32.4: the old Reminders line becomes one report, once; marks.json is only read
            if moved is not None:
                S._save_cfg(moved, backup=False)
                cfg = moved
        apps = store.load_applications()
        jobs = {k: (S._job_of(k) or {}) for k in (apps.get("applications") or {})}
        mail = (load_state("mail_events", {"events": []}).get("events", []), marks_store.load()) if action in ("preview", "overview") else None
        runs = [r for r in load_state("search_log", {"runs": []}).get("runs", []) if isinstance(r, dict)] if action in ("preview", "make", "overview") else None
        from jf.profile import countries
        packs = {m: countries.for_name((p or {}).get("country")) or {} for m, p in (cfg.get("locations") or {}).items()} if isinstance(cfg.get("locations"), dict) else {}
        answer, new = R.call(action, b if isinstance(b, dict) else {}, cfg, apps, jobs, date.today(), trash_add=trash.add, mail=mail, trash_take=trash.take, pdf_converter=cv_pdf.export_pdf, suggestions=R.suggestions_from_packs(packs), runs=runs)
        if new is not None:
            S._save_cfg(new, backup=False)
        return h.reply(200, answer)


ROUTES = {}
PREFIXES = {"/api/reports/": reports}
