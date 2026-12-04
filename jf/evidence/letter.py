"""A grounded cover letter and spoken pitch (BENCHMARK row BM.5; S24 'Cover letter and pitch', J4.2). Job Finder's own rule, no list to borrow.
The letter is put together from the person's OWN words only: the lines of their confirmed experience entries and the lines of their CV that answer the advert, each
used exactly as written, joined by a few fixed sentences (the opening, the close). Nothing is reworded, so every sentence has a source, and check.check_before_sending()
lists each one with where it came from (From you / From your CV / Fixed). A line the person has not confirmed is never used, and 'something similar' is never written as
done. Nothing matching the advert gives a short letter and `needs_more`: the person is told, the letter is not padded.
The same list checks a letter the person (or an AI the person chose) wrote or edited: trace_text(). The AI-written version of S24 (D-34/D-37) sits on top of this: whatever
it writes must pass trace_text() before 'Use this one'. No AI, no network, nothing written to disk here."""
import re

from . import check as _check
from . import fit as _fit

GREETING = "Dear hiring team,"
SIGNOFF = "Kind regards,"
CLOSE = "I would welcome the chance to talk about the role."
PITCH_WORDS = 90                 # a spoken pitch: about 30 seconds
GREETING_LINE = re.compile(r"(?i)^\s*(kind regards,?|best regards,?|yours (sincerely|faithfully),?|sincerely,?|best wishes,?|regards,?)\s*$")


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if s.strip()]


# The fixed sentences of a letter in each language (B7, audit 18): the opening, the close, the pitch lead and the sentence that names the advert's need before the
# person's own line answers it (B6). The need is quoted in the advert's own words, so nothing is invented. Greeting and sign-off: FIXED_GREETINGS below.
FIXED_TEXT = {
    "en": {"opening": "I am writing to apply for the {title} role at {employer}.", "opening_plain": "I am writing to apply for the {title} role.",
           "close": CLOSE, "pitch": "I would like to be considered for the {title} role.", "need": 'The advert asks for "{need}".'},
    "sv": {"opening": "Jag söker tjänsten som {title} hos {employer}.", "opening_plain": "Jag söker tjänsten som {title}.",
           "close": "Jag välkomnar möjligheten att prata om tjänsten.", "pitch": "Jag vill gärna komma i fråga för tjänsten som {title}.", "need": 'Annonsen efterfrågar "{need}".'},
    "de": {"opening": "Hiermit bewerbe ich mich um die Stelle als {title} bei {employer}.", "opening_plain": "Hiermit bewerbe ich mich um die Stelle als {title}.",
           "close": "Über die Gelegenheit, mit Ihnen über die Stelle zu sprechen, würde ich mich freuen.", "pitch": "Ich möchte mich gern für die Stelle als {title} bewerben.",
           "need": 'Die Anzeige nennt: "{need}".'},
    "es": {"opening": "Le escribo para presentar mi candidatura al puesto de {title} en {employer}.", "opening_plain": "Le escribo para presentar mi candidatura al puesto de {title}.",
           "close": "Agradecería la oportunidad de hablar sobre el puesto.", "pitch": "Me gustaría que consideraran mi candidatura para el puesto de {title}.",
           "need": 'El anuncio pide: "{need}".'},
    "nl": {"opening": "Hierbij solliciteer ik naar de functie van {title} bij {employer}.", "opening_plain": "Hierbij solliciteer ik naar de functie van {title}.",
           "close": "Ik bespreek de functie graag met u.", "pitch": "Ik word graag overwogen voor de functie van {title}.", "need": 'De vacature vraagt: "{need}".'},
    "fr": {"opening": "Je vous écris pour poser ma candidature au poste de {title} chez {employer}.", "opening_plain": "Je vous écris pour poser ma candidature au poste de {title}.",
           "close": "Je souhaiterais pouvoir échanger avec vous à propos du poste.", "pitch": "Je souhaite que ma candidature au poste de {title} soit retenue.",
           "need": "L'annonce demande : \"{need}\"."},
}


def _t(language):
    return FIXED_TEXT.get(language) or FIXED_TEXT["en"]


def opening(title, employer="", language="en"):
    t = _t(language)
    return (t["opening"] if employer else t["opening_plain"]).format(title=title, employer=employer)


def pitch_lead(title, language="en"):
    return _t(language)["pitch"].format(title=title)


def close_line(language="en"):
    return _t(language)["close"]


