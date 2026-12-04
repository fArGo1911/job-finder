"""Logic and endpoints for the connection wizards that need no screen of their own: a free job-source key (specs/S36), disconnecting
with a 10-second Undo (S65, D-20), and moving old plain-text keys out of config.json (DATA-MODELS S1). The page only draws these answers.

Rules (S36.2, S36.3, D-26, D-29):
- a key is tested first with ONE free request to a host named in packs/source_keys.json; nothing about the person is sent;
- it is stored (Windows Credential Manager through jf.profile.secrets_store, read back) ONLY after a passing test, and never in config.json,
  a reply to the page, a log or a backup; config.json only names the entry ('sources.<k>.secret');
- Disconnect keeps the secret in this program's MEMORY for 10 seconds so Undo can put it back; after that it is gone;
- no source name is in this file: labels come from packs/sources.json, test requests from packs/source_keys.json.
Routes (added to jf.setup_api.ROUTES): connections/sources, connections/source_test, connections/source_save, connections/disconnect,
connections/undo, connections/move_keys."""
import base64
import json
import re
import secrets as _tok
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlparse

from jf.core import paths
from jf.core import safefile
from jf.profile import config_secrets, secrets_store
from jf.core import errlog

UNDO_SECONDS = 10
PLAIN_FIELDS = ("api_key", "app_id", "app_key")
_PACKS = Path(__file__).resolve().parent.parent / "packs"
_HELD = {}                      # undo token -> what is needed to put things back (secrets live here, in memory only)
_LOCK = threading.Lock()
clock = time.monotonic          # tests replace it


def load_pack():
    with open(_PACKS / "source_keys.json", encoding="utf-8") as f:
        return json.load(f)


def msg(key, **fill):
    return load_pack()["messages"][key].format(**fill)


def _label(source):
    try:
        with open(_PACKS / "sources.json", encoding="utf-8") as f:
            for s in json.load(f)["sources"]:
                if s.get("key") == source:
                    return s.get("label") or source
    except (OSError, ValueError, KeyError):
        pass
    return (load_pack()["sources"].get(source) or {}).get("name", source)


def _entry(source):
    return load_pack()["sources"].get(str(source or ""))


def secret_name(source):
    return "JobFinder " + _entry(source)["name"]


def _fail(code, **fill):
    return {"ok": False, "code": code, "message": msg(code, **fill), "_key": code, "_fill": fill}


def _ok(key, **extra):
    """An answer that carries its sentence's catalogue key and fill so the route can say it in the language in force (English text stays the fallback)."""
    fill = {k: v for k, v in extra.pop("fill", {}).items()}
    return dict({"ok": True, "message": msg(key, **fill), "_key": key, "_fill": fill}, **extra)


def _say(key, lang, fill=None):
    """The catalogue sentence conn.msg.<key> in `lang` (literal keys, so the wording standard sees every row is used)."""
    from . import i18n
    fill = {k: str(v) for k, v in (fill or {}).items()}
    return {
        "paste_first": lambda: i18n.t("conn.msg.paste_first", lang, **fill),
        "too_short": lambda: i18n.t("conn.msg.too_short", lang, **fill),
        "unknown_source": lambda: i18n.t("conn.msg.unknown_source", lang, **fill),
        "refused": lambda: i18n.t("conn.msg.refused", lang, **fill),
        "busy": lambda: i18n.t("conn.msg.busy", lang, **fill),
        "no_credit": lambda: i18n.t("conn.msg.no_credit", lang, **fill),
        "offline": lambda: i18n.t("conn.msg.offline", lang, **fill),
        "vault": lambda: i18n.t("conn.msg.vault", lang, **fill),
        "tested_ok": lambda: i18n.t("conn.msg.tested_ok", lang, **fill),
        "connected": lambda: i18n.t("conn.msg.connected", lang, **fill),
        "disconnected": lambda: i18n.t("conn.msg.disconnected", lang, **fill),
        "mail_disconnected": lambda: i18n.t("conn.msg.mail_disconnected", lang, **fill),
        "undone": lambda: i18n.t("conn.msg.undone", lang, **fill),
        "undo_expired": lambda: i18n.t("conn.msg.undo_expired", lang, **fill),
        "moved": lambda: i18n.t("conn.msg.moved", lang, **fill),
        "move_failed": lambda: i18n.t("conn.msg.move_failed", lang, **fill),
        "kept_stored": lambda: i18n.t("conn.msg.kept_stored", lang, **fill),
        "backup_note": lambda: i18n.t("conn.msg.backup_note", lang, **fill),
    }[key]()


