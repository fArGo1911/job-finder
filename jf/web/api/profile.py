"""What you are looking for and what the page remembers: marks, looking-for, profile lists, scoring, added jobs, hidden employers, why-not, never-words, learned rules. (R.2 M6b: cut out of jf/web/server.py make_handler._post, same code.)"""

from jf import i18n
from jf.web import server as S


def _keep_saved_adverts(merged, current, incoming):
    """Restore the local original to new desktop snapshots before saving their compact card."""
    for key in incoming:
        mark = merged.get(key, {})
        job = mark.get("job")
        if not isinstance(job, dict) or not job.get("advert_length") or job.get("advert") or job.get("description"):
            continue
        prior = current.get(key)
        previous = prior.get("job") if isinstance(prior, dict) else None
        previous = previous if isinstance(previous, dict) else {}
        text = previous.get("advert") or previous.get("description")
        if not text:
            source = S._job_of(key) or {}
            text = source.get("advert") or source.get("description")
        if text:
            mark["job"] = dict(job, advert=text)
            mark["job"].pop("advert_preview", None)


def marks(h, p, b, ctx):
    m = b.get("marks")
    if not isinstance(m, dict):          # D10-15: a body the page should not send is refused, so a page with a fault never believes its save
        return h.reply(400, {"ok": False, "error": "Your marks were not saved: the page sent them in a form Job Finder cannot read. Reload the page and try again."})
    if any(not k or not isinstance(v, dict) for k, v in m.items()):          # E9-13: marks are one note per job; anything else is refused
        return h.reply(400, {"ok": False, "error": "Your marks were not saved: the page sent something that is not a mark. Reload the page and try again."})
    prof = b.get("profile")
    removed = b.get("removed_fields", {})
    if isinstance(removed, dict):          # a removal for a mark that is no longer in this save (the whole mark was deleted after the field was) has nothing left to remove; refusing it would stick every later save
        removed = {k: fields for k, fields in removed.items() if not (isinstance(k, str) and k and k not in m)}
    if (not isinstance(removed, dict)
            or any(not isinstance(k, str) or not k or k not in m or not isinstance(fields, list)
                   or any(not isinstance(field, str) or not field or field.startswith("_") or field == "t" for field in fields)
                   or len(fields) != len(set(fields)) for k, fields in removed.items() )):
        return h.reply(400, {"ok": False, "error": i18n.t("srv.marks_invalid_changes", i18n.REFERENCE)})
    try:
        with S._WRITE_LOCK:
            if isinstance(prof, str) and "-" in prof:
                # Check while holding the same lock as deletion so a pending save cannot recreate removed marks.
                current = S.marks_store.generation()
                if current and prof.split("-", 1)[1] != current:
                    return h.reply(409, {"ok": False, "code": "stale_page",
                                         "error": i18n.t("marks.stale_page", i18n.REFERENCE)})
            current_marks = S.marks_store.load()
            merged = S.marks_store.merge(current_marks, m, removed)
            _keep_saved_adverts(merged, current_marks, m)
            S.marks_store.save(merged)
    except OSError:                                                          # E9-06: say what the person can do, not the error name
        return h.reply(500, {"ok": False, "error": "Job Finder cannot save your marks. Is the file open in another program, or read-only?"})
    return h.reply(200, {"ok": True})


def looking_get(h, p, b, ctx):
    return h.reply(200, S.looking_call(p.rsplit("/", 1)[1], b))


def profile(h, p, b, ctx):
    return h.reply(200, S.profile_get())


def profile_preview(h, p, b, ctx):
    lists = b.get("lists")
    if not isinstance(lists, dict):
        return h.reply(400, {"error": "lists missing"})
    if ctx.runner.running():
        return h.reply(409, {"error": "a search is running - save when it has finished"})
    return h.reply(200, S.profile_preview(lists) if p.endswith("preview")
                      else S.profile_save(lists, b.get("intl"), b.get("industries"),
                                        b.get("paid") if isinstance(b.get("paid"), bool) else None))


def scoring(h, p, b, ctx):
    return h.reply(200, S.scoring_get())


def scoring_preview(h, p, b, ctx):
    s = b.get("scoring")
    if not isinstance(s, dict):
        return h.reply(400, {"error": "scoring missing"})
    if ctx.runner.running():
        return h.reply(409, {"error": "a search is running - try again when it has finished"})
    return h.reply(200, S.scoring_preview(s) if p.endswith("preview") else S.scoring_save(s))


def addjob(h, p, b, ctx):
    return h.reply(200, S.add_job(b))


def employer(h, p, b, ctx):
    return h.reply(200, S.hide_employer(b.get("name"), b.get("hide") is not False))


# "Why didn't I see this job?" - looks in the last search's results and rejections
def whynot(h, p, b, ctx):
    return h.reply(200, S.whynot(str(b.get("q") or "")))


# your 'Words I never want' list, replaced as a whole
def excludes(h, p, b, ctx):
    w = b.get("words")
    if not isinstance(w, list):
        return h.reply(400, {"error": "words must be a list"})
    return h.reply(200, {"words": S.learning.set_manual(w)})


# switch one learned rule off or on again (learned.json); it then stays so
def rule(h, p, b, ctx):
    model = S.learning.load()
    hit = 0
    for r in model.get("rules", []):
        if r.get("kind") == b.get("kind") and r.get("value") == b.get("value"):
            r["off"], hit = bool(b.get("off")), hit + 1
    if hit:
        S.learning.save(model)
    return h.reply(200 if hit else 404, {"ok": bool(hit)})


ROUTES = {
    "/api/marks": marks,
    "/api/looking/get": looking_get,
    "/api/looking/draft": looking_get,
    "/api/looking/preview": looking_get,
    "/api/looking/suggest": looking_get,
    "/api/looking/save": looking_get,
    "/api/profile": profile,
    "/api/profile/preview": profile_preview,
    "/api/profile/save": profile_preview,
    "/api/scoring": scoring,
    "/api/scoring/preview": scoring_preview,
    "/api/scoring/save": scoring_preview,
    "/api/addjob": addjob,
    "/api/employer": employer,
    "/api/whynot": whynot,
    "/api/excludes": excludes,
    "/api/rule": rule,
}
PREFIXES = {}
