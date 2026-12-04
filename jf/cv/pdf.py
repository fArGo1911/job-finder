"""PDF export of a tailored CV (BUILD-LADDER P3.2 and P3.3; JOURNEYS S12.5, S12.8, S12.9, S12.10).

1. export_cv_pdf(docx, pdf): ReportLab writes a searchable, single-column PDF from the selected Word file. The original is unchanged,
   and pypdf verifies the text before the PDF is published. Layout-sensitive Word reports use export_pdf().
2. read_back(docx, pdf, ...): what an applicant system would read from the PDF (text order, text boxes, contact details only in a header
   or footer, layout tables, keyword coverage).
3. fact_check(output, cv, statements): the export gate. Every sentence of the output must sit word for word inside ONE source (a CV
   paragraph, a statement the user confirmed or a fixed label); every number, date and name in it must exist in the sources.

Nothing here touches the network; CV text stays on this PC (D-04, D-16). Tests give it fixtures in scratch folders and fake runners."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from jf.vendor.docx2pdf import word_script
from jf.core import errlog

WORD_TIMEOUT = 90          # seconds: Word opening and saving one CV; a cold start of Word is the slow part
OFFICE_TIMEOUT = 120       # LibreOffice cold start is slower than Word's
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_REPORTLAB_LOCK = threading.Lock()

# Plain wording (what happened, why, one recovery button) per STANDARDS 6; the catalogue folds these in when it exists.
MESSAGES = {
    "word_not_found": {"what": "Word was not found on this PC, so no PDF was made. The Word file is ready.",
                       "why": "A PDF needs Word or LibreOffice.",
                       "action_label": "Show me how to save a PDF",
                       "steps": ["Open the Word file in Word or LibreOffice.", "Choose File, then Save As.", "Pick PDF as the type and save."]},
    "timeout": {"what": "Word did not finish in time, so it was closed. No PDF was made.",
                "why": "Word may be waiting on a message window.", "action_label": "Try again"},
    "failed": {"what": "The PDF could not be made.", "why": "", "action_label": "Try again"},
    "unreadable": {"what": "The PDF was made but could not be read back, so it was thrown away.",
                   "why": "", "action_label": "Try again"},
    "source_missing": {"what": "The Word file to turn into a PDF was not found.", "why": "", "action_label": "Choose another file"},
    "locked": {"what": "The PDF is open in another program.", "why": "", "action_label": "Close it, then try again"},
}


def _msg(code, **extra):
    m = dict(MESSAGES[code])
    m.update(extra)
    return {"ok": False, "code": code, "engine": None, "pdf": None, "pages": 0, **m}


# --------------------------------------------------------------------------- finding the converters

def find_word():
    """-> path of WINWORD.EXE, or None. Windows only; the Word COM class must be registered too (Word Online is not Word)."""
    if sys.platform != "win32":
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Word.Application\CLSID"):
            pass
    except (OSError, ImportError):
        return None
    for root in (os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432"), os.environ.get("ProgramFiles(x86)")):
        for rel in (r"Microsoft Office\root\Office16\WINWORD.EXE", r"Microsoft Office\Office16\WINWORD.EXE",
                    r"Microsoft Office\root\Office15\WINWORD.EXE", r"Microsoft Office\Office15\WINWORD.EXE"):
            if root and (Path(root) / rel).is_file():
                return str(Path(root) / rel)
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\WINWORD.EXE") as k:
            p = winreg.QueryValue(k, None)
            if p and Path(p).is_file():
                return p
    except (OSError, ImportError):
        pass
    return "WINWORD.EXE"                                     # the Word COM class is registered: that is what the export needs


def find_libreoffice():
    """-> path of soffice, or None."""
    p = shutil.which("soffice") or shutil.which("libreoffice")
    if p:
        return p
    for root in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if root and (Path(root) / "LibreOffice" / "program" / "soffice.exe").is_file():
            return str(Path(root) / "LibreOffice" / "program" / "soffice.exe")
    return None


# --------------------------------------------------------------------------- running a converter with a timeout and an exact-PID kill

def kill_pid(pid):
    """Stop ONE process, and its children, by its exact id. Never by name. Returns True if the call was made."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 4 or pid == os.getpid():
        return False
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(pid), "/F", "/T"], capture_output=True, timeout=20, creationflags=CREATE_NO_WINDOW)
        else:
            os.kill(pid, 9)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def _read_pids(pid_file):
    """Word's own process ids as the script wrote them ('123' or '123,456'); [] when none (a Word the user already had open is never listed)."""
    try:
        text = Path(pid_file).read_text(encoding="ascii", errors="replace")
    except OSError:
        return []
    return [int(x) for x in re.findall(r"\d+", text)][:5]


