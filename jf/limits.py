"""SEARCH-QUALITY-01 / MATCHING-ALGORITHM steps 1, 2 and 6: what the nightly local AI crunch read from an advert (its ESCO occupation, its
real requirement lines and hard limits; devtools/local_crunch.py tasks occ2 and req2) judged against one person, by code.

BUILT because nothing in jf/ read the crunch output: the verdict never used the occupation or the limits the crunch found
(.evaldata/DEVILS-ADVOCATE-ROUND2-2026-11-29.md, "Wrong target"). BORROWED: the language-name table and the hard-limit kinds from
devtools/local_crunch.py (the table now lives here, one copy; the crunch imports it); the rule "unknown never counts against a job"
from docs/planning/MATCHING-ALGORITHM.md.

All pure (no network, no AI, no profile files):
  - person_facts(cv text): the languages the person names with their level, and the driving licences and tickets they hold or say
    they lack. What the CV does not say is unknown.
  - implied_limits(title, text): limits an advert implies without stating them as a requirement: a working language named in passing
    ('our German-speaking team', 'customers are advised in Dutch'), the advert's own language when it names no language at all
    (an advert written in French needs French), and the right to work said sideways ('sponsorship is not available',
    'Swedish citizenship', 'Skilled Worker visa').
  - judge(lines, person, isco4): each real hard-limit line as met, unmet or unknown. Only a limit the person's own words contradict is
    unmet: a language the CV's language list leaves out (or holds only at a basic level where much more is asked), a licence class the CV
    says is missing. A level a little below the one asked is shown as probable, never counted. A wish never limits. The owner's rule (29 Nov 2026): in professional and office work (ISCO major groups 1 to 4) a driving licence only counts when
    the work itself is driving; elsewhere a stated licence counts.
  - junior_signal(lines, title, isco4): the owner's basic-tools rule (29 Nov 2026): a line asking for everyday office software is a sign
    of a junior job only when the rest of the advert agrees; never a gap, never a reason to hide a job on its own.
  - occupation_fit(isco4, targets): how close the advert's occupation is to the person's target occupations (ISCO-08 groups).
"""
import collections
import json
import re
from pathlib import Path

from jf import live_words, negation

LANGUAGES = {
    "en": r"english|englisch\w*|engelsk\w*|anglais\w*|ingl[eé]s\w*|inglese|angielsk\w*|engels\w*|anglophone",
    "de": r"german|deutsch(?!land)\w*|tysk\w*|allemand\w*|alem[aá]n\w*|tedesc\w*|niemieck\w*|duits\w*|germanophone",
    "fr": r"french|franz[öo]sisch\w*|fransk\w*|fran[cç]ais\w*|franc[eé]s\w*|francese|francusk\w*|frans|francophone",
    "es": r"spanish|spanisch\w*|spansk\w*|espagnol\w*|espa[ñn]ol\w*|castellano|spagnolo|hiszpa[ńn]sk\w*|spaans|hispanohablante",
    "it": r"italian|italienisch\w*|italiensk\w*|italien(?:ne)?|italiano|w[łl]osk\w*|italiaans",
    "nl": r"dutch|niederl[äa]ndisch\w*|nederl[äa]ndsk\w*|n[ée]erlandais\w*|neerland[eé]s|olandese|niderlandzk\w*|nederlands|flemish|vlaams",
    "sv": r"swedish|schwedisch\w*|svensk\w*|su[ée]dois\w*|sueco|svedese|szwedzk\w*|zweeds",
    "no": r"norwegian|norwegisch\w*|norsk\w*|norv[ée]gien\w*|noruego|norvegese|norwesk\w*|noors",
    "da": r"danish|d[äa]nisch\w*|dansk\w*|danois\w*|dan[eé]s|danese|du[ńn]sk\w*|deens",
    "fi": r"finnish|finnisch\w*|finsk\w*|finnois\w*|finland[eé]s|finlandese|fi[ńn]sk\w*|suomi",
    "pl": r"polish|polnisch\w*|polsk\w*|polonais\w*|polaco|polacco|polski\w*|pools",
    "pt": r"portuguese|portugiesisch\w*|portugisisk\w*|portugais\w*|portugu[eé]s|portoghese|portugalsk\w*|portugees",
    "cs": r"czech|tschechisch\w*|tjeckisk\w*|tch[èe]que|checo|ceco|czesk\w*|tsjechisch",
    "sk": r"slovak|slowakisch\w*|slovakisk\w*|slovaque|eslovaco|slovacco|s[łl]owack\w*",
    "ru": r"russian|russisch\w*|rysk\w*|russe|ruso|russo|rosyjsk\w*",
    "uk": r"ukrainian|ukrainisch\w*|ukrainsk\w*|ukrainien\w*|ucraniano|ucraino|ukrai[ńn]sk\w*",
    "zh": r"chinese|mandarin|cantonese|chinesisch\w*|kinesisk\w*|chinois\w*|chino|cinese|chi[ńn]sk\w*",
    "ja": r"japanese|japanisch\w*|japansk\w*|japonais\w*|japon[eé]s|giapponese|japo[ńn]sk\w*",
    "ko": r"korean|koreanisch\w*|koreansk\w*|cor[ée]en\w*|coreano",
    "ar": r"arabic|arabisch\w*|arabisk\w*|arabe|[áa]rabe|arabo|arabsk\w*",
    "tr": r"turkish|t[üu]rkisch\w*|turkisk\w*|turc|turco|tureck\w*",
    "el": r"greek|griechisch\w*|grekisk\w*|grec(?:que)?|griego|greco|greck\w*",
    "hu": r"hungarian|ungarisch\w*|ungersk\w*|hongrois\w*|h[úu]ngaro|ungherese|w[ęe]giersk\w*",
    "ro": r"romanian|rum[äa]nisch\w*|rum[äa]nsk\w*|roumain\w*|rumano|rumeno|rumu[ńn]sk\w*",
    "bg": r"bulgarian|bulgarisch\w*|bulgarisk\w*|bulgare|b[úu]lgaro",
    "hr": r"croatian|kroatisch\w*|kroatisk\w*|croate|croata",
    "sr": r"serbian|serbisch\w*|serbisk\w*|serbe|serbio",
    "sl": r"slovenian|slovene|slowenisch\w*|slov[èe]ne",
    "et": r"estonian|estnisch\w*|estnisk\w*|estonien\w*",
    "lv": r"latvian|lettisch\w*|lettisk\w*|letton\w*",
    "lt": r"lithuanian|litauisch\w*|litauisk\w*|lituanien\w*",
    "is": r"icelandic|isl[äa]ndisch\w*|isl[äa]ndsk\w*|islandais\w*",
    "he": r"hebrew|hebr[äa]isch\w*|hebreisk\w*|h[ée]breu",
    "hi": r"hindi",
    "ca": r"catalan|catal[àa]|katalanisch\w*|catal[áa]n",
    "eu": r"basque|euskera|baskisch\w*",
    "ga": r"irish|gaelic|irisch\w*",
    "cy": r"welsh|walisisch\w*",
    "lb": r"luxembourgish|luxemburgisch\w*|luxembourgeois",
}
LANGUAGE_NAMES = {"en": "English", "de": "German", "fr": "French", "es": "Spanish", "it": "Italian", "nl": "Dutch", "sv": "Swedish",
                  "no": "Norwegian", "da": "Danish", "fi": "Finnish", "pl": "Polish", "pt": "Portuguese", "cs": "Czech", "sk": "Slovak",
                  "ru": "Russian", "uk": "Ukrainian", "zh": "Chinese", "ja": "Japanese", "ko": "Korean", "ar": "Arabic", "tr": "Turkish",
                  "el": "Greek", "hu": "Hungarian", "ro": "Romanian", "bg": "Bulgarian", "hr": "Croatian", "sr": "Serbian",
                  "sl": "Slovenian", "et": "Estonian", "lv": "Latvian", "lt": "Lithuanian", "is": "Icelandic", "he": "Hebrew",
                  "hi": "Hindi", "ca": "Catalan", "eu": "Basque", "ga": "Irish", "cy": "Welsh", "lb": "Luxembourgish"}
