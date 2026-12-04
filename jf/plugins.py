"""SOURCE-PLUGINS-01 part 2: plugin files, with the safety rules of PLUGIN-SAFETY-01. A plugin is one Python file in a plugins folder (the profile's
own "plugins" folder; the caller passes it) with NAME, MARKETS (country codes) and search(query, location, country, posted_within_days, max_items)
returning a list of adverts in the connector standard's output format (docs/CONNECTOR-STANDARD.md).

Kind: helpers and a child-process runner (no network of its own; a plugin may use the network). Terms: each plugin's own site. Rate: none here.
Cache: none. Fixtures: tests/test_plugins.py (tiny invented plugin files in a temporary folder).

  discover(folder)                       -> [{file, path, name, markets, usable, why, sha256}], read by PARSING each *.py file with ast; nothing is imported
                                            or run to list it, and a broken file is listed as unusable with a plain reason (never raises)
  warning_text()                         -> the plain warning shown before a plugin is switched on
  switch_state(cfg, name, path)          -> "on", "off" or "changed" (switched on, but the file is no longer the one that was switched on)
  is_enabled(cfg, name, path)            -> True only for "on"
  set_enabled(cfg, name, on, path)       -> writes cfg["plugins"][name] = {"enabled": true, "sha256", "file"} (or {"enabled": false}); returns the record
  child_input(search)                    -> the only thing a plugin is given: {query, location, country, posted_within_days, max_items}
  run(path, search, timeout=...)         -> {state: ran|failed|stopped, text, reason, items, hosts, cut, pid}; never raises
  check_items(items, name)               -> {adverts (the saved advert dict, read by jf/generic_actor.read), refused, reasons {kind: count}}
  run_one(cfg, path, search, timeout=..) -> one outcome: ran, nothing, failed, stopped or refused, in the words job_finder.collect uses

How a plugin runs (run): a separate Python process (the same interpreter, isolated mode: no PYTHON* variables, no user site folder, no Job
Finder folder on the module path) starts jf/plugin_runner.py, which loads the plugin from its file and calls search. The child gets the five
search values on standard input and nothing else: its environment is a short allow-list (PATH, SYSTEMROOT and a temporary folder), with no
variable whose name holds KEY, TOKEN, SECRET or PASSWORD and none that names the profile folder; its working folder is an empty temporary
folder. It answers in JSON lines on standard output: each host the moment it is reached, then the result, so the hosts are known even for a
run that crashes or is stopped. A run longer than the timeout is stopped with the child's whole process tree; a crash, an
unreadable answer or a result that is not a list is "failed" with a short reason (the last line the child wrote to standard error); a result
over MAX_ITEMS adverts or MAX_BYTES is cut and the cut is reported.

What this is NOT: a sandbox. The child is ordinary Python with the person's own rights: it can read the person's files and reach the
network like any program they run. Leaving the profile out of its environment and input means the plugin is not HANDED the profile, not that
it cannot look for it. The hosts it reaches are LOGGED by wrapping socket.getaddrinfo and socket.socket.connect in the child (`hosts`), not
blocked, and a plugin can get round the log. That is why every plugin is off until the person switches it on after the warning, and why the
switch is tied to the file's sha256: a file that changes is off again until the person confirms it.

Not wired into the normal search yet (no screen, no settings page: a later part). The hook belongs in job_finder.py _main, at
`raw, statuses = collect(SOURCES, cfg, ctx, stats)`: for each plugin from discover(<profile>/plugins) whose switch_state is "on", one more
(name, key, function) row whose function calls run_one per search, turns each advert into a vacancy and returns a Result (or raises
NotConfigured for "refused"). The advert -> vacancy step needs its own small reader: jf/linkedin_search.item_to_vacancy would name the
source "... search (Apify)". The hosts belong in the outbound log (jf/ai/providers.log_send), written from that higher layer."""
import ast
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import warnings
from pathlib import Path

from jf import generic_actor