def _run(cmd, timeout, pid_file=None, popen=subprocess.Popen):
    """-> (returncode, stdout, timed_out). On a timeout the started process and the process id found in pid_file are killed by id."""
    proc = popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                 stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
    try:
        out, _err = proc.communicate(timeout=timeout)
        return proc.returncode, out or "", False
    except subprocess.TimeoutExpired:
        for pid in (_read_pids(pid_file) if pid_file else []) + [proc.pid]:
            kill_pid(pid)
        try:
            proc.communicate(timeout=10)
        except (subprocess.SubprocessError, OSError):
            pass
        return -1, "", True


def _rmtree(path):
    """Remove a scratch folder; a just-killed Word or LibreOffice can hold a file for a moment, so try a few times."""
    for _ in range(5):
        shutil.rmtree(path, ignore_errors=True)
        if not Path(path).exists():
            return
        time.sleep(0.3)


def parse_tasklist(text):
    """-> {pid: window title} from `tasklist /V /FO CSV /NH` text, WINWORD.EXE rows only."""
    import csv
    out = {}
    for row in csv.reader(str(text or "").splitlines()):
        if len(row) >= 2 and row[0].upper() == "WINWORD.EXE" and row[1].isdigit():
            out[int(row[1])] = row[-1].strip()
    return out


def word_pids():
    """-> {pid: window title} of the running WINWORD processes (Windows only; {} elsewhere). A Word we start has no window ('N/A')."""
    if sys.platform != "win32":
        return {}
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq WINWORD.EXE", "/V", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                           timeout=20, creationflags=CREATE_NO_WINDOW, errors="replace")
    except (OSError, subprocess.SubprocessError):
        return {}
    return parse_tasklist(r.stdout)


def _powershell():
    return shutil.which("powershell") or shutil.which("pwsh") or "powershell"


def word_to_pdf(docx, pdf, timeout=WORD_TIMEOUT, run=_run):
    """Word -> PDF through COM. -> ('ok', pages) | ('timeout', 0) | ('failed', 0). `run` is replaced by fakes in tests."""
    work = Path(tempfile.mkdtemp(prefix="jf-word-"))
    try:
        script, pid_file = work / "word_to_pdf.ps1", work / "word.pid"
        script.write_text(word_script.POWERSHELL, encoding="utf-8-sig")
        cmd = [_powershell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script),
               "-In", str(Path(docx).resolve()), "-Out", str(Path(pdf).resolve()), "-PidFile", str(pid_file)]
        before = set(word_pids())
        code, out, timed_out = run(cmd, timeout, pid_file)
        if timed_out:
            for pid, title in word_pids().items():           # a Word that hung while starting never wrote its id: stop only new, window-less ones
                if pid not in before and title in ("", "N/A"):
                    kill_pid(pid)
            return "timeout", 0
        m = re.search(r"PAGES (\d+)", out)
        return ("ok", int(m.group(1))) if code == 0 and Path(pdf).is_file() else ("failed", 0)
    finally:
        _rmtree(work)


