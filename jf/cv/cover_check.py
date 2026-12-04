"""Cover letters: which achievement happened where.

The CV is read from a PDF, and the text comes out partly out of order (Education can land between two employers). The
local AI then mixes up employers. So the CV is first rebuilt into a list of employers, each with its own achievements,
and that list is what the AI is given. Afterwards every sentence of the letter that names an employer is checked: a
figure ($51M, 220%, a team of 12) or a name (Dubai, Twilio, RCS) that the CV places only at other employers is reported,
for example "220%: the letter puts it at Example Co; your CV has it at Other Co"."""
import re

FIGURE = re.compile(r"(?<![\w.])(?:(?:[$£€]|sek|usd|gbp|eur)\s?)?(\d[\d,.]*)(?:\s?(%|m\b|mn\b|bn\b|k\b|million\b|billion\b))?"
                    r"(?:\s?(sek|usd|gbp|eur|msek|mkr)\b)?(?:\s+([a-zåäö]+))?", re.I)
PHONE = re.compile(r"\+?\d[\d ()-]{8,}\d")


def figures(text):
    """The figures a text claims, normalised: '$51M' -> '51m', '220 per cent' -> '220%', 'SEK300m' -> '300m'.
    A bare number keeps the word after it ('team of 12 across' -> '12 across', '20 years' -> '20 years'), so a number
    that happens to appear somewhere else does not vouch for it. Years (2017) and phone numbers are left out."""
    t = PHONE.sub(" ", re.sub(r"(?i)\s?(per ?cent|procent)\b", "%", text or ""))
    out = []
    for m in FIGURE.finditer(t):
        num, unit, cur, word = m.group(1).rstrip(".,"), (m.group(2) or "").lower(), m.group(3), (m.group(4) or "").lower()
        if re.fullmatch(r"\d+,\d{1,2}", num):          # Swedish decimal comma: 1,5 -> 1.5
            num = num.replace(",", ".")
        num = num.replace(",", "")
        if not re.search(r"\d", num) or (re.fullmatch(r"(19|20)\d\d", num) and not unit):
            continue
        unit = {"million": "m", "mn": "m", "billion": "bn"}.get(unit, unit)
        out.append(num + unit if unit or cur else f"{num} {word}".strip())
    return out


def unvouched(letter, *sources):
    """Figures in the letter found in none of the sources. A bare number ('a team of 6 and ...') also counts as found
    when the word before it matches ('team of 6 across' in the CV): one matching neighbour is enough, a number on its
    own is not ('revenue of 45' is not vouched for by 'team of 12' or by '45 offices')."""
    src = " ".join(s or "" for s in sources)
    known = set(figures(src))
    out = set()
    for f in figures(letter):
        if f in known:
            continue
        num = f.split(" ")[0]
        if re.fullmatch(r"[\d.]+", num) and any(
                re.search(rf"(?i)(?<![\w-]){re.escape(m.group(1))}\s+{re.escape(num)}(?![\d.,]*\d|\s?%)", src)
                for m in re.finditer(rf"([A-Za-zÅÄÖåäö]+)\s+{re.escape(num)}(?![\d.,]*\d|\s?%)", letter)):
            continue
        out.add(f)
    return sorted(out)


def _cores(text):
    """Figures without the word after a bare number: 'team of 12 across' and 'a team of 12 people' are both '12'."""
    return {f.split(" ")[0] for f in figures(text)}


# ---- the CV as a list of employers -------------------------------------------------------------------------------
MON = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
DASH = r"\s*[–—-]\s*"
ROLE_HEAD = re.compile(rf"^(?P<emp>\S.*?)\s+(?P<when>{MON}\s+\d{{4}}{DASH}(?:{MON}\s+\d{{4}}|present|now|current))$", re.I)
YEARS_END = re.compile(rf"(?P<when>(?:19|20)\d\d{DASH}(?:(?:19|20)\d\d|present|now))$", re.I)
HEADING = re.compile(r"^[A-ZÅÄÖ&/(),. -]{5,}$")            # EDUCATION, CORE COMPETENCIES, or a spaced-out job title
NOT_A_NAME = {"ab", "ltd", "limited", "group", "inc", "plc", "llc", "gmbh", "sverige", "the"}
TITLE_WORDS = set("""VP SVP EVP CEO COO CCO CRO CMO CFO CTO EMEA APAC LATAM MEA NORDICS NORDIC GLOBAL INTERNATIONAL REGIONAL
VICE PRESIDENT CHIEF OFFICER HEAD DIRECTOR MANAGER LEAD SENIOR GENERAL EXECUTIVE MANAGING DEPUTY ASSOCIATE PRINCIPAL
SALES COMMERCIAL BUSINESS DEVELOPMENT CARRIER CARRIERS SERVICES RELATIONS PARTNERSHIPS PARTNER PARTNERS ALLIANCES
CHANNEL CHANNELS ACCOUNT ACCOUNTS KEY STRATEGIC STRATEGY OPERATIONS MARKETING PRODUCT PRODUCTS WHOLESALE ENTERPRISE
REVENUE GROWTH SOLUTIONS CUSTOMER CUSTOMERS COUNTRY DIVISION UNIT CONSULTANCY CONSULTING TRANSFORMATION INTERCONNECT
ROAMING MESSAGING VOICE DIGITAL PLATFORM PLATFORMS AFRICA MIDDLE EAST WEST NORTH SOUTH EUROPE ASIA AMERICAS PACIFIC
UK US OF AND FOR THE""".split())


