"""Is this phrase a role? (scoring step S9) One check, shared by the setup page's role suggestions and any other code that offers a phrase as a role. A role
ends in a job-title noun (packs/role_words.json: role_nouns, or the nouns of a synonym group), has no number word or digit in it (a verb and a number from a CV
sentence, 'Mentored Two Developer'), no qualification word in it ('BA Business Management'), and a generic noun (manager, assistant) has a word of its own in front
of it. Pure; no profession is named here."""
import re

from . import titles


def is_role_phrase(text):
    if not str(text or "").strip():
        return False
    t = titles.read_title(str(text), [])
    words = list(t.level) + list(t.fields) + list(t.scope) + [t.head]
    degree = set(titles.degree_words())
    if not re.match(r"\s*masters?\b(\s+(of|in)\b|'s\b|\s*$)", str(text), re.I):
        degree.discard("master")                # "master" before a trade noun is a rank; "master of ..." / "master's" / "masters" is a degree
    if not t.head or any(w.isdigit() or w in degree or w in titles.number_words() for w in words):
        return False
    if re.search(r"\d", str(text)):
        return False
    nouns = titles.role_nouns()
    if t.head in titles.group_words():
        return True
    if t.head in nouns:
        return bool(t.fields) or t.head not in titles.generic_nouns()
    return False


def title_part(line):
    """The job title a short line of a CV states, or '' (R39-1): at most six words, no digit, a job noun from packs/role_words.json (role_nouns, a synonym
    group, or title_nouns of any language) is in it; what comes after the noun (a place) is left off. The scorer never calls this."""
    t = re.sub(r"\s*[\(\[].*?[\)\]]", "", str(line or "")).strip(" -:\t,.")
    t = re.split(r"\s*[|,;/•·]\s*|\s+[-–—]\s+", t, maxsplit=1)[0].strip(" -:\t,.")
    words = t.split()
    if not words or len(words) > 6 or re.search(r"[\d@]", t) or not re.fullmatch(r"[^\W\d_][\w&'\- ]*", t):
        return ""
    low = [w.lower() for w in words]
    known = set(titles.role_nouns()) | set(titles.group_words()) | set(titles.title_nouns())
    last = max((i for i, w in enumerate(low) if w in known), default=-1)
    for n in sorted((x for x in titles.title_nouns() if " " in x), key=len, reverse=True):      # a noun of more than one word ('chef de projet')
        parts = n.split()
        for i in range(len(low) - len(parts) + 1):
            if low[i:i + len(parts)] == parts:
                last = max(last, i + len(parts) - 1)
    if last < 0:
        return ""
    return " ".join(w[:1].upper() + (w[1:].lower() if w.isupper() else w[1:]) for w in words[:last + 1])


def is_title_phrase(text):
    """A phrase the CV states as its title: a role by is_role_phrase, or a short phrase ending in a job noun of any language the packs carry (title_nouns).
    Never a degree, a number or a place."""
    t = str(text or "").strip()
    if not t or title_part(t) != t:
        return False
    if is_role_phrase(t):
        return True
    words = [w.lower() for w in t.split()]
    if any(w in titles.degree_words() or w in titles.number_words() for w in words):
        return False
    return bool(set(words) & set(titles.title_nouns())) or any(n in " ".join(words) for n in titles.title_nouns() if " " in n)


def stated_roles(line):
    """The roles a 'Target role: A / B' line names (R41-6 follow-up), each cut at a slash, a bar, ';' or ' or ': [] when the line is not such a line. A part counts when it is a title
    phrase, or starts with a top-rung level word (a 'Head of ...' title has its noun after the 'of')."""
    m = re.match(r"\s*(?:" + "|".join(re.escape(x) for x in sorted(titles.stated_labels(), key=len, reverse=True)) + r")s?\s*[:\-–]\s*(.+?)\s*$", str(line or ""), re.I) if titles.stated_labels() else None
    if not m:
        return []
    out = []
    for part in re.split(r"\s*[/|;]\s*|\s+or\s+", m.group(1)):
        part = part.strip(" .,")
        words = part.split()
        if not words or len(words) > 6 or re.search(r"[\d@]", part):
            continue
        top = titles.ladder().get(words[0].lower(), 0) >= 4
        if is_title_phrase(part) or (top and len(words) >= 3 and titles.read_title(part, []).head):
            out.append(" ".join((w[:1] + w[1:].lower()) if w.isupper() and len(w) > 3 else w for w in words))
    return out


def only_roles(phrases):
    """The phrases that are roles, in order, each once (compared without case)."""
    out, seen = [], set()
    for p in phrases or ():
        k = str(p).strip().lower()
        if k and k not in seen and is_role_phrase(p):
            seen.add(k)
            out.append(str(p).strip())
    return out
