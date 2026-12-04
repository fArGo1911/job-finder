"""packs/themes/*.json: kinds of things done. Local whole-word keyword matching, no AI, no network (S17 E9 'up to 3 suggested themes', S18 gaps).
BUILT: a keyword list is all that is needed here (D-31: nothing to borrow for 12 plain words lists)."""
import json
import re
from pathlib import Path

PACKS = Path(__file__).resolve().parent.parent.parent / "packs" / "themes"
MAX_PER_ENTRY = 5


def load(folder=None):
    """[theme dict] from every packs/themes/*.json; a damaged file is skipped (that pack's themes are simply not offered)."""
    out, seen = [], set()
    for f in sorted(Path(folder or PACKS).glob("*.json")):
        try:
            for t in json.loads(f.read_text(encoding="utf-8-sig")).get("themes", []):
                if isinstance(t, dict) and t.get("id") and t.get("label") and t["id"] not in seen:
                    seen.add(t["id"])
                    out.append(t)
        except (OSError, ValueError, AttributeError):
            continue
    return out


def _words(text):
    return re.findall(r"[a-z0-9']+", str(text or "").lower())


def match(text, themes=None, limit=None):
    """Theme ids whose keywords appear in `text` as whole words or whole phrases, most keyword hits first, ties in pack order."""
    themes = load() if themes is None else themes
    blob = " " + " ".join(_words(text)) + " "
    scored = []
    for i, t in enumerate(themes):
        hits = sum(1 for k in t.get("keywords", []) if " " + " ".join(_words(k)) + " " in blob)
        if hits:
            scored.append((-hits, i, t["id"]))
    ids = [x[2] for x in sorted(scored)]
    return ids[:limit] if limit else ids


def suggest(text, themes=None):
    """Up to 3 themes to offer as ghost chips; the person adds one by pressing it (22.1), nothing is added here."""
    return match(text, themes, limit=3)


def label(theme_id, themes=None):
    for t in (load() if themes is None else themes):
        if t["id"] == theme_id:
            return t["label"]
    return ""
