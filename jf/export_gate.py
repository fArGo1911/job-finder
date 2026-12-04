"""'Check before sending' as one callable (BENCHMARK rows BM.2 + P5.5, and BM.3): the engines already existed (jf/cv/pdf.py fact_check and read_back, jf/evidence/check.py)
but nothing connected them. This module joins them for a tailored Word file and gives the page two routes (added to jf.setup_api.ROUTES):

  export/check     {docx}                -> {ok, blocked, problems[{kind,text,detail}], title_warnings[{code,text}], list[...], from_you, facts, message{what,why,action_label}}
  export/readback  {docx, pdf, keywords?} -> {ok, name, phone, email, order_kept, headings, problems, summary, message}

The gate is ON: `blocked` is true when any line of the file is in neither the CV nor a statement the person confirmed, or a number, date or name is in no source. A
changed job title is a WARNING only (the person may mean it); the warning names the title the CV has. The list is every line the build added, each with where it came from
(From your CV / From you, not from your CV / not in your CV or your saved answers) and the facts an employer can check. Nothing here writes a file or goes online.
Only files inside the profile folder are opened. The page (jf-r2c) shows `message` when `blocked` and keeps the Send/Save button off until the lines are taken out."""
import difflib
import re
from pathlib import Path

from . import bank as _bank
from jf import job_files as _job_files
from jf.core import paths
from jf.cv import pdf as _px
from .evidence import check as _check
from jf.core import errlog

MESSAGES = {
    "blocked": {"what": "{n} lines in this CV are not in your CV or your saved answers, so it was not handed over.",
                "why": "Everything in a CV you send must come from you.", "action_label": "Take those lines out"},
    "warn": {"what": "{n} job titles differ from your CV.", "why": "Check that you mean them.", "action_label": "Look at the titles"},
    "clean": {"what": "The check found a source for each line in your CV, confirmed entries or Tailor answers.", "why": "", "action_label": "Continue"},
    "outside_profile": {"what": "That file is not in your Job Finder folder, so it was not opened.", "why": "", "action_label": "Choose another file"},
    "missing": {"what": "The file was not found.", "why": "", "action_label": "Choose another file"},
    "readback_ok": {"what": "An applicant system can read your name, phone, headings and order.", "why": "", "action_label": "Continue"},
    "readback_bad": {"what": "An applicant system may not read all of your CV.", "why": "", "action_label": "Look at the list"},
}


def _tx(key, lang=None, **fill):
    from . import i18n
    return i18n.t(key, lang, **fill)


def _lang(svc=None):
    """The language of the person's pages (config profile.ui_language); English when there is no profile."""
    from . import i18n
    try:
        return i18n.language(svc.control()._cfg())
    except Exception as e:       # noqa: BLE001 - no profile yet: the reference language
        errlog.warn("export_gate._lang", e, "The program carried on with a default.")
        return i18n.REFERENCE


def _msg(key, lang=None, **fill):
    """The message in the person's language (catalogue rows gate.<key>.what/why/action); MESSAGES is the English fallback."""
    rows = {
        "blocked": lambda: {"what": _tx("gate.blocked.what", lang, **fill), "why": _tx("gate.blocked.why", lang), "action_label": _tx("gate.blocked.action", lang)},
        "warn": lambda: {"what": _tx("gate.warn.what", lang, **fill), "why": _tx("gate.warn.why", lang), "action_label": _tx("gate.warn.action", lang)},
        "clean": lambda: {"what": _tx("gate.clean.what", lang), "why": "", "action_label": _tx("gate.clean.action", lang)},
        "outside_profile": lambda: {"what": _tx("gate.outside_profile.what", lang), "why": "", "action_label": _tx("gate.outside_profile.action", lang)},
        "missing": lambda: {"what": _tx("gate.missing.what", lang), "why": "", "action_label": _tx("gate.missing.action", lang)},
        "readback_ok": lambda: {"what": _tx("gate.readback_ok.what", lang), "why": "", "action_label": _tx("gate.readback_ok.action", lang)},
        "readback_bad": lambda: {"what": _tx("gate.readback_bad.what", lang), "why": "", "action_label": _tx("gate.readback_bad.action", lang)},
    }
    out = rows[key]()
    return dict(MESSAGES[key], **out)




def _ai_label(key, lang, words=""):
    """The wording of an AI-letter row's label key (letter.trace_ai), in the person's language; None for a key not known here (the English label stays)."""
    if key == "gate.label.ai_one":
        return _tx("gate.label.ai_one", lang)
    if key == "gate.label.ai_mixed":
        return _tx("gate.label.ai_mixed", lang)
    if key == "gate.label.ai_advert":
        return _tx("gate.label.ai_advert", lang, words=words)
    if key == "gate.label.ai_none":
        return _tx("gate.label.ai_none", lang, words=words)
    if key == "gate.label.ai_numbers":
        return _tx("gate.label.ai_numbers", lang, words=words)
    return None


def _localised_rows(rows, lang):
    words = {"none": _tx("gate.label.none", lang), "you": _tx("gate.label.you", lang), "cv": _tx("gate.label.cv", lang),
             "fixed": _tx("gate.label.fixed", lang), "typed": _tx("gate.label.typed", lang),
             "saved": _tx("gate.label.saved", lang), "suggestion": _tx("gate.label.suggestion", lang),
             "tailor_answer": _tx("gate.label.tailor_answer", lang), "mixed": _tx("gate.label.mixed", lang)}
    out = []
    for r in rows:
        label = _tx("gate.label.unconfirmed", lang) if r.get("unconfirmed") and r.get("source") == "none" else words.get(r.get("source"))
        if r.get("label_key"):                                   # a label with its own key (the AI-letter rows, letter.trace_ai) is worded from the catalogue too, never left in English
            label = _ai_label(r["label_key"], lang, r.get("label_words") or "") or label
        row = dict(r, label=label) if label else r
        if row.get("parts"):
            row = dict(row, parts=[dict(part, label=words[part["source"]]) for part in row["parts"]])
        out.append(row)
    return out


