"""'Check the files' (S69, BM.2 + P5.5) and 'See what it reads' (S70, BM.3): the files made for ONE job, each checked against the person's own CV and confirmed answers, the result kept
beside the file's SHA-256 so a file changed afterwards says so, and the one door a download or copy goes through. Routes (merged into jf.setup_api.ROUTES by jf.export_gate):

  export/job        {key, cv?}            -> {ok, cards[{kind, name, file, chip, checked_at, ...}], empty}           (reads state only; no file is opened)
  export/check      {key, file}           -> {ok, chip, blocked, rows, titles, fine, sha256, checked_at, message}     ({docx} alone is the older route in export_gate)
  export/handover   {key, file}           -> {ok, name, b64, sha256}  or  {ok: False, code, message, button} and no file content
  export/keep_title {key, file, title}    -> {ok}                                                                    (a yes for this file only)
  export/true       {key, file, text}     -> {ok}                                                                    ('It is true': one confirmed entry)
  export/readback   {key, file}           -> as {docx, pdf} plus `read_text` (the PDF's text as a reader sees it)

Only files in cv-tailored/ and cover_letters/ are opened (never a path with '..'). Nothing here goes online, no AI is used, and no CV or letter text is written to a log."""
from jf.core.text import read_text_file
import base64
import hashlib
import json
import re
from pathlib import Path

from jf import bank as _bank
from jf.core import paths
from jf.cv import pdf as _px
from jf.core import safefile
from .evidence import check as _check, letter as _letter
from jf.core import errlog

FOLDERS = ("cv-tailored", "cover_letters")
CHIPS = ("ok", "fix", "read", "none", "stale")
SOURCE_LABEL = {"cv": "From your CV", "you": "From you", "typed": "Typed by you in the Tailor", "fixed": "From you", "none": "None yet"}


def _refuse(code, what, button="Close", why=""):
    return {"ok": False, "code": code, "message": what, "why": why, "button": button}


def _safe_key(key):
    return re.sub(r"[^\w.-]+", "_", str(key or ""))[:120]


def _state_file(key):
    return Path(paths.profile_dir()) / "state" / "checks" / f"{_safe_key(key)}.json"


def _load_state(key):
    data, ok = safefile.read_json(_state_file(key), lambda d: not isinstance(d, dict))
    data = data if ok and isinstance(data, dict) else {}
    return data if isinstance(data.get("files"), dict) else {"schema": 1, "files": {}}


def _store_state(key, data):
    f = _state_file(key)
    f.parent.mkdir(parents=True, exist_ok=True)
    safefile.write_atomic(f, json.dumps(data, indent=1, ensure_ascii=False))


def resolve(file):
    """`cv-tailored/x.docx` -> Path inside the profile, or a refusal. A path with '..', an absolute path, another folder, or a missing file is refused."""
    rel = str(file or "").replace("\\", "/")
    parts = rel.split("/")
    if len(parts) != 2 or parts[0] not in FOLDERS or ".." in parts or not parts[1] or parts[1].startswith("~$"):
        return None, _refuse("outside_profile", "That file is not one Job Finder made for a job, so it was not opened.", "Choose another file")
    p = Path(paths.profile_dir()) / parts[0] / parts[1]
    if not p.is_file():
        return None, _refuse("missing", "The file was not found.", "Choose another file")
    return p, None


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_text(path):
    """The lines of a Word file (body, boxes, header, footer, notes) or a .txt letter: one reader for both. Raises OSError when the file cannot be read."""
    p = Path(path)
    if p.suffix.lower() == ".txt":
        return [ln for ln in read_text_file(p).splitlines() if ln.strip()]
    d = _px.read_docx(p)
    return [t for t in d["body"] + d["boxes"] + d["header"] + d["footer"] + d["notes"] if str(t).strip()]


def _basis(cv_lines, bank):
    """What the result depends on besides the file: the CV and the confirmed answers. A change to either makes the stored result old (S69.29)."""
    ids = sorted(s.get("id", "") + s.get("text", "") for s in _bank.confirmed(bank))
    return hashlib.sha256(("\n".join(cv_lines) + "\x00" + "\x00".join(ids)).encode("utf-8")).hexdigest()


def _kind_of(rel):
    return "letter" if rel.startswith("cover_letters/") else "pdf" if rel.lower().endswith(".pdf") else "cv"


