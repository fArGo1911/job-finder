"""Suggestion chips: one saved shape shared by the CV-to-roles suggestions (PROFILE BUILD) and named searches (ON06).

Item: {"text", "kind": title|word|avoid|category, "source": cv|pack|ai, "from": "<pack name or AI mode>" (optional),
       "evidence": "<CV line or reason>" (optional), "state": offered|added|removed}
A suggestion is known by kind + lower-case text. The person's choice (added / removed) outlives every new run of
suggestions; an offer nobody took is replaced by the next run. Only added items reach a search (chosen()).
Generic for any user; the source is always shown so a person can see why a word was offered.
"""
KINDS = ("title", "word", "avoid", "category")
SOURCES = ("cv", "pack", "ai")
STATES = ("offered", "added", "removed")
TEXT_MAX, NOTE_MAX = 80, 200


def _key(item):
    return item["kind"], item["text"].lower()


def clean(items):
    """Valid items only, trimmed; the first of two items with the same key wins."""
    out, seen = [], set()
    for i in items or []:
        if not isinstance(i, dict):
            continue
        text = " ".join(str(i.get("text") or "").split())[:TEXT_MAX]
        kind, source, state = i.get("kind"), i.get("source"), i.get("state", "offered")
        if not text or kind not in KINDS or source not in SOURCES or state not in STATES:
            continue
        item = {"text": text, "kind": kind, "source": source}
        for f in ("from", "evidence"):
            v = " ".join(str(i.get(f) or "").split())[:NOTE_MAX]
            if v:
                item[f] = v
        item["state"] = state
        if _key(item) not in seen:
            seen.add(_key(item))
            out.append(item)
    return out


def merge(old, new):
    """New suggestions laid over the saved ones: a saved added/removed choice wins (its text stays as the person saw it);
    saved choices not in the new run are kept; saved offers not in the new run are dropped."""
    old, new = clean(old), clean(new)
    chosen_old = {_key(i): i for i in old if i["state"] != "offered"}
    out = []
    for i in new:
        out.append(chosen_old.pop(_key(i), i))
    return out + list(chosen_old.values())


def set_state(items, kind, text, state):
    """One press on a chip."""
    if state not in STATES:
        raise ValueError("unknown chip state")
    items = clean(items)
    for i in items:
        if _key(i) == (kind, str(text).strip().lower()):
            i["state"] = state
    return items


def chosen(items):
    """{kind: [text, ...]} of the added items: what reaches the search."""
    out = {k: [] for k in KINDS}
    for i in clean(items):
        if i["state"] == "added":
            out[i["kind"]].append(i["text"])
    return out