def _localised_check(chk, lang):
    """A 'check before sending' answer (rows with source labels) with every row's label in the person's language; the evidence modules build the English labels and keys only."""
    if isinstance(chk, dict) and isinstance(chk.get("rows"), list):
        return dict(chk, rows=_localised_rows(chk["rows"], lang))
    return chk


def _norm(t):
    return re.sub(r"\s+", " ", re.sub(r"[^\w ]+", " ", (t or "").lower())).strip()


def _nouns():
    from .matching import _role_words_pack
    n = _role_words_pack()["role_nouns"]
    return set(n["specific"]) | set(n["generic"])


def _titles(lines):
    """The parts of short lines that name a job: 'Sales Manager, Acme AB, 2015-2019' -> ['Sales Manager']. A line that is a sentence (ends with a full stop, or long) names none."""
    nouns, out = _nouns(), []
    for ln in lines:
        ln = str(ln).strip()
        if not ln or ln.endswith(".") or len(ln.split()) > 14:
            continue
        for seg in re.split(r"\s+[-–—|@]\s+|[,|–—()]|\s+at\s+", ln):
            words = re.findall(r"[A-Za-zÀ-ɏ]+", seg)
            if 1 <= len(words) <= 6 and not re.search(r"\d", seg) and any(w.lower() in nouns for w in words):
                out.append(seg.strip())
    return out


def title_warnings(output_lines, cv_lines, lang=None):
    """A job title in the output that is not one of the CV's. -> [{code: 'title_differs', text}]; the text names the closest title the CV has."""
    have = {_norm(t): t for t in _titles(cv_lines)}
    warn, seen = [], set()
    for t in _titles(output_lines):
        k = _norm(t)
        if not k or k in have or k in seen:
            continue
        seen.add(k)
        near = difflib.get_close_matches(k, list(have), n=1, cutoff=0.3)
        from . import i18n
        text = i18n.t("gate.title_differs", lang, t=t) + (i18n.t("gate.title_cv_says", lang, cv=have[near[0]]) if near else "")
        warn.append({"code": "title_differs", "text": text, "title": t, "cv_title": have[near[0]] if near else ""})
    return warn


def _tailor_provenance(docx):
    """Read the Tailor's own wording record, keeping older records valid without guessing how the answers were supplied."""
    from .cv.tailor import ANSWER_SOURCES

    record = _job_files._sources_of(docx)
    typed = record.get("typed") if record.get("made_by") == "tailor" else None
    wordings = [w for w in typed if isinstance(w, str) and w.strip()] if isinstance(typed, list) else []
    parts = record.get("answer_sources")
    if (isinstance(parts, list) and all(isinstance(p, dict) and p.get("source") in ANSWER_SOURCES for p in parts)
            and [p.get("text") for p in parts] == wordings):
        return wordings, [{"text": p["text"], "source": p["source"]} for p in parts]
    return wordings, []


def _label_tailor_rows(rows, parts):
    """Describe confirmed Tailor wording after the evidence check identifies its paragraph."""
    origins = {part["source"] for part in parts}
    wording = "; ".join(part["text"].rstrip(".;") for part in parts) + "."
    for row in rows:
        if row["source"] != "typed":
            continue
        if not origins or row["text"] not in {f"{label} {wording}" for label in _check.FIXED_LABELS}:
            row["source"] = "tailor_answer"
        elif len(origins) == 1:
            row["source"] = next(iter(origins))
        else:
            row.update(source="mixed", parts=parts)


def check_before_sending(docx, cv, bank, lang=None):
    """`cv`: the base CV as lines. `bank`: the experience bank (only confirmed statements count). See the module text for the answer."""
    d = _px.read_docx(docx)
    everything = d["body"] + d["boxes"] + d["header"] + d["footer"] + d["notes"]
    typed, parts = _tailor_provenance(docx)
    statements = [s["text"] for s in _bank.confirmed(bank)] + typed
    fc = _px.fact_check(everything, cv, statements)
    cv_norm = {_norm(t) for t in cv}
    added = [t for t in d["body"] + d["boxes"] if t.strip() and _norm(t) not in cv_norm]
    chk = _check.check_before_sending(added, bank, "\n".join(cv), typed=typed)
    _label_tailor_rows(chk["rows"], parts)
    problems = [{"kind": p.get("kind", ""), "text": p.get("text", ""), "detail": p.get("detail", ""), "code": p.get("code", "")} for p in fc["problems"]]
    warns = title_warnings(d["body"], cv, lang)
    blocked = bool(problems) or chk["blocked"]
    n = len(problems) or len(chk["blocked_lines"])
    message = _msg("blocked", lang, n=n) if blocked else _msg("warn", lang, n=len(warns)) if warns else _msg("clean", lang)
    from_you = sum(row["source"] not in ("cv", "fixed", "none") for row in chk["rows"])
    return {"ok": True, "blocked": blocked, "problems": problems, "title_warnings": warns, "list": _localised_rows(chk["rows"], lang),
            "from_you": from_you, "facts": chk["facts"],
            "checked": fc.get("checked", 0), "message": message}


