"""The official-feeds screen (P4.2, WIRE.4, S75): which official job feeds exist for the countries of the person's places, whether each is on, off or not
available yet, and the switch.
Routes (added to jf.setup_api.ROUTES):
  feeds/coverage {}                   -> {ok, heading, why, countries: [{code, name, feeds: [{key, label, state, state_text, can_switch, enabled, why, terms_text}], none, none_text}]}
  feeds/toggle {key, enabled}         -> {ok, enabled, previous, message} or the repo's refusal {ok: False, code: "feed_not_ready", message, button: "Close"}
Rules:
- a read makes no request and reads no secret; it reads packs/feeds and config.json only;
- a feed is ready only when jf.official_feeds says its pack entry is well formed, verified, with terms and a checklist (fail closed: anything else is "not available yet");
- the switch writes official_feeds.<key>.enabled and nothing else, through the same save every settings change uses (a dated copy of config.json first); switching ON a feed
  that is not ready is refused with no write; switching OFF is always allowed; saying the value it already has writes nothing;
- Undo is the same call with the old value (`previous`);
- every word is a catalogue row (feeds.*) in the language in force; one plain catalogue sentence says why a feed is not available; the pack's own `not_verified` research notes are never shown.
No country, feed or employer is named in this file."""
from . import official_feeds
from jf.core import errlog


def _lang(cfg):
    from . import i18n
    return i18n.language(cfg)


def _tx(key, lang, **fill):
    from . import i18n
    return i18n.t(key, lang, **fill)


def _cfg(svc):
    try:
        return svc.control()._cfg()
    except Exception as e:       # noqa: BLE001 - no profile yet: no places, nothing switched on
        errlog.warn("feeds_api._cfg", e, "The program carried on with a default.")
        return {}


def ready(feed):
    """A feed that may be switched on: well formed, verified, terms and checklist recorded (jf.official_feeds.problems says so)."""
    return isinstance(feed, dict) and not official_feeds.problems(feed) and feed.get("status") == "verified"


def _all_feeds(packs):
    return [f for feeds in packs.values() for f in feeds if isinstance(f, dict)]


def _state(feed, cfg, in_country):
    found = official_feeds.problems(feed)
    if [p for p in found if not p.startswith("verified needs")]:
        return "broken"                      # the entry itself is malformed
    if found or feed.get("status") != "verified":      # terms or checklist not recorded yet: not available, not broken

        return "not_checked"
    on = official_feeds.switched_on(cfg, feed["key"])
    if on and not in_country:
        return "unused"
    return "on" if on else "off"


def _display(feed, field, text, lang):
    """Translate only an exact pack-owned string; unknown or changed text keeps its source."""
    from . import i18n
    if lang == i18n.REFERENCE:
        return text
    translations = feed.get("display_translations")
    language = translations.get(lang) if isinstance(translations, dict) else None
    field_map = language.get(field) if isinstance(language, dict) else None
    translated = field_map.get(text) if isinstance(field_map, dict) else None
    return translated if isinstance(translated, str) and translated.strip() else text


def _line(feed, cfg, in_country, country_name, lang):
    key = str(feed.get("key") or "")
    state = _state(feed, cfg, in_country)
    words = {"on": lambda: _tx("feeds.state.on", lang), "off": lambda: _tx("feeds.state.off", lang),
             "not_checked": lambda: _tx("feeds.state.not_checked", lang), "broken": lambda: _tx("feeds.state.broken", lang),
             "unused": lambda: _tx("feeds.state.unused", lang, country=country_name)}[state]()
    terms = feed.get("terms") if isinstance(feed.get("terms"), dict) else {}
    why = [_tx("feeds.why." + state, lang)] if state in ("not_checked", "broken") else []        # one plain sentence; the pack's own not_verified notes are research notes and stay in the data (R-W6-1)
    return {"key": key, "label": _display(feed, "label", str(feed.get("label") or key), lang), "state": state, "state_text": words,
            "can_switch": state in ("on", "off", "unused"), "enabled": official_feeds.switched_on(cfg, key), "why": why,
            "terms_text": _tx("feeds.terms", lang, date=terms["read"]) if state in ("on", "off", "unused") and terms.get("read") else ""}


def _place_countries(cfg):
    """[(code, name)] for the countries of the person's places, in place order, each once. A country no list knows keeps code ''."""
    from jf.profile import countries
    from .profile.geo import Geo
    out, seen = [], set()
    for named in Geo(cfg).countries:
        cc = countries.code_any(named)
        if (cc or named) in seen:
            continue
        seen.add(cc or named)
        out.append((cc, named))
    return out


def coverage(cfg, packs=None):
    """The reply body without the route's `ok`. `packs` only for tests."""
    from jf.profile import countries
    lang = _lang(cfg)
    packs = packs if packs is not None else official_feeds.load_packs()
    everywhere = [f for f in packs.get("*", []) if isinstance(f, dict)]
    rows, listed = [], set()
    for cc, named in _place_countries(cfg):
        listed.add(cc)
        named = countries.name_in(cc, lang) if cc and countries.get(cc) else named
        mine = [f for f in packs.get(cc, []) if isinstance(f, dict)] + everywhere if cc else everywhere
        feeds = [_line(f, cfg, True, named, lang) for f in mine]
        rows.append({"code": cc, "name": named, "feeds": feeds, "none": not feeds,
                     "none_text": _tx("feeds.none", lang, country=named) if not feeds else ""})
    for cc, feeds in packs.items():         # a feed that is on for a country with no place of the person's: shown, so it can be switched off
        if cc == "*" or cc in listed:
            continue
        stray = [f for f in feeds if isinstance(f, dict) and official_feeds.switched_on(cfg, str(f.get("key") or ""))]
        if stray:
            name = countries.name_in(cc, lang)
            rows.append({"code": cc, "name": name, "feeds": [_line(f, cfg, False, name, lang) for f in stray], "none": False, "none_text": ""})
    return {"heading": _tx("feeds.title", lang), "why": _tx("feeds.why", lang), "reasons_label": _tx("feeds.reasons", lang), "countries": rows}


def _coverage(b, svc):
    return dict({"ok": True}, **coverage(_cfg(svc)))


def _refuse(source, lang):
    return {"ok": False, "code": "feed_not_ready", "message": _tx("feeds.refused", lang, source=source), "button": "Close"}


def _toggle(b, svc):
    cfg = _cfg(svc)
    lang = _lang(cfg)
    key = str(b.get("key") or "")
    want = b.get("enabled") is True
    known = next((f for f in _all_feeds(official_feeds.load_packs()) if f.get("key") == key), None) if key else None
    label = str((known or {}).get("label") or key)
    held = isinstance(cfg.get("official_feeds"), dict) and isinstance(cfg["official_feeds"].get(key), dict)
    if not key or (want and not ready(known)) or (not want and known is None and not held):
        return _refuse(label or key, lang)
    previous = official_feeds.switched_on(cfg, key)
    if previous != want:
        new = dict(cfg)
        section = dict(new.get("official_feeds") if isinstance(new.get("official_feeds"), dict) else {})
        section[key] = dict(section.get(key) if isinstance(section.get(key), dict) else {}, enabled=want)
        new["official_feeds"] = section
        svc.control()._save_cfg(new)
    text = _tx("feeds.undo_on", lang, source=label) if want else _tx("feeds.undo_off", lang, source=label)
    return {"ok": True, "enabled": want, "previous": previous, "message": text}


ROUTES = {"feeds/coverage": _coverage, "feeds/toggle": _toggle}