_ANY_LANG = re.compile(r"(?<!\w)(?:%s)(?!\w)" % "|".join("(?P<%s>%s)" % (c, p) for c, p in LANGUAGES.items()), re.I)

_WORDS = Path(__file__).resolve().parent.parent / "packs" / "limit_words.json"


def _word_rx(name):
    """One pattern of packs/limit_words.json (title and occupation words live in the pack, not in code: D-24); a missing or damaged pack
    gives a pattern that matches nothing, so the rule that uses it stays silent instead of failing."""
    try:
        return re.compile(json.loads(_WORDS.read_text(encoding="utf-8-sig"))[name], re.I)
    except (OSError, ValueError, KeyError, re.error):
        return re.compile(r"(?!x)x")


HARD_KINDS = ("language", "licence", "right_to_work", "place", "travel", "contract", "shift")
PROFESSIONAL_MAJORS = "1234"           # ISCO-08 major groups 1 to 4: managers, professionals, technicians and associate professionals, clerks
DRIVING_GROUPS = ("83", "5165")        # ISCO-08 groups where the work itself is driving: drivers and mobile plant operators, driving instructors
DRIVING_TITLE = _word_rx('driving_title')

# ---------------------------------------------------------------------------------------------------- language levels
LEVEL_NAMES = {1: "basic", 2: "good", 3: "very good", 4: "fluent", 5: "native"}
LEVEL_FLOOR = 1                    # a language level limits only when the CV says this level or lower ...
LEVEL_FAR = 2                      # ... and the advert asks for at least this many levels more; any smaller shortfall is shown, not counted
LISTED_MIN = 2                     # a CV that names this many languages has listed its languages: one it leaves out is then not held
_LEVELS = (     # (level, words); the first that matches a comma part wins, so a phrase comes before the word it contains
    (5, r"native|mother tongue|modersmål\w*|muttersprach\w*|langue maternelle|madrelingua|moedertaal|nativo|lengua materna|C2"),
    (3, r"very good|very strong|mycket goda?|mycket bra|sehr gut\w*|très bon\w*|muy buen\w*|zeer goed\w*|bardzo dobr\w*|advanced|avancerad\w*|"
        r"fortgeschritten\w*|avancé\w*|avanzado|B2"),
    (4, r"fluent\w*|fluency|flytande|fließend\w*|fliessend\w*|verhandlungssicher\w*|courant\w*|bilingue|bilingual|fluido|fluente|vloeiend\w*|"
        r"obehindra\w*|bieg[łl]\w*|proficien\w*|excellent|utmärkt\w*|ausgezeichnet\w*|perfekt\w*|perfect|C1"),
    (1, r"basic|grundläggande|grundkenntnisse|beginner|elementary|notions|podstawow\w*|A1|A2"),
    (2, r"good|goda?|bra|gut\w*|bon(?:ne)?s?|buen\w*|goed\w*|dobr\w*|working knowledge|conversational|intermediate|B1"),
)
_LEVELS = tuple((lv, re.compile(r"(?<![\w/])(?:%s)(?![\w/])" % words, re.I)) for lv, words in _LEVELS)
_OR = re.compile(r"^[\s,]*(?:or|oder|eller|ou|of|lub|o|and/or|und/oder|och/eller|et/ou)\s*$|^\s*/\s*$|^\s*\(\s*$", re.I)
_COMMA = re.compile(r"^\s*,\s*$")
_NO, _NEG_BEFORE, _NEG_AFTER = negation.NO, negation.BEFORE, negation.AFTER      # shared with the evidence reader (jf/negation.py)


_LEVEL_JOIN = re.compile(r"\s+(?:and|och|und|et|y|en|i)\s+", re.I)


