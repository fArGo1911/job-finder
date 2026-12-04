"""Teamtailor career sites (RSS): one connector (site id -> (vacancies, adverts listed)), moved out of jf/sources/ats/__init__.py (M4).
Kind: ats. Terms: public career-site endpoints made for embedding; vendors' developer terms still unread (read 2026-11-18, gap: BUILD-PLAN-MASTER open item 4).
Rate: 1 request per second per host (jf/polite.py), 429 -> saved Retry-After cooldown. Cache: none.
Fixtures: tests/recorded/ and the tests named in tests/test_career_sites.py and tests/test_open_items_18nov.py (recorded or stand-in answers)."""

import xml.etree.ElementTree as ET

from ... import polite
from ...core import vacancy
from ._common import nice


def teamtailor(site, ctx):
    # 'acme' -> acme.teamtailor.com; a full host ('jobb.ants.se') is a Teamtailor career site on its own domain
    host = site if "." in site else f"{site}.teamtailor.com"
    root = ET.fromstring(polite.request("GET", f"https://{host}/jobs.rss").content)
    company = (root.findtext("channel/title") or nice(site)).strip()
    items = root.findall("channel/item")
    out = []
    for it in items:
        places = []
        for el in it.iter():
            if el.tag.endswith("}location"):
                places.append(", ".join(c.text for c in el if c.tag.endswith(("}city", "}country")) and c.text))
        link = it.findtext("link") or ""
        out.append(vacancy(it.findtext("title"), company, "; ".join(p for p in places if p), "Teamtailor", link, link,
                           it.findtext("pubDate"), it.findtext("description")))
    return out, len(items)

