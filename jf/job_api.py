"""The score breakdown routes (BM.7, S74; LOCAL-API-CONTRACT DC-07, DC-09): POST /api/job/<route>, answered here like jf/employers_api.py answers /api/employers/.
  get           {key}                                        -> {ok, key, read_by: ai|rules, head{cv}, breakdown{...}, notice?}   (DC-07's `breakdown`; reading only)
  advert        {key}                                        -> {ok, advert} (the original local text, loaded when a card is opened)
  evidence/add  {key, requirement, statement, strength, op_id} -> {ok, statement, breakdown}                                          (DC-09, S10 E15a "Add it")
Answers are {ok: true, ...} or {ok: false, code, message, button}. Rules kept here, each with a test:
- `get` writes no file and makes no network or AI call: requirements come from the kept AI reading (state/tailor_essence.json, read only) or, with none, from the rules reader;
- nothing found is its own answer (code none_found), never "0 of 0"; an advert under 400 characters gives no_advert; the CV text never leaves this module;
- a refused Add it (empty words, no strength, unknown requirement, duplicate) is checked on a copy first and changes no file;
- the counts are fit.evidence_for's, grouped by fit.breakdown: this module only loads, calls and wraps.
Where things come from (the job, the config, the CV text, the kept reading) is an `env` the web layer supplies, so a test needs no server."""
import copy

from jf import bank as _bank, i18n, limits
from jf.core import errlog
from jf.core import paths
from .evidence import angles as AN, fit as F, links as L, reader as RD, rules as R, themes as T

MSG = {
    "no_job": "This job is not in the last search any more. Run a search first.",
    "no_advert": "Only the title or a short extract of this advert is known, so its requirements cannot be listed.",
    "none_found": "This check did not identify requirements. Read the full assessment and the advert.",
    "bank_unreadable": "Your experience could not be read, so only your CV was counted.",
    "breakdown_unread": "The advert could not be read.",
}
COPY = {   # S74 section 14, the copy deck: the page draws these and writes none of its own. {n} {total} {cv} {k} are filled in by the page.
    "title": "Why it fits", "meets": "Meets {n} of {total} requirements · lacks {lacks} · unclear {unclear}", "see_all": "See all {total} requirements", "hide": "Hide requirements", "counted": "Counted against your CV: {cv}",
    "nocv": "No CV counted. Add your CV or what you have done.", "estimate": "Job Finder's estimate, not the employer's.",
    "src_cv": "From your CV", "src_you": "From you", "src_none": "None yet", "src_unclear": "Unclear",
    "similar_line": "{k} of these are similar, not the same.", "similar": "Similar, not the same", "must": "Must have", "nice": "Nice to have",
    "group_hard": "Skills and qualifications", "group_other": "Everything else the advert asks", "group_meets": "Meets {n} of {total}",
    "unclear_row": "Unclear: the advert does not say what is needed.", "short_form_tip": "Job Finder's short form of the advert's line",
    "notcounted": "{n} entries you imported are waiting for you to confirm them.", "more": "{n} more: Show details",
    "rules_only": "Read from the advert by rules. Private AI on this PC can read it more closely.",
    "none_found": "This check did not identify requirements. Read the full assessment and the advert.", "chip_none": "Requirements not identified", "chip_short": "Only a short extract of this advert is known", "loading": "Reading the advert...",
    "add_it": "Add it", "add_label": "Say it in your own words", "save": "Add to your experience", "cancel": "Cancel",
    "face_tip": "Skills and qualifications: meets {hard_meets} of {hard_total}. Everything else: meets {other_meets} of {other_total}.",
    "live": "{n} of {total} requirements have evidence. {c} from your CV, {y} from you.",
    "strength_did": "I did this", "strength_led": "I led this", "strength_part": "I did part of this", "strength_similar": "Something similar",
}
BUTTON = {"no_job": "Run a search", "bank_unreadable": "Try again", "breakdown_unread": "Try again"}


def _copy(env):
    """The page's words for the evidence rows in the profile's language (the English COPY is the fallback for a key the catalogue lacks)."""
    lang = _lang(env)
    return {k: ((lambda t: t if t != "job.copy." + k else v)(i18n.t("job.copy." + k, lang))) for k, v in COPY.items()}