def ats_readback(docx, pdf, name="", keywords=()):
    """What an applicant system reads back from the PDF: name, phone, email, headings and whether the order is kept."""
    rb = _px.read_back(docx, pdf, name=name, keywords=keywords)
    codes = {p["code"] for p in rb["problems"]}
    contacts = {"email": False, "phone": False}
    if "unreadable" not in codes:
        _pages, texts = _px.pdf_text(pdf)
        c = _px._contacts(texts)
        contacts = {"email": bool(c["email"]), "phone": bool(c["phone"])}
    ok = rb["ok"] and (not name or "name_missing" not in codes)
    return {**rb, "ok": ok, "name": (None if not name else "name_missing" not in codes and "unreadable" not in codes), "phone": contacts["phone"], "email": contacts["email"],
            "order_kept": not ({"text_order", "text_lost", "unreadable"} & codes), "message": _msg("readback_ok" if ok else "readback_bad")}


# ------------------------------------------------------------------------------------------------ the page's routes
def _cv_lines(svc):
    from . import matching
    from .cv import manager
    cfg = svc.control()._cfg()
    text, _fname, _note = matching.read_cv(cfg)
    out = [ln for ln in (text or "").splitlines() if ln.strip()]
    seen = set(out)
    try:
        versions = manager.files(cfg)
    except OSError:
        versions = []
    for p, is_main in versions:         # R92-9: a file is made from any of the person's CVs in cvs/, not only the one config.json names (which may not be set)
        t = matching.read_cv({"cv_file": str(p)})[0]
        for ln in (t or "").splitlines():
            if ln.strip() and ln not in seen and not (is_main and text):
                seen.add(ln)
                out.append(ln)
    return out


def _bank_of_profile():
    return _bank.load(paths.profile_dir() / "evidence" / "bank.json")


_bank_loader = _bank_of_profile


def _inside(path):
    """The file as a Path when it exists inside the profile folder, else a plain refusal."""
    try:
        p, base = Path(str(path or "")).resolve(), Path(paths.profile_dir()).resolve()
        p.relative_to(base)
    except (OSError, ValueError):
        return None, {"ok": False, "code": "outside_profile", "message": _msg("outside_profile")["what"], "button": "Choose another file"}
    if not p.is_file():
        return None, {"ok": False, "code": "missing", "message": _msg("missing")["what"], "button": "Choose another file"}
    return p, None


def _route_check(b, svc):
    if b.get("file"):                                       # S69: a file made for a job, checked and remembered with its hash
        return _job_files.route_check(b, svc, _cv_lines(svc), _bank_loader())
    docx, refused = _inside(b.get("docx"))
    if refused:
        return refused
    return check_before_sending(docx, _cv_lines(svc), _bank_loader(), _lang(svc))


def _route_readback(b, svc):
    if b.get("file"):                                       # S70: the PDF beside the Word file made for the job
        rel = str(b.get("file"))
        docx, refused = _job_files.resolve(rel[:-4] + ".docx" if rel.lower().endswith(".pdf") else rel)
        if refused:
            return refused
        pdf = docx.with_suffix(".pdf")
        if not pdf.is_file():
            return {"ok": False, "code": "no_pdf", "message": "No PDF to read back yet. Save your Word file as a PDF, then check.", "button": "Save as PDF"}
        if not _job_files.pdf_ok(pdf):
            return {"ok": False, "code": "not_pdf", "message": "This is not a real PDF.", "button": "Make the PDF again"}
    else:
        docx, refused = _inside(b.get("docx"))
        if refused:
            return refused
        pdf, refused = _inside(b.get("pdf"))
        if refused:
            return refused
    name = str(b.get("name") or "")
    if not name:
        from jf.cv import manager as cvs
        try:
            name = cvs.person_name(svc.control()._cfg()) or ""
        except Exception as e:                                   # noqa: BLE001 - no name known: the check simply skips it
            errlog.warn("export_gate._route_readback", e, "The program carried on with a default.")
            name = ""
    kw = [str(k) for k in (b.get("keywords") or []) if str(k).strip()][:40]
    out = {"ok": True, **ats_readback(docx, pdf, name=name, keywords=kw)}
    out["rows"] = _readback_rows(out, kw)
    if b.get("file"):
        out["read_text"] = _job_files.pdf_read_text(pdf)
    return out


def _readback_rows(rb, keywords):
    """What the reader got, row by row, for the drawn panel: [{id, state ok|bad, code, found?, missing?}]. The words (reason, fix) are the page's, by `code`."""
    codes = {p["code"] for p in rb.get("problems") or []}
    def state(bad):
        return "bad" if bad else "ok"
    rows = [{"id": "name", "state": "ok" if rb.get("name") in (None, True) else "bad", "code": "name_missing" if rb.get("name") is False else ""},
            {"id": "phone", "state": state(not rb.get("phone")), "code": "contact_only_in_header_footer" if "contact_only_in_header_footer" in codes else "contact_missing_in_pdf" if not rb.get("phone") else ""},
            {"id": "email", "state": state(not rb.get("email")), "code": "contact_only_in_header_footer" if "contact_only_in_header_footer" in codes else "contact_missing_in_pdf" if not rb.get("email") else ""},
            {"id": "order", "state": state(not rb.get("order_kept")), "code": "text_order" if "text_order" in codes else "text_lost" if "text_lost" in codes else ""},
            {"id": "headings", "state": "ok" if rb.get("headings") else "bad", "code": "" if rb.get("headings") else "no_headings", "n": len(rb.get("headings") or [])},
            {"id": "layout", "state": state("layout_table" in codes or "text_in_boxes" in codes), "code": "layout_table" if "layout_table" in codes else "text_in_boxes" if "text_in_boxes" in codes else ""}]
    if keywords:
        missing = list(rb.get("missing") or [])
        rows.append({"id": "keywords", "state": state("keywords" in codes), "code": "keywords" if "keywords" in codes else "", "found": [k for k in keywords if k not in missing], "missing": missing})
    for r in rows:                                          # the keys of the words for a bad row (the page holds them, packs/wizard_copy.json send.files)
        if r["state"] == "bad":
            r["reason"], r["fix"] = "rb_r_" + (r["code"] or r["id"]), "rb_f_" + (r["code"] or r["id"])
    return rows


