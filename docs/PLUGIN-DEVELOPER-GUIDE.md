# Job Finder: guide for developers of plugins and Apify connectors

Job Finder is a private job-search tool that runs on one person's own Windows PC. This guide is for an outside developer who wants to add a job source to it. Everything here is checked against the code (`jf/plugins.py`, `jf/plugin_runner.py`, `jf/generic_actor.py`) and against the [connector standard](CONNECTOR-STANDARD.md), which is the field standard both kinds of connector follow. Please read "Status and limits" (section 8) before you start: plugins are not yet part of the normal search.

## 1. A plugin and an Apify connector: which to write

A **plugin** is one Python file that runs on the person's own PC. Job Finder lists it by reading it, runs it in a separate process when the person has switched it on, and checks what it returns. Choose a plugin when your source is a site or feed you can read with plain Python and no paid service. The person has to trust the file, because it runs with their own rights (see section 6).

An **Apify connector** is an Actor on Apify that returns the same fields as a dataset. It carries no code to the person's PC: Job Finder runs it through its paid run (the person sees the cost first, the spending cap applies and results are marked Paid, as the connector standard describes). Choose an Apify Actor when you already host a scraper, need browsers or proxies, or do not want people to have to trust a code file. If your Actor follows the field names in section 3, it needs no field map.

## 2. The plugin contract

**Where it lives.** One `.py` file directly inside a folder named `plugins` in the person's profile folder. The code lists only `*.py` files in that one folder (no sub-folders), in name order. The folder is passed in by the caller of `jf.plugins.discover`.

**What the file must contain:**

```python
NAME = "Example plugin"
MARKETS = ["gb", "ie"]

def search(query, location, country, posted_within_days, max_items):
    return []
```

- `NAME`: plain text in quotes, 1 to 80 characters. Two files with the same `NAME` (ignoring capitals): the second is unusable, because the on/off switch is kept per `NAME`.
- `MARKETS`: a plain list (or tuple) of two-letter country codes. It is stored in lower case.
- **Both must be literals, not worked out by code** (no `"Ex" + "ample"`, no variable). Job Finder lists a plugin by parsing the file with Python's `ast` module and never runs it, so that choosing what to switch on cannot run anything. A file whose `NAME` or `MARKETS` is not a literal is listed as unusable with a plain reason.
- `search` must be a plain `def` (not `async def`, not an imported name, not `search = something`). It must accept the five values below, positionally, in this order. It must not need any other argument.
- It returns a **list of dicts**, one per advert, in the fields of section 3. Anything else (not a list) is reported as failed.
- **One file per plugin.** The plugin runs alone in its own Python process in isolated mode, so no folder beside the file is on the import path: a second file of yours cannot be imported. The file must be UTF-8 text and no larger than 1 MB, or it is unusable.
- Use the standard library. It is the same Python that runs Job Finder; do not rely on any other package being installed.

