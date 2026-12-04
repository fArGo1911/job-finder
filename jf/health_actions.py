"""Health step 8 (S52 rebuild, audit sections 7 and 9): what the buttons of a "needs you" row do.

Part 1, the import-file row: "Show the file" opens the import folder with the file selected; "Remove it from the folder" moves the
file to state\\import_removed (never deleted), so the row clears at the next look, and Undo moves it back. Only a plain file name that
is in one of the person's import folders is acted on; anything else is refused and nothing moves or opens.

Part 2, the failing-source row: Switch it off (with Undo), Try again, Change the address (read once before saving). The row's id is
"source_failing:<what>", what = the search log key (jf/core/failures.py): a whole source ("JobTech"), or one site of a source made of
many ("Employer career sites (optional watch list) · gigs (greenhouse)", "Recruiters and executive search · Michael Page Sweden").
Each is switched off where the search reads it: a watched employer in the watch list, a recruiter in recruiters.json, a whole source
in config.json (by the web layer's toggle). A change is undone from a copy kept here (state\\health_undo.json), never from what the
page sends back."""
import json
import re
import secrets
import shutil
import subprocess
from jf import launch
from datetime import datetime
from pathlib import Path

from jf.core import paths
from jf.core import safefile

REMOVED = ("state", "import_removed")
SITE_RX = re.compile(r"(.+) \(([a-z0-9_]+)\)")          # 'gigs (greenhouse)': how jf/sources/ats read_all names a failing site
UNDO_FILE = ("state", "health_undo.json")
UNDO_KEEP = 20


def import_folders(cfg):
    """The person's import folders, as jf/linkedin.py reads them (import and alerts folder, each once)."""
    li = (cfg or {}).get("linkedin") or {}
    return [paths.P(n) for n in dict.fromkeys([li.get("import_folder", "linkedin_import"), li.get("alerts_folder", "linkedin_alerts")])]


def _plain(name):
    name = str(name or "")
    return name if name and name == Path(name).name and "/" not in name and "\\" not in name and name not in (".", "..") else ""


def find_import_file(cfg, name):
    """The file of that plain name in one of the import folders, or None."""
    name = _plain(name)
    if not name:
        return None
    for folder in import_folders(cfg):
        f = folder / name
        if f.is_file():
            return f
    return None


def _explorer_select(path):
    launch.reveal(path)


def open_profile_folder(opener=None):
    """Part 3, the disk-space row's "Open the folder": the folder that holds the person's files, in Explorer. Nothing else can be opened."""
    folder = paths.profile_dir()
    if not folder.is_dir():
        return {"ok": False, "code": "not_found"}
    try:
        (opener or (launch.open_folder))(folder)
    except OSError:                       # Explorer could not be started: the row says so, no red error line
        return {"ok": False, "code": "cannot_open"}
    return {"ok": True}


def show_file(cfg, name, opener=None):
    f = find_import_file(cfg, name)
    if not f:
        return {"ok": False, "code": "not_found"}
    (opener or _explorer_select)(f)
    return {"ok": True}


def remove_file(cfg, name):
    """Move the file out of its import folder; -> {ok, undo}. `undo` names the set-aside copy and where it came from."""
    from jf.tracker import contacts
    f = find_import_file(cfg, name)
    if not f:
        return {"ok": False, "code": "not_found"}
    if contacts.is_export_name(f.name):           # the connections export: contacts reads it from this folder, so it stays (step 8 review)
        return {"ok": False, "code": "contacts"}
    aside = paths.P(*REMOVED)
    aside.mkdir(parents=True, exist_ok=True)
    target, i = aside / f.name, 1
    while target.exists():                         # a second file of the same name never writes over the first
        i += 1
        target = aside / f"{f.stem} ({i}){f.suffix}"
    shutil.move(str(f), str(target))
    return {"ok": True, "undo": {"aside": target.name, "folder": f.parent.name, "name": f.name}}


def undo_remove(cfg, undo):
    """Put a removed file back where it was; refused (nothing moves) when a file of that name is there again or the copy is gone."""
    undo = undo if isinstance(undo, dict) else {}
    aside, name, folder = _plain(undo.get("aside")), _plain(undo.get("name")), _plain(undo.get("folder"))
    home = next((f for f in import_folders(cfg) if f.name == folder), None)
    src = paths.P(*REMOVED) / aside if aside else None
    if not (src and name and home and src.is_file()):
        return {"ok": False, "code": "not_found"}
    if (home / name).exists():
        return {"ok": False, "code": "exists"}
    home.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(home / name))
    return {"ok": True}


