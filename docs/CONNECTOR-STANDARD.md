# Job Finder connector standard (draft 1, 28 November 2026)

For developers of Apify Actors and Job Finder plugins. An Actor can use the standard field names directly, or provide a field map in its connector settings. The [plugin developer guide](PLUGIN-DEVELOPER-GUIDE.md) describes the local testing steps and the current integration limits.

The field names follow **schema.org JobPosting** (https://schema.org/JobPosting), the public format Google Jobs and most job boards already publish, so many sites' own data maps across directly.

## Input
The Actor accepts these input fields (extra fields of its own are fine; Job Finder fills only these):

| Field | Type | Meaning |
|---|---|---|
| `query` | string | the search words, as the person wrote them (may contain quotes and OR) |
| `location` | string | a place name, for example "Stockholm, Sweden" |
| `country` | string | ISO 3166-1 alpha-2 code, for example "SE" |
| `postedWithinDays` | integer | only adverts published in the last N days |
| `maxItems` | integer | stop after this many adverts (Job Finder's cost cap relies on it) |
| `language` | string | optional ISO 639-1 code of the adverts wanted, for example "sv" |

## Output
One dataset item per advert, flat JSON:

| Field | Required | Type | Meaning |
|---|---|---|---|
| `title` | yes | string | the job title as written in the advert |
| `hiringOrganization` | yes | string | the employer's name (or the search firm's, with `isAgency: true`) |
| `jobLocation` | yes | string | the place as written |
| `url` | yes | string | the advert's own page |
| `description` | yes | string | the **full** advert text, plain text (not a snippet) |
| `datePosted` | yes | string | ISO 8601 date |
| `identifier` | yes | string | the source's own id for the advert (used to spot duplicates) |
| `applyUrl` | no | string | where to apply, if different from `url` |
| `addressCountry` | no | string | ISO 3166-1 alpha-2 |
| `inLanguage` | no | string | ISO 639-1 of the advert text |
| `employmentType` | no | string | FULL_TIME, PART_TIME, CONTRACTOR, TEMPORARY, INTERN (schema.org values) |
| `jobLocationType` | no | string | TELECOMMUTE for remote |
| `baseSalary` | no | object | `{ "currency": "SEK", "minValue": 50000, "maxValue": 70000, "unitText": "MONTH" }` |
| `validThrough` | no | string | ISO 8601 closing date |
| `occupationalCategory` | no | string | an ESCO occupation URI or ISCO-08 code, if the source gives one |
| `isAgency` | no | boolean | true when a recruiter or search firm posted it |
| `source` | yes | string | the site's name, for example "jobs.ch" |

Rules: no personal data about candidates or recruiters' private contact details; a missing optional field is left out, never filled with a guess; an advert whose full text could not be read says so with `description` empty and is still returned.

## How Job Finder checks a connector
The five-advert check sends `maxItems: 5` and reports short descriptions, missing identifiers and other mapping problems. The check is available to developers through the sample runner described below. Paid searches show the estimated cost before approval, apply the spending cap and mark imported results as Paid.

On Apify, declare the output in the Actor's dataset schema (`.actor/dataset_schema.json`) with these field names, and mention "Job Finder connector standard" in the README so users can find compatible Actors.

## Adding an Actor by settings
An Actor that does not follow this standard can still be used with no new code: an entry in `packs/apify_actors.json` marked `"generic": true` gives Job Finder an input template and a field map instead of a Python input builder and result reader. The code is `jf/generic_actor.py` (template, reader, test-run verdict), wired in through `jf/paid_actors.py`. It runs through the same paid run as the built-in Actors, so the person sees the cost first, the spending cap applies, the results are tagged Paid and the run is reported truthfully. A shape (the Actor id and the names are invented):

```json
{"id": "example-maker~example-job-list", "label": "Example job list", "generic": true, "enabled": false,
 "price_model": "pay per event", "per_1000_usd": null, "start_fee_usd": null, "plan": "free", "memory_mbytes": 512, "last_checked": null,
 "countries": ["gb", "ie"],
 "input_template": {"searchTerms": "{query}", "location": "{location}", "countryCode": "{country}",
                    "maxItems": "{max_items}", "postedWithinDays": "{posted_within_days}"},
 "field_map": {"identifier": ["jobKey", "link"], "title": "position", "company": "company.name", "location": "place",
               "date": "postedOn", "description": ["fullText", "summary"], "apply_link": "applyHere", "url": "link"}}
```

- **`input_template`**: the Actor's input, as the Actor wants it. Text values may hold `{query}`, `{location}`, `{country}`, `{max_items}` and `{posted_within_days}`. A value that is exactly one placeholder keeps its type (`"{max_items}"` is sent as a whole number); a placeholder inside longer text is written in as text. A placeholder with no value (no date filter set) leaves that input field out rather than sending a null. `{max_items}` is required, because the cost cap and the test run rely on a limit the Actor is given; any other name in braces that looks like a placeholder makes the entry unusable.
- **`{country}`** is the search's ISO 3166-1 alpha-2 code in capitals; an optional `country_codes` object maps it to the Actor's own code (`{"GB": "UK"}`). When the template uses `{country}` and the country of a search is not known, nothing is sent. An optional `countries` list (lower-case codes) limits the entry to those markets.
- **`field_map`**: Job Finder's advert fields (`identifier`, `title`, `company`, `location`, `date`, `description`, `apply_link`, `url`) to the Actor's own output names. A value is one name, a dotted path (`"company.name"`, `"places.0.name"`), or a list of names tried in order (the first one with text wins). A field left out of the map is read from this standard's own name (`title`, `hiringOrganization`, `jobLocation`, ...), so an Actor that follows the standard needs no map at all. A field the item does not have stays empty, never a guess; an item with no identifier is dropped.
- **One search per run**: the template has one `{query}`, so each search is its own run (each with its start fee in the cost shown first).
- **`exclude_known_linkedin_ids: true`**: use this for a LinkedIn connector whose Actor accepts the `excludeLinkedInIds` array. The approved search input then includes up to 20,000 public LinkedIn job IDs from the latest local results and recent paid runs, so the Actor can skip their detail pages. The list excludes job text and account data.
- **`enabled: false`**: the entry is never offered, chosen or used as a default, and nothing can be sent for it. The example in the pack sits under `examples`, not under a site, and is switched off, so it can never run or spend.

**Five-advert test run.** `paid_actors.sample_check(entry, run_actor, search, cfg)` fills the template with `max_items` 5, hands it to the `run_actor(actor_id, run_input)` function it is given, and returns `{"ok", "checked", "problems", "adverts"}`. The problem kinds: `no_items`; `title_missing` or `identifier_missing` in N of 5; `description_short` (missing or shorter than 300 characters, a snippet) in N of 5; `field_not_found` (a mapped name that no item has); `too_many` (more than 5 came back, so the Actor ignores the limit); and, before anything runs, `settings` (the entry cannot be used), `not_sent` (for example, the country is not known) or `run_failed`. The check only reports: it does not change the entry or the settings and does not switch anything on.

## Plugins
A plugin is one Python file in the profile's `plugins` folder with `NAME`, `MARKETS` (country codes) and `search(query, location, country, posted_within_days, max_items)` returning a list of dicts in the output format above. Plugins are off until the person switches each one on.

How Job Finder treats a plugin file (`jf/plugins.py`, `jf/plugin_runner.py`): it lists the file by reading it, never by running it, so `NAME` (plain text in quotes) and `MARKETS` (a plain list of two-letter codes, for example `["gb", "ie"]`) must be written as literal values, and `search` must be a plain `def` that takes the five values. Switching a plugin on records the file's sha256; when the file changes it is off again until the person switches it on again. Each search runs the file alone in its own Python process (isolated mode: no folder beside the file on the import path, so keep it to one file) with only the five values, an empty working folder and a short environment (no keys, no profile folder); anything the plugin prints is kept out of the answer. The answer is cut to `max_items` (at most 500 adverts and 5 MB), a run over the time limit is stopped, and every item is checked against the required fields above: an item missing one is refused and counted, an empty `description` is allowed. The names the plugin looks up or connects to are written down; that is a log, not a block, which is why plugins are off by default.
