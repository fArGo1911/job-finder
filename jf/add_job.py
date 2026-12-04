"""Add one job by hand in a command window (`job_finder.py --add-job [saved files]`), three ways, and see at once what
was understood. Everyday use is the dashboard's Add a job (jf/web/server.py add_job); a saved page (Ctrl+S in the
browser) can also be saved straight into the import folder.

  1  paste a job link
  2  paste a job description (copy it in the browser first)
  3  import a saved page

Everything is written into the import folder and goes through the normal search pipeline on the next run.
Nothing is fetched from LinkedIn."""
from jf.core.text import read_text_file
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from . import linkedin_pages as lp
from jf.core import paths
from .core import FULL_ADVERT_CHARS, load_json


def read_clipboard():
    """Text on the Windows clipboard (through PowerShell; nothing leaves the PC)."""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"], capture_output=True,
                           timeout=15)
        return r.stdout.decode("utf-8", errors="replace") if r.returncode == 0 else ""
    except Exception as e:
        from jf.core import errlog
        errlog.warn("Add a job: reading the clipboard", e, "Treated as an empty clipboard.")
        return ""


def folder():
    cfg = load_json(paths.P("config.json"), {})
    f = paths.P(cfg.get("linkedin", {}).get("import_folder", "linkedin_import"))
    f.mkdir(parents=True, exist_ok=True)
    return f


def stamp(prefix):
    return f"{prefix}-{datetime.now():%Y%m%d-%H%M%S}"


def show(fields_list, out):
    """Tell the user exactly what was found - and what was not."""
    for f in fields_list:
        out("")
        out("  What Job Finder understood:")
        for label, key in (("Job title", "title"), ("Employer", "employer"), ("Location", "location"),
                           ("Link", "url")):
            val = f.get(key) or ""
            note = " (taken from the link)" if key in ("title", "employer") and f.get("from_slug") and val else ""
            out(f"    {label:<12} {'OK  ' + val[:90] + note if val else 'MISSING'}")
        d = f.get("description") or ""
        if not d:
            out(f"    {'Description':<12} MISSING - the job cannot be assessed against your CV until it is added")
        elif f.get("partial"):
            out(f"    {'Description':<12} PARTIAL ({len(d):,} characters) - {f.get('partial_reason')}")
        else:
            out(f"    {'Description':<12} OK  complete ({len(d):,} characters)")
        for label, key in (("Seniority", "seniority"), ("Job type", "employment_type")):
            if f.get(key):
                out(f"    {label:<12} {f[key]}")


def add_link(ask, out):
    url = ask("Paste the job link and press Enter: ").strip().strip('"')
    if not re.match(r"https?://", url):
        out("  That is not a web link - nothing was added.")
        return None
    fields = lp.parse_text(url)[0]
    if not fields["title"]:
        fields["title"] = ask("Job title (Enter to skip): ").strip()
    if not fields["employer"]:
        fields["employer"] = ask("Employer (Enter to skip): ").strip()
    fields["location"] = ask("Location, e.g. your city (Enter to skip): ").strip()
    return fields


def add_description(ask, out, clipboard):
    text = clipboard().strip()
    if len(text) < 40:
        out("  The clipboard is empty or very short. In the browser, select the job description (or the")
        out("  whole page with Ctrl+A), press Ctrl+C, then choose 2 again.")
        return None
    out(f"  Read {len(text):,} characters from the clipboard: \"{re.sub(r'\s+', ' ', text[:110])}...\"")
    guess = lp.parse_text(text)[0]
    url = guess["url"] or ask("Job link (recommended - Enter to skip): ").strip().strip('"')
    fields = lp.parse_text(f"URL: {url}\n---\n{text}")[0] if url else guess
    fields["title"] = ask(f"Job title{' [' + fields['title'] + ']' if fields['title'] else ''}: ").strip() or fields["title"]
    fields["employer"] = ask(f"Employer{' [' + fields['employer'] + ']' if fields['employer'] else ''}: ").strip() \
        or fields["employer"]
    fields["location"] = ask("Location, e.g. your city: ").strip()
    return fields


