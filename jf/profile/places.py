"""The Places editor (stage B2/B3, 17 Nov 2026): add or remove a city, its spelling variants and the commuter towns around it, from Settings.
Pure functions on the config dict: each returns (result, new_cfg) and never writes config.json (jf/web/server.py saves it, with its dated backup).

A city is two things in config.json, and this module keeps them together:
  locations[city] = {country, search_terms, require_international_scope, match}   what is searched
  areas += {name: city, market: city, match: city + spellings}                     how an advert's place text is labelled
        += {name: 'city commuter belt', market: city, match: the towns}            (only when there are commuter towns)
A country that has a pack in packs/countries is known (its sources, company register and wording come from the pack); any other name is accepted and
the answer says plainly that no pack covers it yet."""
import re

from jf.profile import countries

NAME_OK = re.compile(r"[^\W\d_][^\W\d_ '.-]*(?:[ '.-]+[^\W\d_]+)*")        # letters, with inner spaces, hyphens, apostrophes and dots


def _clean(name, what):
    n = re.sub(r"\s+", " ", str(name or "")).strip()
    if not n:
        raise ValueError(f"Type {what}.")
    if len(n) > 60 or not NAME_OK.fullmatch(n):
        raise ValueError(f"'{n[:30]}' is not a plain place name: use letters, spaces and hyphens only, up to 60 characters.")
    return n


def _list(x, what):
    out = []
    for part in (x if isinstance(x, list) else re.split(r"[,;\n]", str(x or ""))):
        part = str(part).strip()
        if part:
            n = _clean(part, what)
            if n.lower() not in [o.lower() for o in out]:
                out.append(n)
    return out


MAX_RADIUS_KM = 500


def _radius(value):
    if isinstance(value, str) and not value.strip():
        return None
    try:
        radius = int(str(value).strip())
    except ValueError:
        radius = 0
    if not 1 <= radius <= MAX_RADIUS_KM:
        raise ValueError(f"Enter a whole search radius from 1 to {MAX_RADIUS_KM} km, or leave it blank.")
    return radius


def radius_km(place):
    value = place.get("radius_km")
    return value if type(value) is int and 1 <= value <= MAX_RADIUS_KM else None


def nationwide(place, country):
    code = countries.code_any(country)
    return bool(code and countries.code_any(place) == code)


def list_places(cfg):
    """[{city, country, known_country, variants, commute}] for the Settings block."""
    out = []
    areas = (cfg or {}).get("areas") or []
    for city, p in ((cfg or {}).get("locations") or {}).items():
        p = p or {}
        belt = next((a for a in areas if a.get("market") == city and a.get("name") != city and "commut" in a.get("name", "").lower()), None)
        own = next((a for a in areas if a.get("name") == city), None)
        variants = [m for m in (p.get("match") or []) if m.lower() != city.lower() and m not in ((belt or {}).get("match") or [])]
        if own:
            variants = [m for m in (own.get("match") or []) if m.lower() != city.lower()]
        out.append({"city": city, "country": p.get("country") or "", "known_country": bool(countries.for_name(p.get("country") or "")),
                    "variants": variants, "commute": list((belt or {}).get("match") or []), "radius_km": radius_km(p)})
    return out


def add_place(cfg, city, country, variants="", commute="", *, radius=None):
    city = _clean(city, "the name of a city")
    pack = countries.for_name(_clean(country, "the country"))
    cname = pack["names"][0] if pack else _clean(country, "the country")
    variants, commute = _list(variants, "a spelling"), _list(commute, "a commuter town")
    cfg = dict(cfg or {})
    locs = dict(cfg.get("locations") or {})
    if city.lower() in [c.lower() for c in locs]:
        raise ValueError(f"{city} is already one of your cities.")
    spell = [city] + [v for v in variants if v.lower() != city.lower()]
    locs[city] = {"country": cname, "search_terms": [city], "require_international_scope": False,
                  "match": list(dict.fromkeys(spell + [c for c in commute if c.lower() not in [s.lower() for s in spell]]))}
    _set_radius(locs[city], city, radius)
    areas = [dict(a) for a in (cfg.get("areas") or [])]
    if not areas:                                           # a profile without areas: the existing cities get their own first, so they keep their labels
        areas = [{"name": n, "market": n, "in_scope": True, "match": list(p.get("match") or [n])} for n, p in (cfg.get("locations") or {}).items()]
    # the country-wide areas ('Remote Germany', 'Other Germany') stay LAST: the first area that matches wins, so a city must be tried before 'Germany'
    wide = lambda a: str(a.get("name", "")).startswith(("Remote ", "Other "))
    head, tail = [a for a in areas if not wide(a)], [a for a in areas if wide(a)]
    head.append({"name": city, "market": city, "in_scope": True, "match": spell})
    if commute:
        head.append({"name": f"{city} commuter belt", "market": city, "in_scope": True, "match": commute})
    has_wide = any(wide(a) and (locs.get(a.get("market")) or {}).get("country") == cname for a in tail)
    if not has_wide:
        names = pack["names"] if pack else countries.all_names([cname])     # every spelling of a country with no pack ('Czech Republic', 'Czechia')
        tail.append({"name": f"Remote {cname}", "market": city, "in_scope": True,
                     "match": [f for n in names for f in (f"Remote, {n}", f"Remote - {n}", f"Remote {n}", f"{n} Remote")]})
        tail.append({"name": f"Other {cname}", "market": city, "in_scope": False, "match": list(names)})
    cfg["locations"], cfg["areas"] = locs, head + tail
    eu = not pack and (cfg.get("eures") or {}).get("enabled") is not False and countries.code_any(cname) in _eures_countries()   # language step 0: EURES covers it (and is on), so "no job sources" was untrue
    note = "" if pack else (f"No country pack covers {cname} yet: the city is searched and placed and EURES, the EU job portal, covers {cname}, but the national job sources and the company register for {cname} are not set up." if eu else
                            f"No country pack covers {cname} yet: the city is searched and placed, but job sources and the company register for {cname} are not set up.")
    return {"city": city, "country": cname, "note": note, "known_country": bool(pack)}, cfg