# ---- part 2: the failing-source row
def source_target(what, cfg=None):
    """What a failing row's key names: {"type": "site"|"recruiter"|"source", "name", ...}, or None when Job Finder cannot act on it."""
    from jf.core import failures
    from jf.core.failures import SEP
    from jf.sources import registry
    from jf import recruiters, watchlist
    what = str(what or "")
    if SEP not in what:
        key = registry.source_keys().get(what)
        if what.startswith(failures.MANY_SITES):      # one unreadable entry of a many-site source is never "the whole source": switching it off would stop every site
            return None
        section = (cfg or {}).get(key)
        if key and (isinstance(section, dict) or key in registry.OPT_IN):
            return {"type": "source", "key": key, "name": what, "off": not registry.source_enabled(key, section)}
        return None
    source, site = what.split(SEP, 1)
    if source == registry.reported_as("career_sites"):
        m = SITE_RX.fullmatch(site)
        if not m:
            return None
        board, platform = m.group(1), m.group(2)
        for e in watchlist.employers():
            if e.get("platform") == platform and str(e.get("board")) == board:
                return {"type": "site", "id": e["id"], "platform": platform, "board": board, "name": e.get("name") or board,
                        "off": e.get("active", True) is False}
        return None
    if source == registry.reported_as("recruiters"):
        i = firm_index(recruiters.load(), site)
        if i is not None:
            return {"type": "recruiter", "name": site, "off": not recruiters.load()[i].get("active")}
    return None


def firm_index(rows, name):
    """The recruiter the search reads under that name: the first of that name whose kind is read, an active one first. One picker for every
    button, so Switch it off, Try again and Change the address always act on the firm the failing row is about."""
    same = [n for n, r in enumerate(rows) if isinstance(r, dict) and r.get("name") == name and r.get("kind") in __import__("jf.recruiters", fromlist=["x"]).READ_KINDS]
    return next((n for n in same if rows[n].get("active")), same[0] if same else None)


def source_actions(what, cfg=None):
    """The buttons that work for this row. A whole source can only be switched off: its address is Job Finder's, not the person's."""
    t = source_target(what, cfg)
    if not t:
        return []
    return ["switch_off"] if t["type"] == "source" else ["change_address", "switch_off", "try_again"]


def _read_kept():
    f = paths.P(*UNDO_FILE)
    try:
        kept = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except (OSError, ValueError):
        kept = {}
    return kept if isinstance(kept, dict) else {}


def _write_kept(kept):
    f = paths.P(*UNDO_FILE)
    f.parent.mkdir(parents=True, exist_ok=True)
    safefile.write_atomic(f, json.dumps(kept, indent=1, ensure_ascii=False))


def _keep_undo(entry):
    kept = _read_kept()
    token = secrets.token_hex(8)
    kept[token] = dict(entry, at=datetime.now().isoformat(timespec="seconds"))
    _write_kept(dict(list(kept.items())[-UNDO_KEEP:]))
    return token


def _take_undo(token):
    kept = _read_kept()
    entry = kept.pop(str(token or ""), None)
    if entry is not None:
        _write_kept(kept)
    return entry


