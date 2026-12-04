"""SOURCE-PLUGINS-01 part 1: an Apify Actor added by settings, with no Python of its own. A pack entry with "generic": true carries an input template and a
field map; this module fills the template, reads a result item through the map, and judges a five-advert test run. Wiring to the settings and the run is in
jf/paid_actors.py (build_input, read_item, sample_check); the run, cost and cap are jf/linkedin_search.run, exactly as for the built-in Actors.

Kind: pure helpers (no network, no file, no config read). Terms: each Actor runs under Apify's terms (S35 warning, shown before the first run). Rate: none.
Cache: none. Fixtures: tests/test_apify_generic.py (fake Actor results only).

  placeholders(template)   -> the placeholder names a template uses ({query}, {location}, {country}, {max_items}, {posted_within_days})
  fill(template, values)   -> the Actor's input; a value that is exactly one placeholder keeps its type; one with no value (None) is left out
  value_at(item, spec)     -> the text at one name, a dotted path ("company.name", "places.0.name") or the first non-empty of a list of names; else None
  read(entry, item)        -> the saved job dict (the same keys the built-in readers give) or None when the item has no identifier
  entry_problems(entry)    -> short codes for what is wrong with a generic entry ([] when it can be used)
  judge(entry, items)      -> the verdict of a five-advert test run: {"ok", "checked", "problems": [{"kind", ...}], "adverts"}; it only reports

An item with a missing mapped field leaves that field empty, never a guess. A field the entry does not map is read from the connector standard's own name
(docs/CONNECTOR-STANDARD.md), so an Actor that follows the standard needs no field map."""
import re

GENERIC_SOURCE = "apify"            # the saved advert's _source for every generic Actor (the built-in ones say "indeed" or "glassdoor")
FIELDS = {"identifier": "jobId", "title": "jobTitle", "company": "companyName", "location": "location", "date": "publishedAt",
          "description": "jobDescription", "apply_link": "applyUrl", "url": "listingUrl"}      # Job Finder's field -> the saved name (jf/linkedin_search.item_to_vacancy)
STANDARD_NAMES = {"identifier": "identifier", "title": "title", "company": "hiringOrganization", "location": "jobLocation", "date": "datePosted",
                  "description": "description", "apply_link": "applyUrl", "url": "url"}      # docs/CONNECTOR-STANDARD.md (schema.org JobPosting)
PLACEHOLDERS = ("query", "location", "country", "max_items", "posted_within_days")
SAMPLE_SIZE = 5                     # the connector standard's test run: maxItems 5
SNIPPET_CHARS = 300                 # advert text shorter than this is a search snippet, not the full advert

_ONE = re.compile(r"^\{(" + "|".join(PLACEHOLDERS) + r")\}$")
_ANY = re.compile(r"\{(" + "|".join(PLACEHOLDERS) + r")\}")
_LOOKS = re.compile(r"\{([a-z_]+)\}")
_TAGS = re.compile(r"<[^>]+>")
_LEAVE_OUT = object()


def _strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from _strings(x)


def placeholders(template):
    return {name for s in _strings(template) for name in _ANY.findall(s)}


def _fill(v, values):
    if isinstance(v, str):
        whole = _ONE.match(v)
        if whole:
            x = values.get(whole.group(1))
            return _LEAVE_OUT if x is None else x
        return _ANY.sub(lambda m: "" if values.get(m.group(1)) is None else str(values[m.group(1)]), v)
    if isinstance(v, dict):
        return {k: y for k, y in ((k, _fill(x, values)) for k, x in v.items()) if y is not _LEAVE_OUT}
    if isinstance(v, list):
        return [y for y in (_fill(x, values) for x in v) if y is not _LEAVE_OUT]
    return v


def fill(template, values):
    return _fill(template if isinstance(template, dict) else {}, values or {})


def _names(spec):
    if isinstance(spec, str):
        return [spec] if spec.strip() else []
    if isinstance(spec, list):
        return [s for s in spec if isinstance(s, str) and s.strip()]
    return []


def _at(item, path):
    """The raw value at a name or dotted path, or None. A flat key that itself contains a dot wins over the path."""
    if isinstance(item, dict) and path in item:
        return item[path]
    cur = item
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
    return cur


def _text(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, (int, float)):
        return str(v)
    return (v.strip() or None) if isinstance(v, str) else None


def value_at(item, spec):
    for name in _names(spec):
        v = _text(_at(item, name))
        if v:
            return v
    return None


def _field_map(entry):
    own = entry.get("field_map") if isinstance(entry.get("field_map"), dict) else {}
    return {f: own.get(f, STANDARD_NAMES[f]) for f in FIELDS}


def _fields(entry, item):
    return {f: value_at(item, spec) for f, spec in _field_map(entry).items()}


def label(entry):
    return str(entry.get("label") or entry.get("id") or "").strip()


def read(entry, item):
    if not isinstance(item, dict):
        return None
    d = {"_source": GENERIC_SOURCE, "_label": label(entry)}
    for f, v in _fields(entry, item).items():
        if v:
            d[FIELDS[f]] = v
    return d if d.get("jobId") else None


def entry_problems(entry):
    if not isinstance(entry, dict) or entry.get("generic") is not True:
        return ["not_generic"]
    out = [] if isinstance(entry.get("id"), str) and entry["id"].strip() else ["no_id"]
    t = entry.get("input_template")
    if not isinstance(t, dict):
        return out + ["no_template"]
    for name in sorted({n for s in _strings(t) for n in _LOOKS.findall(s)} - set(PLACEHOLDERS)):
        out.append("unknown_placeholder:" + name)
    if "max_items" not in placeholders(t):
        out.append("no_max_items")                 # the test run and the cost cap rely on a limit the Actor is given
    fm = entry.get("field_map", {})
    if not isinstance(fm, dict):
        return out + ["bad_field_map"]
    for k, spec in fm.items():
        if k not in FIELDS:
            out.append("unknown_field:" + str(k))
        elif not _names(spec):
            out.append("bad_field_name:" + k)
    return out


def _text_length(v):
    return len(_TAGS.sub(" ", v or "").strip())


def judge(entry, items):
    """What a five-advert test run shows about the entry. It reports only: nothing is switched on or saved here."""
    got = [i for i in (items if isinstance(items, list) else []) if isinstance(i, dict)]
    if not got:
        return {"ok": False, "checked": 0, "problems": [{"kind": "no_items"}], "adverts": []}
    problems = [{"kind": "too_many", "count": len(got), "of": SAMPLE_SIZE}] if len(got) > SAMPLE_SIZE else []
    sample = got[:SAMPLE_SIZE]
    seen = [_fields(entry, i) for i in sample]
    for kind, field, bad in (("identifier_missing", "identifier", lambda v: not v), ("title_missing", "title", lambda v: not v),
                             ("description_short", "description", lambda v: _text_length(v) < SNIPPET_CHARS)):
        n = sum(1 for r in seen if bad(r[field]))
        if n:
            problems.append({"kind": kind, "field": field, "count": n, "of": len(sample)})
    own = entry.get("field_map") if isinstance(entry.get("field_map"), dict) else {}
    for field, spec in own.items():
        names = _names(spec)
        if field in FIELDS and names and not any(_at(i, n) is not None for i in sample for n in names):
            problems.append({"kind": "field_not_found", "field": field, "names": names})
    adverts = [d for d in (read(entry, i) for i in sample) if d]
    return {"ok": not problems, "checked": len(sample), "problems": problems, "adverts": adverts}
