"""Search words in the country's own language for the person's own roles (walker round 16, 25 Nov 2026).
A person who types a role in English in another country is also asking for the local word for it: the job boards there are written in the local
language. The words are DATA (packs/role_words.json groups, 'by_country'); no profession, country or language is named here.
Single-noun aliases still apply only with plain qualification words so a field is never dropped. Reviewed phrases preserve their function
and known qualifiers. Job boards get the words for the market they search.
Pure apart from reading the pack; a damaged pack means no extra words."""
import json
import re
from functools import lru_cache
from itertools import zip_longest
from pathlib import Path

from jf import sectors, titles
from jf.profile import countries

PACK = Path(__file__).resolve().parent.parent / "packs" / "role_words.json"


@lru_cache(maxsize=1)
def _pack():
    try:
        d = json.loads(PACK.read_text(encoding="utf-8-sig"))
        groups = [g for g in d.get("groups", []) if isinstance(g, dict)]
        ok = {str(w).lower() for w in d.get("query_modifiers", []) if str(w).strip()}
        reviewed = [g for key in ("senior_search_titles", "common_search_titles") for g in d.get(key, []) if isinstance(g, dict)]
        return groups, ok, reviewed
    except (OSError, ValueError, AttributeError):
        return [], set(), []


def _codes(ctx):
    geo = ctx.get("geo")
    if not geo:
        return []
    return list(dict.fromkeys(c for m, _ in (ctx.get("places") or []) if (c := countries.code_any(geo.country(m)))))


def aliases(roles, ctx):
    """The local-language words for these roles in the countries of the profile's places, in a stable order, without repeats."""
    groups, ok, _ = _pack()
    codes = _codes(ctx)
    out = []
    for r in roles:
        t = titles.read_title(str(r or ""), [])
        if not t.head or any(f not in ok for f in t.fields):
            continue
        for g in groups:
            if t.head in [str(w).lower() for w in g.get("words", [])]:
                for cc in codes:
                    out += [str(w).lower() for w in (g.get("by_country") or {}).get(cc, [])]
    return list(dict.fromkeys(out))


def queries(roles, ctx):
    """The person's roles first, then the local words that are not already one of them."""
    roles = [str(r) for r in roles]
    have = {r.lower() for r in roles}
    return roles + [a for a in aliases(roles, ctx) if a not in have]


MAX_REVIEWED_QUERIES = 4


def _key(title):
    return " ".join(str(title or "").casefold().split())


@lru_cache(maxsize=1)
def _reviewed_titles():
    groups = _pack()[2]
    return {name: g for g in groups for words in g["titles"].values() for name in words}


@lru_cache(maxsize=256)
def _reviewed(role):
    key = _key(role)
    names = _reviewed_titles()
    if key in names:
        return names[key], ""
    # A qualified title may use these equivalents only with its original qualifier.
    for candidate in sorted(names, key=len, reverse=True):
        if key.endswith(" " + candidate):
            qualifier = key[:-len(candidate)].strip()
            if sectors.known_search_term(qualifier):
                return names[candidate], qualifier
    return None, ""


def reviewed_aliases(role, languages):
    """Reviewed equivalent titles in the selected languages, retaining any typed qualifiers."""
    group, qualifier = _reviewed(role)
    if not group or not languages:
        return []
    labels = []
    for lang in dict.fromkeys([*languages, "en"]):
        words = []
        for word in group["titles"].get(lang, ()):
            scoped = sectors.translated_scope(qualifier, [lang]) if qualifier else ""
            term = f"{scoped} {word}".strip() if lang == "en" else f"{word} {scoped}".strip()
            if _key(term) != _key(role):
                words.append(term)
        labels.append(words)
    return list(dict.fromkeys(term for choices in zip_longest(*labels) for term in choices if term))[:MAX_REVIEWED_QUERIES]


def scoped_queries(roles, ctx, cfg):
    """Literal roles first, plus their reviewed variants and sector queries for each selected country."""
    geo = ctx.get("geo")
    if not geo:
        return {}
    looking = cfg.get("looking") or {}
    selected = looking.get("sectors") or looking.get("industries") or []
    folded = cfg.get("role_also") if isinstance(cfg.get("role_also"), dict) else {}
    base = list(dict.fromkeys(str(r) for r in roles if r))
    literals = base + [str(other) for role in base for other in folded.get(role, ()) if other]
    markets = {}
    for market, term in ctx.get("places", ()):
        country = geo.country(market)
        if code := countries.code_any(country):
            markets.setdefault(code, []).append((market, term))
    out = {}
    for code, places in markets.items():
        languages = countries.languages_of(geo.country(places[0][0]))
        local = []
        for role in base:
            variants = reviewed_aliases(role, languages)
            if variants:
                # Leave room for the original role plus its selected sectors even when many translations are available.
                hints = sectors.market_terms(selected, languages)[:2]
                local.extend((variants[:2] + [f"{role} {word}" for word in hints] + variants[2:])[:MAX_REVIEWED_QUERIES])
            else:
                local.extend(aliases([role], {"geo": geo, "places": places}))
        seen = {}
        for term in literals + local:
            seen.setdefault(_key(term), term)
        out[code] = list(seen.values())
    return out


def reviewed_match(title, roles):
    """Recognise an equivalent title, optionally requiring a full match before a separately marked qualifier."""
    key = _key(title)
    main = re.split(r"\s[-–—]\s|[,|:(]", key, maxsplit=1)[0].strip()
    for role in roles:
        group, qualifier = _reviewed(role)
        if not group:
            continue
        for lang, words in group["titles"].items():
            scope = sectors.translated_scope(qualifier, [lang]).casefold() if qualifier else ""
            for name in words:
                if scope and not re.search(r"(?<!\w)" + re.escape(scope) + r"(?!\w)", key):
                    continue
                prefixes = (name, f"{scope} {name}") if scope else (name,)
                if group.get("exact_title"):
                    if main in prefixes:
                        return True
                elif any(key == prefix or (key.startswith(prefix) and not key[len(prefix)].isalnum()) for prefix in prefixes):
                    return True
    return False


def another_reviewed_function(fields, roles):
    """An explicitly different title function cannot win just by sharing an occupation noun."""
    chosen = [_reviewed(role)[0] for role in roles]
    if not chosen or any(group is None for group in chosen):
        return False
    fields = set(fields)
    actual = {function for function, words in titles.function_field_ids().items() if fields & words}
    return bool(actual) and actual.isdisjoint(group["function"] for group in chosen)


def reviewed_related_match(title, roles):
    """A distinct senior title in the same function for an explicitly widened search."""
    main = _key(re.split(r"\s[-–—]\s|[,|:]", title, maxsplit=1)[0])
    for role in roles:
        group, qualifier = _reviewed(role)
        if group and not qualifier and main in group.get("related_titles", ()):
            return True
    return False


def has_reviewed_roles(roles):
    """Whether all the chosen roles have a reviewed senior title group."""
    return bool(roles) and all((group := _reviewed(role)[0]) and group.get("senior", True) for role in roles)
