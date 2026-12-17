# Job Finder for developers

## Start from source

Use 64-bit Python 3.12 or 3.13 on Windows. From the source folder in PowerShell, create a local environment and start the browser interface.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe job_finder.py --ui
```

Use `-3.13` if that’s your installed version. Keep the terminal open while using the app.

## Tests

From the same folder, check the plugin loader with temporary examples.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_plugins.py"
```

## Layout

- `job_finder.py` starts the app and handles command-line searches.
- `jf/web/` contains the local server, API and browser interface.
- `jf/sources/` contains job sources. The JSON files in `packs/` describe countries, sources and paid coverage.
- `tests/` holds the test suite.

## Add a job source

Put one Python file in the local profile’s `plugins/` folder. Define `NAME`, `MARKETS` (country codes) and `search(query, location, country, posted_within_days, max_items)`. Return a list of adverts matching `docs/CONNECTOR-STANDARD.md`.

See `docs/PLUGIN-DEVELOPER-GUIDE.md` and `jf/plugins.py` for loading and validation. Enable only code you trust. Editing an enabled file changes its fingerprint, so it needs approval again.