def _sources_of(path):
    s = Path(str(path)[:-len(Path(path).suffix)] + ".sources.json")
    data, ok = safefile.read_json(s, lambda d: not isinstance(d, dict)) if s.is_file() else ({}, True)
    return data if ok and isinstance(data, dict) else {}


WHY_CODES = ("lead_empty", "not_confirmed", "not_word", "fact_date", "fact_number", "fact_name", "letter_line", "letter_fig")


def _why(p, lang):
    """The reason a line is red, in the person's language (R96-1): the code names a catalogue row; a problem with no code keeps its own words."""
    if lang and p.get("code") in WHY_CODES:
        from . import i18n
        return {
            "lead_empty": lambda: i18n.t("gate.why.lead_empty", lang, fig=p.get("fig", "")),
            "not_confirmed": lambda: i18n.t("gate.why.not_confirmed", lang, fig=p.get("fig", "")),
            "not_word": lambda: i18n.t("gate.why.not_word", lang, fig=p.get("fig", "")),
            "fact_date": lambda: i18n.t("gate.why.fact_date", lang, fig=p.get("fig", "")),
            "fact_number": lambda: i18n.t("gate.why.fact_number", lang, fig=p.get("fig", "")),
            "fact_name": lambda: i18n.t("gate.why.fact_name", lang, fig=p.get("fig", "")),
            "letter_line": lambda: i18n.t("gate.why.letter_line", lang, fig=p.get("fig", "")),
            "letter_fig": lambda: i18n.t("gate.why.letter_fig", lang, fig=p.get("fig", "")),
        }[p["code"]]()
    return p.get("detail") or p.get("kind", "")


def _rows_of(listing, problems, lang=None):
    """The red rows first (a fact or line in no source), then the lines that are fine."""
    red = [{"text": p["text"], "source": "none", "label": SOURCE_LABEL["none"], "state": "red", "facts": [], "detail": _why(p, lang)} for p in problems]
    seen = {r["text"] for r in red}
    fine = []
    for r in listing:
        if r["text"] in seen:
            continue
        row = {"text": r["text"], "source": r["source"], "label": SOURCE_LABEL.get(r["source"], r["label"]), "state": "red" if r["source"] == "none" else "fine",
               "facts": [{"kind": f.get("kind", ""), "span": f.get("span", ""), "where": f.get("where", "")} for f in r.get("facts", [])], "detail": ""}
        if r.get("parts"):
            row["parts"] = r["parts"]
        (red if row["state"] == "red" else fine).append(row)
    whole = [r for r in red if len(r["text"]) > 12]
    for frag in [r for r in red if len(r["text"]) <= 12]:          # a year or a figure that is its own problem but sits inside another red line: one row, the fact beside it
        host = next((w for w in whole if frag["text"] in w["text"]), None)
        if host is not None:
            host["facts"].append({"kind": "date" if re.fullmatch(r"(?:19|20)\d\d", frag["text"]) else "number", "span": frag["text"], "where": ""})
            red.remove(frag)
    return red + fine


def pdf_ok(path):
    """True only for a file that starts as a PDF and that a reader can open; text renamed .pdf is never a pass."""
    try:
        with open(path, "rb") as f:
            if b"%PDF-" not in f.read(1024):
                return False
        _px.pdf_text(path)
        return True
    except Exception as e:                                    # noqa: BLE001 - any failure to read it means it is not one
        errlog.warn("job_files.pdf_ok", e, "The program carried on with a default.")
        return False


def pdf_state(word):
    """The PDF beside a Word file: {exists, stale (older than the Word file), valid (a real PDF)}."""
    pdf = Path(word).with_suffix(".pdf")
    if not pdf.is_file():
        return {"exists": False, "stale": False, "valid": False}
    return {"exists": True, "stale": pdf.stat().st_mtime + 1 < Path(word).stat().st_mtime, "valid": pdf_ok(pdf)}


def export_pdf(docx, pdf):
    return _px.export_cv_pdf(docx, pdf)


def _g_norm(t):
    from . import export_gate
    return export_gate._norm(t)