def libreoffice_to_pdf(soffice, docx, pdf, timeout=OFFICE_TIMEOUT, run=_run):
    """LibreOffice headless. A private profile folder keeps it from joining (or being blocked by) a LibreOffice the user has open."""
    work = Path(tempfile.mkdtemp(prefix="jf-office-"))
    try:
        outdir = work / "out"
        outdir.mkdir()
        profile = (work / "profile").resolve().as_uri()
        cmd = [soffice, f"-env:UserInstallation={profile}", "--headless", "--norestore", "--convert-to", "pdf",
               "--outdir", str(outdir), str(Path(docx).resolve())]
        code, _out, timed_out = run(cmd, timeout, None)
        if timed_out:
            return "timeout", 0
        made = outdir / (Path(docx).stem + ".pdf")
        if code != 0 or not made.is_file():
            return "failed", 0
        shutil.copyfile(made, pdf)
        return "ok", 0
    finally:
        _rmtree(work)


def pdf_text(pdf):
    """-> (pages, [text of each page]). Raises on a file pypdf cannot open."""
    from pypdf import PdfReader
    r = PdfReader(str(pdf))
    return len(r.pages), [(p.extract_text() or "") for p in r.pages]


def _reportlab_fonts(text):
    """Choose a local font pair with glyphs for the CV, including accented text."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont, TTFError

    chars = {ord(ch) for ch in text if not ch.isspace()}
    candidates = (("Arial", "arial.ttf", "arialbd.ttf"), ("Tahoma", "tahoma.ttf", "tahomabd.ttf"),
                  ("DejaVu", "DejaVuSans.ttf", "DejaVuSans-Bold.ttf"), ("Vera", "Vera.ttf", "VeraBd.ttf"),
                  ("YaHei", "msyh.ttc", "msyhbd.ttc"), ("Malgun", "malgun.ttf", "malgunbd.ttf"),
                  ("Gothic", "msgothic.ttc", "msgothic.ttc"))
    known = set(pdfmetrics.getRegisteredFontNames())
    for family, plain, bold in candidates:
        names = f"JF{family}", f"JF{family}Bold"
        try:
            fonts = [pdfmetrics.getFont(name) if name in known else TTFont(name, filename)
                     for name, filename in zip(names, (plain, bold))]
        except (OSError, TTFError):
            continue
        if all(chars <= font.face.charToGlyph.keys() for font in fonts):
            for name, font in zip(names, fonts):
                if name not in known:
                    pdfmetrics.registerFont(font)
            return names
    raise ValueError("No available PDF font covers the CV text.")


def _reportlab_pdf(docx, target):
    """Render the Word file's text in reading order and return the expected text."""
    from html import escape
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    cv = read_docx(docx)
    lines = cv["header"] + cv["body"] + cv["boxes"] + cv["notes"] + cv["footer"]
    expected = "\n".join(lines)
    if not cv["body"]:
        raise ValueError("The Word file has no readable body text.")
    with _REPORTLAB_LOCK:  # ReportLab shares the registered font objects between builds.
        normal, bold = _reportlab_fonts(expected)
        body = ParagraphStyle("CVBody", fontName=normal, fontSize=10.5, leading=15, spaceAfter=6)
        heading = ParagraphStyle("CVHeading", parent=body, fontName=bold, fontSize=12, spaceBefore=8, keepWithNext=True)
        title = ParagraphStyle("CVTitle", parent=heading, fontSize=20, leading=24, spaceBefore=0, spaceAfter=10)
        first = len(cv["header"])
        story = [Paragraph(escape(line), title if i == first else heading if line in cv["headings"] else body)
                 for i, line in enumerate(lines)]
        SimpleDocTemplate(str(target), pagesize=A4, leftMargin=48, rightMargin=48, topMargin=44, bottomMargin=44).build(story)
    return expected


def _pdf_characters(text):
    return "".join(unicodedata.normalize("NFC", text).split())


def export_pdf(docx, pdf, timeout=None, find_word=None, find_office=None, word=None, office=None):
    """Convert a layout-sensitive Word file using Word or LibreOffice."""
    return _publish_pdf(docx, pdf, lambda src, target: _legacy_pdf(src, target, timeout, find_word, find_office, word, office))