def _spaced(line):
    """'V P C A R R I E R S E R V I C E S' (a title the PDF spaced out) -> True."""
    parts = line.split()
    return len(parts) >= 4 and sum(len(p) == 1 for p in parts) >= 0.8 * len(parts)


def _despace(line, vocab):
    """Rebuild a spaced-out title from the words used elsewhere in the CV: 'V P C A R R I E R ...' -> 'VP Carrier
    Services'. Unknown stretches are kept as they are."""
    s = "".join(line.split()).upper()
    best = [(0, [])] + [None] * len(s)                 # best[i] = (unknown letters, words) for s[:i]
    for i in range(len(s)):
        if best[i] is None:
            continue
        cost, words = best[i]
        for j in range(i + 1, min(len(s), i + 20) + 1):
            piece = s[i:j]
            known = piece in vocab or not any(ch.isalpha() for ch in piece)
            c = cost + (0 if known else len(piece))
            if best[j] is None or c < best[j][0] or (c == best[j][0] and len(words) + 1 < len(best[j][1])):
                best[j] = (c, words + [piece])
    out = []
    for w in best[len(s)][1]:
        if not w.isalpha():
            out.append(w)
        elif len(w) <= 3 and w not in {"AND", "THE", "FOR"}:
            out.append(w)                                 # VP, CEO, MEA
        else:
            out.append(w.capitalize() if w not in {"AND", "THE", "FOR", "OF"} else w.lower())
    return re.sub(r"\s+([,)])", r"\1", re.sub(r"\(\s+", "(", " ".join(out)))


def _names(emp, early=False):
    """'Basset AB, Kinnevik Group (Acquired by Enghouse)' -> {'Basset', 'Kinnevik'};
    'Workz Middle East, Dubai (Acquired by Trasna)' (earlier career: the part after the comma is the city) ->
    {'Workz Middle East', 'Workz'}; 'Citylink (IP-Only)' -> {'Citylink', 'IP-Only'}."""
    parens = [p.strip() for p in re.findall(r"\(([^)]*)\)", emp) if not re.match(r"(?i)acquired|part of|now ", p.strip())]
    parts = [p.strip() for p in re.sub(r"\([^)]*\)", " ", emp).split(",") if p.strip()]
    out = set()
    for p in (parts[:1] if early else parts) + parens:
        words = [w for w in p.split() if w.lower() not in NOT_A_NAME]
        if words:
            out.add(" ".join(words))
            if len(words) > 1 and (len(words[0]) >= 4 or words[0].isupper()):
                out.add(words[0])
    return {n for n in out if len(n) >= 2}


def cv_roles(cv_text):
    """[{'employer', 'names', 'title', 'when', 'points': [...]}] in CV order, and the lines that belong to no employer
    (profile, skills, education). Fewer than two employers found -> ([], all lines): the CV layout is not understood."""
    lines = [ln.strip() for ln in (cv_text or "").splitlines()]
    vocab = {w.upper() for w in re.findall(r"[A-Za-zÅÄÖåäö]+", cv_text or "")}
    vocab = {w for w in vocab if len(w) >= 4} | TITLE_WORDS   # 'ARR' from '$40M ARR' must not split 'CARRIER'
    vocab |= {w + "S" for w in vocab}
    roles, other, cur, early, i = [], [], None, False, 0
    while i < len(lines):
        ln = lines[i]
        i += 1
        if not ln:
            continue
        head = ROLE_HEAD.match(ln)
        if not head and "—" in ln and not YEARS_END.search(ln) and i < len(lines) and YEARS_END.search(ln + " " + lines[i]):
            ln, i = ln + " " + lines[i], i + 1           # an earlier-career line the PDF wrapped
        if head:
            cur = {"employer": head["emp"].strip(), "names": _names(head["emp"]), "title": "", "when": head["when"],
                   "points": []}
            roles.append(cur)
            continue
        if "—" in ln and YEARS_END.search(ln):             # 'Key Account Manager — Example Co (Division), Example City 2002 – 2004'
            title, rest = ln.split("—", 1)
            when = YEARS_END.search(rest)["when"]
            emp = rest[:YEARS_END.search(rest).start()].strip()
            cur = {"employer": re.sub(r",[^,(]*$", "", emp).strip(), "names": _names(emp, early=True),
                   "title": title.strip(), "when": when, "points": []}
            roles.append(cur)
            continue
        if HEADING.match(ln) and not any(c.islower() for c in ln):
            if cur is not None and not cur["title"] and not cur["points"] and _spaced(ln):
                cur["title"] = _despace(ln, vocab)        # the job title right under the employer
                continue
            early = "EARLIER" in ln.replace(" ", "").upper() or early
            cur = None                                    # EDUCATION, CORE COMPETENCIES ...: no employer's text
            other.append(ln)
            continue
        if cur is None:
            other.append(ln)
        elif ln.startswith(("•", "-", "–", "*", "●", "▪")) or not cur["points"]:
            cur["points"].append(ln.lstrip("•-–*●▪ ").strip())
        else:
            cur["points"][-1] += " " + ln                 # a bullet the PDF wrapped
    if len(roles) < 2:
        return [], [ln for ln in lines if ln]
    return roles, other


