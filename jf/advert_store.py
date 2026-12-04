"""ADVERT-STORE-01 part 1: the local advert store. One SQLite file, adverts.db, in the profile folder, written through this module only.

What it holds, in plain words
  * adverts      one row per advert, with a surrogate `advert_id` (the Job Finder `key` that jf.core.dedupe() gives is not an identity: it depends on the
                 place and on which other adverts were in the same batch; the latest one is kept in `key`, so joins with history.json and marks.json
                 are exact). The columns carry the connector standard's names (docs/CONNECTOR-STANDARD.md, from
                 schema.org JobPosting) plus Job Finder's own fields; anything else the advert carried is kept as JSON in `extra`, so nothing is lost.
  * advert_refs  how an advert is found again, in this order: 'id' (source family|source id), 'url' (canonical address), 'key' (every Job Finder key it
                 has had). A paid file and a search that read the same advert reach one row whichever is written first; a key counts only when the row
                 has no different id from the same source family (two openings swap the bare key between runs and stay two rows); two adverts of one
                 run are never merged.
  * runs         one row per search (or per import of the older JSON files).
  * imported     the older JSON files already read (name, size, time): an unchanged file is not parsed again, so a search costs one directory listing.
  * sightings    one row per advert, per run, per source, per search name: the history the later rows (reposts, search health, hiring surges,
                 learning) read.
A field the advert does not have is NULL; nothing is guessed (connector standard rule).

  * results, result_jobs  (part 2) the newest RESULTS_KEPT searches exactly as last_results.json has them, one row per job in the file's order.
The screens and reports read the last search through last_results(), last_jobs() and last_job(key) (see "result sets" below): from the store when it
holds exactly the file on disk, else from the file as before, so no number changes. last_results.json is still written (the fallback, the benches);
the paid runs' own files (state/apify_run_<id>.json) are still read by the paid source itself. A failure here never breaks a search (save_run, save_results).

Best practice used (researched, adapted; no code copied)
  * SQLite write-ahead log, sqlite.org/wal.html : readers and writers do not block each other and there are fewer syncs;
    `PRAGMA journal_mode=WAL` stays in the file; with WAL, `synchronous=NORMAL` cannot corrupt the file (a power cut can lose the last commit
    only); WAL needs a local disk, which the profile folder is; the -wal and -shm files sit beside the .db (backup.py and Delete all my data
    know them).
  * Schema version in `PRAGMA user_version`, sqlite.org/pragma.html#pragma_user_version , with an ordered list of numbered
    migration steps, each run once inside a transaction (the pattern of Android Room and Firefox's places.sqlite).
  * UPSERT, sqlite.org/lang_upsert.html : `INSERT ... ON CONFLICT(advert_id) DO UPDATE` by the stable surrogate id, so writing the same run twice
    changes nothing.
  * `busy_timeout` so a reader and the search writer wait instead of failing, `foreign_keys=ON`, and one transaction per run with
    `executemany`, so twenty thousand adverts take seconds.
  * JobSpy (https://github.com/speedyapply/JobSpy, MIT), the best-known open-source job aggregator, gives each job a site-prefixed id (site + the
    board's own id) and leaves storage to the caller. The reference table takes the same idea (source family + source id).
BUILT because: the idea is small, stdlib `sqlite3` already does the work, JobSpy has no store to borrow, and no dependency is wanted. No borrow-register
entry. FTS5 (text search) was considered and is left out of part 1: nothing searches advert text yet.

Safety
  * A file NEWER than this program (user_version above SCHEMA_VERSION) is never written to and never downgraded: record_run says so in errors.log and
    stops. A file that is not a database is set aside as adverts.db.damaged-<time> (with its -wal and -shm) and a new one is started, as
    jf/cv/tailor.py does for answer_bank.db.
  * The older JSON files (never written, moved or tidied) are read before every search is written (import first, idempotent); an advert that cannot be
    stored is skipped and logged, never the whole run. A search whose save failed is therefore read from last_results.json by the next search.
Kind: local files only; no network, no paid call, no telemetry."""
import contextlib
import hashlib
import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path

from jf.core import canonical_url, errlog, paths, safefile, source_family

SCHEMA_VERSION = 2
RESULTS_KEPT = 1                  # part 2: the search the screens read, kept whole (adverts and sightings keep all history; measured: each set is about the size of last_results.json)
READ_BUSY_SECONDS = 2             # a screen waits at most this long for the store, then reads last_results.json as before
BUSY_SECONDS = 10                # how long a reader or the search waits for another writer before it gives up
PENDING_GLOB = "last_results.pending-*.json"     # a search kept next to the store when the store could not take it (see import_before_trial)
PAID_SUFFIX = " (Apify)"          # every paid source name ends so: linkedin_search.SOURCE, paid_actors.INDEED_SOURCE, GLASSDOOR_SOURCE and "<name> search (Apify)"
KINDS = ("search", "import-results", "import-paid")

# The connector standard's fields (snake_case) first, then Job Finder's own. All nullable.
STANDARD_COLUMNS = ("title", "hiring_organization", "job_location", "url", "apply_url", "description", "date_posted", "identifier", "address_country",
                    "in_language", "employment_type", "job_location_type", "base_salary", "valid_through", "occupational_category", "is_agency", "source")
OWN_COLUMNS = ("legacy_key", "market", "area", "country", "requirements", "sources", "also_listed_by", "esco_occupations", "esco_skills", "isco",
               "essentials", "real_requirements", "paid", "extra")
CONTENT = STANDARD_COLUMNS + OWN_COLUMNS
JSON_COLUMNS = ("base_salary", "sources", "also_listed_by", "esco_occupations", "esco_skills", "isco", "essentials", "real_requirements", "extra")
INTEGER_COLUMNS = ("is_agency", "paid")


# ------------------------------------------------------------------ the file ---

def db_path():
    """adverts.db in the profile, looked up at call time (a test sets JOBFINDER_PROFILE to a temporary folder)."""
    return paths.P("adverts.db")


