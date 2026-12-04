"""Logic and endpoints for the "Connect a cloud AI key" wizard (specs/S34; D-04, D-10, D-26, D-29). No screens here: the page draws these answers.

Steps (S34 section 4): service -> consent (before the key is pasted) -> get the key -> paste -> free test -> result. This module answers each step with data
and a code; wording for the codes lives in the copy deck. Nothing is stored before a passing free test (S34.5); closing before that writes nothing (S34.10);
Done never sets a standing yes for CV text (S34.7); Undo removes the key and restores the earlier AI mode (S34.11).
Routes (added to jf.setup_api.ROUTES): ai_wizard/services, /paste_check, /where_check, /test, /save, /undo, /disconnect, /model, /outbound_log, /cost.
Keys are stored through the secrets store's public functions only (save / load / delete)."""
import json
import re
import time
from pathlib import Path

from jf.ai import providers as ai_providers
from jf.core import errlog


def _clean_key(key):
    k = re.sub(r"\s+", "", str(key or ""))
    return re.sub(r"(?i)^bearer", "", k) if k.lower().startswith("bearer") else k


_COPY = Path(__file__).resolve().parent.parent / "packs" / "ai_wizard_copy.json"


def _words():
    """The wizard's words and the sentence for every failure code, from packs/ai_wizard_copy.json (S34 section 14). A missing file gives empty words, never a crash."""
    try:
        from . import pack_copy                      # sv14e: the Swedish overlay (packs/ai_wizard_copy.sv-SE.json) over the English pack
        d = pack_copy.current("ai_wizard_copy") or json.loads(_COPY.read_text(encoding="utf-8-sig"))
        return dict(d.get("copy") or {}), dict(d.get("errors") or {})
    except (OSError, ValueError):
        return {}, {}


def _in_language(cards, svc):
    """The cards' own words (about, the 'on this PC' labels, the cost hint) in the language of the profile, from catalogue rows ai.svc.<id>.* and ai.cost.<hint>. The pack stays English and is the fallback."""
    from . import i18n
    try:
        from . import setup_api
        lang = i18n.language(setup_api._cfg(svc)) if svc is not None else i18n.REFERENCE
    except Exception as e:       # noqa: BLE001 - no profile yet: English
        errlog.warn("ai_wizard._in_language", e, "The program carried on with a default.")
        lang = i18n.REFERENCE
    if lang == i18n.REFERENCE:
        return cards
    about = {
        "claude": i18n.t("ai.svc.claude.about", lang),
        "openai": i18n.t("ai.svc.openai.about", lang),
        "openrouter": i18n.t("ai.svc.openrouter.about", lang),
        "gemini": i18n.t("ai.svc.gemini.about", lang),
        "ollama": i18n.t("ai.svc.ollama.about", lang),
        "lmstudio": i18n.t("ai.svc.lmstudio.about", lang),
    }
    label = {"ollama": i18n.t("ai.svc.ollama.label", lang), "lmstudio": i18n.t("ai.svc.lmstudio.label", lang)}
    cost = {"a few pence": i18n.t("ai.cost.a_few_pence", lang), "nothing": i18n.t("ai.cost.nothing", lang)}
    return [dict(c, label=label.get(c["id"], c["label"]), about=about.get(c["id"], c["about"]), cost_hint=cost.get(c["cost_hint"], c["cost_hint"])) for c in cards]


def services(b=None, svc=None, pack=None):
    """The cards for step 1, from the pack; 'Another service' is always offered (S34.1). Closed services are listed but not choosable."""
    cards = [{"id": s["id"], "label": s["label"], "about": s.get("about", ""), "pay": "plan" if s.get("payg") is False and not s.get("local") else "payg" if s.get("payg") else "",
              "local": bool(s.get("local")), "needs_key": s.get("needs_key", True), "available": s.get("status", "open") == "open", "cost_hint": s.get("cost_hint", ""),
              "key_url": s.get("key_url", ""), "prices_url": s.get("prices_url", ""), "billing_url": s.get("billing_url", ""), "key_prefix": s.get("key_prefix", ""),
              "key_example": s.get("key_example", ""), "default_model": s.get("default_model", "")}
             for s in (pack if pack is not None else ai_providers.load_pack())]
    cards = _in_language(cards, svc)
    copy, errors = _words()
    return {"ok": True, "services": cards, "other": True, "none": True, "order": ["service", "consent", "get", "paste", "result"], "copy": copy, "errors": errors}