def _language_parts(text, start):
    """Split coordinated qualities only when each side names its own language and level."""
    left_at = 0
    for m in _LEVEL_JOIN.finditer(text):
        left, right = text[left_at:m.start()], text[m.end():]
        if all(_ANY_LANG.search(part) and _level_in(_ANY_LANG.sub(" ", part)) for part in (left, right)):
            yield start + left_at, left
            left_at = m.end()
    yield start + left_at, text[left_at:]


def _clauses(text):
    """The text cut into sentences, each into its comma parts: [[(start, part), ...], ...]."""
    out = []
    for sm in re.finditer(r"[^.;\n!?]+", str(text or "")):
        parts = [part for pm in re.finditer(r"[^,(]+", sm.group(0))
                 for part in _language_parts(pm.group(0), sm.start() + pm.start())]
        if parts:
            out.append(parts)
    return out


def _level_in(part):
    for lv, rx in _LEVELS:
        if rx.search(part):
            return lv
    return None


def language_mentions(text):
    """Every language named in the text with the level said about it -> [{"lang", "level" (1 to 5 or None), "start", "end", "alt"}], in
    text order. A level word counts for the languages of its own comma part; a language with none takes the level of the next part of the
    same sentence that has one ('Swedish, English and Spanish fluent'), else of the part before ('Fluent in English, Spanish'). alt is true
    when the language is joined to the one before it by 'or', a slash or a bracket ('Finnish or Swedish', 'Swedish/Norwegian/Danish',
    'Mandarin (Chinese)'); comma is true when only a comma stands between them."""
    out = []
    for parts in _clauses(text):
        found = []                                            # (part number, mention)
        levels = [_level_in(_ANY_LANG.sub(" ", p)) for _, p in parts]
        last_end = None
        whole = str(text)
        for n, (base, part) in enumerate(parts):
            for m in _ANY_LANG.finditer(part):
                start = base + m.start()
                between = whole[last_end:start] if last_end is not None else None
                found.append((n, {"lang": m.lastgroup, "level": None, "start": start, "end": base + m.end(),
                                  "alt": between is not None and bool(_OR.match(between)),
                                  "comma": between is not None and bool(_COMMA.match(between))}))
                last_end = base + m.end()
        for n, mention in found:
            level = levels[n]
            if level is None:
                level = next((lv for lv in levels[n + 1:] if lv is not None), None)
            if level is None:
                level = next((lv for lv in reversed(levels[:n]) if lv is not None), None)
            mention["level"] = level
            out.append(mention)
    return out


# ---------------------------------------------------------------------------------------------------- the advert's own language
_STOPWORDS = {
    "en": "the and of to in for with you our is are will be on as we your that this have an at or from by their has can it",
    "sv": "och att i för med som en är på av till det du vi har den om vår inte ett din kommer eller också samt hos dig oss",
    "de": "und der die das mit für von zu den im ist wir sie ein eine des auf dem nicht sind bei oder als auch sich wird dich deine",
    "fr": "le la les des et de du en un une pour dans vous nous est avec sur au aux qui que votre notre sont par ou plus être",
    "nl": "de het een en van voor met je in op is zijn te aan wij jij ons onze bij als ook dat die of naar wordt jouw",
    "es": "el la los las de y en para con que un una del por se es su al como más nuestro tu o lo sus te",
    "it": "il la di e in per con che un una del della dei le lo gli è sono al nostro da si più tua tuo nel",
    "pl": "i w na z do się nie jest oraz dla że od po przy lub jako nasz to są ich przez co będzie twoje",
    "da": "og at i for med som en er på af til det du vi har den om vores ikke et din eller også hos dig os jeres",
    "no": "og å i for med som en er på av til det du vi har den om vår ikke et din eller også hos deg oss",
    "fi": "ja on että sekä tai olemme meillä sinulla sinun myös kanssa meidän ei ole mukaan työ sinä me kuin jos",
    "pt": "o a os as de e em para com que um uma do da por se é seu ao como mais nosso ou na no dos das",
}
_STOPWORDS = {lang: frozenset(words.split()) for lang, words in _STOPWORDS.items()}
LANGUAGE_MIN_WORDS = 40            # a shorter text gives no verdict on its language
LANGUAGE_MIN_SHARE = 0.12          # this share of the words must be the winning language's commonest words
LANGUAGE_LEAD = 1.15               # ... and it must lead the runner-up by this factor (Danish, Norwegian and Swedish share many words)
LANGUAGE_MIN_DISTINCT = 3          # ... and at least this many different ones of them: one or two short words repeated ('a', 'e') are not a language (step 0: Hungarian read as Portuguese)
LANGUAGE_MAX_ONE_WORD = 0.6        # ... and no one of them may give more than this share of the hits (Hungarian's article 'a' gave 80% of its 'Portuguese'; real adverts stay under 55%)


def text_language(text):
    """The language a text is written in, from each language's commonest words -> an ISO 639-1 code, or '' when the text is too short or
    two languages are close. A guess by code for one purpose: the working language an advert implies."""
    words = re.findall(r"[^\W\d_]+", str(text or "").casefold())
    if len(words) < LANGUAGE_MIN_WORDS:
        return ""
    def hits(stop):
        c = collections.Counter(w for w in words if w in stop)
        n = sum(c.values())
        long_ = sum(1 for w in c if len(w) > 2)                 # two-letter words (a, de, se, el) are shared by too many languages to name one alone
        return n if len(c) >= LANGUAGE_MIN_DISTINCT and long_ >= 2 and c.most_common(1)[0][1] <= LANGUAGE_MAX_ONE_WORD * n else 0
    score = sorted(((hits(stop), lang) for lang, stop in _STOPWORDS.items()), reverse=True)
    (best, lang), (second, _) = score[0], score[1]
    if best < LANGUAGE_MIN_SHARE * len(words) or best < LANGUAGE_LEAD * max(second, 1):
        return ""
    return lang