def _no(code, message=None, button=None):
    return {"ok": False, "code": code, "message": message or MSG.get(code, "That could not be done."), "button": button or BUTTON.get(code, "Try again")}


class WebEnv:
    """The real sources, read when asked (the server module is imported late: it imports this package's routes)."""
    def job(self, key):
        from jf.web import server as S
        return S._job_of(key)

    def cfg(self):
        from jf.web import server as S
        return S._cfg()

    def cv_text(self, cfg):
        from . import matching
        text, name, _note = matching.read_cv(cfg)
        return text or "", name or ""

    def cached_items(self, job):
        from .cv import tailor
        return tailor.cached_items(job)


def _bank_path():
    return paths.profile_dir() / "evidence" / "bank.json"


def _requirements(key, job, env):
    """-> (items, read_by). The kept AI reading when there is one, else the rules reader. Never calls an AI."""
    items = env.cached_items(job)
    if items:
        return list(items), "ai"
    return RD.read_job(job), "rules"       # the advert as written (lines and bullets); the squashed description has none (R42-5)


def _reqs(items, links, key, themes):
    """Requirements for evidence_for: one per distinct text, ids taken from links.json when the person already acted on this job."""
    known = {" ".join(str(r["text"]).lower().split()): r["id"] for r in links.requirements(key)}
    out, seen = [], set()
    for i in items:
        text = " ".join(str(i.get("ask") or "").split())
        norm = text.lower()
        if not text or norm in seen:
            continue
        seen.add(norm)
        r = {"text": text, "must": bool(i.get("must")), "theme": (T.match(text, themes, limit=1) or [""])[0], "their_words": str(i.get("their_words") or "")}
        out.append(r)
    for n, r in enumerate(out, 1):
        r["id"] = known.get(" ".join(r["text"].lower().split())) or f"rq_{n}"
    return out


def _load(key, env):
    """Everything one answer needs. -> (job, items, read_by, cv_name, cv_text, bank, notice) or an error answer."""
    job = env.job(key)
    if not job:
        return _no("no_job")
    if len(job.get("description") or job.get("advert") or "") < RD.MIN_ADVERT:
        return dict(_no("no_advert", button="Open the advert"), copy=_copy(env))
    items, read_by = _requirements(key, job, env)
    if not items:
        return {"ok": True, "key": key, "code": "none_found", "message": MSG["none_found"], "read_by": read_by, "copy": _copy(env)}
    cv_text, cv_name = env.cv_text(env.cfg())
    bank, notice = None, None
    path = _bank_path()
    if path.exists():
        try:
            bank = _bank.load(path)
        except Exception as e:                                    # noqa: BLE001 - the CV is still counted
            errlog.record("score breakdown, reading the experience file", e)
            notice = {"code": "bank_unreadable", "message": MSG["bank_unreadable"], "button": "Try again"}
    return job, items, read_by, cv_name, cv_text, bank, notice


def _answer(key, env, extra=None):
    got = _load(key, env)
    if isinstance(got, dict):
        return got
    job, items, read_by, cv_name, cv_text, bank, notice = got
    themes = T.load()
    links = L.Links()
    ev = F.evidence_for(key, _reqs(items, links, key, themes), bank, links, cv_text, language_line=limits.evidence_language_line)
    out = {"ok": True, "key": key, "read_by": read_by, "head": {"cv": cv_name}, "breakdown": F.breakdown(ev, themes=themes, kinds=F.kinds_pack()), "copy": _copy(env)}
    if notice:
        out["notice"] = notice
    out.update(extra or {})
    return out


def _get(b, env):
    return _answer(str(b.get("key") or ""), env)


def _advert(b, env):
    job = env.job(str(b.get("key") or ""))
    if not job:
        return _no("no_job")
    text = job.get("advert") or job.get("description")
    return {"ok": True, "advert": text} if isinstance(text, str) and text else _no("no_advert")


