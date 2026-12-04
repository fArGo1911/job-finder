"""The setup wizard's endpoints (P2 SETUP, 18 Nov 2026). Everything under /api/setup/ lands in handle().

Design rules (the owner's wizard bar, SECURITY-PRIVACY-REVIEW.md):
- every answer is {ok: true, ...} or {ok: false, code, message, button}: ONE plain message and ONE recovery button, taken from
  packs/wizard_copy.json (the only place wording lives); never a traceback;
- nothing costs money and no CV text leaves this PC: the free search uses free sources, key tests are free calls that start nothing,
  a key is stored in Windows Credential Manager only AFTER its free test passed, and no secret is ever echoed or put in a file;
- nothing is installed or downloaded without a click on the matching endpoint (installer.install);
- every outside effect goes through `Services`, so tests inject fakes (no network, no vault, no winget, no ollama, no search).
The page that uses this is jf/setup_page.html, served by control.py (first start with no config.json, or /setup)."""
import base64
import threading
import json
import re
from pathlib import Path

from jf import advert_store, intent, live_words, rolephrase, titles
from jf.core import errlog, failures
from jf.setup import installer
from jf.core import paths
from jf.setup import setup_checks
from jf.setup import wizard

SECRET_FIELDS = ("key", "token", "password", "secret")
STEPS = tuple(wizard.step_ids())              # jf/setup/wizard.py (the copy file's order) is the single source for the steps and their count
REQUIRED = tuple(wizard.required_ids())
CV_EXTS = (".docx", ".pdf", ".txt")
MIN_CV_CHARS = 300


class Plain(Exception):
    """A failure with its own plain message and ONE recovery button."""
    def __init__(self, step, code, **fill):
        f = wizard.failure(step, code, **fill)
        super().__init__(f["message"])
        self.step, self.code, self.message, self.button = step, code, f["message"], f["button"]


def _m(key):
    """A canned failure from packs/wizard_copy.json 'messages': {ok False, code, message, button}."""
    return dict(_copy_in_profile_language(dict(wizard.load_copy()["messages"][key])), ok=False)


def _note(key):
    return wizard.load_copy()["notes"][key]


def _store(svc, secret, user, name, canned, what="key", out=None):
    """Store a secret and say what happened to the one that was there: None when it is stored ('saved' or 'replaced'), else the failure
    answer. 'failed' keeps the canned wording of its step; 'kept' (the old one is still there) and 'lost' (the old one is gone) say so,
    so nobody believes a key they just typed replaced an old one when it did not (P0.14)."""
    from jf.profile import vault as _vault
    got = svc.vault.save_outcome(secret, user, name)
    if got in ("saved", "replaced"):
        if out is not None:
            out["stored"] = got            # the success reply says 'replaced' when an older one was there, so the screen can say so (P0.14)
        return None
    if got not in ("kept", "lost"):
        return _m(canned)
    text = _vault.not_stored_text(got).replace("The key", f"The {what}").replace("earlier key", f"earlier {what}").replace("a key", f"a {what}")
    return dict(_m(canned), message=text, code="vault_" + got)


def fail(step, code, **fill):
    f = _copy_in_profile_language(dict(wizard.failure(step, code)))      # the words are put into the profile's language first, the numbers after (a filled sentence matches no row)
    return {"ok": False, "code": code, "message": wizard._fill(f["message"], fill), "button": wizard._fill(f["button"], fill)}


# ------------------------------------------------------------------------------------------------ services
def real_http(method, url, headers, body):
    """-> (status, text). Raises OSError (requests' own errors are OSErrors) when nothing answers."""
    import requests
    from . import polite
    r = requests.request(method, url, headers=dict({"User-Agent": polite.USER_AGENT}, **(headers or {})), json=body, timeout=20)
    return r.status_code, r.text


class Services:
    """The real world. Tests pass an object with the same attributes."""
    def __init__(self, runner=None):
        self.runner = runner
        self.http = real_http
        self.env = installer.Env()
        self._vault = None
        from . import test_seam            # off unless the process environment asks for it (never the page): docs in jf/test_seam.py
        self.test_seam = test_seam.apply(self)

    @property
    def vault(self):
        if self._vault is None:
            from jf.profile import secrets_store
            self._vault = secrets_store
        return self._vault

    def control(self):
        from jf.web import server as control
        return control

    def free_disk(self):
        return setup_checks.free_disk_gb(str(paths.profile_dir()) if paths.profile_dir().exists() else ".")

    def hardware(self):
        return setup_checks.ram_gb(), setup_checks.vram_gb()


# ------------------------------------------------------------------------------------------------ profile files
def _state_file():
    return paths.P("state", "setup.json")


def load_state():
    try:
        with open(_state_file(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(d):
    try:
        f = _state_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        from jf.core import safefile
        safefile.write_atomic(f, json.dumps(d, indent=1, ensure_ascii=False))          # D10-09: never half written
        return True
    except OSError as e:
        errlog.warn("could not save state\\setup.json", e, "The wizard forgets where it was if you reload the page.")
        return False


def needs_setup():
    """True on a first start (no config.json) and while a wizard run is under way (its first step creates config.json); false once it is
    finished. A folder that already has a config.json and never ran the wizard (the owner's) never shows it, except by asking for /setup."""
    st = load_state()
    if st.get("done") or st.get("had_config") or st.get("paused"):
        return False                    # finished, or an existing profile: only /setup asks for the wizard
    if (st.get("wizard") or {}).get("at") not in (None, "finished"):
        return True                     # a run the wizard itself started (Back to Welcome included)
    return not paths.P("config.json").is_file() and not paths.P("report.html").is_file()


def setup_paused():
    st = load_state()
    return bool(st.get("paused") and not st.get("done"))


def profile_id():
    """G11: a short id of THIS profile folder (a hash of its path), so what the browser remembers for the wizard (the roles typed so far) is not shown to the next person who starts on the same address."""
    import hashlib
    return hashlib.sha256(str(paths.profile_dir().resolve()).encode("utf-8")).hexdigest()[:12]


def page_html(token):
    import os
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "setup_page.html"), encoding="utf-8") as f:
        html = f.read().replace("%TOKEN%", token).replace("%PROFILE%", profile_id())
    icon = Path(__file__).with_name("web") / "static" / "img" / "jobfinder.ico"
    html = html.replace("%BRAND_ICON%", base64.b64encode(icon.read_bytes()).decode("ascii"))
    from jf import i18n
    from .core import load_json
    lang = i18n.language(load_json(paths.P("config.json"), {}))      # R85-6: the page and its tab say the language of the words
    html = html.replace('<html lang="en-GB">', '<html lang="%s">' % lang, 1).replace("<title>Set up Job Finder</title>", "<title>%s</title>" % i18n.t("vocab.set_up_job_finder", lang), 1)
    # S14-25: the words shown exactly when the server cannot be asked are already in the page, in the language of the profile
    return html.replace('"Job Finder could not be reached. Is it still running?"', json.dumps(i18n.t("live.setup_unreachable", lang), ensure_ascii=False).replace("</", "<\\/"), 1).replace(
        'button: "Try again"}', 'button: %s}' % json.dumps(i18n.t("srv.try_again", lang), ensure_ascii=False).replace("</", "<\\/"), 1)


def new_config():
    """What a new profile starts with. Paid and LinkedIn features are OFF; mail and cloud AI are OFF."""
    return {"schema": 2, "target_roles": [], "locations": {}, "areas": [], "matching": {},
            # job_finder.py reads cfg["scores"] directly; the numbers are matching.py's own defaults
            "scores": {"excellent": 85, "good": 70, "potential": 55, "borderline_floor": 40},
            "looking": {"direction": "", "roles": [], "deal_breakers": [], "level": ""},
            "features": {"linkedin": False}, "linkedin_search": {"paid_runs": False}, "company_sites": {"enabled": False},
            "mail": {"provider": "none"}, "ai": {"mode": "none"}, "ollama": {"url": "http://localhost:11434", "enabled": False}}


def seed_employers():
    """A new profile starts with EMPTY employer lists (I15-08, V-9): the invented example boards stay in packs/employers_example.json as documentation
    only and are never copied into a stranger's profile. Created with 'x': an employers.json that exists, whatever it holds, is never touched.
    Best effort: a failure leaves no list."""
    target = paths.P("employers.json")
    try:
        data = {"excluded": [], "preferred": [], "career_sites": {}}
        with open(target, "x", encoding="utf-8", newline=chr(10)) as f:
            f.write(json.dumps(data, indent=1, ensure_ascii=False) + chr(10))
    except (OSError, ValueError, AttributeError):
        pass


def _cfg(svc):
    c = svc.control()
    paths.profile_dir().mkdir(parents=True, exist_ok=True)
    if not paths.P("config.json").is_file():
        c._save_cfg(new_config())
        seed_employers()
    cfg = c._cfg()
    if _language_only(cfg):          # R138-2: the first screen saved only the language; the defaults are filled in now that a step needs them
        c._save_cfg(dict(new_config(), profile=cfg["profile"]))
        seed_employers()
        cfg = c._cfg()
    return cfg


def _language_only(cfg):
    """R138-2: True for the file the language button leaves on a new profile: the language and nothing else (no schema, no settings)."""
    return isinstance(cfg, dict) and set(cfg) == {"profile"} and isinstance(cfg["profile"], dict) and set(cfg["profile"]) == {"ui_language"}


def _save(svc, mutate):
    cfg = _cfg(svc)
    new = json.loads(json.dumps(cfg))
    mutate(new)
    if new != cfg:
        svc.control()._save_cfg(new)
    return new


# ------------------------------------------------------------------------------------------------ steps
def _looking_words(c, lang):
    """The words this step added in P1.2, said in the profile's language from the catalogue (rows setup.looking.*; English = the pack's own text). Other words of the step stay as the pack has them."""
    from . import i18n
    st = next((x for x in c.get("steps", []) if x.get("id") == "looking_for"), None)
    if st is None or lang == i18n.REFERENCE:
        return c
    st["level_q"] = i18n.t("setup.looking.level_q", lang)
    st["use_roles"] = i18n.t("setup.looking.use_roles", lang)
    st["titles_shown"] = i18n.t("setup.looking.titles_shown", lang)          # FABLE-CV F3, F15
    st["show_all"] = i18n.t("setup.looking.show_all", lang)
    st["names_for"] = i18n.t("setup.looking.names_for", lang)
    st["earlier"] = i18n.t("setup.looking.earlier", lang)
    st["need_direction"] = i18n.t("setup.looking.need_direction", lang)
    st["need_role"] = i18n.t("setup.looking.need_role", lang)
    st["sug"] = {"title": i18n.t("setup.looking.sug.title", lang), "why": i18n.t("setup.looking.sug.why", lang), "because": i18n.t("setup.looking.sug.because", lang), "more": i18n.t("setup.looking.sug.more", lang),
                 "add": i18n.t("setup.looking.sug.add", lang), "added": i18n.t("setup.looking.sug.added", lang), "none": i18n.t("setup.looking.sug.none", lang), "none_cv": i18n.t("setup.looking.sug.none_cv", lang),
                 "none_language": i18n.t("setup.looking.sug.none_language", lang)}
    st["effects"] = {"stay": i18n.t("setup.looking.effect.stay", lang), "sideways": i18n.t("setup.looking.effect.sideways", lang),
                     "change": i18n.t("setup.looking.effect.change", lang), "starting": i18n.t("setup.looking.effect.starting", lang)}
    return c


def _letter_words(c, lang):
    """P6.4g: the words of 'Letters are written in' (send.letter.lang) in the profile's language from the catalogue (rows setup.letter.lang.*; English = the pack's own text)."""
    from . import i18n
    lt = ((c.get("send") or {}).get("letter")) if isinstance(c, dict) else None
    if not isinstance(lt, dict) or lang == i18n.REFERENCE:
        return c
    lt["lang"] = {"label": i18n.t("setup.letter.lang.label", lang), "own": i18n.t("setup.letter.lang.own", lang), "advert": i18n.t("setup.letter.lang.advert", lang),
                  "one": i18n.t("setup.letter.lang.one", lang), "set": i18n.t("setup.letter.lang.set", lang), "note": i18n.t("setup.letter.lang.note", lang),
                  "names": {"en": i18n.t("setup.letter.lang.name.en", lang), "sv": i18n.t("setup.letter.lang.name.sv", lang), "de": i18n.t("setup.letter.lang.name.de", lang),
                            "es": i18n.t("setup.letter.lang.name.es", lang), "nl": i18n.t("setup.letter.lang.name.nl", lang), "fr": i18n.t("setup.letter.lang.name.fr", lang)}}
    return c


def _looking_starter(starter, lang):
    """The direction cards and level steps in the profile's language (display words only: the ids the page sends back stay as they are). Each row is read through a literal i18n.t() call."""
    from . import i18n
    if lang == i18n.REFERENCE:
        return starter
    say = {"stay": (lambda: i18n.t("setup.looking.dir.stay.label", lang), lambda: i18n.t("setup.looking.dir.stay.hint", lang)),
           "sideways": (lambda: i18n.t("setup.looking.dir.sideways.label", lang), lambda: i18n.t("setup.looking.dir.sideways.hint", lang)),
           "change": (lambda: i18n.t("setup.looking.dir.change.label", lang), lambda: i18n.t("setup.looking.dir.change.hint", lang)),
           "starting": (lambda: i18n.t("setup.looking.dir.starting.label", lang), lambda: i18n.t("setup.looking.dir.starting.hint", lang))}
    lv = {"junior": lambda: i18n.t("setup.looking.level.junior", lang), "mid": lambda: i18n.t("setup.looking.level.mid", lang),
          "senior": lambda: i18n.t("setup.looking.level.senior", lang), "leader": lambda: i18n.t("setup.looking.level.leader", lang),
          "head": lambda: i18n.t("setup.looking.level.head", lang), "upper": lambda: i18n.t("setup.looking.level.upper", lang),
          "top": lambda: i18n.t("setup.looking.level.top", lang)}
    return {"directions": [dict(d, label=say[d["id"]][0](), hint=say[d["id"]][1]()) if d["id"] in say else d for d in starter["directions"]],
            "levels": [dict(l, label=lv[l["id"]]()) if l["id"] in lv else l for l in starter["levels"]]}


