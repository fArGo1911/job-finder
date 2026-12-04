"""Market-wide source connectors: each searches across many employers at once.
They are driven by the target roles and places in config.json and contain no employer names and no
relevance rules. Every connector returns a core.Result in the common vacancy format.
Since M4 each board is its own file under jf/sources/boards/, the employer-platform readers are the package jf/sources/ats/, and
jf/sources/registry.py computes SOURCE_KEYS from packs/sources.json and the boards; this file only re-exports them under their old names.
Kind: api | feed. Terms: each service's own page; only JobTech (read 2026-11-18: jobsearch/links keyless, ads CC0, code Apache-2.0,
VERIFICATION.md) and the others listed as gaps in BUILD-PLAN-MASTER open items 1 and 4.
Rate: 1 request per second per host unless a source says otherwise (Adzuna 0.4); all requests go through jf/polite.py, which also
saves every host's 429 cooldown to state/source_state.json (Retry-After, else 15 min doubling to 24 h). Workable keeps its own page cache.
Cache: Workable 20 h (stale up to 7 days), the others none. Attribution: JobTech ads are CC0, none needed.
Fixtures: tests/recorded/<key>/ (recorded pages, replayed through a fake session; none of these sources is contacted by the suite)."""
from . import ats, registry                                                    # noqa: F401  (ats: jf.sources.ats, also reachable as jf.sources.ats)
from ._common import SE_LABEL, SE_NAME, SE_PACK, SE_SERVICE, _run_queries      # noqa: F401
from .boards.adzuna import adzuna                                              # noqa: F401
from .boards.arbeitnow import arbeitnow                                        # noqa: F401
from .boards.career_sites import career_sites                                  # noqa: F401
from .boards.eures import eures                                                # noqa: F401
from .boards.jobtech import jobtech                                            # noqa: F401
from .boards.joblinks import joblinks                                          # noqa: F401
from .boards.jooble import jooble                                              # noqa: F401
from .boards.official_feeds import official_feeds                              # noqa: F401
from .boards.reed import reed                                                  # noqa: F401
from .boards.rss_feeds import rss_feeds                                        # noqa: F401
from .boards.smartrecruiters_search import smartrecruiters_search              # noqa: F401
from .boards.workable_search import WORKABLE_URL, _when, workable_search      # noqa: F401

# The name each source is reported under -> the config.json section whose "enabled" switches it on or off. Kept beside the
# sources so the Statistics > Sources table can offer Switch off / Switch on; tests/test_sources_table.py checks it against
# job_finder.SOURCES, so a new source cannot be added without it. Computed by jf/sources/registry.py (M4).
SOURCE_KEYS = registry.source_keys()