SECTION = "plugins"                      # config: plugins.<NAME> = {"enabled": true, "sha256": "...", "file": "x.py"} (as official_feeds.<key>.enabled)
PLUGIN_SOURCE = "plugin"                 # the saved advert's _source (generic Actors say "apify", so a plugin's advert is never read as a paid one)
RUNNER = Path(__file__).resolve().with_name("plugin_runner.py")
STATES = ("ran", "nothing", "failed", "stopped", "refused")
REQUIRED = ("title", "hiringOrganization", "jobLocation", "url", "description", "datePosted", "identifier", "source")
OPTIONAL = {"applyUrl": str, "addressCountry": str, "inLanguage": str, "employmentType": str, "jobLocationType": str, "baseSalary": dict,
            "validThrough": str, "occupationalCategory": str, "isAgency": bool}
SEARCH_PARAMS = ("query", "location", "country", "posted_within_days", "max_items")
MAX_ITEMS = 500                          # adverts kept from one run
MAX_BYTES = 5 * 1024 * 1024              # the answer kept from one run
DEFAULT_MAX_ITEMS = 50
DEFAULT_TIMEOUT = 120                    # seconds
REASON_CHARS = 200
FILE_BYTES = 1024 * 1024                 # a plugin file larger than this is not listed as usable
HOSTS_KEPT = 100
ENV_KEEP = ("PATH", "SYSTEMROOT")
SECRET_WORDS = ("KEY", "TOKEN", "SECRET", "PASSWORD")
PROFILE_VAR = "JOBFINDER_PROFILE"        # jf/core/paths.py ENV_VAR: its value (the profile folder) never reaches the child
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

_CODE = re.compile(r"^[A-Za-z]{2}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")
_NOT_LITERAL = object()
_TOO_LARGE = object()


# ------------------------------------------------------------------------------------------------ discovery (nothing is run)

def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _file_hash(path):
    try:
        return _sha(Path(path).read_bytes())
    except OSError:
        return None


def _literal(node):
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return _NOT_LITERAL


def _top_level(tree):
    """{NAME, MARKETS: literal value or _NOT_LITERAL} and the last top-level binding of `search` (a FunctionDef, or a string saying what it is)."""
    values, search = {}, None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id in ("NAME", "MARKETS"):
                    values[t.id] = _literal(node.value)
                elif isinstance(t, ast.Name) and t.id == "search":
                    search = "value"
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            if node.target.id in ("NAME", "MARKETS"):
                values[node.target.id] = _literal(node.value)
            elif node.target.id == "search":
                search = "value"
        elif isinstance(node, ast.FunctionDef) and node.name == "search":
            search = node
        elif isinstance(node, ast.AsyncFunctionDef) and node.name == "search":
            search = "async"
        elif isinstance(node, ast.ClassDef) and node.name == "search":
            search = "value"
        elif isinstance(node, (ast.Import, ast.ImportFrom)) and any((a.asname or a.name) == "search" for a in node.names):
            search = "import"
    return values, search


def _takes_the_search(fn):
    a = fn.args
    positional = len(a.posonlyargs) + len(a.args)
    required = positional - len(a.defaults)
    return (positional >= len(SEARCH_PARAMS) or a.vararg is not None) and required <= len(SEARCH_PARAMS) and None not in a.kw_defaults


def _problem(values, search):
    name, markets = values.get("NAME"), values.get("MARKETS")
    if "NAME" not in values:
        return "the file has no NAME line (NAME = \"...\")"
    if name is _NOT_LITERAL or not isinstance(name, str):
        return "NAME must be written as plain text in quotes, not worked out by code"
    if not name.strip() or len(name.strip()) > 80:
        return "NAME must be a short name (1 to 80 characters)"
    if "MARKETS" not in values:
        return "the file has no MARKETS line (MARKETS = [\"gb\", ...])"
    if markets is _NOT_LITERAL or not isinstance(markets, (list, tuple)):
        return "MARKETS must be written as a plain list of country codes, not worked out by code"
    if not markets or not all(isinstance(m, str) and _CODE.match(m) for m in markets):
        return "MARKETS must list two-letter country codes, for example [\"gb\", \"ie\"]"
    if search is None:
        return "the file has no search function (def search(query, location, country, posted_within_days, max_items))"
    if not isinstance(search, ast.FunctionDef):
        return "search must be a plain function (def search(...)), not " + {"async": "an async function", "import": "an imported name"}.get(search, "a value")
    if not _takes_the_search(search):
        return "search must take query, location, country, posted_within_days and max_items"
    return ""


