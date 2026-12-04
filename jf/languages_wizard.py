"""The setup wizard's step "Languages you speak" (Seat 39 decision, 30 Nov 2026). It saves ONE key, agreed with CV6 (who owns the matcher's read of it):
config 'languages' = {code: level}, the codes from jf/limits.LANGUAGE_NAMES, the level an int 1 to 5 (limits.language_mentions' scale: 1 basic, 2 good,
3 very good, 4 fluent, 5 native) or null (listed, level not said). Absent or {} = not confirmed: the matcher keeps reading the CV text. The step is
pre-filled from what the CV says (jf.cv_facts.limits_of); the person edits and confirms. Nothing else in the config is touched.
Routes (added to jf.setup_api.ROUTES):
  languages/get  {}                    -> {ok, saved, found, known: [{code, name}], words (the step's own words, for Settings)}
  languages/save {languages: {code: level|null}} -> {ok, languages}   (an unknown code or a level outside 1-5 is dropped to null/ignored)
Skipping is the wizard's own wizard/skip {step: "languages"}. Words come from packs/wizard_copy.json (step 'languages')."""
import json

from jf.core import errlog


def _setup():
    from jf import setup_api          # imported when used: setup_api imports this module for its routes
    return setup_api


def _known():
    from jf import limits
    return [{"code": c, "name": n} for c, n in limits.LANGUAGE_NAMES.items()]


def _clean(raw):
    """{code: level} from what the page sent: known codes only, a level 1-5 as an int, anything else null."""
    from jf import limits
    out = {}
    items = raw.items() if isinstance(raw, dict) else []
    for code, lv in items:
        code = str(code).strip().lower()
        if code not in limits.LANGUAGE_NAMES:
            continue
        try:
            n = int(lv) if lv is not None and not isinstance(lv, bool) else None
        except (TypeError, ValueError):
            n = None
        out[code] = n if n is not None and 1 <= n <= 5 else None
    return out


def _from_cv(svc):
    """What the CV says: {code: level|None}. Nothing when there is no readable CV."""
    try:
        from jf import cv_facts
        from jf.matching import read_cv
        text, _, _note = read_cv(_setup()._cfg(svc))
        return dict(cv_facts.limits_of(text)["languages"]) if text else {}
    except Exception as e:      # noqa: BLE001  (no CV or an unreadable one: the step starts empty)
        errlog.warn("languages_wizard._from_cv", e, "The step started with no languages from the CV.")
        return {}


def _words():
    """The wizard step's own words (in the profile's language): Settings says the same things."""
    sa = _setup()
    cp = sa._copy_in_profile_language(json.loads(json.dumps(sa.wizard.load_copy())))
    return next(s for s in cp["steps"] if s["id"] == "languages")


def _get(b, svc):
    saved = _setup()._cfg(svc).get("languages")
    return {"ok": True, "saved": _clean(saved), "found": _from_cv(svc), "known": _known(), "words": _words()}


def _save(b, svc):
    langs = _clean(b.get("languages"))
    _setup()._save(svc, lambda c: c.__setitem__("languages", langs))
    return {"ok": True, "languages": langs}


ROUTES = {"languages/get": _get, "languages/save": _save}
