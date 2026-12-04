"""The official job feeds of a country's own authorities (packs/feeds/<cc>.json), read by the strict reader in jf/official_feeds.py (P4.2).
One search runs the feeds of every country the profile has a place in. A feed runs only when its pack entry is 'verified' (terms address and
the date they were read) and the person switched it on (config.json official_feeds.<key>.enabled, set from Settings); nothing shipped is
verified yet, so today this board says plainly that no feed is on.
Kind: api (free, official). Terms: per feed, in its pack entry (address and date read); none shipped is verified (Bundesagentur terms searched for, none found, read 2026-11-25).
Rate: 1 request per second per host; every request goes through jf/polite.py (saved 429 cooldown, honest User-Agent).
Cache: none. Fixtures: tests/test_official_feeds.py and tests/test_official_feeds_wired.py (recorded answers written by hand; no feed is contacted)."""

from ... import official_feeds as _feeds
from ...core import NotConfigured, Result
from .._common import profile_countries

REPORTED_AS = "Official job feeds"     # the name this board is reported under in the search statistics


def official_feeds(c, ctx):
    """(config section 'official_feeds', context) -> Result. Raises NotConfigured when no verified feed is switched on for the profile's countries."""
    cfg = {"official_feeds": c if isinstance(c, dict) else {}}
    res, ran = Result(), False
    for cc in sorted(profile_countries(ctx)):
        if not _feeds.feeds_for(cc, cfg):
            continue
        part = _feeds.source(dict(cfg, country=cc), ctx)
        ran = True
        res.jobs += part.jobs
        res.read += part.read
        res.problems += part.problems
    if not ran:
        raise NotConfigured("no official job feed for your country is switched on yet")
    return res
