"""Saving a letter, its versions, its size and style, and how much of it repeats the CV (D-34/D-37 part 3, BENCHMARK BM.5; S24 E13, E14, E19).
save() writes a Word file and a sources file side by side in cover_letters\\ and refuses while the check is blocked, so nothing invented reaches a file the person might send. Each
save is also a version: a new one never replaces the older one, compare() shows only the sentences that differ, undo() sets the newest version aside in the trash for 30 days
(jf/evidence/trash.py) and gives back the one before. Size (how many of the person's own lines) and style (which line leads) are remembered in config.json under `letters`; a
damaged value means the default. overlap() is the share of the letter's own sentences that are word for word in the CV. No AI, no network."""
import json
import re
import zipfile
from datetime import date, datetime
from xml.sax.saxutils import escape

from jf.core import paths
from jf.core import safefile
from . import letter as L
from . import trash

SIZES = (2, 4, 6)
DEFAULT_SIZE = 4
STYLES = ("must", "strong", "bridge")
DEFAULT_STYLE = "must"
AMBER_OVER = 60
VERSIONS_FILE = "letter_versions.json"
NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
MESSAGES = {
    "blocked": "Some sentences have no source, so the letter was not saved. Fix or remove them first.",
    "nothing_to_undo": "There is only one version, so there is nothing to undo.",
    "bad_size": "That is not a letter size.", "bad_style": "That is not a letter style.",
    "overlap": "Your own sentences repeat your CV: {percent} in 100 of this letter is copied from it word for word.",
}


def _letters(cfg):
    v = cfg.get("letters") if isinstance(cfg, dict) else None
    return v if isinstance(v, dict) else {}


def size_of(cfg):
    v = _letters(cfg).get("size")
    return v if isinstance(v, int) and not isinstance(v, bool) and v in SIZES else DEFAULT_SIZE


def style_of(cfg):
    v = _letters(cfg).get("style")
    return v if isinstance(v, str) and v in STYLES else DEFAULT_STYLE


# ------------------------------------------------------------------------------------------------ compose with size and style
def compose(bank, cv_text, requirements, title, employer="", cfg=None, **kw):
    """letter.compose() with the remembered size (lines used) and style (which line leads), plus `overlap`."""
    style, size = style_of(cfg), size_of(cfg)
    out = L.compose(bank, cv_text, requirements, title, employer, max_lines=size, **kw)
    paras = list(out["paragraphs"])
    if style == "strong":
        units, _ev = L.evidence_units(bank, cv_text, requirements, size)
        rank = {"you": 0, "cv": 1}
        ordered = sorted(units, key=lambda u: rank.get(u["source"], 2))          # sorted() is stable: the advert's order is kept inside each group
        for p in paras:
            if p["kind"] == "evidence":
                p["text"] = L.evidence_text(ordered, out.get("language", "en"))
    elif style == "bridge":
        i = next((n for n, p in enumerate(paras) if p["kind"] == "bridge"), None)
        j = next((n for n, p in enumerate(paras) if p["kind"] == "opening"), None)
        if i is not None and j is not None:
            paras.insert(j, paras.pop(i))
    out["paragraphs"] = paras
    out["text"] = "\n\n".join(p["text"] for p in paras)
    out["words"] = len(out["text"].split())
    out["overlap"] = overlap(out["text"], bank, cv_text, title, employer, name=kw.get("name", ""))
    return out


# ------------------------------------------------------------------------------------------------ the CV overlap (E19)
def overlap(text, bank, cv_text, title="", employer="", name=""):
    """-> {percent, sentences, in_cv, amber, message, button}: of the letter's own sentences (not the fixed opening and close), how many are word for word in the CV."""
    rows = [r for r in L.trace_text(text, bank, cv_text, title or "this", employer, name=name)["rows"] if r["source"] != "fixed"]
    n, hit = len(rows), sum(1 for r in rows if r["source"] == "cv")
    pct = int(round(100.0 * hit / n)) if n else 0
    amber = pct > AMBER_OVER
    return {"percent": pct, "sentences": n, "in_cv": hit, "amber": amber, "message": MESSAGES["overlap"].format(percent=pct) if amber else "",
            "button": "Lead with something else" if amber else ""}


# ------------------------------------------------------------------------------------------------ the Word file
def _para(t):
    return f"<w:p><w:r><w:t xml:space=\"preserve\">{escape(t)}</w:t></w:r></w:p>"


def write_docx(path, text):
    """A plain Word file (three parts, one paragraph per line) that Word, LibreOffice and an applicant system open."""
    body = "".join(_para(ln) for ln in (text or "").split("\n"))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", f'<?xml version="1.0" encoding="UTF-8"?><w:document {NS}><w:body>{body}</w:body></w:document>')


def _folder():
    return paths.P("cover_letters")


def _stem(employer, title, today):
    name = re.sub(r"\s+", " ", re.sub(r"[^\w -]+", " ", f"{employer} - {title}" if employer else str(title))).strip()[:80].strip(" -") or "cover letter"
    return f"{name} - {today}"


def _free(folder, stem):
    n, out = 2, stem
    while (folder / (out + ".docx")).exists() or (folder / (out + ".sources.json")).exists():
        out, n = f"{stem} ({n})", n + 1
    return out


