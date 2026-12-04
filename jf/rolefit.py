"""Role fit R (scoring step S5): is the title the kind of job this person asked for? One reader (jf/titles.py) and one answer, used by the title screen and the score.
R = head x 0.65 per unaccounted modifier.
  head       1.0   the title's head noun is the person's (or a synonym from packs/role_words.json) and the person's own field words are in the title
             0.85  same head noun, the person's field words are not in the title (the bare noun for a noun with a field word)
             0.6   same head noun alone, followed or preceded by a field none of the person's roles or CV titles name
             0.6   another head noun but the person's own field words are all in the title, and the CV can vouch for them (Finance Business Partner for a Finance
                   Manager, Project Manager for a Project Coordinator); never for a profile too thin to have an opinion
             0.6   (sideways and change only) a job next door to the one asked for, from the small pack packs/related_roles.json (M17-12)
             0.25  another head noun: the one who recruits X is not an X, the advocate for X is not an X
  modifier   every content word in the title that is not the person's (a typed role, a CV title line, the headline, a repeated word, a confirmed bank title) and is
             not a word every advert has (packs/role_words.json generic_words) multiplies R by 0.65 ("People Operations Manager" for an "Operations Manager" with no people work in the CV).
             A profile too thin to have an opinion (no CV, a few entries) is not asked to account for words: no evidence is not bad evidence (P6).
"Head of X" is the default head noun (packs/role_words.json title_words.default_head) of X. A person starting out or changing direction (lenient) who gave nothing at all (no CV, no entries) has no history
to account against: the title's modifiers cost nothing for them. Anyone with some text, or anyone staying in a field, is asked to account for the field words
of a title. Pure; no profession is named here."""
from typing import NamedTuple

import re
import unicodedata

from . import cvprofile, levels, titles

_JOINS = re.compile(r"&|\b(?:and|und|och|et)\b", re.I)      # CV6: two fields joined in one title are one job over both

FIT = {"same": 1.0, "field_missing": 0.85, "adjacent": 0.6, "other_head": 0.25, "modifier": 0.65, "screen_at": 0.35}


class Fit(NamedTuple):
    R: float
    same_head: bool
    own_role: bool            # R == 1: the title is one of the person's own roles
    unaccounted: tuple        # the modifier words that cost
    reason: str               # one plain line made by the rule that fired
    word_read: bool = False   # CV7: R comes from reading the title's words against the roles (not the executive reading of a leader title)


def _eff(t, nouns):
    """(head, fields) with 'Head of X' read as the default head noun of X."""
    if t.head and t.head not in nouns and titles.default_head() and any(w in titles.top_words() for w in t.level):
        return titles.default_head(), tuple(t.fields) + (t.head,)
    return t.head, tuple(t.fields)


def names_no_field(word):
    """CV5 (cause table H2): a title word that names no kind of work, so it never costs role fit: a level word of the ladder ('lead' in 'Senior
    Director, Commercial Lead'), an executive short form ('COO' in 'Practice Director / COO'), a country ('Ireland' in 'UK & Ireland Country
    Manager'). The country check is jf/profile/countries.code_any: the pack's countries and the EU/EEA list, never a namesake word."""
    from jf.profile import countries
    k = cvprofile.norm(word)
    return bool(k) and (k in titles.ladder() or k in titles.executive_short_forms() or bool(countries.code_any(k)))