def paste_check(b, svc=None, pack=None):
    """S34 E7: strip spaces and 'Bearer'; a key that does not start with the chosen service's prefix says so; one that starts like ANOTHER service's offers the switch."""
    pack = pack if pack is not None else ai_providers.load_pack()
    key, sid = _clean_key(b.get("key")), str(b.get("service") or "")
    chosen = next((s for s in pack if s["id"] == sid), None)
    prefix = (chosen or {}).get("key_prefix", "")
    out = {"ok": True, "key_len": len(key), "problem": "", "other": ""}          # the key itself is never returned
    if key and prefix:
        mine = len(prefix) if key.startswith(prefix) else 0
        best = max((s for s in pack if s.get("key_prefix") and s["id"] != sid and key.startswith(s["key_prefix"]) and len(s["key_prefix"]) > mine),
                   key=lambda s: len(s["key_prefix"]), default=None)      # a longer matching prefix belongs to another service (sk-or- is not sk-)
        if best:
            out["ok"], out["problem"], out["other"] = False, "other", best["id"]
        elif not mine:
            out["ok"], out["problem"] = False, "prefix"
    return out


def where_check(b, svc=None):
    """S34 E8 (Another service): https for anything on the internet; a local address is allowed and labelled."""
    addr = str(b.get("address") or "").strip().rstrip("/")
    if not re.match(r"(?i)^https?://[^/\s]+", addr):
        return {"ok": False, "code": "https", "local": False}
    if addr.lower().startswith("http://") and not ai_providers.local_url(addr):
        return {"ok": False, "code": "plain_http", "local": False}
    return {"ok": True, "code": "", "local": ai_providers.local_url(addr), "address": addr}


def _setting(b, pack=None):
    sid = str(b.get("service") or "").strip()
    if sid and sid != "custom":
        s = ai_providers.make_setting(sid, model=str(b.get("model") or ""), pack=pack)
    else:
        w = where_check({"address": b.get("address")})
        if not w["ok"]:
            return None, w
        s = ai_providers.make_setting("custom", base_url=w["address"], model=str(b.get("model") or ""), kind="openai", secret="JobFinder cloud AI", pack=pack)
    return s, None


def _transport(svc):
    return getattr(svc, "ai_transport", None) or ai_providers.default_transport(20)


def minutes_text(n):
    """'1 minute', '2 minutes': the wait as words, so the copy never has to guess the plural. Anything that is not a positive whole number is 1 minute."""
    try:
        n = int(float(n))
    except (TypeError, ValueError):
        n = 1
    n = n if n >= 1 else 1
    return f"{n} minute" if n == 1 else f"{n} minutes"


def test(b, svc, pack=None):
    """The free test (S34.3): one model-list call carrying only the key. Nothing is stored here."""
    setting, bad = _setting(b, pack)
    if bad:
        return dict(bad, ok=False)
    key = _clean_key(b.get("key"))
    r = ai_providers.test_connection(setting, key, _transport(svc))
    return {"ok": r["ok"], "code": r["code"], "minutes": r["minutes"], "minutes_text": minutes_text(r["minutes"]), "model": setting["model"], "model_ok": r["model_ok"],
            "models": r["models"][:100] if r["ok"] else [], "service": setting["label"]}


