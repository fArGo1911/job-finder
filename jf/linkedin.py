"""LinkedIn, imported by you: alert emails (.eml or a read-only mailbox folder), saved job pages and pasted
links / descriptions (see jf/linkedin_pages.py). Nothing is fetched from linkedin.com, no LinkedIn login or
cookie is used. An alert email only carries title, company and location, so those vacancies are classed as
needing manual review until the full advert is saved.

NOTE: the readers have only been tested against sample emails and pages written in LinkedIn's layouts, not
against real ones."""
from jf.core.text import read_text_file
import email
import email.policy
import html
import re
import ssl
from datetime import datetime, timedelta

from jf.core import paths
from .core import NotConfigured, Result, TIMEOUT, short_err, strip_html, vacancy
from jf.core import errlog

LI_URL = re.compile(r"https?://[\w.]*linkedin\.com/(?:comm/)?jobs/view/(?:[\w%-]*?-)?(\d{6,})")
LI_SEPARATOR = re.compile(r"^[-_=*\s]{5,}$")
SUBJECT_KEYWORD = [re.compile(r"[“\"']([^”\"']{2,80})[”\"']\s*:"),
                   re.compile(r"(?i)job alert for (.+?)(?: in [^:]+)?$"),
                   re.compile(r"(?i)^(.{2,80}?):\s*\d+\+? new jobs?"),
                   re.compile(r"(?i)new jobs? (?:for|matching) (.+?)(?: in .+)?$")]


def alert_keyword(subject, body):
    """The saved search behind the alert, when the email states it."""
    for text in (subject or "", (body or "").strip().splitlines()[0] if (body or "").strip() else ""):
        for rx in SUBJECT_KEYWORD:
            m = rx.search(text.strip())
            if m:
                return m.group(1).strip()
    return ""


def _li(title, company, loc, job_id, published, keyword, alert_location=""):
    url = f"https://www.linkedin.com/jobs/view/{job_id}/"
    v = vacancy(title, company, loc, "LinkedIn alert email", url, url, published, source_id=job_id)
    v["alert_keyword"] = keyword
    v["alert_location"] = alert_location   # where the alert itself searches, e.g. 'Example City Area, Example Country'
    v["found_by"].add("LinkedIn alert" + (f": {keyword}" if keyword else "")
                      + (f" in {alert_location}" if alert_location else ""))
    return v


ALERT_HEAD = re.compile(r"(?i)^your job alert for (.+) in (.+?)\s*$")
ALERT_SECTION = re.compile(r"(?i)^(.+?) jobs in (.+?)\s*$")      # 'Head of Sales jobs in United Kingdom'
ALERT_CREATED = re.compile(r"(?i)^your job alert has been created:\s*(.+) in (.+?)(?-i:(?<=[a-z])\.)?\s*$")   # the mail sent when an alert is made ("D.C." keeps its stop)
ALERT_NOISE = re.compile(r"(?i)^(\d*\+?\s*new jobs? match|you.?ll receive notifications|new jobs from your other alerts|manage (your job )?alerts?|"
                         r"see (all|more) jobs|edit alert|this email was intended|you.?re? (are )?receiving|learn why|"
                         r"unsubscribe|jobs similar to your alert|there were no results)")
INSIGHT = re.compile(r"(?i)(school alumn|connections?\b|actively (hiring|recruiting)|fast growing|apply with|easy apply|"
                     r"promoted|be an early applicant|applicants?\b|top applicant|recruiting)")
# a line LinkedIn adds AFTER a job's place (only ever stripped from the end of a job with more than three lines, so a place "Remote" stays)
AFTER_PLACE = re.compile(r"(?i)(alumn|\balum\b|profile matches|top job pick|responses managed|^(hybrid|remote|on-?site)$|"
                         r"[£$€]\s?\d|\d\s?k\b.*/(yr|year|hr|hour)|medical|dental|vision\b|401\(?k|benefits?\b)")