def need_text(need):
    """A requirement as it is quoted in the linking sentence: one line, no closing full stop, no sentence break inside it."""
    t = re.sub(r"\s+", " ", str(need or "")).strip().rstrip(".;:!?,")
    return re.sub(r"[.!?]\s", ", ", t)


def need_line(need, language="en"):
    return _t(language)["need"].format(need=need_text(need))


_NEED_PATTERNS = []


def is_need_line(sentence):
    """True for the program's own linking sentence in any language ('The advert asks for "..."'): the quoted words are the advert's, not a claim by the person."""
    if not _NEED_PATTERNS:
        for t in FIXED_TEXT.values():
            head, _sep, tail = t["need"].partition("{need}")
            _NEED_PATTERNS.append(re.compile("^" + re.escape(head) + r".+" + re.escape(tail) + "$"))
    return any(p.match(sentence.strip()) for p in _NEED_PATTERNS)


def fixed_lines(title, employer="", requirements=()):
    """Every fixed sentence of every language (the person may have chosen any letter language), the English ones first, plus the linking sentence of each requirement."""
    out = []
    for lang in FIXED_TEXT:
        out += [opening(title, employer, lang), close_line(lang), pitch_lead(title, lang)]
        out += [need_line(r, lang) for r in requirements or [] if str(r).strip()]
    return tuple(out) + (GREETING, SIGNOFF)


def _end(s):
    s = s.strip()
    return s if s[-1:] in ".!?" else s + "."


DATE_SPAN = re.compile(r"\b(?:19|20)\d\d\s*[-\u2013\u2014]\s*(?:now|present|today|(?:19|20)\d\d)\b", re.I)


def _without_heading(source, text):
    """B5 (audit 18): a CV line that is a label ('Profile: Software engineer with ...') or a job heading ('Senior Engineer, Acme 2020-now: owned the billing API ...') gives
    only the part after the colon, and only when that is 3 to 40 words on its own; a heading with nothing after it is not a letter line. An answer the person typed
    themselves (source 'you') is left exactly as it is."""
    if source != "cv":
        return text
    head, sep, tail = text.partition(":")
    if sep and tail.strip():
        words = len(tail.split())
        if 3 <= words <= 40 and (len(head.split()) <= 12):
            return tail.strip()
    if DATE_SPAN.search(text) and not sep:
        return ""
    return text


PAST_VERBS = {"led", "ran", "built", "cut", "won", "wrote", "taught", "grew", "drove", "sold", "spent", "made", "set", "held", "began", "brought", "chose", "dealt", "found",
              "gave", "got", "kept", "knew", "left", "met", "paid", "put", "read", "saw", "sent", "shaped", "took", "told", "thought", "understood", "became", "oversaw", "undertook"}


def first_person(text, language="en"):
    """B4 (audit 18): 'Led a team of six teachers' -> 'I led a team of six teachers' when the line starts with a past-tense verb (English only). The check accepts
    exactly this form of a source line (jf/evidence/check.py), so the sentence stays the person's own line."""
    first = (text.split(None, 1) or [""])[0]
    low = first.lower()
    if language != "en" or not first[:1].isupper() or not (low in PAST_VERBS or (low.endswith("ed") and len(low) > 3)):
        return text
    return "I " + first[:1].lower() + text[1:]


def _is_fragment(text):
    """R137-15: a line that begins in lower case is the tail of a list or a broken line ('rotas, suppliers, onboarding and customer questions'), not a sentence of its own, so the letter
    and the pitch never use it as one. A first word with a capital inside it ('iOS', 'eBay') is a name and stays."""
    first = (str(text).split(None, 1) or [""])[0].lstrip("\"'([“‘")
    return bool(first) and first[:1].islower() and not any(ch.isupper() for ch in first[1:])


def _units(rows, max_lines):
    """The lines that answer the advert, must-haves first, each once: [{text, source, statement}]. Only a CV line or a confirmed entry; never 'something similar'."""
    out, seen = [], set()
    for r in _fit.ordered(rows):
        if r["source"] not in ("cv", "you") or r["verdict"] not in ("covered", "partly") or r.get("strength") == "similar":
            continue
        text = _without_heading(r["source"], (r["line_full"] or "").strip())
        if not text or not 3 <= len(text.split()) <= 40 or text.lower() in seen or _is_fragment(text):
            continue
        seen.add(text.lower())
        out.append({"text": text, "source": r["source"], "statement": r["statement"], "need": r.get("text") or ""})
        if len(out) >= max_lines:
            break
    return out