def write_text_file(fields, target):
    head = [f"URL: {fields['url']}", f"Title: {fields['title']}", f"Employer: {fields['employer']}",
            f"Location: {fields['location']}", "---", fields.get("description") or ""]
    name, n = stamp("added") + ".txt", 1
    while (target / name).exists():          # two jobs added within one second: never overwrite the first
        n += 1
        name = f"{stamp('added')}-{n}.txt"
    (target / name).write_text("\n".join(head), encoding="utf-8")
    return name


def import_file(path, target, out):
    src = Path(path.strip().strip('"'))
    if not src.is_file():
        out(f"  File not found: {src}")
        return None, None
    if src.suffix.lower() not in (".html", ".htm", ".mhtml", ".mht", ".eml", ".txt"):
        out("  Only saved pages (.html, .mhtml), alert emails (.eml) and text files can be imported.")
        return None, None
    dest = target / src.name
    if dest.exists() and dest.read_bytes() != src.read_bytes():
        dest = target / f"{src.stem} ({stamp('copy')}){src.suffix}"
    if src.resolve() != dest.resolve():
        shutil.copy2(src, dest)   # only the page itself: the '<name>_files' picture folder is not needed
    if src.suffix.lower() == ".eml":
        from .linkedin import parse_alert_email
        jobs = parse_alert_email(dest.read_bytes())
        out(f"  Alert email: {len(jobs)} job(s) found." if jobs else "  No LinkedIn jobs could be read from this email.")
        return dest.name, [{"title": v["title"], "employer": v["employer"], "location": v["location"], "url": v["url"],
                            "description": ""} for v in jobs]
    if src.suffix.lower() == ".txt":
        return dest.name, lp.parse_text(read_text_file(dest))
    text, where, saved_at = lp.read_saved_file(dest)
    page = lp.parse_page(text, where, saved_at, dest.name)
    for p in page["problems"]:
        out(f"  Problem: {p}")
    if page["list"]:
        out(f"  This is a saved search page: {len(page['list'])} more job(s) listed, title only.")
    return dest.name, ([page["job"]] if page["job"] else [])


def safe(ask):
    """End of input (window closed, nothing typed) counts as 'done', never as a crash."""
    def wrapped(prompt=""):
        try:
            return ask(prompt)
        except (EOFError, KeyboardInterrupt, StopIteration):
            print()
            return "q" if "Choose" in prompt else ""
    return wrapped


def run(argv, ask=input, out=print, clipboard=read_clipboard, search=None):
    ask = safe(ask)
    target = folder()
    dropped = [a for a in argv if not a.startswith("--")]
    if dropped:
        for path in dropped:
            name, fields = import_file(path, target, out)
            if fields is not None:
                out(f"  Saved as {name} in the '{target.name}' folder.")
                show(fields, out)
        return finish(ask, out, search)
    while True:
        out("")
        out("Add a job to Job Finder")
        out("  1  Paste a job link")
        out("  2  Paste a job description (copy it in the browser first)")
        out("  3  Import a saved page (Ctrl+S in the browser) - or drag the file into this window")
        out("  Q  Done")
        choice = ask("Choose 1, 2, 3 or Q: ").strip().lower().strip('"')
        if choice in ("q", ""):
            break
        if choice == "1":
            fields = add_link(ask, out)
        elif choice == "2":
            fields = add_description(ask, out, clipboard)
        elif choice == "3" or Path(choice).suffix.lower() in (".html", ".htm", ".mhtml", ".mht", ".eml", ".txt"):
            path = choice if choice != "3" else ask("Drag the saved file into this window (or type its path), then Enter: ")
            name, fl = import_file(path, target, out)
            if fl is not None:
                out(f"  Saved as {name} in the '{target.name}' folder.")
                show(fl, out)
            continue
        else:
            out("  Please choose 1, 2, 3 or Q.")
            continue
        if fields:
            name = write_text_file(fields, target)
            out(f"  Saved as {name} in the '{target.name}' folder.")
            show([fields], out)
    return finish(ask, out, search)


def finish(ask, out, search):
    out("")
    out("Added jobs are assessed in the next search, with the same rules as every other source.")
    if search and ask("Run the search now? (y/N): ").strip().lower().startswith("y"):
        return search()
    return 0
