"""The rules reader for an advert's requirements (BM.7, S74 E9 / S45 E9): no AI, no network. It reads the advert's own lists: the bullet lines under a heading about
what the job asks, never the lines under about-us or benefits headings. Each item is the advert's own words (their_words = ask), so the panel can show them as a quote.
Rules kept here, each with a test:
- an advert under MIN_ADVERT characters has no text to read (only a title or an extract is known): nothing is read;
- a heading about benefits, the company or applying switches reading off until the next heading;
- 'desirable', 'preferred', 'nice to have', 'bonus' and 'plus' headings give nice-to-haves, every other asking heading gives must-haves, except a line that calls itself a bonus, an advantage, a plus or preferred (R69-5);
- one line like 'Requirements: a; b; c.' (a heading word, a colon, two or more items split by semicolons) is read as that list; no semicolons, nothing is split;
- Swedish headings are read the same way (Krav, Kvalifikationer, Arbetsuppgifter, Om dig; Meriterande is nice-to-have; Om oss, Vi erbjuder, Ansökan switch reading off), and a Swedish advert with no list gives the sentences that say what is asked in so many words
  (behöver, måste, ska/bör ha/kunna, krävs, förväntas, Vi söker dig som), one need per clause ('Du behöver ha ... och du måste kunna ...' is two) (R140-1); an English advert with no lists is never guessed at here
  (jf.evidence.reader.sentences_that_ask reads its sentences clause by clause, never the firm talking about itself, never a bonus);
- asks() never gives a nice-to-have (must False: Meriterande, a bonus, an advantage) as something the advert asks for (R140-2);
- with no lists at all nothing is guessed: the answer is [] and the screen says so.
Returns [{ask, must, their_words}] in advert order, at most MAX_ITEMS."""
import re

from jf import negation

MIN_ADVERT = 400
MAX_ITEMS = 20
MIN_WORDS, MAX_WORDS = 2, 30
BULLET = re.compile(r"^\s*(?:[-*•·–—]|\d{1,2}[.)])\s+(.*\S)\s*$")
SKIP = re.compile(r"about\s+(us|the\s+(company|team|role))|who\s+we\s+are|benefit|we\s+offer|what\s+you.?ll\s+get|perks|salary|how\s+to\s+apply|apply|equal\s+opportunit|our\s+(values|culture|story)|om\s+oss|om\s+företaget|vilka\s+vi\s+är|vi\s+erbjuder|förmåner|lön\b|ansök|kontakt|anställningsvillkor", re.I)
NICE = re.compile(r"desirable|preferred|nice\s+to\s+have|bonus|\bplus\b|ideally|an\s+advantage|would\s+be\s+great|meriterande|önskvärt|är\s+en\s+fördel", re.I)
# a single line that says of itself it is not required ('Another European language is a bonus') is a nice-to-have even under a Requirements heading (R69-5)
ITEM_NICE = re.compile(r"\b(?:bonus|an?\s+advantage|advantageous|a\s+plus|nice\s+to\s+have|desirable|preferred|preferably|ideally|would\s+be\s+(?:great|helpful|an?\s+\w+)|an?\s+asset|not\s+(?:required|essential)|meriterande|är\s+(?:en\s+)?(?:stor\s+)?fördel|önskvärt|ett\s+plus)\b", re.I)
ASKS = re.compile(r"require|essential|must|looking\s+for|you\s+have|you.?ll\s+have|you\s+are|what\s+you|skills|qualif|experience|responsib|you\s+will|you.?ll|the\s+role|duties|about\s+you|krav|kvalifikation|vi\s+söker|din\s+profil|om\s+dig|arbetsuppgifter|ansvar|erfarenhet|kompetens|du\s+har|du\s+är|du\s+kommer|rollen", re.I)
PROSE_SV = re.compile(r"\b(?:behöver|måste|(?:ska|bör)\s+(?:också\s+|även\s+|gärna\s+)?(?:ha|kunna|vara|behärska)|krävs|förväntas|vi\s+söker\s+dig\s+som)\b", re.I)
# R140-1: two asks in one sentence ('Du behöver ha ... och du måste kunna ...') are two needs: cut before the second clause (Swedish and English)
CLAUSE_SV = re.compile(r",?\s+(?:och|samt)\s+(?=(?:du\s+|ni\s+)?(?:ska|måste|behöver|bör)\b)", re.I)
# R142-1: the modal lead is not part of the need ('Du behöver ha lett personal' -> 'Lett personal', 'Du måste kunna arbeta' -> 'Kunna arbeta'), as the English lead is dropped
LEAD_SV = re.compile(r"^(?:du|ni)\s+(?:behöver|måste|ska|bör)(?:\s+(?:också|även|gärna))?(?:\s+ha\b)?\s+", re.I)
CLAUSE_EN = re.compile(r",?\s+(?:and|as\s+well\s+as)\s+(?=you\s+(?:must|need|should|will|have|are|can)\b)", re.I)