def run_check(key, rel, svc, cv_lines, bank):
    """The gate on one file as it is now. -> the card's answer; the result is stored with the file's hash. Never raises for a file problem."""
    path, refused = resolve(rel)
    if refused:
        return refused
    if not cv_lines:
        from . import export_gate as _eg, i18n
        lg = _eg._lang(svc)
        return _refuse("nosource", i18n.t("gate.nosource.what", lg), i18n.t("gate.nosource.button", lg), i18n.t("gate.nosource.why", lg))
    try:
        digest = sha256(path)
        kind = _kind_of(rel)
        if kind == "letter":
            lines = read_text(path)
            letter_text = chr(10).join(lines)                     # returned so Copy letter can put exactly the checked text on the clipboard
            meta = _sources_of(path)
            from jf.cv.manager import person_name
            try:
                name = person_name(svc.control()._cfg()) or ""
            except Exception as e:                                   # noqa: BLE001 - no name known: the sign-off is judged by its shape
                errlog.warn("job_files.run_check", e, "The program carried on with a default.")
                name = ""
            title, employer = str(meta.get("title") or ""), str(meta.get("employer") or "")
            cv_text = "\n".join(cv_lines)
            requirements = meta.get("requirements")
            requirements = [r for r in requirements if isinstance(r, str)] if isinstance(requirements, list) else []
            if meta.get("mode") == "ai":
                from . import export_gate as _gate
                saved_rows = meta.get("sentences")
                saved_rows = saved_rows if isinstance(saved_rows, list) else []
                saved_ai = {r["text"] for r in saved_rows if isinstance(r, dict) and r.get("source") == "ai" and isinstance(r.get("text"), str)}
                out = _letter.trace_ai(letter_text, bank, cv_text, title=title, employer=employer, name=name,
                                       advert="\n".join(requirements), requirements=requirements)
                out = _gate._localised_check(out, _gate._lang(svc))
            else:
                saved_ai = set()
                out = _letter.trace_text(letter_text, bank, cv_text, title, employer, name=name, requirements=requirements)
            problems = []
            for row in out["rows"]:
                if row["source"] == "none" or (row["source"] == "ai" and row["text"] not in saved_ai):
                    problems.append({"text": row["text"], "detail": "This line is not in your CV or your entries.", "code": "letter_line"})
                elif row.get("amber"):  # the editor calls for review when an AI sentence combines evidence from multiple lines
                    problems.append({"text": row["text"], "detail": row["label"]})
            listing, warns = out["rows"], []
            extra = _letter_facts(lines, cv_lines, bank)
            problems += [p for p in extra if p["text"] not in {q["text"] for q in problems}]
        else:
            letter_text = ""
            from . import export_gate as _g
            out = _g.check_before_sending(path, cv_lines, bank, _g._lang(svc))
            problems, listing, warns = out["problems"], out["list"], out["title_warnings"]
    except Exception as e:                      # noqa: BLE001 - a file that cannot be read (locked, damaged, not a Word file) is never a pass
        errlog.record("check the files", exc=RuntimeError("read failed"), detail=f"{type(e).__name__} on {Path(rel).name}")        # the file's name and the kind of error only: never a line of a CV or a letter
        return _refuse("unreadable", f"{Path(rel).name} could not be read.", "Try again", "It may be open in another program or damaged.")
    from . import export_gate as _g2
    rows = _rows_of(listing, problems, _g2._lang(svc))
    if kind == "cv" and warns:                       # a line that is the CV's line except for a changed job title is the title warning (amber), not a missing source (S69.7)
        cvn = {_g_norm(t) for t in cv_lines}
        for r in rows:
            for w in warns:
                if r["state"] == "red" and w.get("title") and w.get("cv_title") and w["title"] in r["text"] and _g_norm(r["text"].replace(w["title"], w["cv_title"])) in cvn:
                    r["state"], r["source"], r["label"] = "fine", "cv", SOURCE_LABEL["cv"]
    data = _load_state(key)
    kept = set((data["files"].get(rel) or {}).get("kept_titles", []))
    titles = [{"text": w["text"], "file_title": w.get("title", ""), "cv_title": w.get("cv_title", ""), "kept": w.get("title", "") in kept} for w in warns]
    red = sum(1 for r in rows if r["state"] == "red")
    amber = sum(1 for t in titles if not t["kept"])
    chip = "fix" if red else "read" if amber else "ok"
    from datetime import datetime
    when = datetime.now().isoformat(timespec="seconds")
    entry = {"sha256": digest, "basis": _basis(cv_lines, bank), "checked_at": when, "chip": chip, "red": red, "amber": amber, "kept_titles": sorted(kept)}
    data["files"][rel] = entry
    try:
        _store_state(key, data)
    except OSError:                                            # the result is still shown; it will simply be read again next time
        pass
    return {"ok": True, "key": key, "file": rel, "name": path.name, "kind": kind, "chip": chip, "blocked": bool(red), "rows": rows, "titles": titles,
            "fine": sum(1 for r in rows if r["state"] == "fine"), "red": red, "amber": amber, "sha256": digest, "checked_at": when, "text": letter_text,
            "pdf": pdf_state(path) if kind == "cv" else None}