def export_cv_pdf(docx, pdf):
    """Make a searchable PDF from the selected CV without calling Office."""
    return _publish_pdf(docx, pdf)


def _publish_pdf(docx, pdf, office_converter=None):
    """Validate a scratch PDF before publishing it, keeping the previous version on failure."""
    docx, pdf = Path(docx), Path(pdf)
    if not docx.is_file() or docx.suffix.lower() != ".docx":
        return _msg("source_missing")
    if pdf.is_dir():
        return _msg("failed")
    if pdf.exists():
        try:
            with open(pdf, "ab"):
                pass
        except PermissionError:
            return _msg("locked")
        except OSError:
            return _msg("failed")
    try:
        pdf.parent.mkdir(parents=True, exist_ok=True)
        scratch = Path(tempfile.mkdtemp(prefix=".jf-pdf-", dir=pdf.parent))      # same drive as the PDF, so the final move cannot fail on a drive change
    except OSError:
        return _msg("failed")
    try:
        tmp = scratch / "cv.pdf"
        engine, expected = "reportlab", None
        if office_converter:
            engine, state = office_converter(docx, tmp)
            if engine is None or state != "ok":
                return _msg(state, engine=engine)
        else:
            try:
                expected = _reportlab_pdf(docx, tmp)
            except Exception as e:                      # noqa: BLE001 - malformed documents or unavailable fonts cannot produce an export
                errlog.warn("pdf.reportlab", RuntimeError(type(e).__name__), "No PDF was written.")
                return _msg("failed", engine=engine)
        try:
            n, texts = pdf_text(tmp)
        except Exception as e:                                    # pypdf raises many kinds of error on a broken file
            errlog.warn("pdf.export_pdf", e, "The program carried on with a default.")
            return _msg("unreadable", engine=engine)
        if n < 1 or not any(t.strip() for t in texts) or (expected is not None and _pdf_characters(" ".join(texts)) != _pdf_characters(expected)):
            return _msg("unreadable", engine=engine)
        try:
            os.replace(tmp, pdf)
        except PermissionError:
            return _msg("locked", engine=engine)
        except OSError:
            return _msg("failed", engine=engine)
        return {"ok": True, "code": "ok", "engine": engine, "pdf": str(pdf), "pages": n,
                "what": f"PDF ready ({n} page{'s' if n != 1 else ''}).", "why": "", "action_label": "Open folder"}
    finally:
        _rmtree(scratch)


def _legacy_pdf(docx, target, timeout, find_word_path, find_office, word, office):
    """Try Word then LibreOffice, keeping a timeout failure if neither succeeds."""
    engine, state, timed_out = None, "none", False
    options = {"timeout": timeout} if timeout else {}
    if (find_word_path or find_word)():
        engine = "word"
        state, _ = (word or word_to_pdf)(docx, target, **options)
        timed_out = state == "timeout"
    if state != "ok":
        soffice = (find_office or find_libreoffice)()
        if soffice:
            engine = "libreoffice"
            state, _ = (office or libreoffice_to_pdf)(soffice, docx, target, **options)
    if engine is None:
        return None, "word_not_found"
    return engine, "ok" if state == "ok" else "timeout" if timed_out or state == "timeout" else "failed"


# --------------------------------------------------------------------------- reading a .docx (no Word needed)

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
HEADING_STYLE = re.compile(r"(?i)^(heading|title|rubrik|überschrift)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<![\w/])\+?\d[\d \t ().-]{6,}\d(?![\w/])")      # no newline: two lines never join into one 'number'
YEAR_RANGE = re.compile(r"^(?:19|20)\d\d\s*[-–]\s*(?:19|20)\d\d$")
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"