def evidence_text(units, language="en"):
    """B4, B6: each of the person's lines, in the first person, after one sentence that quotes the advert's need it answers."""
    parts = []
    for u in units:
        if u.get("need"):
            parts.append(need_line(u["need"], language))
        parts.append(_end(first_person(u["text"], language)))
    return " ".join(parts)


def compose(bank, cv_text, requirements, title, employer="", name="", bridge="", greeting=None, signoff=None, max_lines=4, language="en"):
    """-> {text, paragraphs[{kind, text}], words, lines_used, covered, total, needs_more, pitch{text, check}, check}.
    `requirements`: the advert's requirements as plain texts. `bridge`: the person's own reason-for-the-move sentence (a confirmed entry, e.g. from
    angles.Angles.bridge_text); a bridge that is not a confirmed entry stays in the letter but makes `check` blocked, so nobody sends it by mistake."""
    reqs = [_fit.requirement(t, True) for t in requirements or [] if str(t).strip()]
    ev = _fit.evidence_for("letter", reqs, bank, None, cv_text)
    units = _units(ev["rows"], max_lines)
    language = language if language in FIXED_TEXT else "en"
    greeting = greeting or FIXED_GREETINGS[language][0]
    signoff = signoff or FIXED_GREETINGS[language][1]
    paragraphs = [{"kind": "greeting", "text": greeting}, {"kind": "opening", "text": opening(title, employer, language)}]
    if bridge and bridge.strip():
        paragraphs.append({"kind": "bridge", "text": _end(bridge)})
    if units:
        paragraphs.append({"kind": "evidence", "text": evidence_text(units, language)})
    paragraphs.append({"kind": "close", "text": close_line(language)})
    paragraphs.append({"kind": "signoff", "text": signoff + (("\n" + name.strip()) if name and name.strip() else "")})
    body = [p["text"] for p in paragraphs if p["kind"] in ("opening", "bridge", "evidence", "close")]
    body_sentences = [x for t in body for x in sentences(t)]
    fixed = fixed_lines(title, employer, requirements) + tuple(x for x in body_sentences if is_need_line(x))
    check = _check.check_before_sending(body_sentences, bank, cv_text, fixed=fixed)
    text = "\n\n".join(p["text"] for p in paragraphs)
    return {"text": text, "paragraphs": paragraphs, "words": len(text.split()), "lines_used": len(units), "covered": ev["covered"], "total": ev["total"],
            "needs_more": not units, "few": len(units) if len(units) == 1 else 0, "check": check, "language": language, "pitch": pitch(bank, cv_text, title, employer, bridge, units, language, requirements)}


def pitch(bank, cv_text, title, employer="", bridge="", units=(), language="en", requirements=()):
    """About 30 seconds spoken: the reason for the move (if there is one), the strongest lines, and one fixed sentence. Only sentences of the letter, never new ones."""
    parts = [pitch_lead(title, language)]
    if bridge and bridge.strip():
        parts.append(_end(bridge))
    for u in units:
        line = _end(first_person(u["text"], language))
        if len(" ".join(parts + [line]).split()) > PITCH_WORDS or len(parts) >= (5 if bridge else 4):
            break
        parts.append(line)
    text = " ".join(parts)
    check = _check.check_before_sending([s for t in parts for s in sentences(t)], bank, cv_text, fixed=fixed_lines(title, employer, requirements))
    return {"text": text, "words": len(text.split()), "check": check}


TITLE_WORDS = {"chief", "president", "officer", "head", "lead", "senior", "professor", "founder", "owner", "certified", "licensed", "qualified", "chair", "chairman", "partner",
               "principal"}
NOTICE = "Add your name in Settings so the sign-off can be checked."
GREETING_WORDS = {"dear", "hej", "hello", "hi", "hallo", "hei", "hola", "ciao", "bonjour", "goddag", "hey", "greetings"}
NOT_A_GREETING = {"i", "am", "my", "me", "we", "have", "has", "had", "was", "were", "is", "are", "led", "worked", "hold", "holds", "held", "managed", "built", "ran", "run", "won"}
PARTICLES = {"van", "der", "den", "de", "von", "af", "bin", "ibn", "la", "le", "du", "da", "di", "del", "al", "el", "ten", "ter", "zu", "of"}
NAME_WORD = re.compile(r"^[A-Z][A-Za-z'’-]*$")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_ONLY = re.compile(r"^[\s+()\d.-]{7,}$")


