# Third-party licences

Job Finder's own code has no licence yet (decision D-03: not now). This file lists everything that is not ours.
It is checked by `tests/test_standards_licences.py`.

## The rule for borrowed code (D-06)

- Only MIT, Apache-2.0 and BSD code may be copied in. AGPL, GPL, Commons Clause and "no licence" code is read for ideas only, and no code is copied.
- Before copying, read the project's own LICENSE file. The licence GitHub shows next to the repository is not enough.
- Prefer a normal dependency (listed in `requirements.txt`) to copying a file.
- Copied code goes under `jf/vendor/<project>/`. Each copied file starts with these four lines, in this order:

```
# Source: <URL of the file or repository> @ <commit id or date copied>
# Licence: <SPDX id, for example MIT or Apache-2.0>
# Copyright: <the copyright line from the project's LICENSE file, word for word>
# Changed: <what we changed, or "nothing">
```

- Every folder under `jf/vendor/` has one entry in the table below, and every row below names a folder that exists.
  Apache-2.0 code also needs the project's NOTICE text, kept next to the licence text in `jf/vendor/<project>/`.

## Copied code (`jf/vendor/`)

| Folder | Project and URL | Licence | Copyright line | Date read | Changed |
|---|---|---|---|---|---|
| `docx2pdf` | docx2pdf, https://github.com/AlJohri/docx2pdf (`docx2pdf/__init__.py`, the `windows()` function) | MIT | Copyright (c) 2020 Al Johri | 18 Nov 2026 | Translated from Python/pywin32 to PowerShell COM; read-only open, no dialogs, Word's process id written to a file so it can be stopped by that id; Quit runs only for a Word it started itself, never the user's own |
| `ats_scrapers` | ats-scrapers, https://github.com/kalil0321/ats-scrapers (`src/ats_scrapers/scrapers/` greenhouse, lever, recruitee, personio, softgarden, varbi, join_com, breezy, onlyfy, pinpoint, bamboohr, rippling, icims, taleo, hiringthing, manatal, _engagement, _posting_fields, _htmltree, _posting_detail, _job_places, _source_timestamp, _slug, _public_page, base; `exceptions.py`; `fetch.py` and `models.py` re-written around the same interface) @ 2dbcf9a51c (softgarden, varbi, join_com, breezy, onlyfy, pinpoint, bamboohr, rippling, icims, taleo, hiringthing, manatal and their helpers @ 66ef4ce8f3, 25 Nov 2026) | MIT | Copyright (c) 2026 Kalil Bouzigues | 18 Nov 2026 | Import paths; runs on our own Fetcher (requests, jf/polite.py: JobFinder User-Agent, per-host pacing, saved 429 cooldown) and a dataclass Job (no httpx, pydantic or httpcloak); browser-style Mozilla User-Agents removed; Personio's page text and Varbi's advert and detail pages read with the standard-library HTML parser. Licence text: `jf/vendor/ats_scrapers/LICENSE`. |

## Copied data (`packs/firm_lists/`)

BORROWED from ats-scrapers company lists (kalil0321/ats-scrapers, MIT):

- `varbi.csv` and `softgarden.csv`: company lists (name, tenant slug, career-site address) copied on 25 Nov 2026, unchanged except that five rows (firm names containing a country or city word that the shipped-files scan counts as personal words) were left out from `ats-companies/` in https://github.com/kalil0321/ats-scrapers (MIT, Copyright (c) 2026 Kalil Bouzigues; licence text in `jf/vendor/ats_scrapers/LICENSE`). Per that folder's `SOURCES.md`, the rows were partly found through the CC BY 4.0 dataset latmay/ats-career-page-urls (Hugging Face, Nov 2026 snapshot) and the Common Crawl URL index (terms of use at commoncrawl.org); both are credited here. The lists are candidates only: a firm is added only after its own live job list returns a job.

## Data packs from public classifications (`packs/esco_roles.json`, `packs/onet_activities.json`)

Built by `devtools/build_esco_pack.py` from files kept outside the repository; read only through `jf/esco_roles.py`. Each pack carries its own source, version, fetch date, licence, attribution and a "modified" line, and `tests/test_esco_roles.py` fails if one is missing.