def step_1(con):
    """Version 1: the tables and their indexes."""
    cols = ", ".join(f"{c} {'INTEGER' if c in INTEGER_COLUMNS else 'TEXT'}" for c in CONTENT)
    for sql in (
        f"CREATE TABLE IF NOT EXISTS adverts (advert_id INTEGER PRIMARY KEY, key TEXT NOT NULL, {cols}, first_seen TEXT, last_seen TEXT, last_run_id TEXT)",
        "CREATE TABLE IF NOT EXISTS advert_refs (kind TEXT NOT NULL, value TEXT NOT NULL, advert_id INTEGER NOT NULL REFERENCES adverts(advert_id), PRIMARY KEY (kind, value))",
        "CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, at TEXT NOT NULL, kind TEXT NOT NULL, adverts INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '')",
        "CREATE TABLE IF NOT EXISTS sightings (run_id TEXT NOT NULL REFERENCES runs(run_id), advert_id INTEGER NOT NULL REFERENCES adverts(advert_id), source TEXT NOT NULL, "
        "search TEXT NOT NULL DEFAULT '', seen_at TEXT NOT NULL, category TEXT, score REAL, PRIMARY KEY (run_id, advert_id, source, search))",
        "CREATE TABLE IF NOT EXISTS imported (file TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL, run_id TEXT NOT NULL DEFAULT '')",
        "CREATE INDEX IF NOT EXISTS adverts_key ON adverts(key)",
        "CREATE INDEX IF NOT EXISTS advert_refs_advert ON advert_refs(advert_id)",
        "CREATE INDEX IF NOT EXISTS sightings_advert ON sightings(advert_id)",
        "CREATE INDEX IF NOT EXISTS sightings_run ON sightings(run_id)",
        "CREATE INDEX IF NOT EXISTS sightings_source_seen ON sightings(source, seen_at)",
        "CREATE INDEX IF NOT EXISTS adverts_last_seen ON adverts(last_seen)",
        "CREATE INDEX IF NOT EXISTS adverts_first_seen ON adverts(first_seen)",
        "CREATE INDEX IF NOT EXISTS adverts_source ON adverts(source)",
    ):
        con.execute(sql)


def step_2(con):
    """Version 2 (part 2): the result sets. One `results` row per search that wrote last_results.json (a trial run too, marked trial = 1) holding the
    file's top level without its jobs (`meta`, key order kept), and one `result_jobs` row per job in the file's order, holding the job exactly as the
    file has it. The screens read these instead of parsing the large file; they are a copy of the file's text, so every number stays the same."""
    for sql in (
        "CREATE TABLE IF NOT EXISTS results (seq INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL UNIQUE, at TEXT NOT NULL, trial INTEGER NOT NULL DEFAULT 0, "
        "jobs INTEGER NOT NULL DEFAULT 0, meta TEXT NOT NULL, file_size INTEGER NOT NULL, file_mtime_ns INTEGER NOT NULL)",
        "CREATE TABLE IF NOT EXISTS result_jobs (run_id TEXT NOT NULL REFERENCES results(run_id) ON DELETE CASCADE, position INTEGER NOT NULL, key TEXT, "
        "advert_id INTEGER, job TEXT NOT NULL, PRIMARY KEY (run_id, position))",
        "CREATE INDEX IF NOT EXISTS result_jobs_key ON result_jobs(run_id, key)",
    ):
        con.execute(sql)


MIGRATIONS = [step_1, step_2]          # step n takes the file from version n-1 to n


def version(con):
    return con.execute("PRAGMA user_version").fetchone()[0]


def migrate(con):
    """Run every step from the file's user_version up to SCHEMA_VERSION, each once, in its own transaction, setting user_version after it.
    A file already at or above SCHEMA_VERSION is left alone (never downgraded). Another process may migrate at the same moment: the version is
    read again once this one holds the write lock."""
    for n in range(version(con), min(SCHEMA_VERSION, len(MIGRATIONS))):
        con.execute("BEGIN IMMEDIATE")
        try:
            if version(con) <= n:
                MIGRATIONS[n](con)
                con.execute(f"PRAGMA user_version = {n + 1}")
            con.execute("COMMIT")
        except BaseException:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise


def is_newer(con):
    """True when the file was made by a newer Job Finder: read it, never write it."""
    return version(con) > SCHEMA_VERSION


def _open(p):
    con = sqlite3.connect(str(p), timeout=BUSY_SECONDS, isolation_level=None)       # isolation_level None: this module says BEGIN and COMMIT itself
    try:
        con.execute(f"PRAGMA busy_timeout = {int(BUSY_SECONDS * 1000)}")
        con.row_factory = sqlite3.Row
        if is_newer(con):                     # a newer program's file: read only, so not even its journal mode is changed
            return con
        con.execute("PRAGMA journal_mode = WAL")
        con.execute("PRAGMA synchronous = NORMAL")
        con.execute("PRAGMA foreign_keys = ON")
        migrate(con)
    except BaseException:
        con.close()
        raise
    return con


def _damaged(e):
    text = str(e).lower()
    return isinstance(e, sqlite3.DatabaseError) and ("not a database" in text or "malformed" in text)


def _header_version(p):
    """user_version straight from the file header (bytes 60-63, big-endian; sqlite.org/fileformat.html), without SQLite reading the schema:
    a newer program's file can fail to open here ('malformed database schema') and must still be recognised. 0 when it is not a SQLite file."""
    try:
        with open(p, "rb") as f:
            head = f.read(100)
    except OSError:
        return 0
    return int.from_bytes(head[60:64], "big") if len(head) == 100 and head.startswith(b"SQLite format 3\x00") else 0