def _job_words(generic=True):
    """Words that name a job or a level, from packs/role_words.json (data, not code), plus TITLE_WORDS. generic=False leaves out the pack's level words and generic job nouns (a greeting may say 'Hiring Manager')."""
    import json
    from pathlib import Path
    try:
        with open(Path(__file__).resolve().parent.parent.parent / "packs" / "role_words.json", encoding="utf-8-sig") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    out = set(TITLE_WORDS) | ({str(x).lower() for x in d.get("level_words", [])} if generic else set())
    for k in ("specific", "generic") if generic else ("specific",):
        out |= {str(x).lower() for x in (d.get("role_nouns") or {}).get(k, [])}
    for g in d.get("groups", []):
        out |= {str(x).lower() for x in g.get("words", [])}
    return out


# The program's own greeting and sign-off of every language: the same table as jf/letter_language.py GREETINGS (a test keeps them equal; an evidence module may not import it).
FIXED_GREETINGS = {"en": ("Dear hiring team,", "Kind regards,"), "sv": ("Hej,", "Med vänliga hälsningar,"), "de": ("Sehr geehrte Damen und Herren,", "Mit freundlichen Grüßen,"),
                   "es": ("Estimado equipo de selección:", "Atentamente,"), "nl": ("Beste selectieteam,", "Met vriendelijke groet,"), "fr": ("Madame, Monsieur,", "Cordialement,")}


def _known_fixed_lines():
    return {x.casefold() for pair in FIXED_GREETINGS.values() for x in pair}


def _bare(line):
    """True for a greeting or closing line and nothing else: it ends with a comma, holds up to four words (six after 'Dear'), no verb of a claim and no job or level word
    ('Hej Anna,', 'Hi team,', 'Dear Anna van der Berg,', 'Dear Hiring Manager at Example Ltd,', 'Kind regards,'). A claim after the comma is not part of it."""
    t = line.strip()
    if t.casefold() in _known_fixed_lines():                  # the program's own greeting and sign-off of every language (B3, audit 18)
        return True
    words = re.findall(r"[^\s,]+", t)
    low = [w.lower() for w in words]
    greeting = bool(low) and low[0] in GREETING_WORDS
    if not t.endswith(","):
        if not (greeting and len(words) <= 3 and not re.search(r"[.!?]", t)):         # 'Dear Sam Example' with no comma
            return False
    if not words or len(words) > (6 if greeting else 4) or set(low) & NOT_A_GREETING:
        return False
    return not (set(low) & _job_words(generic=not greeting))


def _strip_greeting(line):
    """'Dear hiring team, I am ...' -> 'I am ...': the greeting words before the first comma are dropped, what follows is still a sentence to trace."""
    m = re.match(r"^\s*([^,\n]*),\s*(.*)$", line)
    if m and m.group(2) and m.group(1).split() and m.group(1).split()[0].lower() in GREETING_WORDS and _bare(m.group(1) + ","):
        return m.group(2)
    return line


def _contact_only(line):
    rest = EMAIL.sub(" ", line)
    rest = re.sub(r"[|,;/\s]+", " ", rest).strip()
    return not rest or bool(PHONE_ONLY.match(rest))


def _is_signature(line, name=""):
    """The sign-off name line. With the person's name known it is that name and nothing else. Without it: 2 to 5 words, each a capitalised word or a name particle
    ('van', 'der', 'bin'), none naming a job or a level and none an all-capitals acronym ('CEO of NASA', 'Chief Executive', 'Sam Example CEO' are claims)."""
    words = line.split()
    if name.strip():
        return " ".join(words).lower() == " ".join(name.split()).lower()
    jobs = _job_words()
    if not 2 <= len(words) <= 5 or not (NAME_WORD.match(words[0]) and NAME_WORD.match(words[-1])):
        return False
    return all((w.lower() in PARTICLES and w.lower() != "of") or (NAME_WORD.match(w) and w.lower() not in jobs and not (len(w) > 1 and w.isupper())) for w in words)


GLUED = re.compile(r"^((?:[A-Z][A-Za-z'\u2019-]*\s+){1,3}[A-Z][A-Za-z'\u2019-]*)\s+((?:I|My|We|Our)\b.*)$")


def _unglue(line, name=""):
    """'Sam Example I won an award.' (a sentence typed straight after the sign-off name) -> 'I won an award.', so the sentence is named on its own. With the name
    known the name is cut off exactly; without it, two to four capitalised words followed by I, My, We or Our are taken for a name."""
    n = " ".join(name.split())
    t = line.strip()
    if n and t.lower().startswith(n.lower() + " ") and t[len(n):].strip():
        return t[len(n):].strip()
    m = GLUED.match(t) if not n else None
    return m.group(2) if m else line


