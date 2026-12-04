"""Job e-mails in your Gmail, linked to your jobs (the owner, 16 Nov 2026: 'Yes read them', 'go back one month').

What it looks for, over the last 120 days (config.json 'mail_tracking' > 'days_back'), in all your mail: application confirmations, rejections and interview
invitations, in English, Swedish, German, French, Spanish, Norwegian, Danish and Dutch (the words are in packs/mail_phrases.json; an e-mail the
reader is not sure about is shown as 'Check this e-mail', never as a suggestion). LinkedIn's job-alert e-mails are left out (they are read as a job source already).

How it reads: over IMAP, read-only, with BODY.PEEK - nothing is marked read, moved, labelled, deleted or sent. Only the
date, the sender's name, the subject, the kind of e-mail and the job it belongs to are kept (state/mail_events.json);
the text of the e-mail is read to decide that and then dropped.

What it changes: nothing by itself. The dashboard shows each e-mail with a suggestion ('Mark as applied on 12 Nov',
'Stage: rejected by employer') that you confirm with a click.
"""
import email
import email.policy
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from datetime import datetime, timedelta
from email.utils import parseaddr, parsedate_to_datetime

from . import mail_langs, mail_sequence
from jf.tracker.contacts import name_words
from .core import short_err, strip_html
from jf.profile.state import load_state, save_state

DAYS = 120          # how far back (config.json 'mail_tracking' > 'days_back'); the owner, 16 Nov 2026: 'go back further' is fine
KEEP_DAYS = 365
MAX_MAILS = 1000
PACK = Path(__file__).resolve().parent.parent / "packs" / "mail_phrases.json"
KINDS = ("applied", "rejected", "interview")      # no 'offer' kind: words alone could not tell a job offer from an interview (step M, four Opus
# reviews, 30 Nov 2026); an offer is read by the local-AI reading with a checked quote (LANGUAGE-DESIGN-FABLE 4.5 step 7)
# structure patterns of the pack (P2.2 delta): no-reply senders, 'applied ... role', conditional rejection sentences, acknowledgement structure,
# decision verbs, interview-invite structure (subject, meeting link, clock time), social words
EXTRA_PATTERNS = ("noreply_sender", "application_role", "conditional_rejection", "ack_structure", "decision_verbs", "invite_subject", "meeting_link", "clock_time", "social_words", "interview_word", "reply_subject",
                  "cancelled", "cancelled_unless_before", "rescheduled")
# thresholds used when the pack does not give its own (see packs/mail_phrases.json 'thresholds')
_THRESHOLDS = {"sure": 3.0, "margin": 1.0, "unsure": 1.5, "none_wins": 0.8, "rejected_discount_from": 3.5, "applied_discount": 0.5, "specific": 4.0}


@lru_cache(maxsize=1)
def _phrases():
    return _compile_pack(False)


_FULL_ONLY = {}


def _phrases_full():
    """The pack without the words of languages that are not 'full' yet (the reference a sure reading must hold up against); rebuilt when _phrases is."""
    key = id(_phrases())
    if key not in _FULL_ONLY:
        _FULL_ONLY.clear()
        _FULL_ONLY[key] = _compile_pack(True)
    return _FULL_ONLY[key]


