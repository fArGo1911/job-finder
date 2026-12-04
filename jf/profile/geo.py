"""The search geography (R.2 M2: split out of jf/core/__init__.py)."""
import re

from functools import lru_cache

from jf import negation
from jf.core.text import unaccent
from jf.profile import countries


# the words for a group of countries that an advert's list of places may hold beside a country ('Germany; Europe', 'Sweden; Nordics'): not a town
REGIONS = re.compile(r"(?i)\b(europe|european union|eu|eea|emea|dach|benelux|nordics?|scandinavia|baltics?|worldwide|global|international)\b")
_PLACE_OPTIONS = re.compile(r"[;|/]|\s+or\s+", re.I)
_REMOTE_PLACE = re.compile(r"\b(?:remote|home[- ]based|distans(?:arbete)?|télétravail)\b", re.I)
_OFFICE_PLACE = re.compile(r"\b(?:hybrid|on[- ]?site|in[- ]office|på plats|sur site)\b", re.I)
_REMOTE_DENIED = re.compile(r"\b(?:no remote|not remote|remote(?: work)? (?:is )?not (?:available|offered|allowed)|ej distans)\b", re.I)
_REMOTE_TITLE = re.compile(r"(?:\((?:fully )?remote\)|[-–—]\s*(?:fully )?remote)\s*$", re.I)
_REMOTE_ADVERT = re.compile(r"\b(?:this (?:role|job|position) (?:is|will be) (?:a )?(?:fully remote|100\s*% remote|remote[- ]only)|"
                            r"(?:fully remote|100\s*% remote|remote[- ]only) (?:role|job|position))\b", re.I)
REMOTE_OUTSIDE = "remote work is outside your search preferences"


def remote_area(area):
    return str(area.get("name") or "").startswith("Remote ")


def remote_enabled(cfg):
    """Use the saved choice, or the enabled country-wide areas of a profile from before the setting existed."""
    choice = cfg.get("remote_in_country")
    return choice if isinstance(choice, bool) else any(remote_area(a) and a.get("in_scope", True)
                                                        for a in cfg.get("areas") or [] if isinstance(a, dict))


def remote_only(v):
    """Read an explicit remote work arrangement, leaving jobs with a hybrid or office option eligible."""
    location = str(v.get("location") or "")
    if _OFFICE_PLACE.search(location) or _REMOTE_DENIED.search(location):
        return False
    if v.get("remote") is True or _REMOTE_PLACE.search(location) or _REMOTE_TITLE.search(str(v.get("title") or "")):
        return True
    description = str(v.get("description") or "")
    return any(not negation.negated(description, match.start(), match.end()) for match in _REMOTE_ADVERT.finditer(description))


@lru_cache(maxsize=1)
def _any_country():
    """Whole-word regex for any country name Job Finder knows (the packs' scope words, the world list, the EU, EEA and Switzerland list):
    what a list of countries ('Germany; Austria') is made of."""
    names = set(countries.scope_countries()) | {n for ns in countries.eea_names().values() for n in ns}
    names = sorted((n for n in names if n), key=len, reverse=True)
    return re.compile(r"(?i)\b(" + "|".join(re.escape(n) for n in names) + r")\b") if names else re.compile(r"(?!x)x")