def _recruiter_edit(name, fields):
    """Set `fields` ({"active": bool} and/or {"feed": str}) on one recruiter in recruiters.json -> its values before, or None when it is
    not there. The file is often laid out by hand (one firm per line): only those values change in the text, the layout and line endings
    stay, and the result is checked to be exactly the old data with those fields changed before it is written (a dated copy first)."""
    from jf import recruiters
    f = recruiters.directory()
    try:
        text = f.read_bytes().decode("utf-8")
    except FileNotFoundError:
        return None
    data = json.loads(text)
    rows = data.get("recruiters", []) if isinstance(data, dict) else []
    i = firm_index(rows, name)
    m = re.search(r'"recruiters"\s*:\s*\[', text)
    if i is None or not m:
        return None
    spans, pos, dec = [], m.end(), json.JSONDecoder()
    while True:                                    # each firm's {...} in the text, in order
        while pos < len(text) and text[pos] in " \t\r\n,":
            pos += 1
        if pos >= len(text) or text[pos] == "]":
            break
        _, end = dec.raw_decode(text, pos)
        spans.append((pos, end))
        pos = end
    if len(spans) != len(rows):
        return None
    s, e = spans[i]
    obj = text[s:e]
    for k, v in fields.items():
        val = json.dumps(v, ensure_ascii=False)
        rx = re.compile(r'("%s"\s*:\s*)(true|false|null|"(?:[^"\\]|\\.)*")' % re.escape(k))
        obj = rx.sub(lambda mm: mm.group(1) + val, obj, count=1) if rx.search(obj) else re.sub(r"\s*\}$", lambda mm: f', "{k}": {val}' + mm.group(0), obj, count=1)
    new = text[:s] + obj + text[e:]
    want = dict(data, recruiters=[dict(r, **fields) if n == i else r for n, r in enumerate(rows)])
    if json.loads(new) != want:                    # never write a file that is not exactly the intended change
        return None
    before = {k: rows[i].get(k) for k in fields}
    safefile.write_atomic(f, new, newline="")      # write_atomic keeps a dated copy first
    return before


def switch_off(cfg, what, toggle=None):
    """Stop reading the failing site or source; -> {ok, name, undo}. toggle(key, enabled) switches a whole source (the web layer's)."""
    from jf import watchlist
    t = source_target(what, cfg)
    if not t:
        return {"ok": False, "code": "not_found"}
    if t["type"] == "site":
        before, _ = watchlist._edit(t["id"], lambda e: e.update(active=False, paused_at=watchlist._now()))
        undo = {"type": "site", "id": t["id"], "before": {k: before.get(k) for k in ("active", "paused_at")}}
    elif t["type"] == "recruiter":
        before = _recruiter_edit(t["name"], {"active": False})
        if before is None:
            return {"ok": False, "code": "not_found"}
        undo = {"type": "recruiter", "name": t["name"], "before": {"active": before["active"]}}
    else:
        if t["off"] or not toggle or not (toggle(t["key"], False) or {}).get("ok"):      # already off by the person's own choice: nothing to change, no Undo that would switch it on
            return {"ok": False, "code": "not_found"}
        undo = {"type": "source", "key": t["key"], "before": {"enabled": True}}
    return {"ok": True, "name": t["name"], "undo": _keep_undo(undo)}


def undo_source(cfg, token, toggle=None):
    """Put back what switch_off or change_address changed, from the copy kept at the time; a second Undo of the same change does nothing."""
    from jf import watchlist
    u = _take_undo(token)
    if not u:
        return {"ok": False, "code": "undo_gone"}
    before = u.get("before") or {}
    if u.get("type") == "site":
        def put(e):
            for k, v in before.items():
                if v is None:
                    e.pop(k, None)
                else:
                    e[k] = v
        try:
            watchlist._edit(u.get("id"), put)
        except KeyError:
            return {"ok": False, "code": "undo_gone"}
    elif u.get("type") == "recruiter":
        if _recruiter_edit(u.get("name"), {k: v for k, v in before.items() if k in ("active", "feed") and v is not None}) is None:
            return {"ok": False, "code": "undo_gone"}
    elif u.get("type") == "source" and toggle:
        toggle(u.get("key"), bool(before.get("enabled", True)))
    else:
        return {"ok": False, "code": "undo_gone"}
    return {"ok": True}


def _ctx(cfg):
    from jf.profile.geo import Geo
    geo = Geo(cfg)
    return {"geo": geo, "roles": cfg.get("target_roles") or [], "places": geo.search_terms()}


def _read_site(cfg, platform, board):
    """Read one employer board once, the way the search does -> (jobs listed, problem or '')."""
    from jf.sources import ats
    res = ats.read_all({platform: [board]}, dict(_ctx(cfg), career_sites={platform: [board]}))
    return res.read, (res.problems[0] if res.problems else "")


def _read_firm(cfg, r):
    """Read one recruiter's vacancy list once, the way the search does (job pages are not opened) -> vacancies listed; raises when it fails."""
    from jf import recruiters
    from jf.sources import ats
    if r["kind"] == "teamtailor":
        return ats.teamtailor(r["feed"], _ctx(cfg))[1]
    html = recruiters.render(r["feed"])[0] if r["kind"] == "browser" else None
    return len(recruiters.listing(r["feed"], r["link"], html, cards=r["kind"] == "browser", no_title=r.get("no_title")))