def _compile_pack(only_full):
    """packs/mail_phrases.json compiled: {'signals': {kind: [(regex, weight)]}, 'quote': [regex], 'expert': regex|None, ...}. A missing or damaged
    pack gives {} and the reader then claims nothing (D-24: the words are data, not code)."""
    try:
        data = json.loads(PACK.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    data = mail_langs.merge(data, only_full=only_full)       # per-language packs (packs/mail_phrases/*.json); a missing or damaged one adds nothing
    flags = re.I | re.M
    signals, guards = {}, {}
    for kind in KINDS + ("none",):
        rows, marks = [], []
        for row in (data.get("signals") or {}).get(kind) or []:
            try:
                rows.append((re.compile(row[0], flags), float(row[1])))
            except (re.error, TypeError, ValueError, IndexError):
                continue
            marks.append(tuple(str(g) for g in row[2]) if len(row) > 2 and isinstance(row[2], list) else ())
        signals[kind], guards[kind] = rows, marks
    clause_guards = {}
    for name, g in (data.get("clause_guards") or {}).items():       # step M: a guarded row's hit is judged in the part of the text the guard names
        try:
            clause_guards[name] = (tuple(g.get("where") or ()), re.compile(str(g["pattern"]), flags))
        except (re.error, TypeError, KeyError, AttributeError):
            continue
    quote = []
    for x in data.get("quote_markers") or []:
        try:
            quote.append(re.compile(x, flags))
        except re.error:
            continue
    try:
        expert = re.compile(str(data.get("expert_networks") or "(?!)"), re.I)
        subject_words = re.compile(str(data.get("subject_words") or "(?!)"), re.I)
        job_context = re.compile(str(data.get("job_context") or "(?!)"), re.I)
        job_senders = re.compile(str(data.get("job_senders") or "(?!)"), re.I)
        regret = re.compile(str(data.get("regret_markers") or "(?!)"), re.I)
        extra = {k: re.compile(str(data.get(k) or "(?!)"), re.I) for k in EXTRA_PATTERNS}
    except re.error:
        expert = subject_words = job_context = job_senders = regret = re.compile("(?!)")
        extra = {k: re.compile("(?!)") for k in EXTRA_PATTERNS}
    return {"check_only": bool(data.get("has_check_only")), "signals": signals, "guards": guards, "clause_guards": clause_guards, "quote": quote, "expert": expert, "subject_words": subject_words, "job_context": job_context, "job_senders": job_senders, "regret": regret, **extra,
            "search_words": [str(w) for w in data.get("search_words") or [] if isinstance(w, str) and w],
            "bulk_headers": _bulk_headers(data.get("bulk_headers")),
            "thresholds": {**_THRESHOLDS, **{k: float(v) for k, v in (data.get("thresholds") or {}).items() if isinstance(v, (int, float))}},
            "subject_boost": float(data.get("subject_boost") or 1.5), "early_boost": float(data.get("early_boost") or 1.3),
            "early_chars": int(data.get("early_chars") or 300), "body_chars": int(data.get("body_chars") or 4000)}


def _bulk_headers(rows):
    """Pack 'bulk_headers' compiled: [(header name, value regex or None for 'present at all')]; a broken row is left out."""
    out = []
    for row in rows or []:
        try:
            out.append((str(row[0]), re.compile(row[1], re.I) if row[1] else None))
        except (re.error, TypeError, IndexError):
            continue
    return out


def is_bulk(msg):
    """True when the mail's headers say it is list or bulk mail (pack 'bulk_headers': List-Id, Precedence bulk / list / junk)."""
    for name, rx in _phrases().get("bulk_headers") or ():
        v = msg.get(name)
        if v is not None and (rx is None or rx.search(str(v))):
            return True
    return False


def hiring_domains():
    """The hiring systems' mail domains (pack 'hiring_domains', step M): data that is the same in every language."""
    return mail_sequence.pack_list("hiring_domains")


def hiring_sender(sender):
    """True when the address in `sender` ('Name <a@b>' or 'a@b') is at a hiring system's domain or a subdomain of one. The real address
    (parseaddr), never an address written in the display name."""
    addr = parseaddr(sender or "")[1]
    dom = addr.rpartition("@")[2].lower().rstrip(".") if "@" in addr else ""
    return bool(dom) and any(dom == d or dom.endswith("." + d) for d in hiring_domains())


def gmail_query(days):
    """The Gmail search that picks the candidate e-mails: the pack's words (all the languages it knows), or a hiring system as sender
    (step M: 'Next steps' or 'Our chat on Tuesday' from an applicant tracking system names no search word)."""
    words = _phrases().get("search_words") or ["application", "interview"]
    terms = " OR ".join([f'"{w}"' if " " in w else w for w in words] + [f"from:{d}" for d in hiring_domains()])
    return f"newer_than:{days}d -from:jobalerts-noreply@linkedin.com -category:promotions -category:social ({terms})"


def linked_senders(marks, events):
    """The senders the wider Gmail search may name (the owner, M1, 30 Nov 2026): the sender domains of the e-mails linked to an application
    marked applied (the employer's own or its hiring system's; never a private-mail or LinkedIn domain), and the employer's name only for an
    application no such e-mail has come from yet (a name also matches the employer's shop or newsletter, a hiring domain does not)."""
    applied = {k for k, m in (marks or {}).items() if isinstance(m, dict) and m.get("applied")}
    domains, has_domain = [], set()
    for e in events or ():
        dom = str(e.get("domain") or "").lower()
        key = e.get("job_key") if e.get("job_key") in applied else "mail:" + str(e.get("id"))
        if key in applied and "." in dom and dom.split(".")[0] not in PERSONAL_MAIL and not dom.endswith("linkedin.com"):
            domains.append(dom)
            has_domain.add(key)
    names = []
    for k in sorted(applied - has_domain):
        j = marks[k].get("job") or marks[k].get("info") or {}
        name = re.sub(r"\s+", " ", re.split(r"[,(']", str(j.get("employer") or ""))[0]).strip().lower()      # 'NTT DATA, Inc.' -> 'ntt data'; 'Hansen Technologies' stays whole (a surname alone would match people)
        if len(name) >= 3 and not name.startswith("confidential"):
            names.append(name)
    return list(dict.fromkeys(names + domains))


def linked_query(days, linked):
    """The second Gmail search: the Social and Promotions tabs and calendar invites, from the linked senders only. '' when there are none."""
    linked = [re.sub(r'["()]', " ", x).strip() for x in linked or ()]          # a quote or bracket in a name would break the search
    terms = [f"from:{x}" if re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", x) else f'from:"{x}"' for x in linked if x]
    if not terms:
        return ""
    return f"newer_than:{days}d (category:social OR category:promotions OR filename:ics) ({' OR '.join(terms)})"


def expert_network(text):
    """True for an expert-network firm (not an employer); the names are in the pack."""
    rx = _phrases().get("expert")
    return bool(rx and rx.search(text or ""))


def _job_subject():
    return _phrases().get("subject_words") or re.compile("(?!)")


LI_SENT = re.compile(r"(?i)your application was sent to (.+?)\s*$")


def _own_text(body, p):
    """The part of the e-mail that is new: quoted lines ('> ...') and everything under 'On ... wrote:' (an older message in the thread) are left out."""
    lines = []
    for line in (body or "").splitlines():
        if any(q.search(line) for q in p["quote"]):
            break
        if not line.lstrip().startswith(">"):
            lines.append(line)
    return chr(10).join(lines)[:p["body_chars"]]


_CLAUSE_END = re.compile(r"[!?;\n]|\.(?!\s?\d)|:(?!\d)")      # a time ('10:00', 'kl. 10') does not end a clause (MAIL4)
_PHRASE_END = re.compile(r"[!?;\n,]|\.(?!\s?\d)|:(?!\d)|\b(and|but|so|och|men|und|aber|et|mais|y|pero|og|en|maar)\b", re.I)


def _clause_search(rx, text, names, p, whole=None):
    """The first match of `rx` in `text` that no named clause guard rejects (pack 'clause_guards', whose 'clause_guards_about' says
    what each part is: before / near_before / match / object / near_after / after / mail). No names: rx.search."""
    if not names:
        return rx.search(text)
    for m in rx.finditer(text):
        start = max((x.end() for x in _CLAUSE_END.finditer(text, 0, m.start())), default=0)
        near = max((x.end() for x in _PHRASE_END.finditer(text, 0, m.start())), default=0)
        end = _CLAUSE_END.search(text, m.end())
        stop = _PHRASE_END.search(text, m.end())
        obj = m.group("obj") if "obj" in rx.groupindex and m.group("obj") else m.group(0)
        parts = {"before": text[start:m.start()], "near_before": text[near:m.start()], "match": m.group(0), "object": obj,
                 "near_after": text[m.end():stop.start() if stop else len(text)], "after": text[m.end():end.start() if end else len(text)],
                 "mail": text if whole is None else whole}     # the whole mail (subject and own text): a subject hit sees the body
        if not any(gx.search(" ".join(parts.get(w, "") for w in where)) for where, gx in (p["clause_guards"].get(n, ((), None)) for n in names) if gx):
            return m
    return None


def _cancelled(subject, text, p):
    """When the mail states that an interview or meeting is cancelled (pack 'cancelled', every language), in the subject ('Canceled:
    Interview ...') or its own text, never in a clause that starts with a condition ('If the interview is cancelled ...', pack
    'cancelled_unless_before'): the words after that statement (a new time may follow). Otherwise None."""
    for part, rest in ((text, ""), (subject, text)):      # the text first: the subject of a cancelled event repeats its old time
        for m in p["cancelled"].finditer(part):
            start = max((x.end() for x in _CLAUSE_END.finditer(part, 0, m.start())), default=0)
            if not p["cancelled_unless_before"].search(part[start:m.start()]):
                return part[m.end():] + "\n" + rest
    return None


def read_mail(subject, body, keep_quoted=False, sender="", job_known=False, _pack=None):
    """What an e-mail is, with how sure that is (see _read_mail). A refusal row switched off because its clause offers another day ('not
    Monday, but Tuesday works') makes the reading 'unsure' only when it decides the result: the mail is read once more with those rows
    counted and the rows marked 'adds_only' left out, and a sure reading that this changes is for you to check; a switch-off in an
    unrelated clause changes nothing (MAIL4, Opus review 19)."""
    out, off = _read_mail(subject, body, keep_quoted, sender, job_known, _pack=_pack)
    if off and out["kind"] in KINDS:
        alt = _read_mail(subject, body, keep_quoted, sender, job_known, alt=True, _pack=_pack)[0]
        # a reading that is not a rejection never stays sure when a switched-off refusal adds anything to 'rejected' (the booking words of a
        # feedback call can outweigh even a whole refusal row without changing the top kind, Opus reviews 20 and 21); a rejection stays sure
        # when the second reading agrees
        refused = out["kind"] != "rejected" and alt["scores"].get("rejected", 0.0) > out["scores"].get("rejected", 0.0)
        if alt["kind"] != out["kind"] or refused:
            out.update(kind="unsure", confidence=min(0.5, out["confidence"]))
    pack = _pack if _pack is not None else _phrases()
    # a language not yet proven on its bench never gives a sure reading on its own words (MAIL-LANG-01): the mail is read again without them
    return mail_langs.cap(out, lambda: read_mail(subject, body, keep_quoted, sender, job_known, _pack=_phrases_full()) if pack.get("check_only") else None)


def _read_mail(subject, body, keep_quoted=False, sender="", job_known=False, alt=False, _pack=None):
    """(reading, off): the reading of read_mail, and whether a refusal row was switched off for another day. With alt the switched-off
    rows are counted and the rows marked 'adds_only' are left out.
    What an e-mail is, with how sure that is: {'kind': 'applied'|'rejected'|'interview'|'unsure'|'', 'confidence': 0-1, 'likely': kind, 'scores': {...}}.
    Every signal of the pack (all languages) that matches adds its weight, more in the subject and in the first lines; a rejection that also thanks you
    for applying counts as a rejection; 'not about you' signals (alerts, payments, newsletters) win when they are as strong as the best kind.
    Below the 'sure' score, or when two kinds are too close, the answer is 'unsure' (the dashboard says 'Check this e-mail'), never a guess."""
    p = _pack if _pack is not None else _phrases()
    empty = {"kind": "", "confidence": 0.0, "likely": "", "scores": {}}
    if not p:
        return empty, False
    subject = subject or ""
    if p["expert"].search(subject + " " + (body or "")[:600]):
        return empty, False
    text = (body or "")[:p["body_chars"]] if keep_quoted else _own_text(body, p)
    conditional = p["conditional_rejection"].sub(" ", text)      # 'if you have not heard within two weeks you have not been selected' is a promise of a no, not a no
    ack = bool(p["ack_structure"].search(subject + chr(10) + text))
    text = conditional
    whole = subject + chr(10) + text       # what a guard on the whole mail reads
    scores, specific = {}, set()
    offered_day = False         # a refusal row was switched off because its clause offers another day (MAIL4)
    # 'Not a job' words count wherever they are, as on main. A footer rule by position (count them only at the top) was built and dropped
    # (Seat 34, 30 Nov 2026, after four Opus truth reviews found a new wrong shape each time): step M replaces it by structure (a hiring-system
    # sender, an employer you applied to, a reply in a known thread).
    for kind, rows in p["signals"].items():
        total = 0.0
        for (rx, w), names in zip(rows, p["guards"].get(kind) or [()] * len(rows)):
            if alt:
                if "adds_only" in names:
                    continue            # a row that may only add a reading ('not Monday, but Tuesday works')
                names = tuple(n for n in names if n != "another_day_offered")
            if _clause_search(rx, subject, names, p, whole):
                total += w * p["subject_boost"]
                hit = True
            else:
                m = _clause_search(rx, text, names, p, whole)
                hit = bool(m)
                if m:
                    total += w * (p["early_boost"] if m.start() < p["early_chars"] else 1.0)
            if hit and w >= p["thresholds"]["specific"]:
                specific.add(kind)          # a whole hiring-process phrase ('not to progress with your application') is job context by itself
            if not hit and "another_day_offered" in names and (rx.search(subject) or rx.search(text)):
                offered_day = True
        scores[kind] = round(total, 2)
    t = p["thresholds"]
    if ack and not p["decision_verbs"].search(subject + chr(10) + text):
        scores["rejected"] = 0.0     # an acknowledgement that explains what happens next: a rejection needs an explicit decision verb
    after_cancel = _cancelled(subject, text, p)      # 'the interview has been cancelled', in every language: a cancelled meeting is no invitation
    cancelled = after_cancel is not None
    meeting = bool(p["meeting_link"].search(text)) and bool(p["clock_time"].search(subject + chr(10) + text)) and not cancelled
    if meeting and p["invite_subject"].search(subject) and not p["social_words"].search(subject) and (p["job_context"].search(subject + " " + text) or job_known or p["job_senders"].search(sender or "")):
        scores["interview"] = round(max(scores["interview"], t["sure"] + t["margin"] + 0.5), 2)      # a calendar invite or an 'Interview ... Confirmation' with time and meeting link
        scores["none"] = 0.0
        specific.add("interview")
    if p["reply_subject"].search(subject) and not keep_quoted and not cancelled:
        head = text[:600]       # a reply: its first NEW lines say what it is; the older messages are already dropped
        if p["interview_word"].search(head) and (p["clock_time"].search(head) or p["meeting_link"].search(head)) and not p["social_words"].search(subject + " " + head):
            scores["interview"] = round(max(scores["interview"], t["sure"] + t["margin"] + 0.5), 2)
            scores["none"] = 0.0
    if scores["rejected"] >= t["rejected_discount_from"]:
        scores["applied"] = round(scores["applied"] * t["applied_discount"], 2)     # a thanks-for-applying line opens most rejections
    if scores["interview"] >= t.get("interview_discount_from", 3.5):
        scores["applied"] = round(scores["applied"] * t["applied_discount"], 2)     # an invitation usually thanks you for applying first
    ranked = sorted(KINDS, key=lambda k: -scores[k])
    top, second = scores[ranked[0]], scores[ranked[1]]
    out = {"kind": "", "confidence": 0.0, "likely": "", "scores": scores}
    if top < t["unsure"] or scores["none"] >= t["none_wins"] * top:
        return out, offered_day
    has_context = job_known or hiring_sender(sender) or bool(p["job_context"].search(subject + " " + text) or p["job_senders"].search(sender or "")) or (scores["none"] == 0 and ranked[0] in specific)
    if scores["none"] > 0 and not has_context:
        return out, offered_day          # a card, loan or permit 'application' with no job word anywhere is not about a job
    out["likely"] = ranked[0]
    # direction safety: an acknowledgement that also carries a regret word is never confident (a rejection must not be filed as 'application sent')
    careful = ranked[0] == "applied" and bool(p["regret"].search(subject + " " + text))
    # a cancelled interview is for you to check, unless the mail says what follows: an interview reading needs a new time after the
    # cancellation (pack 'rescheduled' and a clock time: a calendar cancellation repeats the old time), a rejection reading a decision verb
    # ('decided to move forward with another candidate'); a hold decides nothing on you
    moved = cancelled and bool(p["rescheduled"].search(after_cancel)) and bool(p["clock_time"].search(after_cancel))
    careful = careful or (cancelled and ((ranked[0] == "interview" and not moved)
                                         or (ranked[0] == "rejected" and not p["decision_verbs"].search(subject + chr(10) + text))))
    if has_context and not careful and top >= t["sure"] and top - second >= t["margin"]:
        out.update(kind=ranked[0], confidence=round(min(0.99, top / 6.0), 2))
    else:
        out.update(kind="unsure", confidence=round(min(0.5, top / 6.0), 2))
    return out, offered_day


def classify(subject, body):
    """'rejected', 'interview', 'applied' or '' (not about an application of yours, or not sure: read_mail says which)."""
    kind = read_mail(subject, body)["kind"]
    return kind if kind in KINDS else ""


# ---- which employer and which job an e-mail is about: read from the e-mail itself, never from the 'similar jobs'
# a LinkedIn e-mail lists under it
SUBJECT_EMP = [re.compile(p, re.I) for p in (
    r"application was sent to (.+?)\s*$", r"(?:applying|applied|application) (?:to|with|at) (.+?)\s*(?:[!.]|$| [-–|] )",
    r"(?:application|ansökan) (?:at|hos|på) (.+?)\s*(?:[!.]|$)", r"[-–|]\s*([^-–|]{2,40}?)\s*$", r"^(.{2,40}?) application\b")]
TITLE_IN_BODY = [re.compile(p, re.I) for p in (
    r"(?:received|got) your application (?:for|to) (?:the (?:role|position) (?:of )?)?(?:the )?(.{4,90}?)(?:,? \(?(?:id|ref)\b|, \d{4,}|"
    r" position\b| role\b| at \b|, and\b|[.!(]|\s+-\s)",
    r"thank you for your application (?:for|to) (?:the (?:role|position) (?:of )?)?(?:the )?(.{4,90}?)(?:,? \(?(?:id|ref)\b|, \d{4,}|"
    r" position\b| role\b| at \b| and your\b|[.!(]|\s+-\s)",
    r"your application (?:for|to) (?:the (?:role|position) (?:of )?)?(?:the )?(.{4,90}?)(?: at | position\b| role\b|[.!(,])",
    r"appl(?:ying|ied) (?:for|to) (?:the (?:role|position) (?:of )?)?(?:the )?(.{4,90}?)(?: position\b| role\b| job\b| at \b|[.!(,])",
    r"interest in (?:the )?(.{4,70}?)(?: role\b| position\b| job\b| at \b|[.!(,])",
    r"^(?:update|news|an update|status|decision|feedback) (?:on|about|to|regarding) your (?!online\b|recent\b|job\b|latest\b|application\b)(.{4,60}?) application\b")]
SENDER_NOISE = re.compile(r"(?i)\b(hiring|resourcing|recruiting|recruitment|talent( acquisition)?|careers?|jobs|team|hq|hr|people|"
                          r"global support|support|workday|no[- ]?reply|noreply|via linkedin|rekrytering|rh|rrhh|recrutement|selecci[oó]n|rekruttering)\b")
GENERIC_DOMAINS = {"gmail", "googlemail", "outlook", "hotmail", "yahoo", "icloud", "linkedin", "myworkday", "workday",
                   "greenhouse", "lever", "smartrecruiters", "teamtailor", "ashbyhq", "icims", "jobvite", "successfactors",
                   "workable", "recruitee", "bamboohr", "personio", "mail", "email", "jobs", "careers", "career"}


PERSONAL_MAIL = {"gmail", "googlemail", "hotmail", "outlook", "live", "yahoo", "icloud", "me", "protonmail", "proton"}
NOT_A_NAME = re.compile(r"(?i)\b(your|you|we|our|regarding|track|keep|thank|thanks|update|let'?s|stay|connected|hello|hi|dear|"
                        r"application|applying|status|received|got|job|position|role|cv|resume|résumé|re|fwd?|next|steps?|updates?|interview|invitation|confirmation|"
                        r"offer|decision|feedback|follow|follow-up|reminder|assessment|test|screening|call|meeting)\b")


TIME_CHUNK = re.compile(r"(?i)\b\d{1,2}[:. ]\d{2}\b|\b(?:CET|CEST|GMT|UTC|BST|PM|AM)\b")      # '10 45 CET' from a calendar subject is no employer


def _ats_label(addr):
    """The first label of the hiring-system domain an address belongs to ('ashbyhq' for an Ashby address), '' for a private or an employer's own address."""
    host = (addr or "").split("@")[-1].lower()
    for d in mail_sequence.shared_domains():
        if d.split(".")[0] in PERSONAL_MAIL or d in ("linkedin.com", "indeed.com", "mail.indeed.com"):
            continue
        if host == d or host.endswith("." + d):
            return d.split(".")[0].replace("-", "")
    return ""


def _ats_employer(addr):
    """The employer a hiring-system address names itself: the subdomain (pack employer_subdomain_domains) or the local part (employer_localpart_domains)."""
    local, _, host = (addr or "").lower().partition("@")
    for d in mail_sequence.pack_list("employer_subdomain_domains"):
        if host.endswith("." + d):
            label = host[:-len(d) - 1].split(".")[-1]
            if label not in ("mail", "jobs", "careers", "no-reply", "noreply", "eu", "us") and len(label) > 2:
                return label
    if host in mail_sequence.pack_list("employer_localpart_domains") and len(local) > 2 and not re.search(r"(?i)no[-_.]?reply|workday", local):
        return local
    return ""


def employers_in(subject, sender_name, sender_addr, body=""):
    """Every way the e-mail names the employer, best first: LinkedIn's 'sent to X', the sender ('Ella Zwart from
    ServiceNow', 'Kraken Hiring Team'), the subject ('Thanks, Kraken') and the address (deel.com,
    mail.amazon.jobs). A phrase such as 'We got your' or "Let's Stay Connected" is not a name and is dropped."""
    out = []
    m = LI_SENT.search(subject or "")
    if m:
        out.append(m.group(1))
    m = re.search(r"(?i)\b(?:from|at|@)\s+(.+)$", sender_name or "")
    sender = m.group(1) if m else sender_name or ""
    if not m and ((sender_addr or "").split("@")[-1].lower().split(".")[0] in PERSONAL_MAIL
                  or (re.fullmatch(r"[A-ZÅÄÖ][a-zåäöé'-]+(?: [A-ZÅÄÖ][a-zåäöé'-]+){1,2}", sender.strip()) and not SENDER_NOISE.search(sender))):
        sender = ""                          # 'John Madtes' is a person, not an employer: the address says more
    host = (sender_addr or "").split("@")[-1].lower().split(".")
    ats = _ats_label(sender_addr)
    if ats and re.sub(r"\W", "", sender.lower()) and ats.startswith(re.sub(r"\W", "", sender.lower())[:max(4, len(re.sub(r"\W", "", sender.lower())))]):
        sender = ""                          # 'Ashby', 'Greenhouse', 'SmartRecruiters' write for many employers: the sender name is the system, not the employer
    own = _ats_employer(sender_addr)         # <employer>.teamtailor-mail.com and <employer>@myworkday.com name the employer themselves
    if own:
        out.append(own)
    # 'Francesca Biasella - Formalize' -> 'Formalize' first; 'Telia Company Workday - no reply' -> 'Telia Company'
    # (the parts that are no name are dropped by the cleaning below)
    out += list(reversed(re.split(r"\s+[-–|]\s+", sender)))
    late = []
    for rx in SUBJECT_EMP[1:]:
        m = rx.search(subject or "")
        if m:
            (late if rx is SUBJECT_EMP[3] else out).append(m.group(1))      # the last words after ' - ' are often the job ('... - Planner'): only when nothing better names the employer
    if host and ".".join(host[-2:]) in mail_sequence.pack_list("employer_via_body_domains"):
        m = re.search(r"(?i)\b(?:position|role|job|vacancy|post)\s+(?:at|with)\s+([A-Z][\w&.' -]{1,40}?)(?=[.,!?\n]|\s+(?:and|has|is|will|our|we)\b|$)", (body or "")[:1500])
        if m:
            out.insert(0, m.group(1))        # a platform that sends for many employers (an EOR / payroll system) names the employer in the text, not in the sender
    labels = [h for h in host[:-1] if h not in GENERIC_DOMAINS and len(h) > 2 and not (ats and ats.startswith(h.replace("-", "")[:max(4, len(h))]))] + ([host[-2]] if len(host) > 1 and host[-1] == "jobs" else [])
    out += [x.replace("-", " ") for x in labels[-1:]] + late      # 'northgate-labs' is 'Northgate Labs'
    clean = []
    for e in out:
        e = re.sub(r"\s+", " ", SENDER_NOISE.sub(" ", re.sub(r"[^\w&.' -]", " ", e or ""))).strip(" -.,'")
        if (len(e) >= 2 and e.lower() not in GENERIC_DOMAINS and not NOT_A_NAME.search(e) and not TIME_CHUNK.search(e)
                and e.lower() not in [c.lower() for c in clean]):
            clean.append((e.title() if " " in e else e[:1].upper() + e[1:]) if e.islower() else e)
    return _fuller_first(clean, subject, body)


def _fuller_first(names, subject, body):
    """'Harbour HR' + harbourkitchens.example: a name that is only the start of a later candidate (the address label) is cut short, so the
    fuller one goes first, written as the mail itself writes it ('Harbour Kitchens') when the text has it, else as the label."""
    compact = lambda s: re.sub(r"\W", "", s.lower())
    for i, short in enumerate(names):
        cs = compact(short)
        for full in names[i + 1:]:
            cf = compact(full)
            if len(cs) >= 4 and len(cf) > len(cs) and cf.startswith(cs) and " " not in full:
                text = (subject or "") + " " + (body or "")[:1500]
                spelled = next((w.group(1) for w in re.finditer(r"(?<!\w)([A-ZÅÄÖ][\w'&-]*(?: [A-ZÅÄÖ][\w'&-]*){1,3})(?!\w)", text)
                                if compact(w.group(1)) == cf), "")
                best = spelled or full
                return [best] + [n for n in names if n not in (best, short, full)]
    return names


def title_in(subject, body, employer=""):
    """The job title the e-mail names, if it names one."""
    li = LI_SENT.search(subject or "")
    if li:            # LinkedIn: 'Your application was sent to Example Co VP Sales EMEA North Example Co London' (the name as written)
        name = li.group(1).strip()
        m = re.search(r"(?i)was sent to " + re.escape(name) + r"\s+(.{4,100}?)\s+" + re.escape(name) + r"(?!\w)", body)
        if m:
            return m.group(1).strip(" -–")
    # 'We got your application Head of Customer Success' - but not 'Your Application with Kraken Tech' or '... - Formalize'
    m = re.search(r"(?i)^(?:we got|we received|we have received|regarding|re:)?\s*your application(?: for| to)?\s+"
                  r"(?!was\b|has\b|is\b|with\b|at\b|from\b|to\b|-|–|:)(.{5,80})$", (subject or "").strip())
    if m and not (employer and same_employer(m.group(1), employer)):
        return _title_cut(m.group(1).strip(" -–:"))
    return _title_cut(_title_from(subject, body, employer)) or _marked_title(subject, body, employer)


def _marked_title(subject, body, employer=""):
    """The title after a word that introduces it (the pack's title_markers, any language)."""
    marks = mail_sequence.pack_list("title_markers")
    if not marks:
        return ""
    rx = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(m) for m in marks) + r")\s+(?:(?:the|som|als|de|d'|del|la|le|el)\s+)?(.{3,70}?)(?=[.,;:!?(\n]|\s+(?:at|hos|bei|chez|en|på|i|bij|and|och|und|et|y|og)\s|$)", re.I)
    for text in (subject or "", (body or "")[:3000]):
        for m in rx.finditer(text):
            t = _title_cut(m.group(1))
            if len(t) >= 4 and not re.search(r"(?i)\b(hello|hi|dear|thank|thanks|hej|ihre|your|din|vår|our|this|denna)\b", t) and not (employer and same_employer(t, employer)):
                return t
    return ""


