"""Which Chromium-family browser Job Finder can drive for 'browser' recruiter sites (browser agnostic, owner 17 Nov 2026).
Data-driven (packs/browsers.json); the user's choice (config 'browser': {'id': ...}) wins, then the first installed one in the
list, with Edge first because it ships with Windows. `exists` and `environ` are injectable so tests need no real browser.
The recruiter reader (jf/recruiters.py render()) should call `find()` instead of a hard-coded path: wiring waits for its owner."""
import json
import os
import re

PACK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "packs", "browsers.json")


def load(path=None):
    with open(path or PACK, encoding="utf-8") as f:
        return json.load(f)


def _expand(p, environ):
    """Replace %NAME% by the variable's value, whatever the capitals: Windows keeps names such as PROGRAMFILES(X86) and LOCALAPPDATA in capitals in
    Python's environment while the pack writes %ProgramFiles(x86)% (I15-03)."""
    upper = {str(k).upper(): v for k, v in environ.items()}
    return re.sub(r"%([^%]+)%", lambda m: upper.get(m.group(1).upper(), m.group(0)), p)


def installed(exists=os.path.exists, environ=None, pack=None):
    """-> [{id, label, path, winget}] for every listed browser that is on this PC, in preference order."""
    env = dict(os.environ if environ is None else environ)
    pack = pack or load()
    out = []
    for b in pack["browsers"]:
        for p in b["paths"]:
            full = _expand(p, env)
            if "%" not in full and exists(full):
                out.append({"id": b["id"], "label": b["label"], "path": full, "winget": b.get("winget", "")})
                break
    return out


def find(cfg=None, exists=os.path.exists, environ=None, pack=None):
    """-> {ok, id, path, label} or {ok False, message, button}. The user's choice wins if it is still installed."""
    pack = pack or load()
    have = installed(exists, environ, pack)
    if not have:
        return {"ok": False, "message": pack["none_message"], "button": pack["none_button"]}
    chosen = ((cfg or {}).get("browser") or {}).get("id")
    pick = next((b for b in have if b["id"] == chosen), have[0])
    return dict(pick, ok=True, chosen_missing=bool(chosen) and pick["id"] != chosen)