# ---------------------------------------------------------------------------------------------------- implied limits
_LANG_ALT = "|".join(LANGUAGES.values())
_SPEAKING = r"(?:[- ]?(?:speaking|sprachig\w*|sprechend\w*|talande|språkig\w*|talig\w*|parlant\w*|hablante\w*))"
_AUDIENCE = (r"(?:teams?|environment|company|office|organi[sz]ation|customers?|clients?|markets?|colleagues|stakeholders|partners|"
             r"users|region|countries|kunden|umfeld|unternehmen|markt|kollegen|kunder|miljö|marknad\w*|kollegor|client[èe]le|"
             r"équipe|marché|klanten|omgeving|equipo|mercado)")
_IN = r"(?:in|auf|på|en|in het|po|em)"
_USE = (r"(?:communicat\w*|speak\w*|spoken|written|writ(?:e|ing)|present\w*|negotiat\w*|support\w*|serv(?:e|ed|ing)|advis\w*|deal\w*|"
        r"conduct\w*|held|work(?:s|ing)?|document\w*|report\w*|talk\w*|correspond\w*|sprechen|sprichst|kommunizier\w*|berät\w*|betreu\w*|"
        r"verhandel\w*|kommunicera\w*|talar|skriver|sker|förhandla\w*|communiqu\w*|parl\w*|rédig\w*|spreekt?|communiceert?)")
_WORKING_LANGUAGE = (r"(?:working|company|corporate|office|business|team|daily|main|primary|common|official|operating|spoken) languages?|"
                     r"arbeitssprache\w*|unternehmenssprache\w*|firmensprache\w*|arbetsspråk\w*|koncernspråk\w*|företagsspråk\w*|"
                     r"langue de travail|idioma de trabajo|voertaal|bedrijfstaal")
# after a language name: punctuation, the end, or a small joining word ('in German with customers', 'in English and French'), never a noun
_PHRASE_END = (r"(?=\s*(?:$|[.,;:!?)\n]|(?:and|or|as well|with|to|for|at|on|by|och|eller|med|till|und|oder|mit|et|ou|avec|y|o|con|en|e|"
               r"of|en/of|i|w|z)(?!\w)))")
IMPLIED_LANGUAGE = (       # (why, pattern with a named group 'lang' holding the language name)
    ("named for the people the job works with", re.compile(
        r"(?<!\w)(?P<lang>%s)%s[ -](?:\w+ ){0,2}?%s(?!\w)" % (_LANG_ALT, _SPEAKING, _AUDIENCE), re.I)),
    ("named as the working language", re.compile(
        r"(?<!\w)(?:%s)\b[^.;\n]{0,25}?(?<!\w)(?P<lang>%s)(?!\w)" % (_WORKING_LANGUAGE, _LANG_ALT), re.I)),
    ("the work is done in this language", re.compile(       # the name ends the phrase: 'in Swedish organisations' is not a language
        r"(?<!\w)%s\b[^.;\n]{0,40}?(?<!\w)%s (?P<lang>%s)(?!\w)%s" % (_USE, _IN, _LANG_ALT, _PHRASE_END), re.I)),
)
IMPLIED_RIGHT_TO_WORK = re.compile(
    r"(?<!\w)(?:sponsorship (?:is|will) not (?:be )?(?:available|offered|provided|possible)|(?:do|does|will|can) not (?:offer|provide) "
    r"(?:\w+ ){0,2}?sponsorship|no (?:visa |work permit )?sponsorship|not (?:able|in a position) to sponsor|"
    r"(?:skilled worker|tier 2|tier 5|blue card|h-?1b) visas?|existing right to (?:live and )?work|"
    r"(?:already )?(?:legally )?(?:entitled|permitted|allowed|authori[sz]ed) to (?:live and )?work|settled status|"
    r"indefinite leave to remain|permanent residen(?:ce|cy|t)|(?:eu|eea|uk|us|swiss|eu/eea|eu/ees|ees)[- ](?:citizen\w*|national\w*|passport|"
    r"work permit|medborgar\w*|bürger\w*|staatsbürger\w*)|\w+ citizenship (?:is )?(?:required|needed|mandatory)|"
    r"(?:svenskt|norskt|danskt|finskt) medborgarskap|medborgarskap (?:krävs|är ett krav)|säkerhetsprövning\w*|säkerhetsklassad\w*|"
    r"deutsche staatsangehörigkeit|staatsbürgerschaft|sicherheitsüberprüfung\w*|nationalité française|habilitation (?:secret|défense)|"
    r"security[- ]cleared|security vetting|(?:sc|dv|nato)[- ]cleared|must be (?:a |an )?\w+ (?:citizen|national)(?!\w))", re.I)
_WISH_NEAR = re.compile(r"(?<!\w)(?:plus|bonus|advantage|asset|nice to have|desirable|preferred|preferably|ideally|beneficial|helpful|"
                        r"meriterande|merit|ett plus|von vorteil|wünschenswert|idealerweise|gerne|un atout|souhaité\w*|idéalement|pre|valorable|"
                        r"mile widzian\w*|optional|not required|not a requirement|inget krav|kein muss|nicht erforderlich)(?!\w)", re.I)


def _sentence_at(text, start, end):
    lo = max(text.rfind("\n", 0, start), text.rfind(". ", 0, start), text.rfind("; ", 0, start)) + 1
    his = [x for x in (text.find("\n", end), text.find(". ", end), text.find("; ", end)) if x != -1]
    return " ".join(text[lo:min(his) if his else len(text)].split()).strip(" .;")