def _title_cut(t):
    """'Care Assistant at Ceracare' -> 'Care Assistant' (the employer after 'at' / 'hos' / 'bei' is not part of the title)."""
    t = re.sub(r"(?i)\s+(?:at|hos|bei|chez|en|på)\s+\S.*$", "", t or "")
    return re.sub(r"(?i),?\s+(?:and|och|und|et|y|og|en)\s+(?:will|we|our|vi|wir|nous|nos|nuestro)\b.*$", "", t).strip(" -–,.")


def _title_from(subject, body, employer):
    for rx in TITLE_IN_BODY:
        for m in list(rx.finditer(body[:3000])) + list(rx.finditer(subject or "")):
            t = m.group(1).strip(" -–,.")
            # not a title: 'this role', the employer's own name ('application to Vodafone'), a greeting that follows it
            if (len(t) < 5 or re.search(r"(?i)^(this|that|it|the|a|our|your|an?)\b", t)
                    or re.search(r"(?i)^(this|the|a|our|your|an?) (role|position|job|opportunity)$|^(us|you)$", t)
                    or re.search(r"(?i)\b(hello|hi|dear|thank|thanks|hej)\b", t) or (employer and same_employer(t, employer))):
                continue
            return t
    return ""


def _words(s):
    return re.findall(r"[a-z0-9åäö]+", (s or "").lower())