def save(b, svc, pack=None):
    """Store the key ONLY after a passing test (S34.5), then the config. Returns what Undo needs. Consent flags stay false (S34.7)."""
    from . import setup_api
    setting, bad = _setting(b, pack)
    if bad:
        return dict(bad, ok=False)
    key = _clean_key(b.get("key"))
    t = test(b, svc, pack)
    if not t["ok"]:
        return t
    if not setting["model"]:
        return {"ok": False, "code": "no_model", "model": ""}
    if not t["model_ok"]:
        return {"ok": False, "code": "no_model", "model": setting["model"]}
    if not key and ai_providers.is_local(setting):
        stored, old_key = True, None                 # a service on this PC needs no key: nothing goes to the vault
    else:
        old_key = svc.vault.load(setting["secret"]) or None      # held in memory only, for Undo (a working key must not be lost by a replace)
        stored = bool(svc.vault.save(key, "", setting["secret"])) and svc.vault.load(setting["secret"]) == key        # read back and compare
    if not stored:
        return {"ok": False, "code": "vault"}
    before = {}

    def mut(c):
        before["ai"] = dict(c.get("ai") or {})
        before["ollama_enabled"] = (c.get("ollama") or {}).get("enabled")
        cloud = {"provider": setting["provider"], "model": setting["model"], "secret": setting["secret"], "kind": setting["kind"], "tested_at": time.strftime("%Y-%m-%d")}
        if setting["provider"] == "custom":
            cloud["base_url"] = setting["base_url"]
        c["ai"] = dict(c.get("ai") or {}, mode="cloud", provider=setting["provider"], cloud=cloud, cloud_cv_consent=False)
        c["ai"].pop("consent", None)
        if not ai_providers.is_local(setting):
            c["ollama"] = dict(c.get("ollama") or {}, enabled=False)       # a service on this PC leaves the search's own local AI alone
    setup_api._save(svc, mut)
    _UNDO.clear()                                        # only the latest connect can be undone (an older Undo would erase a newer setup)
    _UNDO[setting["secret"]] = {"ai": before["ai"], "ollama_enabled": before["ollama_enabled"], "old_key": old_key, "stored": bool(key)}   # server-side: the page cannot choose what Undo restores or deletes
    return {"ok": True, "service": setting["label"], "model": setting["model"], "undo": True, "secret": setting["secret"]}


_UNDO = {}


def undo(b, svc, pack=None):
    """Undo on the Done message (S34.11): put back what this wizard replaced: the key it overwrote (or none) and the earlier `ai` section. Only the
    secret name the wizard itself stored is accepted, and what is restored is what the server remembered, never what the page sends."""
    from . import setup_api
    name = str(b.get("secret") or "")
    u = _UNDO.pop(name, None)
    if not u:
        return {"ok": False, "code": "nothing_to_undo"}
    if u["stored"]:
        if u["old_key"]:
            svc.vault.save(u["old_key"], "", name)
        else:
            svc.vault.delete(name)

    def mut(c):
        c["ai"] = u["ai"]
        if u["ollama_enabled"] is not None:
            c["ollama"] = dict(c.get("ollama") or {}, enabled=u["ollama_enabled"])
    setup_api._save(svc, mut)
    return {"ok": True}


def disconnect(b, svc, pack=None):
    from . import setup_api
    cfg = setup_api._cfg(svc)
    cloud = (cfg.get("ai") or {}).get("cloud") or {}
    name = cloud.get("secret")                    # only a key this wizard stored, or the Claude key this card showed as Connected (R48-3); never another feature's by a default
    if not name:
        own = _claude_card_key(cfg, svc)
        name = own["secret"] if own else None
    ok = bool(svc.vault.delete(name)) if name else True
    _UNDO.clear()                                 # a stale Undo must not bring a disconnected key back

    def mut(c):
        a = dict(c.get("ai") or {})
        a.pop("cloud", None)
        a.pop("provider", None)
        if a.get("mode") == "cloud":              # a local (private) mode is not the wizard's to switch off
            a["mode"] = "none"
        a["cloud_cv_consent"] = False
        c["ai"] = a
    setup_api._save(svc, mut)
    return {"ok": True, "removed": ok}


def _claude_card_key(cfg, svc):
    """The Claude key of the 'Claude (optional)' card (Tailor CV), when it is stored and no cloud service is chosen here. {label, model, secret} or None."""
    ai = cfg.get("ai") or {}
    cloud = ai.get("cloud") if isinstance(ai.get("cloud"), dict) else {}
    if cloud.get("provider"):
        return None
    setting = ai_providers.make_setting("claude")
    return {"label": setting["label"], "model": setting["model"], "secret": setting["secret"]} if svc.vault.load(setting["secret"]) else None