def _loc(svc, answer):
    """Say the answer's sentence in the language of the profile (catalogue rows conn.msg.<key>), then drop the plumbing. English is the pack's text, unchanged."""
    if not isinstance(answer, dict):
        return answer
    key, fill, parts = answer.pop("_key", None), answer.pop("_fill", None) or {}, answer.pop("_parts", None)
    if key:
        try:
            from . import i18n, setup_api
            lang = i18n.language(setup_api._cfg(svc))
            if lang != i18n.REFERENCE:
                if parts:       # the short boxes, each said in the language (labels are the pack's own words)
                    fill = dict(fill, what=i18n.t("conn.msg.short_and", lang).join(i18n.t("conn.msg.short_part", lang, label=lab, n=n) for lab, n in parts))
                answer["message"] = _say(key, lang, fill)
        except Exception as e:       # noqa: BLE001 - never lose the English sentence
            errlog.warn("connections._loc", e, "The program carried on with a default.")
            pass
    return answer


def _clean(values, entry):
    return {f["id"]: re.sub(r"\s+", "", str((values or {}).get(f["id"]) or "")) for f in entry["fields"]}


def _check_values(source, entry, vals):
    for f in entry["fields"]:
        if not vals[f["id"]]:
            return _fail("paste_first")
    parts = [(f["label"], len(vals[f["id"]])) for f in entry["fields"] if len(vals[f["id"]]) < int(f.get("min_len") or 1)]      # R48-6: every short box is named, not only the first
    if parts:
        a = _fail("too_short", source=_label(source), what=" and ".join(f"the {lab} ({n} characters)" for lab, n in parts))
        a["_parts"] = parts
        return a
    return None


# ------------------------------------------------------------------------------------------------ the free test
def real_http(method, url, headers, body):
    import requests
    from . import polite
    r = requests.request(method, url, headers=dict({"User-Agent": polite.USER_AGENT}, **(headers or {})), json=body, timeout=20)
    return r.status_code, r.text


def test_source_key(source, values, http=None):
    """ONE free request. -> {ok: True} or {ok: False, code, message}. The message never contains the key."""
    entry = _entry(source)
    if not entry:
        return _fail("unknown_source")
    vals = _clean(values, entry)
    bad = _check_values(source, entry, vals)
    if bad:
        return bad
    t = entry["test"]
    safe = {k: quote(v, safe="") for k, v in vals.items()}
    url = t["url"].format(**safe)
    if urlparse(url).hostname not in entry["hosts"]:
        return _fail("unknown_source")                              # a pack that names another host is refused, not followed
    headers = {}
    if t.get("basic_auth_user"):
        user = t["basic_auth_user"].format(**vals)
        headers["Authorization"] = "Basic " + base64.b64encode((user + ":").encode("utf-8")).decode("ascii")
    from jf.core import outbound
    outbound.log_event("Key test: " + _label(source), url, "key test")          # audit 11 M8: the request goes to the job site named in the address
    try:
        status, _ = (http or real_http)(t["method"], url, headers, t.get("json"))
    except OSError:
        return _fail("offline")
    if status in t["ok"]:
        return _ok("tested_ok")
    if status in t["refused"]:
        return _fail("refused", source=_label(source))
    if status == 402:                                                # R48-7: a code that will not clear by waiting
        return _fail("no_credit", source=_label(source), status=status)
    return _fail("busy", source=_label(source), status=status)