STOP = {"and", "the", "for", "och", "with", "of", "to", "in", "a", "an"}


def same_employer(a, b):
    """'Telia Company' and 'Telia', 'Amazon' and 'Amazon Web Services (AWS)': one name is the other plus whole words."""
    x, y = name_words(a), name_words(b)
    if not x or not y or len("".join(min(x, y, key=len))) < 3:
        return False
    short, long_ = sorted((x, y), key=len)
    if long_[:len(short)] == short:
        return True
    cx, cy = "".join(x), "".join(y)      # 'harbourkitchens' (from the address) and 'Harbour Kitchens Ltd': the same name written with or without spaces
    return len(cx) >= 6 and cx == cy


def title_overlap(a, b):
    x = {w for w in _words(a) if len(w) > 1 and w not in STOP}
    y = {w for w in _words(b) if len(w) > 1 and w not in STOP}
    return len(x & y) / max(1, len(x | y))


def match_job(employers, title, jobs):
    """The job an e-mail is about. Only jobs at an employer the e-mail itself names; with a title in the e-mail the job
    title must agree; without one, only a job you already applied for or saved there. -> (job, 'high'|'medium') or
    (None, '')."""
    cands = [j for j in jobs if not (j.get("employer") or "").startswith("Confidential client")
             and any(same_employer(e, j.get("employer", "")) for e in employers)]
    if not cands:
        return None, ""
    if title:
        # the titles must really agree: 'Head of Sales' is not 'Head of Sales Performance Management' (real case, Telia)
        best = max(cands, key=lambda j: title_overlap(title, j.get("title", "")))
        return (best, "high") if title_overlap(title, best.get("title", "")) >= 0.7 else (None, "")
    marked = [j for j in cands if j.get("_marked")]
    return (marked[0], "medium") if len(marked) == 1 else (None, "")


