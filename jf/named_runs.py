"""ON-05 slice 3: a search run with several named searches (jf/named_searches.py). Each search that is switched on is collected with its own
roles, places and provider queries, labelled by its own places, and judged by its own scorer; an advert found by two searches is kept once and
says which searches found it ('Named search: <name>' in found_by, its ids in '_search_ids').

With only the main search switched on (every profile until the person makes a second search) the run is the run of today: the same config,
the same Geo and Matcher objects, the same calls, and no key is added to any advert (tests/test_named_runs.py checks that path is unchanged)."""
import copy
from dataclasses import dataclass, field

from jf import named_searches as _ns
from jf.profile.geo import remote_only

FOUND_BY = "Named search: "      # not written into found_by (Opus review of slice 3: found_by entries are counted as sources elsewhere)

# Sources that do not search by roles or places (imports, saved paid runs, recruiter and employer pages): run once per search run, not once per
# named search, and their adverts belong to every search (each search's places and scorer then judge them).
SHARED_SOURCES = ("linkedin", "linkedin_search", "recruiters", "career_sites")

# What Matcher.screen() leaves on an advert for assess() (jf/matching/__init__.py): cleared before another search's scorer screens it, so one
# search's verdict never steers another's (Opus review: a stale _roles from a CFO search crashed the leadership scorer's assess).
SCREEN_FIELDS = ("_tier", "_gm", "_roles", "_rolematch", "_fit", "_open", "_tech")


@dataclass
class Run:
    search: dict
    cfg: dict
    geo: object
    matcher: object
    ctx: dict = field(default=None)

    @property
    def id(self):
        return self.search["id"]

    @property
    def name(self):
        return self.search.get("name") or self.id


class Runs(list):
    """The runs of one search, in the order of named_searches.json. 'multi' is False for the run of today (only the main search)."""
    multi = False

    def by_id(self, sid):
        return next((r for r in self if r.id == sid), None)

    def of(self, v):
        """The runs that found an advert, in order (all of them for a single run, or an advert with no search id such as a hand import)."""
        ids = v.get("_search_ids") if self.multi else None
        return [r for r in self if r.id in ids] if ids else list(self)

    def first_of(self, v):
        return self.of(v)[0]


class SearchUnavailable(ValueError):
    """The selected search no longer exists when the runner starts."""


def plan(cfg, main_geo, main_matcher, make_geo, make_matcher, data=None, selected_id=None, adjustment=None):
    """The runs for this search. The main search reuses the Geo and Matcher already made from config.json; another search gets its own, made
    by make_geo(cfg) and make_matcher(cfg, geo) from its effective config."""
    note = ""
    if data is None:
        searches, note = _ns.list_searches()          # the one reader: a damaged file gives the main search only, with a note
        data = {"searches": searches}
    runs = Runs()
    runs.note = note
    selected = _ns.get(data, selected_id) if selected_id is not None else None
    if selected_id is not None and selected is None:
        raise SearchUnavailable("That named search is no longer available.")
    if adjustment is not None and selected is None:
        raise _ns.InvalidAdjustment("invalid")
    for s in [selected] if selected is not None else _ns.enabled(data):
        if s.get("from_config") and adjustment is None:
            runs.append(Run(s, cfg, main_geo, main_matcher))
        else:
            if adjustment is None:
                eff = _ns.effective_config(cfg, s)
            else:
                change = _ns.run_adjustment(cfg, s, adjustment)
                if change["field"] != "cities" and _ns.unknown_places(cfg, s):
                    raise _ns.InvalidAdjustment("unknown_place")
                eff = _ns.adjusted_config(cfg, s, change)
            geo = make_geo(eff)
            runs.append(Run(s, eff, geo, make_matcher(eff, geo)))
    if not runs:                                   # a hand-edited file with every search off: the main search runs, as today
        runs.append(Run(_ns.get(data, _ns.MAIN_ID) or _ns.default_data()["searches"][0], cfg, main_geo, main_matcher))
    runs.multi = adjustment is not None or not (len(runs) == 1 and runs[0].search.get("from_config"))
    runs.profile_geo = main_geo
    return runs


def tag(jobs, run, runs):
    """Mark what one search's sources returned as found by that search, or by every search for a shared source (run=None). Multi only; the
    run of today adds nothing. The names stay out of found_by (Statistics, sightings and the watch-list count read it as sources)."""
    if not runs.multi:
        return
    ids = [r.id for r in runs] if run is None else [run.id]
    for v in jobs:
        v["_search_ids"] = list(ids)


def split_sources(sources, runs):
    """(shared, per search): the sources run once and those run for each named search. Single run: all of them once, as today."""
    if not runs.multi:
        return list(sources), []
    return [s for s in sources if s[1] in SHARED_SOURCES], [s for s in sources if s[1] not in SHARED_SOURCES]