def _letter_facts(lines, cv_lines, bank):
    """Figures in no source and a claim put at the wrong employer (S69.9, S69.10): the checks the letter screen already had, now part of the one gate."""
    from jf.cv import cover_check as _cc
    text, cv = "\n".join(lines), "\n".join(cv_lines)
    out = []
    statements = " ".join(s["text"] for s in _bank.confirmed(bank))
    for fig in _cc.unvouched(text, cv, statements):
        sent = next((ln for ln in lines if fig in ln), fig)
        out.append({"text": sent, "detail": f"The figure {fig} is not in your CV or your entries.", "code": "letter_fig", "fig": fig})
    try:
        roles, _rest = _cc.cv_roles(cv)
        for msg in _cc.misplaced(text, roles) if roles else []:
            out.append({"text": msg.split(":")[0], "detail": msg})
    except (ValueError, KeyError, IndexError, TypeError):    # a CV layout it cannot read: no employer check, the other checks still stand
        pass
    return out


def _chip_of(key, rel, cv_lines, bank):
    """The chip a file shows without running the check: from the stored result, 'Changed since checked' when the file, the CV or the answers changed, else 'Not checked yet'."""
    e = _load_state(key)["files"].get(rel)
    if not e:
        return "none", ""
    path, refused = resolve(rel)
    if refused:
        return "none", ""
    try:
        same = sha256(path) == e.get("sha256") and e.get("basis") == _basis(cv_lines, bank)
    except OSError:
        return "none", ""
    return (e.get("chip") if same and e.get("chip") in CHIPS else "stale"), e.get("checked_at", "")


def letter_keys(key, title="", employer=""):
    """The keys a job's letters may be saved under: the job's own key and the letter screen's 'title|employer' (lower case)."""
    keys = [str(key)] if key else []
    if str(title or "").strip() or str(employer or "").strip():
        k = (str(title or "").strip() + "|" + str(employer or "").strip()).lower()
        if k not in keys:
            keys.append(k)
    return keys


def job_cards(key, cv_name, cv_lines, bank, title="", employer=""):
    """One card per file made for this job: the CV (newest first), its PDF, and each saved letter. Chips come from the stored results."""
    from .evidence import letter_save
    cards = []
    folder = Path(paths.profile_dir()) / "cv-tailored"
    name = Path(str(cv_name or "")).name
    if name and (folder / name).is_file():
        rel = f"cv-tailored/{name}"
        chip, when = _chip_of(key, rel, cv_lines, bank)
        cards.append({"kind": "cv", "name": name, "file": rel, "chip": chip, "checked_at": when})
        pdf = (folder / name).with_suffix(".pdf")
        if pdf.is_file():
            e = _load_state(key)["files"].get(rel) or {}
            st = pdf_state(folder / name)
            chip = "fix" if not st["valid"] else "stale" if st["stale"] else ("ok" if e.get("chip") == "ok" else "none")
            cards.append({"kind": "pdf", "name": pdf.name, "file": f"cv-tailored/{pdf.name}", "chip": chip, "checked_at": e.get("checked_at", ""), "stale": st["stale"], "valid": st["valid"]})
    seen = set()
    for v in [x for k in letter_keys(key, title, employer) for x in reversed(letter_save.versions(k))]:
        rel = str(v.get("file") or "")
        if rel in seen:
            continue
        seen.add(rel)
        if rel.startswith("cover_letters/") and resolve(rel)[0]:
            chip, when = _chip_of(key, rel, cv_lines, bank)
            cards.append({"kind": "letter", "name": Path(rel).name, "file": rel, "chip": chip, "checked_at": when})
    return cards


# ------------------------------------------------------------------------------------------------ the routes (called through jf.export_gate)
def route_job(b, svc, cv_lines, bank):
    cards = job_cards(b.get("key"), b.get("cv"), cv_lines, bank, b.get("title", ""), b.get("employer", ""))
    return {"ok": True, "cards": cards, "empty": not cards, "nosource": not cv_lines}


def route_check(b, svc, cv_lines, bank):
    return run_check(b.get("key"), str(b.get("file") or ""), svc, cv_lines, bank)