def match_by_text(subject, body, jobs, title=""):
    """A saved job whose employer is named in the e-mail itself (any language, found by the name alone): the employer's name as one phrase in the
    subject or the first 1500 characters. One saved job at that employer, or the one whose title also appears -> (job, 'medium'), else (None, '').
    When the e-mail names a job title (`title`), a saved job with another title is never the one: a 'Head of Sales' rejection is not about your
    'Head of Customer Success' application at the same employer."""
    text = " ".join(_words(subject + " " + (body or "")[:1500]))
    found = []
    for j in jobs:
        if title and j.get("title") and title_overlap(title, j["title"]) < 0.5:
            continue
        name = " ".join(name_words(j.get("employer") or "")) or (j.get("employer") or "").strip().lower()      # 'Harbour Kitchens Ltd' is found as 'Harbour Kitchens'
        if len(name) >= 3 and not name.startswith("confidential client") and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text) and j.get("_marked"):
            found.append(j)
    if not found:
        return None, ""
    titled = [j for j in found if j.get("title") and title_overlap(j["title"], text) >= 0.5]
    pick = titled or (found if len(found) == 1 else [])
    return (pick[0], "medium") if len(pick) == 1 else (None, "")


def _plain(msg):
    body = msg.get_body(preferencelist=("plain", "html"))
    if not body:
        return ""
    try:
        text = body.get_content()
    except Exception as e:     # an unreadable body: the e-mail is judged on its subject alone
        from jf.core import errlog
        errlog.warn("job e-mails: reading an e-mail's text", e, f"Subject: {str(msg['subject'] or '')[:120]}")
        return ""
    return strip_html(text) if body.get_content_type() == "text/html" else re.sub(r"\s+", " ", text)