def joined(source, values):
    entry = _entry(source)
    vals = _clean(values, entry)
    return (entry.get("joined") or "").join(vals[f["id"]] for f in entry["fields"])


# ------------------------------------------------------------------------------------------------ undo bookkeeping
def _hold(entry):
    token = _tok.token_hex(8)
    entry["until"] = clock() + UNDO_SECONDS
    with _LOCK:
        _purge()
        _HELD[token] = entry
    t = threading.Timer(UNDO_SECONDS + 1, _expire, [token])
    t.daemon = True
    t.start()
    return token


def hold_gmail_key(secret, user=""):
    """R96-8: the app password of the Gmail card, held in memory for the Undo window after Remove it; the token is all the page gets. -> token."""
    return _hold({"kind": "gmail_key", "secret": secret, "user": user, "name": "", "source": ""})


def _expire(token):
    with _LOCK:
        _HELD.pop(token, None)                                       # the held secret is dropped from memory


def _keep(token, entry, answer):
    """An Undo whose restore failed keeps its held secret, so pressing Undo again can still work inside the window."""
    with _LOCK:
        _HELD[token] = entry
    return answer


def _purge():
    for k in [k for k, e in _HELD.items() if e["until"] < clock()]:
        _HELD.pop(k, None)


def _src_cfg(cfg, source):
    return json.loads(json.dumps((cfg.get("sources") or {}).get(source)))


def _set_src(cfg, source, value):
    cfg.setdefault("sources", {})
    if value is None:
        cfg["sources"].pop(source, None)
    else:
        cfg["sources"][source] = value


# ------------------------------------------------------------------------------------------------ routes
def sources(b, svc):
    """The sources that need a key, for the picker and for the Connections list: connected = a secret is stored."""
    from . import setup_api
    cfg = setup_api._cfg(svc)
    out = []
    for k, e in load_pack()["sources"].items():
        out.append({"id": k, "label": _label(k), "fields": [{"id": f["id"], "label": f["label"]} for f in e["fields"]],
                    "get_key_url": e["get_key_url"], "connected": bool(svc.vault.load(secret_name(k))),
                    "enabled": bool(((cfg.get("sources") or {}).get(k) or {}).get("enabled"))})
    out_ = {"ok": True, "sources": out}
    note = mail_password_notice(cfg, svc)
    if note:
        out_["notice"] = note
    return out_


def mail_password_notice(cfg, svc=None):
    """The one-time sentence for an app password that was typed into config.json: moved to the vault (R96-6), or, when the vault would not take it and it is
    still there, the old sentence (it is not read any more); '' when none or already told (R-04)."""
    from . import i18n
    from jf.profile import state as pstate
    flags = pstate.load_state("notices", {})
    text = config_secrets.moved_notice(flags, i18n.language(cfg)) or (config_secrets.mail_notice(cfg, i18n.language(cfg), flags) if config_secrets.inline_mail_password(cfg) else "")
    if text:
        try:
            pstate.save_state("notices", flags)
        except OSError:
            pass
    return text


def migrate_on_start(vault=None, cfg_path=None):
    """Move plain-text job-site keys (Reed, Jooble, Adzuna) from config.json into the vault once, when Job Finder starts. Never raises.
    -> the move_keys_out report (empty when there was nothing to move)."""
    report, now = [], datetime.now()
    try:
        report = move_keys_out(cfg_path, vault, now)
    except Exception as e:                                                # noqa: BLE001  (start-up must never fail because of a key)
        errlog.warn("connections.migrate_on_start", e, "The program carried on with a default.")
        report = []
    try:
        if move_mail_password_out(cfg_path, vault, now) == "moved":      # R96-6: said once, on Settings > Connections
            from jf.profile import state as pstate
            flags = pstate.load_state("notices", {})
            flags["mail_pw_moved"], flags["mail_pw_moved_told"] = True, False
            pstate.save_state("notices", flags)
    except Exception as e:                                                # noqa: BLE001
        errlog.warn("connections.migrate_on_start", e, "The program carried on with a default.")
        pass
    return report