def _set_aside(p, e):
    """Move a file that is not a database (and any -wal / -shm beside it) to adverts.db.damaged-<time>, so a new store can start."""
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    aside, n = p.with_name(f"{p.name}.damaged-{stamp}"), 1
    while aside.exists():
        n += 1
        aside = p.with_name(f"{p.name}.damaged-{stamp}-{n}")
    try:
        p.replace(aside)
    except OSError:
        raise e
    moved = []
    for tail in ("-wal", "-shm"):
        side = p.with_name(p.name + tail)
        try:
            if side.exists():
                side.replace(aside.with_name(aside.name + tail))
                moved.append(tail)
        except OSError:
            # a sidecar that cannot move would sit beside the new empty file and SQLite could replay its frames into it: put everything back, change nothing
            for done in moved:
                try:
                    aside.with_name(aside.name + done).replace(p.with_name(p.name + done))
                except OSError:
                    pass
            try:
                aside.replace(p)
            except OSError:
                pass
            raise e
    errlog.warn("adverts.db could not be read", e, f"Set aside as {aside.name}; a new, empty advert store was started.")


def connect(path=None):
    """The store, open and migrated: WAL, synchronous NORMAL, busy_timeout 10 s, foreign keys on. The caller closes it (or use `store()`).
    A damaged file is set aside and a new one started."""
    p = Path(path) if path else db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        return _open(p)
    except sqlite3.DatabaseError as e:
        if not _damaged(e) or not p.exists() or _header_version(p) > SCHEMA_VERSION:
            raise                             # a newer program's file that this SQLite cannot read is never set aside or replaced
        _set_aside(p, e)
        return _open(p)


@contextlib.contextmanager
def store(path=None):
    """`with advert_store.store() as con:` opens the store and always closes it."""
    con = connect(path)
    try:
        yield con
    finally:
        con.close()


# --------------------------------------------------------------- reading a dict ---

def is_paid_source(name):
    """True for a paid source: its name ends ' (Apify)'. Handles the combined names dedupe makes ('A (Apify) + B')."""
    return any(part.strip().endswith(PAID_SUFFIX) for part in str(name or "").split(" + "))


def _text(x):
    if x is None or isinstance(x, bool):
        return None
    s = x if isinstance(x, str) else (str(x) if isinstance(x, (int, float)) else "")
    return s if s.strip() else None


def _first(v, *names):
    for n in names:
        t = _text(v.get(n))
        if t is not None:
            return t
    return None


def _plain(o):
    if isinstance(o, (set, frozenset)):
        return sorted(o, key=str)
    if callable(o):
        return None
    return str(o)


def _json(x):
    """JSON text of a value, or None for nothing (None, '', [], {})."""
    if x is None or x == "" or x == [] or x == {} or x == ():
        return None
    return json.dumps(x, ensure_ascii=False, default=_plain)


def _flag(x):
    return None if not isinstance(x, bool) else int(x)


# keys of the internal dict that have a column of their own (the rest, bar "_" keys and functions, go to `extra`). `remote` stays in extra too.
_USED = {"key", "title", "employer", "hiring_organization", "location", "job_location", "url", "apply_url", "description", "published", "date_posted",
         "source_id", "identifier", "country", "address_country", "language", "in_language", "employment_type", "base_salary", "salary",
         "valid_through", "occupational_category", "is_agency", "source", "legacy_key", "market", "area", "requirements", "sources", "also_listed_by",
         "esco_occupations", "esco_skills", "isco", "essentials", "real_requirements", "paid"}


def _paid(v, force=False):
    names = [r.get("source") for r in (v.get("sources") or []) if isinstance(r, dict)] + [v.get("source")]
    if not any(_text(n) for n in names):
        return 1 if force else None
    return 1 if force or any(is_paid_source(n) for n in names) else 0


def _country_code(v):
    c = _first(v, "address_country", "country")
    return c.strip().upper() if c and len(c.strip()) == 2 and c.strip().isalpha() else None


def advert_row(v, force_paid=False):
    """The columns of CONTENT for one advert dict, in order. Pure."""
    salary = v.get("base_salary") if v.get("base_salary") else v.get("salary")
    extra = {k: x for k, x in v.items() if isinstance(k, str) and not k.startswith("_") and k not in _USED and not callable(x)}
    got = {
        "title": _first(v, "title"), "hiring_organization": _first(v, "employer", "hiring_organization"), "job_location": _first(v, "location", "job_location"),
        "url": _first(v, "url"), "apply_url": _first(v, "apply_url"), "description": _first(v, "description"), "date_posted": _first(v, "published", "date_posted"),
        "identifier": _first(v, "source_id", "identifier"), "address_country": _country_code(v), "in_language": _first(v, "in_language", "language"),
        "employment_type": _first(v, "employment_type"), "job_location_type": "TELECOMMUTE" if v.get("remote") is True else _first(v, "job_location_type"),
        "base_salary": _json(salary) if isinstance(salary, (dict, list)) else None, "valid_through": _first(v, "valid_through"),
        "occupational_category": _first(v, "occupational_category"), "is_agency": _flag(v.get("is_agency")), "source": _first(v, "source"),
        "legacy_key": _first(v, "legacy_key"), "market": _first(v, "market"), "area": _first(v, "area"), "country": _first(v, "country"),
        "requirements": _first(v, "requirements"), "sources": _json(v.get("sources")), "also_listed_by": _json(v.get("also_listed_by")),
        "esco_occupations": _json(v.get("esco_occupations")), "esco_skills": _json(v.get("esco_skills")), "isco": _json(v.get("isco")),
        "essentials": _json(v.get("essentials")), "real_requirements": _json(v.get("real_requirements")), "paid": _paid(v, force_paid),
        "extra": _json(extra),
    }
    return [got[c] for c in CONTENT]


def _family(name):
    return source_family({"source": str(name or "")}) if _text(name) else ""


def refs_of(v):
    """[(kind, value)] this advert can be found by: 'id' = 'source family|source id', 'url' = canonical address; from the advert and every entry of its sources."""
    out, entries = [], [{"source": v.get("source"), "url": v.get("url"), "id": v.get("source_id")}]
    entries += [r for r in (v.get("sources") or []) if isinstance(r, dict)]
    for r in entries:
        sid, fam = _text(r.get("id")), _family(r.get("source"))
        if sid and fam:
            out.append(("id", f"{fam}|{sid}"))
        u = canonical_url(_text(r.get("url")) or "")
        if u and ("?" in u or "/" in u.split("?")[0].strip("/")):         # a bare host (a careers front page) names no advert
            out.append(("url", u))
    return list(dict.fromkeys(out))