def read_mailbox(c, jobs, days=DAYS, imap_factory=None, vault=None):
    """-> list of events, newest first. c is an older-style mailbox section (host, port, username, app_password). It is read
    through the jf.mail Gmail provider (imap_tools underneath), the same read-only path as every other mailbox."""
    from .mail.gmail import GmailProvider
    if vault is None:
        from jf.profile import vault          # the key is in Windows Credential Manager; an app_password in the settings file is not read (R-04)
    provider = GmailProvider(c["username"], lambda: vault.load(), c.get("folder") or "INBOX",
                             imap_factory=imap_factory, host=c.get("host"), port=int(c.get("port", 993)))
    return read_provider(provider, jobs, days, c.get("username", ""))


# The subject words that make an e-mail worth fetching. Headers are read first and only these e-mails' bodies are fetched, so nothing else is read.


def job_threads(events):
    """{Message-ID: event} of the stored job mails (a sure kind) that have their Message-ID: a reply in one of their threads is about that job."""
    return {e["msgid"]: e for e in events or () if e.get("kind") in KINDS and e.get("msgid") and not e.get("same_as")}


def _thread_ids(*headers):
    """The Message-IDs named in In-Reply-To / References header values."""
    return {x.strip() for h in headers for x in re.findall(r"<([^<>]+)>", str(h or ""))}


def read_provider(provider, jobs, days=DAYS, me="", known=(), report=None, linked=(), threads=None):
    """-> list of events, newest first, read through a jf.mail provider (Gmail, other IMAP, Microsoft). Read-only: headers first, then the
    bodies of the e-mails whose subject looks job-related. Same classification and job matching as read_mailbox.
    `report` (a dict) is filled with 'judged' (the ids of every e-mail fetched and read this time, job mail or not), so update() can drop
    what this read judged and no longer finds, and nothing it did not fetch.
    `threads` ({Message-ID: stored job event}, job_threads): a reply in one of these threads is fetched whatever its words (step M; Gmail by
    its thread id, other IMAP and .eml folders by In-Reply-To / References; Microsoft Graph: not built, its headers name no thread)."""
    since = datetime.now() - timedelta(days=days)
    threads = threads or {}
    events = []
    judged = set()
    with provider:
        if getattr(provider, "id", "") == "gmail":          # Gmail can do the word filtering itself, in its All Mail folder (as before)
            heads = provider.headers(since, folder=provider.all_mail_folder(), gm_raw=gmail_query(days))
            picked = [h["uid"] for h in heads]
            wide = linked_query(days, linked)
            if wide:        # M1: what Gmail filed under Social / Promotions, and invites with no job word, from the employers you applied to
                have = set(picked)
                picked += [h["uid"] for h in provider.headers(since, folder=provider.all_mail_folder(), gm_raw=wide) if h["uid"] not in have]
            if threads and hasattr(provider, "thread_uids"):
                have = set(picked)
                try:
                    picked += [u for u in provider.thread_uids(since, list(threads), folder=provider.all_mail_folder()) if u not in have]
                except Exception as e:          # the thread search only adds mail: its failure never costs the rest of the read
                    from jf.core import errlog
                    errlog.warn("job e-mails: the Gmail thread search", e, "The read carried on without the replies found by thread.")
        else:
            picked = [h["uid"] for h in provider.headers(since) if _job_subject().search(str(h.get("subject") or "")) or hiring_sender(str(h.get("from") or ""))
                      or (threads and _thread_ids(h.get("in_reply_to"), h.get("references")) & threads.keys())]
        # the newest MAX_MAILS: IMAP lists oldest first, Microsoft newest first
        picked = picked[:MAX_MAILS] if getattr(provider, "id", "") == "microsoft" else sorted(picked, key=lambda u: (len(str(u)), str(u)))[-MAX_MAILS:]
        for i in range(0, len(picked), 25):
            for raw in provider.fetch(picked[i:i + 25]):
                ev = event_from(raw, jobs, me, known, judged=judged, threads=threads)
                if ev:
                    events.append(ev)
                    if ev["kind"] == "applied" and ev.get("employer"):
                        known = list(known) + [ev["employer"]]
    if report is not None:
        report.update(judged=judged)
    return sorted(events, key=lambda e: e["date"], reverse=True)


def _job_like_sender(sender, subject, body):
    """A job-board / ATS / hiring sender (pack), or a no-reply / careers address that writes about an application for a role or position (a big employer's
    automatic acknowledgement): the read already said 'sure', so such a sender does not need a saved job as well."""
    p = _phrases()
    if hiring_sender(sender) or (p.get("job_senders") and p["job_senders"].search(sender)):
        return True
    return bool(p.get("noreply_sender") and p["noreply_sender"].search(sender) and p["application_role"].search(subject + " " + (body or "")[:1500]))


def _thread_id(msg):
    """A short hash of the first Message-ID of the thread (References, else In-Reply-To, else the mail's own id), so replies share it with the first mail."""
    ids = re.findall(r"<([^>]+)>", str(msg["references"] or "")) or re.findall(r"<([^>]+)>", str(msg["in-reply-to"] or "")) or [str(msg["message-id"] or "").strip().strip("<>")]
    return hashlib.sha1(ids[0].encode("utf-8", "replace")).hexdigest()[:12] if ids and ids[0] else ""


def _when(msg, subject):
    try:
        return parsedate_to_datetime(str(msg["date"])).strftime("%Y-%m-%d")
    except Exception as e:
        from jf.core import errlog
        errlog.warn("job e-mails: reading an e-mail's date", e, f"Date header: {str(msg['date'])[:80]}; subject: {subject[:120]}")
        return ""