def trace_text(text, bank, cv_text, title="", employer="", name="", requirements=()):
    """The 'Check before sending' list for a letter as it now stands (written or edited by the person, or by an AI they chose): a bare greeting, a bare closing and the
    sign-off name are not facts; every other sentence needs a source. A line holding only an e-mail address or a phone number is not a fact either.
    -> check.check_before_sending()'s answer plus `notice`: set when the sign-off was passed on its shape because no name is known to compare with."""
    lines = [ln for ln in (text or "").splitlines() if ln.strip() and not _contact_only(ln)]
    lines = [_unglue(_strip_greeting(ln), name) for ln in lines if not (_bare(ln) or GREETING_LINE.match(ln))]
    body = [s for ln in lines if ln.strip() for s in sentences(ln)]
    sig = body[-1:] if body and _is_signature(body[-1], name) else []
    body = body[:len(body) - len(sig)] if sig else body
    out = _check.check_before_sending(body, bank, cv_text, fixed=fixed_lines(title or "this", employer, requirements) + tuple(x for x in body if is_need_line(x)))
    out["notice"] = NOTICE if sig and not name.strip() else ""
    return out


# ------------------------------------------------------------------------------------------------ an AI-written letter (D-34/D-37)
def evidence_units(bank, cv_text, requirements, max_lines=4):
    """The lines that answer the advert (the same choice compose() makes): [{text, source, statement}], and the evidence view they came from."""
    reqs = [_fit.requirement(t, True) for t in requirements or [] if str(t).strip()]
    ev = _fit.evidence_for("letter", reqs, bank, None, cv_text)
    return _units(ev["rows"], max_lines), ev


def _words_of(text):
    return {w.lower() for w in re.findall(r"[\w'\u2019-]+", text or "")}


def _numbers_of(text):
    return {re.sub(r"\D", "", n) for n in re.findall(r"\d[\d,.:/-]*", text or "")} - {""}


PRONOUNS = {"i", "i'm", "i've", "i'd", "i'll", "jag", "ich"}


def unsupported_facts(sentence, corpus):
    """The facts of one sentence that are in no source text: numbers and years, capitalised names (not the first word), and words that name a job or a level."""
    words, nums = _words_of(corpus), _numbers_of(corpus)
    miss = sorted(n for n in _numbers_of(sentence) if n not in nums)
    tokens = re.findall(r"[\w'\u2019-]+", sentence)
    for i, w in enumerate(tokens):
        low = w.lower()
        if low in words or w.isdigit() or low.replace("\u2019", "'") in PRONOUNS:      # "I" is never a fact (B3, audit 18)
            continue
        if (i > 0 and w[:1].isupper()) or low in _job_words():
            miss.append(w)
    return miss


ENGLISH_STOP = frozenset("""a an the and or but nor so yet of in on at to for from by with without about as into onto over under between through during before after
above below up down out off again further then once here there when where why how all any both each few more most other some such no not only own same than too very can
will just should now is am are was were be been being have has had having do does did doing would could might must shall may i me my mine myself we us our ours you your he him
his she her it its they them their this that these those who whom which what whose if because while until also""".split())
LETTER_WORDS = frozenset("""bring offer apply applying application forward looking look welcome chance talk discuss role position opportunity write writing wrote
interested motivated glad happy pleased eager keen delighted like hope believe contribute contributing join joining move moving fit fits suit suits""".split())


def _stop_words():
    """Function words (English here, the five other languages from packs/function_words.json) and the few words of a letter that claim nothing."""
    out = set(ENGLISH_STOP) | set(LETTER_WORDS)
    import json
    from pathlib import Path
    try:
        with open(Path(__file__).resolve().parent.parent.parent / "packs" / "function_words.json", encoding="utf-8-sig") as f:
            for words in (json.load(f).get("languages") or {}).values():
                out |= {str(w).lower() for w in words}
    except (OSError, ValueError, AttributeError):          # a missing pack leaves English only
        pass
    return out


def _stem(w):
    return w[:6] if len(w) > 6 else w


def _content(sentence):
    """The words of a sentence that can carry a claim: not a function word, not a pronoun, not a letter word."""
    stop = _stop_words()
    out = []
    for w in re.findall(r"[\w'’-]+", sentence or ""):
        low = w.lower().replace("’", "'")
        low = re.sub(r"'s$", "", low).strip("'-")
        if low and low not in stop and low not in PRONOUNS:
            out.append(low)
    return out


