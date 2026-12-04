"""Job Finder's own paid search in the setup wizard (ONBOARD2, 30 Nov 2026): the person's own Apify account either can or cannot start it yet.

Routes (added to jf.setup_api.ROUTES):
  paid_service/get    {}              -> {ok, id, use, state, checked_at, skipped, words}
  paid_service/check  {}              -> same, after the FREE check: GET /v2/users/me (does the key work) and GET /v2/acts/<id> (can this account see the service).
                                         200 = ready; 404 or 403 = not open to Apify accounts yet. A run is never started: a run is a paid event.
  paid_service/choose {use: service | tools} -> same; 'service' only while the last check said ready
  paid_service/skip   {}              -> {ok}  (the person goes on with free sources; Health keeps a visible reminder)
The key is read from the vault (name "JobFinder Apify") inside the route and is never echoed, logged or put in a message. The words are packs/wizard_copy.json
block 'paid_service' (the wizard step and Settings say the same thing). The service's id lives in packs/paid_service.json, one place."""
import json
import re
from datetime import datetime
from pathlib import Path

from jf.core import errlog

VAULT_NAME = "JobFinder Apify"
STATES = ("not_checked", "ready", "not_open", "key_missing", "refused", "offline", "busy")


def _setup():
    from jf import setup_api          # imported when used: setup_api imports this module for its routes
    return setup_api


def service():
    """The private service and its pinned build, or empty when the local definition cannot be used."""
    try:
        d = json.loads((Path(__file__).resolve().parent.parent / "packs" / "paid_service.json").read_text(encoding="utf-8-sig"))
        if not isinstance(d, dict) or not re.fullmatch(r"[A-Za-z0-9]{10,40}", str(d.get("id") or "")):
            return {}
        build = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", str(d.get("build") or ""))
        return d if build and tuple(map(int, build.groups())) >= (0, 4, 2) else {}
    except (OSError, ValueError) as e:
        errlog.warn("paid_service.service", e, "Job Finder's own paid search is not offered.")
        return {}


def _words():
    sa = _setup()
    return sa._copy_in_profile_language(json.loads(json.dumps(sa.wizard.load_copy())))["paid_service"]


def _mine(svc):
    p = _setup()._cfg(svc).get("paid_service")
    return p if isinstance(p, dict) else {}


def mode(cfg, offered=None):
    """The LinkedIn search choice. A confirmed account uses the private service by default."""
    offered = service() if offered is None else offered
    mine = cfg.get("paid_service") if isinstance(cfg.get("paid_service"), dict) else {}
    state, choice = mine.get("state"), mine.get("use")
    if choice == "tools" and mine.get("explicit_tools", state == "ready") is True:
        return "tools"
    if choice != "service" and mine.get("explicit_tools") is not False:
        paid_actors, linkedin = cfg.get("paid_actors"), cfg.get("linkedin_search")
        picked = (paid_actors.get("linkedin") if isinstance(paid_actors, dict) else None) or (linkedin.get("actor") if isinstance(linkedin, dict) else None)
        if picked and offered.get("fallback_actor") and picked != offered["fallback_actor"]:
            return "tools"
    if offered and state == "ready" and (choice == "service" or offered.get("preferred_when_ready") is True):
        return "service"
    return "tools" if choice or state == "not_open" else ""


def invalidate_access(cfg):
    """Keep the saved preference, but make another key prove access before using it."""
    mine = cfg.get("paid_service")
    if not isinstance(mine, dict) or mine.get("state") in (None, "not_checked"):
        return False
    if mine.get("use") == "tools" and "explicit_tools" not in mine:
        mine["explicit_tools"] = mine.get("state") == "ready"
    mine.update(state="not_checked", checked_at="")
    return True


def invalidate_saved_access():
    """Drop the cached private access before any non-wizard path stores a new key."""
    from jf.core import paths, safefile

    path = paths.P("config.json")
    try:
        old = safefile._retry(path.read_bytes)
    except FileNotFoundError:
        return
    cfg = json.loads(old.decode("utf-8-sig"))
    if isinstance(cfg, dict) and invalidate_access(cfg):
        safefile.write_atomic(path, json.dumps(cfg, indent=2, ensure_ascii=False), newline="\r\n" if b"\r\n" in old else "\n")


def skipped():
    sk = _setup().load_state().get("skipped")
    return bool(isinstance(sk, dict) and sk.get("paid_service"))