def _copy(b, svc):
    from .mail import oauth_device
    c = json.loads(json.dumps(wizard.load_copy()))
    try:
        from . import i18n
        from .core import load_json
        lang = i18n.language(load_json(paths.P("config.json"), {}))
        c = _letter_words(_looking_words(c, lang), lang)
        starter = _looking_starter(_starter(), lang)
    except Exception as e:       # noqa: BLE001 - the words stay English rather than lose the page
        errlog.warn("setup_api._copy", e, "The program carried on with a default.")
        starter = _starter()
    try:
        from . import better_card
        mail_done = bool(better_card.context().get("mail_done"))     # R54-2: the Make it better list says on, not off, once a mailbox is saved
    except Exception as e:                                                  # noqa: BLE001  (a card that cannot read the config shows the old wording, never an error)
        errlog.warn("setup_api._copy", e, "The program carried on with a default.")
        mail_done = False
    total = len(setup_steps.path_ids("free"))                           # the one list: every step on either path, optional ones included
    questions = len(wizard.required_ids(c)) - 1
    c = _copy_in_profile_language(c)
    c["welcome"]["time"] = c["welcome"]["time"].format(questions=questions, n=START_PATHS["free"].index("first_search") + 1, total=total)       # said in the profile's language first, then the counts (from the steps, not from typed wording) go in
    c["welcome"]["time_apify"] = c["welcome"]["time_apify"].format(questions=questions, n=START_PATHS["apify"].index("first_search") + 1, total=total)
    path = start_path()
    return {"ok": True, "copy": c, "order": list(STEPS), "required": list(START_PATHS[path]), "path": path, "paths": {k: list(v) for k, v in START_PATHS.items()},
            "state": load_state(), "mail_done": mail_done,
            "needs_setup": needs_setup(), "lang": _page_lang(), "languages": _language_choices(), "starter": _copy_in_profile_language(starter),
            "ms": {"steps": list(oauth_device.REGISTRATION_STEPS), "warning": oauth_device.REGISTRATION_WARNING}}


def _page_lang():
    """The page's language code (en-GB, sv-SE) for the html lang attribute."""
    try:
        from . import i18n
        from .core import load_json
        return i18n.language(load_json(paths.P("config.json"), {}))
    except Exception as e:       # noqa: BLE001
        errlog.warn("setup_api._page_lang", e, "The program carried on with a default.")
        return "en-GB"


def _language_choices():
    """G6: the languages the first screen offers: every complete catalogue, each named in its own language."""
    try:
        from . import i18n
        return i18n.choices()
    except Exception:       # deliberate: no choice is offered rather than a broken first screen
        return []


def _language(b, svc):
    """G6: the choice made on the first screen: saved as the profile's language (config profile.ui_language), the same setting as Settings > Look. A name with no complete catalogue is refused."""
    from . import i18n
    want = str((b or {}).get("language") or "").strip()
    if want not in [c["code"] for c in i18n.choices()]:
        return fail("cv", "no_language")
    if not paths.P("config.json").is_file() and not paths.P("report.html").is_file():
        # R138-2: a new profile: only the language is saved, and the wizard is marked as under way, so the reload of "/" shows the wizard (in the chosen language) and not a dashboard
        paths.profile_dir().mkdir(parents=True, exist_ok=True)
        svc.control()._save_cfg({"profile": {"ui_language": want}})
        st = load_state()
        if "wizard" not in st:
            st["had_config"] = False
            st["wizard"] = {"at": "welcome"}
            save_state(st)
        return {"ok": True, "language": want}
    _save(svc, lambda new: new.__setitem__("profile", dict(new.get("profile") or {}, ui_language=want)))
    return {"ok": True, "language": want}


def _copy_in_profile_language(c):
    """The wizard's words in the language of the profile (packs/wizard_copy.<lang>.json, jf/server_words.py); English, no profile or no row: as they are."""
    try:
        from . import i18n, server_words
        from .core import load_json
        lang = i18n.language(load_json(paths.P("config.json"), {}))
        return server_words.localise_copy(c, lang) if lang != i18n.REFERENCE else c
    except Exception as e:       # noqa: BLE001 - never lose the copy for its words
        errlog.warn("setup_api._copy_in_profile_language", e, "The program carried on with a default.")
        return c


def _starter():
    """The directions and levels of the looking-for step. They live in the copy file; there is no fixed list of roles or professions (D-24)."""
    lf = wizard.step_copy("looking_for")
    return {"directions": lf["directions"], "levels": lf["levels"]}


def _guess_name(text):
    """The CV's first short line made only of letters, as the name to confirm. '' when there is none (the person types it)."""
    for line in (text or "").splitlines()[:8]:
        line = re.split(r"\s+[-–—|]\s+|\s*[,|]\s*", line.strip(), maxsplit=1)[0].strip()      # 'Sam Example - Role' or 'Sam Example, Town' -> the name part
        words = line.split()
        if line.lower() in HEADINGS or line.lower() in TITLE_NOISE:
            continue
        if 2 <= len(words) <= 4 and len(line) <= 40 and all(re.fullmatch(r"[^\W\d_][\w'.\-]*", w) for w in words):
            return line
    return ""


HEADINGS = {"curriculum vitae", "resume", "résumé", "cv", "my cv", "personal details", "personal profile", "profile", "personal statement"}


def _plain_error(text):
    """An error sentence for the screen: a message that carries a file path (a raw OSError) becomes a generic one."""
    t = str(text or "")
    return "That did not work. Try another file." if ("\\" in t or "/" in t or ":" in t[:3]) else t


def _cv(b, svc):
    name = str(b.get("name") or "")
    ext = ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""
    if ext not in CV_EXTS:
        return _m("that_file_is_not")
    try:
        raw = base64.b64decode(str(b.get("data") or ""), validate=False)
    except ValueError:
        raw = b""
    if not raw:
        return _m("no_file_was_chosen")
    _cfg(svc)
    try:
        before = str(svc.control()._cfg().get("cv_file") or "")      # E9-03: what was main before this file came
    except Exception as e:
        errlog.warn("setup_api._cv", e, "The program carried on with a default.")
        before = ""
    out = svc.control().cvs_api("add", {"name": name, "data": b.get("data"), "replace": True})
    if out.get("damaged"):                  # R137-13: the wizard says it in the wizard's own words, not with the Settings sentence
        return fail("cv", "damaged")
    if out.get("error"):
        return {"ok": False, "code": "refused", "message": _plain_error(out["error"]), "button": "Choose another file"}
    row = out.get("result") or {}
    if row.get("file"):
        svc.control().cvs_api("main", {"file": row["file"]})          # cvs.add keeps the first CV as main: the one just chosen must be read

    def undo_add():
        """E9-03: a refused file is not kept: it leaves the list and the CV that was main before is main again."""
        try:
            if before and before != row.get("file"):
                svc.control().cvs_api("main", {"file": before})
            else:
                _save(svc, lambda c: c.update(cv_file=""))               # it was the only CV: nothing is main again
            if row.get("file"):
                svc.control().cvs_api("refuse", {"file": row["file"]})
        except Exception as e:
            errlog.warn("setup_api.undo_add", e, "The program carried on with a default.")
            pass
    from . import matching
    cfg = svc.control()._cfg()
    text, fname, note = matching.read_cv(cfg)
    if len(text) < MIN_CV_CHARS:
        undo_add()
        return fail("cv", "damaged" if not text and str(note).startswith("could not read") else "unreadable")      # R119-3: a file that could not be opened is not "a scanned picture"
    if "�" in text:                              # a letter that cannot be read must never reach the roles or the summary
        undo_add()
        return fail("cv", "letters", file=fname)
    words = len(text.split())
    guess = _guess_name(text)
    return {"ok": True, "file": fname, "words": words, "name_guess": guess}


def _cv_name(b, svc):
    name = re.sub(r"\s+", " ", str(b.get("name") or "")).strip()[:60]
    if not name:
        return _m("type_your_name_so")
    _save(svc, lambda c: c.update(profile_name=name, outreach=dict(c.get("outreach") or {}, full_name=name)))      # cvs.py reads outreach.full_name
    return {"ok": True, "name": name}


def _text(v, n=200):
    """One line of plain text: control characters (a pasted bell, a stray escape) become spaces, runs of space become one."""
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", str(v or ""))).strip()[:n]


def _cv_no_cv(b, svc):
    """The no-CV path (S2 E10 to E12, three questions): the name with what they studied, the jobs they have done, and one thing they are proud of.
    Everything is typed by the person, so each entry is saved as a CONFIRMED statement in their exact words (D-10), in evidence/bank.json. The
    name is the only required part; every other part can be left empty."""
    from . import bank as _bank
    name = _text(b.get("name"), 60)
    if not name:
        return _m("type_your_name_so")
    study = [s for s in (b.get("studied") or []) if isinstance(s, dict) and (_text(s.get("institution")) or _text(s.get("area")))]
    jobs = [j for j in (b.get("jobs") or []) if isinstance(j, dict) and (_text(j.get("position")) or _text(j.get("statement")))]
    proud = _text(b.get("proud"), 600)
    folder = paths.profile_dir() / "evidence"
    path = folder / "bank.json"
    bk = _bank.load(path)
    have = {" ".join(st["text"].lower().split()): st for st, _owner in _bank.statements(bk) if st.get("confirmed")}
    counts = {"education": 0, "jobs": 0, "proud": 0}
    intake = {}

    def say(text, **kw):
        key = " ".join(text.lower().split())
        if key not in have:
            sid = _bank.add(bk, text, "did", "typed", **kw)["id"]
            have[key] = _bank.confirm(bk, sid)
            return sid, True
        return have[key]["id"], False
    try:                                    # everything is built in memory first: a refusal leaves config.json and the bank exactly as they were
        bk.setdefault("basics", {})["name"] = name
        for s in study[:10]:
            item = {"institution": _text(s.get("institution"), 120), "area": _text(s.get("area"), 120), "studyType": _text(s.get("studyType"), 60),
                    "endDate": _text(s.get("endDate"), 10), "x-jf": {"id": _bank.new_id("edu"), "statements": [], "added_in_bank": True}}
            same = next((e for e in bk.get("education", []) if (e.get("institution"), e.get("area")) == (item["institution"], item["area"])), None)
            if same is None:
                bk.setdefault("education", []).append(item)
                counts["education"] += 1
            intake.setdefault("education", (same or item).setdefault("x-jf", {}).setdefault("id", item["x-jf"]["id"]))
        for j in jobs[:20]:
            kind = "volunteer" if j.get("kind") == "volunteer" else "work"
            item = {"name": _text(j.get("employer"), 120), "position": _text(j.get("position"), 120), "startDate": _text(j.get("startDate"), 10),
                    "endDate": _text(j.get("endDate"), 10), "x-jf": {"id": _bank.new_id("work"), "statements": [], "added_in_bank": True}}
            if kind == "volunteer":
                item["organization"] = item.pop("name")
            same = next((w for w in bk.get(kind, []) if (w.get("name") or w.get("organization"), w.get("position"), w.get("startDate")) ==
                         (item.get("name") or item.get("organization"), item["position"], item["startDate"])), None)
            if same is None:
                bk.setdefault(kind, []).append(item)
                counts["jobs"] += 1
            work_id = (same or item).setdefault("x-jf", {}).setdefault("id", item["x-jf"]["id"])
            said = _text(j.get("statement"), 600)
            statement_id, _ = say(said, work_id=work_id) if said else ("", False)
            if kind == "work":
                intake.setdefault("work", work_id)
                intake.setdefault("statement", statement_id)
        if proud:
            intake["proud"], added = say(proud)
            counts["proud"] = int(added)
        bk["x-jf"]["setup_intake"] = intake
    except ValueError:                      # a statement that cannot be kept, or a bank saved by a newer Job Finder (bank.ReadOnly is a ValueError)
        return _m("no_cv_not_saved")
    _save(svc, lambda c: c.update(profile_name=name, outreach=dict(c.get("outreach") or {}, full_name=name)))
    folder.mkdir(parents=True, exist_ok=True)
    _bank.save(path, bk)
    return {"ok": True, "name": name, "saved": counts}


def _cv_no_cv_saved(b, svc):
    """Reopen the confirmed intake using its evidence IDs without copying answers into settings."""
    from . import bank

    bk = bank.load(paths.P("evidence", "bank.json"))
    intake = bk["x-jf"].get("setup_intake")
    if not isinstance(intake, dict):
        return {"ok": True, "answers": {}}
    answers = {"name": (bk.get("basics") or {}).get("name", "")}
    for section, fields in (("education", ("institution", "area")), ("work", ("position",))):
        target = intake.get(section)
        item = next((r for r in bk.get(section, []) if (r.get("x-jf") or {}).get("id") == target), {}) if target else {}
        answers.update({field: item.get(field, "") for field in fields})
    for field in ("statement", "proud"):
        statement, _ = bank.find(bk, intake[field]) if intake.get(field) else (None, None)
        answers[field] = statement["text"] if statement and statement.get("confirmed") else ""
    return {"ok": True, "answers": answers, "active": not bool(_cfg(svc).get("cv_file"))}