# ------------------------------------------------------------------------------------------------ versions
def _load():
    f = _folder() / VERSIONS_FILE
    data, ok = safefile.read_json(f, lambda d: not isinstance(d, dict))
    if not ok:
        raise OSError("letter_versions.json cannot be read and could not be set aside, so it was not written over")
    data = data or {}
    return data if isinstance(data.get("jobs"), dict) else {"schema": 1, "jobs": {}}


def _store(data):
    _folder().mkdir(parents=True, exist_ok=True)
    safefile.write_atomic(_folder() / VERSIONS_FILE, json.dumps(data, indent=1, ensure_ascii=False))


def made_days():
    """{job key: the day of its newest letter} for the job card's 'Letter made' chip. A profile that never wrote a letter gives {}."""
    try:
        jobs = _load()["jobs"]
    except OSError:
        return {}
    out = {}
    for k, v in jobs.items():
        if isinstance(v, list) and v and isinstance(v[-1], dict) and str(v[-1].get("time") or "")[:10]:
            out[str(k)] = str(v[-1]["time"])[:10]
    return out


def versions(job_key):
    """The saved versions of the letter for one job, oldest first."""
    try:
        v = _load()["jobs"].get(str(job_key))
    except OSError:
        return []
    return list(v) if isinstance(v, list) else []


def trashed_versions():
    return [i for i in trash.items() if i.get("kind") == "letter_version"]


def compare(job_key, a, b):
    """The sentences only in version `a` and only in version `b` (indexes into versions())."""
    v = versions(job_key)
    try:
        sa, sb = L.sentences(v[int(a)]["text"]), L.sentences(v[int(b)]["text"])
    except (IndexError, ValueError, TypeError, KeyError):
        return {"ok": False, "code": "no_such_version", "message": "That version is not there.", "button": "Choose again"}
    return {"ok": True, "only_a": [s for s in sa if s not in sb], "only_b": [s for s in sb if s not in sa], "same": sum(1 for s in sa if s in sb)}


def undo(job_key):
    """The newest version goes to the trash (30 days) and the one before comes back as the current letter."""
    data = _load()
    v = data["jobs"].get(str(job_key))
    if not isinstance(v, list) or len(v) < 2:
        return {"ok": False, "code": "nothing_to_undo", "message": MESSAGES["nothing_to_undo"], "button": "Close"}
    last = v[-1]
    trash.add("letter_version", f"Letter {last.get('time', '')}"[:80], {"file": VERSIONS_FILE, "path": [str(job_key)], "index": len(v) - 1}, last)
    del v[-1]
    _store(data)
    return {"ok": True, "text": v[-1]["text"], "version": v[-1], "count": len(v)}


# ------------------------------------------------------------------------------------------------ save
def save(text, bank, cv_text, job_key, title, employer="", name="", mode="own", extra="", size=DEFAULT_SIZE, style=DEFAULT_STYLE, today=None):
    """Write `<employer> - <title> - <date>.docx` and `.sources.json` into cover_letters\\ and keep the text as a new version. -> {ok, file, sources, overlap, version}
    or {ok: False, code: 'blocked', blocked_lines}: a letter with a sentence that has no source is not written."""
    title, employer = str(title or "").strip(), str(employer or "").strip()
    chk = (L.trace_ai(text, bank, cv_text, "", title or "this", employer, name, advert=extra, requirements=extra.splitlines()) if mode == "ai" else L.trace_text(text, bank, cv_text, title or "this", employer, name, extra.splitlines()))
    if chk["blocked"]:
        return {"ok": False, "code": "blocked", "message": MESSAGES["blocked"], "button": "Show me which", "blocked_lines": chk["blocked_lines"]}
    today = today or date.today().isoformat()
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True)
    stem = _free(folder, _stem(employer, title, today))
    docx, src = folder / (stem + ".docx"), folder / (stem + ".sources.json")
    write_docx(docx, text)
    where = {}
    for i, s in enumerate(L.sentences(text)):               # the sentences are listed in the order they stand in the letter
        where.setdefault(s, i)
    sources = {"schema": 1, "title": title, "employer": employer, "mode": mode, "saved": datetime.now().isoformat(timespec="seconds"),
               "requirements": extra.splitlines(),
               "sentences": [{"text": r["text"], "source": r["source"], "statement": r.get("statement")} for r in sorted(chk["rows"], key=lambda r: where.get(r["text"], len(where)))]}
    safefile.write_atomic(src, json.dumps(sources, indent=1, ensure_ascii=False))
    ov = overlap(text, bank, cv_text, title, employer, name=name)
    ver = {"id": trash.new_id("lv"), "text": text, "mode": mode, "size": size, "style": style, "time": sources["saved"], "file": f"cover_letters/{stem}.docx", "title": title, "employer": employer}
    data = _load()
    data["jobs"].setdefault(str(job_key), []).append(ver)
    _store(data)
    return {"ok": True, "file": ver["file"], "sources": f"cover_letters/{stem}.sources.json", "overlap": ov, "version": ver, "count": len(data["jobs"][str(job_key)])}