def move_mail_password_out(cfg_path=None, vault=None, now=None):
    """Keep the saved mail password or import the legacy one into an empty vault entry, then clear the inline copies."""
    path = Path(cfg_path) if cfg_path else paths.P("config.json")
    if not path.is_file():
        return ""
    with safefile.locked(path):
        try:
            cfg = json.loads(safefile._read_retry(path))
        except (OSError, ValueError):
            return ""
        if not config_secrets.inline_mail_password(cfg):
            return ""
        from . import mail as mailpkg
        mail = cfg.get("mail") if isinstance(cfg.get("mail"), dict) else {}
        linkedin = cfg.get("linkedin") or {}
        mb = linkedin["mailbox"] if isinstance(linkedin.get("mailbox"), dict) else {}
        eff = mailpkg.mail_settings(cfg) or {}
        pw = str(mail.get("app_password") or mb.get("app_password") or "")
        name = eff.get("secret_name") or mailpkg.SECRET_NAMES.get(eff.get("provider"), "JobFinder Mail")
        user = str(eff.get("username") or mail.get("username") or mb.get("username") or "")
        stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
        copy = path.with_name(f"config.backup-{stamp}-before-keys-moved.json")
        if not copy.exists():
            config_secrets.copy_redacted(path, copy)
        outcome = secrets_store.save_if_empty(pw, user, name, backend=vault, profile=path.parent)
        if outcome not in ("moved", "kept"):
            return "failed"
        mail.pop("app_password", None)
        mb.pop("app_password", None)
        safefile.write_atomic(path, json.dumps(cfg, indent=2, ensure_ascii=False))
        return outcome


def source_test(b, svc):
    return _loc(svc, test_source_key(b.get("source"), b.get("values"), getattr(svc, "http", None)))


def source_save(b, svc):
    """Test first; store only after a pass (and a read-back); then name it in config.json and switch the source on."""
    from . import setup_api
    source = b.get("source")
    t = test_source_key(source, b.get("values"), getattr(svc, "http", None))
    if not t["ok"]:
        return _loc(svc, t)
    name = secret_name(source)
    old_secret = svc.vault.load(name)
    if not svc.vault.save(joined(source, b.get("values")), "", name):
        return _loc(svc, _fail("vault"))
    before = _src_cfg(setup_api._cfg(svc), source)

    def mut(c):
        s = dict((c.get("sources") or {}).get(source) or {})
        for k in PLAIN_FIELDS:
            s.pop(k, None)
        s.update(secret=name, enabled=True)
        _set_src(c, source, s)
    setup_api._save(svc, mut)
    token = _hold({"kind": "connect", "source": source, "name": name, "cfg_before": before, "old_secret": old_secret})
    return _loc(svc, _ok("connected", fill={"source": _label(source)}, undo=token, undo_seconds=UNDO_SECONDS))