def _para_text(p):
    """The words of one paragraph. Text boxes anchored in it are NOT part of it (they are read apart), tabs and line breaks become
    spaces and a non-breaking hyphen a hyphen, so 'Sales Manager<tab>2015<hyphen>2019' reads as it looks."""
    parts = []

    def walk(e):
        for c in e:
            if c.tag in (W + "txbxContent", MC + "Fallback"):
                continue
            if c.tag == W + "t":
                parts.append(c.text or "")
            elif c.tag in (W + "tab", W + "br", W + "cr"):
                parts.append(" ")
            elif c.tag == W + "noBreakHyphen":
                parts.append("-")
            else:
                walk(c)
    walk(p)
    return "".join(parts)


def _is_heading(p, text):
    st = p.find(f"{W}pPr/{W}pStyle")
    if st is not None and HEADING_STYLE.match(st.get(W + "val", "")):
        return True
    t = text.strip()
    return 2 < len(t) <= 40 and t == t.upper() and any(c.isalpha() for c in t)


def read_docx(path):
    """-> {'body': [paragraph texts in reading order, boxes excluded], 'headings': [...], 'header': [...], 'footer': [...],
    'boxes': [text-box paragraph texts], 'tables': [columns in each table], 'layout_tables': n}. Text in boxes is kept apart because an
    applicant system reads it late or not at all. A table with two or more columns counts as layout."""
    out = {"body": [], "headings": [], "header": [], "footer": [], "notes": [], "boxes": [], "tables": [], "layout_tables": 0}
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        doc = ElementTree.fromstring(z.read("word/document.xml"))
        all_boxes = list(doc.iter(W + "txbxContent"))
        copies = {id(b) for fb in doc.iter(MC + "Fallback") for b in fb.iter(W + "txbxContent")}     # Word keeps every box twice
        boxes = [b for b in all_boxes if id(b) not in copies]
        in_box = {id(p) for b in all_boxes for p in b.iter(W + "p")}
        for b in boxes:
            for p in b.iter(W + "p"):
                t = _para_text(p).strip()
                if t:
                    out["boxes"].append(t)
        for p in doc.iter(W + "p"):
            if id(p) in in_box:
                continue
            t = _para_text(p).strip()
            if t:
                out["body"].append(t)
                if _is_heading(p, t):
                    out["headings"].append(t)
        for tbl in doc.iter(W + "tbl"):
            first = tbl.find(W + "tr")
            cols = len(first.findall(W + "tc")) if first is not None else 0
            out["tables"].append(cols)
        out["layout_tables"] = sum(1 for c in out["tables"] if c >= 2)
        for key, pat in (("header", r"word/header\d*\.xml"), ("footer", r"word/footer\d*\.xml"), ("notes", r"word/(?:footnotes|endnotes)\.xml")):
            for n in sorted(x for x in names if re.fullmatch(pat, x)):
                for p in ElementTree.fromstring(z.read(n)).iter(W + "p"):
                    t = _para_text(p).strip()
                    if t:
                        out[key].append(t)
    return out


def _contacts(texts):
    joined = "\n".join(texts)
    phones = set()
    for m in PHONE.findall(joined):
        digits = re.sub(r"\D", "", m)
        if YEAR_RANGE.match(m.strip()) or not 8 <= len(digits) <= 15:      # '2015-2019' is a date range, not a number
            continue
        if len(digits) >= 9 or m.strip().startswith("+"):
            phones.add(digits)
    return {"email": set(EMAIL.findall(joined)), "phone": phones}


def _has_word(norm_text, phrase):
    """`phrase` as whole words in already-normalised text ('Go' is not found inside 'Django')."""
    p = _norm(phrase)
    return bool(p) and re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", norm_text) is not None


# --------------------------------------------------------------------------- the applicant-system read-back

def _squash(text):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text or "")).casefold()