class RoleFit:
    def __init__(self, roles, profile, groups=(), generic=(), places=(), lenient=False):
        nouns = titles.role_nouns()
        self.nouns, self.profile, self.places, self.lenient = nouns, profile, tuple(places or ()), bool(lenient)
        self.generic = frozenset(cvprofile.norm(w) for w in generic)
        self.group = {}
        self.also = {}
        self.whole = {}                                      # every word of a group, in any language, to the group: a role asked for in Swedish is the same job as the English word
        for g in groups or ():
            ws = [str(w).lower() for w in g.get("words", [])]
            al = tuple(str(a).lower() for a in g.get("also", []))
            for w in ws:
                self.group[w] = frozenset(ws)
                self.also[w] = al
            for w in ws + list(al):
                self.whole.setdefault(w, frozenset(ws + list(al)))
        self.roles = []                                      # (head, fields) of every role the person asked for
        self.named_titles = set()                            # the exact named job and level, regardless of location or scope tags
        for r in roles or ():
            t = titles.read_title(str(r or ""), self.places)
            h, f = self._eff(t)
            if h:
                self.roles.append((h, frozenset(cvprofile.norm(w) for w in f)))
                self.named_titles.add(t._replace(scope=(), dropped=()))
        self.mgroups = [frozenset(cvprofile.norm(w) for w in g) for g in titles.modifier_groups()]
        self.fgroups = [frozenset(cvprofile.norm(w) for w in g) for g in titles.function_fields()]      # MATCH-FIELD: one business function per group, every pack language
        self.fids = {k: frozenset(cvprofile.norm(w) for w in g) for k, g in titles.function_field_ids().items()}
        self.fneigh = {k: frozenset(cvprofile.norm(w) for w in g) for k, g in titles.function_neighbours().items()}
        self.ffields = {cvprofile.norm(k): v for k, v in titles.field_functions().items()}
        self.own_words = frozenset(cvprofile.norm(w) for _, f in self.roles for w in f) | frozenset(cvprofile.norm(h) for h, _ in self.roles)
        self.leaders = []                                    # (fields, general) of every leadership role asked for (head of, director, VP, chief: rung 4 or 5, or an executive title)
        for r in roles or ():
            ex = titles.executive(str(r or ""))
            t = titles.read_title(str(r or ""), self.places)
            rank = levels.advert_level(t, "").rank
            if ex is not None or (rank is not None and rank >= 4):
                _, f = self._eff(t)
                self.leaders.append((frozenset(cvprofile.norm(w) for w in f), bool(ex and ex.general)))

    listed_counts = True                              # off for change/starting: their CV is the old field, not evidence of the wanted one (as R1)
    specific = staticmethod(lambda word: 1.0)        # the batch's weight of a word; the matcher replaces it (a word every advert has weighs 0)

    def _listed_and_specific(self, k):
        """R2: a title word the CV lists at any weight counts as accounted when it is specific in this batch; a word every advert has never does."""
        return self.listed_counts and self.profile.in_cv(k) and self.specific(k) > 0

    def _same_field(self, k):
        """The word shares a field group with a word the person owns (backend with software): P2's synonyms, applied to a modifier."""
        for g in self.mgroups:
            if k in g and any(self.profile.accounts_for(x) or cvprofile.norm(x) in self.own_words for x in g if x != k):
                return True
        return False

    def _eff(self, t):
        """_eff plus the compound: a head that is no job noun but ends in a group's word (Hardwareentwickler, Elektronikentwickler) is that noun with the front part as its field word."""
        head, fields = _eff(t, self.nouns)
        if head and head not in self.nouns and head not in self.whole:
            for k in sorted((k for k in self.whole if len(k) >= 6), key=len, reverse=True):
                if head.endswith(k) and len(head) - len(k) >= 3:
                    return k, tuple(fields) + (head[: -len(k)],)
        return head, fields

    def _only_places_it(self, word, proper):
        """M17-01: True when the word only places or times the job and names no other one: a number, a pay or shift word (packs/role_words.json free_words), a place compound
        (-mottagning, -avdelning, -vägen: place_suffixes), a name written with a capital in a title written in sentence case (Sahlgrenska, Attendo), or a letter or two that is no field word."""
        k = cvprofile.norm(word)
        if not k or any(c.isdigit() for c in k) or k in titles.free_words() or k in proper:
            return True
        if any(len(k) > len(x) and k.endswith(x) for x in titles.place_suffixes()):
            return True
        if any(cvprofile.norm(v) in self.own_words for v in titles.singular_forms(k)):                       # a plural of one of the person's own words
            return True
        known = set().union(*self.mgroups) if self.mgroups else set()
        return len(k) < 3 and k not in known and k not in titles.field_words()

    _PART = re.compile(r"\s[-–—|]\s|[|/(),;:]")

    @staticmethod
    def _proper(title, head=""):
        """The capitalised words of a title written in sentence case (some other word of four letters or more is lower case): names of an employer, a ward or a street.
        MATCH-TRUST (ONBOARD-AUDIT 8.1, 1 Dec 2026): the part of the title that holds the job word is judged by its own case. "Night Retail Assistant - Dependiente/a
        turno de noche" is a Title Case title with a sentence-case tail in another language: its "Retail" is the job's field, not a name, so it is charged."""
        text = unicodedata.normalize("NFC", str(title or ""))
        toks = re.findall(r"[^\W\d_]+", text)
        if not any(len(w) >= 4 and w.islower() for w in toks):
            return frozenset()
        out = {cvprofile.norm(w) for w in toks[1:] if w[:1].isupper()}
        h = cvprofile.norm(head) if head else ""
        for part in RoleFit._PART.split(text) if h else ():
            words = re.findall(r"[^\W\d_]+", part)
            if any(cvprofile.norm(w) == h or h in {cvprofile.norm(s) for s in titles.singular_forms(cvprofile.norm(w))} for w in words):
                if not any(len(w) >= 4 and w.islower() for w in words):      # the job's own part is in Title Case: none of its words is a name by case
                    out -= {cvprofile.norm(w) for w in words}
                break
        return frozenset(out)

    def _another_function(self, words, title_words=(), slot_words=None):
        """MATCH-FIELD: True when the costly words name a business function (packs/role_words.json title_words.function_fields: sales, finance, hr, ...
        in the pack's languages) that none of the person's typed roles names, and no word of the whole title names one of the person's own functions
        ('Director, APJ Sales Operations' for an operations director stays theirs). A word the pack does not list ('chef', 'people') is no evidence of
        another job: a missing fact never rejects. MATCH-TRUST5 (Opus review M2, M3): a word beside one of the person's own functions
        (title_words.function_neighbours: account, client, business development for sales; procurement for supply chain; HR for training) is no other
        occupation either, and a role field in no function group (supply chain) has its functions from title_words.field_functions."""
        uf_all = set().union(*[uf for _, uf in self.roles]) if self.roles else set()
        mine_ids = {k for k, g in self.fids.items() if g & uf_all} | {f for w in uf_all for f in self.ffields.get(w, ())}
        own = set().union(*[self.fids.get(k, frozenset()) for k in mine_ids]) if mine_ids else set()
        near = set().union(*[self.fneigh.get(k, frozenset()) for k in mine_ids]) if mine_ids else set()
        ks = [cvprofile.norm(w) for w in words]
        if any(cvprofile.norm(k) in own for k in tuple(ks) + tuple(title_words)):
            return False
        if any(cvprofile.norm(k) in near for k in (tuple(slot_words) if slot_words is not None else tuple(ks) + tuple(title_words))):
            return False                  # a neighbour counts in the job's own part only: 'Finance Director, Partnership' is a finance job
        return any(k in g for k in ks for g in self.fgroups)

    def _any_vouched(self, words):
        """Only a named field can vouch when the role they asked for has the same head but no field."""
        fields = {k for word in words if (k := cvprofile.norm(word)) and not self._names_no_domain(k)}
        return self._names_own_field(fields)

    def _domains(self):
        """MATCH-TRUST5: the person's DOMAIN words: the field words of every typed role and, for a person staying in their field, of the CV's own
        title lines (the jobs they have held). Never a head noun, never the headline or a word the CV body repeats: those are evidence of field fit,
        not job names. A person changing direction or starting out is asked only by their typed roles (their CV is the old field)."""
        d = set().union(*[uf for _, uf in self.roles]) if self.roles else set()
        if self.listed_counts:
            d |= set(getattr(self.profile, "title_fields", ()) or ())
        return d

    def _own_functions(self, uf):
        """The business-function groups (packs/role_words.json title_words.function_fields) that hold a field word of this role: the same domain in every pack language."""
        return [g for g in self.fgroups if uf & g]

    def _names_own_field(self, words, uf=()):
        """MATCH-TRUST5 (bare titles): True when a word beside a job word that names no work names a domain of the person: a field word of the role compared
        (`uf`, also by its function group in another language: 'Utbildning' for a Training Manager), or a domain word of the person (_domains) that is not
        a word naming no domain (titles.no_field_words: team, business, general... per language). A head noun of another role, a CV body word and a
        field group reached through a CV word no longer vouch (Consultant Manager, Director - Business Development, Team Manager - Finance)."""
        uf = frozenset(uf or ())
        mine = self._own_functions(uf)
        dom = self._domains()
        nf = titles.no_field_words()
        for k in words:
            forms = {k} | {cvprofile.norm(v) for v in titles.singular_forms(k)}
            if forms & uf or any(forms & g for g in mine):
                return True
            if forms & dom and not forms & nf:
                return True
            if not forms & nf and any(self._same_stem(f, d) for f in forms for d in dom - nf):
                return True                   # 'Partner Management' for a Strategic Partnerships director: one word family
            if self._cv_works_in(forms):
                return True
        return False

    @staticmethod
    def _same_stem(a, b):
        """One word family: the shorter word (six letters or more) begins the longer (partner, partnership; commerce, commercial), in any language."""
        a, b = sorted((a, b), key=len)
        return len(a) >= 6 and b.startswith(a)

    def _cv_works_in(self, forms):
        """MATCH-TRUST5: the CV shows work in the word's domain: the word belongs to a field group (packs/role_words.json modifier_groups: warehouse,
        inventory, logistics...) and the CV holds two or more different words of that group ('Manager, Warehouse' for an operations manager whose CV
        runs warehouses and inventory, R11-1). One repeated word is not a domain ('account' is no finance); a person changing direction or starting
        out is not read by their old CV."""
        if not self.listed_counts:
            return False
        for g in self.mgroups:
            if forms & g and sum(1 for w in g if self.profile.in_cv(w)) >= 2:
                return True
        return False

    def _names_no_domain(self, k):
        """A title word that names no domain beside a generic job word: a word every advert has, a free word, a no-domain word, another job word, a level, a place."""
        return (k in self.generic or k in titles.free_words() or names_no_field(k) or k in titles.no_field_words() or k in titles.generic_nouns()
                or k in titles.level_words() or k in self.places or k in titles.place_tags())

    neighbour_groups = ()                              # M17-12: set by the matcher for "sideways" and "change" only: frozensets of normalised related words (packs/related_roles.json)

    def _neighbour(self, user_head, user_fields, head, title_fields):
        """True when one of the person's roles and the title each hold a word of the same neighbour group (the person's role words, the title's head and field words)."""
        if not self.neighbour_groups:
            return False
        mine = {cvprofile.norm(user_head)} | set(user_fields)
        theirs = {cvprofile.norm(head)} | set(title_fields)
        return any(g & mine and g & theirs for g in self.neighbour_groups)

    def _group_of(self, word):
        """The group a head noun belongs to (any language), also by its ending: a German or Swedish compound (Softwareentwickler) ends in the group's word."""
        if word in self.whole:
            return self.whole[word]
        for k, g in self.whole.items():
            if len(k) >= 6 and word.endswith(k):
                return g
        return None

    def _head_kind(self, head, user_head, tokens=()):
        """'same' (the person's head noun, its group in any language, or an English synonym), 'alias' (a word of another language, or a compound, from the pack's 'also'), or ''."""
        if head == user_head:
            return "same"
        gu = self._group_of(user_head)
        if gu is not None and (head in gu or self._group_of(head) is gu):
            return "same"
        if head in self.group.get(user_head, ()):
            return "same"
        also = self.also.get(user_head, ())                                          # another language, or a compound: Softwareentwickler, Elektriker in Vollzeit
        return "alias" if any(a and a in w for a in also for w in (head,) + tuple(tokens)) else ""

    def _same_head(self, head, user_head, tokens=()):
        return bool(self._head_kind(head, user_head, tokens))

    def fit(self, title):
        """The role fit of a title: the reading of its head noun, or (verdict work (a), 30 Nov 2026) for a person who asked for leadership roles, the
        executive reading (jf/titles.executive) when it fits better: a general-management title (CEO, VD, COO, general manager) is the top of every
        leadership role (0.85, as a head without the role's field word; less 0.65 per word in front of it the person's words do not name: 'Hotel General
        Manager'); a chief or VP of the person's own field and nothing else is their role (1.0), of a field the
        person's CV or roles name 0.85 less 0.65 per unaccounted field word; of a field nobody names, no executive reading. A person who asked for no
        leadership role is not shown executive titles at all."""
        base = self._read_fit(title)
        ex = titles.executive(title)
        if ex is None:
            return base
        if ex.serves and not self.leaders:               # an assistant to the CEO is an assistant's job: the head-noun reading decides
            return base
        if not self.leaders:                             # a CEO, a VP or a general manager is no job for someone who asked for no leadership role
            return Fit(FIT["other_head"], False, False, (), "the job is a %s, not one of the roles you asked for" % str(title or "").strip())
        vouched = lambda k: k in self.own_words or self.profile.accounts_for(k) or self._listed_and_specific(k)      # the word itself: a field group's synonym is not enough at the top ('accounts' is no finance)
        ef = tuple(dict.fromkeys(cvprofile.norm(w) for w in ex.fields if cvprofile.norm(w) and cvprofile.norm(w) not in self.generic))
        if ex.serves:                                    # the assistant, the chief of staff or the board of an executive: not a leader's job, whatever the head-noun reading made of it ('Assistant to the VP of Sales' reads 1.0)
            return Fit(min(base.R, FIT["other_head"]), False, False, (), "the job is a %s, not one of the roles you asked for" % str(title or "").strip())
        asked = set().union(*[uf for uf, _ in self.leaders]) if self.leaders else set()
        other_field = not ex.general and any(k not in asked and vouched(k) and not names_no_field(k) for k in ef)     # a real field word (the CV knows it), not 'UKI'
        if other_field:                                  # CV6: only a chief of a field no role asked for ('Chief Information Security Officer' for a CIO search), or a title that names no asked field at all; 'VP Channel Sales', 'VP Technology & Security' hold an asked field, 'Chief Information & Digital Officer' is one job over both
            ep = titles._executive_pack()
            words = set(titles._words(title))
            chief_form = bool(ep["chief"] and ep["officer"] and {ep["chief"], ep["officer"]} <= words and not _JOINS.search(str(title or "")))
            other_field = chief_form or not any(k in asked for k in ef)

        if base.R >= 0.999 and not other_field:        # CV5: 'Chief Information Security Officer' read 1.0 for a CIO search by the head noun (officer, information) with
            return base                                  # 'security' waved through by the CV: a chief of a field no role asked for is the executive reading's to judge
        if ex.fields and not ef:                         # 'Vice President - Operations': a field every advert has says nothing; the head-noun reading decides
            return base
        if ef and not ex.general and not any(vouched(k) for k in ef):
            return Fit(min(base.R, FIT["other_head"]), False, False, (), "the job is a %s, not one of the roles you asked for" % str(title or "").strip())     # the chief of a field nobody named (a CCO for an IT director): not 'an officer like the CIO asked for'
        best, costly = 0.0, ()
        for uf, general in self.leaders:
            if ex.general or not ef:
                c = tuple(k for k in dict.fromkeys(cvprofile.norm(w) for w in ex.front) if k and k not in self.generic and not vouched(k) and not names_no_field(k))    # 'Hotel General Manager': the hotel is charged
                r = (FIT["same"] if general else FIT["field_missing"]) * FIT["modifier"] ** len(c)
            elif uf and {cvprofile.norm(w) for w in ex.fields} <= uf:          # every word of the field, a word every advert has too (the head-noun reading may still give 1.0: 'Chief Information Security Officer' for a CIO)
                r, c = FIT["same"], ()
            elif any(vouched(k) for k in ef):
                c = tuple(k for k in ef if not vouched(k) and not names_no_field(k))
                r = FIT["field_missing"] * FIT["modifier"] ** len(c)
            else:
                continue
            if r > best:
                best, costly = r, c
        if best <= base.R and not (other_field and base.R >= 0.999 and best > 0):
            return base
        why = "the title names a role you asked for" if best >= 0.999 else (
            "the title has %s, which is not in your CV or roles" % ", ".join(costly) if costly else
            "a top job over the roles you asked for" if ex.general or not ef else "a top job in a field none of the roles you asked for names")      # CV5: a CISO is no 'top job' for a CIO
        return Fit(round(best, 4), True, best >= 0.999, costly, why)

    def _read_fit(self, title):
        t = titles.read_title(title, self.places)
        head, fields = self._eff(t)
        if t.head not in self.nouns and t.level:             # "Teamledare backend": a lead of a field the person names; the job is the person's own noun
            for uh, uf in self.roles:
                if cvprofile.norm(t.head) in uf:
                    head, fields = uh, tuple(t.fields) + (t.head,)
                    break
        if head and not any(self._head_kind(head, uh) for uh, _ in self.roles):          # M17-02: a plural or definite form (Undersköterskor, Care Assistants) is the person's job
            for v in titles.singular_forms(head):
                if any(self._head_kind(v, uh) for uh, _ in self.roles):
                    head = v
                    break
        first = (re.findall(r"[^\W\d_]+", unicodedata.normalize("NFC", str(title or "")).lower()) or [""])[0]
        if head and head not in self.nouns and self._group_of(head) is None:       # G1: the title starts with the person's own job word and ends in a word that is no job: the job is the first word
            for uh, uf in self.roles:
                if first and cvprofile.norm(first) == cvprofile.norm(uh):
                    head, fields = uh, tuple(w for w in tuple(t.fields) + (t.head,) if cvprofile.norm(w) != cvprofile.norm(uh))
                    break
            else:
                fh, ff = self._eff(titles.read_title(first, self.places))                      # M17-01: the first word is the job as a compound (Industriemechaniker for the role Mechaniker with the field Industrie)
                if fh and first and fh != first and not any(self._head_kind(head, uh, tuple(t.fields) + tuple(t.scope)) for uh, _ in self.roles) and any(self._head_kind(fh, uh) for uh, _ in self.roles):
                    head, fields = fh, tuple(ff) + tuple(w for w in tuple(t.fields) + (t.head,) if cvprofile.norm(w) != cvprofile.norm(first))
        toks = tuple(t.fields) + tuple(t.scope)
        if not head or not self.roles:
            return Fit(FIT["other_head"], False, False, (), "")                 # nothing asked for yet, or no job noun: nothing is accepted
        tf = [cvprofile.norm(w) for w in fields]
        proper = self._proper(title, head)
        # A shift, ward, employer or hiring phrase can accompany the same role without naming a new kind of work.
        qualifiers = [k for k in tf if not self._only_places_it(k, proper)
                      and (k not in self.generic or k in titles.no_field_words() or any(k in g for g in self.fgroups))]
        near = set(tf) | {cvprofile.norm(head)} | {cvprofile.norm(w) for d in t.dropped for w in cvprofile._tokens(d, 2)}     # all the words the title gives, tail included
        cands = []                                                   # (R, how the head matched) for every role of the person
        generic_miss = 0
        for uh, uf in self.roles:
            kind = self._head_kind(head, uh, toks)
            if not kind:
                if self._neighbour(uh, uf, head, tf):
                    cands.append((FIT["adjacent"], "neighbour"))                         # M17-12: sideways or change: the job next door to one asked for, shown lower, not turned away
                    continue
                if uf and uf <= near and not self.profile.thin:
                    cands.append((FIT["adjacent"], "adjacent"))
                continue
            if not uf and kind == "same" and qualifiers and not self._any_vouched(qualifiers):   # A shared head without evidence of a shared field is only adjacent.
                cands.append((FIT["adjacent"], kind))
                continue
            tail = {cvprofile.norm(w) for x in tuple(t.scope) + tuple(t.dropped) for w in cvprofile._tokens(x, 2)} - {""}
            if (uf and head in titles.generic_nouns() and not (uf & (set(tf) | tail)) and not self._names_own_field(set(tf) | tail, uf)
                    and all(self._names_no_domain(k) for k in tf)):
                # the words after a comma or a dash that name none of the person's work (a branch, a city, a shop) do not make it their job
                cands.append((FIT["adjacent"], "bare"))          # MATCH-TRUST: "Team Manager" for a Training Manager: a generic job word with no field says nothing of the job
                continue
            if not uf and head in titles.generic_nouns() and kind == "same":     # MATCH-TRUST5: 'Director' typed alone is not every field: a domain the person never named makes it another director's job
                words = (set(tf) | tail) - {cvprofile.norm(head)}
                named = [k for k in words if not self._names_no_domain(k) and not self._only_places_it(k, frozenset())]
                if named and not self._names_own_field(named):          # a domain the person names anywhere ('Director, GIN Sales' with a Sales Director role) keeps it theirs
                    cands.append((FIT["adjacent"], kind))
                    continue
            cands.append((FIT["same"] if uf <= set(tf) else FIT["field_missing"], kind))
            if uf and not uf <= set(tf) and head in titles.generic_nouns():
                generic_miss += 1                                    # MATCH-FIELD: a generic job word without this role's field word
        best = max((r for r, _ in cands), default=None)
        foreign = best is not None and all(k == "alias" for r, k in cands if r == best)     # only a word of another language (or a compound) made it this job
        if best is None:
            return Fit(FIT["other_head"], False, False, (), "the job is a %s, not one of the roles you asked for" % head)
        if foreign and head in titles.role_nouns() and head not in titles.generic_nouns() and not any(self._head_kind(head, uh) for uh, _ in self.roles):
            foreign = False         # R17 ruling: the waiver is for a title whose own job word is the foreign one; a title that names another job in English (designer) with a foreign word among its modifiers still pays for it
        own = set(self.own_words)
        if any(k == "neighbour" for r_, k in cands if r_ == best):                  # M17-12: the title's own words that make it a neighbour (elearning in "eLearning Developer") are not charged as strangers
            theirs = {cvprofile.norm(head)} | set(tf)
            own |= set().union(*[g for g in self.neighbour_groups if g & theirs])
        costly = []
        known = set().union(*self.mgroups) if self.mgroups else set()
        for w in [x for x in fields if cvprofile.norm(x) in known] if foreign else fields:         # a title in another language: its other words are not the CV's language, so they cannot be accounted for and are not charged; a word the pack lists as a field (electronics, mechanical) is still a field
            k = cvprofile.norm(w)
            if k in own or k in self.generic or any(k == cvprofile.norm(x) for x in t.scope) or names_no_field(k):
                continue
            if (self.lenient and not self.profile.words) or self.profile.accounts_for(k) or self._same_field(k) or self._listed_and_specific(k):
                continue
            costly.append(w)
        if not foreign and not fields and t.head in titles.generic_nouns():                                  # R11-1: "Senior Manager, Digital Risk & Cyber": the words after the comma name the field of a bare generic head
            for d in t.dropped:
                if re.search(r"\d", d):
                    continue
                for w in cvprofile._tokens(d, 3):
                    k = cvprofile.norm(w)
                    if k in own or k in self.generic or k in self.places or k in titles.place_tags() or names_no_field(k) or self.profile.accounts_for(k) or self._same_field(k) or self._listed_and_specific(k):
                        continue
                    costly.append(w)
        for w in (t.head,) + tuple(t.fields) + tuple(x for d in t.dropped for x in cvprofile._tokens(d, 3)):        # R12-2: a field word the pack lists (Elektronik) anywhere in the title is a field of its own, in any language
            k = cvprofile.norm(w)
            if known and not (self.lenient and not self.profile.words) and k in known and k not in {cvprofile.norm(c) for c in costly} and k not in own and not self.profile.accounts_for(k) and not self._same_field(k) and not self._listed_and_specific(k):
                costly.append(w)
        if best >= FIT["field_missing"]:                                                        # M17-01: the title holds the person's own job; a word that only places or times it (a ward, street, name, shift, pay, small word) costs nothing
            costly = [w for w in costly if not self._only_places_it(w, proper)]
        before = best * FIT["modifier"] ** len(costly)
        slot = [w for w in costly if not fields or cvprofile.norm(w) in {cvprofile.norm(f) for f in fields}]       # M2: with a field of its own, a word after '-', ',' or '|' is the employer's market, not the job's function
        moved = False
        if (best == FIT["field_missing"] and slot and generic_miss == sum(1 for r_, _k in cands if r_ == best)
                and self._another_function(slot, near | {cvprofile.norm(w) for x in tuple(t.scope) + tuple(t.dropped) for w in cvprofile._tokens(x, 2)},
                                           {cvprofile.norm(w) for w in tuple(fields) + (head,) + tuple(t.level)} | ({cvprofile.norm(w) for x in t.dropped for w in cvprofile._tokens(x, 2)} if not fields else set()))):
            best = FIT["adjacent"]          # MATCH-FIELD: 'Director Comercial' for an operations director: under a job word that names no work, another field is another occupation
            moved = True
        r = best * FIT["modifier"] ** len(costly)
        if moved and before >= FIT["screen_at"]:
            r = max(r, FIT["screen_at"])     # M1: the move demotes, it never hides a title the reading kept on screen
        next_door = any(k == "neighbour" for r_, k in cands if r_ == best)
        why = "the title names a role you asked for" if r >= 0.999 else (
            "the job is next to the roles you asked for" if next_door and not costly else
            "the title has %s, which is not in your CV or roles" % ", ".join(costly) if costly else
            "the title names no field, so it may be any kind of %s" % head if any(k == "bare" for r_, k in cands if r_ == best) else "a job like yours, in a field your CV does not mention")
        same = any(self._same_head(head, uh, toks) for uh, _ in self.roles) and not all(k == "bare" for r_, k in cands if r_ == best)    # a bare "Manager" is not "close to" a Training Manager
        return Fit(round(r, 4), same, r >= 0.999, tuple(costly), why, True)