def disconnect(b, svc):
    """Remove the connection now; keep the secret in memory for UNDO_SECONDS. kind: 'source' (id) or 'mail'."""
    from . import mail as mailpkg, setup_api
    from .mail import oauth_device
    cfg = setup_api._cfg(svc)
    kind = str(b.get("kind") or "")
    if kind == "source":
        source = b.get("id")
        if not _entry(source):
            return _loc(svc, _fail("unknown_source"))
        name = secret_name(source)
        held = {"kind": "disconnect", "name": name, "secret": svc.vault.load(name), "user": "", "cfg_before": _src_cfg(cfg, source),
                "source": source}

        def mut(c):
            s = dict((c.get("sources") or {}).get(source) or {})
            s["enabled"] = False
            s.pop("secret", None)
            _set_src(c, source, s)
        setup_api._save(svc, mut)                                  # config first: if this fails the key is still in place
        svc.vault.delete(name)
        key, fill = "disconnected", {"source": _label(source)}
    elif kind == "mail":
        m = dict(mailpkg.mail_settings(cfg) or {})                  # the 'mail' section, or the older linkedin.mailbox mapped to it
        inline_mail = config_secrets.redacted(cfg.get("mail")) if "mail" in cfg else None      # Undo never writes a password back into the file (R-04)
        inline_old = config_secrets.redacted((cfg.get("linkedin") or {}).get("mailbox"))
        held = {"kind": "disconnect_mail", "mail": m, "name": "", "secret": "", "user": m.get("username", ""), "file": None,
                "cfg_mail": inline_mail, "cfg_old": inline_old}
        if m.get("provider") == "microsoft":
            try:
                held["file"] = oauth_device.cache_path().read_bytes()          # DPAPI-encrypted bytes, held for the Undo window only
            except OSError:
                held["file"] = None
        else:
            held["name"] = m.get("secret_name") or mailpkg.SECRET_NAMES.get(m.get("provider"), "JobFinder Mail")
            held["secret"] = svc.vault.load(held["name"])

        def off(c):
            c["mail"] = {"provider": "none"}
            mb = (c.get("linkedin") or {}).get("mailbox")
            if isinstance(mb, dict):
                mb.pop("app_password", None)                       # an app password typed into the old section goes too
        setup_api._save(svc, off)                                  # config first: if this fails nothing was removed
        if m.get("provider") == "microsoft":
            oauth_device.sign_out(m.get("client_id", ""), getattr(svc, "ms_app", None))
        else:
            svc.vault.delete(held["name"])
        key, fill = "mail_disconnected", {}
    else:
        return _loc(svc, _fail("unknown_source"))
    return _loc(svc, _ok(key, fill=fill, undo=_hold(held), undo_seconds=UNDO_SECONDS))


def undo(b, svc):
    from . import setup_api
    from .mail import oauth_device
    token = str(b.get("undo") or "")
    with _LOCK:
        _purge()
        e = _HELD.pop(token, None)
    if e is None:
        return _loc(svc, _fail("undo_expired"))
    if e["kind"] == "gmail_key":                                    # the Gmail card's Remove it: the password goes back into the vault, never into config.json
        from jf.profile import vault as _gv
        if _gv.save_outcome(e["secret"], e["user"]) not in ("saved", "replaced"):
            return _keep(token, e, _loc(svc, _fail("vault")))
        return _loc(svc, _ok("undone"))
    if e["kind"] == "connect":                                      # take the connection back out
        if e["old_secret"]:
            svc.vault.save(e["old_secret"], "", e["name"])
        else:
            svc.vault.delete(e["name"])
        setup_api._save(svc, lambda c: _set_src(c, e["source"], e["cfg_before"]))
        return _loc(svc, _ok("disconnected", fill={"source": _label(e["source"])}))
    if e["kind"] == "disconnect":
        if e["secret"] and not svc.vault.save(e["secret"], e["user"], e["name"]):
            return _keep(token, e, _loc(svc, _fail("vault")))
        setup_api._save(svc, lambda c: _set_src(c, e["source"], e["cfg_before"]))
        return _loc(svc, _ok("undone"))
    if e.get("file"):
        p = oauth_device.cache_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(e["file"])
    elif e["secret"] and not svc.vault.save(e["secret"], e["user"], e["name"]):
        return _keep(token, e, _loc(svc, _fail("vault")))
    def back(c):
        if e.get("cfg_mail") is None:
            c.pop("mail", None)
        else:
            c["mail"] = e["cfg_mail"]
        if e.get("cfg_old") is not None:
            c.setdefault("linkedin", {})["mailbox"] = e["cfg_old"]
    setup_api._save(svc, back)
    return _loc(svc, _ok("undone"))


