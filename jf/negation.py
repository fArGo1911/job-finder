"""The words that deny a thing next to it ('no driving licence', 'Jag har inget körkort', 'Führerschein fehlt'), in every language the hard limits read.
One list for the hard-limit reader (jf/limits.py) and the evidence reader (jf/evidence/fit.py _denies, A-02 / PA-12): both are on layer 2 in different
packages and may not import each other (tests/test_layers.py), so the shared words live here, on layer 0. Pure: the standard library only."""
import re

NO = (r"(?:no|not|without|lacks?|lacking|missing|inget|ingen|inga|saknar|saknas|utan|ej|kein\w*|ohne|fehlt|nicht|sans|pas de|pas d['’]|aucun\w*|"
      r"sin|geen|zonder|brak|bez)")
_END = r"(?:(?<=['’])|(?!\w))"                     # "pas d'expérience": the apostrophe ends the word (N2, SEAT 45 re-check)
BEFORE = re.compile(r"(?<!\w)%s%s[^,;.]{0,25}$" % (NO, _END), re.I)
AFTER = re.compile(r"^[^,;.]{0,40}(?<!\w)(?:saknas|missing|fehlt|manque)(?!\w)", re.I)
# Opus review 2 of MATCH-TRUST2, item 5: two readings that are no denial. "not only Python but also Java" (a negation word followed by 'only' adds,
# it does not deny), and "without overruns using SAP" (the negation's clause ends where a new one starts: 'using', 'via', 'but' ...).
# 'and' / 'or' never end it: a denial covers the whole list it is said of ('no SAP or Oracle', 'not German or Danish'; MT2-FIX re-review F1).
_CONTRAST = re.compile(r"^\s*(?:only|just|merely|solely|nur|bara|endast|blott|seulement|solo|solamente|alleen|tylko)(?!\w)", re.I)
_CLAUSE = re.compile(r"(?<!\w)(?:using|via|through|by|but|while|whilst|men|genom|aber|durch|mittels|mais|"
                     r"pero|usando|mediante|maar|ale|lecz)(?!\w)", re.I)
_NEG = re.compile(r"(?<!\w)%s%s" % (NO, _END), re.I)
# SEAT 45 re-check of de39f82b, N1: an 'and' after the denial ends it when what follows is a new clause of the person's ('och har', 'and I',
# 'und ich', 'et j'ai') or a thing said to be held: a word after the thing ('truckkort finns', 'licence held', 'Staplerschein vorhanden', 'German C1',
# 'German (fluent)') or an amount before it ('und viel Oracle'). 'No SAP or Oracle' has none of these and stays one denied list.
_AND = re.compile(r"(?<!\w)(?:and|och|samt|und|sowie|et|y|e|i|en|og|oraz|ja)(?!\w)", re.I)
_NEW_CLAUSE = re.compile(r"^\s*(?:i|i've|we|har|hade|jag|ich|habe|wir|j['’]ai|je|tengo|tiene|ho|tenho|heb|ik|mam|jeg|har)(?!\w)", re.I)
_AMOUNT = re.compile(r"(?<!\w)(?:viel\w*|lots of|plenty of|much|mycket|beaucoup d\w*|mucho\w*|molto|molta|veel|dużo|paljon)(?!\w)", re.I)
_HELD = re.compile(r"^[^,;.]{0,20}?(?<![\w])(?:held|holds?|finns|vorhanden|fluent|native|flytande|modersmål|fließend|muttersprache|courant|"
                   r"fluido|fluente|nativo|vloeiend|biegły|[abc][12])(?!\w)", re.I)


def _governing(before):
    """The text between the negation word that governs the words after `before` and those words, or None when no negation does (same clause,
    within 25 characters, not 'not only', no new clause such as 'using' or 'but' between)."""
    if not BEFORE.search(before):
        return None
    tail = re.split(r"[,;.]", before)[-1][-60:]
    for m in reversed(list(_NEG.finditer(tail))):
        between = tail[m.end():]
        if len(between) > 25 or _CONTRAST.match(between) or _CLAUSE.search(between):
            continue
        return between
    return None


def _held_after_and(between, after):
    """True when an 'and' between the denial and the words starts a new clause or a held thing (N1 above)."""
    for a in _AND.finditer(between):                 # every 'and' ('and I lead': the Polish 'i' is also the English 'I')
        seg = between[a.end():]
        if _NEW_CLAUSE.match(seg) or _AMOUNT.search(seg) or _HELD.match(after):
            return True
    return False