def sightings_of(v):
    """[(source, search)] for one advert in one run. Each `found_by` entry 'LinkedIn search: <name>' is a source and a search name; an entry that cannot be
    split is kept whole as the search. With no found_by, one per source that listed it, with search ''."""
    fam = _family(v.get("source"))
    found = v.get("found_by") or []
    found = [found] if isinstance(found, str) else sorted((str(f) for f in found if _text(f)), key=str)
    out = []
    for f in found:
        src, sep, name = f.partition(": ")
        out.append((src.strip(), name.strip()) if sep and src.strip() else (fam, f))
    if not out:
        names = [str(r["source"]) for r in (v.get("sources") or []) if isinstance(r, dict) and _text(r.get("source"))] or ([str(v["source"])] if _text(v.get("source")) else [])
        out = [(n, "") for n in dict.fromkeys(names)] or [(fam, "")]
    return list(dict.fromkeys(out))


def _iso(when=None):
    if isinstance(when, datetime):
        return when.isoformat(timespec="seconds")
    if isinstance(when, str) and when.strip():
        try:
            return datetime.fromisoformat(when.strip()).isoformat(timespec="seconds")
        except ValueError:
            pass
    return datetime.now().isoformat(timespec="seconds")


# --------------------------------------------------------------------- writing ---

def _upsert_sql():
    names = ", ".join(("advert_id", "key") + CONTENT + ("first_seen", "last_seen", "last_run_id"))
    marks = ", ".join("?" * (len(CONTENT) + 5))
    newer = "excluded.last_seen >= adverts.last_seen"          # the newer run's content wins; a NULL never wipes a stored value; an older run (an import) never replaces newer content
    sets = [f"{c} = CASE WHEN {newer} THEN COALESCE(excluded.{c}, adverts.{c}) ELSE COALESCE(adverts.{c}, excluded.{c}) END" for c in CONTENT]
    sets += [f"key = CASE WHEN {newer} THEN excluded.key ELSE adverts.key END",
             "first_seen = MIN(adverts.first_seen, excluded.first_seen)", "last_seen = MAX(adverts.last_seen, excluded.last_seen)",
             f"last_run_id = CASE WHEN {newer} THEN excluded.last_run_id ELSE adverts.last_run_id END"]
    return f"INSERT INTO adverts ({names}) VALUES ({marks}) ON CONFLICT(advert_id) DO UPDATE SET {', '.join(sets)}"


_UPSERT = _upsert_sql()


def _conflicts(con, advert_id, ids, families):
    """True when the row has an id from a source family this advert also comes from, and this advert does not have that id (it has another, or none):
    two openings of one source."""
    for (value,) in con.execute("SELECT value FROM advert_refs WHERE advert_id = ? AND kind = 'id'", (advert_id,)):
        fam, _, sid = value.partition("|")
        if fam in families and sid not in ids.get(fam, ()):
            return True
    return False


def _resolve(con, key, refs, claimed, families=()):
    """The advert_id this advert already has, or None for a new row. Looked up through advert_refs in this order: every 'id' (source family|source id), then
    every 'url' (canonical address), then the Job Finder key last; the key counts only when the row has no different id from the same source family.
    A row that has an id from one of the advert's own source families but not this advert's id is another opening and is skipped, for a url as for a key.
    When several rows answer, the one that already has this advert's key is taken, else the lowest advert_id, so the answer never depends on the order of the refs. A row another advert of this run has taken is skipped (two adverts of one run are two adverts). The result does not depend on which was written
    first: a paid item read without a place and the search's own advert (placed) meet through their id or address."""
    ids = {}
    for kind, value in refs:
        if kind == "id":
            fam, _, sid = value.partition("|")
            ids.setdefault(fam, set()).add(sid)
    for kinds in (("id",), ("url",), ("key",)):
        hits = []
        for kind, value in [r for r in refs if r[0] in kinds] + ([("key", key)] if kinds == ("key",) else []):
            row = con.execute("SELECT advert_id FROM advert_refs WHERE kind = ? AND value = ?", (kind, value)).fetchone()
            if row and claimed.get(row[0], key) == key and (kind == "id" or not _conflicts(con, row[0], ids, families)):
                hits.append(row[0])
        if len(set(hits)) > 1:           # an advert that gains a second source reaches two rows: the one that already has its key, else the older row, whatever the order of the refs
            own = con.execute("SELECT advert_id FROM advert_refs WHERE kind = 'key' AND value = ?", (key,)).fetchone()
            if own and own[0] in hits:
                return own[0]
        if hits:
            return min(hits)
    return None