def _route_make_pdf(b, svc):
    return _job_files.route_make_pdf(b, svc)


def _route_job(b, svc):
    return _job_files.route_job(b, svc, _cv_lines(svc), _bank_loader())


def _route_handover(b, svc):
    return _job_files.route_handover(b, svc, _cv_lines(svc), _bank_loader())


def _route_keep_title(b, svc):
    return _job_files.route_keep_title(b, svc, _cv_lines(svc), _bank_loader())


def _route_true(b, svc):
    return _job_files.route_true(b, svc, _cv_lines(svc), _bank_loader(), paths.profile_dir() / "evidence" / "bank.json")


def _need_title():
    return {"ok": False, "code": "need_title", "message": "Say which job the letter is for.", "button": "Choose a job"}


def _cfg_of(svc):
    """The person's settings, or {} when there is no service to ask (a plain call): the letter then uses the defaults."""
    try:
        cfg = svc.control()._cfg()
    except Exception as e:                                       # noqa: BLE001 - no settings readable: defaults
        errlog.warn("export_gate._cfg_of", e, "The program carried on with a default.")
        return {}
    return cfg if isinstance(cfg, dict) else {}


def _route_letter_made(b, svc):
    from .evidence import letter_save
    return {"ok": True, "days": letter_save.made_days()}


def _route_letter_needs(b, svc):
    from . import job_api
    return job_api.handle("needs", b)[1]


def _route_letter_compose(b, svc):
    """{title, employer?, requirements[texts], angle?, name?, greeting?, signoff?} -> letter.compose() plus ok. A bridge comes only from the angle's confirmed bridge line."""
    from .evidence import letter as _letter
    title = str(b.get("title") or "").strip()
    if not title:
        return _need_title()
    bank = _bank_loader()
    bridge = ""
    if b.get("angle"):
        from .evidence import angles as _angles
        try:
            bridge = _angles.Angles().bridge_text(str(b["angle"]), bank)
        except Exception as e:                                   # noqa: BLE001 - an unknown angle: the letter is made without a bridge line
            errlog.warn("export_gate._route_letter_compose", e, "The program carried on with a default.")
            bridge = ""
    name = str(b.get("name") or "")
    if not name:
        from jf.cv import manager as cvs
        try:
            name = cvs.person_name(svc.control()._cfg()) or ""
        except Exception as e:                                   # noqa: BLE001
            errlog.warn("export_gate._route_letter_compose", e, "The program carried on with a default.")
            name = ""
    reqs = [str(r) for r in (b.get("requirements") or []) if str(r).strip()][:40]
    kw = {k: str(b[k]) for k in ("greeting", "signoff") if b.get(k)}
    from . import letter_language
    from .evidence import letter_save
    cfg = _cfg_of(svc)
    cv_text = "\n".join(_cv_lines(svc))
    pick = str(b.get("language") or "")
    choice = pick if pick in ("own", "advert") + letter_language.LANGS else letter_language.choice_of(cfg)
    language = letter_language.resolve(choice, advert_text="\n".join(reqs), cv_text=cv_text)
    out = letter_save.compose(bank, cv_text, reqs, title, str(b.get("employer") or "").strip(), cfg=cfg, name=name, bridge=bridge, language=language, **kw)
    own = letter_language.resolve("own", cv_text=cv_text)
    if own != language:                                      # B7: the fixed lines follow the letter language; say so when the person's own lines are in another one
        out["language_note"] = {"lines": own, "letter": language}
    lang = _lang(svc)
    out["check"] = _localised_check(out.get("check"), lang)
    if isinstance(out.get("pitch"), dict):
        out["pitch"] = dict(out["pitch"], check=_localised_check(out["pitch"].get("check"), lang))
    return {"ok": True, **out}


def _route_letter_check(b, svc):
    """{text, title?, employer?} -> the 'Check before sending' list for a letter as edited."""
    from .evidence import letter as _letter
    name = str(b.get("name") or "")
    if not name:
        from jf.cv import manager as cvs
        try:
            name = cvs.person_name(svc.control()._cfg()) or ""
        except Exception as e:                                   # noqa: BLE001 - no name known: the sign-off is judged by its shape
            errlog.warn("export_gate._route_letter_check", e, "The program carried on with a default.")
            name = ""
    if b.get("mode") == "ai":                               # an AI letter as edited: every fact must be the person's own (letter.trace_ai)
        extra = "\n".join(str(r) for r in (b.get("requirements") or [])[:40])
        return {"ok": True, **_localised_check(_letter.trace_ai(str(b.get("text") or ""), _bank_loader(), "\n".join(_cv_lines(svc)), "", str(b.get("title") or ""), str(b.get("employer") or ""), name=name, advert=extra, requirements=extra.splitlines()), _lang(svc))}
    reqs = [str(r) for r in (b.get("requirements") or [])[:40]]
    return {"ok": True, **_localised_check(_letter.trace_text(str(b.get("text") or ""), _bank_loader(), "\n".join(_cv_lines(svc)), str(b.get("title") or ""), str(b.get("employer") or ""), name=name, requirements=reqs), _lang(svc))}


def _route_files(b, svc):
    """The tailored CVs the page can check: Word files and PDFs in the profile's cv-tailored folder, newest first."""
    folder = Path(paths.profile_dir()) / "cv-tailored"
    found = {"docx": [], "pdf": []}
    try:
        files = sorted((f for f in folder.iterdir() if f.is_file()), key=lambda f: f.stat().st_mtime, reverse=True)
    except OSError:
        files = []
    for f in files:
        kind = f.suffix.lower().lstrip(".")
        if kind in found and len(found[kind]) < 30 and not f.name.startswith("~$"):
            found[kind].append({"name": f.name, "path": str(f)})
    return {"ok": True, **found}