def parse_alert_text(body, published, keyword="", alert_location=""):
    """LinkedIn's plain-text alert, as seen in real emails (Nov 2026). Each job is

        Title / Employer / Location / [insight lines such as 'Fast growing'] / View job: <link>

    with blank lines between them and a row of dashes after each job. The email opens with 'Your job alert
    for <search> in <place>' and may carry further sections for your other alerts ('<search> jobs in
    <place>'); the search and place are kept with each job. A job repeated in several sections is listed
    once, with every search that found it."""
    jobs, block, kw, where = {}, [], keyword, alert_location
    top = True           # True while the block opens a section (after the mail's head, a section heading or a noise line), False after a job
    for line in body.splitlines():
        line = re.sub(r"<[^>]+>", "", line).strip()
        m = LI_URL.search(line)
        if m:
            while len(block) > 3 and (INSIGHT.search(block[-1]) or AFTER_PLACE.search(block[-1])):
                block.pop()          # 'Fast growing', '2 company alumni', 'Hybrid', a salary ... follow the place
            # More than three lines left: an unknown line sits before the title only where a section opens (the search word,
            # 'Top job picks for you'), so there the LAST three are the job; after another job an unknown line follows the place,
            # so there the FIRST three are (Health D3-D5; meaning review of 30 Nov 2026).
            fields = block[-3:] if top else block[:3]
            block, top = [], False
            if not fields:
                continue
            title = fields[0]
            employer = fields[1] if len(fields) > 1 and not INSIGHT.search(fields[1]) else ""
            loc = fields[2] if len(fields) > 2 and not INSIGHT.search(fields[2]) else ""
            if m.group(1) in jobs:
                v = jobs[m.group(1)]
                v["found_by"].add("LinkedIn alert" + (f": {kw}" if kw else "") + (f" in {where}" if where else ""))
            else:
                jobs[m.group(1)] = _li(title, employer, loc, m.group(1), published, kw, where)
            continue
        if not line:
            continue
        head, section = ALERT_HEAD.match(line) or ALERT_CREATED.match(line), ALERT_SECTION.match(line)
        if LI_SEPARATOR.match(line):
            block = []
        elif ALERT_NOISE.match(line):
            block, top = [], True
        elif head or (section and not block):
            kw, where = (head or section).group(1).strip(), (head or section).group(2).strip()
            block, top = [], True
        elif "http" in line:
            block, top = [], True       # any other link line (manage alert, see all jobs) is never part of a job
        else:
            block.append(line)
    return list(jobs.values())


def parse_alert_html(body, published, keyword=""):
    """HTML-only alerts: the job title is the link text, 'Company · Location' follows it."""
    out, seen = [], set()
    marked = re.sub(r'(?is)<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                    lambda m: f"\n@@LINK {html.unescape(m.group(1))} @@ {strip_html(m.group(2))}\n", body)
    marked = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|td|h\d|li|table)>", "\n", marked)
    lines = [x for x in (strip_html(x) for x in marked.splitlines()) if x]
    for i, line in enumerate(lines):
        if not line.startswith("@@LINK "):
            continue
        href, _, text = line[7:].partition(" @@ ")
        m = LI_URL.search(href)
        if not m or not text.strip() or m.group(1) in seen:
            continue
        seen.add(m.group(1))
        after = [x for x in lines[i + 1:i + 6] if not x.startswith("@@LINK ")]
        company, loc = "", ""
        if after:
            parts = [x.strip() for x in re.split(r"\s[·•|]\s", after[0])]
            company = parts[0]
            loc = parts[1] if len(parts) > 1 else (after[1] if len(after) > 1 else "")
        out.append(_li(text, company, loc, m.group(1), published, keyword))
    return out


def parse_alert_email(raw_bytes):
    msg = email.message_from_bytes(raw_bytes, policy=email.policy.default)
    plain = msg.get_body(preferencelist=("plain",))
    rich = msg.get_body(preferencelist=("html",))
    plain, rich = (plain.get_content() if plain else ""), (rich.get_content() if rich else "")
    try:
        date = msg["date"].datetime.strftime("%Y-%m-%d") if msg["date"] else ""
    except Exception as e:
        errlog.warn("linkedin.parse_alert_email", e, "The program carried on with a default.")
        date = ""
    keyword = alert_keyword(str(msg["subject"] or ""), plain or strip_html(rich)[:200])
    return parse_alert_text(plain, date, keyword) or parse_alert_html(rich, date, keyword)


