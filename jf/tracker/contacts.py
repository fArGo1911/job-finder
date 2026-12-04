"""Your LinkedIn connections (from LinkedIn's own data export), used to show who you know - nothing more.

Where it looks: a LinkedIn data-export .zip (Basic_/Complete_LinkedInDataExport_*.zip) or a Connections.csv in the Job
Finder profile folder, its linkedin_import folder, or a path you set in this profile's settings (contacts_path); the Downloads folder is
never searched (W38). From a .zip ONLY Connections.csv is read; your
messages and everything else in the archive are never opened. Nothing is sent anywhere and nothing is fetched from
LinkedIn: the file is LinkedIn's own export that you downloaded.

What is used: name, company, position, the profile link and the date you connected. E-mail addresses are ignored.

What it gives the dashboard:
  * on a job: "You know 2 people at Telia" (matched on the employer's name);
  * on a recruiter-posted job and in the recruiter section: your contacts at that recruitment firm;
  * on Recruiters (weekly): the recruiters and headhunters in your network, grouped by firm.
"""
from jf.core.text import read_text_file, decode_text
import csv
import io
import re
import zipfile
from pathlib import Path

from jf.core import paths
from jf.core import employer_key
from . import recruiter_pick

MAX_EXPORT_BYTES = 50 * 1024 * 1024        # a real Connections.csv is a few MB; refuse a planted or damaged file above this


def own_places(cfg=None):
    """Where THIS profile's contacts may be: its own folder, its linkedin_import folder, and a folder or file the person named in this
    profile's own settings (config.json: "contacts_path"). Never Downloads or any other shared folder: another person's export that
    happens to sit there must never appear in this profile (W38). No setting and nothing in the profile = no contacts."""
    places = [paths.profile_dir(), paths.P("linkedin_import")]
    try:
        if cfg is None:
            from jf.core import load_json
            cfg = load_json(paths.P("config.json"), {})      # retry if another request is replacing settings
        named = str((cfg or {}).get("contacts_path") or "").strip()
    except (OSError, ValueError, AttributeError):
        named = ""
    if named:
        places.append(Path(named))
    return places


EXPORT_NAMES = ("*LinkedInDataExport*.zip", "Connections*.csv")     # the names a LinkedIn connections export has


def is_export_name(name):
    """True for a file name contacts reads as a connections export (Health step 8: such a file in linkedin_import is not an unreadable
    job import, and is never moved out of the folder)."""
    import fnmatch
    n = str(name or "").lower()
    return any(fnmatch.fnmatchcase(n, g.lower()) for g in EXPORT_NAMES)


def candidates(folders=None):
    folders = folders or own_places()
    out = []
    for f in folders:
        f = Path(f)
        if f.is_dir():
            out += [x for g in EXPORT_NAMES for x in f.glob(g)]
        elif f.is_file() and (f.suffix.lower() == ".zip" or f.suffix.lower() == ".csv"):      # a file named in the settings
            out.append(f)
    return sorted(out, key=lambda p: p.stat().st_mtime, reverse=True)


def _rows(text):
    """LinkedIn puts a few 'Notes:' lines above the header; start at the 'First Name' header."""
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines) if l.lstrip("﻿").startswith("First Name")), None)
    if start is None:
        return []
    try:
        return list(csv.DictReader(io.StringIO("\n".join(lines[start:]))))
    except csv.Error:         # a field larger than the reader allows: the file is unusable, the page says there is no list
        return []


def _no_mail(text):
    """Text from the export with anything that looks like an e-mail address taken out, whatever at-sign it uses (full-width and small forms are
    folded to @ first). The export's e-mail column is never read; this keeps one pasted into a name, company or position out too."""
    import re
    import unicodedata
    return " ".join(re.sub(r"\S*@\S*", "", unicodedata.normalize("NFKC", str(text or ""))).split())


def _web_link(text):
    """Only an http or https address is kept as a profile link; a javascript: or file: address in a made-up export becomes empty."""
    import unicodedata
    t = unicodedata.normalize("NFKC", str(text or "")).strip()
    return t if t.lower().startswith(("http://", "https://")) and "@" not in t else ""


