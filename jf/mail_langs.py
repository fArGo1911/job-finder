"""Per-language mail packs: packs/mail_phrases/<lang>.json is merged into the base pack (packs/mail_phrases.json) when the pack is read.
A language file is data only: {lang, name, status, sources[{url, note}], signals{kind: [[regex, weight]]}, extra{pattern name: regex}, bench{own, tuned, heldout}}.
Safe by design: a missing folder, a damaged file, a file without a cited source or a bad row claims nothing and never touches the other languages.
A language is 'full' only when its bench numbers meet the bar (status_of); every other language is 'check only': a confident reading that used one
of its words is lowered to 'unsure' (cap), so the dashboard says 'Check this e-mail' and never shows a wrong sure answer."""
import json
import re
from pathlib import Path

LANG_DIR = Path(__file__).resolve().parent.parent / "packs" / "mail_phrases"
KINDS = ("applied", "rejected", "interview")
MIN_OWN, MIN_HELDOUT = 30, 15
BAR_PRECISION, BAR_RECALL = 0.95, 0.90


def valid(data):
    """A language file that may be read: has a language code, at least one cited source URL and a signals table."""
    if not isinstance(data, dict) or not isinstance(data.get("lang"), str) or not data["lang"]:
        return False
    src = data.get("sources")
    if not isinstance(src, list) or not any(isinstance(s, dict) and str(s.get("url") or "").startswith("http") for s in src):
        return False
    return isinstance(data.get("signals"), dict)


def _meets_bar(block, minimum):
    try:
        if int(block["n"]) < minimum or int(block["confident_wrong"]) != 0:
            return False
        return all(float(block["kinds"][k]["precision"]) >= BAR_PRECISION and float(block["kinds"][k]["recall"]) >= BAR_RECALL for k in KINDS)
    except (KeyError, TypeError, ValueError):
        return False


def status_of(data):
    """'full' only when the file says so AND its own mails and a held-out set (mails never used for tuning) meet the bar and no mail of the tuned sets is
    read confidently wrong; otherwise 'check_only'. A set used for tuning is not held out any more."""
    bench = data.get("bench") if isinstance(data, dict) else None
    if isinstance(data, dict) and data.get("status") == "full" and isinstance(bench, dict) and _meets_bar(bench.get("own") or {}, MIN_OWN) and _meets_bar(bench.get("heldout") or {}, MIN_HELDOUT):
        try:
            tuned_wrong = int((bench.get("tuned") or {}).get("confident_wrong") or 0)
        except (TypeError, ValueError):
            tuned_wrong = 1
        if tuned_wrong == 0:
            return "full"
    return "check_only"


def load_languages(folder=None):
    """The valid language files of the folder, in name order; anything unreadable is skipped."""
    out = []
    try:
        files = sorted(Path(folder or LANG_DIR).glob("*.json"))
    except OSError:
        return out
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if valid(data):
            out.append(data)
    return out


def _ok_rows(rows):
    good = []
    for row in rows if isinstance(rows, list) else []:
        try:
            re.compile(row[0])
            float(row[1])
        except (re.error, TypeError, ValueError, IndexError):
            continue
        good.append(row)
    return good


def merge(base, folder=None, only_full=False):
    """A copy of the base pack data with every language's rows and patterns added, plus 'has_check_only' (True when a language that is not 'full'
    added rows). only_full=True leaves the rows of languages that are not 'full' out: the pack a sure reading must also hold up against (cap).
    The base is never changed."""
    data = json.loads(json.dumps(base))
    data.setdefault("signals", {})
    check_only = False
    for lang in load_languages(folder):
        full = status_of(lang) == "full"
        if only_full and not full:
            continue
        for kind, rows in (lang.get("signals") or {}).items():
            good = _ok_rows(rows)
            data["signals"].setdefault(kind, []).extend(good)
            if not full and good:
                check_only = True
        for name, rx in (lang.get("extra") or {}).items():
            try:
                re.compile(str(rx))
            except re.error:
                continue
            old = data.get(name)
            data[name] = f"(?:{old})|(?:{rx})" if isinstance(old, str) and old else str(rx)
    data["has_check_only"] = check_only
    return data


def cap(out, reference):
    """A confident reading that only the words of a 'check only' language support becomes 'unsure' (the dashboard says 'Check this e-mail').
    `reference()` reads the same mail with the 'full' words only (or returns None when no language is 'check only'); when it does not give the same
    confident kind, the confident reading is lowered. An unsure or empty reading is never raised."""
    if out.get("kind") not in KINDS:
        return out
    ref = reference()
    if ref is None or ref.get("kind") == out["kind"]:
        return out
    return {**out, "kind": "unsure", "confidence": min(0.5, out.get("confidence", 0.0))}


def status_by_language(folder=None):
    """{language code: 'full' | 'check_only'} for the language files (the base languages are listed in packs/mail_language_status.json)."""
    return {lang["lang"]: status_of(lang) for lang in load_languages(folder)}