def _eures_countries():
    """The ISO codes on EURES's line of packs/sources.json (the list jf/sources/boards/eures.covered reads; read here directly because profile sits
    below sources). An empty set when the pack is missing or damaged: the note then says no source is set up, as before."""
    import json
    from pathlib import Path
    try:
        lines = json.loads((Path(__file__).resolve().parent.parent.parent / "packs" / "sources.json").read_text(encoding="utf-8-sig")).get("sources") or []
        line = next((x for x in lines if isinstance(x, dict) and x.get("key") == "eures"), {})
        return {str(c).lower() for c in line.get("countries") or []}
    except (OSError, ValueError, AttributeError):
        return set()


def remove_place(cfg, city):
    cfg = dict(cfg or {})
    locs = dict(cfg.get("locations") or {})
    key = next((c for c in locs if c.lower() == str(city or "").strip().lower()), None)
    if key is None:
        raise ValueError("That city is not in your list.")
    if len(locs) < 2:
        raise ValueError("This is your only city. Add another before removing it.")
    gone_country = (locs[key] or {}).get("country")
    del locs[key]
    cfg["locations"] = locs
    if cfg.get("areas"):
        heir = next((c for c, p in locs.items() if (p or {}).get("country") == gone_country), None)     # another city of the same country keeps 'Remote X' / 'Other X'
        areas = []
        for a in cfg["areas"]:
            if a.get("name") == key or (a.get("market") == key and not (heir and str(a.get("name", "")).startswith(("Remote ", "Other ")))):
                continue
            areas.append(dict(a, market=heir) if a.get("market") == key else a)
        cfg["areas"] = areas
    return {"city": key}, cfg


def removed_place(before, after, city):
    """Keep only the city and the areas removal affected, including reassigned country areas."""
    location = before["locations"][city]
    remaining = {a.get("name"): a for a in after.get("areas", [])}
    areas = [
        {"index": i, "before": area, "after": remaining.get(area.get("name"))}
        for i, area in enumerate(before.get("areas") or [])
        if area.get("name") == city or area.get("market") == city
    ]
    return {"city": city, "entry": location, "index": list(before["locations"]).index(city), "areas": areas}


def restore_place(cfg, removed):
    city = removed["city"]
    locs = dict(cfg.get("locations") or {})
    if any(c.casefold() == city.casefold() for c in locs):
        return None
    ordered = list(locs.items())
    ordered.insert(removed["index"], (city, removed["entry"]))
    areas = list(cfg.get("areas") or [])
    for row in removed["areas"]:
        prior = row["before"]
        found = next((i for i, a in enumerate(areas) if a.get("name") == prior.get("name")), None)
        if found is None:
            areas.insert(row["index"], prior)
        elif areas[found] == row["after"]:
            areas[found] = prior
    return dict(cfg, locations=dict(ordered), areas=areas)


def _set_radius(location, place, radius):
    if radius is None:
        return
    km = _radius(radius)
    if km and nationwide(place, location.get("country")):
        raise ValueError("A nationwide search has no centre for a radius. Choose a city or leave the radius blank.")
    if km:
        location["radius_km"] = km
    else:
        location.pop("radius_km", None)


def update_place(cfg, city, variants=None, commute=None, *, radius=None):
    """Replace the spellings and/or the commuter towns of one city IN PLACE: its other settings (international scope, search terms, other areas) are kept."""
    cfg = dict(cfg or {})
    key = next((c for c in (cfg.get("locations") or {}) if c.lower() == str(city or "").strip().lower()), None)
    if key is None:
        raise ValueError("That city is not in your list.")
    cur = next(p for p in list_places(cfg) if p["city"] == key)
    var = cur["variants"] if variants is None else _list(variants, "a spelling")
    com = cur["commute"] if commute is None else _list(commute, "a commuter town")
    spell = [key] + [v for v in var if v.lower() != key.lower()]
    locs = dict(cfg["locations"])
    loc = dict(locs[key])
    _set_radius(loc, key, radius)
    loc["match"] = list(dict.fromkeys(spell + [c for c in com if c.lower() not in [s.lower() for s in spell]]))
    locs[key] = loc
    areas = [dict(a) for a in (cfg.get("areas") or [])]
    own = next((a for a in areas if a.get("name") == key), None)
    if own is None:
        areas.insert(0, {"name": key, "market": key, "in_scope": True, "match": spell})
    else:
        own["match"] = spell
    belt = next((a for a in areas if a.get("market") == key and a.get("name") != key and "commut" in str(a.get("name", "")).lower()), None)
    if belt is not None and com:
        belt["match"] = com
    elif belt is not None:
        areas.remove(belt)
    elif com:
        i = areas.index(next(a for a in areas if a.get("name") == key)) + 1
        areas.insert(i, {"name": f"{key} commuter belt", "market": key, "in_scope": True, "match": com})
    cfg["locations"], cfg["areas"] = locs, areas
    return {"city": key}, cfg