def _heading(line):
    """The heading text of a line that is one (short, no bullet, no full stop at the end), else ''."""
    t = line.strip().rstrip(":").strip()
    if not t or BULLET.match(line) or len(t) > 60 or t.endswith((".", "!", "?", ",", ";")) or len(t.split()) > 8:
        return ""
    return t


INLINE = re.compile(r"^\s*([A-Za-zÅÄÖåäö][A-Za-zÅÄÖåäö /&'’-]{2,50}?)\s*:\s+(\S.*;.*\S)\s*$")


def _inline(line):
    """'Requirements: a; b; c.' in one line -> (mode, [items]); (None, []) for any other line. Needs a heading word before the colon and at least two items split by semicolons."""
    m = INLINE.match(line)
    if not m or len(m.group(1).split()) > 8 or SKIP.search(m.group(1)):
        return None, []
    head = m.group(1)
    mode = "nice" if NICE.search(head) else "must" if ASKS.search(head) else None
    if mode is None:
        return None, []
    parts = [" ".join(p.split()).rstrip(".") for p in m.group(2).split(";")]
    parts = [p for p in parts if p]
    return (mode, parts) if len(parts) >= 2 else (None, [])


def _items(text, default_must, room):
    out = []
    for item, status in negation.requirement_clauses(text):
        if status == "not_required" or not MIN_WORDS <= len(item.split()) <= MAX_WORDS:
            continue
        must = status == "required" or (not status and default_must and not ITEM_NICE.search(item))
        out.append({"ask": item, "must": must, "their_words": item})
    return out[:max(0, room)]


def read(advert):
    text = str(advert or "")
    if len(text) < MIN_ADVERT:
        return []
    out, mode = [], None            # mode: None (before any heading: not read), "must", "nice", "off"
    for line in text.splitlines():
        imode, parts = _inline(line)
        if imode:
            for item in parts:
                out.extend(_items(item, imode == "must", MAX_ITEMS - len(out)))
            continue
        h = _heading(line)
        if h:
            mode = "off" if SKIP.search(h) else "nice" if NICE.search(h) else "must" if ASKS.search(h) else "off"
            continue
        m = BULLET.match(line)
        if not m or mode in (None, "off"):
            continue
        item = " ".join(m.group(1).split())
        out.extend(_items(item, mode == "must", MAX_ITEMS - len(out)))
        if len(out) >= MAX_ITEMS:
            break
    return out or _prose(text)


def read_job(job):
    """The requirements of a job as every screen shows them (R71-12): the advert's own lists (read), else the lines the card's Full assessment shows under
    'Required experience' (jf.core.section_lines, then the requirements text the source gave), so the chip, Your evidence and the card never disagree. [] only when
    none of them has a line. Nothing is read from an advert under MIN_ADVERT characters."""
    job = job or {}
    advert = job.get("advert") or job.get("description") or ""
    got = read(advert)
    if got or len(str(advert)) < MIN_ADVERT:
        return got
    from jf.core import section_lines, text_lines
    lines = section_lines(advert)["req"]
    if not lines:
        for chunk in text_lines(str(job.get("requirements") or "")).splitlines():
            cut = chunk.rstrip().endswith(("...", "…"))                          # a source that cut its own text: the last piece is a fragment
            parts = [x for x in re.split(r"\s*(?:\.\.\.|…|;|(?<=\w{3}[.!?])\s+(?=[A-Z0-9]))\s*", chunk) if x.strip()]
            lines.extend(parts[:-1] if cut and len(parts) > 1 else parts)
    out = []
    for line in lines:
        item = " ".join(line.split()).lstrip("-*•·–— ").strip(" .…")
        out.extend(_items(item, True, MAX_ITEMS - len(out)))
    return out