def _add(b, env):
    key, rid = str(b.get("key") or ""), str(b.get("requirement") or "")
    statement, strength = str(b.get("statement") or ""), str(b.get("strength") or "")
    got = _load(key, env)
    if isinstance(got, dict):
        return got if not got.get("ok") else _no("none_found")
    job, items, read_by, cv_name, cv_text, bank, notice = got
    themes = T.load()
    links = L.Links()
    reqs = _reqs(items, links, key, themes)
    target = next((r for r in reqs if r["id"] == rid), None)
    if target is None:
        return _no("requirement", "That requirement is not on this job.")
    if strength not in ("did", "led", "part", "similar"):
        return _no("needs_strength", "Pick how much of it was yours.")
    if notice:
        return _no("bank_unreadable")
    bank = bank if bank is not None else _bank.new()
    try:
        R.add_checked(copy.deepcopy(bank), statement, strength, themes=[target["theme"]] if target["theme"] else [])       # the checks, on a copy: a refusal writes nothing
        saved = links.set_requirements(key, reqs)
        real = next(r["id"] for r in saved if " ".join(r["text"].lower().split()) == " ".join(target["text"].lower().split()))
        st = F.add_it(bank, links, key, real, statement, strength, save=lambda: _bank.save(_bank_path(), bank))
    except (R.BankError, L.LinksError) as e:
        return _no(getattr(e, "code", "refused"), str(e))
    return _answer(key, env, {"statement": {"id": st["id"], "text": st["text"], "strength": st.get("strength")}})


# ---- the angle and the bridge line on the card (P5.4, WIRE.2; S12 E18-E20). Words are the catalogue's (job.angle.*), in the language of the profile; nothing here touches a score.
ANGLE_ERR = {("name", "empty"): "job.angle.err_name_empty", ("name", "too_long"): "job.angle.err_name_long", ("name", "duplicate"): "job.angle.err_duplicate",
             ("name", "too_many"): "job.angle.err_too_many", ("bridge", "empty"): "job.angle.err_bridge_empty", ("bridge", "bridge_long"): "job.angle.err_bridge_long",
             ("bridge", "untouched_draft"): "job.angle.err_untouched_draft"}


def _lang(env):
    try:
        return i18n.language(env.cfg())
    except Exception as e:                                            # noqa: BLE001 - the words fall back to English
        errlog.warn("job_api._lang", e, "The program carried on with a default.")
        return i18n.REFERENCE


def _copy(env):
    """The evidence words (COPY) in the language of the profile: packs/job_copy.<language>.json over them."""
    from jf import pack_copy
    lang = _lang(env)
    return pack_copy.over(COPY, "job_copy", lang)


def _angle_copy(lang):
    """Every word of the block, each key written out so the wording standard can see it is used."""
    return {
        "angle_title": i18n.t("job.angle.title", lang),
        "angle_help": i18n.t("job.angle.help", lang),
        "angle_none": i18n.t("job.angle.none", lang),
        "angle_pick": i18n.t("job.angle.pick", lang),
        "angle_new": i18n.t("job.angle.new", lang),
        "angle_name_label": i18n.t("job.angle.name_label", lang),
        "angle_create": i18n.t("job.angle.create", lang),
        "angle_bridge_label": i18n.t("job.angle.bridge_label", lang),
        "angle_bridge_help": i18n.t("job.angle.bridge_help", lang),
        "angle_bridge_example": i18n.t("job.angle.bridge_example", lang),
        "angle_bridge_save": i18n.t("job.angle.bridge_save", lang),
        "angle_bridge_saved": i18n.t("job.angle.bridge_saved", lang),
        "angle_bridge_missing": i18n.t("job.angle.bridge_missing", lang),
        "angle_bridge_from_you": i18n.t("job.angle.bridge_from_you", lang),
        "angle_cancel": i18n.t("job.angle.cancel", lang),
        "err_name_empty": i18n.t("job.angle.err_name_empty", lang),
        "err_name_long": i18n.t("job.angle.err_name_long", lang),
        "err_duplicate": i18n.t("job.angle.err_duplicate", lang),
        "err_too_many": i18n.t("job.angle.err_too_many", lang),
        "err_bridge_empty": i18n.t("job.angle.err_bridge_empty", lang),
        "err_bridge_long": i18n.t("job.angle.err_bridge_long", lang),
        "err_untouched_draft": i18n.t("job.angle.err_untouched_draft", lang),
        "err_missing": i18n.t("job.angle.err_missing", lang),
        "err_newer": i18n.t("job.angle.err_newer", lang),
        "err_unreadable": i18n.t("job.angle.err_unreadable", lang),
    }