def _firm(name):
    from jf import recruiters
    rows = recruiters.load()
    return dict(rows[firm_index(rows, name)])


def try_again(cfg, what, read_site=None, read_firm=None):
    """Read the failing site once now -> {ok, name, listed} or {ok: False, code: "still_failing"}. Nothing is saved: the row goes when a search reads it."""
    t = source_target(what, cfg)
    if not t or t["type"] == "source":
        return {"ok": False, "code": "not_found"}
    try:
        if t["type"] == "site":
            listed, problem = (read_site or _read_site)(cfg, t["platform"], t["board"])
            if problem:
                return {"ok": False, "code": "still_failing", "name": t["name"]}
        else:
            listed = (read_firm or _read_firm)(cfg, _firm(t["name"]))
    except Exception as e:                  # noqa: BLE001  any failure to read is "still failing"; the reason goes to the log for For support
        from jf.core import errlog
        errlog.warn("Health: Try again " + str(t["name"])[:60], e, "The row says it is still failing.")
        return {"ok": False, "code": "still_failing", "name": t["name"]}
    return {"ok": True, "name": t["name"], "listed": int(listed or 0)}


def change_address(cfg, what, address, read_site=None, read_firm=None, classify=None):
    """Point the failing site at a new address, read once before saving: if Job Finder can't read it there, the old address stays.
    -> {ok, name, listed, undo} or {ok: False, code}: code is "not_an_address", "cannot_read", "already" or "not_found"."""
    from jf import watchlist
    from jf.core.http import public_http_url
    from jf.sources import ats
    t = source_target(what, cfg)
    if not t or t["type"] == "source":
        return {"ok": False, "code": "not_found"}
    text = str(address or "").strip()
    url = text if "//" in text else "https://" + text
    if not re.match(r"https?://[^\s/]+\.[^\s]+$", url) or not public_http_url(url):
        return {"ok": False, "code": "not_an_address", "name": t["name"]}
    try:
        if t["type"] == "site":
            found = (classify or watchlist.classify)(url)
            if found.get("kind") == "already" and found.get("id") != t["id"]:
                return {"ok": False, "code": "already", "name": t["name"], "other": found.get("name") or ""}
            if found.get("kind") == "already":                 # the same site's own address: nothing to change
                found = {"kind": "platform", "platform": t["platform"], "board": t["board"]}
            if found.get("kind") != "platform":
                return {"ok": False, "code": "cannot_read", "name": t["name"]}
            watchlist._check(found["platform"], found["board"], url)
            listed, problem = (read_site or _read_site)(cfg, found["platform"], found["board"])
            if problem or not listed:        # a board that does not exist can answer with an empty list: an address that lists no jobs is not saved
                return {"ok": False, "code": "cannot_read", "name": t["name"]}
            before, _ = watchlist._edit(t["id"], lambda e: e.update(platform=found["platform"], board=found["board"], careers_url=url))
            undo = {"type": "site", "id": t["id"], "before": {k: before.get(k) for k in ("platform", "board", "careers_url")}}
        else:
            r = _firm(t["name"])
            if r["kind"] == "teamtailor":
                d = ats.discover(url)
                if not d or d[0] != "teamtailor":
                    return {"ok": False, "code": "cannot_read", "name": t["name"]}
                r["feed"] = d[1]
            else:
                r["feed"] = url
            listed = (read_firm or _read_firm)(cfg, r)
            if not listed:                  # a page where the firm's job links are not found is not its vacancy page
                return {"ok": False, "code": "cannot_read", "name": t["name"]}
            before = _recruiter_edit(t["name"], {"feed": r["feed"]})
            if before is None:
                return {"ok": False, "code": "not_found"}
            undo = {"type": "recruiter", "name": t["name"], "before": {"feed": before["feed"]}}
    except (StopIteration, KeyError):
        return {"ok": False, "code": "not_found"}
    except Exception as e:                  # noqa: BLE001  the new address could not be read: the old one stays
        from jf.core import errlog
        errlog.warn("Health: Change the address " + str(t["name"])[:60], e, "The old address was kept.")
        return {"ok": False, "code": "cannot_read", "name": t["name"]}
    return {"ok": True, "name": t["name"], "listed": int(listed or 0), "undo": _keep_undo(undo)}