def from_mailbox(c, max_age_days, report=None):
    """Optional: read alert emails from one mailbox folder over IMAP, read-only. report (a dict), when given, gets
    report["partial"] = True when the search or a batch of messages could not be read (Health 4b: the one-time read of the
    jobs read wrongly before counts as done only when the whole read worked)."""
    report = report if report is not None else {}
    import imaplib
    box = imaplib.IMAP4_SSL(c["host"], int(c.get("port", 993)), timeout=TIMEOUT, ssl_context=ssl.create_default_context())
    try:
        box.login(c["username"], c["app_password"])
        ok, _ = box.select('"' + c["folder"].replace('"', "") + '"', readonly=True)
        if ok != "OK":
            raise RuntimeError(f"mailbox folder '{c['folder']}' not found")
        days = min(max_age_days, int(c.get("days_back", 14)))
        since = (datetime.now() - timedelta(days=days)).strftime("%d-%b-%Y")
        # only LinkedIn's job-alert sender, so a shared label ('LinkedIn', 'Jobb') can be used as it is
        ok, data = box.search(None, "SINCE", since, "FROM", '"' + c.get("sender", "jobalerts-noreply@linkedin.com") + '"')
        ids = data[0].split() if ok == "OK" else []
        if ok != "OK":
            report["partial"] = True
        out = []
        # Fetch only the subject, date and the plain-text part (about a tenth of each email), in batches.
        # PEEK leaves every message exactly as it is: nothing is marked read, moved or deleted.
        want = "(BODY.PEEK[HEADER.FIELDS (SUBJECT DATE)] BODY.PEEK[1.MIME] BODY.PEEK[1])"
        for i in range(0, len(ids), 40):
            ok, parts = box.fetch(b",".join(ids[i:i + 40]), want)
            if ok != "OK":
                report["partial"] = True
                continue
            pieces, num = {}, None
            for p in parts:
                if not isinstance(p, tuple):
                    continue
                # only the first piece of each message starts with its number: b'12 (BODY[...] {size}'
                m = re.match(rb"\s*(\d+) \(", p[0])
                num = m.group(1) if m else num
                item = p[0].rsplit(b"BODY[", 1)[-1]
                kind = "head" if item.startswith(b"HEADER") else "mime" if item.startswith(b"1.MIME") else "body"
                pieces.setdefault(num, {})[kind] = p[1]
            if len(pieces) < len(ids[i:i + 40]):
                report["partial"] = True          # the server sent fewer messages than were asked for
            for num, x in pieces.items():
                raw = x.get("head", b"").strip() + b"\r\n" + x.get("mime", b"").strip() + b"\r\n\r\n" + x.get("body", b"")
                out.extend(parse_alert_email(raw))
        return out, len(ids)
    finally:
        try:
            box.logout()
        except Exception as e:
            errlog.warn("linkedin.from_mailbox", e, "The program carried on with a default.")
            pass


IMPORT_KINDS = {".eml": "Alert email", ".html": "Saved page", ".htm": "Saved page", ".mhtml": "Saved page",
                ".mht": "Saved page", ".txt": "Pasted text"}


MISREAD_NOISE = re.compile(r"(?i)^\d*\+?\s*new jobs? match")
ALERT_WORD = re.compile(r"^LinkedIn alert: (.+?)(?: in .+)?$")
# the words LinkedIn writes in a place line besides a country ('London Area, United Kingdom', 'Greater London', 'Stockholm County')
PLACE_WORDS = re.compile(r"(?i)\b(area|county|region|metropolitan|greater|remote)\b")


def _country_names():
    from jf.profile import countries
    global _COUNTRY_RX
    if _COUNTRY_RX is None:
        names = [n for p in countries.all_packs().values() for n in p.get("names", [])]
        names += [n for v in countries.eea_names().values() for n in v]
        names = sorted({n for n in names if len(n) > 2}, key=len, reverse=True)
        _COUNTRY_RX = re.compile(r"(?i)\b(" + "|".join(re.escape(n) for n in names) + r")\b") if names else re.compile(r"(?!x)x")
    return _COUNTRY_RX


_COUNTRY_RX = None


def names_a_place(text, geo=None):
    """True when a place line names a place: a country, a word such as 'Area' or 'County', or one of the person's own places."""
    t = text or ""
    return bool(PLACE_WORDS.search(t) or _country_names().search(t) or (geo is not None and geo.area(t)[0]))