def _angle_no(env, code, where="name"):
    lang = _lang(env)
    key = ANGLE_ERR.get((where, code)) or {"missing": "job.angle.err_missing", "newer_version": "job.angle.err_newer"}.get(code, "job.angle.err_unreadable")
    return {"ok": False, "code": code, "message": i18n.t(key, lang), "button": i18n.t("job.angle.cancel", lang)}


def _angle_state(key, env, angles=None):
    angles = angles or AN.Angles()
    chosen = angles.chosen_for(key)
    bridge = {"text": "", "usable": False}
    if chosen:
        try:
            path = _bank_path()
            bank = _bank.load(path) if path.exists() else _bank.new()
            text = angles.bridge_text(chosen, bank)
        except Exception as e:                                   # noqa: BLE001 - the block still shows; the bridge reads as not written
            errlog.record("angle block, reading the bridge line", e)
            text = ""
        bridge = {"text": text, "usable": bool(text)}
    return {"ok": True, "key": key, "angles": [{"id": a["id"], "name": a["name"]} for a in angles.all()], "chosen": chosen, "bridge": bridge, "copy": _angle_copy(_lang(env))}


def _angle_get(b, env):
    return _angle_state(str(b.get("key") or ""), env)


def _angle_create(b, env):
    key = str(b.get("key") or "")
    angles = AN.Angles()
    try:
        a = angles.create(str(b.get("name") or ""))
        angles.choose(key, a["id"])
    except R.BankError as e:
        return _angle_no(env, e.code, "name")
    return _angle_state(key, env, angles)


def _angle_choose(b, env):
    key = str(b.get("key") or "")
    angles = AN.Angles()
    try:
        angles.choose(key, str(b.get("angle") or ""))
    except R.BankError as e:
        return _angle_no(env, e.code)
    return _angle_state(key, env, angles)


def _angle_bridge(b, env):
    key, aid = str(b.get("key") or ""), str(b.get("angle") or "")
    angles = AN.Angles()
    if angles.get(aid) is None:
        return _angle_no(env, "missing")
    path = _bank_path()
    try:
        bank = _bank.load(path) if path.exists() else _bank.new()
        angles.set_bridge(aid, bank, str(b.get("text") or ""), ai_draft=str(b.get("ai_draft") or ""), save=lambda: _bank.save(path, bank))
    except R.BankError as e:
        return _angle_no(env, e.code, "bridge")
    return _angle_state(key, env, angles)


def _needs(b, env):
    """The advert's own needs lines for the letter screen's 'What the advert asks for' box (J-H4). Reads only; an unknown job or an advert with none gives an empty list."""
    key = str(b.get("key") or "")
    job = env.job(key) if key else None
    if not job or len(job.get("description") or job.get("advert") or "") < RD.MIN_ADVERT:
        return {"ok": True, "needs": []}
    return {"ok": True, "needs": RD.asks(env.cached_items(job), job.get("advert") or job.get("description") or "", 8)}      # the one extractor, shared with the no-AI Tailor questions


ROUTES = {"needs": _needs, "get": _get, "advert": _advert, "evidence/add": _add, "angle/get": _angle_get,
          "angle/create": _angle_create, "angle/choose": _angle_choose, "angle/bridge": _angle_bridge}


def handle(path, body, env=None):
    fn = ROUTES.get(str(path).strip("/"))
    if fn is None:
        return 404, {"ok": False, "message": "not found"}
    try:
        return 200, fn(body if isinstance(body, dict) else {}, env or WebEnv())
    except Exception as e:                       # noqa: BLE001 - the page gets a plain sentence, the detail goes to errors.log
        errlog.record(f"score breakdown, {path}", e)
        return 200, _no("breakdown_unread")