def implied_limits(title, text, stated=()):
    """The limits an advert implies without listing them as a requirement -> [{"line", "class": "real", "kind", "implied": True, "why",
    "certain", "lang" (language limits)}]. stated: the requirement lines already found (crunch req2), so a language they name is not
    implied a second time.
      1. A working language named in passing: 'our German-speaking team', 'the working language is Dutch', 'customers are advised in
         French' (certain: the advert's own words; a wish word in the same sentence cancels it).
      2. The right to work said sideways: no sponsorship, a visa route, citizenship, security vetting (certain).
      3. The advert's own language when it is not English and neither the advert nor its requirement lines name any language: the work
         is very probably done in it (not certain: 'probably needs', and it only limits when the caller says so)."""
    text = str(text or "")
    out, seen = [], set()
    stated_langs = {m["lang"] for line in stated for m in language_mentions(str(line))}
    for n, (why, rx) in enumerate(IMPLIED_LANGUAGE):
        if n == len(IMPLIED_LANGUAGE) - 1 and stated_langs:
            break                 # an advert that lists its language requirements has listed them: a language its duties mention is not one more
        for m in rx.finditer(text):
            name = _ANY_LANG.fullmatch(m.group("lang"))
            lang = name.lastgroup if name else ""
            if not lang or lang in seen or lang in stated_langs:
                continue
            sentence = _sentence_at(text, m.start(), m.end())
            phrase = " ".join(m[0].split()).casefold()
            matched = next(((part, mode) for part, mode in negation.requirement_clauses(sentence) if phrase in part.casefold()), None)
            clause, status = matched or (sentence, negation.requirement_status(sentence))
            if status in ("preferred", "not_required") or _WISH_NEAR.search(clause):
                continue
            seen.add(lang)
            out.append({"line": clause, "class": "real", "kind": "language", "implied": True, "certain": True, "lang": lang, "why": why})
    rtw = IMPLIED_RIGHT_TO_WORK.search(text)
    if rtw and not any(IMPLIED_RIGHT_TO_WORK.search(str(line)) for line in stated):
        out.append({"line": _sentence_at(text, rtw.start(), rtw.end()), "class": "real", "kind": "right_to_work", "implied": True,
                    "certain": True, "why": live_words.limit_rtw_in_passing()})
    if not seen and not stated_langs and not _ANY_LANG.search(text):
        lang = text_language(text)
        if lang and lang != "en":
            out.append({"line": "", "class": "real", "kind": "language", "implied": True, "certain": False, "lang": lang,
                        "why": live_words.limit_advert_language(LANGUAGE_NAMES.get(lang, lang))})
    return out


# ---------------------------------------------------------------------------------------------------- the person
_DRIVING = (r"driv(?:ing|er'?s?) licen[cs]e\w*|körkort\w*|f[üu]hrerschein\w*|fahrerlaubnis|permis de conduire|rijbewijs|prawo jazdy|"
            r"ajokortti|k[øo]rekort|f[øo]rerkort|carn[eé] de conducir|permiso de conducir|patente di guida")
_CLASS = r"(?:C1E|CE|BE|DE|C1|D1|AM|[ABCD])"
_JOIN = r"(?:\s*[-/,+]\s*|-?\s+(?:och|and|und|et|or|eller|oder)\s+)"
_CLASS_BEFORE = re.compile(r"(?<![\w-])(?P<classes>%s(?:%s%s)*)[- ]?(?:%s)" % (_CLASS, _JOIN, _CLASS, _DRIVING), re.I)
_CLASS_AFTER = re.compile(r"(?:%s)(?:\s+(?:class|category|klass|klasse|kategori|cat\.?|kat\.?))?\s*:?\s*(?P<classes>%s(?:%s%s)*)(?![\w-])"
                          % (_DRIVING, _CLASS, _JOIN, _CLASS), re.I)
_ANY_DRIVING = re.compile(r"(?<!\w)(?:%s(?:%s%s)*[- ]?)?(?:%s)(?!\w)" % (_CLASS, _JOIN, _CLASS, _DRIVING), re.I)
_ONE_CLASS = re.compile(r"(?<!\w)%s(?!\w)" % _CLASS, re.I)
_CLASS_COVERS = {"B": {"B", "AM"}, "BE": {"B", "BE", "AM"}, "C1": {"C1", "B", "AM"}, "C": {"C", "C1", "B", "AM"},
                 "C1E": {"C1E", "C1", "BE", "B", "AM"}, "CE": {"CE", "C", "C1E", "C1", "BE", "B", "AM"}, "D1": {"D1", "B", "AM"},
                 "D": {"D", "D1", "B", "AM"}, "DE": {"DE", "D", "D1", "BE", "B", "AM"}, "A": {"A", "AM"}, "AM": {"AM"}}
TICKETS = {      # other tickets judged by name: the advert's word and the same ticket in a CV
    "ADR": r"adr(?:[- ]?(?:intyg|certificate|schein|bescheinigung|utbildning))?",
    "YKB": r"ykb|yrkeskompetensbevis|cpc|code 95|berufskraftfahrerqualifikation",
    "forklift": r"truckkort\w*|forklift (?:licen[cs]e|certificate|ticket)|staplerschein|gabelstaplerschein|flurförderschein|caces",
}
_TICKET = {name: re.compile(r"(?<!\w)(?:%s)(?!\w)" % p, re.I) for name, p in TICKETS.items()}


def driving_classes(text):
    """The driving licence classes a text names -> (classes, a driving licence is named). 'B-körkort', 'C- och CE-körkort', 'driving
    licence category B', 'Führerschein Klasse B'. A driving licence with no class is class B (a car)."""
    text = str(text or "")
    classes = set()
    for rx in (_CLASS_BEFORE, _CLASS_AFTER):
        for m in rx.finditer(text):
            classes |= {c.upper() for c in _ONE_CLASS.findall(m.group("classes"))}
    named = bool(_ANY_DRIVING.search(text))
    if named and not classes:
        classes = {"B"}
    return classes, named


def _negated(text, start, end):
    return negation.negated(text, start, end)


_LANGUAGE_HEADING = re.compile(r"(?<!\w)(?:languages?|language skills|spr[aå]k\w*|sprachen|sprachkenntnisse|langues?|idiomas?|lingue|"
                               r"talen|talenkennis|j[eę]zyki\w*|kielet|kielitaito|sprog)(?!\w)", re.I)


def _on_language_line(text, pos):
    """True when the words at pos sit on a line that names languages as a heading ('Languages: ...') or right under such a heading."""
    start = text.rfind("\n", 0, pos) + 1
    end = text.find("\n", pos)
    if _LANGUAGE_HEADING.search(text[start:end if end >= 0 else len(text)]):
        return True
    before = text[:max(0, start - 1)].rstrip().rsplit("\n", 1)[-1]
    return bool(_LANGUAGE_HEADING.fullmatch(before.strip(" :-*#\t")))