# ------------------------------------------------------------------------------------------------ keys out of config.json (S1)
def move_keys_out(cfg_path=None, vault=None, now=None):
    """Move every plain-text source key from config.json into the vault. Runs only when the person asks. One dated backup of the file
    first (only if there is a key to move); each key is saved, READ BACK and compared before it leaves the file; on any failure the file
    keeps that key. -> list of {source, moved, message}. `vault`: anything with save/load (default jf.profile.secrets_store)."""
    path = Path(cfg_path) if cfg_path else paths.P("config.json")
    vault = vault or secrets_store
    try:
        cfg = json.loads(safefile._read_retry(path))      # tried again while another request replaces it (a refused read skipped the work silently)
    except (OSError, ValueError):
        return []
    todo = {k: v for k, v in (cfg.get("sources") or {}).items()
            if isinstance(v, dict) and _entry(k) and any(v.get(f) for f in PLAIN_FIELDS)}
    if not todo:
        return []
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    config_secrets.copy_redacted(path, path.with_name(f"config.backup-{stamp}-before-keys-moved.json"))      # the safety copy holds no key (R-04)
    report = []
    for source, s in todo.items():
        entry = _entry(source)
        vals = {f["id"]: str(s.get(f["id"]) or "") for f in entry["fields"]}
        name = secret_name(source)
        stored = ""
        try:
            stored = vault.load(name) or ""
        except Exception:                                            # noqa: BLE001  # deliberate: an unreadable store counts as "nothing stored there"
            pass
        if stored and stored != joined(source, vals):                # audit 11 L8: a key the person tested and stored is never replaced by an old one from the file
            for f in PLAIN_FIELDS:
                s.pop(f, None)
            s["secret"] = name
            report.append({"source": source, "moved": False, "kept_stored": True, "message": msg("kept_stored", source=_label(source))})
            continue
        if not all(vals.values()) or not vault.save(joined(source, vals), "", name) or vault.load(name) != joined(source, vals):
            report.append({"source": source, "moved": False, "message": msg("move_failed", source=_label(source))})
            continue
        for f in PLAIN_FIELDS:
            s.pop(f, None)
        s["secret"] = name
        report.append({"source": source, "moved": True, "message": msg("moved", source=_label(source))})
    safefile.write_atomic(path, json.dumps(cfg, indent=2, ensure_ascii=False))
    return report


def move_keys(b, svc):
    from . import i18n, setup_api
    r = move_keys_out(None, svc.vault)
    lang = i18n.language(setup_api._cfg(svc))
    if lang != i18n.REFERENCE:
        for x in r:
            x["message"] = _say("moved" if x["moved"] else ("kept_stored" if x.get("kept_stored") else "move_failed"), lang, {"source": _label(x["source"])})
    return {"ok": all(x["moved"] or x.get("kept_stored") for x in r), "moved": r, "note": (msg("backup_note") if lang == i18n.REFERENCE else _say("backup_note", lang)) if r else ""}


def resolve_keys(cfg, vault=None):
    """A copy of cfg['sources'] with each source's key fields filled in from the vault (for the search run; never written back)."""
    vault = vault or secrets_store
    out = json.loads(json.dumps(cfg.get("sources") or {}))
    for k, s in out.items():
        entry = _entry(k)
        if not (entry and isinstance(s, dict) and s.get("secret")):
            continue
        value = vault.load(s["secret"])
        parts = value.split(entry.get("joined") or "\0", len(entry["fields"]) - 1) if value else []
        if len(parts) == len(entry["fields"]):
            s.update({f["id"]: p for f, p in zip(entry["fields"], parts)})
    return out


ROUTES = {"connections/sources": sources, "connections/source_test": source_test, "connections/source_save": source_save,
          "connections/disconnect": disconnect, "connections/undo": undo, "connections/move_keys": move_keys}