| File | Source | Licence | Date read | Changed |
|---|---|---|---|---|
| `packs/esco_roles.json` | ESCO classification v1.2.1, European Commission (public ESCO web service, https://ec.europa.eu/esco/api; terms: https://esco.ec.europa.eu/en/about-esco/faq) | Commission reuse policy, Decision 2011/833/EU: free reuse for any purpose; the use must be acknowledged ("This service uses the ESCO classification of the European Commission.") and any modified version marked as such | 25 Nov 2026 | English labels only: preferred label, alternative labels (synonyms), ISCO code; linked to O*NET by exact title |
| `packs/onet_activities.json` | O*NET 31.0 Database, U.S. Department of Labor, Employment and Training Administration (USDOL/ETA), https://www.onetcenter.org/database.html (licence page https://www.onetcenter.org/license_db.html) | CC BY 4.0: credit the database and USDOL/ETA, link the licence, say where changes were made ("O*NET(R) is a trademark of USDOL/ETA"; USDOL/ETA has not approved the changes) | 25 Nov 2026 | Reduced to the twelve detailed work activities most often linked to each linked occupation's tasks |
| `packs/occupation_neighbours.json` | ESCO classification v1.2.1 (occupation-skill links, public ESCO web service search, full concepts) and O*NET 31.0 Database (`Related Occupations.txt`, `Job Zones.txt`; zip `db_31_0_text.zip`, SHA-256 6883548adf5fde64cf6f801b35d15519c9225f2732c3cab0e281c652d16b23a9) | ESCO: Commission reuse policy (acknowledge, mark modified); O*NET: CC BY 4.0 (credit line in the pack, `onet_attribution`) | 30 Nov 2026 | Built by `devtools/build_role_neighbours.py` (fetch: `devtools/fetch_esco_skills.py`): per ESCO occupation, its skills as indexes, its O*NET Job Zone where an exact-title O*NET link exists, and its best neighbours by shared ESCO skills with an O*NET related-occupation bonus; codes and counts only, no names. Read only through `jf/role_ideas.py` (move ideas, FABLE-CV F1) |
| `packs/esco_skills.json` | ESCO classification v1.2.1 (skills, public ESCO web service search, full concepts) | Commission reuse policy (acknowledge, mark modified) | 30 Nov 2026 | Only the preferred label of each skill an occupation uses, in en, da, de, es, fi, fr, it, nl, nb, pl, pt, sv. Read only through `jf/role_ideas.py` |
| `packs/countries/_nuts.json` | Eurostat, from its NUTS pages: the NUTS 2024 classification (`NUTS2021-NUTS2024.xlsx`, https://ec.europa.eu/eurostat/documents/345175/629341/NUTS2021-NUTS2024.xlsx), the NUTS 2027 classification (`NUTS2024-NUTS2027.xlsx`, https://ec.europa.eu/eurostat/documents/d/nuts/nuts2024-nuts2027-1) and the LAU 2024 to NUTS 2024 correspondence (`EU-27-LAU-2024-NUTS-2024.xlsx`, https://ec.europa.eu/eurostat/documents/345175/501971/EU-27-LAU-2024-NUTS-2024.xlsx); SHA-256 of each in the pack. The GISCO download (`NUTS_AT_*.csv`) is not used: GISCO's own download terms exclude commercial use | Eurostat copyright notice (Decision 2011/833/EU): commercial and non-commercial reuse of statistical data and metadata authorised with acknowledgement; credit line in the pack (`attribution`), shown by `jf/esco_roles.py` `attribution()` | 1 Dec 2026 | Built by `devtools/build_nuts_pack.py`: region codes (2024 and 2027, EU plus EFTA and candidate countries) with their Latin names, NUTS-3 codes that change one for one in 2027, and municipalities of at least 10,000 people with their NUTS-3 region (names folded; Greek pseudo-municipal communities left out). Read only through `jf/profile/countries.py` `nuts()` / `town_regions()` to place EURES adverts, which name regions, not towns (AZ-AUDIT 1.3) |
| `packs/ssyk_isco.json` | JobTech Taxonomy (Arbetsformedlingen), GraphQL `ssyk-level-4` related `isco-level-4`, https://taxonomy.api.jobtechdev.se/v1/taxonomy/graphql; saved answer SHA-256 be821697c69e7779a47d13eeba61fbe0c11c25f29e9ee132e27aaa2ab17139da | CC0 1.0 (open data) | 1 Dec 2026 | Reduced to SSYK 2012 code -> ISCO-08 unit groups; built by `devtools/build_lookup_packs.py`, read only by `devtools/crunch_lookups.py` |
| `packs/nuts_regions.json` | Eurostat GISCO NUTS name lists NUTS_AT_2024/2021/2016/2013.csv, https://gisco-services.ec.europa.eu/distribution/v2/nuts/csv/ (SHA-256: 2024 2dab51394b7dc50eb18eb2ec37c5a69993a1b955af8d203d19e899581c4d9ee1, 2021 a44b9d59972afa9e827371623b8375a9cb3eef07606e86ffe98d8941491ad22c, 2016 eb2ebbe550d08702d623d2454bfaa6e4e9f976f6bd1ad89a4e6d7ccbfa436cd2, 2013 de8d636e80d0a41ea70afff2153ade0e1260131a614243e96041a219d02db963) | CC BY 4.0, Eurostat reuse policy (Decision 2011/833/EU); (c) European Union, Eurostat/GISCO | 1 Dec 2026 | Reduced to code -> Latin-script name; newest classification names a code |
| `packs/advert_language_words.json` | Own derived single-word frequencies: the benchmark advert bank (adverts that state a language), Tatoeba sentences https://downloads.tatoeba.org/exports/per_language/ (files dan nob nno fin por ces bul hrv ell est gle hun isl lvs lit mlt ron slk slv, export of 1 Dec 2026; SHA-256 first 16 hex: *bul b858b06ef9d2a99d; *ces 38fab08c5ef2bdc4; *dan 79f4623eb38b69a1; *ell 70d8d727dbb8df15; *est 4913a7add4ea20fa; *fin bab52be1fb6e17d8; *gle 0f748fb6294fca89; *hrv 23a9521901077363; *hun d0d71779771cad5a; *isl 607e1bf179979866; *lit ecab9ddb5adcb287; *lvs e07f188de1d7efee; *mlt 901e5e3adb740cdf; *nno d8d95d5dd1e35fa8; *nob a568b98d6cc8a145; *por 3713901c2ed5b60e; *ron 4e1f44df042a7898; *slk 411617d8c232e4da; *slv e6a063cf17e78b02), and the ESCO v1.2.1 labels already in `packs/esco_skills.json` (da, fi, nb, pt) | no advert or sentence text kept, word counts only; Tatoeba sentences are CC BY 2.0 FR (https://creativecommons.org/licenses/by/2.0/fr/; attribution: Tatoeba contributors, https://tatoeba.org; changes: sentences reduced to word counts); ESCO: Commission reuse policy (this uses the ESCO classification of the European Commission; modified) | 1 Dec 2026 | Built by `devtools/build_lookup_packs.py lang <bank> <tatoeba folder>`; 26 languages, held-out table inside the pack |

All credit lines are in the packs (`attribution`, `esco_attribution`, `onet_attribution`) and are shown by `jf/esco_roles.py` `attribution()` (Settings > Your data > Credits); the About page must print them before the packs feed a screen.

## Dependencies (installed by `pip`, not copied)

Licences below are from the packages' public pages as remembered when this file was written. They are not yet confirmed
against each package's own licence file: do that before a release (P7).

| Package | Used for | Licence (to confirm) |
|---|---|---|
| requests | web requests to job feeds | Apache-2.0 |
| curl-cffi | a browser-like connection, used only after a source answered 403/406 (D-33, jf/sources/impersonation.py). Licence read from the package's own LICENSE file (18 Nov 2026): MIT, "Copyright (c) 2022 curl_cffi developers" and "Copyright (c) 2018 multippt"; https://github.com/lexiforest/curl_cffi | MIT |
| beautifulsoup4 | reading career pages as a tree, for the employer readers copied from ats-scrapers that need it (Jobvite and others). Licence read from the package's own LICENSE file (25 Nov 2026): MIT, "Copyright (c) Leonard Richardson"; https://www.crummy.com/software/BeautifulSoup/ | MIT |
| soupsieve | the CSS selector engine beautifulsoup4 uses. Licence read from the package's own LICENSE.md (25 Nov 2026): MIT, "Copyright (c) 2018 - 2026 Isaac Muse"; https://github.com/facelessuser/soupsieve | MIT |
| cryptography | the AES-CBC decryption step of the Moka reader (ats-scrapers), imported inside the function only when a Moka list is encrypted. Licence read from the package's own metadata (25 Nov 2026): "Apache-2.0 OR BSD-3-Clause"; https://github.com/pyca/cryptography | Apache-2.0 OR BSD-3-Clause |
| pypdf | reading a CV in PDF form | BSD-3-Clause |
| reportlab | rendering the selected CV as a searchable PDF | BSD-3-Clause, confirmed against the ReportLab 5.1.3 wheel's LICENSE file |
| playwright | reading JavaScript-only career pages through the installed browser (optional) | Apache-2.0 |
| openai | one client for OpenAI and every OpenAI-compatible address (OpenRouter, Gemini, Ollama, LM Studio, any URL) through `base_url`; used only in `jf/ai_providers.py` (openai-python, https://github.com/openai/openai-python) | Apache-2.0, confirmed 18 Nov 2026 against the project's own LICENSE file ("Copyright 2026 OpenAI"; no NOTICE file) |
| anthropic | Claude, through Anthropic's own SDK; used only in `jf/ai_providers.py` (anthropic-sdk-python, https://github.com/anthropics/anthropic-sdk-python) | Apache-2.0, confirmed 18 Nov 2026 against the project's own LICENSE file ("Copyright 2023 Anthropic, PBC."; no NOTICE file). The borrow list had said MIT: the LICENSE file says Apache-2.0 |
| genai-prices | the "about how much will this cost" line before a cloud AI task (https://github.com/pydantic/genai-prices); its prices are estimates | MIT, confirmed 18 Nov 2026 against the project's own LICENSE file ("Copyright (c) Pydantic Services Inc. 2025 to present") |
| imap-tools | reading mail over IMAP, read-only: connection, search, fetch, message parser; used only in `jf/mail/imap.py` and `jf/mail/gmail.py` (imap_tools, https://github.com/ikvk/imap_tools) | Apache-2.0, confirmed 18 Nov 2026 against the installed package's own LICENSE file (full Apache 2.0 text, author Vladimir Kaukin; no NOTICE file) |
| keyring | Windows Credential Manager for API keys and app passwords; used only in `jf/secrets_store.py` (https://github.com/jaraco/keyring) | MIT, confirmed 18 Nov 2026 against the package's own LICENSE file ("Copyright (c) 2025 <copyright holders>", as shipped) |
| msal | Microsoft sign-in by device code for Outlook / Microsoft 365 mail; used only in `jf/mail/oauth_device.py` (https://github.com/AzureAD/microsoft-authentication-library-for-python) | MIT, confirmed 18 Nov 2026 against the package's own LICENSE file ("Copyright (c) Microsoft Corporation") |
| msal-extensions | the Windows-encrypted (DPAPI) cache that keeps the Microsoft sign-in token; used only in `jf/mail/oauth_device.py` (https://github.com/AzureAD/microsoft-authentication-extensions-for-python) | MIT, confirmed 18 Nov 2026 against the package's own LICENSE file ("Copyright (c) Microsoft Corporation. All rights reserved.") |
| (installed along with the four above) PyJWT, cryptography, requests, jaraco.classes / .context / .functools, more-itertools, pywin32-ctypes, certifi, idna, urllib3, charset-normalizer, cffi, pycparser | needed by msal, keyring and requests | MIT, BSD, Apache-2.0 or dual (per their metadata; own LICENSE files not yet read: do that before a release) |

## Programs the installer fetches (not part of Job Finder's files)

| What | Pinned version | Source | Licence |
|---|---|---|---|
| Python (Install.bat and the wizard, through winget, per user) | 3.12.10 | python.org, winget id Python.Python.3.12 | Python Software Foundation licence |
| Ollama (the wizard's "Install it for me", through winget, per user, about 3.4 GB on disk) | 0.40.18 | https://github.com/ollama/ollama/releases/download/v0.40.18/OllamaSetup.exe, winget id Ollama.Ollama | MIT |
| A Chromium browser (only if none is found; Google Chrome through winget, latest, not pinned because winget keeps only the latest) | latest | winget id Google.Chrome | Google's own terms; Edge ships with Windows and needs no install |

## Ideas only (no code copied)

Projects read for ideas, with the licence that stops us copying them, are named in the planning notes (INVENTORY-1 to INVENTORY-4).