def _describe(path, data):
    p = Path(path)
    e = {"file": p.name, "path": str(p), "name": "", "markets": [], "usable": False, "why": "", "sha256": ""}
    if data is _TOO_LARGE:
        return dict(e, why="the file is larger than 1 MB, too large for a plugin")
    if data is None:
        return dict(e, why="the file could not be read")
    e["sha256"] = _sha(data)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dict(e, why="the file is not UTF-8 text")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(text, filename=p.name)
    except SyntaxError as x:
        return dict(e, why=f"the file is not valid Python (line {x.lineno or '?'})")
    except (ValueError, MemoryError, RecursionError):
        return dict(e, why="the file is not valid Python")
    values, search = _top_level(tree)
    name = values.get("NAME")
    if isinstance(name, str):
        e["name"] = name.strip()
    why = _problem(values, search)
    if why:
        return dict(e, why=why)
    return dict(e, markets=[m.lower() for m in values["MARKETS"]], usable=True)


def _read(path):
    try:
        p = Path(path)
        if p.stat().st_size > FILE_BYTES:
            return _TOO_LARGE
        data = p.read_bytes()
        return _TOO_LARGE if len(data) > FILE_BYTES else data
    except OSError:
        return None


def describe(path):
    """One plugin file, read and parsed, never run."""
    return _describe(path, _read(path))


def discover(folder):
    """Every *.py file in the folder, in name order. Two files with the same NAME: the second is unusable (the switch is kept per NAME)."""
    try:
        files = sorted(p for p in Path(folder).glob("*.py") if p.is_file())
    except OSError:
        return []
    out, first = [], {}
    for p in files:
        e = describe(p)
        if e["usable"] and e["name"].casefold() in first:
            e = dict(e, usable=False, why=f"another plugin file ({first[e['name'].casefold()]}) already uses the NAME \"{e['name']}\"")
        elif e["usable"]:
            first[e["name"].casefold()] = p.name
        out.append(e)
    return out


# ------------------------------------------------------------------------------------------------ the switch (off by default)

def warning_text():
    return ("A plugin is a program file written by someone else. Switching it on lets it run on this PC with your rights: it can do what you "
            "can do, such as read your files or use the internet. Job Finder gives it only the search words and the place (with the country, "
            "how recent and how many adverts), never your profile, CVs, marks or keys, and writes down which sites it reaches, but it cannot "
            "stop a plugin from doing more. Switch on only a plugin from someone you trust. If the file changes, the plugin is off again until "
            "you switch it on again.")


def _record(cfg, name):
    try:
        rec = cfg[SECTION][name]
    except (KeyError, TypeError, IndexError):
        return None
    return rec if isinstance(rec, dict) else None


def _state(cfg, name, sha):
    rec = _record(cfg, name)
    if not rec or rec.get("enabled") is not True or not isinstance(rec.get("sha256"), str) or not rec["sha256"] or not sha:
        return "off"
    return "on" if rec["sha256"] == sha else "changed"


def switch_state(cfg, name, path):
    """Only an explicit true with the sha256 of the file as it is now counts as on; a missing, odd or unreadable setting is off."""
    return _state(cfg, name, _file_hash(path))


def is_enabled(cfg, name, path):
    return switch_state(cfg, name, path) == "on"


def set_enabled(cfg, name, on, path):
    """Switch a plugin on (recording the file's sha256) or off, in cfg["plugins"]; nothing else in cfg changes. Switching on a file that
    cannot be used, or whose NAME is not `name`, raises ValueError."""
    section = cfg.get(SECTION) if isinstance(cfg.get(SECTION), dict) else {}
    if on:
        data = _read(path)
        e = _describe(path, data)
        if not e["usable"]:
            raise ValueError("this plugin file cannot be used: " + (e["why"] or "unknown reason"))
        if e["name"] != name:
            raise ValueError("this plugin file does not declare that NAME")
        rec = {"enabled": True, "sha256": e["sha256"], "file": Path(path).name}
    else:
        rec = {"enabled": False}
    cfg[SECTION] = dict(section, **{name: rec})
    return rec


# ------------------------------------------------------------------------------------------------ running one plugin in a child process