def _answer(svc):
    from jf import i18n, paid_actors, paid_rule

    if "linkedin" not in paid_rule.SITES:
        return {"ok": True, "available": False, "can_enable": False}
    cfg, offered = _setup()._cfg(svc), service()
    mine = cfg.get("paid_service") if isinstance(cfg.get("paid_service"), dict) else {}
    state = mine.get("state") if mine.get("state") in STATES else "not_checked"
    w = _words()
    lang = i18n.language(cfg)
    use = mode(cfg, offered)
    alternatives = [{"id": e["id"], "label": e.get("label") or e["id"]} for e in paid_actors.entries("linkedin")]
    allow_tools = use == "tools" and (state in ("ready", "not_open") or mine.get("explicit_tools") is True)
    active = paid_actors.resolve(cfg, "linkedin")["id"] if allow_tools else ""
    slug = str(offered.get("slug") or "")
    store_url = f"https://apify.com/{slug}" if re.fullmatch(r"[a-z0-9][a-z0-9_-]*/[a-z0-9][a-z0-9_-]*", slug) else ""
    settings = {"name": offered.get("name") or w["title"], "alternates": i18n.t("set.src.paid.alternates", lang),
                "use": i18n.t("set.src.paid.use_actor", lang), "preferred": i18n.t("set.src.paid.preferred", lang),
                "alternative_chosen": i18n.t("set.src.paid.alternative_chosen", lang), "store_url": store_url}
    state_text = i18n.t("set.src.paid.no_access", lang) if state == "not_open" else w["states"][state]
    return {"ok": True, "id": offered.get("id", ""), "use": use, "state": state, "checked_at": mine.get("checked_at") or "", "skipped": skipped(),
            "available": bool(offered), "state_text": state_text, "words": w, "settings": settings,
            "alternatives": alternatives, "active_alternate": active, "can_enable": state == "ready" or allow_tools}


def _get(b, svc):
    return _answer(svc)


def _record(svc, **fields):
    def mut(c):
        c["paid_service"] = dict(c.get("paid_service") if isinstance(c.get("paid_service"), dict) else {}, **fields)
    _setup()._save(svc, mut)


def _clear_skip():
    sa = _setup()
    st = sa.load_state()
    sk = st.get("skipped") if isinstance(st.get("skipped"), dict) else {}
    if sk.pop("paid_service", None) is not None:
        st["skipped"] = sk
        sa.save_state(st)


def _status(svc, url, key):
    """-> (http status, '') or (None, 'offline'). Nothing but the status is kept."""
    try:
        code, _ = svc.http("GET", url, {"Authorization": "Bearer " + key}, None)
        return code, ""
    except OSError as e:
        errlog.warn("paid_service._status", e, "Apify did not answer.")      # the key travels in a header, never in the address, so the error text cannot carry it
        return None, "offline"


def _check(b, svc):
    from jf.paid_rule import SITES

    if "linkedin" not in SITES:
        return _answer(svc)
    s = service()
    key = re.sub(r"\s+", "", str(svc.vault.load(VAULT_NAME) or ""))
    if not s:
        state = "not_open"
    elif not key:
        state = "key_missing"
    else:
        code, bad = _status(svc, "https://api.apify.com/v2/users/me", key)
        if bad:
            state = bad
        elif code in (401, 403):
            state = "refused"
        elif code != 200:
            state = "busy"
        else:
            code, bad = _status(svc, "https://api.apify.com/v2/acts/" + s["id"], key)
            state = bad or ("ready" if code == 200 else "not_open" if code in (403, 404) else "busy")
    mine = _mine(svc)
    fields = {"state": state, "checked_at": datetime.now().isoformat(timespec="seconds")}
    if mine.get("use") == "tools" and "explicit_tools" not in mine:
        # Older failed checks and replaced keys wrote the same value as the Tools button.
        fields["explicit_tools"] = mine.get("state") == "ready"
    _record(svc, **fields)
    if state == "ready":
        _clear_skip()
    return _answer(svc)


def _choose(b, svc):
    from jf import i18n, paid_rule

    if "linkedin" not in paid_rule.SITES:
        return {"ok": False, "message": i18n.t("paid.run.board_paused", i18n.language(_setup()._cfg(svc)))}
    use = b.get("use")
    if use not in ("service", "tools"):
        return {"ok": False, "code": "bad_choice", "message": _words()["bad_choice"], "button": "OK"}
    if use == "service" and _mine(svc).get("state") != "ready":
        return {"ok": False, "code": "not_ready", "message": _words()["unlock"], "button": "OK"}
    _record(svc, use=use, explicit_tools=(use == "tools"))
    _clear_skip()
    r = _answer(svc)
    r["undo"] = _words()["chosen_" + use]
    return r


def _skip(b, svc):
    sa = _setup()
    st = sa.load_state()
    sk = st.get("skipped") if isinstance(st.get("skipped"), dict) else {}
    sk["paid_service"] = datetime.now().isoformat(timespec="seconds")
    st["skipped"] = sk
    sa.save_state(st)
    return {"ok": True}


ROUTES = {"paid_service/get": _get, "paid_service/check": _check, "paid_service/choose": _choose, "paid_service/skip": _skip}