def misread_alert_rows(imports, jobs, geo=None):
    """Health 4b (30 Nov 2026): the jobs an earlier search read wrongly from alert e-mails, before the parser fix of step 2.
    Such a row's title is a noise line ('30+ new jobs match ...') or the alert's own search word, with the real title in the
    employer field and the real employer in the place field; a row titled 'Your job alert has been created: ...' has the real
    title in the place field and a notice line as its employer. The search words come from the alerts named in the jobs'
    'found by' lines and from those 'created' titles. One entry per job (a job in two e-mails is listed once):
    {job_id, url, was_title, title, employer, was_rejected, judged, _rows (the stored rows themselves)}; the place is not known
    until the e-mail is read again. judged: a shifted row was the copy the rules judged; when every shifted row of a job was only
    'the same job as another imported file', the rules judged a right copy and nothing was lost (Opus review, 30 Nov 2026).
    Rows read by the fixed parser (read_by 2) are never listed, so a real job titled like an alert word is listed at most once.
    geo (jf.profile.geo.Geo) lets the person's own places count as places too."""
    rows = [r for r in (imports if isinstance(imports, list) else []) if isinstance(r, dict) and str(r.get("file", "")).startswith("mailbox")
            and not r.get("read_by")]
    words = set()
    for j in (jobs if isinstance(jobs, list) else []):
        for f in (j.get("found_by") or []) if isinstance(j, dict) else []:
            m = ALERT_WORD.match(str(f))
            if m:
                words.add(m.group(1).strip().lower())
    for r in rows:
        m = ALERT_CREATED.match(str(r.get("title", "")))
        if m:
            words.add(m.group(1).strip().lower())
    out = {}
    for r in rows:
        t, emp, loc = (str(r.get(k) or "").strip() for k in ("title", "employer", "location"))
        if ALERT_CREATED.match(t):
            fixed = (loc, "")
        elif MISREAD_NOISE.match(t) or (t.lower() in words and emp and loc and not names_a_place(loc, geo)):
            # a job titled the same as the alert's search word ('Head of Sales') is real when its place line names a place;
            # in a shifted row the place line holds the employer
            fixed = (emp, loc)
        else:
            continue
        m = LI_URL.search(str(r.get("url", "")))
        if not fixed[0] or not m:
            continue
        g = out.setdefault(m.group(1), {"job_id": m.group(1), "url": r.get("url", ""), "was_title": t, "title": fixed[0],
                                        "employer": fixed[1], "was_rejected": False, "judged": False, "_rows": [], "_fixed": {}})
        g["_rows"].append(r)
        g["_fixed"][id(r)] = fixed
        if fixed[1] and not g["employer"]:
            g.update(title=fixed[0], employer=fixed[1], **({} if g["judged"] else {"was_title": t}))
        o = str(r.get("outcome", ""))
        g["was_rejected"] = g["was_rejected"] or o.startswith("rejected:")
        if not o.startswith("same job as another") and not g["judged"]:
            g.update(judged=True, was_title=t)      # 'was shown as' quotes the row the rules judged, not a duplicate
    return list(out.values())


def _previous_results(read=None):
    """The last search's results, or None when there are none or they cannot be read. `read` is the reader the caller hands in through ctx (the advert store's
    last_results_or_none: this layer does not import it); with none given, nothing is known about the last search."""
    if read is None:
        return None
    try:
        d = read()
    except Exception as e:
        errlog.warn("linkedin._previous_results", e, "The alert e-mails were read over the usual number of days.")
        return None
    return d if isinstance(d, dict) else None


def _misread_last_time(geo=None, read=None):
    """The jobs the last search judged on a shifted row; [] when there are none or anything goes wrong (the mailbox is read as usual)."""
    try:
        d = _previous_results(read)
        if not d:
            return []
        stats = d.get("stats") if isinstance(d.get("stats"), dict) else {}
        return [g for g in misread_alert_rows(stats.get("imports"), d.get("jobs"), geo) if g["judged"]]
    except Exception as e:
        errlog.warn("linkedin._misread_last_time", e, "The alert e-mails were read over the usual number of days.")
        return []


def import_record(file, kind, f, problems=()):
    """One line of the import log shown in the dashboard: what was found, what is missing."""
    missing = [name for name, key in (("title", "title"), ("employer", "employer"), ("location", "location"),
                                      ("link", "url")) if not f.get(key)]
    if not f.get("description"):
        state = "none"
    else:
        state = "partial" if f.get("partial") else "complete"
    return {"file": file, "kind": kind, "title": f.get("title", ""), "employer": f.get("employer", ""),
            "location": f.get("location", ""), "url": f.get("url", ""), "description_chars": len(f.get("description", "")),
            "description": state, "partial_reason": f.get("partial_reason", "") if state != "complete" else "",
            "missing": missing, "problems": list(problems), "outcome": "", "seniority": f.get("seniority", ""),
            "employment_type": f.get("employment_type", ""), "title_from_link": bool(f.get("from_slug"))}