def event_from(raw, jobs, me="", known=(), judged=None, threads=None):
    """-> the event of one e-mail, or None when it is not about an application of yours. `judged` (a set) gets the e-mail's id either way.
    `threads` ({Message-ID: stored job event}): a reply in one of those threads is about that job (its job context, employer and job),
    but only its own words say what it is: the thread never makes a reading by itself."""
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    subject = re.sub(r"\s+", " ", str(msg["subject"] or ""))[:200]
    name, addr = parseaddr(str(msg["from"] or ""))
    when = _when(msg, subject)
    mid = str(msg["message-id"] or "") or f"{when}{subject}{addr}"
    eid = hashlib.sha1(mid.encode("utf-8", "replace")).hexdigest()[:16]
    if judged is not None:
        judged.add(eid)
    if addr.lower() in ("jobalerts-noreply@linkedin.com",) or expert_network(f"{name} {addr}"):
        return None                                   # alerts are a job source; expert networks are not employers
    if me and addr.lower() == me.lower():
        return None            # mail FROM you is never an employer event (Seat 9, 26 Nov): it sets no kind and makes no entry, even when it quotes a rejection (that rejection is its own mail)
    body = _plain(msg)
    parent = next((threads[i] for i in _thread_ids(msg["in-reply-to"], msg["references"]) if i in (threads or {})), None)
    # a mail that names another employer than its thread's is about that employer, not the thread's job. The sender's display name is
    # left out (a person, 'Anna', is not an employer); the domain never keeps the thread (an agency or a public mail domain is shared)
    if parent and (mail_sequence._shared(mail_sequence.domain_of(addr))
                   or any(not same_employer(x, parent.get("employer") or "") for x in employers_in(subject, "", addr, body))):
        parent = None       # a shared sender domain (public mail, a hiring system: pack 'shared_domains') says nothing about which employer
    read = read_mail(subject, body, keep_quoted=False, sender=f"{name} {addr}")
    kind = read["kind"]
    by_thread = False
    if parent and kind not in KINDS:        # the thread is job context: the words may now say what the mail is, but only as a check
        again = read_mail(subject, body, keep_quoted=False, sender=f"{name} {addr}", job_known=True)
        if again["kind"]:
            read, kind, by_thread = again, again["kind"], again["kind"] in KINDS
    if not kind and any(read["scores"].get(k, 0) >= 3.0 for k in KINDS):       # a clear status read that was only held back for lack of a job word: a saved job named in the mail is that job context
        saved, _ = match_by_text(subject, body, jobs, title_in(subject, body))
        if saved:
            read = read_mail(subject, body, keep_quoted=False, sender=f"{name} {addr}", job_known=True)
            kind = read["kind"]
    if not kind:
        return None
    emps = employers_in(subject, name, addr, body)
    if not emps:           # no name in the sender or subject: an employer of an earlier acknowledgement named in the mail itself
        text = (subject + " " + body[:1500]).lower()
        emps = [k for k in dict.fromkeys(known or ()) if len(k) >= 3 and re.search(r"(?<!\w)" + re.escape(k.lower()) + r"(?!\w)", text)][:1]
    saved_titles = [(j.get("title") or "") for j in jobs]
    emps = [e for e in emps if not any(t and title_overlap(e, t) >= 0.7 for t in saved_titles)]     # 'Care Assistant' in '... - Care Assistant' is the job, not the employer
    title = title_in(subject, body, emps[0] if emps else "")
    emps = [e for e in emps if not (title and title_overlap(e, title) >= 0.7)]
    job, conf = match_job(emps, title, jobs)
    if not job:
        job, conf = match_by_text(subject, body, jobs, title)
    from_thread = False
    if parent and not job:          # the thread's job mail already says which application this is
        from_thread = True
        if parent.get("job_key"):
            job, conf = {"key": parent["job_key"], "title": parent.get("job_title") or parent.get("title") or "", "employer": parent.get("employer") or ""}, "high"
        emps = emps or ([parent["employer"]] if parent.get("employer") else [])
        title = title or parent.get("title") or ""
    if kind == "unsure" and job and not from_thread:            # the mail names a job you saved: that is the job context the words did not give
        again = read_mail(subject, body, keep_quoted=False, sender=f"{name} {addr}", job_known=True)
        if again["kind"] in KINDS:
            kind, read = again["kind"], again
    if by_thread:
        kind, likely = "unsure", read["likely"]       # sure only by its thread (own words of an alias, quoted text): for you to check, linked to the job
    elif kind in KINDS and (not job or from_thread) and not _job_like_sender(f"{name} {addr}", subject, body):
        kind, likely = "unsure", kind        # a status change is confident only for a saved job or a job-board / hiring sender; anything else is for you to check
    else:
        likely = read["likely"]
    # List or bulk mail by its headers (a Google Alert digest) whose final reading is only 'unsure' is marked 'bulk'; update() sets it aside
    # once the sequence has linked the whole read (mail_sequence.link: thread, employer, title, sender domain), only if nothing linked it.
    # Never here: one mail cannot see those links (Opus reviews 7 and 8). A sure reading is never marked (hiring systems and mailing
    # platforms add List-Id / Precedence: bulk to real acknowledgements, Opus review 6), nor one this mail already links to a job: a stored
    # job thread, a saved job named, a hiring-system sender, or an employer you applied to named anywhere in the mail (an agency mail names
    # it only in its text). A digest naming an employer you applied to is kept too (errs on keeping).
    bulk = kind == "unsure" and not parent and not job and is_bulk(msg) and not hiring_sender(f"{name} {addr}")
    # 'bulk' carries what update() needs to judge it on the whole read: the employers resolved here and the mail's own words, to look for an
    # employer you applied to among every acknowledgement of the read, not only those fetched before this mail (Opus review 11). Never saved.
    return {"id": eid, "date": when, "kind": kind, **({"bulk": {"emps": emps, "text": (subject + " " + body[:1500]).lower()}} if bulk else {}),
            **({"likely": likely} if kind == "unsure" else {}),
            "from": (name or addr.split("@")[-1])[:80], "subject": subject[:160],
            "employer": (job or {}).get("employer") or (emps[0] if emps else ""), "title": title[:120],
            "job_key": (job or {}).get("key", ""), "job_title": (job or {}).get("title", ""), "confidence": conf,
            # the e-mail's own Message-ID, so the dashboard can open it in Gmail (rfc822msgid: search; the owner, 16 Nov 2026)
            "msgid": str(msg["message-id"] or "").strip().strip("<>")[:300],
            "thread": _thread_id(msg), "domain": mail_sequence.domain_of(addr)}


def link_follow_ups(events):
    """A rejection or invitation that names no job ('Your Application with Kraken Tech') belongs to the job of your
    application to that employer - but only if you applied there exactly once (two ServiceNow applications and two
    ServiceNow rejections cannot be paired up)."""
    for e in events:
        if e.get("job_key") or not e.get("employer") or e["kind"] in ("applied", "unsure"):
            continue
        apps = [x for x in events if x["kind"] == "applied" and x["date"] <= e["date"] and same_employer(x.get("employer", ""), e["employer"])]
        titles = {(x.get("job_key") or x.get("title") or x["id"]) for x in apps}
        if len(titles) == 1 and apps[0].get("job_key"):
            x = apps[0]
            e.update(job_key=x["job_key"], job_title=x["job_title"], employer=x["employer"], confidence="medium")
        elif len(titles) == 1 and apps[0].get("title") and not e.get("title"):
            e["title"] = apps[0]["title"]          # at least the title, for 'Add to my applications'
    # one application, two e-mails ('Applied to Amazon' and 'Keep track of your application'): the one
    # without a title, within three days of one from the same employer, is marked as the same application
    for e in events:
        e.pop("same_as", None)
        if e["kind"] != "applied" or e.get("title") or e.get("job_key"):
            continue
        twin = next((x for x in events if x is not e and x["kind"] == "applied" and (x.get("title") or x.get("job_key"))
                     and same_employer(x.get("employer", ""), e.get("employer", "")) and _days_apart(x["date"], e["date"]) <= 3), None)
        if twin:
            e["same_as"] = twin["id"]
    mail_sequence.link(events, same_employer, title_overlap)        # follow-ups after an acknowledgement (thread, employer, title); a repeat acknowledgement is one entry
    return events