# ------------------------------------------------------------------------------------------------ the AI-written letter (D-34/D-37)
def _ask_local(cfg, prompt):
    """The AI on this PC (the same call the CV tailoring uses; it refuses an address that is not on this PC)."""
    from jf.cv import tailor
    return tailor._ask_ai(cfg, prompt, 0.3)


def _ask_cloud(cfg, prompt, token):
    """A cloud AI, only through the one guarded call and only with a live yes for the task 'letter'."""
    from jf.ai import providers as ai_providers
    setting = ai_providers.setting_from_cfg(cfg)
    return ai_providers.ask_cloud_checked(setting, prompt, cfg, ai_providers.load_key(setting["secret"]), task="letter", consent_token=token)


def _cv_never(cfg):
    """The plain refusal when the person chose 'Never send my CV' for the connected cloud service, else None. The lock is ai_providers.ask_cloud_checked; this is the courtesy that
    says so before any yes is asked for (words: packs/ai_wizard_copy.json letter_never)."""
    from jf import ai_wizard
    from jf.ai import providers as ai_providers
    setting = ai_providers.setting_from_cfg(cfg)
    if ai_providers.send_cv_choice(cfg, setting) != "never" or ai_providers.is_local(setting):
        return None
    from . import i18n
    copy, _errors = ai_wizard._words()
    lang = i18n.language(cfg)
    message = str(copy.get("letter_never") or "").replace("{service}", setting.get("label") or "your cloud AI")
    button = str(copy.get("letter_never_button") or "")
    if lang != i18n.REFERENCE:         # the pack's sentence is the English one; the catalogue rows gate.* say it in the language in force
        message = i18n.t("gate.letter_never", lang, service=setting.get("label") or i18n.t("gate.your_cloud_ai", lang))
        button = i18n.t("gate.letter_never_button", lang)
    return {"ok": False, "code": "cv_never", "message": message, "button": button}


def _route_letter_consent(b, svc):
    """The person said yes to sending THIS letter's lines to their cloud AI: a one-time token, valid ten minutes. Not offered when they chose never to send their CV."""
    from jf.ai import consent
    from .evidence import letter_ai
    cfg = svc.control()._cfg()
    if letter_ai.no_ai(cfg, True):                          # R56-3: no yes is taken for a send that would be refused
        return {"ok": False, "code": "no_ai", "message": letter_ai.MESSAGES["no_ai"], "button": "Use my own sentences"}
    refused = _cv_never(cfg)
    if refused:
        return refused
    return {"ok": True, "token": consent.grant("letter")}


def _cloud_cost(cfg):
    """The price phrase for the cloud service the letter would go to (the one chosen on the Cloud AI card, else Claude); true for that service only."""
    from jf.ai import providers as ai_providers
    return ai_providers.cost_phrase(ai_providers.setting_from_cfg(cfg))


def _cloud_key_missing(cfg):
    """True when the cloud AI is chosen but no key is stored for it (a local service, or one that needs no key, is never 'missing')."""
    from jf.ai import providers as ai_providers
    try:
        setting = ai_providers.setting_from_cfg(cfg)
        if ai_providers.is_local(setting) or not (ai_providers.service(setting.get("provider")) or {}).get("needs_key", True):
            return False
        return not ai_providers.load_key(setting["secret"])
    except Exception as e:                                       # noqa: BLE001 - an unreadable setting: the old answers stand
        errlog.warn("export_gate._cloud_key_missing", e, "The program carried on with a default.")
        return False


def _no_key_answer(lang):
    return {"ok": False, "code": "no_key", "message": _tx("gate.letter_no_key", lang), "button": _tx("gate.letter_no_key_button", lang)}


def _route_letter_mode(b, svc):
    """{set?: 'own'|'ai'} -> {ok, mode}. 'own' (Your own sentences) is the default."""
    from .evidence import letter_ai
    cfg = svc.control()._cfg()
    want = b.get("set")
    if want is None:
        never = _cv_never(cfg)                               # so the page can say 'cannot go to the cloud' before it asks for any yes
        return {"ok": True, "mode": letter_ai.mode_of(cfg), "cv_never": never["message"] if never else "", "no_ai_cloud": letter_ai.no_ai(cfg, True),
                "no_key_cloud": (not letter_ai.no_ai(cfg, True)) and _cloud_key_missing(cfg), "no_key_message": _tx("gate.letter_no_key", _lang(svc)),
                "cloud_cost": _cloud_cost(cfg)}
    if want not in letter_ai.MODES:
        return {"ok": False, "code": "bad_mode", "message": "That is not a letter mode.", "button": "Choose again"}
    new = dict(cfg)
    new["letters"] = dict(cfg.get("letters") if isinstance(cfg.get("letters"), dict) else {}, mode=want)
    svc.control()._save_cfg(new)
    return {"ok": True, "mode": want}