def to_vacancy(f, source, file, saved_at):
    """Fields from an imported file -> the common vacancy format, marked as imported by you."""
    workplace = str(f.get("workplace") or "").casefold()
    v = vacancy(f["title"], f["employer"], f["location"], source, f["url"], f.get("apply_url", ""), f.get("published", ""),
                f.get("description", ""), f.get("employment_type", ""), source_id=f.get("job_id", ""),
                remote=workplace == "remote" if workplace else None)
    v["found_by"].add(f"{source}: {file}")
    v["user_import"] = True
    v["import_file"] = file
    v["partial"] = bool(f.get("partial")) and bool(f.get("description"))
    v["partial_reason"] = f.get("partial_reason", "")
    v["details_needed"] = not f["title"]
    if f.get("seniority"):
        v["listed_seniority"] = f["seniority"]
    return v


def linkedin_alerts(c, ctx):
    """LinkedIn and other job adverts you bring in yourself - nothing is fetched from LinkedIn:
      * alert emails (.eml) and, optionally, a read-only mailbox folder
      * saved job pages (Ctrl+S: .html / .mhtml), from LinkedIn or any job site with structured job data
      * pasted links or descriptions (.txt, written by the dashboard's Add a job)
    Files are read from the import folder and, for compatibility, the older alerts folder. Every file gets
    a line in ctx['imports'] saying what was extracted; nothing is silently dropped."""
    from . import linkedin_pages as lp
    res, notes, log = Result(), [], ctx.setdefault("imports", [])
    mb = c.get("mailbox", {})
    # the key comes from Windows Credential Manager (Settings > Connections); one typed into config.json is not read (R-04)
    from jf.profile import vault
    key = vault.load() if mb.get("enabled") else ""
    if mb.get("enabled") and mb.get("username") and key:
        max_age = c.get("max_alert_age_days", 45)
        # Health 4b: the last search read some jobs wrongly (before the parser fix), so this one reads the alert e-mails of
        # the whole max_alert_age_days again; the next search finds nothing wrong and reads the usual days again
        again, got, rep = _misread_last_time(ctx.get("geo"), ctx.get("previous_results")), set(), {}
        try:
            box = dict(mb, app_password=key, **({"days_back": max_age} if again else {}))
            jobs, n = from_mailbox(box, max_age, rep)
            for v in jobs:     # read_by 2: read by the fixed parser, so misread_alert_rows never lists it
                log.append(dict(import_record(f"mailbox: {mb['folder']}", "Alert email", v), read_by=2, _v=v))
                m = LI_URL.search(v.get("url", ""))
                got.add(m.group(1) if m else "")
            res.jobs += jobs
            notes.append(f"{n} alert emails read from mailbox folder '{mb['folder']}'")
            if again:
                notes.append(f"alert e-mails of the last {max_age} days read again: the last search read {len(again)} "
                             f"job{'s' if len(again) != 1 else ''} from them wrongly")
        except Exception as e:
            rep["partial"] = True
            from jf.profile.config_secrets import scrub
            msg = "sign-in refused - check username and app password" if "imaplib" in type(e).__module__ else scrub(short_err(e), key)
            res.problems.append(f"mailbox unavailable ({msg})")
        # Seat 35, 30 Nov 2026: the read again counts as done only when it worked. After a failed or partial read, every job read
        # wrongly that did not come back is kept as it was (its old rows, unchanged), so the next search finds it and tries
        # again; after a whole read a job that did not come back is beyond reach (its e-mail older than max_alert_age_days)
        pending = [g for g in again if g["job_id"] not in got] if rep.get("partial") else []
        for g in pending:
            log.extend(dict(r) for r in g["_rows"])
        if pending:
            notes.append(f"{len(pending)} job{'s' if len(pending) != 1 else ''} read wrongly before kept for the next search: "
                         f"the alert e-mails could not all be read")
    folders = []
    for name in dict.fromkeys([c.get("import_folder", "linkedin_import"), c.get("alerts_folder", "linkedin_alerts")]):
        paths.P(name).mkdir(parents=True, exist_ok=True)
        folders.append(paths.P(name))
    cutoff = (datetime.now() - timedelta(days=c.get("max_alert_age_days", 45))).strftime("%Y-%m-%d")
    counts = {"Alert email": 0, "Saved page": 0, "Pasted text": 0}
    for folder in folders:
        for f in sorted(folder.iterdir()):
            if f.is_dir() or f.name.startswith((".", "~")) or f.name.lower() in ("desktop.ini", "thumbs.db"):
                continue   # a page saved 'complete' also writes a '<name>_files' folder of pictures: not needed
            kind = IMPORT_KINDS.get(f.suffix.lower())
            if not kind:
                log.append(import_record(f.name, "Not read", {}, [
                    "not a supported file - save emails as .eml and pages as .html or .mhtml"]))
                continue
            counts[kind] += 1
            try:
                if kind == "Alert email":
                    got = parse_alert_email(f.read_bytes())
                    if not got:
                        log.append(import_record(f.name, kind, {}, ["no LinkedIn jobs could be read from this email"]))
                    for v in got:
                        v["source_id"] = lp.job_id_from(v["url"])
                        if v["published"] and v["published"] < cutoff:
                            log.append(dict(import_record(f.name, kind, v), outcome=f"skipped: alert older than "
                                            f"{c.get('max_alert_age_days', 45)} days"))
                            continue
                        log.append(dict(import_record(f.name, kind, v), _v=v))
                        res.jobs.append(v)
                    continue
                if kind == "Saved page":
                    text, where, saved_at = lp.read_saved_file(f)
                    page = lp.parse_page(text, where, saved_at, f.name)
                    items = ([page["job"]] if page["job"] else []) + page["list"]
                    if not items:
                        log.append(import_record(f.name, kind, {}, page["problems"] or ["nothing could be read"]))
                    for i, fields in enumerate(items):
                        src = "LinkedIn saved page" if page["is_linkedin"] else f"Saved page ({lp.site_name(fields['url'])})"
                        label = kind if i == 0 and page["job"] else "Saved search page (title only)"
                        v = to_vacancy(fields, src, f.name, saved_at)
                        log.append(dict(import_record(f.name, label, fields, page["problems"] if i == 0 else []), _v=v))
                        res.jobs.append(v)
                    continue
                saved_at = datetime.fromtimestamp(f.stat().st_mtime)
                items = lp.parse_text(read_text_file(f), saved_at)
                if not items:
                    log.append(import_record(f.name, kind, {}, ["the file is empty"]))
                for fields in items:
                    v = to_vacancy(fields, "LinkedIn (added by you)" if "linkedin.com" in fields["url"] or not fields["url"]
                                   else f"Added by you ({lp.site_name(fields['url'])})", f.name, saved_at)
                    probs = [] if fields["title"] else ["no job title - open the advert and add it with Add a job on the dashboard"]
                    log.append(dict(import_record(f.name, "Pasted link" if not fields["description"] else kind, fields,
                                                  probs), _v=v))
                    res.jobs.append(v)
            except Exception as e:
                log.append(import_record(f.name, kind, {}, [f"could not be read: {short_err(e)}"]))
    files = sum(counts.values())
    if files:
        notes.append(", ".join(f"{n} {k.lower()}{'s' if n != 1 else ''}" for k, n in counts.items() if n)
                     + " read from " + " and ".join(f"'{x.name}'" for x in folders))
    failed = [r for r in log if r["problems"] and "_v" not in r]
    if failed:
        res.problems.append(f"{len(failed)} file(s) could not be imported - see 'Imported by you' in the dashboard")
    if not notes and not res.problems and not log:
        raise NotConfigured(f"nothing imported yet - save LinkedIn job pages (Ctrl+S) or alert emails into the "
                            f"'{folders[0].name}' folder, or use Add a job on the dashboard (see LinkedIn Setup Guide)")
    # the same job saved twice, or in two alert emails: keep the fuller copy; the dashboard log notes the repeat.
    # A saved page and an alert for the same job are both kept here: the normal de-duplication merges them,
    # keeping the full advert AND the alert's details (its search keyword, its source).
    best = {}
    key = lambda v: (v["url"] or id(v), v["source"])  # noqa: E731
    for v in res.jobs:
        if key(v) not in best or len(v["description"]) > len(best[key(v)]["description"]):
            best[key(v)] = v
    res.read, res.jobs = len(res.jobs), list(best.values())
    for r in log:
        v = r.get("_v")
        if v is not None and best.get(key(v)) is not v:
            r["outcome"] = "same job as another imported file - the fuller copy was used"
    res.note = "; ".join(notes)
    return res