def state(b, svc, pack=None):
    """What the Connections card needs: is a cloud AI connected, which service and model, and the standing send-CV choice. Never the key."""
    from . import setup_api
    cfg = setup_api._cfg(svc)
    ai = cfg.get("ai") or {}
    mode = ai.get("mode") if isinstance(ai.get("mode"), str) else ""       # AI.1: the page shows whether "my own app" (paste) is on
    cloud = ai.get("cloud") if isinstance(ai.get("cloud"), dict) else {}
    name = cloud.get("secret") or ""
    connected = bool(cloud.get("provider") and name and (svc.vault.load(name) or cloud.get("provider") == "custom" and cloud.get("base_url")))
    if not connected:
        own = _claude_card_key(cfg, svc)
        if own:                       # R48-3: a key put in the 'Claude (optional)' card is the same Claude key, so this card says Connected too (one truth, both ways)
            return {"ok": True, "connected": True, "service": own["label"], "model": own["model"], "send_cv": cloud.get("send_cv") if cloud.get("send_cv") in ("ask", "never") else "ask",
                    "secret": own["secret"], "from_claude_card": True, "mode": mode}
        return {"ok": True, "connected": False, "mode": mode}
    setting = ai_providers.setting_from_cfg(cfg)
    return {"ok": True, "connected": True, "service": setting["label"], "model": cloud.get("model", ""), "send_cv": cloud.get("send_cv") if cloud.get("send_cv") in ("ask", "never") else "ask",
            "secret": name, "mode": mode, "local": ai_providers.is_local(setting)}


def send_cv(b, svc, pack=None):
    """S34 E10: the standing choice about CV text for the connected cloud AI: 'ask' (ask before each task, the per-task yes of D-10) or 'never'. Neither is a standing yes:
    cloud_cv_consent stays False. Refused when no cloud AI is connected."""
    from . import setup_api
    value = b.get("value")
    if value not in ("ask", "never"):
        return {"ok": False, "code": "bad_value"}
    if not state(b, svc)["connected"]:
        return {"ok": False, "code": "not_connected"}

    def mut(c):
        a = dict(c.get("ai") or {})
        cloud = dict(a.get("cloud") or {})
        cloud["send_cv"] = value
        a["cloud"] = cloud
        a["cloud_cv_consent"] = False
        c["ai"] = a
    setup_api._save(svc, mut)
    return {"ok": True, "send_cv": value}


def set_model(b, svc, pack=None):
    from . import setup_api
    model = str(b.get("model") or "").strip()
    if not model:
        return {"ok": False, "code": "no_model"}
    before = {}
    _UNDO.clear()                                 # Undo of the connect would overwrite this change

    def mut(c):
        a = dict(c.get("ai") or {})
        cloud = dict(a.get("cloud") or {})
        before["model"] = cloud.get("model", "")
        cloud["model"] = model
        a["cloud"] = cloud
        c["ai"] = a
    setup_api._save(svc, mut)
    return {"ok": True, "model": model, "was": before["model"]}


def outbound_log(b, svc, pack=None):
    """'What left this PC' (S34 section 11, SECURITY-PRIVACY-REVIEW): what, to whom, how big, when. Newest first."""
    return {"ok": True, "entries": ai_providers.read_log(int(b.get("limit") or 100))}


def cost(b, svc, pack=None):
    from . import setup_api
    setting, bad = _setting(dict(b, service=b.get("service") or ai_providers.setting_from_cfg(setup_api._cfg(svc))["provider"]), pack)
    if bad:
        return dict(bad, ok=False)
    return {"ok": True, "line": ai_providers.cost_line(setting, str(b.get("text") or ""), pack=pack)}


ROUTES = {"ai_wizard/services": services, "ai_wizard/paste_check": paste_check, "ai_wizard/where_check": where_check, "ai_wizard/test": test,
          "ai_wizard/save": save, "ai_wizard/undo": undo, "ai_wizard/disconnect": disconnect, "ai_wizard/model": set_model,
          "ai_wizard/outbound_log": outbound_log, "ai_wizard/state": state, "ai_wizard/send_cv": send_cv, "ai_wizard/cost": cost}
