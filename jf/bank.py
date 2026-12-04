"""The experience bank (P5.1; DATA-MODELS section 2): "Everything I've done", kept as a JSON Resume file with Job Finder's own notes under `x-jf`.

Engine only: no screen, no network, no AI. A STATEMENT is one thing the person did, in their own words, with how strongly it is theirs (did / led / part / similar), where it
came from, and whether they CONFIRMED it. Only confirmed statements ever reach a CV or a letter (the provenance gate, confirmed()). The portable `highlights` list on each item
is GENERATED from confirmed statements when the file is saved; it is never read back as truth (on import it becomes unconfirmed statements).
What is here: new/load/save (atomic, with the dated copy of jf/safefile), add/edit/confirm/remove a statement (editing resets the confirmation), the gate, validation
(ids, lengths, dates, dangling references), the one-off import of the answer bank (answer_bank.db) and of a JSON Resume file (idempotent by import_key), and the stretch-fit
count. Not here yet: the vendored JSON Resume schema check (the file is not available offline; validate() checks the same rules by hand), ESCO and O*NET tagging (P5), and
the CV and letter builders that read the gate (P5.4).
BUILT here, not borrowed: the file FORMAT is jsonresume/resume-schema (MIT, packs/borrow_register.json), nothing of its code is used."""
from jf.core.text import decode_text
import csv
import hashlib
import io
import json
import re
import secrets
import sqlite3
import unicodedata
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from jf.core import safefile

ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
STRENGTHS = ("did", "led", "part", "similar")
SOURCES = ("typed", "accepted-ai-hint", "cv-line", "answer-bank", "import:linkedin", "import:jsonresume")
DATE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
SCHEMA = 1                  # the newest file layout this program writes; a file with a higher number is read-only (R5)
SESSION_MINUTES = 10        # the dated copy is made once per editing session (DATA-MODELS R3 rev 3), not before every write
_last_write = {}            # {file: time of the last write}


class ReadOnly(ValueError):
    """The bank was saved by a newer Job Finder: it can be read, never changed or written over."""


def read_only(bank):
    n = (bank.get("x-jf") or {}).get("schema")
    return isinstance(n, int) and n > SCHEMA


def _writable(bank):
    if read_only(bank):
        raise ReadOnly("This profile was saved by a newer Job Finder. You can read it, not change it.")


def new_id(kind, rng=None):
    """R8: `<kind>_<8 base32>`, never derived from personal text."""
    pick = rng or secrets.choice
    return "%s_%s" % (kind, "".join(pick(ALPHABET) for _ in range(8)))


def now_iso(now=None):
    return (now or datetime.now().astimezone()).isoformat(timespec="seconds")


def new():
    return {"basics": {"name": "", "label": ""}, "work": [], "education": [], "skills": [], "meta": {"version": "v1.0.0", "lastModified": ""},
            "x-jf": {"schema": 1, "loose": []}}


def load(path):
    """The bank at `path`, or a new empty one when there is no file. A file that cannot be read is set aside by safefile and an empty bank is returned (nothing is lost: the copy stays)."""
    data, _ok = safefile.read_json(path, damaged_if=lambda d: not isinstance(d, dict))
    if not isinstance(data, dict):
        return new()
    data.setdefault("work", [])
    if not isinstance(data.get("x-jf"), dict):
        data["x-jf"] = {"schema": 1, "loose": []}           # damaged but valid JSON: a list or a string where the notes belong
    data["x-jf"].setdefault("loose", [])
    return data


def _holders(bank):
    """Every list that holds statements: (owner dict or None, list)."""
    for item in list(bank.get("work", [])) + list(bank.get("education", [])) + list(bank.get("volunteer", [])) + list(bank.get("projects", [])):
        xj = item.setdefault("x-jf", {})
        yield item, xj.setdefault("statements", [])
    yield None, bank.setdefault("x-jf", {}).setdefault("loose", [])


def statements(bank):
    """-> [(statement, owner item or None)] in file order."""
    return [(s, owner) for owner, lst in _holders(bank) for s in lst]


def find(bank, sid):
    for s, owner in statements(bank):
        if s.get("id") == sid:
            return s, owner
    return None, None