def _write_run(con, jobs, run_id, at, kind, note="", force_paid=False):
    """One transaction: the run, its adverts, their refs and sightings. The same run twice leaves the same rows. An advert that cannot be stored is
    skipped with a warning, never the whole run."""
    con.execute("BEGIN IMMEDIATE")
    try:
        refs, sights, claimed, by_key = [], [], {}, {}
        before = con.execute("SELECT COUNT(*) FROM adverts").fetchone()[0]
        con.execute("INSERT INTO runs (run_id, at, kind, adverts, note) VALUES (?, ?, ?, 0, ?) ON CONFLICT(run_id) DO UPDATE SET "
                    "at = excluded.at, kind = excluded.kind, note = excluded.note", (run_id, at, kind, note))
        for v in jobs:
            key = v.get("key") if isinstance(v, dict) else None
            if not isinstance(key, str) or not key:
                continue
            try:
                row, found = advert_row(v, force_paid), refs_of(v)
                families = {_family(r.get("source")) for r in [v] + [x for x in (v.get("sources") or []) if isinstance(x, dict)]} - {""}
                seen_by = [(src, search, _text(v.get("category")), _storable(v.get("score"))) for src, search in sightings_of(v)]
            except Exception as e:      # noqa: BLE001 - one odd advert must not lose the run
                errlog.warn("advert store: one advert", e, "That advert was skipped; the rest of the run was stored.")
                continue
            aid = by_key.get(key) or _resolve(con, key, found, claimed, families)
            cur = con.execute(_UPSERT, [aid, key] + row + [at, at, run_id])
            aid = aid or cur.lastrowid
            by_key[key] = aid
            claimed[aid] = key
            refs += [(k, value, aid) for k, value in found] + [("key", key, aid)]
            sights += [(run_id, aid, src, search, at, cat, score) for src, search, cat, score in seen_by]
        con.executemany("INSERT OR IGNORE INTO advert_refs (kind, value, advert_id) VALUES (?, ?, ?)", refs)       # a clash keeps the first owner
        con.executemany("INSERT INTO sightings (run_id, advert_id, source, search, seen_at, category, score) VALUES (?, ?, ?, ?, ?, ?, ?) "
                        "ON CONFLICT(run_id, advert_id, source, search) DO UPDATE SET seen_at = excluded.seen_at, category = excluded.category, score = excluded.score", sights)
        n = len(set(by_key.values()))
        con.execute("UPDATE runs SET adverts = ? WHERE run_id = ?", (n, run_id))
        after = con.execute("SELECT COUNT(*) FROM adverts").fetchone()[0]
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    return {"adverts": n, "new": after - before, "sightings": len({(a, src, search) for _, a, src, search, *_ in sights})}


def record_run(jobs, run_id, when=None, kind="search", note="", path=None):
    """Write one run into the store: first the older JSON files in the profile are read (import first, idempotent: a file already read is not parsed
    again), then every advert (first_seen kept, last_seen moved on, content from the newer run), its refs, the run row and the sightings, in one
    transaction. Idempotent. -> {adverts, new, sightings}; a store made by a newer program is not written to ({'refused': ...}). An explicit `path`
    (a test, a backup) reads no older files."""
    run_id = str(run_id)
    with store(path) as con:
        if is_newer(con):
            errlog.warn("advert store", None, f"adverts.db was made by a newer Job Finder (version {version(con)}, this one knows {SCHEMA_VERSION}); it was not written to.")
            return {"adverts": 0, "new": 0, "sightings": 0, "refused": "newer"}
        if path is None:
            try:
                _import(con, paths.profile_dir(), skip={run_id})
            except Exception as e:                # noqa: BLE001 - the older files are a bonus; this run is still written, and the next search reads them again
                errlog.warn("advert store import", e, "The older results could not be read into the advert store.")
        return _write_run(con, list(jobs), run_id, _iso(when), kind, note)


def save_run(jobs, run_id, when=None, kind="search", note=""):
    """The one call a search makes: record_run that can never break or stop the search. A failure is one plain line in errors.log."""
    try:
        return record_run(jobs, run_id, when=when, kind=kind, note=note)
    except Exception as e:                            # noqa: BLE001 - the JSON files stay the source; the store is only a copy
        errlog.warn("advert store", e, "The advert store could not be updated; the search results are saved as before.")
        return None


def import_before_trial():
    """A --no-history trial run replaces last_results.json but is no run of its own: it only reads the older files first (the same import a search makes), so a
    previous search whose save failed is not lost. Nothing is read or written when there is no earlier file. When the store cannot take the search now (locked past
    the wait, newer version, a fault), the file is kept as last_results.pending-<run id>.json next to the store and the next search writes it back. A fault is one
    plain line and never stops the search."""
    results = None
    try:
        results = paths.profile_dir() / "last_results.json"
        if not results.is_file():
            return None
        data = _read_json(results)
        if isinstance(data, dict) and data.get("trial") is True:
            return None                              # an earlier trial run's file is never imported: the store is not even opened
        with store() as con:
            if is_newer(con):
                errlog.warn("advert store", None, f"adverts.db was made by a newer Job Finder (version {version(con)}); the previous search was not imported.")
                got = None
            else:
                got = _import(con, paths.profile_dir())
        if got is None or got.get("failed"):
            _keep_pending(results, data)
        return got
    except Exception as e:                            # noqa: BLE001 - the JSON files stay the source; the store is only a copy
        errlog.warn("advert store import", e, "The older results could not be read into the advert store.")
        if results is not None:
            _keep_pending(results, None)
        return None


def _keep_pending(results, data):
    """Copy last_results.json to a pending file named after its run id (an existing copy of that run is left as it is). Never raises."""
    try:
        if data is None:
            data = _read_json(results)
        if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
            return
        run_id = "".join(c for c in str(data.get("run_id") or _file_time(results).strftime("%Y%m%d%H%M%S")) if c.isalnum() or c in "-_")
        raw = Path(results).read_bytes()
        target = results.with_name(f"last_results.pending-{run_id}-{hashlib.sha1(raw).hexdigest()[:8]}.json")     # the same file twice is one copy; two files of one run id are two
        if not target.exists():
            part = target.with_name(target.name + ".part")
            part.write_bytes(raw)
            os.replace(part, target)                    # whole or not there: a half-written copy is never taken for a kept search
            os.utime(target, (results.stat().st_atime, results.stat().st_mtime))
    except Exception as e:                            # noqa: BLE001
        errlog.warn("advert store", e, "The previous search could not be kept before the trial run replaced it.")


# --------------------------------------------------------------------- reading ---

def _decode(row):
    d = dict(row)
    for c in JSON_COLUMNS:
        if d.get(c):
            try:
                d[c] = json.loads(d[c])
            except ValueError:
                pass
    return d


@contextlib.contextmanager
def _use(con, path):
    if con is not None:
        yield con
    else:
        with store(path) as c:
            yield c


def _find(c, key):
    """advert_id of the advert that has this Job Finder key now, else the one that once had it (advert_refs 'key'); None when there is none."""
    row = c.execute("SELECT advert_id FROM adverts WHERE key = ? ORDER BY last_seen DESC, advert_id LIMIT 1", (key,)).fetchone() \
        or c.execute("SELECT advert_id FROM advert_refs WHERE kind = 'key' AND value = ?", (key,)).fetchone()
    return row[0] if row else None