def _sources_for(country):
    import os
    from jf.profile import countries
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "packs", "sources.json"), encoding="utf-8") as f:
        pack = json.load(f)
    cc = countries.code(country)
    out = []
    for s in pack["sources"]:
        if s.get("linkedin") or s.get("paid"):
            continue
        if "*" in s["countries"] or (cc and cc in s["countries"]):
            out.append(s)
    specific = [s for s in out if "*" not in s["countries"]]
    return out, specific


def _places_refused(message):
    return {"ok": False, "code": "refused", "message": message, "button": "Save my places"}


def _places(b, svc):
    city, country = str(b.get("city") or "").strip(), str(b.get("country") or "").strip()
    if not city or not country:
        return _m("type_the_town_and")
    _cfg(svc)
    out = svc.control().places_api("add", {"city": city, "country": country, "variants": b.get("variants") or "", "commute": b.get("commute") or ""})
    if out.get("error") and "already" in out["error"].lower():          # coming back to this step: the place is saved, go on
        out = {"ok": True, "places": svc.control().places_api("list", {}).get("places")}
        if str(b.get("commute") or "").strip():      # ON-01: a typed commute replaces the saved one; a blank one (or none) keeps it
            upd = svc.control().places_api("update", {"city": city, "commute": b.get("commute") or ""})
            if upd.get("error"):
                return _places_refused(upd["error"])
            out = {"ok": True, "places": upd.get("places")}
    elif out.get("error"):
        return _places_refused(out["error"])
    if b.get("remote") is not None:
        want = bool(b.get("remote"))

        def remote_mut(c):
            c["remote_in_country"] = want
            for a in c.get("areas") or []:       # the country-wide 'Remote X' area is what the search reads; an unticked box must keep it out (W18)
                if str(a.get("name", "")).startswith("Remote "):
                    a["in_scope"] = want
        _save(svc, remote_mut)
    return {"ok": True, "places": out.get("places")}      # any country in the world is saved as typed; which sources serve it is for Settings > Connections, never a setup sentence (owner, 1 Dec 2026: no lists or warnings in setup)


def place_line(country):
    """AZ-AUDIT 1.12 (ONBOARD-DESIGN-v2 screen 6): the one line under the places step, worked out from what is really searched for this country.
    None when a source of its own covers it (EURES, a national board); 'no_source' when only employers' own job pages are searched there (Malaysia,
    the United States); 'no_site' when no free source searches it at all. "No job feed ... add jobs yourself" was said to 10 of 10 strangers."""
    sources, specific = _sources_for(country)
    if specific:
        return None
    from jf import source_coverage
    return fail("places", "no_source" if source_coverage.searches_employer_pages(sources) else "no_site", country=country)


def _places_saved(b, svc):
    """ON-01: what Places saved earlier, so that coming back shows it instead of blank boxes (a blank Save used to overwrite commute and remote)."""
    from jf.profile.geo import remote_enabled
    cfg = _cfg(svc)
    first = next(iter(svc.control().places_api("list", {}).get("places") or []), None) or {}
    return {"ok": True, "city": first.get("city") or "", "country": first.get("country") or "", "commute": ", ".join(first.get("commute") or []),
            "remote": remote_enabled(cfg)}


MAX_ROLES = 400          # the same ceiling as Settings (looking_for.clean_answers): no door cuts the list silently (S4 section 3 item 3)


def _looking_for(b, svc):
    roles = [re.sub(r"\s+", " ", str(r)).strip()[:80] for r in (b.get("roles") or []) if str(r).strip()]
    roles = list(dict.fromkeys(roles))[:MAX_ROLES]
    direction = str(b.get("direction") or "")
    level = str(b.get("level") or "")                  # blank = not chosen: no level rule is applied to the scores (W54); never defaulted to Senior
    ids = [d["id"] for d in _starter()["directions"]]
    if direction not in ids:
        return _m("no_direction")
    if not roles:
        return fail("looking_for", "no_roles")
    avoid = None if "avoid" not in b else [re.sub(r"\s+", " ", str(w)).strip()[:60] for w in (b.get("avoid") or []) if str(w).strip()][:20]      # not sent = left as Settings has it
    stage = direction
    if direction == "starting":        # a first job: stored as chosen (S4.9, DM 1 rev 2); the roles are open roles, at the first level unless one was chosen
        level = level if level in [l["id"] for l in _starter()["levels"]] else "junior"

    if level and level not in [l["id"] for l in _starter()["levels"]]:
        level = ""                                     # an unknown value is "not chosen", never Senior (review 26)

    def mut(c):
        c["target_roles"] = [r for r in roles if "�" not in str(r)]                      # the title gate for a profile with no level words (matching.py)
        try:                                               # decision B: a title folded into a kept role stays a search word of it (Seat 41)
            from . import matching
            also = role_also(c["target_roles"], matching.read_cv(c)[0])
        except Exception as e:             # noqa: BLE001 - the extra search words never stop the roles being saved (Opus review LOW)
            errlog.warn("setup: the titles folded into the roles kept", e, "Only the roles on the list are searched.")
            also = {}
        if also:
            c["role_also"] = also
        else:
            c.pop("role_also", None)
        # matching.py and the Settings page read the direction and deal-breakers from "looking" ('roles' are the ones the person is open to)
        left = (c.get("looking") or {}).get("deal_breakers", []) if avoid is None else avoid
        if avoid is not None:
            before = [str(x).lower() for x in (c.get("looking") or {}).get("deal_breakers", [])]
            m = dict(c.get("matching") or {})
            kept = [x for x in m.get("excluded_titles", []) if str(x).lower() not in before]      # one a person took out of the box leaves the search too
            m["excluded_titles"] = list(dict.fromkeys(kept + avoid))        # what matching.py reads (the Settings save does the same)
            c["matching"] = m
        # the Settings page shows 'seniority' (words), so the level chosen here is written there too, or Settings would show an empty Level (W18)
        label = next((l["label"] for l in _starter()["levels"] if l["id"] == level), "")
        c["looking"] = dict(c.get("looking") or {}, direction=direction, roles=roles, deal_breakers=left, level=level, stage=stage, seniority=label)
        if b.get("move") in intent.MOVES:
            c["looking"]["move"] = b["move"]            # INTENT-01: the move the search is for; not sent = the stored move stays
            if direction != "starting":
                c["looking"]["direction"] = c["looking"]["stage"] = intent.DIRECTION[b["move"]]     # saved together, so the two agree
        elif "move" in b and b["move"] is None:
            c["looking"].pop("move", None)              # null clears the answer: the search is 'same' again and the direction decides
    _save(svc, mut)
    return {"ok": True, "roles": roles, "direction": direction, "stage": stage}


TITLE_NOISE = {"experience", "education", "skills", "profile", "summary", "certificates", "references", "languages", "contact", "interests",
               "work experience", "employment", "qualifications", "about me", "objective"}


FIRST_LINES = 3      # the title of a CV is read from its first three non-empty lines (the message in packs/wizard_copy.json says so)

_YEAR = re.compile(r"\b(19|20)\d\d\b|\bpresent\b|\bcurrent\b", re.I)
_SPLIT = re.compile(r"\s+(?:at|@|for)\s+|\s+[-–—|]\s+|\s*,\s*|\s*\|\s*")


_EDU = []


def _education_pack():
    """packs/education_words.json: (words that mark study, words that mark study only without a job-title noun, phrases) (N5). A missing file means no filter."""
    if not _EDU:
        try:
            d = json.loads((Path(__file__).resolve().parent.parent / "packs" / "education_words.json").read_text(encoding="utf-8-sig"))
            _EDU.append(({str(w).lower() for w in d.get("words", [])}, {str(w).lower() for w in d.get("institution_words", [])}, [str(w).lower() for w in d.get("phrases", [])]))
        except (OSError, ValueError, AttributeError):
            _EDU.append((set(), set(), []))
    return _EDU[0]


def _is_study(line):
    """A line about study, not a job: a degree word, a phrase like 'Master of', or a school or university with no job-title noun beside it
    (a school or college word, 'Master' or 'Graduate' followed by a job-title noun from the role pack is a job)."""
    strong, inst, phrases = _education_pack()
    text = str(line).lower()
    words = set(re.findall(r"[a-z][a-z-]*", text))
    if words & strong or any(p in text for p in phrases):
        return True
    if words & inst:
        from . import matching
        nouns = matching._role_words_pack()["role_nouns"]
        return not (words & (set(nouns["specific"]) | set(nouns["generic"])))
    return False


def _proper_case(t):
    """An ALL-CAPS phrase in proper case; a short all-caps word (VP, CEO) stays an acronym unless the whole phrase is in capitals (R41-6 follow-up)."""
    words = str(t).split()
    caps = [w for w in words if len(w) > 1 and w.isupper()]
    if not caps or (len(caps) < 2 and len(words) > 1 and len(caps[0]) <= 4):
        return str(t)
    return " ".join(w[:1] + w[1:].lower() if (w.isupper() and (len(w) > 3 or len(caps) == len(words))) else w for w in words)


def _top_rung(t):
    """Is this title at or above the top-but-one rung of the ladder (head, lead, director, chief ...)?"""
    tt = titles.read_title(t, [])
    ladder = titles.ladder()
    return any(ladder.get(w, 0) >= 4 for w in list(tt.level) + [tt.head])


def suggest_roles(text, limit=8, folded=None):
    """Role-like lines from the CV itself, never from a fixed list of occupations (D-24): whatever the CV says is what is offered, and the
    person decides. Two kinds of line count: (1) short Title Case lines (2 to 5 words) that are not the name line or a section heading;
    (2) the job-title part of a line that sits next to a date ('Example Title, Example Co  2019 - 2023'), in any letter case (W49)."""
    from . import esco_roles
    out, seen = [], set()

    def roles_in(t, titled=False):
        """The roles a found title holds, by the one set of rules every path uses (the dated titles of F15 too: re-review found them skipping these).
        `titled`: cv_facts.dated_titles already judged it a title (a rank-first 'VP SALES' has no job noun), so only the slash and study rules apply."""
        t = _proper_case(t)
        if "/" in t:                          # 'A / B': two roles when both halves are roles, else a skill fragment and not a role
            parts = [p.strip() for p in t.split("/")]
            if len(parts) > 1 and all(rolephrase.is_role_phrase(p) for p in parts):
                return [r for p in parts for r in roles_in(p)]
            return []
        if _is_study(t):                    # a degree or a school is not a role (N5)
            return []
        return [t[:80]] if (titled or rolephrase.is_role_phrase(t) or esco_roles.known(t)) else []   # S9: one check that it is a role (a job noun, no degree, no glued words)

    def add(t):
        for r in roles_in(t):
            if r.lower() not in seen:
                seen.add(r.lower())
                out.append(r)
    lines = (text or "").splitlines()
    for i, line in enumerate(lines):
        t = re.sub(r"\s*[\(\[].*?[\)\]]", "", line).strip(" -:	,.")
        words = t.split()
        if i == 0 or not (2 <= len(words) <= 5) or t.lower() in TITLE_NOISE or any(ch.isdigit() for ch in t):
            continue
        if all(w[:1].isupper() for w in words if w.lower() not in ("of", "and", "the", "for", "to", "in")) and re.fullmatch(r"[^\W\d_][\w&' \-]*", t):
            add(t)
    for i, line in enumerate(lines):
        near = " ".join(lines[max(0, i - 1):i + 2])
        if i == 0 or not _YEAR.search(near) or len(line) > 90:
            continue
        head = _SPLIT.split(re.sub(r"\s*[\(\[].*?[\)\]]", "", line).strip(), maxsplit=1)[0].strip(" -:	,.")
        hw = head.split()
        if 1 <= len(hw) <= 4 and not any(ch.isdigit() for ch in head) and head.lower() not in TITLE_NOISE and re.fullmatch(r"[^\W\d_][\w&' \-/]*", head)                 and not head.endswith((".", "!", "?")) and (len(hw) >= 2 or esco_roles.known(head)):
            add(head)
    from . import cv_facts
    dated = cv_facts.dated_titles(text)          # FABLE-CV F15: the titles next to dates, newest first (rank-first titles such as 'VP SALES' included)
    earlier = {d["title"].casefold() for d in dated if d["earlier"]}
    recent = [r for d in dated if not d["earlier"] and d["title"].casefold() not in TITLE_NOISE for r in roles_in(d["title"], titled=True)]
    if not dated:
        for r in _prose_roles(text, corroborated=seen):   # roles named inside sentences (W56, W36), only for a CV without dated job titles: with
            add(r)                               # them, a title inside a paragraph is earlier career or a self-description, never a present role
    out = [t for t in out if t.casefold() not in earlier]
    first = []
    for ln in lines:                          # a 'Target role: A / B' line is the person's own stated title (any language the pack names)
        for t in rolephrase.stated_roles(ln):
            if t.lower() not in seen and not _is_study(t):
                seen.add(t.lower())
                first.append(t[:80])
    for line in [ln for ln in lines if ln.strip()][:FIRST_LINES]:        # R39-1: a title stated on the first lines is always taken, in any language the packs carry
        t = rolephrase.title_part(line)
        if t and not _is_study(t) and t.lower() not in TITLE_NOISE and t.lower() not in seen and rolephrase.is_title_phrase(t):
            seen.add(t.lower())
            first.append(t[:80])
    stated = [t for t in first if _top_rung(t)]
    if stated:                                # a senior target (head of, director, chief): a bare 'Manager' title is mid-level and is not offered with it
        generic = titles.generic_nouns()
        ladder = titles.ladder()
        senior = lambda t: (titles.read_title(t, []).level or titles.read_title(t, []).head not in generic or ladder.get(titles.read_title(t, []).head, 0) >= 4)  # noqa: E731
        out = [t for t in out if senior(t)]
        recent = [t for t in recent if senior(t)]
    top = {re.sub(r"\s+", " ", ln).strip(" -:\t,.").casefold() for ln in [x for x in lines if x.strip()][:FIRST_LINES]}
    head = [t for t in out if t.casefold() in top]          # a title written as one of the CV's first lines is the person's own headline
    rest = [t for t in out if t not in head and t.casefold() not in {r.casefold() for r in recent}]
    out = _dedupe_roles(first + head + recent + rest, keep=len(first) + len(head) + len(recent))
    # the CV's own stated or headline title leads, then its dated titles newest first; one the other rules already found is not repeated
    return _fold_same_group(out, folded)[:limit]