def _route_letter_ai(b, svc):
    """{mode: 'local'|'cloud', consent_token?, title, employer?, requirements[], angle?, notes?, name?} -> letter_ai.write()'s answer. The cloud needs the yes first."""
    from .evidence import letter_ai
    title = str(b.get("title") or "").strip()
    if not title:
        return _need_title()
    cloud = b.get("mode") == "cloud"
    token = str(b.get("consent_token") or "")
    if cloud and not token:
        return {"ok": False, "code": "consent_needed", "message": "Say yes to sending this letter's lines to your cloud AI first. Nothing was sent.", "button": "Ask me"}
    cfg = svc.control()._cfg()
    if letter_ai.no_ai(cfg, cloud):                          # nothing is asked of an AI that is not there
        return {"ok": False, "code": "no_ai", "message": letter_ai.MESSAGES["no_ai"], "button": "Use my own sentences"}
    if cloud:
        refused = _cv_never(cfg)                              # a letter is made from lines of the CV: with 'Never send my CV' it cannot go to the cloud
        if refused:
            return refused
    bank = _bank_loader()
    bridge = ""
    if b.get("angle"):
        from .evidence import angles as _angles
        try:
            bridge = _angles.Angles().bridge_text(str(b["angle"]), bank)
        except Exception as e:                                   # noqa: BLE001 - an unknown angle: the letter is made without a bridge line
            errlog.warn("export_gate._route_letter_ai", e, "The program carried on with a default.")
            bridge = ""
    name = str(b.get("name") or "")
    if not name:
        from jf.cv import manager as cvs
        try:
            name = cvs.person_name(cfg) or ""
        except Exception as e:                                   # noqa: BLE001
            errlog.warn("export_gate._route_letter_ai", e, "The program carried on with a default.")
            name = ""
    reqs = [str(r) for r in (b.get("requirements") or []) if str(r).strip()][:40]
    ask = (lambda prompt: _ask_cloud(cfg, prompt, token)) if cloud else (lambda prompt: _ask_local(cfg, prompt))
    from . import letter_language
    cv_text = "\n".join(_cv_lines(svc))
    pick = str(b.get("language") or "")                    # P6.4g: this letter only; blank = the saved choice
    choice = pick if pick in ("own", "advert") + letter_language.LANGS else letter_language.choice_of(cfg)
    language = letter_language.resolve(choice, advert_text="\n".join(reqs), cv_text=cv_text)
    r = letter_ai.write(bank, cv_text, reqs, title, str(b.get("employer") or "").strip(), ask, name=name, bridge=bridge, notes=str(b.get("notes") or ""), language=language)
    if isinstance(r, dict) and r.get("ok"):
        r["language"] = language
        r["check"] = _localised_check(r.get("check"), _lang(svc))
    elif cloud and isinstance(r, dict) and r.get("code") == "ai_failed" and _cloud_key_missing(cfg):
        return _no_key_answer(_lang(svc))                       # no key stored: say what to do, not only that the AI did not write
    return r


# ------------------------------------------------------------------------------------------------ saving, versions, size and style (D-34/D-37 part 3)
def _name_of(b, svc):
    name = str(b.get("name") or "")
    if not name:
        from jf.cv import manager as cvs
        try:
            name = cvs.person_name(svc.control()._cfg()) or ""
        except Exception as e:                                   # noqa: BLE001 - no name known: the sign-off is judged by its shape
            errlog.warn("export_gate._name_of", e, "The program carried on with a default.")
            name = ""
    return name


def _route_letter_save(b, svc):
    """{text, job_key, title, employer?, mode?: 'own'|'ai', requirements?[]} -> letter_save.save(): the file pair, the overlap figure, or code 'blocked'."""
    from .evidence import letter_save
    title = str(b.get("title") or "").strip()
    if not title or not str(b.get("job_key") or "").strip():
        return _need_title()
    cfg = svc.control()._cfg()
    mode = "ai" if b.get("mode") == "ai" else "own"
    extra = "\n".join(str(r) for r in (b.get("requirements") or [])[:40])
    return letter_save.save(str(b.get("text") or ""), _bank_loader(), "\n".join(_cv_lines(svc)), str(b["job_key"]), title, str(b.get("employer") or "").strip(), name=_name_of(b, svc),
                            mode=mode, extra=extra, size=letter_save.size_of(cfg), style=letter_save.style_of(cfg))


def _route_letter_versions(b, svc):
    from .evidence import letter_save
    return {"ok": True, "versions": letter_save.versions(str(b.get("job_key") or ""))}


def _route_letter_compare(b, svc):
    from .evidence import letter_save
    return letter_save.compare(str(b.get("job_key") or ""), b.get("a"), b.get("b"))


def _route_letter_undo(b, svc):
    from .evidence import letter_save
    return letter_save.undo(str(b.get("job_key") or ""))


def _route_letter_style(b, svc):
    """{size?: 2|4|6, style?: 'must'|'strong'|'bridge'} -> {ok, size, style}: remembered in config.json under letters."""
    from .evidence import letter_save
    cfg = svc.control()._cfg()
    new = dict(cfg)
    letters = dict(cfg.get("letters") if isinstance(cfg.get("letters"), dict) else {})
    if "size" in b:
        if b["size"] not in letter_save.SIZES or isinstance(b["size"], bool):
            return {"ok": False, "code": "bad_size", "message": letter_save.MESSAGES["bad_size"], "button": "Choose again"}
        letters["size"] = b["size"]
    if "style" in b:
        if b["style"] not in letter_save.STYLES:
            return {"ok": False, "code": "bad_style", "message": letter_save.MESSAGES["bad_style"], "button": "Choose again"}
        letters["style"] = b["style"]
    if "language" in b:
        from . import letter_language
        if b["language"] not in ("own", "advert") + letter_language.LANGS:
            return {"ok": False, "code": "bad_language", "message": "That is not a language Job Finder writes letters in.", "button": "Choose again"}
        letters["language"] = b["language"]
    if "size" in b or "style" in b or "language" in b:
        new["letters"] = letters
        svc.control()._save_cfg(new)
    from . import letter_language as _ll
    return {"ok": True, "size": letter_save.size_of(new), "style": letter_save.style_of(new), "language": _ll.choice_of(new)}