def get(key, con=None, path=None):
    """One advert as a dict (JSON columns decoded), or None. `key` is its Job Finder key, the latest or an older one."""
    with _use(con, path) as c:
        aid = _find(c, key)
        row = c.execute("SELECT * FROM adverts WHERE advert_id = ?", (aid,)).fetchone() if aid is not None else None
    return _decode(row) if row else None


def count(con=None, path=None):
    with _use(con, path) as c:
        return c.execute("SELECT COUNT(*) FROM adverts").fetchone()[0]


def history(key, con=None, path=None):
    """The sightings of one advert in time order: [{run_id, source, search, seen_at, category, score, kind}]."""
    with _use(con, path) as c:
        aid = _find(c, key)
        rows = c.execute("SELECT s.run_id, s.source, s.search, s.seen_at, s.category, s.score, r.kind FROM sightings s JOIN runs r ON r.run_id = s.run_id "
                         "WHERE s.advert_id = ? ORDER BY s.seen_at, s.run_id, s.source, s.search", (aid,)).fetchall() if aid is not None else []
    return [dict(r) for r in rows]


def runs(con=None, path=None):
    """Every run, oldest first: [{run_id, at, kind, adverts, note}]."""
    with _use(con, path) as c:
        return [dict(r) for r in c.execute("SELECT run_id, at, kind, adverts, note FROM runs ORDER BY at, run_id").fetchall()]


# ------------------------------------------------------ result sets (part 2) ---
# The screens and reports read "the last search" through last_results(), last_jobs() and last_job(key). They read the store only when it holds
# exactly the file on disk: the search records the file's size and time in `imported` in the same transaction that writes the result set, from the
# very text it wrote. Any other case (no store yet, a store write that failed or was locked out, a stopped search, a file written by a walk or a
# test, a store from a newer or older program) reads last_results.json as before, through the Windows read retry. So no number can change.

RESULTS_NAME = "last_results.json"
_MISS = object()


def results_file():
    return paths.P(RESULTS_NAME)


def save_results(text, file=None):
    """After the search has written last_results.json: keep the same search as a result set and record the file's size and time, so the screens read
    it from the store. `text` is exactly what was written; nothing is recorded unless the file on disk has its size. The newest RESULTS_KEPT sets are
    kept. A fault is one plain line and never stops the search (the screens then read the file, as before). -> the run id, or None."""
    try:
        f = Path(file) if file else results_file()
        sig = _signature(f)
        if sig is None or safefile._retry(f.read_bytes) != text.encode("utf-8") or _signature(f) != sig:
            return None                   # the file is not this text (or changed while it was compared): the screens keep reading the file
        data = json.loads(text)
        run_id = str(data.get("run_id") or "") if isinstance(data, dict) else ""
        if not run_id or not isinstance(data.get("jobs"), list):
            return None
        if data.get("trial") is True and not db_path().is_file():
            return None                   # a trial run never makes the store (part 1); with none, the screens read the file
        with store() as con:
            if is_newer(con):
                errlog.warn("advert store", None, f"adverts.db was made by a newer Job Finder (version {version(con)}); the search was not kept in it.")
                return None
            _write_results(con, data, run_id, sig)
        return run_id
    except Exception as e:                            # noqa: BLE001 - the file stays the source the screens fall back to
        errlog.warn("advert store: keeping the search", e, "The screens read last_results.json instead.")
        return None