def role_also(roles, text):
    """Seat 41 / decision B: {kept role: [titles folded into it]} for the roles the person kept, read from the CV: a folded title is not on the
    list, but stays a search word of the role it was folded into (saved as config 'role_also', read by searches.own_categories). A kept role that
    was taken off the list takes its words with it; a folded title the person kept on its own is not repeated."""
    folded = {}
    suggest_roles(text, limit=MAX_ROLES, folded=folded)
    have = {str(r).casefold() for r in roles}
    out = {}
    for r in roles:
        extra = [t for t in folded.get(r, []) if t.casefold() not in have]
        if extra:
            out[r] = extra
    return out


def _fold_same_group(roles, folded=None):
    """Seat 39 decision B / Seat 41: two roles in the same ESCO unit group with no level word on either are one job (a school-type title and a
    subject-type title of one occupation, both in its unit group): the later one is dropped from the list. A role with a level word (junior, assistant, head, the
    local forms in packs/role_levels.json) is another level and stays; an ambiguous title (tied groups) or one no group fits is never folded."""
    from . import occupations
    rank = _rank_words()
    seen, out = {}, []
    for r in roles:
        group = None
        if not (titles.read_title(r, []).level or (_role_key(r) & rank)):
            got = occupations.resolve(r, 1)
            if got and not got[0].get("ambiguous"):
                group = got[0]["isco"]
        if group and group in seen:
            if folded is not None:          # decision B: the later title is kept as a search word of the earlier one (role_also)
                folded.setdefault(seen[group], []).append(r)
            continue
        if group:
            seen[group] = r
        out.append(r)
    return out


def earlier_roles(text):
    """FABLE-CV F15: the titles of jobs that ended EARLIER_YEARS or more before the newest one, and titles named only inside sentences of a CV that
    has dated titles: shown apart as 'earlier career', never ticked."""
    from . import cv_facts
    dated = cv_facts.dated_titles(text)
    out = [_proper_case(d["title"]) for d in dated if d["earlier"]]
    if dated:
        main = {d["title"].casefold() for d in dated if not d["earlier"]}
        out += [r for r in _prose_roles(text) if r.casefold() not in main]
    return _dedupe_roles([t for t in out if t.casefold() not in TITLE_NOISE and not _is_study(t)])


def _role_key(role):
    """The words of a role title that tell it apart: case folded, no 'of / and / the / for', a plural s taken off (leads = lead); any script."""
    words = [w for w in re.findall(r"[^\W\d_]+", str(role).casefold()) if w not in ("of", "and", "the", "for")]
    return frozenset(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words)


def _rank_words():
    """Words that change the job or its level when added to a title (junior, senior, assistant, deputy, head, manager ...): from the role-word pack."""
    from . import matching
    p = matching._role_words_pack()
    words = set(p["level_words"]) | set(titles.ladder())
    for v in p["level_classes"].values():
        words |= set(v)
    # the lower and support grades in every language the level pack carries (packs/role_levels.json, the same lists jf/occupations.py reads):
    # 'Assistent butikschef' beside 'Butikschef' is another level, as 'Assistant store manager' is (rebase onto F17: the Swedish CV)
    from . import esco_roles
    lv = esco_roles._read(esco_roles.LEVELS)
    for k in ("junior_words", "junior_words_local", "support_words"):
        words |= {str(w) for w in lv.get(k, []) if str(w).strip()}
    return {w.casefold() for w in words}


def _dedupe_roles(roles, keep=0):
    """One job is one role: a title repeated (case, plural s) or whose words all sit inside a fuller title, when the extra words only say where or
    what ('Lead' beside 'Team Lead' is the same job; a title beside the same title with a rank or level word added, such as junior, head or manager,
    is not) is dropped and the fuller title stays, in the order the CV gave them. The first `keep` roles are the person's own stated
    titles and are never dropped for being inside another (CV-TEST stage A)."""
    keys = [_role_key(r) for r in roles]
    rank = _rank_words()
    out = []
    for i, r in enumerate(roles):
        drop = False
        for j, k in enumerate(keys):
            if j == i or not k:
                continue
            if keys[i] == k and j < i:
                drop = True
            elif i >= keep and keys[i] < k and not ((k - keys[i]) & rank):
                drop = True
        if not drop:
            out.append(r)
    return out


_FILLER = {"new", "more", "other", "additional", "several", "various", "many", "few"}      # words that sit between a verb and its plural object and name no job
_NOT_PART_OF_A_ROLE = {"a", "an", "the", "of", "and", "as", "in", "at", "for", "with", "to", "was", "am", "i", "my", "our", "years", "year", "experienced", "former",
                       "current", "worked", "working", "is", "are", "been", "have", "has", "had", "be", "by", "from", "on", "or", "that", "who", "which", "than", "also"}


def _prose_roles(text, limit=8, corroborated=None):
    """Roles named inside the sentences of a CV: up to two words in front of a word that ends a job title (packs/role_words.json role_nouns), level words
    left out. A generic ending (manager, assistant ...) needs a word before it. Most frequent first; no fixed list of occupations is in code (D-24).
    Not a title: the tail of a run of four or more capitalised words, and the opening of a paragraph ('X Executive with 20 years of ...') when the
    CV states other titles (`corroborated`, the lower-case titles other rules found) and not this one."""
    from . import matching
    pack = matching._role_words_pack()
    nouns = pack["role_nouns"]
    ends = set(nouns["specific"]) | set(nouns["generic"])
    if not ends or not text:
        return []
    levels = set(pack["level_words"]) | set(pack["level_classes"]["low"]) | set(pack["level_classes"]["senior"])
    words = []
    for seg in re.split(r"[.;:!?\n]+", text):          # a sentence, not a heading or a name line (those are read line by line above)
        seg_words = re.findall(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ&'\-]*|[,/]|\d+", seg)      # a comma ends a clause, so a role phrase never crosses it (W67); a number ends it too ('Since 2019 Key Account Manager')
        seg_words = ["#" if w.isdigit() else w for w in seg_words]
        if len([w for w in seg_words if w not in (",", "/", "#")]) >= 6:
            words += seg_words + ["."]                  # the dot stops a role phrase at the end of a sentence
    found, first = {}, {}
    for i, w in enumerate(words):
        lw = w.lower()
        s = lw[:-1] if lw.endswith("s") and lw[:-1] in ends else lw
        if s not in ends:
            continue
        plural = s != lw
        before = []
        j = i - 1
        verb = False
        while j >= 0 and len(before) < 2:
            pw = words[j].lower()
            if pw in _NOT_PART_OF_A_ROLE or pw in (".", ",", "/", "#"):
                break
            if plural and pw.endswith("ed") and pw not in levels:
                if before and words[j][:1].isupper() and all(x[:1].isupper() for x in before):
                    before.insert(0, words[j])          # a Title Case phrase ('Certified Public Examiners'): the -ed word is part of the title
                    j -= 1
                    continue
                verb = True
                break                                   # 'mentored people', 'trained new supervisors': a verb and what it acts on, not a title (W67, CV-TEST stage A)
            if pw not in levels:
                before.insert(0, words[j])
            j -= 1
        while verb and before and before[0].lower() in _FILLER:
            before.pop(0)                               # what is left after the verb is 'new supervisors': 'new' is no part of a title
        if not before and s not in nouns["specific"]:
            continue
        stop = words[j] if j >= 0 else "."
        if (len(before) == 2 and j >= 1 and stop[:1].isupper() and stop.lower() not in _NOT_PART_OF_A_ROLE and stop.lower() not in levels
                and words[j - 1][:1].isupper() and words[j - 1].lower() not in _NOT_PART_OF_A_ROLE):
            continue                                    # the tail of a run of four or more capitalised words ('Regional Example Services Development Director'): its last words are not the title held
        name = " ".join(x[:1].upper() + x[1:] for x in before + [s])
        nxt = words[i + 1].lower() if i + 1 < len(words) else ""
        if (j < 0 or stop == ".") and nxt in ("with", "who", "having") and corroborated and name.lower() not in corroborated:
            continue                                    # 'Widgets Executive with 20 years of ...' opens a profile paragraph and the CV states other titles: a self-description, not a title held (CV-TEST F15)
        found[name] = found.get(name, 0) + 1
        first.setdefault(name, i)
    return [n for n, _ in sorted(found.items(), key=lambda kv: (-kv[1], first[kv[0]]))][:limit]


_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20}


# AZ-AUDIT 1.14: "N years of experience" in the pack languages (the words after the number), and "with N years in / on / as" (a person's span, never "of
# history": a company's age reads "with 40 years of history")
_YEARS_OF_EXPERIENCE = (r"(?:years|yrs)['’]?\s+(?:of\s+)?(?:[a-z-]+\s+){0,2}?experience",
                        r"(?:años|anos)\s+de\s+(?:\w+\s+)?experiencia", r"ans\s+d['’]\s*exp[ée]rience", r"anni\s+di\s+(?:\w+\s+)?esperienza",
                        r"jahre\w*\s+(?:\w+\s+)?(?:berufs)?erfahrung", r"års?\s+(?:\w+\s+)?erfarenhet", r"jaar\s+(?:\w+\s+)?(?:werk)?ervaring",
                        r"lat\s+do[śs]wiadczenia", r"anos\s+de\s+(?:\w+\s+)?experi[êe]ncia")
_YEARS_RX = re.compile(r"(?<![\w.])(\d{1,2}|" + "|".join(_NUMBER_WORDS) + r")\s*\+?\s*(?:" + "|".join(_YEARS_OF_EXPERIENCE) + r")\b"
                       r"|\bwith\s+(\d{1,2}|" + "|".join(_NUMBER_WORDS) + r")\s*\+?\s*(?:years|yrs)\s+(?:in|on|as|at)\b")
_TITLE_LEVEL = {3: "senior", 4: "leader", 5: "leader"}     # the lowest level the person would take: a lead or a director title suggests 'leader', never higher


_RANK_EXCEPTIONS = []


def _rank_exceptions():
    """(lowers, not_ranks) of packs/role_words.json title_words.rank_words, read once; empty when the pack has none."""
    if not _RANK_EXCEPTIONS:
        _RANK_EXCEPTIONS.append(_read_rank_exceptions())
    return _RANK_EXCEPTIONS[0]


def _read_rank_exceptions():
    import json
    from pathlib import Path
    try:
        d = json.loads((Path(__file__).resolve().parent.parent / "packs" / "role_words.json").read_text(encoding="utf-8-sig"))["title_words"].get("rank_words") or {}
        return frozenset(str(w).lower() for w in d.get("lowers") or []), tuple(str(p).lower() for p in d.get("not_ranks") or [])
    except (OSError, ValueError, KeyError, AttributeError):
        return frozenset(), ()


def _title_level(title):
    """The level a level word of the CV's own current title states ('Senior <job>' -> senior), from the ladder of packs/role_words.json; '' for none,
    for a junior or trainee word (the years decide those) and for a word that is a level only before certain nouns ('staff' alone).
    Opus review 2 of MATCH-TRUST2, item 6: a lead, principal or staff word whose title ends in an individual contributor's noun (only_before: a list of such nouns
    in packs/role_words.json) is senior, not leader ('Principal Software Role'); a lowering word before the ladder word takes one step off
    ('Assistant Director': senior); a phrase in which the word names the work is no rank ('Lead Generation Specialist', 'Director of Photography')."""
    from . import titles
    lad, only = titles.ladder(), titles.only_before()
    lowers, not_ranks = _rank_exceptions()
    low = " " + " ".join(re.findall(r"[^\W\d_]+", str(title or "").lower())) + " "
    for p in not_ranks:
        low = low.replace(" " + p + " ", " ")
    words = low.split()
    ic = frozenset().union(*only.values()) if only else frozenset()
    head_ic = any(w in ic for w in words[-2:])               # the title's head noun is an individual contributor's ('... Software Role')
    rungs = []
    for i, w in enumerate(words):
        if w not in lad:
            continue
        nxt = words[i + 1] if i + 1 < len(words) else ""
        if w in only and nxt not in only[w]:
            continue
        rung = lad[w]
        if rung == 4 and head_ic:
            rung = 3
        if i and words[i - 1] in lowers:
            rung = min(rung, 3)
        rungs.append(rung)
    return _TITLE_LEVEL.get(max(rungs, default=0), "")