def _line_words(line):
    return {_stem(w) for w in _content(line)}


def _split_lines(*texts):
    out = []
    for t in texts:
        for ln in str(t or "").splitlines():
            for s in sentences(ln) or [ln]:
                if s.strip():
                    out.append(s.strip())
    return out


def ground_ai_sentence(sentence, person_lines, advert_text="", named=""):
    """B1/B2 (audit 18). -> (state, label, missing): state 'one' (every content word, number and name is in ONE line of the person's own sources), 'mixed' (all are
    in the person's lines but not in one: shown as 'check it', not blocked), 'advert' (something only the advert says), or 'none' (something no source says).
    A number must stand in a line that also holds at least half of the sentence's other content words, so '900 engineers and a budget of 180 million' built from a
    latency line and a role line is refused. `named` (job title, employer) may be named, never claimed. The advert may be named but never vouches for the person."""
    words = _content(sentence)
    if not words:
        return "one", "", []
    line_sets = [(ln, _line_words(ln)) for ln in person_lines]
    union = set().union(*[ws for _l, ws in line_sets]) if line_sets else set()
    named_set = {_stem(w) for w in _content(named)}
    advert_set = {_stem(w) for w in _content(advert_text)}
    missing, from_advert = [], []
    for w in words:
        st = _stem(w)
        if st in union or st in named_set:
            continue
        (from_advert if st in advert_set else missing).append(w)
    if missing:
        return "none", "Not in your CV or your saved answers: " + ", ".join(dict.fromkeys(missing[:4])), missing
    if from_advert:
        return "advert", "This is from the advert, not from you: have you done it? Add it to your answers first: " + ", ".join(dict.fromkeys(from_advert[:4])), from_advert
    stems = [_stem(w) for w in words]
    numbers = [st for st in stems if any(ch.isdigit() for ch in st)]
    for st in numbers:
        others = [x for x in stems if x != st and x not in numbers]
        holders = [ws for _l, ws in line_sets if st in ws]
        if others and holders and not any(sum(1 for x in others if x in ws) * 2 >= len(others) for ws in holders):
            return "none", "These numbers belong to a different line of yours: " + st, [st]
    if any(all(st in ws or st in named_set for st in stems) for _l, ws in line_sets):
        return "one", "", []
    return "mixed", "Put together from more than one of your lines: check that it is true", []


def trace_ai(text, bank, cv_text, extra="", title="", employer="", name="", advert="", requirements=()):
    """The check for a letter an AI wrote in its own words. A sentence that is word for word the person's own is listed as before. Any other sentence is 'ai': every
    content word (see ground_ai_sentence) must be in the person's own sources (confirmed lines, CV, `extra` = their notes and bridge), in ONE line, or it is flagged
    amber ('put together from more than one line') or blocked. `advert` (the advert's requirements) can be named but never vouches: a claim found only there is blocked
    ('from the advert, not from you'). -> trace_text()'s answer with source 'ai' rows added."""
    out = trace_text(text, bank, cv_text, title, employer, name, requirements)
    person = _split_lines(*([s["text"] for s in _check._bank.confirmed(bank)] + [cv_text, extra]))
    named = " ".join([title or "", employer or ""])
    bad = []
    for row in out["rows"]:
        if row["source"] != "none" or row.get("unconfirmed"):
            if row["source"] == "none":
                bad.append(row["text"])
            continue
        state, label, miss = ground_ai_sentence(row["text"], person, advert, named)
        words = ", ".join(dict.fromkeys(str(m) for m in miss[:4]))
        key = {"none": "gate.label.ai_none", "advert": "gate.label.ai_advert", "mixed": "gate.label.ai_mixed", "one": "gate.label.ai_one"}[state]
        if state == "none" and label.startswith("These numbers"):
            key = "gate.label.ai_numbers"
        if state in ("none", "advert"):
            row.update(label=label, label_key=key, label_words=words)       # label_key: the route words the label in the person's language (export_gate._localised_rows)
            bad.append(row["text"])
        elif state == "mixed":
            row.update(source="ai", label=label, amber=True, label_key=key, label_words="")
        else:
            row.update(source="ai", label="Written by the AI from your own lines; every fact in it is in your sources", label_key=key, label_words="")
    out["blocked"], out["blocked_lines"] = bool(bad), bad
    return out