def _write_results(con, data, run_id, sig):
    """The result set and the size and time of the file it is (its own columns: the `imported` marks stay part 1's \"these adverts are in the history\")."""
    jobs, trial = data["jobs"], data.get("trial") is True
    meta = {k: (None if k == "jobs" else v) for k, v in data.items()}         # key order kept; the jobs are rows of their own
    con.execute("BEGIN IMMEDIATE")
    try:
        con.execute("DELETE FROM result_jobs WHERE run_id = ?", (run_id,))
        con.execute("DELETE FROM results WHERE run_id = ?", (run_id,))
        con.execute("INSERT INTO results (run_id, at, trial, jobs, meta, file_size, file_mtime_ns) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (run_id, _iso(), int(trial), len(jobs), json.dumps(meta, ensure_ascii=False), sig[0], sig[1]))
        rows = []
        for i, j in enumerate(jobs):
            key = j.get("key") if isinstance(j, dict) and isinstance(j.get("key"), str) else None
            aid = None if trial or key is None else _find(con, key)          # a trial run never touched the adverts: no link
            rows.append((run_id, i, key, aid, json.dumps(j, ensure_ascii=False)))
        con.executemany("INSERT INTO result_jobs (run_id, position, key, advert_id, job) VALUES (?, ?, ?, ?, ?)", rows)
        old = [r[0] for r in con.execute("SELECT run_id FROM results ORDER BY seq DESC LIMIT -1 OFFSET ?", (RESULTS_KEPT,))]
        con.executemany("DELETE FROM result_jobs WHERE run_id = ?", [(r,) for r in old])
        con.executemany("DELETE FROM results WHERE run_id = ?", [(r,) for r in old])
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise


def _read_con():
    """(a short-wait connection for a screen, None) or (None, why not): no store file (never created by a reader), a store of another version (never
    migrated by a reader), or one that cannot be opened now."""
    p = db_path()
    if not p.is_file():
        return None, "no store yet"
    con = None
    try:
        con = sqlite3.connect(p.resolve().as_uri() + "?mode=rw", uri=True, timeout=READ_BUSY_SECONDS, isolation_level=None)    # rw: never makes a file (Delete all my data may have just removed it)
        con.execute(f"PRAGMA busy_timeout = {int(READ_BUSY_SECONDS * 1000)}")
        v = version(con)
        if v == SCHEMA_VERSION:
            return con, None
        why = f"store of version {v}, this program reads {SCHEMA_VERSION}"
    except sqlite3.Error as e:
        why = f"store could not be opened ({type(e).__name__}: {e})"
    if con is not None:
        con.close()
    return None, why


def _from_store(f, what, key=None):
    """(value, None) from the result set that is exactly the file `f` now: what = 'all' (the whole payload), 'jobs' or 'job' (the first job with this
    key, or None). (_MISS, why) when the store does not hold it, so the caller reads the file."""
    con, why = _read_con()
    if con is None:
        return _MISS, why
    try:
        sig = _signature(f)
        if sig is None:
            return _MISS, "no file"
        con.execute("BEGIN")                  # one snapshot: the set, its jobs and its top level are read from the same commit
        row = con.execute("SELECT run_id, meta FROM results WHERE file_size = ? AND file_mtime_ns = ? ORDER BY seq DESC LIMIT 1", sig).fetchone()
        if not row:
            return _MISS, "the file is not the search the store kept (a failed or locked store write, a stopped search, or a file written by hand or a walk)"
        rid, meta = row
        if what == "job":
            hit = con.execute("SELECT job FROM result_jobs WHERE run_id = ? AND key = ? ORDER BY position LIMIT 1", (rid, key)).fetchone()
            return (json.loads(hit[0]) if hit else None), None
        jobs = json.loads("[" + ",".join(r[0] for r in con.execute("SELECT job FROM result_jobs WHERE run_id = ? ORDER BY position", (rid,))) + "]")     # one parse
        if what == "jobs":
            return jobs, None
        out = json.loads(meta)
        out["jobs"] = jobs
        return out, None
    except (sqlite3.Error, ValueError, TypeError) as e:
        return _MISS, f"store read failed ({type(e).__name__}: {e})"
    finally:
        if con.in_transaction:
            con.execute("ROLLBACK")
        con.close()


def reads_log():
    """state/advert_reads.log: one line each time a screen read last_results.json because the store did not hold it (Seat 37: see how often the store
    is stale). Its own file, so the Health page's error count is not changed by it."""
    return paths.P("state", "advert_reads.log")


def _read_file(f, why, what):
    """The file, as before. A read that fell back is logged (one line per read, with why), unless there is no file at all."""
    if why != "no file" and _signature(f) is not None:
        try:
            errlog.record(f"advert store: {what} read from last_results.json", None, why, to=reads_log())
        except Exception:                 # noqa: BLE001  # deliberate: a log line that cannot be written never stops the read it describes
            pass
    return json.loads(safefile._read_retry(f))


def last_results(file=None):
    """What json.loads(last_results.json) gives, from the store when it holds exactly that file. Raises as reading the file does: FileNotFoundError
    when there is none, ValueError when it is damaged."""
    f = Path(file) if file else results_file()
    got, why = _from_store(f, "all")
    return _read_file(f, why, "the last search") if got is _MISS else got


def last_results_or_none(file=None):
    """last_results(), or None when there is no file: what load_json(last_results.json, None) gives (a damaged file still raises ValueError)."""
    try:
        return last_results(file)
    except FileNotFoundError:
        return None


def last_jobs(file=None):
    """The jobs of the last search in the file's order: what last_results().get("jobs", []) gives. Raises as reading the file does."""
    f = Path(file) if file else results_file()
    got, why = _from_store(f, "jobs")
    return _read_file(f, why, "the jobs").get("jobs", []) if got is _MISS else got


def last_job(key, file=None):
    """The first job of the last search with this key, or None: one indexed row instead of the whole file. Raises as reading the file does."""
    f = Path(file) if file else results_file()
    got, why = _from_store(f, "job", key)
    if got is _MISS:
        return next((j for j in _read_file(f, why, "one job").get("jobs", []) if isinstance(j, dict) and j.get("key") == key), None)
    return got


# ------------------------------------------------------------- one-time import ---

def _read_json(p):
    """The parsed file, or None (with a plain warning) when it is missing or damaged. Opens for reading only."""
    try:
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        errlog.warn(f"advert store import: reading {Path(p).name}", e, "That file was skipped; the rest was imported.")
        return None


def _file_time(p):
    try:
        return datetime.fromtimestamp(Path(p).stat().st_mtime)
    except OSError:
        return datetime.now()


def _results_time(text, p):
    """last_results.json says 'when' as the page shows it ('26 November 2026, 12:00'); anything else falls back to the file's time."""
    for fmt in ("%d %B %Y, %H:%M",):
        try:
            return datetime.strptime(str(text).strip(), fmt)
        except ValueError:
            pass
    return _iso(text) if isinstance(text, str) and text.strip() and _parses_iso(text) else _file_time(p)


def _parses_iso(text):
    try:
        datetime.fromisoformat(text.strip())
        return True
    except ValueError:
        return False


def _storable(x):
    """A score SQLite can hold: a finite number that fits; anything else is stored as nothing, so one odd value never loses the whole run."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return x if (x == x and abs(x) < 1e15) else None


def _signature(p):
    try:
        st = Path(p).stat()
        return st.st_size, st.st_mtime_ns
    except OSError:
        return None


def _unchanged(con, name, sig):
    row = con.execute("SELECT size, mtime_ns FROM imported WHERE file = ?", (name,)).fetchone()
    return sig is not None and row is not None and (row[0], row[1]) == sig


def _mark(con, name, sig, run_id=""):
    if sig is not None:
        con.execute("INSERT INTO imported (file, size, mtime_ns, run_id) VALUES (?, ?, ?, ?) ON CONFLICT(file) DO UPDATE SET size = excluded.size, "
                    "mtime_ns = excluded.mtime_ns, run_id = excluded.run_id", (name, sig[0], sig[1], run_id))


def _import(con, profile, skip=()):
    """Read the older JSON files into the store: last_results.json and every state/apify_run_<id>.json. Idempotent and cheap: a paid file whose run is in
    `runs` is not opened (its name says so), and a file whose size and time are those recorded in `imported` is not parsed again, so a search with nothing
    new costs one directory listing and two SELECTs. A run already in the store is skipped; one bad file or advert never stops the rest; the files are
    opened for reading only. -> {runs, adverts, skipped, failed}."""
    out = {"runs": 0, "adverts": 0, "skipped": 0, "failed": 0}
    have = {r[0] for r in con.execute("SELECT run_id FROM runs")} | set(skip)

    def add(jobs, run_id, at, kind, note, paid=False):
        got = _write_run(con, jobs, run_id, _iso(at), kind, note, force_paid=paid)
        out["runs"] += 1
        out["adverts"] += got["adverts"]
        have.add(run_id)

    for pend in sorted(Path(profile).glob(PENDING_GLOB)):      # a search kept next to the store by a trial run that could not import it: written back now
        data = _read_json(pend)
        jobs = data.get("jobs") if isinstance(data, dict) else None
        if not isinstance(jobs, list):
            out["skipped"] += 1
            try:
                pend.replace(pend.with_name(pend.name + ".bad"))      # warned about once, not on every search; the glob no longer matches it
            except OSError:
                pass
            continue
        run_id = str(data.get("run_id") or "") or f"results-{_file_time(pend):%Y%m%d%H%M%S}"
        try:
            if run_id in have:
                out["skipped"] += 1
            else:
                add([j for j in jobs if isinstance(j, dict)], run_id, _results_time(data.get("when"), pend), "import-results", "read from a kept copy of last_results.json")
            pend.unlink()
        except Exception as e:      # noqa: BLE001 - the copy stays and is tried again by the next search
            errlog.warn("advert store import: a kept search", e, "It stays next to the store and is tried again by the next search.")
            out["failed"] += 1

    results = Path(profile) / "last_results.json"
    sig = _signature(results) if results.is_file() else None
    if sig is not None and not _unchanged(con, results.name, sig):
        data = _read_json(results)
        jobs = data.get("jobs") if isinstance(data, dict) else None
        if isinstance(data, dict) and data.get("trial") is True:
            out["skipped"] += 1                   # a trial run (--no-history) leaves the store alone
            _mark(con, results.name, sig)
        elif isinstance(jobs, list):
            run_id = str(data.get("run_id") or "") or f"results-{_file_time(results):%Y%m%d%H%M%S}"
            if run_id in have:
                out["skipped"] += 1
                if run_id not in skip:
                    _mark(con, results.name, sig, run_id)
            else:
                try:
                    add([j for j in jobs if isinstance(j, dict)], run_id, _results_time(data.get("when"), results), "import-results", "read from last_results.json")
                    _mark(con, results.name, sig, run_id)
                except Exception as e:      # noqa: BLE001 - the paid files after it are still read; the file is read again by the next search while it is unchanged
                    errlog.warn("advert store import: last_results.json", e, "That file was skipped; the rest was imported.")
                    out["skipped"] += 1
                    out["failed"] += 1
        else:
            if data is not None:
                errlog.warn("advert store import: last_results.json", None, "It has no list of jobs; it was skipped.")
            out["skipped"] += 1
            _mark(con, results.name, sig)           # a damaged file is warned about once, not on every search
    state = Path(profile) / "state"
    paid_files = [p for p in sorted(state.glob("apify_run_*.json")) if p.stem[len("apify_run_"):] not in have] if state.is_dir() else []
    todo = [(p, _signature(p)) for p in paid_files]
    todo = [(p, sg) for p, sg in todo if not _unchanged(con, p.name, sg)]
    if todo:
        from jf import linkedin_search
        from jf.core import dedupe
        from jf.profile.countries import advert_country_codes
        log = _read_json(state / "apify_log.json") if (state / "apify_log.json").is_file() else None
        logged = [r for r in (log.get("runs") if isinstance(log, dict) and isinstance(log.get("runs"), list) else []) if isinstance(r, dict)]
        when_of = {str(r.get("run_id")): r.get("when") for r in logged}
        not_his = {str(r.get("run_id")) for r in logged if not linkedin_search.own_run(r)}   # Health 4c: a bench or test run is not his
        for p, sg in todo:
            run_id = p.stem[len("apify_run_"):]
            if run_id in not_his:
                _mark(con, p.name, sg)          # left out once, not opened again on every start
                continue
            data = _read_json(p)
            items = data.get("items") if isinstance(data, dict) else None
            if not isinstance(items, list):
                out["skipped"] += 1
                if data is not None:
                    errlog.warn(f"advert store import: {p.name}", None, "It has no list of items; it was skipped.")
                _mark(con, p.name, sg)
                continue
            vacancies = []
            for it in items:
                try:
                    vacancy = linkedin_search.item_to_vacancy(it)
                    vacancy["_location_countries"] = sorted(advert_country_codes(vacancy))
                    vacancies.append(vacancy)
                except Exception as e:          # noqa: BLE001 - one odd item must not lose the run
                    errlog.warn(f"advert store import: an item in {p.name}", e, "That item was skipped.")
            try:
                add(dedupe(vacancies), run_id, _results_time(when_of.get(run_id), p), "import-paid", f"read from {p.name}", paid=True)
                _mark(con, p.name, sg, run_id)
            except Exception as e:              # noqa: BLE001 - one odd file must not stop the files after it
                errlog.warn(f"advert store import: {p.name}", e, "That file was skipped; the rest was imported.")
                out["skipped"] += 1
                out["failed"] += 1
    return out


def import_existing(profile=None, path=None):
    """Read last_results.json and every state/apify_run_<id>.json of the profile into the store (a run already in the store, or a file unchanged since it was
    read, is skipped, so a second call adds nothing). Reads the JSON files only: never writes or moves them (a kept copy of a search, last_results.pending-*.json, is removed once it is in the store). A missing or damaged file is skipped with a warning.
    -> {runs, adverts, skipped}."""
    if path is None and profile is not None:
        path = Path(profile) / "adverts.db"
    with store(path) as con:
        if is_newer(con):
            errlog.warn("advert store", None, f"adverts.db was made by a newer Job Finder (version {version(con)}); nothing was imported.")
            return {"runs": 0, "adverts": 0, "skipped": 0, "refused": "newer"}
        return _import(con, Path(profile) if profile is not None else paths.profile_dir())