def add(bank, text, strength="did", source="typed", work_id=None, now=None, **extra):
    """Adds an UNCONFIRMED statement (loose, or on the work item with that x-jf id). -> the statement."""
    text = " ".join(str(text).split())
    if not 1 <= len(text) <= 600 or CONTROL.search(text):
        raise ValueError("A statement must be between 1 and 600 characters of ordinary text.")
    _writable(bank)
    if (strength is not None and strength not in STRENGTHS) or source not in SOURCES:
        raise ValueError("Unknown strength or source.")
    stamp = now_iso(now)
    s = {"id": new_id("st"), "text": text, "strength": strength, "source": source, "confirmed": False, "created": stamp, "edited": stamp}
    s.update(extra)
    for owner, lst in _holders(bank):
        if (work_id is None and owner is None) or (owner is not None and owner.get("x-jf", {}).get("id") == work_id and work_id):
            lst.append(s)
            return s
    raise ValueError("No such work item.")


def edit(bank, sid, text, now=None):
    """Changing the words resets the confirmation: the person must say yes to the new words (DATA-MODELS acceptance 12)."""
    _writable(bank)
    s, _ = find(bank, sid)
    if s is None:
        raise KeyError(sid)
    text = " ".join(str(text).split())
    if not 1 <= len(text) <= 600 or CONTROL.search(text):
        raise ValueError("A statement must be between 1 and 600 characters of ordinary text.")
    if text != s["text"]:
        s["text"], s["confirmed"], s["edited"] = text, False, now_iso(now)
        s.pop("confirmed_at", None)
    return s


def confirm(bank, sid, now=None):
    """'Yes, this is mine'. Needs 'how much was yours' chosen (S17 E9, 17.7): a statement with no strength cannot be confirmed."""
    _writable(bank)
    s, _ = find(bank, sid)
    if s is None:
        raise KeyError(sid)
    if s.get("strength") not in STRENGTHS:
        raise ValueError("Choose how much of it was yours before confirming.")
    s["confirmed"], s["confirmed_at"] = True, now_iso(now)
    if s.get("origin_unknown"):
        s["reconfirmed"] = True               # the person said yes again, now, to words of unknown origin (review 8)
    return s


def remove(bank, sid):
    _writable(bank)
    for owner, lst in _holders(bank):
        for s in lst:
            if s.get("id") == sid:
                lst.remove(s)
                return True
    return False


def usable(s):
    """The provenance gate for one statement: confirmed, and not an AI hint unless it was confirmed AFTER the hint was shown (`hint_shown_at`)."""
    if not s.get("confirmed") or not s.get("confirmed_at"):
        return False
    if s.get("origin_unknown") and not s.get("reconfirmed"):
        return False                          # an old saved answer that may once have been pre-filled by the AI: the person must say yes again
    if s.get("source") == "accepted-ai-hint":
        if not s.get("hint_shown_at"):
            return False
        try:
            return datetime.fromisoformat(str(s["confirmed_at"])) > datetime.fromisoformat(str(s["hint_shown_at"]))
        except (ValueError, TypeError):       # times with and without an offset cannot be compared, and text that is no time proves nothing
            return False
    return True


def confirmed(bank):
    """-> the statements a CV or letter may use. This, never `highlights`, is what builders read."""
    return [s for s, _ in statements(bank) if usable(s)]


def generate_highlights(bank):
    """Fills each item's portable `highlights` from its usable statements (called by save)."""
    for item in list(bank.get("work", [])) + list(bank.get("education", [])) + list(bank.get("volunteer", [])) + list(bank.get("projects", [])):
        lst = item.get("x-jf", {}).get("statements", [])
        item["highlights"] = [s["text"] for s in lst if usable(s)]