# ------------------------------------------------------------------------------------------------ a short note to one person (S80, F-15.17, J4.8)
# Nothing here sends anything. Copy records the text and the day; I sent it records the day and, only when the person said yes, a follow-up task.
def _note_ctx(b, svc):
    """(contacts, person, job) for a note route; a plain refusal when the person is not there."""
    from .tracker import store
    contacts = store.load_contacts(paths.P("tracker"))
    person = (contacts.get("contacts") or {}).get(str(b.get("id") or ""))
    if person is None:
        return contacts, None, None
    reqs = [str(r) for r in (b.get("requirements") or []) if str(r).strip()][:40]
    return contacts, person, {"key": str(b.get("job_key") or ""), "title": str(b.get("title") or "").strip(), "employer": str(b.get("employer") or "").strip(), "requirements": reqs}


def _note_gone():
    return {"ok": False, "code": "not_found", "message": "That person is not in your list any more. Nothing was changed.", "button": "Close"}


def _note_lang(svc):
    from . import i18n
    return i18n.language(_cfg_of(svc))


def _note_signoff(svc):
    outreach = _cfg_of(svc).get("outreach")
    outreach = outreach if isinstance(outreach, dict) else {}
    return str(outreach.get("signoff") or outreach.get("full_name") or "").strip()


def _note_state(b, svc, person, job, text, ai=()):
    from .tracker import note
    return note.check(text, _bank_loader(), "\n".join(_cv_lines(svc)), job["title"], job["employer"], job["requirements"], name=str(person.get("name") or ""), ai=ai,
                      signoff=_note_signoff(svc), lang=_note_lang(svc))


def _route_note_build(b, svc):
    """note/build {id, job_key, title, employer, requirements[], chosen?, skip?[]} -> the built note (text, lines with their source, count, flags), its check and the cards for Use a different line."""
    from .tracker import note
    _contacts, person, job = _note_ctx(b, svc)
    if person is None:
        return _note_gone()
    bank, cv = _bank_loader(), "\n".join(_cv_lines(svc))
    skip = [str(s) for s in (b.get("skip") or [])][:20]
    built = note.build(str(person.get("name") or ""), job["title"], job["employer"], job["requirements"], bank, cv, signoff=_note_signoff(svc), chosen=b.get("chosen"), skip=skip, lang=_note_lang(svc))
    saved = next((d for d in person.get("drafts") or [] if d.get("job_key") == job["key"]), None)
    return {"ok": True, **built, "check": _note_state(b, svc, person, job, built["text"]), "nothing_sent": True, "ai": _note_ai_state(svc),
            "saved": ({"text": saved.get("text", ""), "copied_at": saved.get("copied_at"), "sent_at": saved.get("sent_at")} if saved and saved.get("text") else None)}


def _note_ai_state(svc):
    """What the optional help can use (E10): the AI on this PC (no question), a cloud AI (one question first), or nothing (no button)."""
    from jf.ai import providers as ai_providers
    from .evidence import letter_ai
    cfg = _cfg_of(svc)
    try:
        label = str(ai_providers.setting_from_cfg(cfg).get("label") or "")
    except Exception as e:                                        # noqa: BLE001 - no provider settings: no button
        errlog.warn("export_gate._note_ai_state", e, "The program carried on with a default.")
        label = ""
    return {"local": not letter_ai.no_ai(cfg, False), "cloud": not letter_ai.no_ai(cfg, True), "provider": label}


def _route_note_swap(b, svc):
    """note/swap {id, job_key, title, employer, requirements[], current?} -> up to five other own sentences that fit, each with its source (no AI)."""
    from .tracker import note
    _contacts, person, job = _note_ctx(b, svc)
    if person is None:
        return _note_gone()
    cur = [str(b["current"])] if b.get("current") else []
    return {"ok": True, "candidates": note.candidates(_bank_loader(), "\n".join(_cv_lines(svc)), job["requirements"], note.OWN_MAX, skip=cur)}


def _route_note_check(b, svc):
    """note/check {id, text, title, employer, requirements[], ai?[]} -> the check of the note as edited; the text is cut to 300 first."""
    from .tracker import note
    contacts, person, job = _note_ctx(b, svc)
    if person is None:
        return _note_gone()
    text, was_cut = note.cut(str(b.get("text") or ""))
    if b.get("save") and job["key"] and text.strip():                 # edits are saved as you type (S80 E4); nothing leaves the PC
        from .tracker import store
        note.save_draft(person, job["key"], text, [], str(b.get("today") or ""))
        store.save_contacts(contacts, paths.P("tracker"))
    return {"ok": True, "text": text, "cut": was_cut, "check": _note_state(b, svc, person, job, text, ai=[str(s) for s in (b.get("ai") or [])][:3])}


def _route_note_copy(b, svc):
    """note/copy {id, job_key, text, today, ...} -> records the text and the day on the person; refused above 300 characters or with a red line. The page puts the text on the clipboard."""
    from .tracker import note, store
    contacts, person, job = _note_ctx(b, svc)
    if person is None:
        return _note_gone()
    text = str(b.get("text") or "")
    state = _note_state(b, svc, person, job, text, ai=[str(s) for s in (b.get("ai") or [])][:3])
    if not state["can_copy"]:
        return {"ok": False, "code": "blocked", "message": note.words(_note_lang(svc)).get("blocked", ""), "button": "Edit the note", "check": state}
    note.mark_copied(person, job["key"], text, str(b.get("today") or ""))
    store.save_contacts(contacts, paths.P("tracker"))
    return {"ok": True, "text": text, "nothing_sent": True, "message": note.words(_note_lang(svc)).get("copied", ""), "check": state}