def keep_problems_apart(stats, before, run):
    """collect() files a source's problems under its name; a second search's run of the same source would overwrite the first's. The problems
    of this run move under 'source [search]', and what an earlier run filed is put back."""
    now = stats.get("source_problems") or {}
    for k in list(now):
        if before.get(k) is not now[k] and "[" not in k:
            now[f"{k} [{run.name}]"] = now.pop(k)
            if k in before:
                now[k] = before[k]


def statuses(rows, run, runs):
    """A source's status line names the search it ran for (multi only), so Statistics shows each search's sources apart."""
    if not runs.multi:
        return rows
    return [(f"{name} [{run.name}]", cls, msg) for name, cls, msg in rows]


def merge_ids(keep, other):
    """dedupe/merge_late: an advert found by two searches keeps both ids, in order."""
    ids = list(keep.get("_search_ids") or []) + [i for i in other.get("_search_ids") or [] if i not in (keep.get("_search_ids") or [])]
    if ids:
        keep["_search_ids"] = ids


def screen(v, runs):
    """The title screen of the searches that found the advert: kept when one of them keeps it (that search judges it from here on), else
    the reason the first one gave. Single run: matcher.screen(v), as today."""
    if not runs.multi:
        return runs[0].matcher.screen(v)
    first = None
    for r in runs.of(v):
        for f in SCREEN_FIELDS:
            v.pop(f, None)
        reason = r.matcher.screen(v)
        if reason is None:
            v["_search_id"] = r.id
            return None
        first = first or reason
    return first


def assess(v, runs):
    """The full assessment by the search that kept the title; when it rejects, each other search that found the advert tries on its own copy
    and the first that keeps it wins (its score and reasons replace the rejected ones). Single run: matcher.assess(v), as today."""
    if not runs.multi:
        return runs[0].matcher.assess(v)
    eligible = runs.of(v)
    own = runs.by_id(v.get("_search_id")) or eligible[0]
    if own not in eligible:
        if reason := screen(v, runs):
            return reason
        own = runs.by_id(v.get("_search_id"))
    reason = own.matcher.assess(v)
    if reason is None:
        return None
    for r in runs.of(v):
        if r is own:
            continue
        try:
            trial = copy.deepcopy(v)
        except Exception as e:                     # an advert that cannot be copied is judged by its own search only, and the log says why
            from jf.core import errlog
            errlog.warn("copying an advert for another named search", e, "It was judged by the search that found it first only.")
            break
        for f in SCREEN_FIELDS:
            trial.pop(f, None)
        if r.matcher.screen(trial) is None and r.matcher.assess(trial) is None:
            trial["_search_id"] = r.id
            v.clear()
            v.update(trial)
            return None
    return reason


def apply_saved_facts(kept, runs, table=None):
    """The crunch's saved facts (jf/crunch_facts.py) folded into each kept job by the search that kept it (its own roles and level), as
    assess judged it. Single run: the main matcher, as the bench does. -> the keys of the jobs changed."""
    from jf import crunch_facts
    table = crunch_facts.for_profile() if table is None else table
    if not table:
        return []
    if not runs.multi:
        return runs[0].matcher.apply_saved_facts(kept, table)
    done = []
    for v in kept:
        own = runs.by_id(v.get("_search_id")) or runs.first_of(v)
        done += own.matcher.apply_saved_facts([v], table)
    return done


def apply_stated_languages(kept, runs):
    """The same full advert that feeds the evidence panel also constrains the live ranking."""
    from jf.evidence import reader
    for v in kept:
        if v.get("info") != "full":
            continue
        own = runs.by_id(v.get("_search_id")) or runs.first_of(v)
        own.matcher.apply_stated_languages(v, reader.read_job(v))


def prepare(shortlist, runs):
    """Each search measures its specific words on the adverts it found (S4). Returns the word statistics to save: the first search's, as today."""
    for r in runs:
        r.matcher.prepare([v for v in shortlist if r in runs.of(v)] if runs.multi else shortlist)
    return runs[0].matcher.stats_snapshot()


def geo_of(v, runs):
    """The Geo that labels an advert: the one of the search that found it; an advert of a shared source (every search) or one merged from
    several searches: the profile's own Geo, all its places (single run: the Geo of today)."""
    if not runs.multi:
        return runs[0].geo
    if len(v.get("_search_ids") or []) > 1:
        return runs.profile_geo
    return runs.first_of(v).geo


def place(v, runs, *, final=False):
    """Place a shared remote advert only under searches whose geographic and remote criteria admit it."""
    if not runs.multi or not remote_only(v):
        geo = geo_of(v, runs)
        geo.place(v)
        return geo
    found = runs.of(v)
    placed, eligible = None, []
    for r in found:
        trial = dict(v)
        r.geo.place(trial)
        if trial.get("market"):
            eligible.append(r)
            if placed is None:
                placed = trial
    if placed is None:
        found[0].geo.place(v)
        return found[0].geo
    v.clear()
    v.update(placed)
    if final:
        v["_search_ids"] = [r.id for r in eligible]
    return eligible[0].geo