def person_facts(cv_text):
    """What the person's own words say about the things a hard limit asks -> {"languages": {code: level or None}, "languages_listed": bool,
    "licences": classes held, "no_licences": classes the CV says are missing ('*' for no driving licence at all), "licence_known": bool,
    "tickets": {name: True held, False said to be missing}}. languages_listed is true when the CV names at least LISTED_MIN languages:
    only then does a language it leaves out count as not held. The language the CV is written in is held."""
    text = str(cv_text or "")
    languages, spoken = {}, set()
    for m in language_mentions(text):
        if _negated(text, m["start"], m["end"]):
            continue
        if m["lang"] not in languages or (m["level"] or 0) > (languages[m["lang"]] or 0):
            languages[m["lang"]] = m["level"]
        if m["level"] is not None or _on_language_line(text, m["start"]):
            spoken.add(m["lang"])
    # one language named (often the CV's own) says nothing about the others: unknown. Only a real list counts (a languages line or
    # heading, or a level next to the name): 'Deutsche Bank' or 'French and Italian customers' say nothing about what the person speaks
    # (independent review, 30 Nov 2026).
    listed = len(spoken) >= LISTED_MIN
    own = text_language(text)
    if own:
        languages.setdefault(own, None)
    held, missing, known = set(), set(), False
    for m in _ANY_DRIVING.finditer(text):
        known = True
        classes, _ = driving_classes(m.group(0))
        after = _CLASS_AFTER.match(text, m.start())
        if after:
            classes = {c.upper() for c in _ONE_CLASS.findall(after.group("classes"))}
        has_class = bool(after or _CLASS_BEFORE.match(text, m.start()))
        if _negated(text, m.start(), m.end()):
            missing |= classes if has_class else {"*"}
        else:
            held |= classes
    tickets = {}
    for name, rx in _TICKET.items():
        for m in rx.finditer(text):
            tickets[name] = tickets.get(name, False) or not _negated(text, m.start(), m.end())
    return {"languages": languages, "languages_listed": listed, "licences": held, "no_licences": missing, "licence_known": known,
            "tickets": tickets}


# ---------------------------------------------------------------------------------------------------- judging
def licence_counts(isco4, title=""):
    """The owner's rule (29 Nov 2026): for professional and office jobs (ISCO major groups 1 to 4) a driving licence only counts when the
    work itself is driving. With no occupation known it counts only when the title names a driving job."""
    isco4 = str(isco4 or "")
    if isco4.startswith(DRIVING_GROUPS) or DRIVING_TITLE.search(str(title or "")):
        return True
    return bool(isco4) and isco4[0] not in PROFESSIONAL_MAJORS


def _language_groups(mentions):
    """Languages joined by 'or' are one requirement, met by any of them -> [[mention, ...], ...]."""
    groups = []
    for m in mentions:
        if m["alt"] and groups:
            g = groups.pop()
            while groups and g[0].get("comma"):          # 'Swedish, Norwegian or Danish': the ones before the comma are alternatives too
                g = groups.pop() + g
            groups.append(g + [m])
        else:
            groups.append([m])
    return groups


_BRACKET_EXAMPLES = re.compile(r"[(\[]\s*(?:e\.\s?g\.?|eg|such as|for example|for instance|t\.\s?ex\.?|z\.\s?b\.?|p\.\s?ex\.?|p\.\s?ej\.?|"
                               r"bijv\.?|bv\.?)\s*[,:]?\s*([^()\[\]]+)[)\]]", re.I)


def _example_groups(line, mentions):
    """The language groups of a line, where a bracket that gives example languages and nothing else ('Additional European language
    fluency (e.g. French, German, Spanish)') is one requirement, met by any of them. Measured 30 Nov 2026: a suitable director job was
    hidden because the CV named French and Spanish but not German. Only this one unambiguous form joins a list: after four review passes
    found faults in every wider rule (cue words outside a bracket, wish words across ';', a requirement word after the last item), the
    wider reading of alternatives is left to a design review (the requirement reader should say 'any of' itself)."""
    for m in _BRACKET_EXAMPLES.finditer(line):
        inside = [i for i, x in enumerate(mentions) if m.start(1) <= x["start"] and x["end"] <= m.end(1)]
        rest = re.sub(r"(?i)\b(?:or|and|eller|och|oder|und|ou|et|o|y|of|en)\b|[,/&\s]", "", line[m.start(1):m.end(1)])
        for i in inside:
            rest = rest.replace(re.sub(r"[,/&\s]", "", line[mentions[i]["start"]:mentions[i]["end"]]), "", 1)
        if len(inside) >= 2 and not rest:                     # nothing but languages and bare joins inside the bracket
            a, b = inside[0], inside[-1]
            return _language_groups(mentions[:a]) + [list(mentions[a:b + 1])] + _example_groups(line, mentions[b + 1:])
    return _language_groups(mentions)


def _judge_language(line, person, it):
    mentions = [{"lang": it["lang"], "level": None, "alt": False, "comma": False}] if it.get("implied") else language_mentions(line)
    out, held = [], person["languages"]
    for group in (_language_groups(mentions) if it.get("implied") else _example_groups(line, mentions)):
        states = []
        for m in group:
            name = LANGUAGE_NAMES.get(m["lang"], m["lang"])
            if m["lang"] in held:
                have, need = held[m["lang"]], m["level"]
                if need is not None and have is None:
                    states.append(("unknown", "your CV does not state your level in %s" % name))
                elif have is not None and need is not None and have < need:
                    # a level below the one asked is a gap to show; it only limits when the CV says basic and the advert asks for much more
                    far = have <= LEVEL_FLOOR and need - have >= LEVEL_FAR
                    states.append(("unmet" if far else "probable",
                                   "the advert asks for %s %s; your CV says %s" % (LEVEL_NAMES[need], name, LEVEL_NAMES[have])))
                else:
                    states.append(("met", name))
            elif person["languages_listed"]:
                states.append(("unmet", "the advert asks for %s; your CV names %s" % (
                    name, ", ".join(sorted(LANGUAGE_NAMES.get(c, c) for c in held)))))
            else:
                states.append(("unknown", "your CV does not say which languages you speak (%s asked)" % name))
        out.append(min(states, key=lambda s: ("met", "unknown", "probable", "unmet").index(s[0])))   # any alternative that is met meets the group
    return out