def _route_note_sent(b, svc):
    """note/sent {id, job_key, today, task?, days?} -> the day the person says they sent it (their word; Job Finder sent nothing). With task true (their yes) also a follow-up task
    'Follow up with {first name}' in `days` days (7 by default). The answer carries what Undo needs (`before`, `task`)."""
    from datetime import date, timedelta
    from .tracker import model, note, store, tasks
    contacts, person, job = _note_ctx(b, svc)
    if person is None:
        return _note_gone()
    today = str(b.get("today") or date.today().isoformat())
    try:
        before = note.mark_sent(person, job["key"], today)
    except KeyError:
        return {"ok": False, "code": "not_copied", "message": note.words(_note_lang(svc)).get("copy_first", "Copy the note first."), "button": "Close"}
    out = {"ok": True, "before": before, "task": None}
    folder = paths.P("tracker")
    if b.get("task") is True:
        try:
            days = max(1, min(60, int(b.get("days") or 7)))
            due = (date.fromisoformat(today) + timedelta(days=days)).isoformat()
            apps = store.load_applications(folder)
            first = note.first_name(person.get("name")) or str(person.get("name") or "")
            out["task"] = tasks.add_task(apps, note.words(_note_lang(svc)).get("task", "").replace("{first}", first), due, job["key"] or None, str(b["id"]))
            store.save_applications(apps, folder)
        except (ValueError, model.Refused):
            return {"ok": False, "code": "invalid", "message": "The follow-up could not be added. Nothing was changed.", "button": "Close"}
    store.save_contacts(contacts, folder)
    return out


def _route_note_sent_undo(b, svc):
    """note/sent_undo {id, job_key, before?, task_id?}: puts the sent day back to what it was and removes the task the press made."""
    from .tracker import note, store, tasks
    contacts, person, job = _note_ctx(b, svc)
    if person is None:
        return _note_gone()
    folder = paths.P("tracker")
    note.unmark_sent(person, job["key"], b.get("before"))
    if b.get("task_id"):
        apps = store.load_applications(folder)
        try:
            tasks.remove_task(apps, str(b["task_id"]))
            store.save_applications(apps, folder)
        except (KeyError, ValueError):
            pass
    store.save_contacts(contacts, folder)
    return {"ok": True}


def _route_note_consent(b, svc):
    """The person said yes to sending THIS job's advert text (never the CV, entries, name or contact details) to their cloud AI for a note sentence: a one-time token."""
    from jf.ai import consent
    return {"ok": True, "token": consent.grant("note")}


def _route_note_ai(b, svc):
    """note/ai {mode: 'local'|'cloud', consent_token?, title, employer, requirements[], id} -> one sentence about the role from the advert text only ('Suggested, from the advert').
    The cloud needs the yes first; nothing is asked when no AI is set up. The sentence is checked like any other (note/check with ai=[text])."""
    from .evidence import letter_ai
    from .tracker import note
    _contacts, person, job = _note_ctx(b, svc)
    if person is None:
        return _note_gone()
    cloud = b.get("mode") == "cloud"
    token = str(b.get("consent_token") or "")
    if cloud and not token:
        return {"ok": False, "code": "consent_needed", "message": "Say yes to sending the advert text first. Nothing was sent.", "button": "Ask me"}
    cfg = _cfg_of(svc)
    if letter_ai.no_ai(cfg, cloud):
        return {"ok": False, "code": "no_ai", "message": letter_ai.MESSAGES["no_ai"], "button": "Close"}
    ask = (lambda prompt: _ask_cloud_note(cfg, prompt, token)) if cloud else (lambda prompt: _ask_local(cfg, prompt))
    from jf.cv import manager as cvs
    try:
        mine = cvs.person_name(cfg) or ""
    except Exception as e:                                       # noqa: BLE001
        errlog.warn("export_gate._route_note_ai", e, "The program carried on with a default.")
        mine = ""
    forbidden = [str(person.get("name") or ""), mine, str(person.get("email") or ""), str(person.get("linkedin_url") or "")] + letter_ai.phones("\n".join(_cv_lines(svc)))
    out = note.ai_sentence(ask, job["title"], job["employer"], job["requirements"], forbidden=forbidden, lang=_note_lang(svc))
    if out.get("ok"):
        out["check"] = _note_state(b, svc, person, job, out["text"], ai=[out["text"]])
    return out


def _ask_cloud_note(cfg, prompt, token):
    from jf.ai import providers as ai_providers
    setting = ai_providers.setting_from_cfg(cfg)
    return ai_providers.ask_cloud_checked(setting, prompt, cfg, ai_providers.load_key(setting["secret"]), task="note", consent_token=token)


def _route_note_copy_words(b, svc):
    from .tracker import note
    w = note.words(_note_lang(svc))
    return {"ok": bool(w), "copy": w}


def _write_locked(fn):
    """Keep contact and tracker snapshots fresh for note routes that write either file."""
    from functools import wraps

    @wraps(fn)
    def run(b, svc):
        from jf.web import server as S
        with S._WRITE_LOCK:
            return fn(b, svc)
    return run


ROUTES = {"note/build": _route_note_build, "note/swap": _route_note_swap, "note/check": _write_locked(_route_note_check), "note/copy": _write_locked(_route_note_copy), "note/sent": _write_locked(_route_note_sent),
          "note/sent_undo": _write_locked(_route_note_sent_undo), "note/consent": _route_note_consent, "note/ai": _route_note_ai, "note/copy_words": _route_note_copy_words,
          "letter/needs": _route_letter_needs, "letter/made": _route_letter_made, "letter/save": _route_letter_save, "letter/versions": _route_letter_versions, "letter/compare": _route_letter_compare, "letter/undo": _route_letter_undo,
          "letter/style": _route_letter_style, "export/files": _route_files, "export/check": _route_check, "export/job": _route_job, "export/make_pdf": _route_make_pdf, "export/handover": _route_handover, "export/keep_title": _route_keep_title, "export/true": _route_true, "export/readback": _route_readback, "letter/compose": _route_letter_compose, "letter/check": _route_letter_check, "letter/ai": _route_letter_ai, "letter/consent": _route_letter_consent, "letter/mode": _route_letter_mode}