def career_text(roles, other):
    """The CV as the AI is given it: each employer with its own achievements, then the rest."""
    out = ["CAREER - every achievement is listed under the employer where it happened:"]
    for r in roles:
        out.append(f"\n{r['employer']}" + (f", {r['title']}" if r["title"] else "") + f" ({r['when']}):")
        out += [f"  - {p}" for p in r["points"]]
    out.append("\nREST OF THE CV (profile, skills, education - a summary; its figures belong to the employers above):")
    out += other
    return "\n".join(out)


# ---- the check -------------------------------------------------------------------------------------------------
TOKEN = re.compile(r"(?<![\w&/-])[A-ZÅÄÖ][\w&/-]*[A-Za-z0-9]")


def _tokens(sentence):
    """Capitalised words and acronyms, without the sentence's first word ('Led', 'At')."""
    found = TOKEN.findall(sentence)
    first = re.match(r"\W*([\w&/-]+)", sentence)
    if found and first and found[0] == first.group(1):
        found = found[1:]
    return set(found)


def _sentences(text):
    return [s for s in re.split(r"(?<=[.!?;])\s+", text) if s.strip()]


def _mentions(sentence, names):
    return any(re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", sentence) for n in names)


def misplaced(letter, roles, advert="", target=""):
    """Claims the letter credits to an employer where the CV does not put them. A sentence that names no employer is
    read as being about the employer named last in the same paragraph. -> ['220%: the letter puts it at Tyntec; your
    CV has it at Other Co', ...]. `target` is the employer being applied to: a sentence about your past work that names
    it ('... cementing Mastercard's position') is reported too."""
    if not roles:
        return []
    names = set().union(*(r["names"] for r in roles))
    target_names = {n for n in _names(target or "") if n not in names and not any(n in m.split() for m in names)}
    advert_words = {w.lower() for w in re.findall(r"[\w&/-]+", advert or "")}
    claims = []
    for r in roles:
        body = " ".join(r["points"])
        words = set()
        for p in r["points"]:
            for s in _sentences(p):
                words |= _tokens(s)
        words = {w for w in words if not any(w == n or w in n.split() for n in names) and w.lower() not in advert_words}
        claims.append((_cores(body), words))
    found = []
    for para in re.split(r"\n\s*\n", letter or ""):
        context = set()
        for s in _sentences(para):
            named = {i for i, r in enumerate(roles) if _mentions(s, r["names"])}
            owned = [(item, {i for i, (figs, words) in enumerate(claims) if item in (figs if kind == "fig" else words)})
                     for kind, items in (("fig", _cores(s)), ("word", _tokens(s))) for item in sorted(items)]
            owned = [(item, owners) for item, owners in owned if owners]
            if target_names and not named and _mentions(s, target_names) and (context or owned):
                at = " and ".join(_short(roles[i]) for i in sorted(context or set().union(*(o for _, o in owned))))
                quote = s.strip() if len(s) <= 160 else s.strip()[:157] + "..."
                msg = f"'{quote}': the letter credits {target} with what you did at {at}"
                if msg not in found:
                    found.append(msg)
            context = named or context
            if not context:
                continue
            wrong = {}                                    # (where the letter puts it, where the CV has it) -> items
            for item, owners in owned:
                if not owners & context:
                    at = " and ".join(_short(roles[i]) for i in sorted(context))
                    has = " and ".join(_short(roles[i]) for i in sorted(owners))
                    wrong.setdefault((at, has), []).append(item)
            for (at, has), items in wrong.items():
                one = len(items) == 1
                msg = (f"{', '.join(items)}: the letter puts {'it' if one else 'them'} at {at}; "
                       f"your CV has {'it' if one else 'them'} at {has}")
                if msg not in found:
                    found.append(msg)
    return found


def _short(role):
    """'Basset AB, Kinnevik Group (Acquired by Enghouse)' -> 'Basset AB, Kinnevik Group'."""
    return re.sub(r"\s*\([^)]*\)", "", role["employer"]).strip()