def read_back(docx, pdf, name="", keywords=(), min_coverage=0.6):
    """What an applicant system would read from `pdf` (made from `docx`). -> {'ok', 'problems': [{'code', 'text'}], 'summary', 'headings',
    'boxes', 'layout_tables', 'coverage', 'missing'}. Problems are named warnings; `ok` is False when any exists.
    Codes: unreadable, text_lost, text_order, text_in_boxes, contact_only_in_header_footer, contact_missing_in_pdf, layout_table, keywords."""
    d = read_docx(docx)
    problems = []

    def add(code, text):
        problems.append({"code": code, "text": text})

    try:
        pages, texts = pdf_text(pdf)
    except Exception as e:
        errlog.warn("pdf.read_back", e, "The program carried on with a default.")
        return {"ok": False, "problems": [{"code": "unreadable", "text": "The PDF could not be read."}], "summary": "", "headings": [],
                "boxes": 0, "layout_tables": 0, "coverage": 0.0, "missing": list(keywords)}
    flat = _squash("\n".join(texts))
    if not flat:
        add("unreadable", "The PDF has no text a system could read (it may be an image).")
    # text order: every body paragraph is found in the PDF, each after the one before it
    pos, lost, disordered = 0, [], []
    for t in d["body"]:
        s = _squash(t)
        if len(s) < 4:
            continue
        i = flat.find(s, pos)
        if i >= 0:
            pos = i + len(s)
        elif flat.find(s) >= 0:
            disordered.append(t)
        else:
            lost.append(t)
    for t in lost[:5]:
        add("text_lost", f"This line is not in the PDF text: '{t[:60]}'")
    for t in disordered[:5]:
        add("text_order", f"This line comes in a different order in the PDF: '{t[:60]}'")
    if d["boxes"]:
        add("text_in_boxes", f"{len(d['boxes'])} line(s) sit in text boxes, which many systems skip: '{d['boxes'][0][:60]}'")
    # contact details: the body must hold them; a header or footer alone is skipped by many systems
    body_c, head_c = _contacts(d["body"]), _contacts(d["header"] + d["footer"])
    header_only = set()
    for kind in ("email", "phone"):
        if head_c[kind] and not body_c[kind]:
            header_only.add(kind)
            add("contact_only_in_header_footer", f"Your {'email address' if kind == 'email' else 'phone number'} is only in the header or footer; many systems skip those.")
    pdf_c = _contacts(texts)
    for kind in ("email", "phone"):
        if (body_c[kind] or head_c[kind]) and not pdf_c[kind] and kind not in header_only:
            add("contact_missing_in_pdf", f"Your {'email address' if kind == 'email' else 'phone number'} does not read back from the PDF.")
    if d["layout_tables"]:
        add("layout_table", f"{d['layout_tables']} table(s) with columns are used for layout; some systems read them out of order.")
    kws = [k for k in (str(k).strip() for k in keywords) if k]
    norm_pdf = _norm(" ".join(texts))
    missing = [k for k in kws if not _has_word(norm_pdf, k)]
    coverage = (len(kws) - len(missing)) / len(kws) if kws else 1.0
    if kws and coverage < min_coverage:
        add("keywords", f"Only {len(kws) - len(missing)} of {len(kws)} of the advert's words appear: missing {', '.join(missing[:6])}.")
    has_name = bool(name) and _squash(name) in flat if name else None
    has_phone = bool(pdf_c["phone"])
    has_mail = bool(pdf_c["email"])
    bits = ([f"name {'✓' if has_name else '✗'}"] if name else []) + [f"phone {'✓' if has_phone else '✗'}", f"email {'✓' if has_mail else '✗'}",
            f"{len(d['headings'])} headings in order" if not any(p["code"] in ("text_order", "text_lost") for p in problems) else f"{len(d['headings'])} headings, order not kept",
            f"{len(d['boxes'])} text boxes"]
    if name and not has_name:
        add("name_missing", "Your name does not read back from the PDF.")
    return {"ok": not problems, "problems": problems, "summary": "An applicant system would read: " + ", ".join(bits), "headings": d["headings"],
            "boxes": len(d["boxes"]), "layout_tables": d["layout_tables"], "coverage": round(coverage, 2), "missing": missing, "pages": pages}