# Opus review 2 of MATCH-TRUST2, item 7: "with N years in / on / as" is a company's age, not the person's span, when a company word holds the "with"
# in the same sentence ("a family firm with 40 years in the market") or the years are in / on the market or in business
# the company word must be the noun the "with" belongs to, right before it ("a family firm with", "we are a group with", "our firm, with"): a title
# word ("Business Analyst with", "Group controller with") or 'us' / 'our' elsewhere in the sentence is no company (MT2-FIX re-review F3)
_COMPANY_BEFORE = re.compile(r"(?<!\w)(?:company|companies|firm|business|group|organi[sz]ation|employer|brand|agency|enterprise)\s*,?\s*$")
_COMPANY_AFTER = re.compile(r"\s+(?:the\s+)?(?:market|business)(?!\w)|\s+an?\s+market\b")


def _company_span(low, m):
    """True when this "with N years in/on/as" match is a company's age (see _COMPANY_BEFORE)."""
    before = re.split(r"[.;:!?\n]", low[:m.start()])[-1].rstrip()
    return bool(_COMPANY_BEFORE.search(before) or _COMPANY_AFTER.match(low, m.end()))


def suggest_level(text, roles=()):
    """The level the CV points to: a level word of its own current title (the first role found in it), else the years: 'junior' under 3 years, 'mid' 3 to 9,
    'senior' 10 or more (the longest span named, 'six years', '12+ years', 'with nine years in ...', '5 ans d'expérience'); '' when the CV names none, so
    nothing is pre-selected (W49, W54). The person always decides."""
    said = _title_level(roles[0]) if roles else ""
    if said:
        return said
    best = 0
    # only years OF EXPERIENCE count ("6 years of experience", "10+ years' professional experience"): a company's age or a year count elsewhere does not (review 25)
    low = (text or "").lower()
    for m in _YEARS_RX.finditer(low):
        if m.group(2) and _company_span(low, m):
            continue
        g = m.group(1) or m.group(2)
        n = int(g) if g.isdigit() else _NUMBER_WORDS[g]
        best = max(best, n)
    return "" if not best else "junior" if best < 3 else "mid" if best < 10 else "senior"


def _downloads():
    from pathlib import Path
    return Path.home() / "Downloads"


def _folders_get(b, svc):
    """Review 24: the marks folder and contacts place saved in THIS profile's settings ('' = not set), and one plain line when a marks backup file sits
    in Downloads while no marks folder is set (the program never reads Downloads, W38, so that file would otherwise be silently ignored)."""
    from jf.tracker import marks
    cfg = _saved_cfg(svc)
    marks_folder = str((cfg.get("dashboard") or {}).get("marks_folder") or "").strip()
    contacts_path = str(cfg.get("contacts_path") or "").strip()
    notice = ""
    if not marks_folder:
        try:
            waiting = list(_downloads().glob(marks.EXPORT_PATTERN))
        except OSError:
            waiting = []
        if waiting:
            notice = ("A marks backup file is waiting in your Downloads folder, but Job Finder only reads a folder you choose for this profile. "
                      "Choose a folder for your marks backup and move the file there.")
    return {"ok": True, "marks_folder": marks_folder, "contacts_path": contacts_path, "notice": notice}


def _folders_save(b, svc):
    """Review 24: set or clear marks_folder (a folder) and contacts_path (a folder, or a LinkedIn export .zip / Connections .csv). A key that is not
    sent is left alone; '' clears. Downloads and places that are not there are refused with a plain line."""
    from pathlib import Path
    changes = {}
    for key in ("marks_folder", "contacts_path"):
        if key not in b:
            continue
        val = str(b.get(key) or "").strip()
        if val:
            p = Path(val)
            try:
                same = p.resolve() == _downloads().resolve()
            except OSError:
                same = False
            if same:
                return {"ok": False, "code": "downloads", "message": _note("folders_downloads"), "button": "Choose a folder"}
            file_ok = key == "contacts_path" and p.is_file() and p.suffix.lower() in (".zip", ".csv")
            if not (p.is_dir() or file_ok):
                return {"ok": False, "code": "not_found", "button": "Choose again",
                        "message": _note("folders_not_found_folder" if key == "marks_folder" else "folders_not_found_file")}
        changes[key] = val

    def mut(c):
        if "marks_folder" in changes:
            c["dashboard"] = dict(c.get("dashboard") or {}, marks_folder=changes["marks_folder"])
        if "contacts_path" in changes:
            c["contacts_path"] = changes["contacts_path"]
    if changes:
        _save(svc, mut)
    return _folders_get({}, svc)


def _typed_positions():
    """The job titles the person typed in the no-CV question path (evidence/bank.json, work and volunteer positions), each once, in the order typed."""
    from . import bank as _bank
    try:
        path = paths.P("evidence", "bank.json")
        bk = _bank.load(path) if path.is_file() else {}
    except (OSError, TypeError, ValueError, AttributeError):       # a suggestion is an extra: an unreadable bank means no suggestion
        return []
    out = []
    for kind in ("work", "volunteer"):
        for item in bk.get(kind) or []:
            pos = " ".join(str((item or {}).get("position") or "").split())[:80] if isinstance(item, dict) else ""
            name = " ".join(w[:1].upper() + w[1:] for w in pos.split())
            if name and name.lower() not in [x.lower() for x in out]:
                out.append(name)
    return out


def _suggestion_directions(direction):
    """True when the cards 'Roles you could move to' (S4 E8) are offered: every direction but Stay in my field."""
    return str(direction or "") in ("sideways", "change", "starting")


TITLES_SHOWN = 8         # CV titles shown at first; the reply says how many were found and the page offers the rest (FABLE-CV F3)


def _market_names(roles, cfg):
    """FABLE-CV F3: per CV title, the names the market uses for its occupation ([{"title", "names"}], titles with none left out), in English and in
    the languages of the country the person's place names (when known). Shown as 'suggested' chips; nothing is added without a press."""
    from . import occupations
    langs = []
    try:                         # the person's places are config 'locations' ({city: {"country": ...}}); there is no 'location' key (named-search check)
        from .profile import countries
        for p in ((cfg or {}).get("locations") or {}).values():
            for lang in countries.languages_of((p or {}).get("country") or "") if isinstance(p, dict) else ():
                if lang not in langs:
                    langs.append(lang)
    except Exception as e:       # noqa: BLE001 - an unknown place gives English names only, never an error
        from jf.core import errlog
        errlog.warn("setup: the languages of the person's places", e, "The job names are offered in English only.")
        langs = []
    out = []
    for t in roles:
        names = [n for n in occupations.market_names(t, langs) if n.casefold() not in {r.casefold() for r in roles}]
        if names:
            out.append({"title": t, "names": names})
    return out


def suggested_items(market_names=(), earlier=(), ideas=(), ai_roles=()):
    """The shared suggestion shape (ON06's jf/suggested.py and chips.js; owner direction 30 Nov 2026: every suggestion says where it came from):
    [{"text", "kind", "source": "cv" | "pack" | "ai", "from", "evidence", "state": "offered"}], one per kind + lower-case text, in the order given:
    the market's names for each CV title (pack), the CV's earlier-career titles (cv), move ideas (pack, evidence = the shared-skills line), roles the
    local AI proposed (ai, evidence = the CV line it quoted)."""
    out, seen = [], set()

    def put(text, source, frm, evidence):
        t = " ".join(str(text or "").split())
        k = ("title", t.casefold())
        if t and k not in seen:
            seen.add(k)
            out.append({"text": t, "kind": "title", "source": source, "from": frm, "evidence": str(evidence or ""), "state": "offered"})
    for m in market_names or ():
        for n in m.get("names") or ():
            put(n, "pack", "esco_role_names", m.get("title"))
    for t in earlier or ():
        put(t, "cv", "earlier_career", "")
    for x in ideas or ():
        put(x.get("role"), "pack", "occupation_neighbours", x.get("because"))
    for x in ai_roles or ():
        put(x.get("role"), "ai", "local_ai", x.get("line"))
    return out


def _roles_suggest(b, svc):
    from . import matching
    cfg = svc.control()._cfg() if paths.P("config.json").is_file() else {}
    text, _, _ = matching.read_cv(cfg) if cfg else ("", "", "")
    roles = suggest_roles(text, limit=MAX_ROLES)
    for r in _typed_positions():                    # a person with no CV typed their jobs in the question path (W69)
        if r.lower() not in [x.lower() for x in roles]:
            roles.append(r)
    found = len(roles)
    roles = roles if (b or {}).get("all_titles") else roles[:TITLES_SHOWN]     # FABLE-CV F3: the cap is said ('8 of 11 titles shown') and can be lifted
    suggestions, why_empty = [], ""
    move = (b or {}).get("move") if (b or {}).get("move") in intent.MOVES else None     # INTENT-01: the builder's answer to 'What move are you looking for?'
    # a move answered decides whether move ideas are offered ('same': the CV's own titles are the search); none answered: the direction, as before
    asks = move != "same" and (move is not None or _suggestion_directions((b or {}).get("direction")))
    if asks:     # S4 E8: every direction but Stay (W56/W67/BM.9: roles for the work done (CV + confirmed bank statements), each with its reason; never the old titles
        from . import bank as _bank, role_ideas
        try:
            evidence = [st["text"] for st in _bank.confirmed(_bank.load(paths.profile_dir() / "evidence" / "bank.json"))]
        except (OSError, ValueError, KeyError, TypeError):
            evidence = []
        got = role_ideas.explain(text, own_titles=roles, evidence=evidence, step_down=bool((b or {}).get("step_down")), move=move,
                                 direction=(b or {}).get("direction"))     # R-W2-1: the setup page sends only the direction; each gives its own levels
        suggestions, why_empty = got["ideas"], got["empty"]
        # FABLE-CV F2 (30 Nov 2026): the move ideas come BESIDE the CV's own titles, never instead of them ('sideways' is the same work
        # elsewhere: the own titles are the best evidence). 'roles' stays the own titles in every direction; the page decides what it pre-adds.
    ideas = [x["role"] for x in suggestions]
    level = suggest_level(text, roles)
    if not roles and not ideas:
        step = wizard.step_copy("looking_for")
        # a move with no cards yet is not a missing title: say what to add, not 'put a title in the first three lines'
        none = (step["sug"].get("none_cv") or step["sug"]["none"]) if asks and text else step["suggest_none"]
        if text and why_empty == "language":
            none = step["sug"].get("none_language") or none
        return {"ok": True, "roles": [], "level": level, "message": none, "suggestions": []}
    from . import cv_facts, occupations
    # SEARCH-FROM-CV: each title's occupation options for one-click confirmation, with the level and sectors the CV states (jf/cv_facts.py, each with its line)
    facts = {"level": cv_facts.level(text), "sectors": cv_facts.sectors(text)} if text else {"level": None, "sectors": []}
    out = {"ok": True, "roles": roles, "level": level, "suggestions": suggestions, "occupations": occupations.for_titles(roles + ideas), "cv_facts": facts,
           "titles_found": found, "titles_shown": len(roles), "market_names": _market_names(roles, cfg),
           "earlier_roles": [t for t in earlier_roles(text) if t.casefold() not in {r.casefold() for r in roles}] if text else []}
    out["move"] = move                                # INTENT-01: the move these suggestions were made for; None = not answered (Opus review)
    out["suggested"] = suggested_items(out["market_names"], out["earlier_roles"], suggestions)     # the shared shape (ON06), beside the lists
    if asks and not ideas:      # a move with no ideas yet says so, as before; the own titles are still there
        step = wizard.step_copy("looking_for")      # by id: a new step shifts the places (the contacts step moved looking_for from 2 to 3)
        out["message"] = (step["sug"].get("none_cv") or step["sug"]["none"]) if text else step["suggest_none"]
        if text and why_empty == "language":      # FABLE-CV F1: a CV language with no pack is said plainly, never silent
            out["message"] = step["sug"].get("none_language") or out["message"]
    return out


def _occupations_save(b, svc):
    """SEARCH-FROM-CV: the occupations the person confirmed, as ESCO codes (from the options roles/suggest offered): saved as config 'occupations',
    which a search then asks by code where a source supports it, together with the target roles they were confirmed for ('occupations_for': a change
    of roles makes the confirmation lapse, jf/occupations.for_search). An empty list is kept (the person wants no code search); unknown codes are
    dropped, and a list of only unknown codes (an older pack) changes nothing. 'codes' must be a list."""
    from . import occupations
    sent = (b or {}).get("codes")
    if not isinstance(sent, list):
        return {"ok": False, "error": live_words.occupations_not_a_list()}
    asked = [str(c) for c in sent if str(c).strip()][:MAX_ROLES]
    if sent and not asked:
        return {"ok": False, "error": live_words.occupations_none_given()}      # blank entries are not a choice: only an empty list saves "no code search"
    sent = asked
    codes = occupations.known_codes(sent)
    if sent and not codes:
        return {"ok": False, "error": live_words.occupations_none_known()}

    def mut(c):
        c["occupations"] = codes
        c["occupations_for"] = list(c.get("target_roles") or [])
    _save(svc, mut)
    return {"ok": True, "codes": codes}


def _saved_cfg(svc):
    """The saved settings, or {} on a first start (read only: nothing is created)."""
    try:
        return (svc.control()._cfg() if paths.P("config.json").is_file() else {}) or {}
    except Exception as e:           # noqa: BLE001 - type-ahead is an extra: a damaged settings file means fewer rows, not an error
        errlog.warn("setup_api._saved_cfg", e, "The program carried on with a default.")
        return {}


def _seen_jobs():
    """The adverts of the last search (empty before the first one)."""
    try:
        jobs = advert_store.last_jobs()
    except (OSError, ValueError, AttributeError):
        return []
    return [j for j in jobs if isinstance(j, dict)]


