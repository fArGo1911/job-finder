"""Shared helpers of the market-wide source connectors (moved out of jf/sources/__init__.py, M4): the query runner and the national service
names read from the country pack.
Kind: helper (no network of its own). Terms: none, read 2026-11-18. Rate: none (the connectors that call it go through jf/polite.py).
Cache: none. Fixtures: tests/test_sources*.py."""
import html
import re

from jf.profile import countries
from ..core import NoNetwork, short_err


def xml_text(raw):
    """Text of an XML or HTML fragment as a person reads it (R137-8): CDATA wrappers removed, named and numeric entities
    decoded (&amp; &#38; &#x26; &lt;), tags dropped, white space squeezed. Every source that reads markup with regexes
    passes each text field it shows (title, employer, place) through this, so "Alder &amp; Finch" never reaches a card."""
    t = re.sub(r"(?s)<!\[CDATA\[(.*?)\]\]>", r"\1", raw or "")
    t = html.unescape(re.sub(r"(?s)<[^>]+>", " ", t))     # tags first, then decode once: "&lt;D&gt;" is text, not a tag
    return re.sub(r"\s+", " ", t).strip()


def profile_countries(ctx):
    """The country codes of the profile's places that the packs know ({} when it has no places or only unknown ones)."""
    geo = ctx.get("geo")
    return {countries.code(geo.country(m)) for m, _ in (ctx.get("places") or [])} - {""} if geo else set()


def role_queries(ctx, market=None, *, country=""):
    """Use per-market phrases when known, then the original query list for sources with no particular market."""
    geo = ctx.get("geo")
    if market and geo:
        country = countries.code_any(geo.country(market))
    return list((ctx.get("queries_by_country") or {}).get(country) or ctx.get("queries") or ctx["roles"])


def local_towns(towns):
    """The towns plus the local spelling of each (data: packs/countries/_exonyms.json), for a national board that is written in the local language."""
    from ..profile import countries
    return list(dict.fromkeys(list(towns) + [x for t in towns for x in countries.local_spellings(t)]))


def require_country(source_key, ctx):
    """A national board (packs/sources.json 'countries', e.g. Platsbanken: se; Arbeitnow: de) is not asked when the profile has places and none
    of them is in one of its countries (a search in another country must not read them: W28, W32). A place whose country is not
    known to the packs does not decide anything, and a profile with no places is not gated. Raises NotConfigured."""
    from ..core import NotConfigured
    from .registry import pack_lines
    line = next((x for x in pack_lines() if x.get("key") == source_key), {})
    allowed = {str(c).lower() for c in line.get("countries") or []}
    if not allowed or "*" in allowed:
        return
    known = profile_countries(ctx)
    if known and not (known & allowed):
        raise NotConfigured(f"{line.get('label', source_key)} covers only {', '.join(sorted(c.upper() for c in allowed))}, and none of your places is there")


def _run_queries(queries, fetch, res, label):
    """Run fetch(query) for each query; a failing query is recorded, it does not stop the source."""
    seen = {}
    for q in queries:
        try:
            for ident, v in fetch(q):
                res.read += 1
                tag = f"{label}: {q if isinstance(q, str) else ' / '.join(q)}"
                if ident in seen:
                    seen[ident]["found_by"].add(tag)
                else:
                    v["found_by"].add(tag)
                    v["source_id"] = v["source_id"] or str(ident)   # the source's own id for this vacancy
                    seen[ident] = v
        except NoNetwork:
            raise                                       # no network in this run: the source is not used (job_finder.collect), not failing query by query
        except Exception as e:
            res.problems.append(f"'{q if isinstance(q, str) else ' '.join(q)}': {short_err(e)}")
            if len(res.problems) >= 4 and not seen:
                raise RuntimeError(f"first {len(res.problems)} searches all failed ({short_err(e)})")
    res.jobs = list(seen.values())
    return res



SE_PACK = countries.get("se") or {}
SE_NAME = (SE_PACK.get("names") or [""])[0]
SE_SERVICE = (SE_PACK.get("employment_service") or {}).get("name", "")
SE_LABEL = (SE_PACK.get("employment_service") or {}).get("label", "jobtech")