# --------------------------------------------------------------------------- the export fact-check gate

QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", "−": "-", " ": " "})
MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april|june|july|august|september|october|november|december"
DATE = re.compile(rf"(?i)\b(?:(?:{MONTHS})\.?\s+)?(?:19|20)\d{{2}}\b")
NUMBER = re.compile(r"\d+(?:[.,:/-]\d+)*")
CAPS = re.compile(r"\b[A-ZÀ-Ý][\w'&-]+")
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9À-Ý\"'(])")


def _norm(text):
    t = unicodedata.normalize("NFKC", str(text or "")).translate(QUOTES)
    t = re.sub("[­​‌‍﻿]", "", t)
    return re.sub(r"\s+", " ", t).strip().casefold()


def _as_texts(items):
    """Statements may be strings or {'text'|'wording'|'answer': ..., 'confirmed': bool}; an entry not confirmed never counts (S17.2)."""
    out = []
    for it in items or []:
        if isinstance(it, dict):
            if it.get("confirmed") is not True:                  # a missing or false flag never counts; a bare string is the caller's word that it is confirmed
                continue
            it = it.get("text") or it.get("wording") or it.get("answer") or ""
        if str(it).strip():
            out.append(str(it))
    return out


BULLETS = "•·▪●◦*–-—‣▶►■□◆ \t"
ABBREVIATIONS = {"sr", "jr", "dr", "mr", "mrs", "ms", "prof", "no", "nos", "inc", "ltd", "co", "corp", "dept", "asst", "mgr", "dir", "st", "vs",
                 "gen", "eng", "mgt", "approx", "est", "fig", "ref", "vp", "svp", "evp", "avp", "ca", "cf", "e.g", "i.e", "etc", "u.s", "u.k"}


def _key(text):
    return _norm(text).lstrip(BULLETS).rstrip(" .;:,!")


def _split_sentences(text):
    """Cut at '. ' / '! ' / '? ' followed by a capital, digit or quote, but never after an abbreviation ('Sr. Manager', 'No. 1', 'Asst. Director')
    and for any alphabet (Polish, Greek, Cyrillic: the next letter only has to be upper case)."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    out, start = [], 0
    for m in re.finditer(r"(?<=[.!?])\s+(?=\S)", t):
        nxt = t[m.end()]
        if not (nxt.isupper() or nxt.isdigit() or nxt in "\"'(“‘"):
            continue
        before = t[start:m.start()]
        last = re.findall(r"[\w.]+", before)
        word = last[-1].rstrip(".").casefold() if last else ""
        if t[m.start() - 1] == "." and (word in ABBREVIATIONS or (len(word) == 1 and word.isalpha())):
            continue
        out.append(t[start:m.start()])
        start = m.end()
    out.append(t[start:])
    return [s for s in out if s.strip()]


def _units(text):
    """The whole text and each sentence of it, as comparison keys: a CV line may be used whole or sentence by sentence, never in pieces."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    return {_key(t)} | {_key(s) for s in _split_sentences(t)}