_SPOKEN_LANGUAGE = re.compile(r"\b(?:speak\w*|proficiency|language skills?|written and spoken|spoken and written|tala|behärska\w*|språkkunskaper|tal och skrift)\b", re.I)


def _language_requirement(line):
    """Recognise a language qualification, excluding mentions such as Swedish customers."""
    mentions = language_mentions(line)
    if not mentions:
        return False
    tail = line[mentions[-1]["end"]:].strip(" .!?")
    return (any(m["level"] is not None for m in mentions) or bool(_SPOKEN_LANGUAGE.search(line))
            or bool(re.fullmatch(r"(?:(?:is |are )?(?:required|preferred|essential|optional|a plus|krävs|meriterande))?", tail, re.I)))


def stated_languages(requirements, person):
    """Judge mandatory language qualifications from the advert reader without inferring an absent language is a contradiction."""
    lines = [{"line": item["ask"], "class": "real", "kind": "language"}
             for item in requirements if item["must"] and _language_requirement(item["ask"])]
    # A missing entry in a CV is incomplete evidence for an advert being assessed for the first time.
    return judge(lines, {**person, "languages_listed": False})


def evidence_language_line(requirement, cv_text):
    """Return a supporting CV line, an empty string for unsupported language, or None for other requirements."""
    if not _language_requirement(requirement):
        return None
    text = str(cv_text or "")
    for span in re.finditer(r"[^\r\n]+", text):
        line = span.group()
        held = {}
        # A work reference to Swedish customers is not a statement that the applicant speaks Swedish.
        for m in language_mentions(line):
            if (m["level"] is not None or _SPOKEN_LANGUAGE.search(line) or _on_language_line(text, span.start() + m["start"])) \
                    and not _negated(line, m["start"], m["end"]):
                held[m["lang"]] = m["level"]
        if not held:
            continue
        states = _judge_language(requirement, {"languages": held, "languages_listed": False}, {})
        if states and all(state == "met" for state, _ in states):
            return line
    return ""


def _judge_licence(line, person, isco4, title):
    out = []
    classes, named = driving_classes(line)
    if named:
        if not licence_counts(isco4, title):
            out.append(("not_counted", "a driving licence is not counted for this kind of work"))
        elif not person["licence_known"]:
            out.append(("unknown", "your CV does not say which driving licence you hold"))
        else:
            cover = set().union(*[_CLASS_COVERS.get(c, {c}) for c in person["licences"]]) if person["licences"] else set()
            either = bool(re.search(r"(?<!\w)(?:or|eller|oder|ou)(?!\w)|/", line, re.I))
            lacking = [c for c in sorted(classes) if c not in cover]
            if lacking and (len(lacking) == len(classes) or not either):
                out.append(("unmet", "the advert asks for a class %s driving licence; your CV %s" % (
                    "/".join(lacking), ("names " + ", ".join(sorted(person["licences"]))) if person["licences"] else "says you have none")))
            else:
                out.append(("met", "driving licence"))
    for name, rx in _TICKET.items():
        if rx.search(line):
            have = person["tickets"].get(name)
            out.append(("unknown", "your CV does not mention %s" % name) if have is None else
                       ("met", name) if have else ("unmet", "the advert asks for %s; your CV says you do not have it" % name))
    return out


def _limit_clauses(item):
    line = str(item.get("line") or "")
    kind, stored = item["kind"], item.get("class")
    if item.get("implied"):
        if stored == "real":
            yield line, kind
        return
    # Older crunch data may have assigned a single status and kind to a whole mixed line.
    parts = list(negation.requirement_clauses(line))
    for clause, status in parts:
        if status != "required" and (status or stored != "real" or _WISH_NEAR.search(clause)):
            continue
        clause_kind = kind
        if len(parts) > 1 and status == "required" and kind in ("language", "licence"):
            if _ANY_DRIVING.search(clause) or any(rx.search(clause) for rx in _TICKET.values()):
                clause_kind = "licence"
            elif any(m["level"] is not None for m in language_mentions(clause)):
                clause_kind = "language"
        yield clause, clause_kind


def judge(lines, person, isco4="", title="", implied_language_limits=False):
    """Each real hard-limit line against the person -> {"unmet": [{"kind", "line", "why", "implied"}], "probable": [...], "unknown": [...],
    "not_counted": [...], "met": int}. lines: the crunch's requirement lines ({"line", "class", "kind"}) and the implied limits
    (implied_limits). Only mandatory clauses of a hard kind are judged; a wish never limits. Languages and licences are judged against
    the CV; the other kinds (right to work, place, travel, contract, shift) stay unknown until the person has said where they stand, and
    unknown never counts against a job. An implied language that is only probable (the advert's own language) goes to "probable" unless
    implied_language_limits is set."""
    res = {"unmet": [], "probable": [], "unknown": [], "not_counted": [], "met": 0}
    for it in lines or []:
        if not isinstance(it, dict) or it.get("class") not in ("real", "wish") or it.get("kind") not in HARD_KINDS:
            continue
        for line, kind in _limit_clauses(it):
            if kind == "language":
                states = _judge_language(line, person, it)
            elif kind == "licence":
                states = _judge_licence(line, person, isco4, title)
            else:
                states = [("unknown", "")]
            for state, why in states:
                row = {"kind": kind, "line": line or str(it.get("why") or ""), "why": why, "implied": bool(it.get("implied"))}
                if state == "met":
                    res["met"] += 1
                    continue
                if state == "unmet" and it.get("implied") and not it.get("certain", True) and not implied_language_limits:
                    state = "probable"
                res[state].append(row)
    return res


