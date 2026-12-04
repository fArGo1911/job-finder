"""Any job board that publishes search results as RSS; the feeds are listed in config.json.
Kind: feed. Terms: each board's own feed terms (the person lists the feeds; read 2026-11-18, gap in BUILD-PLAN-MASTER open item 4).
Rate: 1 request per second per host; every request goes through jf/polite.py (1 request per second per host unless said otherwise, saved 429 cooldown).
Cache: none. Fixtures: tests/recorded/ and the tests named in tests/test_sources*.py (recorded pages, replayed; the suite never contacts the board)."""

import re

from ...core import NotConfigured, Result, vacancy
from ...polite import http_text
from .._common import _run_queries, xml_text

REPORTED_AS = "Job-board RSS feeds"     # the name this board is reported under in the search statistics


def rss_feeds(c, ctx):
    """Any job board that publishes search results as RSS. Feeds are listed in config.json; '{query}' in the
    address is replaced by each target role. Extracts only - the board's own pages are not read."""
    res = Result()
    for feed in c.get("feeds", []):
        def fetch(q, feed=feed):
            t = http_text(feed["url"].replace("{query}", re.sub(r"\s+", "%20", q)))
            for item in re.findall(r"(?is)<item>(.*?)</item>", t):
                def tag(name):
                    m = re.search(rf"(?is)<{name}[^>]*>(.*?)</{name}>", item)
                    return re.sub(r"(?s)<!\[CDATA\[(.*?)\]\]>", r"\1", m.group(1)).strip() if m else ""
                title, employer = xml_text(tag("title")), ""
                if feed.get("title_has_employer") and ": " in title:
                    employer, title = title.split(": ", 1)
                desc = tag("description")
                tail = re.split(r"\.\.\.\s+", desc)[-1].strip() if "..." in desc else ""
                tail = xml_text(tail)
                loc = tail if 0 < len(tail) < 60 else feed.get("default_location", "")
                # The feed's advert URL can require its query string. Deduplication normalises a separate copy.
                link = xml_text(tag("link"))
                yield link, vacancy(title, employer, loc, feed["name"], link, "", tag("pubDate"), desc)
        part = _run_queries(ctx["roles"], fetch, Result(), feed["name"])
        res.jobs += part.jobs
        res.read += part.read
        res.problems += part.problems
    if not c.get("feeds"):
        raise NotConfigured("no RSS feeds listed in config.json")
    return res

