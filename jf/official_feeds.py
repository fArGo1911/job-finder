"""Official job feeds of a country's own authorities, described as DATA in packs/feeds/<cc>.json and read by one small, strict reader (P4.2).
Nothing here names a country, a city or an employer: a pack says where a feed lives, how to ask it and which field is which.
A feed is used only when ALL of these hold (a missing or unreadable part means OFF): the pack marks it status "verified" with the address of
its terms and the date they were read; the person has switched it on in config.json (official_feeds.<key>.enabled is true); its address is
https and on the host the pack declares. A feed whose terms or answer shape nobody has checked yet ships as "unverified" and is never run.
Kind: api (free, official). Terms: each pack entry holds its own terms address and read date; none is verified yet (BUILD-PLAN-MASTER open item 1).
Rate: 1 request per second per host through jf/polite.py, which also keeps the saved 429 cooldown and the honest User-Agent.
Cache: none here. Fixtures: tests/test_official_feeds.py builds its own small recorded answers (no feed is ever contacted by the suite)."""
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from . import polite
from .core import NotConfigured, Result, short_err, vacancy

PACKS = Path(__file__).resolve().parent.parent / "packs" / "feeds"
STATUSES = ("verified", "unverified")
REQUIRED = ("key", "label", "host", "url", "results", "fields", "status")
FIELDS_NEEDED = ("id", "title")


def load_packs(folder=None):
    """{country code or '*': [feed, ...]}. A damaged pack file is skipped: that country then simply has no official feed."""
    out = {}
    for f in sorted(Path(folder or PACKS).glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
            feeds = [x for x in data.get("feeds", []) if isinstance(x, dict)]
            out.setdefault(str(data.get("country") or f.stem).lower(), []).extend(feeds)
        except (OSError, ValueError, AttributeError):
            continue
    return out


def problems(feed):
    """Why a pack entry cannot be used as written (empty when it is well formed). Does not look at the person's switch."""
    why = [f"missing {k}" for k in REQUIRED if not feed.get(k)]
    if why:
        return why
    u = urlsplit(str(feed["url"]))
    if u.scheme != "https":
        why.append("the address is not https")
    if (u.hostname or "").lower() != str(feed["host"]).lower():
        why.append("the address is not on the declared host")
    if feed["status"] not in STATUSES:
        why.append("unknown status")
    if not isinstance(feed["fields"], dict) or any(not feed["fields"].get(k) for k in FIELDS_NEEDED):
        why.append("fields must say which field is the id and the title")
    if feed["status"] == "verified":
        t = feed.get("terms") or {}
        if not (isinstance(t, dict) and t.get("url") and re.match(r"\d{4}-\d{2}-\d{2}$", str(t.get("read", "")))):
            why.append("verified needs the terms address and the date they were read")
        if not feed.get("checklist"):
            why.append("verified needs the checklist recorded in the pack entry (S75 section 6.2)")
    return why


def switched_on(cfg, key):
    """The person's own switch. Only an explicit true counts; a missing, odd or unreadable setting is off."""
    try:
        return cfg["official_feeds"][key]["enabled"] is True
    except (KeyError, TypeError):
        return False


def usable(feed, cfg):
    return not problems(feed) and feed["status"] == "verified" and switched_on(cfg, feed["key"])


def feeds_for(country, cfg, packs=None):
    """The feeds that may run for this country (its own pack plus the '*' pack), after every gate above."""
    packs = packs if packs is not None else load_packs()
    chosen = packs.get(str(country or "").lower(), []) + packs.get("*", [])
    return [f for f in chosen if usable(f, cfg)]


def pick(obj, path):
    """obj['a']['b'] for 'a.b'; '' when any step is missing."""
    for part in str(path).split("."):
        if isinstance(obj, dict) and part in obj:
            obj = obj[part]
        else:
            return ""
    return obj if obj is not None else ""


def _text(v):
    return v if isinstance(v, str) else ("" if v in ("", None) else str(v))


def read(feed, query, session=None):
    """One query against one feed -> [(id, vacancy)]. Raises on a refused or malformed answer; the caller records it."""
    params = {k: str(v).replace("{query}", query) for k, v in (feed.get("query") or {}).items()}
    headers = dict(polite.JSON_HEADERS, **(feed.get("headers") or {}))
    data = polite.request(feed.get("method", "GET"), feed["url"], params=params, headers=headers, session=session).json()
    rows = pick(data, feed["results"])
    if not isinstance(rows, list):
        raise ValueError("the answer has no list at '%s'" % feed["results"])
    f, out = feed["fields"], []
    for row in rows:
        ident = _text(pick(row, f["id"]))
        if not ident:
            continue
        link = str(feed.get("url_template") or "").replace("{id}", ident) or _text(pick(row, f.get("url", "")))
        out.append((ident, vacancy(_text(pick(row, f["title"])), _text(pick(row, f.get("employer", ""))), _text(pick(row, f.get("location", ""))),
                                   feed["label"], link, _text(pick(row, f.get("apply_url", ""))), _text(pick(row, f.get("date", ""))),
                                   _text(pick(row, f.get("description", ""))), source_id=ident)))
    return out


def source(c, ctx, packs=None, session=None):
    """The (config, context) -> Result shape every source has, ready to be listed in job_finder.SOURCES (not listed yet: wiring a new outbound
    source is the Seat's call). `c` is the person's config; a country comes from c['country'] or ctx['country']."""
    country = c.get("country") or (ctx or {}).get("country") or ""
    feeds = feeds_for(country, c, packs)
    if not feeds:
        raise NotConfigured("no official feed is switched on for this country")
    res, seen = Result(), {}
    for feed in feeds:
        for q in (ctx or {}).get("roles", []):
            try:
                for ident, v in read(feed, q, session=session):
                    res.read += 1
                    tag = f"{feed['label']}: {q}"
                    if (feed["key"], ident) in seen:
                        seen[(feed["key"], ident)]["found_by"].add(tag)
                    else:
                        v["found_by"].add(tag)
                        seen[(feed["key"], ident)] = v
            except Exception as e:                       # one failing query is recorded; the others still run
                res.problems.append(f"{feed['label']} '{q}': {short_err(e)}")
    res.jobs = list(seen.values())
    return res