def _rows(candidates, q, skip=(), limit=8):
    """[(label, kind)] in order, matching what was typed (a word of the label starts with it, or it is inside it), once each, at most `limit`."""
    q, seen, out = " ".join(str(q or "").lower().split()), set(str(s).strip().lower() for s in skip), []
    for label, kind in candidates:
        label = " ".join(str(label or "").split())
        key = label.lower()
        if not label or key in seen or len(label) > 80:
            continue
        if q and not (q in key or any(w.startswith(q) for w in key.split())):
            continue
        seen.add(key)
        out.append({"label": label, "kind": kind})
        if len(out) >= limit:
            break
    return out


def _places_typeahead(b, svc):
    """W6/W15: rows for the places box: the person's own saved places ('yours'), places in adverts already seen ('seen'), country names ('country').
    The text typed is always offered as typed. Nothing is saved."""
    from jf.profile import countries
    q, cfg = str(b.get("q") or "").strip()[:60], _saved_cfg(svc)
    cands = [(c, "yours") for c in (cfg.get("locations") or {})]
    for j in _seen_jobs():
        cands += [(j.get("market") or j.get("area") or "", "seen")]
    cands += [((p.get("names") or [""])[0], "country") for p in countries.all_packs().values()]
    return {"ok": True, "q": q, "typed": q, "rows": _rows(cands, q)}


def _roles_typeahead(b, svc):
    """W16: rows for the roles box: roles saved before ('recent'), roles the CV names ('cv'), titles of adverts already seen ('seen'). No fixed list of
    occupations (D-24): with nothing known there are no rows and the typed text is used as typed. Roles already chosen are left out."""
    from . import esco_roles, matching, pack_copy
    q, cfg = str(b.get("q") or "").strip()[:80], _saved_cfg(svc)
    cands = [(r, "recent") for r in (cfg.get("target_roles") or []) if isinstance(r, str)]
    try:
        text = matching.read_cv(cfg)[0] if cfg else ""
    except Exception as e:           # noqa: BLE001
        errlog.warn("setup_api._roles_typeahead", e, "The program carried on with a default.")
        text = ""
    cands += [(r, "cv") for r in suggest_roles(text)]
    cands += [(j.get("title") or "", "seen") for j in _seen_jobs()]
    rows = _rows(cands, q, skip=b.get("roles") or [])
    reply = {"ok": True, "q": q, "typed": q, "rows": rows}
    if len(q) >= 2 and len(rows) < 8:
        # The ESCO registry (jf/esco_roles.py) adds names for what is being typed, after the person's own; it only suggests, it is never needed
        have = {str(x["label"]).casefold() for x in rows} | {str(s).strip().casefold() for s in (b.get("roles") or [])}
        for hit in esco_roles.suggest(q, limit=8, lang=pack_copy.lang_of(cfg)):
            if hit["role"].casefold() not in have and len(rows) < 8:
                have.add(hit["role"].casefold())
                rows.append({"label": hit["role"], "kind": "registry", **({"matched": hit["matched"]} if hit["matched"] != hit["role"] else {})})
        if any(x["kind"] == "registry" for x in rows):
            reply["credit"] = esco_roles.attribution()
    return reply


def _credits_title():
    """The heading of the Credits card in the language of the profile (catalogue row set.data.credits_title; English is the reference)."""
    from . import i18n, pack_copy
    from .core import load_json
    return i18n.t("set.data.credits_title", pack_copy.lang_of(load_json(paths.P("config.json"), {})))


def _credits(b, svc):
    """Settings > Your data > Credits: the lines the role-name and activity data licences ask for (esco_roles.attribution()), so the dashboard can show them
    where the person can find them. Words are the packs' own; nothing is guessed. An empty list means no registry data is installed."""
    from . import esco_roles
    return {"ok": True, "title": _credits_title(), "lines": esco_roles.attribution()}


def _roles_synonyms(b, svc):
    """Other names for a role the person chose, from the ESCO registry (jf/esco_roles.py): {"names": [...], "message", "credit"}; at most six, none already chosen.
    A role the registry does not list, or a missing pack, gives no names and no error. Offers only: the page adds one when clicked."""
    from . import esco_roles, pack_copy
    role = " ".join(str(b.get("role") or "").split())[:80]
    have = {str(r).strip().casefold() for r in (b.get("roles") or [])} | {role.casefold()}
    names = [n for n in esco_roles.synonyms(role, lang=pack_copy.lang_of(_saved_cfg(svc))) if n.casefold() not in have][:6]
    reply = {"ok": True, "role": role, "names": names}
    if names:
        reply["message"] = _note("also_called")
        reply["credit"] = esco_roles.attribution()
    return reply


def _looking_preview(b, svc):
    """W7/W17: how many of the adverts already seen the chosen roles (and places, if any) would show. Before the first search there are none: the
    answer is 'none yet', never a made-up 0 (S3.X1, S4.X4). Writes nothing."""
    from jf.matching import looking_for as lf
    jobs = [{"title": j.get("title", ""), "text": (j.get("description") or "")[:3000], "city": j.get("market") or j.get("area") or "",
             "location": j.get("location", "")} for j in _seen_jobs()]
    if not jobs:
        return {"ok": True, "checked": 0, "would_match": None, "message": _note("preview_none")}
    r = lf.preview(lf.clean_answers({"roles": b.get("roles") or [], "places": b.get("places") or []}), jobs)
    return {"ok": True, "checked": r["checked"], "would_match": r["would_match"],
            "message": _note("preview_count").format(shown=r["would_match"], checked=r["checked"])}


def _consent_grant(b, svc):
    """A yes for ONE task (D-10). Returns a one-time token; nothing is sent by this call and setup never calls it."""
    from jf.ai import consent
    task = str(b.get("task") or "").strip()[:40]
    if not task:
        return _m("consent_needs_task")
    return {"ok": True, "token": consent.grant(task), "message": _note("consent_granted")}


# ---- AI help
def _tier(svc):
    ram, vram = svc.hardware()
    tiers = setup_checks.load_tiers()
    return ram, vram, setup_checks.pick_tier(ram, vram, tiers)


def _ai_check(b, svc):
    ram, vram, tier = _tier(svc)
    if tier is None:
        return fail("ai", "too_little_memory", ram=("%g" % ram) if ram is not None else "?")
    o = setup_checks.ollama_status(svc.http)
    items = [installer.view(i, svc.env, model=tier["model"], size_gb=tier["download_gb"]) for i in ("ollama", "model")]
    speed = "Speed not measured yet." if tier.get("seconds_per_advert") is None else "About %g seconds per advert." % tier["seconds_per_advert"]
    return {"ok": True, "ram": ram, "vram": vram, "tier": {"id": tier["id"], "model": tier["model"], "size_gb": tier["download_gb"], "speed": speed,
                                                          "estimated": bool(tier.get("estimated"))},
            "ollama": {"state": o["state"], "ok": o["ok"], "message": o["message"], "button": o["button"]},
            "items": [{"item": v["item"], "label": v["label"], "state": v["state"], "found": v["found"], "instructions": v["instructions"],
                       "button": v["button"]} for v in items]}


def _ai_install(b, svc):
    item = str(b.get("item") or "")
    if item not in ("ollama", "model"):
        return _m("job_finder_can_install")
    ram, vram, tier = _tier(svc)
    if tier is None:
        return fail("ai", "too_little_memory", ram=("%g" % ram) if ram is not None else "?")
    if item == "model":
        free = svc.free_disk()
        if free is not None and free < tier["download_gb"]:
            return fail("ai", "disk_small", need=tier["download_gb"], have=free)
    if item == "model" and not getattr(svc, "sync", False):
        # the download takes minutes: it runs in the background and the page polls ai/install_status for the latest progress line
        with _INSTALL_LOCK:
            cur = _INSTALLS.get("model")
            if cur and cur["running"]:
                return {"ok": True, "started": True}
            st = _INSTALLS["model"] = {"running": True, "progress": {"percent": None, "verifying": False}, "result": None}

        def work():
            try:
                st["result"] = _do_install(item, svc, tier, on_line=lambda line: st.__setitem__("progress", _model_progress(line)))
            except Exception as e:                          # noqa: BLE001 - a fault ends the job plainly; the detail goes to errors.log
                errlog.record("setup wizard, model download", e)
                st["result"] = {"ok": False, "code": "fault", "message": wizard.failure("ai", "fault")["message"], "button": wizard.failure("ai", "fault")["button"]}
            finally:
                st["running"] = False
        threading.Thread(target=work, daemon=True).start()
        return {"ok": True, "started": True}
    return _do_install(item, svc, tier)


def _do_install(item, svc, tier, on_line=None):
    r = installer.install(item, svc.env, model=tier["model"], size_gb=tier["download_gb"], on_line=on_line)
    if not r.get("ok"):
        return {"ok": False, "code": r["code"], "message": r["message"], "button": r["button"]}
    if r.get("config"):
        patch = r["config"]
        _save(svc, lambda c: c.update(ollama=dict(c.get("ollama") or {}, **patch["ollama"])))
    return {"ok": True, "message": r["message"], "installed": r.get("installed", False)}


_INSTALLS = {}
_INSTALL_LOCK = threading.Lock()


def _model_progress(line):
    """Ollama prints a percentage for the current file, not for the whole model."""
    clean = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", line).strip().lower()
    pull = re.match(r"pulling [0-9a-f]{6,}:?\s+([0-9]{1,3})%", clean)
    percent = int(pull.group(1)) if pull else None
    return {"percent": percent if percent is not None and percent <= 100 else None,
            "verifying": clean.startswith(("verifying ", "writing manifest", "success"))}


def _ai_install_status(b, svc):
    st = _INSTALLS.get("model")
    if not st:
        return {"ok": True, "running": False, "result": None}
    return {"ok": True, "running": st["running"], "progress": st["progress"], "result": st["result"]}


def _ai_mode(b, svc):
    mode = str(b.get("mode") or "")
    if mode not in ("none", "private", "cloud", "paste"):
        return _m("choose_one_of_the")

    model = ""
    if mode == "private":
        ram, vram, tier = _tier(svc)
        model = (tier or {}).get("model", "")

    def mut(c):
        c["ai"] = dict(c.get("ai") or {}, mode=mode, cloud_cv_consent=False)      # sending CV wording is never on by default
        ol = dict(c.get("ollama") or {}, url=(c.get("ollama") or {}).get("url") or "http://localhost:11434")
        ol["enabled"] = mode == "private"             # the search reads adverts with the local AI only when the person chose it
        if model:
            ol["model"] = model
        c["ollama"] = ol
    _save(svc, mut)
    return {"ok": True, "mode": mode}


def _provider(b):
    p = str(b.get("provider") or "claude").lower()
    return p if p in ("claude", "openai") else "claude"


def _key_test_result(p, key, svc):
    fn = setup_checks.test_openai_key if p == "openai" else setup_checks.test_claude_key
    r = fn(key) if svc.http is real_http else fn(key, svc.http)     # the real service goes through the SDK transport (jf.ai.providers); a fake http is a test
    return r


def _ai_key_test(b, svc):
    p, key = _provider(b), re.sub(r"\s+", "", str(b.get("key") or ""))
    if not key:
        return _m("paste_the_key_first")
    r = _key_test_result(p, key, svc)
    if r["ok"]:
        return {"ok": True, "message": wizard.step_copy("ai")["cloud"]["found"]}
    m = r["message"]
    code = ("no_credit" if "no credit" in m else "offline" if "internet" in m else "busy" if " busy" in m else
            "trouble" if "trouble" in m or "unexpected answer" in m else "refused")
    return fail("ai", code, provider="OpenAI" if p == "openai" else "Anthropic")


def _ai_key_save(b, svc):
    """The key is stored ONLY if its free test passes, in Credential Manager, never in a file, never echoed."""
    from jf.ai import providers as ai_providers
    p, key = _provider(b), re.sub(r"\s+", "", str(b.get("key") or ""))
    t = _ai_key_test({"provider": p, "key": key}, svc)
    if not t["ok"]:
        return t
    name = ai_providers.OPENAI_VAULT if p == "openai" else ai_providers.CLAUDE_VAULT
    got = {}
    bad = _store(svc, key, "", name, "the_key_works_but", out=got)
    if bad:
        return bad
    _save(svc, lambda c: c.update(ai=dict(c.get("ai") or {}, mode="cloud", provider=p, cloud_cv_consent=False),
                                  ollama=dict(c.get("ollama") or {}, enabled=False)))
    return {"ok": True, "message": _note("stored_in_windows_credential"), "stored": got.get("stored")}


# ---- the first free search (S6)
GROUPS = (("Excellent match", "Excellent"), ("Good match", "Good"), ("Manual review", "Needs review"), ("Potential match", "Potential"))


def _search_start(b, svc):
    """Starts the first free search; the page calls it on arrival with no button (S6.6). A search already running is ATTACHED to, never doubled (S6.11)."""
    r = svc.runner
    if r is None:
        return _m("the_search_cannot_start")
    _cfg(svc)
    if not svc.control().ACTIONS["search"]:
        return _m("the_free_search_is")
    import time
    st = load_state()
    if st.get("run_id") and not st.get("search_ended") and getattr(r, "running", lambda: False)():
        return {"ok": True, "attached": True, "run_id": st["run_id"], "started": st.get("search_started")}
    label, args = svc.control().ACTIONS["search"]
    import secrets
    run_id = "run_" + secrets.token_hex(6)
    if not r.start(label, args, run_id=run_id):
        return _m("a_search_is_already")
    st["search_started"], st["run_id"], st["search_ended"] = time.time(), run_id, False
    save_state(st)
    return {"ok": True, "run_id": run_id, "message": wizard.step_copy("first_search")["explain"]}