def _days_apart(a, b):
    try:
        return abs((datetime.fromisoformat(a) - datetime.fromisoformat(b)).days)
    except ValueError:
        return 99


def record_read(ok, error=""):
    """AZ silent A1/A3: the result of the last mail reading, kept beside the events (state/mail_events.json "last_read"), so the Job e-mails
    panel and Settings > Connections can say when it failed and why, in the provider's own plain sentence. The events are never touched."""
    store = load_state("mail_events", {"events": []})
    before = store.get("last_read") if isinstance(store.get("last_read"), dict) else {}
    now = datetime.now().isoformat(timespec="seconds")
    was_failing = before.get("ok") is False
    # S52 E9: failures in a row and since when, so a reading that keeps failing reaches the bell (3 in a row or 24 hours), one failure does not
    store["last_read"] = {"ok": bool(ok), "at": now, "error": "" if ok else str(error or "")[:300],
                          "fails": 0 if ok else (int(before.get("fails") or 1) + 1 if was_failing else 1),
                          "failing_since": None if ok else ((before.get("failing_since") or before.get("at")) if was_failing else now)}
    save_state("mail_events", store)


def update(cfg_mailbox, jobs, marks, out=print, days=DAYS, provider=None, imap_factory=None):
    """Read the mailbox and merge the events into state/mail_events.json. Returns (events, status line).
    `provider` (a jf.mail provider) is the way in since 18 Nov 2026; `cfg_mailbox` (the older section with a key) still works without one."""
    marked = {k for k, m in marks.items() if isinstance(m, dict) and (m.get("applied") or m.get("saved"))}
    pool = [dict(j, _marked=j.get("key") in marked) for j in jobs]
    for k, m in marks.items():               # jobs you applied for or saved that the last search no longer returned
        snap = isinstance(m, dict) and (m.get("job") or m.get("info"))
        if snap and k not in {j.get("key") for j in jobs}:
            pool.append(dict(snap, key=k, _marked=True))
    store = load_state("mail_events", {"events": []})
    report = {}
    try:
        fresh = read_provider(provider, pool, days, getattr(provider, "username", ""), [e["employer"] for e in store["events"] if e.get("kind") == "applied" and e.get("employer")], report=report, linked=linked_senders(marks, store["events"]), threads=job_threads(store["events"])) if provider is not None else read_mailbox(cfg_mailbox, pool, days, imap_factory)
    except Exception as e:
        why = getattr(e, "message", "") or short_err(e)          # a provider's own plain sentence when it has one ("Press Connect to sign in again.")
        record_read(False, why)
        from jf.core import errlog
        errlog.warn("job e-mails: reading the mailbox", e, "The e-mails read before are kept; the Job e-mails panel says the read failed.")
        return store["events"], f"job e-mails not read ({why})"
    # An e-mail this read fetched and judged again that is not a job mail now is dropped: a reading that was wrong once must not stay on
    # Follow up after the reader is fixed. One this read did not fetch stays, whatever the reason (another search found it last time, the
    # cap, a subject filter): nothing is dropped unread (Opus review 3). One you acted on stays (its application or 'Not a job' refers to it).
    acted = {k[5:] for k in marks if k.startswith("mail:")} | {i for m in marks.values() if isinstance(m, dict) for i in (m.get("_mail_confirmations") or {})}
    now = {e["id"] for e in fresh}
    # Only an 'unsure' reading is judged away: a sure one (applied, rejected, interview) is never withdrawn by a later rule change, because
    # today's 'not a job' patterns still match the footers of real acknowledgements (measured on the owner's mailbox, 30 Nov 2026: 6 real mails).
    # A reading the sequence raised from 'unsure' ('raised': it followed an acknowledgement) is the reader's 'unsure' still (second Opus review).
    gone = lambda e: (e.get("kind") == "unsure" or e.get("raised")) and e["id"] not in now and e["id"] not in acted and e["id"] in report.get("judged", ())
    store["events"] = [e for e in store["events"] if not gone(e)]
    by = {e["id"]: e for e in store["events"]}
    for e in fresh:
        by[e["id"]] = e
    # List or bulk mail (event_from marked it 'bulk': an 'unsure' reading with List-Id / Precedence: bulk that the mail itself links to no
    # job) is set aside when the sequence, linking the whole read, links it to nothing (a thread, an employer, a title or the sender domain
    # of an acknowledgement: 'after_ack' or 'raised') and you did not act on it. Judged on the whole read, so the order a mailbox lists its
    # mails in does not matter (Opus review 8). That judgement is a trial pass on a copy; the one real pass then links the read without the
    # set-aside mails, so none of them is the first row of a fold (Opus review 9) and no kept row is linked twice (link is not idempotent:
    # a second pass unfolds a repeat acknowledgement whose title the first pass wrote, Opus review 10).
    marked = {i: b for i, e in by.items() if (b := e.pop("bulk", None))}
    applied_to = {e["employer"] for e in by.values() if e.get("kind") == "applied" and len(e.get("employer") or "") >= 3}
    bulk = {i for i, b in marked.items() if not (           # an employer you applied to, resolved or named in the mail itself, keeps it
        any(same_employer(x, k) for x in b["emps"] for k in applied_to)
        or any(re.search(r"(?<!\w)" + re.escape(k.lower()) + r"(?!\w)", b["text"]) for k in applied_to))}
    aside = set()
    if bulk:
        trial = {i: json.loads(json.dumps(e)) for i, e in by.items()}
        link_follow_ups(list(trial.values()))
        aside = {i for i in bulk if trial[i].get("kind") == "unsure" and not (trial[i].get("after_ack") or trial[i].get("raised")
                                                                               or trial[i].get("job_key") or i in acted)}
    link_follow_ups([e for i, e in by.items() if i not in aside])
    cutoff = (datetime.now() - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    events = sorted((e for i, e in by.items() if (e.get("date") or "") >= cutoff and i not in aside), key=lambda e: e["date"], reverse=True)
    now_s = datetime.now().isoformat(timespec="seconds")
    save_state("mail_events", {"events": events, "read": now_s, "last_read": {"ok": True, "at": now_s, "error": ""}})
    fresh = [e for e in fresh if e["id"] not in aside]
    n = {k: sum(1 for e in fresh if e["kind"] == k) for k in KINDS}
    return events, (f"{len(fresh)} job e-mails in the last {days} days: {n['applied']} application confirmations, "
                    f"{n['rejected']} rejections, {n['interview']} interview invitations; "
                    f"{sum(1 for e in fresh if e['job_key'])} linked to a job")