def child_input(search):
    """The five values a plugin is given (docs/CONNECTOR-STANDARD.md input, in the search function's names). Nothing else of the search."""
    s = search if isinstance(search, dict) else {}

    def text(k):
        v = s.get(k)
        return v.strip()[:500] if isinstance(v, str) else ""

    def whole(k):
        v = s.get(k)
        return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else None
    country = text("country").upper()
    return {"query": text("query"), "location": text("location"), "country": country if _CODE.match(country) else "",
            "posted_within_days": whole("posted_within_days"), "max_items": min(whole("max_items") or DEFAULT_MAX_ITEMS, MAX_ITEMS)}


def child_env(temp, hide=()):
    """A short allow-list of the parent's environment plus the temporary folder, with no secret-named variable and none naming the profile."""
    hidden = [os.path.normcase(str(h)) for h in list(hide) + [os.environ.get(PROFILE_VAR, "")] if str(h).strip()]
    env = {k: v for k, v in os.environ.items() if k.upper() in ENV_KEEP}
    env.update(TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp))
    return {k: v for k, v in env.items()
            if not any(w in k.upper() for w in SECRET_WORDS) and not any(h in os.path.normcase(v) for h in hidden)}


class _Pipe(threading.Thread):
    """Reads one pipe of the child to its end without ever holding more than `limit` bytes: the first ones (head) or the last ones."""

    def __init__(self, stream, limit, head=True):
        super().__init__(daemon=True)
        self.stream, self.limit, self.head = stream, limit, head
        self.data, self.over = bytearray(), False
        self.start()

    def run(self):
        try:
            while True:
                chunk = self.stream.read1(65536)
                if not chunk:
                    break
                if self.head:
                    room = self.limit - len(self.data)
                    self.data += chunk[:max(room, 0)]
                    self.over = self.over or len(chunk) > room
                else:
                    self.data += chunk
                    del self.data[:max(len(self.data) - self.limit, 0)]
        except (OSError, ValueError):
            pass

    def bytes(self, wait):
        self.join(wait)
        if not self.is_alive():                # still reading (a left-behind process holds the pipe): leave it to the daemon thread
            self.stream.close()
        return bytes(self.data)