class Geo:
    """The search geography from config.json. 'locations' says what is searched (and which market needs
    international scope); 'areas' says how a location is labelled: London, Greater London, London commuter
    belt, Remote UK, Other UK, Stockholm. The location text supplied by the source is never altered."""
    def __init__(self, cfg):
        self.places = cfg.get("locations") or {}      # an empty profile has no places yet (stage C0)
        areas = cfg.get("areas") or [{"name": n, "market": n, "in_scope": True, "match": p["match"]}
                                     for n, p in self.places.items()]
        self.remote_in_country = remote_enabled(cfg)
        self._legacy_remote = not isinstance(cfg.get("remote_in_country"), bool)
        # each place name also matches without its accents ('Täby' -> 'Taby', 'Lidingö' -> 'Lidingo'): job boards
        # often drop them (audit of 16 Nov 2026)
        # and in the other language the advert may use (Munich / München, Gothenburg / Göteborg: packs/countries/_exonyms.json)
        both = lambda words: list(dict.fromkeys(list(countries.exonym_variants(words)) + [unaccent(w) for w in countries.exonym_variants(words)]))
        self.areas = [(a["name"], a["market"], a.get("in_scope", True),
                       re.compile(r"(?i)(?<![\w])(" + "|".join(re.escape(w) for w in both(a["match"])) + r")(?![\w])"))
                      for a in areas]
        # The countries of the profile's own places (packs/countries/<cc>.json): HOME names them, ABROAD lists the
        # namesakes abroad. Both are built here from data, so any city in any pack country works (stage B1).
        self.countries = list(dict.fromkeys(p.get("country") for p in self.places.values() if p.get("country")))
        self._market_country_codes = {m: countries.location_country_code(p.get("country")) for m, p in self.places.items()}
        self._remote_countries = {self._market_country_codes.get(a.get("market")) for a in areas
                                  if remote_area(a) and a.get("in_scope", True)} - {None, ""}
        self.HOME = countries.names_regex(self.countries) or re.compile(r"(?!x)x")
        ns = countries.namesakes()
        home_codes = {countries.code(c).upper() for c in self.countries}        # 'DE' is Germany here, not Delaware
        words = list(ns.get("words", [])) + [f"new {re.escape(c.lower())}" for c in self.places]
        codes = [c for c in ns.get("state_codes", []) if c not in home_codes]
        self.ABROAD = re.compile(r"(?i)\b(" + "|".join(words) + r")\b|,\s*(?-i:" + "|".join(codes) + r")\b(?!\w)")
        self._country_rx = {c: countries.names_regex([c]) for c in self.countries}
        # AZ-AUDIT 1.3: the NUTS-3 regions of each place's towns (the city, its spellings and commuter towns), to read EURES's region codes
        wide = lambda a: str(a.get("name", "")).startswith(("Remote ", "Other "))
        self._home_regions = {}
        for name, p in self.places.items():
            words = [name] + list(p.get("match") or []) + [w for a in areas if a.get("market") == name and not wide(a) for w in a.get("match") or []]
            got = countries.town_regions(words, p.get("country") or "")
            if got:
                self._home_regions[name] = got
        self._noise = re.compile(r"(?i)\b(remote|hybrid|home[- ]based|on[- ]?site|wide|nationwide|flexible|or|and|anywhere|in|"
                                 r"based|location|travel|area" + "".join("|" + re.escape(w) for w in countries.noise(self.countries))
                                 + r")\b|[/,()|&+–-]")

    # A place of ours that is really a namesake abroad: 'Reading, Pennsylvania', 'London, Ontario, Canada',
    # 'New London, CT', 'Windsor, Ontario' (audit of 16 Nov 2026). Judged on what follows the place name, up to the
    # next place in a list ('UK - London; US - Seattle' and 'London / New York' are still London).

    def excludes_remote(self, v, market=""):
        if self.remote_in_country and not self._legacy_remote:
            return False
        if not remote_only(v):
            return False
        if not self.remote_in_country:
            return True
        if self._legacy_remote and self._remote_countries:
            code = self._market_country_codes.get(market)
            evidence = {code} if code else countries.advert_country_codes(v)
            return bool(evidence) and evidence.isdisjoint(self._remote_countries)
        return False

    def area(self, location, address_country=""):
        """Match an area after checking the country in its own part of the location line."""
        source_country = countries.location_country_code(address_country)
        locations = []
        for part in _PLACE_OPTIONS.split(location or ""):
            codes = countries.location_country_codes(part)
            if source_country:
                codes.add(source_country)
            locations.append((part, unaccent(part), codes))
        matches, choices = [], {}
        for name, market, in_scope, rx in self.areas:
            country = self._market_country_codes.get(market)
            market_names = self._country_rx.get(self.country(market))
            for index, (part, folded, codes) in enumerate(locations):
                if codes and (len(codes) != 1 or (country and country not in codes)):
                    continue
                for m in rx.finditer(folded):
                    raw = part if len(part) == len(folded) else folded
                    if raw[:m.start()].lower().endswith("new "):
                        continue
                    tail = raw[m.end():]
                    if not codes and self.ABROAD.search(tail) and not (market_names and market_names.search(tail)):
                        continue
                    hit = (index, m.start(), m.end())
                    if country:
                        choices.setdefault(hit, set()).add(country)
                    matches.append((hit, name, market, in_scope))
        for hit, name, market, in_scope in matches:
            if len(choices.get(hit, ())) < 2:
                return name, market, in_scope and not self.excludes_remote({"location": location, "address_country": address_country}, market)
        return "", "", False

    def market(self, location):
        _, market, in_scope = self.area(location)
        return market if in_scope else ""

    def country_only(self, location):
        """'UK / Hybrid', 'UK-Wide', 'Home-Based UK', 'England, United Kingdom', 'Remote, Sverige' -> the market of that
        country. A real place ('Manchester, United Kingdom', 'Malmö, Sweden') is not country-only. Exactly one of the
        profile's countries must be named, and nothing but words like remote / hybrid may be left."""
        t = location or ""
        parts = [p for p in re.split(r"\s*;\s*", t) if p.strip()]
        if len(parts) > 1:                            # 'Germany; Austria' (EURES names every country of the advert): the first part that is
            if any(self._noise.sub(" ", REGIONS.sub(" ", _any_country().sub(" ", self.HOME.sub(" ", p)))).strip() for p in parts):  # one of the person's countries alone decides,
                return ""                             # but only in a list of countries: 'Town B; Germany' names a town, like 'Town B, Germany'
            return next((m for m in map(self.country_only, parts) if m), "")
        named = [c for c, rx in self._country_rx.items() if rx and rx.search(t)]
        if len(named) != 1:                            # none, or several (unclear)
            return ""
        rest = self._noise.sub(" ", self._country_rx[named[0]].sub(" ", t)).strip()
        if rest:
            return ""
        return next((m for m, p in self.places.items() if p.get("country") == named[0]), "")

    def other_place(self, location):
        """M17-10: the town an advert's own place line names when it is none of ours ('Hybrid - Town B' for a person who looks in Town A), else ''.
        The words that only say how or where in general (remote, hybrid, a country of the profile) are taken out first; what is left is a place name."""
        t = (location or "").strip()
        if not t:
            return ""
        for rx in self._country_rx.values():
            if rx:
                t = rx.sub(" ", t)
        rest = re.sub(r"\s+", " ", self._noise.sub(" ", t)).strip(" ,.-")
        return rest if 2 < len(rest) <= 40 and re.search(r"[^\W\d_]{3}", rest) else ""

    def place(self, v):
        """Stamp area, market and country on a vacancy from its (unchanged) location text. An advert that names only
        the country ('UK / Hybrid', 'Sweden') is kept for the matching city but marked 'place not stated', so it goes
        to Needs review instead of being dropped (16 Nov 2026: such recruiter roles were lost)."""
        address_country = v.get("address_country", "")
        declared = countries.location_country_codes(v["location"])
        if source_country := countries.location_country_code(address_country):
            declared.add(source_country)
        v["_location_countries"] = sorted(declared)
        v.pop("place_unclear", None)
        v.pop("place_other", None)
        v.pop("_remote_excluded", None)
        v["area"], market, in_scope = self.area(v["location"], address_country)
        if self.excludes_remote(v, market):
            v.update(area="Remote", market="", country="", _remote_excluded=True)
            return
        v["market"] = market if in_scope else ""
        if not v["market"] and v.get("remote") is not True and v.get("regions"):
            got = self.region_place(v["regions"])
            if got:
                kind, home, region = got
                if kind == "in":
                    v["area"], v["market"] = home, home
                elif kind == "near":                                   # kept, and Needs review says which region (jf/matching place_other)
                    v["area"], v["market"], v["place_other"] = region, home, region
                else:                                                  # another part of the country: as an advert whose text names another town
                    v["area"], v["place_other"] = "Other " + self.country(home), region
                v["country"] = self.country(home)
                if not declared and (cc := self._market_country_codes.get(home)):
                    v["_location_countries"] = [cc]
                return
        if not v["market"] and v.get("remote") is not True:
            other = self.other_place(v["location"])
            if other and not self.country_only(v["location"]):
                v["place_other"] = other                              # M17-10: the advert says another town; it waits in Needs review
        if not v["market"]:
            m = self.country_only(v["location"])
            market_country = self._market_country_codes.get(m)
            # A country-only list can include several eligible locations. A structured address still constrains the match.
            if market_country and ((declared and market_country not in declared)
                                   or (source_country and market_country != source_country)):
                m = ""
            if m and self.excludes_remote(v, m):
                v.update(area="Remote", market="", country="", _remote_excluded=True)
                return
            if m and v.get("remote") is True:
                # the source itself says the job is remote and the text names only the country: that is a remote job of the country,
                # not an unclear place (walk W50). The location text stays as the source wrote it.
                v["area"] = next((a[0] for a in self.areas if a[0].startswith("Remote ") and a[1] == m), "Remote")
                v["market"] = m
            elif m:
                v["area"], v["market"], v["place_unclear"] = "Country only - check the place", m, True
        v["country"] = self.country(v["market"] or market)
        if not declared and (cc := self._market_country_codes.get(v["market"] or market)):
            v["_location_countries"] = [cc]

    def nuts3(self, market):
        """The NUTS-3 region codes (lower case, 'de300') of the towns of one of the person's places; [] when the pack knows none (the caller then asks for the
        whole country). EURES-DEPTH: a source that can filter by region reads the codes of its own level (a prefix of these) instead of the whole country."""
        return sorted({str(c).lower() for c in self._home_regions.get(market, ()) if len(str(c)) >= 4})

    def region_place(self, codes):
        """AZ-AUDIT 1.3: what an advert's NUTS region codes (EURES names no town) say against the person's towns, as (kind, market, region name)
        or None when they say nothing new (no code known, no town of the person placed, or the advert is in none of the person's countries):
        'in'    a code is the NUTS-3 region of one of the person's towns (or a part of it);
        'near'  same NUTS-2 region, another NUTS-3 ('Monza e della Brianza' for Milano; a city and the district around it are two NUTS-3 regions);
        'other' every known code lies in another NUTS-2 region of one of the person's countries.
        A code that holds a town of the person ('ITC4' Lombardia, 'IT') says no more than the country: None, so the country-only rule decides."""
        regions = countries.nuts()[0]
        known = [c for c in dict.fromkeys(str(c).strip().upper() for c in codes or ()) if c in regions]
        if not known or not self._home_regions:
            return None
        homes = self._home_regions.items()
        hit = next((m for m, hs in homes for c in known for h in hs if c.startswith(h)), "")
        if hit:
            return "in", hit, ""
        if any(h.startswith(c) for _, hs in homes for c in known for h in hs):
            return None
        near = next(((m, c) for m, hs in homes for c in known for h in hs if len(c) >= 4 and c[:4] == h[:4]), None)
        if near:
            return "near", near[0], regions[near[1]]
        mine = [(m, c) for m, hs in homes for c in known if any(c[:2] == h[:2] for h in hs)]
        if mine:
            return "other", mine[0][0], " / ".join(dict.fromkeys(regions[c] for _, c in mine[:2]))
        return None

    def country(self, market):
        return self.places.get(market, {}).get("country", "")

    def needs_international(self, market):
        return bool(self.places.get(market, {}).get("require_international_scope"))

    def search_terms(self):
        """[(market, term)] used when a source has to be queried by place name."""
        return [(name, t) for name, p in self.places.items() for t in p.get("search_terms", [name])]