# ---------------------------------------------------------------------------------------------------- basic office tools
# The owner's rule (29 Nov 2026, OWNER-RULE-BASIC-TOOLS.md): everyday office software asked for in an advert is a sign of a junior job, judged
# with the rest of the advert. It is never a skill gap and never hides a job on its own; in a clearly senior advert it is boilerplate.
BASIC_TOOLS = re.compile(
    r"(?<!\w)(?:(?:ms|microsoft)[- ]?office|office[- ]?(?:365|paket\w*|suite|package|programs?|applications?|skills)|microsoft 365|m365|"
    r"officepaket\w*|office-programm\w*|(?-i:Word|Excel|Outlook|EXCEL|WORD)|power[- ]?point|google workspace|g[- ]suite|google (?:docs|sheets|slides)|"
    r"computer[- ]litera\w+|it[- ]litera\w+|pc[- ]kenntnisse|edv[- ]kenntnisse|datorvana|god datavana|grundläggande datorkunskap\w*|"
    r"pack office|bureautique|ofimática|paquete office)(?!\w)", re.I)
SPECIALIST_TOOLS = re.compile(
    r"(?<!\w)(?:advanced|expert\w*|avancerad\w*|fortgeschritten\w*|avancé\w*|avanzad\w*|model(?:s|l?ing)?|macros?|makro\w*|vba|"
    r"power[- ]?(?:bi|query|pivot)|pivot\w*|dax|vlookup|index[- ]match|financial models?|dashboards?|sql)(?!\w)", re.I)
JUNIOR_TITLE = _word_rx('junior_title')
_YEARS_ASKED = re.compile(r"(\d{1,2})\s*(?:\+|plus)?\s*(?:(?:-|–|to|bis|till|à)\s*(\d{1,2})\s*\+?\s*)?"
                          r"(?:years?|yrs|års?|år|jahre\w*|ans|anni|jaar|años|lat[a]?)(?!\w)", re.I)
JUNIOR_YEARS = 2                   # this many years asked at most (or none asked) agrees with junior
SENIOR_YEARS = 8                   # this many years asked says senior: the office line is boilerplate
JUNIOR_AGREE = 2                   # this many other signs must agree before the office line tips the level


def basic_tools(line):
    """True when a requirement line asks for everyday office software (MS Office, Word, Excel, PowerPoint, Outlook, Google Workspace,
    'computer literate') and not for a specialist use of it (advanced Excel modelling, Power BI, VBA: real skills)."""
    line = str(line or "")
    return bool(BASIC_TOOLS.search(line)) and not SPECIALIST_TOOLS.search(line)


def years_asked(lines):
    """The most years of experience any requirement line asks for -> a number, or None when none is asked."""
    most = None
    for it in lines or []:
        for m in _YEARS_ASKED.finditer(str(it.get("line") or "") if isinstance(it, dict) else str(it)):
            n = max(int(x) for x in m.groups() if x)
            most = n if most is None else max(most, n)
    return most


def junior_signal(lines, title="", isco4="", senior=False):
    """The owner's basic-tools rule -> a plain sentence when an everyday office-software line tips the advert to junior, else ''.
    It tips only when the rest of the advert agrees and nothing says senior. Says senior (the line is boilerplate): the caller's own
    reading (senior=True: a senior title, a team led, a P&L), SENIOR_YEARS or more years asked, a real requirement to manage people, an
    occupation in ISCO major group 1 (managers). Agrees with junior (JUNIOR_AGREE needed): a junior or assistant word in the title, at most
    JUNIOR_YEARS years asked or none, an occupation in ISCO major group 4 or below (clerks, service, manual work)."""
    lines = [x for x in (lines or []) if isinstance(x, dict)]
    if not any(basic_tools(x.get("line")) and x.get("class") != "filler" for x in lines):
        return ""
    years = years_asked(lines)
    manages = any(x.get("kind") == "people_management" and x.get("class") == "real" for x in lines)
    isco4 = str(isco4 or "")
    if senior or manages or (years is not None and years >= SENIOR_YEARS) or isco4[:1] == "1":
        return ""
    agree = []
    if JUNIOR_TITLE.search(str(title or "")):
        agree.append("a junior or assistant title")
    if years is None or years <= JUNIOR_YEARS:
        agree.append("no years of experience asked" if years is None else "at most %d years asked" % years)
    if isco4[:1] and isco4[0] in "456789":
        agree.append("office support or hands-on work")
    if len(agree) < JUNIOR_AGREE:
        return ""
    return "asks for basic Office skills and %s: looks junior" % " and ".join(agree[:2])


# ---------------------------------------------------------------------------------------------------- occupation fit
TOP_OCCUPATION = _word_rx('top_occupation')       # ESCO's own words for the top of a function


def occupation_fit(isco4, targets, label="", top_wanted=False):
    """How close the advert's occupation (its ISCO-08 unit group, from the crunch's ESCO pick) is to the person's target groups ->
    "same" (a target group), "near" (the same minor group, three digits), "far" (another kind of work), "" when either is unknown.
    top_wanted (a person looking for executive roles): a target-group occupation whose ESCO name is a chief, director or officer is
    "top" ('commercial director', 'chief technology officer'), told apart from the rest of its group ('sales manager'), because the ISCO
    group alone holds both the head of a function and its first-line managers."""
    isco4 = re.sub(r"\D", "", str(isco4 or ""))[:4]
    targets = {re.sub(r"\D", "", str(t))[:4] for t in targets or () if str(t).strip()}
    if len(isco4) < 4 or not targets:
        return ""
    if isco4 in targets:
        if top_wanted and TOP_OCCUPATION.search(str(label or "")):
            return "top"
        return "same"
    if any(isco4[:3] == t[:3] for t in targets):
        return "near"
    return "far"


def isco_groups(titles):
    """The ISCO-08 unit groups the ESCO registry gives these titles (a title it does not know adds nothing). Read only when occupation fit
    earns points (Matcher.occupation_targets): the registry is imported here, on use, never by the matching engine itself."""
    from jf import esco_roles
    return {code for code in (esco_roles.isco_of(t) for t in titles or ()) if code}