def route_handover(b, svc, cv_lines, bank):
    """The one door for Download and Copy: the gate runs on the file as it is NOW; a red row answers a refusal with no file content; a pass returns exactly the bytes that were checked."""
    key, rel = b.get("key"), str(b.get("file") or "")
    path, refused = resolve(rel)
    if refused:
        return refused
    if rel.lower().endswith(".pdf"):                         # a PDF is only made from a Word file that passed: its Word file is the one checked
        if not pdf_ok(path):
            return _refuse("not_pdf", "This is not a real PDF.", "Make the PDF again", "The file does not open as a PDF.")
        word = rel[:-4] + ".docx"
        if resolve(word)[0] is None:
            return _refuse("no_word", "There is no Word file for this PDF to be checked against.", "Make the PDF again")
        if resolve(word)[0].stat().st_mtime > path.stat().st_mtime + 1:
            return _refuse("pdf_old", "The PDF is older than the Word file.", "Make the PDF again")
        res = run_check(key, word, svc, cv_lines, bank)
    else:
        res = run_check(key, rel, svc, cv_lines, bank)
    if not res.get("ok"):
        return res
    if res["blocked"]:
        return {"ok": False, "code": "blocked", "message": f"Not handed over: {res['red']} lines are not in your CV or your entries.", "why": "", "button": "Fix the first line"}
    try:
        data = path.read_bytes()
    except OSError:
        return _refuse("unreadable", f"{path.name} could not be read.", "Try again", "It may be open in another program or damaged.")
    if not rel.lower().endswith(".pdf") and hashlib.sha256(data).hexdigest() != res["sha256"]:      # changed between the check and the read: check again, hand over nothing
        return _refuse("changed", f"{path.name} changed while it was checked.", "Check again")
    return {"ok": True, "name": path.name, "b64": base64.b64encode(data).decode("ascii"), "sha256": hashlib.sha256(data).hexdigest()}


def route_keep_title(b, svc, cv_lines, bank):
    key, rel, title = b.get("key"), str(b.get("file") or ""), str(b.get("title") or "")
    path, refused = resolve(rel)
    if refused or not title:
        return refused or _refuse("no_title", "Say which title.", "Close")
    data = _load_state(key)
    e = data["files"].setdefault(rel, {})
    e["kept_titles"] = sorted(set(e.get("kept_titles", [])) | {title})         # this file only
    _store_state(key, data)
    return run_check(key, rel, svc, cv_lines, bank)


def route_true(b, svc, cv_lines, bank, bank_path):
    """'It is true': the line becomes one confirmed entry of the person's, exactly as written, then the check runs again. One line, never all."""
    text = " ".join(str(b.get("text") or "").split())
    if not text:
        return _refuse("no_text", "Say which line.", "Close")
    try:
        st = _bank.add(bank, text, "did")
        _bank.confirm(bank, st["id"])
        _bank.save(bank_path, bank)
    except (ValueError, OSError) as e:
        return _refuse("bank", str(e) if isinstance(e, ValueError) else "Your entries could not be saved.", "Close")
    res = run_check(b.get("key"), str(b.get("file") or ""), svc, cv_lines, bank)
    return {**res, "entry": st["id"]} if res.get("ok") else res


def pdf_read_text(pdf, limit=6000):
    """The text of the PDF as a reader finds it, in its order, cut at `limit` characters (S70: the panel shows what is read)."""
    try:
        _pages, texts = _px.pdf_text(pdf)
    except (OSError, ValueError, RuntimeError):
        return ""
    return "\n".join(t for t in texts if t)[:limit]


def route_make_pdf(b, svc):
    """export/make_pdf {key, file}: the PDF made again from the Word file made for the job (only a .docx in cv-tailored/); a failure says why and leaves no half file (the converter works in a scratch folder)."""
    rel = str(b.get("file") or "")
    if not rel.lower().endswith(".docx"):
        return _refuse("outside_profile", "That is not a Word file Job Finder made for a job.", "Choose another file")
    path, refused = resolve(rel)
    if refused or not rel.startswith("cv-tailored/"):
        return refused or _refuse("outside_profile", "That is not a Word file Job Finder made for a job.", "Choose another file")
    out = export_pdf(path, path.with_suffix(".pdf"))
    if not out.get("ok"):
        return _refuse(out.get("code") or "pdf_failed", out.get("what") or "The PDF could not be made.", out.get("action_label") or "Try again", out.get("why") or "")
    return {"ok": True, "file": rel[:-5] + ".pdf", "name": path.with_suffix(".pdf").name}