def _search_status(b, svc):
    r = svc.runner
    if r is None:
        return {"ok": True, "running": False}
    s = r.status()
    return {"ok": True, "running": bool(s.get("running")), "progress": s.get("progress"), "code": s.get("code"),
            "stopped": bool(s.get("stopped")), "run_id": load_state().get("run_id")}


def _search_stop(b, svc):
    """E5: stop at once, no dialog; what was read is kept (S6.8)."""
    r = svc.runner
    if r is not None and hasattr(r, "stop"):
        r.stop()
    st = load_state()
    st["search_ended"] = True
    save_state(st)
    return {"ok": True}


def _finish(b, svc):
    import time
    """E12 / E13 / E10: setup is finished and the user goes to Decide (wizard.at = finished)."""
    st = load_state()
    wz = st.get("wizard") if isinstance(st.get("wizard"), dict) else {}
    wz["at"] = "finished"
    st["wizard"], st["done"] = wz, True
    st.pop("paused", None)
    st.setdefault("first_search_at", time.time())     # S7: the Make it better card counts its 14 days from here
    _cfg(svc)
    save_state(st)
    return {"ok": True, "go": "#/decide"}


def _leave_setup(b, svc):
    st = load_state()
    if not st.get("done"):
        wz = st.get("wizard") if isinstance(st.get("wizard"), dict) else {}
        at = b.get("at")
        if at in (*STEPS, "welcome", "extras"):
            wz["at"] = at
        st.update(wizard=wz, paused=True)
        _cfg(svc)
        if not save_state(st):
            return _m("setup_pause_not_saved")
    return {"ok": True, "go": "#/decide"}


def _resume_setup(b, svc):
    st = load_state()
    if st.pop("paused", None) and not save_state(st):
        return _m("setup_pause_not_saved")
    return {"ok": True}


def _names(problems):
    out = []
    for p in problems or []:
        if isinstance(p, dict):
            out.append(str(p.get("source") or p.get("name") or p.get("site") or "")[:80])
        elif isinstance(p, str):
            out.append(p.split(":")[0][:80])
    return [n for n in out if n]


def _fresh(name, started, run_id=None, data=None):
    """The file belongs to the search the wizard started. With a run id (S6.9) only that id counts; the file time is the fallback for a
    profile that never recorded one."""
    if run_id:
        return isinstance(data, dict) and data.get("run_id") == run_id
    try:
        return paths.P(name).stat().st_mtime >= (started or 0) - 2
    except OSError:
        return False


