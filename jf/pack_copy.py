"""The words of a page that lives in a pack (packs/<name>.json, English), said in the profile's language.

A language has an overlay file next to the English one, packs/<name>.<code>.json (for example packs/health_copy.sv-SE.json), with the SAME keys; every sentence
in it replaces the English one. A key, list entry or file the overlay does not have stays English, so a missing sentence never blanks a page. English itself
(the reference language) never reads an overlay, so English cannot change. tests/test_pack_copy_swedish.py checks every overlay: same keys, same {name} placeholders."""
import json
from pathlib import Path

from . import i18n
from jf.core import errlog

PACKS = Path(__file__).resolve().parent.parent / "packs"


def _read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def merge(base, over):
    """`base` with every sentence of `over` that has the same place (dict key, list position) put over it."""
    if isinstance(base, dict) and isinstance(over, dict):
        return {k: (merge(v, over[k]) if k in over else v) for k, v in base.items()}
    if isinstance(base, list) and isinstance(over, list) and len(base) == len(over):
        return [merge(b, o) for b, o in zip(base, over)]
    if isinstance(base, str) and isinstance(over, str) and over.strip():
        return over
    return base


def load(name, lang=None, packs=None):
    """packs/<name>.json, with packs/<name>.<lang>.json over it when `lang` is not the reference; {} when the English file cannot be read."""
    folder = Path(packs) if packs else PACKS
    base = _read(folder / (name + ".json"))
    if base is None:
        return {}
    if not lang or lang == i18n.REFERENCE:
        return base
    if lang == i18n.PLOC:
        return i18n.mark(base)
    over = _read(folder / ("%s.%s.json" % (name, lang)))
    return merge(base, over) if over is not None else base


def over(base, name, lang, packs=None):
    """`base` (a dict kept in code) with packs/<name>.<lang>.json over it when `lang` is not the reference."""
    if not lang or lang == i18n.REFERENCE:
        return base
    if lang == i18n.PLOC:
        return i18n.mark(base)
    ov = _read((Path(packs) if packs else PACKS) / ("%s.%s.json" % (name, lang)))
    return merge(base, ov) if ov is not None else base


def lang_of(cfg):
    """The language in force for this profile's config (the reference when there is none or it cannot be read)."""
    try:
        return i18n.language(cfg)
    except Exception as e:                                            # noqa: BLE001 - the words fall back to English
        errlog.warn("pack_copy.lang_of", e, "The program carried on with a default.")
        return i18n.REFERENCE


def current(name):
    """The pack `name` in the language of the profile on this computer (config.json is read here, so a language change shows on the very next call)."""
    from jf.core import paths
    from .core import load_json
    return load(name, lang_of(load_json(paths.P("config.json"), {})))