def save(path, bank, now=None):
    """Write the bank. The dated copy in state/backups is made once per session (the first write, then again after SESSION_MINUTES without a write); later writes in the
    same session go straight to a temporary file and are renamed over. A bank saved by a newer program is never written."""
    _writable(bank)
    generate_highlights(bank)
    bank.setdefault("meta", {})["lastModified"] = now_iso(now)
    path = Path(path)
    stamp = now or datetime.now().astimezone()
    last = _last_write.get(str(path))
    if last is None or stamp - last > timedelta(minutes=SESSION_MINUTES):
        safefile.backup(path, force=True)       # the bank decides its own session (SESSION_MINUTES), so this copy is always taken
    _last_write[str(path)] = stamp
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(bank, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


def validate(bank):
    """-> a list of plain-English problems (empty = valid). Dangling references are warnings in the file's own words: the caller drops them on the next save."""
    out, ids = [], set()
    for s, owner in statements(bank):
        sid = s.get("id", "")
        if not re.fullmatch(r"st_[A-Z2-7]{8}", sid):
            out.append("a statement id is not in the expected form")
        if sid in ids:
            out.append("a statement id is used twice")
        ids.add(sid)
        t = s.get("text", "")
        if not isinstance(t, str) or not 1 <= len(t) <= 600 or CONTROL.search(t):
            out.append("a statement text is empty, longer than 600 characters or holds control characters")
        if s.get("strength") not in STRENGTHS and (s.get("strength") is not None or s.get("confirmed")):
            out.append("a statement has an unknown strength")
        if s.get("confirmed") and not s.get("confirmed_at"):
            out.append("a confirmed statement has no confirmation time")
    for w in list(bank.get("work", [])) + list(bank.get("education", [])):
        a, b = w.get("startDate"), w.get("endDate")
        for d in (a, b):
            if d and not DATE.match(str(d)):
                out.append("a date is not YYYY, YYYY-MM or YYYY-MM-DD")
        if a and b and DATE.match(str(a)) and DATE.match(str(b)) and str(b) < str(a):
            out.append("an end date is before its start date")
    for sk in bank.get("skills", []):
        for ref in sk.get("x-jf", {}).get("evidence", []):
            if ref not in ids:
                out.append("a skill points at a statement that no longer exists")
    return out


def import_key(kind, employer, position, start, text):
    norm = " ".join(str(text).lower().split())
    return hashlib.sha256("|".join([kind, str(employer or ""), str(position or ""), str(start or ""), norm]).encode("utf-8")).hexdigest()


def import_resume(bank, resume, kind="import:jsonresume", now=None):
    _writable(bank)
    """Brings in a JSON Resume file: every `highlights` line becomes an UNCONFIRMED statement on a work item (created if the employer is new), once only (import_key).
    -> number of statements added. Importing the same file twice adds nothing."""
    seen = {s.get("import_key") for s, _ in statements(bank) if s.get("import_key")}
    added = 0
    for w in resume.get("work", []) if isinstance(resume, dict) else []:
        if not isinstance(w, dict):
            continue
        host = None
        for b in bank["work"]:
            if (b.get("name"), b.get("position"), b.get("startDate")) == (w.get("name"), w.get("position"), w.get("startDate")):
                host = b
        for line in w.get("highlights", []) or []:
            k = import_key(kind, w.get("name"), w.get("position"), w.get("startDate"), line)
            if k in seen or not str(line).strip():
                continue
            if host is None:
                host = {key: w[key] for key in ("name", "position", "startDate", "endDate") if w.get(key)}
                host["x-jf"] = {"id": new_id("wk"), "statements": []}
                bank["work"].append(host)
            try:
                s = add(bank, line, "did", kind, host["x-jf"]["id"], now, import_key=k)
            except ValueError:
                continue
            seen.add(k)
            added += 1
    return added


def import_answer_bank(bank, db_path, now=None):
    _writable(bank)
    """DATA-MODELS section 2 migration: each saved answer with a wording and an answer of yes or similar becomes a LOOSE statement, confirmed, `origin_unknown` (the box was
    pre-filled with AI text once), once only per answer key. The database is opened read-only and never changed here. -> number added."""
    have = {s.get("answer_key") for s, _ in statements(bank) if s.get("answer_key")}
    try:
        con = sqlite3.connect("file:%s?mode=ro" % str(db_path).replace("\\", "/"), uri=True)
        rows = con.execute("select key, wording, answer from answers").fetchall()
        con.close()
    except sqlite3.Error:
        return 0
    added = 0
    for key, wording, answer in rows:
        if key in have or not str(wording or "").strip() or str(answer or "").strip().lower() not in ("yes", "similar"):
            continue
        try:
            s = add(bank, wording, "similar" if str(answer).strip().lower() == "similar" else "did", "answer-bank", None, now, answer_key=key, origin_unknown=True)
        except ValueError:
            continue
        s["confirmed"], s["confirmed_at"] = True, now_iso(now)       # kept as the person's, but not usable until confirm() is called by them (usable(), review 8)
        added += 1
    return added


def stretch_fit(bank, requirements, matches):
    """-> (covered, total): requirements counted as covered when a match with verdict covered or partly rests ONLY on usable statements. Computed, never stored."""
    ok = {s["id"] for s in confirmed(bank)}
    covered = 0
    for r in requirements:
        m = matches.get(r.get("id")) or {}
        sts = m.get("statements") or []
        if m.get("verdict") in ("covered", "partly") and sts and all(x in ok for x in sts):
            covered += 1
    return covered, len(requirements)


# ---------------------------------------------------------------------------------------------- LinkedIn data export (S17 E14, S73, J6.4)
# The person downloads their own copy of their data from LinkedIn (a .zip, or the .csv files taken out of it). Only seven files are read, by name; nothing else in the zip is opened.
LINKEDIN_FILES = {"positions.csv": "work", "education.csv": "education", "projects.csv": "projects", "volunteering.csv": "volunteer",
                  "skills.csv": "skills", "certifications.csv": "certificates", "languages.csv": "languages"}
SHORT_KINDS = {"skills": "skill", "certificates": "certificate", "languages": "language"}      # short entries: a name only, never a number or a web link
LINKEDIN_MAX_BYTES = 200 * 1024 * 1024      # GUESS (S17 E14): larger than any real export
LINKEDIN_MEMBER_MAX = 20 * 1024 * 1024      # one file inside the zip; a bigger one is not a LinkedIn list (and could be a zip bomb)
_MONTH_NAMES = {1: "january janvier januar enero gennaio januari janeiro", 2: "february fevrier februar febrero febbraio februari fevereiro", 3: "march mars marz marzo maart",
                4: "april avril abril aprile", 5: "may mai mayo maggio mei maj maio", 6: "june juin juni junio giugno junho", 7: "july juillet juli julio luglio julho",
                8: "august aout agosto augustus augusti", 9: "september septembre septiembre settembre setembro", 10: "october octobre oktober octubre ottobre outubro",
                11: "november novembre noviembre novembro", 12: "december decembre dezember diciembre dicembre dezembro"}
_MONTH_WORDS = {w: n for n, ws in _MONTH_NAMES.items() for w in ws.split()}
_MONTH_WORDS.update({"juil": 7, "mrt": 3, "ene": 1, "gen": 1, "mag": 5, "giu": 6, "lug": 7, "ago": 8, "set": 9, "out": 10, "dic": 12, "dez": 12, "okt": 10, "abr": 4})
_MONTHS = _MONTH_WORDS         # the old name


def _month_of(word):
    """A month name or short form in English or the languages of the pack countries -> 1..12, or 0 when it is not one (or two languages disagree)."""
    w = "".join(c for c in unicodedata.normalize("NFKD", str(word).lower()) if not unicodedata.combining(c)).strip(". ")
    if w in _MONTH_WORDS:
        return _MONTH_WORDS[w]
    if 3 <= len(w) <= 5:
        found = {n for name, n in _MONTH_WORDS.items() if len(name) > len(w) and name.startswith(w)}
        if len(found) == 1:
            return found.pop()
    return 0


def _linkedin_date(text):
    """'Jan 2019', 'janv. 2020', 'März 2018' -> '2019-01'; '2019' -> '2019'; anything else -> ''."""
    t = str(text or "").strip().lower()
    m = re.fullmatch(r"([^\W\d_]+\.?)\s+(\d{4})", t)
    if m and _month_of(m.group(1)):
        return "%s-%02d" % (m.group(2), _month_of(m.group(1)))
    return t if re.fullmatch(r"\d{4}(-\d{2})?", t) else ""


def _pieces(text):
    """A description as separate lines: by line break and bullet; a piece over 600 characters is cut at a sentence end, else at a word."""
    out = []
    for line in re.split(r"[\r\n]+|\s*[•●▪]\s*", str(text or "")):
        line = re.sub(r"^[-*]\s+", "", " ".join(line.split()))
        while len(line) > 600:
            cut = max(line.rfind(". ", 0, 600), line.rfind(" ", 0, 600))
            if cut > 100:
                out.append(line[:cut + 1].strip())
                line = line[cut + 1:].strip()
            else:
                out.append(line[:600])
                line = line[600:].strip()
        if line:
            out.append(line)
    return [p for p in out if not CONTROL.search(p)]


def _linkedin_rows(raw):
    """Rows of one LinkedIn csv as dicts. The header is the first row with at least two non-empty cells (some exports start with a note line); Skills.csv has a single column, so a row of one
    cell called Name also counts."""
    try:
        rows = list(csv.reader(io.StringIO(decode_text(raw))))
    except csv.Error:                    # a field over the csv size limit, or a broken quote: a plain reason, never a crash
        raise ValueError("unreadable")
    for i, r in enumerate(rows):
        if sum(1 for c in r if c.strip()) >= 2 or [c.strip().lower() for c in r if c.strip()] == ["name"]:
            head = [c.strip() for c in r]
            return [dict(zip(head, x)) for x in rows[i + 1:] if any(c.strip() for c in x)]
    return []


def _linkedin_sources(path):
    """-> {lower file name: bytes} for the files we read. `path` is a .zip, a folder, one .csv, or the bytes of a .zip held in memory (the browser's file picker).
    Raises ValueError with a plain reason: not_linkedin, unreadable, too_large."""
    found = {}
    try:
        if isinstance(path, (bytes, bytearray)):
            if len(path) > LINKEDIN_MAX_BYTES:
                raise ValueError("too_large")
            source = io.BytesIO(bytes(path))
            if not zipfile.is_zipfile(source):
                raise ValueError("unreadable")
        else:
            path = Path(path)
            try:
                size = path.stat().st_size
            except OSError:
                raise ValueError("unreadable")
            if size > LINKEDIN_MAX_BYTES:
                raise ValueError("too_large")
            source = path
        if isinstance(source, io.BytesIO) or zipfile.is_zipfile(source):
            with zipfile.ZipFile(source) as z:
                for info in z.infolist():
                    name = info.filename.rsplit("/", 1)[-1].lower()
                    if name in LINKEDIN_FILES and not info.is_dir():
                        if info.file_size > LINKEDIN_MEMBER_MAX:
                            raise ValueError("too_large")
                        found[name] = z.read(info)
        elif path.is_dir():
            for f in path.iterdir():
                if f.name.lower() in LINKEDIN_FILES and f.is_file() and f.stat().st_size <= LINKEDIN_MEMBER_MAX:
                    found[f.name.lower()] = f.read_bytes()
        elif path.name.lower() in LINKEDIN_FILES:
            found[path.name.lower()] = path.read_bytes()
        elif path.suffix.lower() == ".zip":
            raise ValueError("unreadable")
    except (zipfile.BadZipFile, RuntimeError, OSError, NotImplementedError):
        raise ValueError("unreadable")      # a damaged zip, or one that wants a password
    if not found:
        raise ValueError("not_linkedin")
    return found


def _same(a):
    return " ".join(str(a or "").lower().split())


def _items_of(bank, section):
    return bank.setdefault(section, [])


def linkedin_parse(bank, source):
    """Reads the export and lists what it holds that the bank does not have yet; writes nothing. -> (entries, meta).
    An entry: {key, kind: line | role | skill | certificate | language, section, title, position, start, end, text, date_blank}. A `line` is one line of a description; a `role` is a job, study,
    project or volunteering row that came with no description (P1); the short kinds are a name only. meta: {files, already (lines), already_other (roles and short entries), skipped}. Raises ValueError: not_linkedin, unreadable, too_large."""
    seen = {s.get("import_key") for s, _ in statements(bank) if s.get("import_key")}
    for section in ("work", "education", "projects", "volunteer") + tuple(SHORT_KINDS):
        seen |= {(i.get("x-jf") or {}).get("import_key") for i in bank.get(section) or [] if isinstance(i, dict)}
    parsed = {name: _linkedin_rows(raw) for name, raw in sorted(_linkedin_sources(source).items())}      # every file is read before anything is decided
    entries, files, already, other, skipped = [], [], 0, 0, 0
    for name, rows in parsed.items():
        section = LINKEDIN_FILES[name]
        files.append(name)
        for row in rows:
            def g(*keys, row=row):
                return next((str(row.get(k) or "").strip() for k in keys if str(row.get(k) or "").strip()), "")
            if section in SHORT_KINDS:
                text = " ".join(g("Name", "Skill", "Language").split())
                key = import_key("import:linkedin:" + section, "", "", "", text)
                if not text or CONTROL.search(text) or len(text) > 200:
                    continue
                if key in seen:
                    other += 1
                else:
                    seen.add(key)
                    entries.append({"key": key, "kind": SHORT_KINDS[section], "section": section, "title": "", "position": "", "start": "", "end": "", "text": text, "date_blank": False})
                continue
            if section == "work":
                title, pos, start, end, body = g("Company Name"), g("Title"), g("Started On"), g("Finished On"), g("Description")
            elif section == "education":
                title, pos, start, end, body = g("School Name"), g("Degree Name"), g("Start Date"), g("End Date"), "\n".join(x for x in (g("Notes"), g("Activities")) if x)
            elif section == "projects":
                title, pos, start, end, body = g("Title"), "", g("Started On"), g("Finished On"), g("Description")
            else:
                title, pos, start, end, body = g("Company Name"), g("Role"), g("Started On"), g("Finished On"), g("Description")
            blank = bool((start and not _linkedin_date(start)) or (end and not _linkedin_date(end)))
            start, end = _linkedin_date(start), _linkedin_date(end)
            if end and start and end < start:
                end = ""
            base = {"section": section, "title": title, "position": pos, "start": start, "end": end, "date_blank": blank}
            pieces = _pieces(body)
            if not title:
                skipped += 1 if pieces else 0           # a row with lines but no employer or school name: counted, so the person is told
                continue
            if not pieces:                                # P1: the role itself comes, so the dates the CV dropped are not lost; it is used only after a tick (D-10)
                key = import_key("import:linkedin:role", title, pos, start, "")
                if key in seen or _find_host(bank, section, title, pos, start):
                    other += 1
                else:
                    seen.add(key)
                    entries.append(dict(base, key=key, kind="role", text=""))
                continue
            for piece in pieces:
                key = import_key("import:linkedin", title, pos, start, piece)
                if key in seen:
                    already += 1
                    continue
                seen.add(key)
                entries.append(dict(base, key=key, kind="line", text=piece))
    return entries, {"files": files, "already": already, "already_other": other, "skipped": skipped}


def _names(section):
    return ("institution", "studyType") if section == "education" else ("name", "position")


def _find_host(bank, section, title, pos, start):
    """The item that is already this job, study, project or volunteering role: the same employer and title, whatever the dates (P4); the one with the same start wins."""
    kname, kpos = _names(section)
    hits = [it for it in bank.get(section) or [] if _same(it.get(kname)) == _same(title) and _same(it.get(kpos)) == _same(pos)]
    return next((h for h in hits if h.get("startDate", "") == start), hits[0] if hits else None)


def import_linkedin(bank, path, now=None, only=None, file_name=""):
    """Brings in the person's LinkedIn history: each line of a position, study, project or volunteering description becomes an UNCONFIRMED statement (source import:linkedin, no
    strength chosen yet) on an item for that employer or school, once only (import_key); a job with no description becomes a role-only item; skills, certifications and languages become
    short entries. Everything arrives unconfirmed: the person ticks it (jf/bank_linkedin.py). `only` is the set of keys the person ticked (None = all, used by tests and the engine).
    -> {"added": [statement ids], "already": n, "items": [item ids this import created], "short": [ids of short entries], "roles": [role-only item ids], "files": [...], "skipped": n,
    "batch": id}; the batch is also kept in x-jf.imports, so the Undo still works after a reload. Raises ValueError with the reason: not_linkedin, unreadable, too_large."""
    _writable(bank)
    entries, meta = linkedin_parse(bank, path)
    ticked = [e for e in entries if only is None or e["key"] in only]
    batch = new_id("im")
    added, created, short, roles = [], [], [], []
    for e in ticked:
        section = e["section"]
        if e["kind"] in SHORT_KINDS.values():
            item = {"name": e["text"], "x-jf": {"id": new_id(section[:2]), "source": "import:linkedin", "import_key": e["key"], "confirmed": False, "import_batch": batch}}
            bank.setdefault(section, []).append(item)
            short.append(item["x-jf"]["id"])
            continue
        kname, kpos = _names(section)
        host = _find_host(bank, section, e["title"], e["position"], e["start"])
        if host is not None:
            xj = host.setdefault("x-jf", {})        # a hand-made or JSON Resume item has no notes block yet
            xj.setdefault("id", new_id("wk" if section == "work" else section[:2]))
            xj.setdefault("statements", [])
        else:
            host = {kname: e["title"], kpos: e["position"], "x-jf": {"id": new_id("wk" if section == "work" else section[:2]), "statements": [], "source": "import:linkedin", "import_batch": batch}}
            if e["start"]:
                host["startDate"] = e["start"]
            if e["end"]:
                host["endDate"] = e["end"]
            bank.setdefault(section, []).append(host)
            created.append(host["x-jf"]["id"])
        if e["kind"] == "role":
            host["x-jf"].update({"role_only": True, "import_key": e["key"], "confirmed": False})
            roles.append(host["x-jf"]["id"])
            continue
        s = add(bank, e["text"], None, "import:linkedin", host["x-jf"]["id"], now, import_key=e["key"], import_batch=batch)
        added.append(s["id"])
    counts = linkedin_counts(ticked)
    if ticked:
        bank["x-jf"].setdefault("imports", []).append({"id": batch, "at": now_iso(now), "file": str(file_name or "")[:120], "counts": counts})
    return {"added": added, "already": meta["already"], "items": created, "short": short, "roles": roles, "files": meta["files"], "skipped": meta["skipped"], "batch": batch, "counts": counts}


def linkedin_counts(entries):
    """What a list of entries holds, in the words of the count line: jobs, studies, projects, volunteering roles, lines, skills, certificates, languages, dates left blank."""
    hosts = {k: set() for k in ("work", "education", "projects", "volunteer")}
    out = {"lines": 0, "roles": 0, "skills": 0, "certificates": 0, "languages": 0}
    blank = set()
    for e in entries:
        if e["section"] in hosts:
            hosts[e["section"]].add((e["title"], e["position"], e["start"]))
            if e["date_blank"]:
                blank.add((e["section"], e["title"], e["position"], e["start"]))
        if e["kind"] == "line":
            out["lines"] += 1
        elif e["kind"] == "role":
            out["roles"] += 1
        elif e["section"] in SHORT_KINDS:
            out[e["section"]] += 1
    out.update({"jobs": len(hosts["work"]), "studies": len(hosts["education"]), "projects": len(hosts["projects"]), "volunteering": len(hosts["volunteer"]), "dates_blank": len(blank)})
    return out


def remove_import(bank, result):
    """Undo of an import: remove exactly what it added (by batch id, or by the statement and item ids of an older result), and the items it created if nothing else is on them now.
    -> number of statements and short entries removed."""
    _writable(bank)
    batch = result.get("batch")
    ids = set(result.get("added", []))
    made = set(result.get("items", []))
    gone = 0
    for owner, lst in list(_holders(bank)):
        for s in list(lst):
            if s.get("id") in ids or (batch and s.get("import_batch") == batch):
                lst.remove(s)
                gone += 1
    for section in ("work", "education", "projects", "volunteer"):
        if section in bank:
            keep = []
            for it in bank[section]:
                xj = it.get("x-jf", {})
                mine = xj.get("id") in made or (batch and xj.get("import_batch") == batch)
                if mine and not xj.get("statements"):
                    continue
                keep.append(it)
            bank[section] = keep
    for section in SHORT_KINDS:
        if section in bank:
            before = len(bank[section])
            bank[section] = [it for it in bank[section] if not (batch and (it.get("x-jf") or {}).get("import_batch") == batch) and (it.get("x-jf") or {}).get("id") not in set(result.get("short", []))]
            gone += before - len(bank[section])
    if batch and isinstance((bank.get("x-jf") or {}).get("imports"), list):
        bank["x-jf"]["imports"] = [r for r in bank["x-jf"]["imports"] if r.get("id") != batch]
    return gone