def _read_json(name):
    try:
        return json.loads(paths.P(name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _read_results():
    """last_results.json as _read_json gives it (None when missing or unreadable), from the advert store when it holds exactly that file (ADVERT-STORE-01 part 2)."""
    try:
        return advert_store.last_results()
    except (OSError, ValueError):
        return None


THIN = 2          # W70: this many answering sources or fewer is thin coverage


def _thin_coverage(svc, answered):
    """{text, keys} when THIN or fewer sources answered: one plain line, in the profile's language, naming the free keys not yet connected (Settings > Connections). {} otherwise or on any fault."""
    if len(answered) > THIN:
        return {}
    try:
        from . import connections, i18n
        from .core import load_json
        lang = i18n.language(load_json(paths.P("config.json"), {}))
        keys = [connections._label(k) for k in connections.load_pack()["sources"] if not svc.vault.load(connections.secret_name(k))]
        if not keys:
            return {}
        text = i18n.t("setup.first_search.thin", lang, n=len(answered), names=", ".join(answered) or "-", keys=", ".join(keys), tab=i18n.t("settings.tab.connections", lang))
        return {"text": text, "keys": keys}
    except Exception as e:       # noqa: BLE001 - an extra line is never worth losing the result
        errlog.warn("setup_api._thin_coverage", e, "The program carried on with a default.")
        return {}


def _search_result(b, svc):
    st = load_state()
    started, run_id = st.get("search_started"), st.get("run_id")
    code = b.get("code")
    if isinstance(code, int) and code != 0:
        return fail("first_search", "crashed")
    if run_id and not st.get("first_search_at"):
        import time
        st["first_search_at"] = time.time()      # R39-2: the Make it better card counts its 14 days from the end of the first search, whatever it found (a zero-result screen has no Continue)
        save_state(st)
    run = _read_json("last_run.json")
    run = run if _fresh("last_run.json", started, run_id, run) else {}
    data = _read_results() if run or not run_id else None
    if not run_id and not _fresh("last_results.json", started):
        data = None
    stopped = bool(getattr(svc.runner, "stopped", False)) if svc.runner is not None else False
    if stopped and not run and run_id and _fresh("last_results.json", started):
        data = _read_results()     # a stopped run never wrote its run id: what it did write after it started is kept and shown (S6.8)
    jobs = data.get("jobs", []) if isinstance(data, dict) else (data or [])
    jobs = jobs if isinstance(jobs, list) else []
    read = run.get("adverts_read") or {}
    statuses = [row for row in (run.get("sources") or [])
                if isinstance(row, (tuple, list)) and len(row) == 3 and all(isinstance(part, str) for part in row)]
    answered = sorted({k for k, v in read.items() if v} | failures.answered_sources(statuses))
    problems = {name for name, _ in failures.trouble(statuses)} if statuses else set(_names(run.get("source_problems")))
    failed = sorted(problems - set(answered))
    good = sum(1 for j in jobs if isinstance(j, dict) and j.get("category") in ("Excellent match", "Good match"))
    groups = {label: sum(1 for j in jobs if isinstance(j, dict) and j.get("category") == cat) for cat, label in GROUPS}
    if stopped:
        return {"ok": True, "state": "stopped", "count": len(jobs), "good": good, "answered": answered, "failed": failed}
    if jobs:
        st = load_state()
        if st.get("wizard") and not st.get("had_config"):
            st["done"] = True       # W51: a search that found jobs counts as setup done, so a reload lands on the job list and not on step 5
            st.pop("paused", None)
            save_state(st)
        done = {"ok": True, "state": "complete", "count": len(jobs), "good": good, "groups": {k: v for k, v in groups.items() if v},
                "answered": answered, "failed": failed, "sources_answered": len(answered)}
        thin = _thin_coverage(svc, answered)
        if thin:
            done["thin"] = thin                 # W70: two or fewer sources answered: say so, and which free keys add more
        return done
    thin = _thin_coverage(svc, answered)
    extra = {"thin": thin} if thin else {}
    if not answered:
        code = "sources_failed" if statuses and failed else "no_answer"
        return dict(fail("first_search", code), state="none", count=0, answered=[], failed=failed, **extra)
    read_n = sum(v for v in read.values() if isinstance(v, int))
    if not read_n:
        code = "none_found_partial" if failed else "none_found"
        return dict(fail("first_search", code), state="zero", count=0, answered=answered, failed=failed, next_step="looking_for", **extra)
    in_area = run.get("in_area") or {}
    area_n = sum(v for v in in_area.values() if isinstance(v, int))
    code = "none_fit" if area_n else "none_in_places"
    r = fail("first_search", code + ("_one" if (area_n if area_n else read_n) == 1 else ""), read=read_n, in_area=area_n)      # 1 advert, never "1 adverts"
    r["code"] = code
    return dict(r, state="zero", count=0, answered=answered, failed=failed, next_step="looking_for" if code == "none_fit" else "places", **extra)


# ---- optional extras (after the first result)
def _mail_cfg(b):
    kind = str(b.get("provider") or "")
    if kind not in ("gmail", "imap"):
        raise Plain("mail", "login_refused")
    return {"mail": {"provider": kind, "username": str(b.get("username") or "").strip(), "host": str(b.get("host") or "").strip(),
                     "port": int(b.get("port") or 993), "preset": str(b.get("preset") or "").lower(), "folder": str(b.get("folder") or "INBOX")}}


class _OneSecret:
    def __init__(self, v):
        self.v = v

    def load(self, name):
        return self.v


def _mail_test(b, svc, save=False):
    from . import mail as mailpkg
    from .mail.base import MailError, MissingPart
    raw_pw = str(b.get("password") or "")
    secret = re.sub(r"\s+", "", raw_pw) if str(b.get("provider") or "") == "gmail" else raw_pw.strip()      # an app password has no spaces; another server's password may
    try:
        cfg = _mail_cfg(b)
    except Plain as e:
        return {"ok": False, "code": e.code, "message": e.message, "button": e.button}
    if not cfg["mail"]["username"] or not secret:         # nothing was sent to the provider: say what is missing, not that it refused (R42-1)
        miss = "mail_form_empty" if not cfg["mail"]["username"] and not secret else "mail_no_address" if not cfg["mail"]["username"] else "mail_no_password"
        return dict(fail("mail", miss), code="mail_form_empty")
    try:
        prov = mailpkg.get_provider(cfg, vault=_OneSecret(secret), imap_factory=getattr(svc, "imap_factory", None))
        try:
            ok, lines = prov.test()
        finally:
            prov.close()                                   # never leave a test connection open
    except MissingPart:
        return fail("mail", "missing_part")
    except MailError as e:
        return {"ok": False, "code": "mail", "message": e.message, "button": e.button}
    if not ok:
        return {"ok": False, "code": "mail", "message": " ".join(lines)[:300].replace(secret, "..."), "button": "Test again"}
    if save:
        name = mailpkg.SECRET_NAMES[cfg["mail"]["provider"]]
        got = {}
        bad = _store(svc, secret, cfg["mail"]["username"], name, "the_password_works_but", "password", out=got)
        if bad:
            return bad

        # The job e-mail tracker reads the 'mail' section through jf/mail (job_finder.py). Nothing is written to linkedin.mailbox:
        # reading LinkedIn alert e-mails is a LinkedIn feature and stays off until the person switches it on (D-01).
        _save(svc, lambda c: c.update(mail=cfg["mail"]))
    reply = {"ok": True, "lines": [l.replace(secret, "...") for l in lines], "wired": True}
    if save:
        reply["stored"] = got.get("stored")
    return reply


def _mail_save(b, svc):
    return _mail_test(b, svc, save=True)


def _ms_start(b, svc):
    from .mail import oauth_device
    from .mail.base import MailError
    cid = str(b.get("client_id") or "").strip()
    if not oauth_device.validate_client_id(cid):
        return {"ok": False, "code": "ms_unknown_app", **{k: v for k, v in wizard.failure("mail", "ms_unknown_app").items()}}
    try:
        d = oauth_device.begin(cid, getattr(svc, "ms_app", None))          # msal device flow; the wait runs in a thread
    except MailError as e:
        return {"ok": False, "code": "ms", "message": e.message, "button": e.button}
    return {"ok": True, "user_code": d.get("user_code"), "verification_uri": d.get("verification_uri"),
            "interval": d.get("interval", 5), "expires_in": d.get("expires_in", 900), "steps": list(oauth_device.REGISTRATION_STEPS),
            "warning": oauth_device.REGISTRATION_WARNING}


def _ms_poll(b, svc):
    from .mail import oauth_device
    from .mail.base import MailError
    cid = str(b.get("client_id") or "").strip()
    try:
        done = oauth_device.check(cid)
    except MailError as e:
        return {"ok": False, "code": "ms", "message": e.message, "button": e.button}
    if done is None:
        return {"ok": True, "pending": True}
    # the token is in msal-extensions' encrypted cache (readable by this Windows account only); nothing secret goes to config.json
    _save(svc, lambda c: c.update(mail={"provider": "microsoft", "client_id": cid}))
    return {"ok": True, "pending": False, "wired": True, "message": _note("connected_job_finder_can")}


def _apify_test(b, svc):
    tok = re.sub(r"\s+", "", str(b.get("token") or ""))
    if not tok:
        return _m("paste_the_token_first")
    r = setup_checks.test_apify_token(tok, svc.http)
    if r["ok"]:
        return {"ok": True, "message": wizard.step_copy("linkedin")["found"]}
    m = r["message"]
    code = "offline" if "internet" in m else "no_credit" if "no credit" in m else "busy" if " busy" in m else "trouble" if "unexpected answer" in m else "refused"
    return fail("linkedin", code)


def _apify_save(b, svc):
    """Only after the free test passes AND the plain terms warning was accepted. Switches LinkedIn features on; each paid run still shows its cost and waits for a click."""
    if b.get("terms") is not True:
        return _m("read_the_terms_warning")
    t = _apify_test(b, svc)
    if not t["ok"]:
        return t
    _save(svc, paid_service.invalidate_access)
    tok = re.sub(r"\s+", "", str(b.get("token") or ""))
    got = {}
    bad = _store(svc, tok, "", "JobFinder Apify", "the_token_works_but", "token", out=got)
    if bad:
        return bad

    def mut(c):
        from datetime import datetime
        from jf import paid_rule
        now = datetime.now().isoformat(timespec="seconds")      # S8-02: the terms were accepted and the token tested just now; sites and cap come from the card
        new = paid_rule.after_key_saved(c, now)                  # paid searching is on only if a site is chosen (review 0445, finding 2)
        c.clear()
        c.update(new)
    _save(svc, mut)
    return {"ok": True, "message": _note("saved_nothing_has_run"), "stored": got.get("stored")}


def _paid_get(b, svc):
    """S8-02: the paid set-up as saved: the sites chosen, the cap for one click, and whether it is finished."""
    from jf import paid_rule
    raw = _saved_cfg(svc)
    cfg = paid_rule.fold(raw)          # SOURCES-TAB: one rule; an old file with the Scoring switch off reads as nothing chosen
    if cfg != raw and isinstance(raw.get("paid"), dict):         # written once, so no other writer can revive ticks the screen shows as off (review 0445, finding 2)
        _save(svc, lambda c: c.update(paid_rule.fold(c)))
    p = cfg.get("paid") if isinstance(cfg.get("paid"), dict) else {}
    cap = p.get("cap")
    return {"ok": True, "available_sites": list(paid_rule.SITES), "sites": [x for x in (p.get("sites") or []) if x in paid_rule.SITES] if isinstance(p.get("sites"), list) else [],
            "cap": cap if isinstance(cap, (int, float)) and not isinstance(cap, bool) else 0.5,
            "key": _apify_key_stored(svc), "token": bool(p.get("token_ok_at")) or _apify_key_stored(svc), "terms": bool(p.get("terms_accepted_at")),
            "done": bool(p.get("sites")) and bool(p.get("terms_accepted_at")) and (bool(p.get("token_ok_at")) or _apify_key_stored(svc))}


def _apify_key_stored(svc):
    """AZ-S-G4: a key saved on Settings > Connections is in the vault under the same name as one saved in setup, so it counts as the key of the paid set-up (the card had said Connected
    while the paid boxes said Save your Apify key first)."""
    try:
        return bool(svc.vault.load("JobFinder Apify"))
    except Exception as e:            # noqa: BLE001 - an unreadable vault: the boxes stay locked and the card says so
        errlog.warn("setup_api._apify_key_stored", e, "The program carried on with a default.")
        return False


def _paid_terms(b, svc):
    """The one tick of the paid set-up for a key saved on Connections: 'I understand this uses a paid service.' Needs a stored key; records the time like the setup does."""
    if b.get("accept") is not True:
        return _m("read_the_terms_warning")
    if not _apify_key_stored(svc):
        return {"ok": False, "error": "paid_needs_token"}
    from datetime import datetime
    now = datetime.now().isoformat(timespec="seconds")
    _save(svc, lambda c: c.update(paid=dict(c.get("paid") or {}, terms_accepted_at=now, token_ok_at=(c.get("paid") or {}).get("token_ok_at") or now)))
    return {"ok": True}


def _paid_save(b, svc):
    """S8-02: which sites may be searched for money, and the most one click may cost ($0.05 to $5, default $0.50). Needs the terms accepted and the token tested (the Apify card)."""
    cfg = _saved_cfg(svc)
    p = cfg.get("paid") if isinstance(cfg.get("paid"), dict) else {}
    from jf import paid_rule

    checked = p.get("token_ok_at")
    if not (p.get("terms_accepted_at") and (checked or _apify_key_stored(svc))):
        return {"ok": False, "error": "paid_needs_token"}
    sites = [x for x in (b.get("sites") or []) if x in paid_rule.SITES] if isinstance(b.get("sites"), list) else []
    cap = b.get("cap", 0.5)
    if isinstance(cap, bool) or not isinstance(cap, (int, float)) or not (0.05 <= cap <= 5):
        return {"ok": False, "error": "paid_cap_range"}
    from datetime import datetime
    from jf.linkedin_search import DEFAULTS, cap_problem

    def mut(c):
        new = paid_rule.choose(c, sites)
        c["paid"] = dict(new["paid"], cap=float(cap), token_ok_at=checked or datetime.now().isoformat(timespec="seconds"))
        c["linkedin_search"] = new["linkedin_search"]
        if cap_problem(c):
            c["linkedin_search"]["max_spend_usd_per_run"] = min(float(cap), DEFAULTS["max_spend_usd_per_run"])
    _save(svc, mut)
    return {"ok": True, "sites": sites, "cap": float(cap)}


def _linkedin_state(svc):
    cfg = _saved_cfg(svc)
    from jf import paid_rule
    cfg = paid_rule.fold(cfg)
    return bool((cfg.get("features") or {}).get("linkedin")), bool((cfg.get("linkedin_search") or {}).get("paid_runs"))


def _linkedin_get(b, svc):
    """Settings > Connections (S63 E5): is LinkedIn features on, and are paid runs on. Reads only."""
    on, paid = _linkedin_state(svc)
    return {"ok": True, "on": on, "paid": paid}


def _linkedin_on(b, svc):
    """The switch on. Paid runs stay as they were (the Apify token step turns those on); `paid_runs` is only for Undo of an Off that had turned them off."""
    def mut(c):
        from jf import paid_rule
        want = bool(b.get("paid_runs")) if "paid_runs" in b else bool((paid_rule.fold(c).get("linkedin_search") or {}).get("paid_runs"))
        new, _ = paid_rule.switch(c, want)                       # Undo of an Off brings the ticks back; with none chosen it stays off
        new["features"] = dict(new.get("features") or {}, linkedin=True)
        c.clear()
        c.update(new)
    _save(svc, mut)
    on, paid = _linkedin_state(svc)
    return {"ok": True, "on": on, "paid": paid}


def _linkedin_off(b, svc):
    was_on, was_paid = _linkedin_state(svc)
    def mut(c):
        from jf import paid_rule
        new, _ = paid_rule.switch(c, False)                      # the ticks are kept aside, so Undo can bring them back
        new["features"] = dict(new.get("features") or {}, linkedin=False)
        c.clear()
        c.update(new)
    _save(svc, mut)
    return {"ok": True, "was": {"on": was_on, "paid": was_paid}}


def _progress(b, svc):
    """Remember where the wizard is (page reloads) and which steps were done or skipped."""
    st = load_state()
    if st.get("paused"):
        return {"ok": True}           # an earlier step request must not replace the explicit leave checkpoint
    if "wizard" not in st:        # the first move: remember whether this profile already existed (then the wizard never takes it over)
        st["had_config"] = paths.P("config.json").is_file() or paths.P("report.html").is_file()
    st["wizard"] = b.get("wizard") if isinstance(b.get("wizard"), dict) else st.get("wizard")
    if b.get("done") is True:
        st["done"] = True
        _cfg(svc)                 # leaving early still leaves a profile the program can run with
    save_state(st)
    return {"ok": True}


# ONBOARD (owner, 30 Nov 2026): two ways in. 'free' (the default: someone from GitHub, no Apify account) is the wizard as it was;
# 'apify' (someone from the Apify Store) puts the paid-boards step (the 'linkedin' step) right after welcome. The first search is free on
# both. The choice is kept at the top of state/setup.json ('start_path'), never in 'wizard', which the page's progress call replaces.
START_PATHS = {"free": tuple(REQUIRED), "apify": ("linkedin",) + tuple(REQUIRED)}


def start_path():
    p = load_state().get("start_path")
    return p if isinstance(p, str) and p in START_PATHS else "free"


def _wizard_path(b, svc):
    """POST wizard/path {path: free | apify} -> {ok, path, required}. Anything else is refused and changes nothing. Only the word is kept."""
    p = b.get("path")
    if not (isinstance(p, str) and p in START_PATHS):
        return _m("choose_free_or_apify")
    st = load_state()
    st["start_path"] = p
    save_state(st)
    if p == "free" and b.get("switch_off_paid") is True:       # 'Continue with free sources' after a key was saved: paid searches go back off (the key itself stays stored)
        was_on, was_paid = _linkedin_state(svc)
        if was_on or was_paid:
            _linkedin_off({}, svc)
    return {"ok": True, "path": p, "required": list(START_PATHS[p])}


def _intent_question(b, svc):
    """INTENT-01: the question 'What move are you looking for?' with its five choices in the profile's language (catalogue rows intent.*);
    'lang' (a catalogue name such as sv-SE) asks for another."""
    from . import i18n
    from .core import load_json
    lang = str((b or {}).get("lang") or "") or i18n.language(load_json(paths.P("config.json"), {}))
    return dict(intent.question(lang), ok=True)


ROUTES = {"wizard/path": _wizard_path, "language": _language,"roles/suggest": _roles_suggest, "intent/question": _intent_question, "occupations/save": _occupations_save, "folders/get": _folders_get, "folders/save": _folders_save,"places/typeahead": _places_typeahead, "roles/typeahead": _roles_typeahead, "roles/synonyms": _roles_synonyms, "looking_for/preview": _looking_preview,"consent/grant": _consent_grant, "copy": _copy, "cv": _cv, "cv_name": _cv_name, "cv/no_cv": _cv_no_cv, "places": _places, "places/saved": _places_saved, "looking_for": _looking_for, "ai/check": _ai_check,
          "ai/install": _ai_install, "ai/install_status": _ai_install_status, "ai/mode": _ai_mode, "ai/key_test": _ai_key_test, "ai/key_save": _ai_key_save,
          "search/start": _search_start, "search/status": _search_status, "search/result": _search_result, "search/stop": _search_stop, "search/leave": _leave_setup, "search/see": _finish,
          "wizard/resume": _resume_setup, "cv/no_cv/saved": _cv_no_cv_saved,
          "mail/test": _mail_test, "mail/save": _mail_save, "mail/ms_start": _ms_start, "mail/ms_poll": _ms_poll,
          "apify/test": _apify_test, "apify/save": _apify_save, "paid/get": _paid_get, "paid/terms": _paid_terms, "paid/save": _paid_save, "linkedin/off": _linkedin_off, "linkedin/get": _linkedin_get, "linkedin/on": _linkedin_on, "progress": _progress}


from . import ai_wizard          # noqa: E402  (the cloud-AI wizard's routes: S34)
ROUTES.update(ai_wizard.ROUTES)
from . import ai_paste           # noqa: E402  (AI.1 / S81: my own Claude or ChatGPT app by copy and paste)
ROUTES.update(ai_paste.ROUTES)
from . import connections        # noqa: E402  (source-key wizard, Disconnect with Undo, keys out of config.json: S36, S65)
ROUTES.update(connections.ROUTES)
from . import contacts_wizard   # noqa: E402  (the wizard's LinkedIn contacts step: ONBOARD, 30 Nov 2026)
ROUTES.update(contacts_wizard.ROUTES)
from . import nope_wizard   # noqa: E402  (the wizard step What decides a no: ONBOARD3, 30 Nov 2026)
ROUTES.update(nope_wizard.ROUTES)
from . import languages_wizard   # noqa: E402  (the wizard step Languages you speak: ONBOARD3, 30 Nov 2026)
ROUTES.update(languages_wizard.ROUTES)
from . import paid_service   # noqa: E402  (Job Finder's own paid search in the Apify step: ONBOARD2, 30 Nov 2026)
ROUTES.update(paid_service.ROUTES)
from . import setup_steps    # noqa: E402  (the step list and Step n of N: ONBOARD2, 30 Nov 2026)
ROUTES.update(setup_steps.ROUTES)
from . import daily_search   # noqa: E402  (the 'Search for me every day' card: ONBOARD2, 30 Nov 2026)
ROUTES.update(daily_search.ROUTES)
from . import better_card        # noqa: E402  (the first-day guide card: S7)
ROUTES.update(better_card.ROUTES)
from . import advert_check       # noqa: E402  (the saved-job "still open" check: BM.10, S25.4)
ROUTES.update(advert_check.ROUTES)
from . import source_coverage    # noqa: E402  (which sources cover the places in the profile: BM.8)
ROUTES.update(source_coverage.ROUTES)
from . import paid_actors            # noqa: E402  (one tested paid actor per board, price shown: S78)
ROUTES.update(paid_actors.ROUTES)
from . import feeds_api           # noqa: E402  (the official-feeds screen and its switch: P4.2, WIRE.4, S75)
ROUTES.update(feeds_api.ROUTES)
from . import export_gate         # noqa: E402  (Check before sending and the applicant-system read-back: BM.2, P5.5, BM.3)
ROUTES.update(export_gate.ROUTES)
from .data import routes as data_routes    # noqa: E402  (Your data: restore, Trash, Settings history, Delete all my data, Undo upgrade, Back up now)
ROUTES.update(data_routes.ROUTES)
from .data import tracker_routes as data_tracker_routes    # noqa: E402  (Follow up board and Prepare: BM.1, S68)
ROUTES.update(data_tracker_routes.ROUTES)
ROUTES["credits"] = _credits


def _in_profile_language(answer):
    """The sentences of an answer in the language of the profile (F3, jf/server_words.py); English, no profile or no row: the answer as it is. Reads config.json, never creates it."""
    try:
        from . import i18n, server_words
        from .core import load_json
        lang = i18n.language(load_json(paths.P("config.json"), {}))
        return server_words.localise(answer, lang) if lang != i18n.REFERENCE else answer
    except Exception as e:       # noqa: BLE001 - never lose the answer for its words
        errlog.warn("setup_api._in_profile_language", e, "The program carried on with a default.")
        return answer


def handle(path, body, svc=None):
    """-> (http status, dict). `path` is the part after /api/setup/. Unknown paths 404; a fault becomes a plain 500-style answer."""
    code, answer = _handle(path, body, svc)
    return code, _in_profile_language(answer)


def _handle(path, body, svc=None):
    fn = ROUTES.get(path.strip("/"))
    if fn is None:
        return 404, {"ok": False, "message": "not found"}
    svc = svc or Services()
    try:
        return 200, fn(body if isinstance(body, dict) else {}, svc)
    except Plain as e:
        return 200, {"ok": False, "code": e.code, "message": e.message, "button": e.button}
    except ImportError as e:                    # a Python part that Install.bat should have installed is missing (R45-6): say so on this card only
        errlog.record(f"setup wizard, {path}", e)
        return 200, {"ok": False, "code": "missing_part", "button": "Run Install.bat",
                     "message": f"This step needs a part that is not installed ({getattr(e, 'name', None) or 'a Python module'}). Close Job Finder and run Install.bat again."}
    except Exception as e:                      # noqa: BLE001 - the page gets a plain sentence, the detail goes to errors.log
        errlog.record(f"setup wizard, {path}", e)
        return 200, fail("ai", "fault")                 # the generic 'something went wrong' wording lives in the copy file