def _kill_tree(proc):
    """Stop the child and every process it started. BORROWED the taskkill call from jf/cv/pdf.py kill_pid (by exact id, never by name);
    elsewhere the child leads its own process group, which is killed whole."""
    if os.name == "nt":
        taskkill = os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "taskkill.exe")
        try:
            subprocess.run([taskkill if os.path.exists(taskkill) else "taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, timeout=20, creationflags=NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
    try:
        proc.kill()
    except OSError:
        pass
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        pass


def _last_line(err):
    lines = [ln.strip() for ln in err.decode("utf-8", "replace").splitlines() if ln.strip()]
    return lines[-1][:REASON_CHARS] if lines else ""


def _lines(raw):
    """The child's JSON lines -> (hosts, the last line that is not a host: the answer, or None). An unreadable line is skipped."""
    hosts, answer = [], None
    for line in raw.split(b"\n"):
        try:
            obj = json.loads(line.decode("utf-8")) if line.strip() else None
        except (ValueError, UnicodeDecodeError):
            obj = None
        if isinstance(obj, dict) and set(obj) == {"host"}:
            if isinstance(obj["host"], str) and obj["host"] not in hosts and len(hosts) < HOSTS_KEPT:
                hosts.append(obj["host"][:255])
        elif line.strip():
            answer = obj if isinstance(obj, dict) else None
    return hosts, answer


def _seconds(n):
    return f"{n:g} second" + ("" if n == 1 else "s")


def _done(state, reason="", items=None, hosts=None, cut=None, pid=None, text=""):
    if state == "failed":
        reason = (reason or "the plugin failed")[:REASON_CHARS]
        text = "FAILED - " + reason
    return {"state": state, "text": text or state, "reason": reason, "items": items or [], "hosts": hosts or [], "cut": cut, "pid": pid}


def run(plugin_path, search, timeout=DEFAULT_TIMEOUT, code=None, hide=()):
    """Run one plugin's search in a child process (see the module text) and return what came back. Never raises.
    `code`: the plugin file's bytes as they were checked (run_one passes them, so the file cannot be swapped between the check and the run).
    `hide`: more folder paths whose appearance in a variable keeps that variable from the child (the profile folder is always hidden)."""
    try:
        base = Path(tempfile.mkdtemp(prefix="jf-plugin-"))
    except OSError as e:
        return _done("failed", f"no temporary folder for the plugin ({type(e).__name__})")
    try:
        return _run(Path(plugin_path), search, timeout, code, hide, base)
    except Exception as e:                    # noqa: BLE001  (a plugin run never raises to the search; it is reported)
        return _done("failed", f"the plugin could not be run ({type(e).__name__}: {str(e)[:120]})")
    finally:
        shutil.rmtree(base, ignore_errors=True)


def _run(plugin_path, search, timeout, code, hide, base):
    work, temp = base / "work", base / "temp"
    work.mkdir()
    temp.mkdir()
    target = plugin_path
    if code is not None:
        (base / "code").mkdir()
        target = base / "code" / (plugin_path.name or "plugin.py")
        target.write_bytes(code)
    if not target.is_file():
        return _done("failed", "the plugin file was not found")
    ask = child_input(search)
    cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(RUNNER), str(target), str(MAX_ITEMS), str(MAX_BYTES)]
    how = {"creationflags": NO_WINDOW | NEW_GROUP} if os.name == "nt" else {"start_new_session": True}
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(work),
                                env=child_env(temp, hide), **how)
    except (OSError, ValueError) as e:
        return _done("failed", f"the plugin could not be started ({type(e).__name__})")
    out, err = _Pipe(proc.stdout, MAX_BYTES + 1024 * 1024), _Pipe(proc.stderr, 64 * 1024, head=False)
    try:
        proc.stdin.write(json.dumps(ask).encode("utf-8"))
        proc.stdin.close()
    except OSError:
        pass                                  # the child ended before reading: its exit code and standard error say why
    try:
        rc = proc.wait(timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        hosts, _ = _lines(out.bytes(2))
        err.bytes(2)
        return _done("stopped", hosts=hosts, pid=proc.pid, text=f"stopped: took longer than {_seconds(timeout)}")
    raw, last = out.bytes(5), _last_line(err.bytes(5))       # a process the plugin left behind may hold the pipes open: wait a little, not for ever
    hosts, answer = _lines(raw)
    if rc != 0:
        return _done("failed", last or f"the plugin's process ended with code {rc}", hosts=hosts, pid=proc.pid)
    if out.over:
        return _done("failed", f"the plugin's answer was larger than {MAX_BYTES // (1024 * 1024)} MB", hosts=hosts, pid=proc.pid)
    if answer is None or "items" not in answer:
        return _done("failed", "the plugin gave no readable answer" + (f" ({last})" if last else ""), hosts=hosts, pid=proc.pid)
    items = answer["items"]
    if not isinstance(items, list):
        return _done("failed", "the plugin's search returned something that is not a list", hosts=hosts, pid=proc.pid)
    cut = answer.get("cut")
    cut = cut if isinstance(cut, dict) and all(isinstance(cut.get(k), int) for k in ("returned", "kept")) else None
    if len(items) > ask["max_items"]:         # the runner cuts already; a child that did not is cut here
        cut = {"returned": cut["returned"] if cut else len(items), "kept": ask["max_items"]}
        items = items[:ask["max_items"]]
    cut = {"returned": cut["returned"], "kept": len(items)} if cut else None
    return _done("ran", items=items, hosts=hosts, cut=cut, pid=proc.pid, text=f"{len(items):,} items returned")


# ------------------------------------------------------------------------------------------------ checking and converting the adverts

def _why_refused(item):
    if not isinstance(item, dict):
        return "not an object"
    for f in REQUIRED:
        v = item.get(f)
        if v is None:
            return "missing " + f
        if not isinstance(v, str):
            return "wrong type " + f
        if not v.strip() and f != "description":       # the standard: text that could not be read is returned with description empty
            return "missing " + f
    if not item["url"].strip().lower().startswith(("http://", "https://")):
        return "not a web address"
    if not _DATE.match(item["datePosted"].strip()):
        return "date not ISO 8601"
    return ""


def check_items(items, name=""):
    """Each item checked against the connector standard's required fields; the accepted ones read into the saved advert dict by
    jf/generic_actor.read (an entry with no field map: the standard's names are its defaults). An optional field the item does not
    have, or has with the wrong type, is left out, never guessed."""
    out = {"adverts": [], "refused": 0, "reasons": {}}
    if not isinstance(items, list):
        return out
    seen = set()
    for item in items:
        why = _why_refused(item)
        if not why and item["identifier"].strip() in seen:
            why = "same identifier twice"
        if why:
            out["refused"] += 1
            out["reasons"][why] = out["reasons"].get(why, 0) + 1
            continue
        seen.add(item["identifier"].strip())
        d = generic_actor.read({"label": name}, item)
        d["_source"], d["_site"] = PLUGIN_SOURCE, item["source"].strip()
        for k, kind in OPTIONAL.items():
            v = item.get(k)
            if isinstance(v, kind) and (kind is not str or v.strip()):
                d[k] = v.strip() if isinstance(v, str) else v
        if "applyUrl" in d and not d["applyUrl"].lower().startswith(("http://", "https://")):
            del d["applyUrl"]
        if isinstance(d.get("employmentType"), str):
            d["contractType"] = d["employmentType"]   # the saved name jf/linkedin_search.item_to_vacancy reads
        out["adverts"].append(d)
    return out


def _reasons_text(reasons):
    return ", ".join(f"{k} {n}" for k, n in sorted(reasons.items(), key=lambda x: (-x[1], x[0])))


def _plural(n, one, many):
    return f"{n:,} {one if n == 1 else many}"


def run_one(cfg, plugin_path, search, timeout=DEFAULT_TIMEOUT):
    """One run of one plugin, reported as exactly one of STATES, with the status class and words job_finder.collect uses for every source:
    ran ("ok", "N vacancies retrieved"), nothing ("ok", "nothing found"), failed ("bad", "FAILED - reason"), stopped ("bad",
    "stopped: took longer than N seconds"), refused ("warn", "not used - reason"). Never raises; nothing runs unless the plugin is switched on
    and its file is the one that was switched on."""
    data = _read(plugin_path)
    info = _describe(plugin_path, data)

    def outcome(state, cls, text, **more):
        return dict({"state": state, "cls": cls, "text": text, "name": info["name"], "adverts": [], "refused": 0, "reasons": {},
                     "hosts": [], "cut": None}, **more)
    if not info["usable"]:
        return outcome("refused", "warn", "not used - " + info["why"])
    switch = _state(cfg, info["name"], info["sha256"])
    if switch == "changed":
        return outcome("refused", "warn", "not used - the plugin file has changed since it was switched on; switch it on again to use it")
    if switch != "on":
        return outcome("refused", "warn", "not used - the plugin is not switched on")
    r = run(plugin_path, search, timeout=timeout, code=data)
    if r["state"] == "stopped":
        return outcome("stopped", "bad", r["text"], hosts=r["hosts"])
    if r["state"] != "ran":
        return outcome("failed", "bad", r["text"], hosts=r["hosts"])
    checked = check_items(r["items"], info["name"])
    more = dict(hosts=r["hosts"], cut=r["cut"], refused=checked["refused"], reasons=checked["reasons"])
    if not r["items"]:
        return outcome("nothing", "ok", "nothing found", **more)
    if not checked["adverts"]:
        return outcome("failed", "bad", f"FAILED - none of the {_plural(len(r['items']), 'advert', 'adverts')} had what the connector standard "
                                        f"requires ({_reasons_text(checked['reasons'])})", **more)
    notes = []
    if checked["refused"]:
        notes.append(f"{_plural(checked['refused'], 'advert', 'adverts')} refused: {_reasons_text(checked['reasons'])}")
    if r["cut"]:
        notes.append(f"the answer was cut from {r['cut']['returned']:,} to {r['cut']['kept']:,} adverts")
    text = _plural(len(checked["adverts"]), "vacancy retrieved", "vacancies retrieved") + (f" ({'; '.join(notes)})" if notes else "")
    return outcome("ran", "ok", text, adverts=checked["adverts"], **more)