def fact_check(output, cv, statements=(), labels=(), label_prefixes=("Relevant to this role:", "Relevant f\u00f6r den h\u00e4r rollen:")):
    """The gate. `output`: paragraphs of the tailored CV (or its text). `cv`: paragraphs of the base CV(s). `statements`: the user's own
    confirmed statements. `labels`: fixed lines (headings the tool adds). `label_prefixes`: a fixed lead-in followed by the user's own
    statements joined by semicolons. -> {'ok', 'problems': [{'kind': sentence|number|date|name, 'text', 'detail'}], 'checked': n}.
    A sentence passes only when it IS a whole line or a whole sentence of ONE source (case, quotes, dashes and the closing full stop
    aside), so a cut-off figure, a dropped 'not', a fragment or two sources run together all fail. `statements` entries are strings
    (the caller vouches they are confirmed) or dicts, which count only with 'confirmed': True."""
    out_paras = output.splitlines() if isinstance(output, str) else list(output)
    cv_texts = [t for t in (cv.splitlines() if isinstance(cv, str) else cv) if str(t).strip()]
    sources = [_norm(t) for t in cv_texts + _as_texts(statements)]
    fixed = {_key(x) for x in labels}
    prefixes = [_norm(x) for x in label_prefixes]
    corpus = " \n ".join(sources + sorted(fixed))
    corpus_words = set(re.findall(r"[\w'&-]+", corpus))
    allowed = set(fixed)
    for t in cv_texts + _as_texts(statements):
        allowed |= _units(t)
    problems = []

    def inside(s):
        return _key(s) in allowed

    def extras(raw_sentence, norm_sentence):
        found = []
        for m in DATE.finditer(raw_sentence):
            if _norm(m.group()) not in corpus:
                found.append(("date", m.group()))
        covered = [m.span() for m in DATE.finditer(raw_sentence)]
        for m in NUMBER.finditer(raw_sentence):
            if any(a <= m.start() < b for a, b in covered):
                continue
            if _norm(m.group()) not in corpus:
                found.append(("number", m.group()))
        words = list(CAPS.finditer(raw_sentence))
        for m in words:
            if m.start() == 0 or raw_sentence[:m.start()].rstrip().endswith((".", ":", "!", "?")):
                continue
            if _norm(m.group()) not in corpus_words:
                found.append(("name", m.group()))
        return found

    checked = 0
    for para in out_paras:
        para = re.sub(r"\s+", " ", str(para or "")).strip()
        if not para:
            continue
        checked += 1
        n = _norm(para)
        if inside(n):
            continue
        pre = next((p for p in prefixes if n.startswith(p)), None)
        if pre:                                                       # fixed lead-in + the user's own statements
            cut = next((k for k in range(1, len(para) + 1) if _norm(para[:k]) == pre), None)       # not len(pre): hidden characters shift it
            rest = para[cut:].strip() if cut else ""
            parts = [x for x in rest.split(";") if x.strip(" .;")]
            if not parts:
                problems.append({"kind": "sentence", "text": para, "detail": "a lead-in with nothing of yours after it", "code": "lead_empty"})
            else:
                bad = _unmatched(parts, inside)
                for part in bad:
                    problems.append({"kind": "sentence", "text": part.strip(" .;"), "detail": "not in your CV or your confirmed statements", "code": "not_confirmed"})
            continue
        for sent in _split_sentences(para):
            ns = _norm(sent)
            if inside(ns):
                continue
            problems.append({"kind": "sentence", "text": sent.strip(), "detail": "not word for word in your CV, your confirmed statements or a fixed label", "code": "not_word"})
            for kind, val in extras(sent, ns):
                problems.append({"kind": kind, "text": val, "detail": f"this {kind} is in no source", "code": "fact_" + kind})
    return {"ok": not problems, "problems": problems, "checked": checked}


def _unmatched(parts, inside):
    """`parts` = the pieces of a '; '-joined line. A confirmed wording may itself hold a semicolon, so pieces are joined back
    wherever that makes an allowed text. -> the pieces that belong to no allowed text (empty = all fine)."""
    n = len(parts)
    best = {n: []}                                      # best[i] = unmatched pieces from i on, fewest first

    def solve(i):
        if i in best:
            return best[i]
        options = [[parts[i]] + solve(i + 1)]           # piece i alone is wrong
        for j in range(i + 1, n + 1):
            if inside(";".join(parts[i:j])):
                options.append(solve(j))
        best[i] = min(options, key=len)
        return best[i]
    return solve(0)


def check_export(docx, cv, statements=(), labels=(), **kw):
    """fact_check on everything a written .docx can print: body, text boxes, headers, footers, footnotes and endnotes."""
    d = read_docx(docx)
    return fact_check(d["body"] + d["boxes"] + d["header"] + d["footer"] + d["notes"], cv, statements, labels, **kw)
