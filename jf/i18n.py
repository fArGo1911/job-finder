"""The text catalogue and the language switch (P6.3, engine side; COPY-CATALOGUE, D-67: catalogues live in packs/i18n/<language>.json).

t(key) gives the words for one key in the language in force. The chain is: the language asked for, then en-GB (the reference catalogue, which
has every key), then the key itself so that a gap is visible and never a crash. Placeholders are written {name}; t(key, time="14:02") fills them;
a placeholder the caller did not supply is left as it is. The catalogue files are read once per language and never written. Which language is in force comes
from the profile's `ui_language` (config.json, DATA-MODELS 'profile'), else en-GB; a name the program has no file for falls back to en-GB, so a typo
in a setting cannot blank the page.
Screens do not call this yet (jf/web/page.py and jf/web/server.py are the screen lane's): this is the loader and its completeness checks, so that the Swedish
catalogue can be proved complete before any page uses it. BUILT here, not borrowed (about forty lines; gettext would need compiled files and plural
tables the catalogue does not use)."""
import json
import re
from functools import lru_cache
from pathlib import Path

REFERENCE = "en-GB"
PLOC = "qps-ploc"                  # S14: a made-up test language, never offered to people; every catalogue sentence comes out marked (MARK_OPEN ... MARK_CLOSE)
MARK_OPEN, MARK_CLOSE = "⟦", "⟧"
FOLDER = Path(__file__).resolve().parent.parent / "packs" / "i18n"
PLACEHOLDER = re.compile(r"\{([a-z_][a-z0-9_]*)\}")


class _Fill(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def mark(x):
    """`x` (a sentence, or a list or dict of them) with every sentence wrapped in the test language's marks; {placeholders} are kept."""
    if isinstance(x, str):
        return MARK_OPEN + x + MARK_CLOSE if x.strip() else x
    if isinstance(x, list):
        return [mark(i) for i in x]
    if isinstance(x, dict):
        return {k: (v if k == "action" else mark(v)) for k, v in x.items()}
    return x


def _read(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


@lru_cache(maxsize=16)
def _load(lang, folder):
    if lang == PLOC:                                  # S14: the made-up test language: every sentence of the reference, marked
        return {k: mark(v) for k, v in _load(REFERENCE, folder).items()}
    data = _read(Path(folder) / (lang + ".json"))
    # Audit 13 H1: new words may go in packs/i18n/<language>/<screen>.json (one small file per screen, so two lanes on two screens never edit the same file).
    # They are merged over the big file; a key in both is taken from the screen file. Files are read in name order.
    for part in sorted((Path(folder) / lang).glob("*.json")) if (Path(folder) / lang).is_dir() else []:
        data = {**data, **_read(part)}
    return {k: v for k, v in data.items() if isinstance(k, str) and not k.startswith("_") and (isinstance(v, str) or (isinstance(v, dict) and all(isinstance(x, str) for x in v.values())))}


def load(lang, folder=None):
    """{key: text} of one language's catalogue; {} when there is no such file or it cannot be read."""
    return _load(str(lang), str(folder or FOLDER))


def available(folder=None):
    """Languages the program ships, reference first."""
    names = sorted(p.stem for p in Path(folder or FOLDER).glob("*.json"))
    return ([REFERENCE] if REFERENCE in names else []) + [n for n in names if n != REFERENCE]


def language(cfg=None, folder=None, complete=False):
    """The language in force: the profile's ui_language if there is a catalogue for it, else the reference.
    complete=True (the page) also needs the catalogue to have every key of the reference, so a half-translated pack never mixes two languages on one screen."""
    want = str(((cfg or {}).get("profile") or {}).get("ui_language") or (cfg or {}).get("ui_language") or "").strip()
    ok = [c["code"] for c in choices(folder)] if complete else available(folder)
    ok = ok + [PLOC]
    return want if want and want in ok else REFERENCE


def choices(folder=None):
    """What the language switch offers (S53 E2): every shipped catalogue that is complete (every key of the reference, same placeholders), each named in its own language
    by its `lang.self` text; the reference first. [{code, name}]"""
    out = []
    for lang in available(folder):
        if lang != REFERENCE and any(gaps(lang, folder).values()):
            continue
        out.append({"code": lang, "name": t("lang.self", lang, folder)})
    return out


def page_catalogue(cfg=None, folder=None):
    """What the page needs to draw itself: {language, choices, catalogue}. The catalogue is the language in force over the reference (text keys only), so a gap shows English and never a key."""
    lang = language(cfg, folder, complete=True)
    ref = {k: v for k, v in load(REFERENCE, folder).items() if isinstance(v, str)}
    mine = {k: v for k, v in load(lang, folder).items() if isinstance(v, str)} if lang != REFERENCE else {}
    from .polite import APP_VERSION

    return {"language": lang, "choices": choices(folder), "catalogue": {**ref, **mine}, "app_version": APP_VERSION}


def t(key, lang=None, folder=None, **fill):
    """The text for `key` in `lang` (default: the reference), filled with the placeholders given. Never raises."""
    one = _one_key(key, fill, lang, folder)          # W4-05/07: a row with a count reads '<key>_one' when the count is 1 and that row exists
    if one:
        key = one
    text = load(lang or REFERENCE, folder).get(key)
    ref = load(REFERENCE, folder).get(key)
    if text is None:
        text = ref
    if text is None:
        return key
    for candidate in (text, ref):                    # a stray brace in a catalogue text: try the English text next, then the raw text
        if candidate is None:
            continue
        try:
            return _filled(candidate, fill)
        except (ValueError, IndexError, KeyError, AttributeError, TypeError):
            continue
    return text


PLURAL_PARAMS = ("n", "days", "d", "count", "k")      # the first of these in the fill is the count that decides one or many


def _one_key(key, fill, lang=None, folder=None):
    for p in PLURAL_PARAMS:
        if p in fill:
            try:
                is_one = float(fill[p]) == 1
            except (TypeError, ValueError):
                return None
            if is_one and (key + "_one" in load(lang or REFERENCE, folder) or key + "_one" in load(REFERENCE, folder)):
                return key + "_one"
            return None
    return None


def _filled(text, fill):
    if isinstance(text, dict):                       # an error message: {what, why, _kept, action_label, action}; the action id is never translated or filled
        return {f: (x if f == "action" or not fill else x.format_map(_Fill(fill))) for f, x in text.items()}
    return text.format_map(_Fill(fill)) if fill else text


def placeholders(text):
    if isinstance(text, dict):
        text = " ".join(str(x) for f, x in text.items() if f != "action")
    return sorted(set(PLACEHOLDER.findall(text or "")))


def gaps(lang, folder=None):
    """-> {"missing": [keys the reference has and this language lacks], "extra": [keys only this language has], "placeholders": [keys whose {names} differ from the reference]}."""
    ref, mine = load(REFERENCE, folder), load(lang, folder)
    return {"missing": sorted(set(ref) - set(mine)), "extra": sorted(set(mine) - set(ref)),
            "placeholders": sorted(k for k in set(ref) & set(mine) if placeholders(ref[k]) != placeholders(mine[k]))}