def negated(text, start, end):
    """True when the words at text[start:end] are denied by a negation word shortly before them (in the same clause, not 'not only', not a held
    thing after 'and') or a 'missing' word shortly after (same clause)."""
    between = _governing(text[:start])
    if between is not None and not _held_after_and(between, text[end:]):
        return True
    return bool(AFTER.search(text[end:]))


_NECESSARY = (r"required|necessary|needed|essential|mandatory|compulsory|a must|a requirement|ett krav|krävs|nödvändig\w*|"
              r"erforderlich|notwendig|obligatoire|nécessaire")
_REQUIRED = re.compile(r"\b(?:" + _NECESSARY + r"|must(?: have)?|need(?:s|ed)? to|non[- ]negotiable|not optional|"
                       r"måste|skallkrav|muss)\b", re.I)
_EXEMPT = re.compile(r"\b(?:not|never|isn['’]t|aren['’]t|wasn['’]t)\s+(?:(?:strictly|absolutely)\s+)?(?:" + _NECESSARY + r")\b|"
                     r"\bno\s+(?!(?:(?:less|fewer)\s+than|matter)\b)(?:[^,;.!?\n]{1,60}\s+)?(?:" + _NECESSARY + r")\b|"
                     r"\b(?:no (?:requirement|need) (?:for|to)|(?:do(?:es)? not|do(?:es)?n['’]t) require|"
                     r"inget krav|krävs (?:inte|ej)|inte ett krav|kein(?:e|en)? (?:muss|voraussetzung)|nicht erforderlich|"
                     r"pas (?:nécessaire|obligatoire|exigé\w*)|sans obligation)\b", re.I)
_PREFERRED = re.compile(r"\b(?:prefer(?:red|ably)|desirable|optional|ideally|nice[- ]to[- ]have|a plus|bonus|advantage(?:ous)?|"
                        r"an asset|beneficial|helpful|meriterande|önskvärt|gärna|ett plus|en fördel|von vorteil|wünschenswert|"
                        r"idealerweise|gerne|un atout|souhaité\w*|idéalement|valorable|mile widzian\w*)\b", re.I)
_QUALIFIER_ONLY = re.compile(r"^\s*(?:also\s+)?(?:not\s+(?:" + _NECESSARY + r")|preferred|optional|meriterande)\W*$", re.I)
_REQUIREMENT_BREAKS = re.compile(r"(?P<open>[(\[])|(?P<close>[)\]])|(?P<sentence>[;\n]+|[.!?](?=\s|$))|"
                                 r"(?P<join>[,–—]\s*(?:(?:and|but|while|whereas|och|men|und|aber|et|mais)\s+)?|"
                                 r"\s+(?:and|but|while|whereas|as well as|och|samt|men|und|aber|et|mais)\s+)", re.I)


_ABBREVIATION = re.compile(r"\b(?:Dr|Mr|Mrs|Ms|Prof|St|vs|e\.g|i\.e|t\.ex|(?:[A-Z]\.)+[A-Z])\.$")

def requirement_status(text):
    """The advert's own qualification of this clause, or an empty string when it gives no explicit cue."""
    if any(not negated(text, m.start(), m.end()) for m in _PREFERRED.finditer(text)):
        return "preferred"
    if _EXEMPT.search(text):
        return "not_required"
    if _REQUIRED.search(text):
        return "required"
    return ""


def _requirement_parts(text, start, end, joins):
    """Cut coordinated clauses with independent cues, keeping a language list or a bare qualifier together."""
    for m in joins:
        left, right = text[start:m.start()].strip(), text[m.end():end].strip()
        if not left or not right or _QUALIFIER_ONLY.match(right):
            continue
        if requirement_status(left) and requirement_status(right):
            yield left
            start = m.end()
    if tail := text[start:end].strip(" \t\r\n;"):
        yield tail


def requirement_clauses(text):
    """Return original advert clauses and their explicit statuses, retaining lists and bracketed examples."""
    text = str(text or "")
    start, depth, joins = 0, 0, []
    for m in _REQUIREMENT_BREAKS.finditer(text):
        if m.lastgroup == "open":
            depth += 1
        elif m.lastgroup == "close":
            depth = max(0, depth - 1)
        elif depth == 0 and m.lastgroup == "join":
            joins.append(m)
        elif depth == 0:
            if m.group() == "." and _ABBREVIATION.search(text, max(start, m.end() - 24), m.end()):
                continue
            for part in _requirement_parts(text, start, m.end(), joins):
                yield part, requirement_status(part)
            start, joins = m.end(), []
    for part in _requirement_parts(text, start, len(text), joins):
        yield part, requirement_status(part)