def load(folders=None):
    """-> (connections, where it came from). Empty when there is no export yet."""
    for p in candidates(folders):
        try:
            if p.suffix.lower() == ".zip":
                with zipfile.ZipFile(p) as z:
                    name = next((n for n in z.namelist() if n.rsplit("/", 1)[-1].lower() == "connections.csv"), None)
                    if not name:
                        continue
                    if z.getinfo(name).file_size > MAX_EXPORT_BYTES:
                        raise OSError("Connections.csv is larger than 50 MB")
                    text = decode_text(z.read(name))
            else:
                text = read_text_file(p)
        except (OSError, zipfile.BadZipFile) as e:
            from jf.core import errlog
            errlog.warn("LinkedIn connections: reading the export", e, f"Skipped: {p.name}")
            continue
        people = []
        for r in _rows(text):
            name = _no_mail(" ".join(x for x in ((r.get("First Name") or "").strip(), (r.get("Last Name") or "").strip()) if x))
            if not name:
                continue
            company, position = _no_mail(r.get("Company")), _no_mail(r.get("Position"))
            people.append({"name": name, "company": company, "position": position, "url": _web_link(r.get("URL")),
                           "connected": (r.get("Connected On") or "").strip(), "key": employer_key(company),
                           "recruiter": recruiter_pick.is_recruiter(position)})
        if people:
            return people, p.name
    return [], ""


def name_words(name):
    """An employer's name as whole words, without AB / Ltd / Group / Sverige etc. ('Telia Sverige AB' -> ['telia'])."""
    return [w for w in re.findall(r"[a-z0-9åäö]+", employer_key_spaced(name)) if w]


def employer_key_spaced(name):
    return re.sub(r"\b(ab|aktiebolag|ltd|limited|plc|inc|llc|group|gmbh|sverige|sweden|uk|publ|international|"
                  r"holdings?|technologies|technology)\b", " ", (name or "").lower().replace("&", " and "))


def index(people):
    """Contacts grouped by the first word of their employer's name, for for_employer."""
    by = {}
    for p in people:
        w = name_words(p["company"])
        if w and len("".join(w)) >= 2:
            by.setdefault(w[0], []).append((w, p))
    return by


def for_employer(by, employer):
    """Your contacts at an employer. Same name after removing AB / Ltd / Group / Sverige etc., or one name is the other
    plus at most two more WHOLE words - and then only when some contact works at exactly the shorter name, which shows
    it is a company in its own right: 'Telia' finds 'Telia Company' and 'Telia Carrier' because people work at plain
    'Telia'; 'Forward' does not find 'Forward Recruit AB' when nobody works at plain 'Forward'; 'Eric' never finds
    'Ericsson'. A confidential recruiter job has no employer to match."""
    w = name_words(employer)
    if not w or len("".join(w)) < 2 or (employer or "").startswith("Confidential client"):   # 'BT', 'EY': exact only
        return []
    group = by.get(w[0], [])
    hit = []
    for cw, p in group:
        short, long_ = sorted((w, cw), key=len)
        if cw == w or (long_[:len(short)] == short and len("".join(short)) >= 4 and len(long_) - len(short) <= 2
                       and any(ow == short for ow, _ in group)):
            hit.append(p)
    return hit


def slim(p):
    return {k: p[k] for k in ("name", "company", "position", "url", "connected")}


def recruiter_network(people, directory_names=()):
    """Recruiters and headhunters you are connected to, grouped by firm; firms in recruiters.json first."""
    known = {employer_key(n): n for n in directory_names}
    firms = {}
    for p in people:
        in_dir = p["key"] in known
        if p["recruiter"] or in_dir:
            f = firms.setdefault(p["key"] or p["company"].lower(), {"firm": known.get(p["key"]) or p["company"] or "(no company)",
                                                                    "in_directory": in_dir, "people": []})
            f["people"].append(slim(p))
    return sorted(firms.values(), key=lambda f: (not f["in_directory"], -len(f["people"]), f["firm"].lower()))