def _prose(text):
    """A Swedish advert written as running text: the sentences that say what is asked in so many words (PROSE_SV), none that offer or ask to apply. [] for anything else."""
    out = []
    for sentence, _ in negation.requirement_clauses(" ".join(text.split())):
        for s in CLAUSE_SV.split(sentence.strip()):
            s = s.strip()
            s = s[:1].upper() + s[1:]
            status = negation.requirement_status(s)
            if status != "not_required" and PROSE_SV.search(s) and not SKIP.search(s) and MIN_WORDS <= len(s.split()) <= MAX_WORDS:
                ask = LEAD_SV.sub("", s).rstrip(".!?").strip()
                ask = ask[:1].upper() + ask[1:] if len(ask.split()) >= MIN_WORDS else s.rstrip(".!?")
                out.append({"ask": ask, "must": status == "required" or (not status and not ITEM_NICE.search(s)), "their_words": s})
        if len(out) >= MAX_ITEMS:
            break
    return out[:MAX_ITEMS]


NEED_SENTENCE = re.compile(r"\b(?:must|should|need|know\s+how\s+to|expected\s+to|needs|require[sd]?|essential|experience[ds]?|skills?|skilled|ability|able\s+to|knowledge|proven|qualified|you(?:'ll|\s+will)\s+have|you\s+have|you\s+are|looking\s+for)\b", re.I)
ABOUT_SENTENCE = re.compile(r"\b(?:benefits?|salary|apply|applications?|perks|holiday|pension|discount|equal\s+opportunit\w*|we\s+offer|we\s+provide|join\s+us)\b", re.I)
LEAD_YOU = re.compile(r"^(?:you(?:'ll|\s+will|\s+must|\s+should|\s+need\s+to|\s+have|\s+are|\s+can)?(?:\s+also)?(?:\s+have)?|we(?:'re|\s+are|\s+need)\s+(?:looking\s+for\s+)?(?:someone|a\s+person|people)\s+(?:who|with)(?:\s+(?:can|has|have))?|the\s+successful\s+candidate\s+(?:will|must)(?:\s+have)?)\s+", re.I)
WE_TALK = re.compile(r"^(?:we|our|the\s+(?:company|firm|team|business))\b", re.I)
FALLBACK_MOST = 6


def sentences_that_ask(advert, most=FALLBACK_MOST):
    """The fallback for an advert with no requirements list (J-H2, R112-4): its own sentences that say what the person needs (must, need, experience, skills, able to, you will have ...), never
    a sentence about benefits, pay or applying; the person-talk 'You will have' is dropped from the front. Nothing is invented: every item is the advert's own words."""
    text = str(advert or "")
    if len(text) < MIN_ADVERT:
        return []
    out = []
    for sentence, _ in negation.requirement_clauses(text):
        for raw in CLAUSE_EN.split(" ".join(sentence.split())):
            s = raw.strip(" -*•")
            status = negation.requirement_status(s)
            if not (MIN_WORDS + 2 <= len(s.split()) <= MAX_WORDS) or ABOUT_SENTENCE.search(s) or not NEED_SENTENCE.search(s):
                continue
            if status in ("preferred", "not_required") or (not status and ITEM_NICE.search(s)):
                continue
            if WE_TALK.match(s) and not LEAD_YOU.match(s):          # the firm talking about itself ('We are growing and need a manager'), not about the person
                continue
            s = LEAD_YOU.sub("", s).rstrip(".!?;").strip()
            if len(s.split()) >= MIN_WORDS + 1 and s not in out:
                out.append(s[:1].upper() + s[1:])
        if len(out) >= most:
            break
    return out[:most]


def asks(items, advert, most=8):
    """J-H2: THE one list of what an advert asks for, used by the letter box and by the no-AI Tailor questions: the kept AI reading when there is one, else the rules reader above, else its
    own sentences that say what the person needs (an advert with no requirements list); each as one short line, none twice, at most `most`. Reads only; no AI."""
    out, seen = [], set()
    for i in (list(items) if items else read(advert) or [{"ask": s} for s in sentences_that_ask(advert)]):
        if i.get("must") is False:            # R140-2: a nice-to-have ('Meriterande', 'is a bonus') is not asked as if the advert required it
            continue
        t = " ".join(str(i.get("ask") or "").split())
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out[:most]