**What the plugin receives** (the five values, and nothing else of the person's search):

| Argument | Value |
|---|---|
| `query` | the search words, trimmed, at most 500 characters (may be empty text) |
| `location` | a place name, trimmed, at most 500 characters (may be empty text) |
| `country` | two capital letters, for example `"GB"`, or empty text when not known |
| `posted_within_days` | a whole number above 0, or `None` when there is no date limit |
| `max_items` | a whole number from 1 to 500 (50 when none was given); return no more than this |

**What it does not receive:** the profile folder, settings, CVs, marks, keys or any other search data. Its environment holds only `PATH`, `SYSTEMROOT` and a temporary folder (`TEMP`, `TMP`, `TMPDIR`); its working folder is empty. Anything it prints goes to standard error and is kept out of the answer. See section 6 for what this does and does not guarantee.

## 3. The output fields

One flat dict per advert. This is the connector standard's output; the names follow schema.org JobPosting.

| Field | Required | Type | What the code checks |
|---|---|---|---|
| `title` | yes | string | not empty |
| `hiringOrganization` | yes | string | not empty (the employer, or the search firm with `isAgency` true) |
| `jobLocation` | yes | string | not empty |
| `url` | yes | string | starts with `http://` or `https://` |
| `description` | yes | string | the full advert text, plain text. May be empty when the text could not be read; the advert is still accepted |
| `datePosted` | yes | string | starts with an ISO 8601 date, `YYYY-MM-DD` |
| `identifier` | yes | string | not empty, and different for every advert in one run (a repeat is refused) |
| `source` | yes | string | not empty: the site's name |
| `applyUrl` | no | string | kept only if it starts with `http://` or `https://` |
| `addressCountry` | no | string | kept if it is text |
| `inLanguage` | no | string | kept if it is text |
| `employmentType` | no | string | `FULL_TIME`, `PART_TIME`, `CONTRACTOR`, `TEMPORARY` or `INTERN`; kept if it is text |
| `jobLocationType` | no | string | `TELECOMMUTE` for remote; kept if it is text |
| `baseSalary` | no | object | kept if it is an object: `currency`, `minValue`, `maxValue`, `unitText` |
| `validThrough` | no | string | ISO 8601 closing date; kept if it is text |
| `occupationalCategory` | no | string | an ESCO occupation URI or ISCO-08 code, if the source gives one; kept if it is text |
| `isAgency` | no | boolean | true when a recruiter or search firm posted it; kept if it is true or false |

An advert missing a required field, or with a required field of the wrong type, is refused and counted with its reason; the other adverts are still used. An optional field that is missing or has the wrong type is left out, never guessed. Leave out what you do not know: do not fill it in. Fields you add of your own are ignored. Put no personal data about candidates, and no private contact details of recruiters, in an advert.

One complete advert (every name and place is invented):

```json
{
  "title": "Example Assistant",
  "hiringOrganization": "Sample Works Ltd",
  "jobLocation": "Exampleton",
  "url": "https://jobs.sample-board.example/adverts/1001",
  "description": "This is the whole advert text, not a search snippet. The role covers day-to-day support for the office. You will work with a small team, keep clear records and report to the team lead each week. Hours are agreed with the team. Training is given on the first day, and someone will be on hand to answer questions during the first month. To apply, use the link given with this advert.",
  "datePosted": "2026-11-20",
  "identifier": "sample-1001",
  "source": "Sample Board",
  "applyUrl": "https://jobs.sample-board.example/adverts/1001/apply",
  "addressCountry": "GB",
  "inLanguage": "en",
  "employmentType": "FULL_TIME",
  "jobLocationType": "TELECOMMUTE",
  "baseSalary": {"currency": "GBP", "minValue": 2000, "maxValue": 2400, "unitText": "MONTH"},
  "validThrough": "2026-12-18",
  "occupationalCategory": "4110",
  "isAgency": false
}
```

Write the **full** advert text. A short text is a search snippet. Job Finder's five-advert judge (section 5) flags text under 300 characters (HTML tags not counted). The plugin run's own check accepts short text, but you should not rely on that.

## 4. A complete minimal plugin

[The example plugin](../examples/plugins/example_plugin.py) runs without other packages. It uses no network and returns two invented adverts that pass the checks above. It keeps to `max_items` and ignores the other four values; a real plugin would use them to ask its site. Copy it and replace `ADVERTS` with a real lookup. The whole of the contract is these lines of it:

```python
NAME = "Example plugin"
MARKETS = ["gb", "ie"]

def search(query, location, country, posted_within_days, max_items):
    return [dict(a) for a in ADVERTS[:max_items or len(ADVERTS)]]
```

## 5. Testing it locally

Run this from the extracted Job Finder folder with the Python used by the app. It lists the example plugin, runs it in a separate process and checks the returned adverts. The example uses no network and the command does not switch on a plugin or save anything.

```
python -c "import os; from jf import plugins as P; f=os.path.abspath('examples/plugins/example_plugin.py'); e=P.describe(f); print(e['name'], e['markets'], e['usable']); r=P.run(f, {'query':'example','location':'Exampleton','country':'GB','posted_within_days':7,'max_items':5}); print(r['state'], r['text'], r['hosts']); c=P.check_items(r['items'], e['name']); print('accepted', len(c['adverts']), 'refused', c['refused'], c['reasons'])"
```

The example accepts two adverts and reports zero refusals. Give `plugins.run` an absolute path because the plugin starts in an empty working folder.

**For Apify developers: the five-advert test run.** Job Finder tests an Actor by asking for `max_items` 5 (`jf/paid_actors.sample_check` fills the Actor's input template, hands it to a runner function the caller supplies, and passes the items to `jf/generic_actor.judge`). `judge` only reports; it changes and saves nothing. It looks at the first five items and returns `{"ok", "checked", "problems", "adverts"}`. `ok` is true only when there are no problems. The problem kinds:

| Kind | Meaning |
|---|---|
| `no_items` | nothing came back |
| `too_many` | more than 5 came back, so the Actor ignores the limit it was given |
| `identifier_missing` | `identifier` empty or absent in N of the 5 |
| `title_missing` | `title` empty or absent in N of the 5 |
| `description_short` | `description` empty, absent or under 300 characters once HTML tags are removed, in N of the 5 |
| `field_not_found` | a name in the entry's own field map that none of the 5 items has (never raised for an Actor that follows the standard) |

Before any run, `sample_check` can also report `settings` (the entry cannot be used), `not_sent` (for example, the country is not known) or `run_failed` (the runner raised). Only `identifier`, `title` and `description` are judged; the other required fields are not. To judge a saved sample yourself, export five items of your dataset as a JSON list to `items.json` and run, from the Job Finder folder:

```
python -c "import json; from jf import generic_actor as g; print(g.judge({}, json.load(open('items.json'))))"
```

An empty entry (`{}`) reads the standard's own field names.

## 6. Safety rules

A plugin is code from someone else, so these rules are built into `jf/plugins.py` and `jf/plugin_runner.py`:

1. **Off until switched on.** A plugin counts as on only if the setting `plugins.<NAME>.enabled` is an explicit `true` and `plugins.<NAME>.sha256` is the hash of the file as it is now. Anything missing, odd or unreadable is off. `jf.plugins.warning_text()` is the plain warning to show first. `run_one` starts nothing for a plugin that is off, changed or unusable.
2. **The file hash is checked again.** Switching on records the file's SHA-256. If the file changes, the plugin is off again until the person switches it on again. `run_one` reads the file once, checks that copy and runs those same bytes, so the file cannot be swapped between the check and the run.
3. **A separate process.** The plugin runs in a new Python process (the same interpreter, `-I -B -X utf8`: no `PYTHON*` variables, no user site folder, no Job Finder folder on the import path). That process runs `jf/plugin_runner.py`, which imports nothing from Job Finder.
4. **Only the search words.** The five values of section 2 go in on standard input, and nothing else of the search or profile.
5. **A scrubbed environment.** Only `PATH`, `SYSTEMROOT` and a temporary folder are passed on. A variable is dropped if its name holds `KEY`, `TOKEN`, `SECRET` or `PASSWORD`, or if its value names the profile folder.
6. **An empty working folder.** The process starts in a new empty temporary folder, deleted afterwards.
7. **A time limit and a tree kill.** The default limit is 120 seconds. A run over it is stopped together with every process it started (`taskkill /T /F` on Windows; on other systems the process group is killed) and is reported as stopped. A crash, an unreadable answer or a result that is not a list is reported as failed, with the last line the plugin wrote to standard error (cut to 200 characters). A plugin never raises into the search.
8. **Size cuts.** A plugin file over 1 MB is unusable. A result is cut to `max_items` and never more than 500 adverts or 5 MB, and the cut is reported. An answer far over the byte limit is reported as failed.
9. **A host log.** In the plugin's process, `socket.getaddrinfo`, `socket.socket.connect` and `connect_ex` are wrapped, and each host reached is written down as it happens (up to 100 distinct hosts), so the hosts are known even when the plugin then crashes or hangs.

**This is not a sandbox.** The plugin is ordinary Python with the person's own rights. It can read their files and use the network like any program they run. Leaving the profile out of its input means it is not *handed* the profile, not that it cannot look for it. The host log reports observed connections. It neither restricts network access nor guarantees a complete list. That is why every plugin is off until the person has read the warning and switched it on, and why the switch is tied to the file's hash. Do not write a plugin that does more than its job.

## 7. For Apify developers: the dataset schema

Declare your Actor's output in `.actor/dataset_schema.json` with the standard field names, so Job Finder needs no field map. Job Finder does not read this file (it reads the items your Actor returns); it is there so people can see that your Actor follows the standard. Apify's own documentation is the authority for the file format. Also write "Job Finder connector standard" in your Actor's README. A minimal snippet:

```json
{
  "actorSpecification": 1,
  "fields": {
    "type": "object",
    "properties": {
      "title": {"type": "string"},
      "hiringOrganization": {"type": "string"},
      "jobLocation": {"type": "string"},
      "url": {"type": "string"},
      "description": {"type": "string"},
      "datePosted": {"type": "string"},
      "identifier": {"type": "string"},
      "source": {"type": "string"},
      "applyUrl": {"type": "string"},
      "addressCountry": {"type": "string"},
      "inLanguage": {"type": "string"},
      "employmentType": {"type": "string"},
      "jobLocationType": {"type": "string"},
      "baseSalary": {"type": "object"},
      "validThrough": {"type": "string"},
      "occupationalCategory": {"type": "string"},
      "isAgency": {"type": "boolean"}
    },
    "required": ["title", "hiringOrganization", "jobLocation", "url", "description", "datePosted", "identifier", "source"]
  },
  "views": {
    "overview": {
      "title": "Adverts",
      "transformation": {"fields": ["title", "hiringOrganization", "jobLocation", "datePosted", "url"]},
      "display": {"component": "table"}
    }
  }
}
```

Your Actor's input should accept `query`, `location`, `country`, `postedWithinDays` and `maxItems` (the standard's input table), and must stop at `maxItems`: the cost cap and the five-advert test depend on it. How an Actor is added to Job Finder by settings (an entry marked `"generic": true` in `packs/apify_actors.json`, with an input template that must contain `{max_items}`) is in [Adding an Actor by settings](CONNECTOR-STANDARD.md#adding-an-actor-by-settings).

## 8. Status and limits

- **Plugins are not wired into the normal search yet.** There is no screen or settings page to list, switch on or run a plugin, and nothing in Job Finder calls `discover` on the profile's `plugins` folder. The pieces (`discover`, the switch, `run`, `check_items`, `run_one`) exist and are tested, but a plugin's adverts do not yet reach the results. The step that turns a checked advert into a Job Finder vacancy is not written. `MARKETS` is read and listed; nothing yet uses it to choose plugins for a search.
- **Windows first.** Development and the tests have been run on Windows. The other-systems branch (killing the process group) has not been verified on Linux.
- **The host log is a log, not a block.** The hosts are recorded in the plugin run's result. They are not yet written to Job Finder's outbound log.
- **Not a sandbox** (section 6). Only switch on a plugin from someone you trust.
- **`plugins.run` needs a full path** to the plugin file. The example command above turns the relative path into an absolute path.
- **Short text is accepted by the plugin run.** `check_items` requires `description` to be present as text but does not judge its length. The Apify five-advert check reports descriptions that fall below 300 characters.
- **The Apify five-advert test has no screen yet.** `sample_check` is a function that needs a runner supplied by its caller. Nothing else in Job Finder calls it yet, so do not expect a "paste the Actor id" step to run it for you. An Actor is added by an entry in `packs/apify_actors.json`.
- **The [connector standard](CONNECTOR-STANDARD.md) is a draft.**
