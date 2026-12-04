"""Personal Job Finder - a local executive job search.

    sources (jf/sources.py, jf/sources/ats/__init__.py, jf/linkedin.py)  ->  common format + de-duplication (jf/core.py)
    ->  one matching engine using your CV (jf/matching.py)  ->  report.html, results.csv (jf/web/page.py)

What to look for is in config.json; employer preferences are in employers.json. Nothing leaves this PC
except the search requests to the job sources.

Options:  --report-only redraw report.html from the last search (no searching)
          --no-ai       skip the local AI reading
          --no-history  do not update history.json or the discovered-employer list (for test runs)
"""
import os
import re
import sys

if __name__ == "__main__" and "--scheduled" in sys.argv:   # no window (pythonw): the log is opened before anything can fail
    from jf.core import startlog
    startlog.start()

import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from jf import advert_identity, advert_store, linkedin, linkedin_search, recruiters, sources, source_rows
from jf.sources import ats
from jf.core import failures
from jf.core import paths
from jf.core.text import unaccent
from jf.matching import learning
from jf.tracker import marks as marks_store
from jf.web import page as report
from jf import role_aliases as _role_aliases
from jf import named_runs as _named_runs
from jf.core import NotConfigured, add_detail, canonical_url, dedupe, employer_key, flag_possible_duplicates, load_json, merge_late, say, short_err
from jf.profile.state import load_state, save_state
from jf.profile.geo import Geo, REMOTE_OUTSIDE, remote_only
from jf.matching import Matcher, list_order, read_cv

# the profile is fixed for the life of this process (JOBFINDER_PROFILE, profile.txt or the legacy rule: jf/core/paths.py), so these are read once at start-up;
# tests that need another folder patch the constants or set JOBFINDER_PROFILE before importing
HISTORY_FILE = paths.P("history.json")
STATS_FILE = paths.P("last_run.json")
DISCOVERED_FILE = paths.P("employers_discovered.json")
RESULTS_FILE = paths.P("last_results.json")

# name shown in the report, config.json section, connector
SOURCES = [("LinkedIn (imported by you)", "linkedin", linkedin.linkedin_alerts),
           # saved results of runs you started yourself with the dashboard (Search everything / check cost); a normal search never spends money
           ("LinkedIn search results (Apify)", "linkedin_search", linkedin_search.apify_results),
           ("Arbetsförmedlingen (Sweden)", "jobtech", sources.jobtech),
           # (the first entry above also reads saved LinkedIn pages and pasted links from the import folder)
           ("Swedish job boards via JobTech Links", "joblinks", sources.joblinks),
           ("Workable job search (all employers on Workable)", "workable_search", sources.workable_search),
           ("SmartRecruiters job search (all employers on SmartRecruiters)", "smartrecruiters_search",
            sources.smartrecruiters_search),
           ("Arbeitnow (aggregator)", "arbeitnow", sources.arbeitnow),
           ("EURES (European Labour Authority)", "eures", sources.eures),
           ("Official job feeds", "official_feeds", sources.official_feeds),
           ("Job-board RSS feeds", "rss_feeds", sources.rss_feeds),
           ("Reed (UK, optional)", "reed", sources.reed),
           ("Adzuna (UK, optional)", "adzuna", sources.adzuna),
           ("Jooble (optional)", "jooble", sources.jooble),
           # recruitment and executive-search firms in recruiters.json (their own vacancy pages and job feeds)
           ("Recruiters and executive search", "recruiters", recruiters.recruiter_jobs),
           # everything above searches the market; this last one is the optional employer watch list
           ("Employer career sites (optional watch list)", "career_sites", sources.career_sites)]


def write_atomic(path, text):
    """Write a file via a temporary file, so a search stopped half-way cannot leave half a file (--report-only and
    the dashboard read last_results.json)."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


# the owner, 17 Nov 2026: "older than 3 months is not relevant", then "postings older than a month are not relevant either"
MAX_ADVERT_AGE_DAYS = 30   # an advert published longer ago is rejected at the search (a job you marked is kept)
HISTORY_DAYS = 90          # history.json forgets a job no search has seen for this long (was 365)


OPEN_PAGE_MAX_DAYS = 180        # a job still listed on the employer's own page is kept up to this age (AZ-AUDIT 1.4); older ones are standing posts
# standing posts on employer pages that are no single job: open or speculative applications and talent pools, in the pack languages, singular and
# plural. Matched on the title folded by unaccent (accents gone; ø and æ stay, so they are spelt out). Opus review 2 of MATCH-TRUST2, item 2.
EVERGREEN = re.compile(r"(?i)\b(?:(?:open|general|speculative|spontaneous|unsolicited) applications?|talent (?:pool|community|network)s?|"
                       r"initiativbewerbung(?:en)?|spontanbewerbung(?:en)?|spontanansokan|spontanansokningar|oppen ansokan|intresseanmalan|"   # de, sv
                       r"apen s[oø]knad(?:er)?|spontans[oø]knad(?:er)?|"                                                                      # no
                       r"uopfordret ans[oø]gning|uopfordrede ans[oø]gninger|spontan ans[oø]gning(?:er)?|aben ans[oø]gning(?:er)?|"            # da
                       r"avoin (?:tyo)?hakemus|avoimet (?:tyo)?hakemukset|"                                                                   # fi
                       r"candidatures? spontanees?|candidatures? libres?|candidaturas? espontaneas?|autocandidatura|"                          # fr, es, pt
                       r"candidatur[ae] spontane[ae]|open sollicitaties?|aplikacja spontaniczna)\b")                                          # it, nl, pl


def evergreen(title):
    """True for a standing post that is no single job ('Open applications', 'Åpen søknad', 'Candidatura espontânea')."""
    return bool(EVERGREEN.search(unaccent(str(title or ""))))


def too_old(v, today, days=MAX_ADVERT_AGE_DAYS):
    """True when the advert was published more than `days` ago. An advert without a date is not judged by age. An advert read from the employer's
    own job page (v["employer_page"]: jf/sources/ats read_all, SmartRecruiters, Workable) is open there today, and its date is when it was first
    posted, not a sign that it is stale (owner decision, 1 Dec 2026, AZ-AUDIT 1.4): it is judged against OPEN_PAGE_MAX_DAYS instead. A standing
    "open application" or talent-pool post is never a job of its own and keeps the normal rule (Opus review 1 of MATCH-TRUST2: such posts stay for years)."""
    if v.get("employer_page") and not evergreen(v.get("title")):
        days = max(days, OPEN_PAGE_MAX_DAYS)
    try:
        return (today - datetime.strptime(str(v.get("published") or "")[:10], "%Y-%m-%d").date()).days > days
    except ValueError:
        return False


def deadline_passed(value, now):
    """Only treat a known deadline as expired. A date alone includes its last day."""
    stamp = str(value or "").strip()
    if not stamp:
        return False
    try:
        until = datetime.fromisoformat(stamp)
    except ValueError:
        return False
    if until.tzinfo is None or len(stamp) == 10:
        return until.date() < now.date()
    return until < now.astimezone(until.tzinfo)


def started_ago(seconds):
    """'just now' under a minute, else 'N min ago' (for the busy message)."""
    mins = int(max(0, seconds) // 60)
    return "just now" if mins < 1 else f"{mins} min ago"


def load_history():
    """history.json: {key: {first_seen, last_seen, title, employer, url}}. Older files (key: date) are upgraded."""
    h = load_json(HISTORY_FILE, {})
    return {k: (v if isinstance(v, dict) else {"first_seen": v, "last_seen": v}) for k, v in h.items()}


def legacy(history, v):
    """An entry written by an early version under the title+employer key. Only entries from those versions count
    (they have no 'location'): today's entries live under the new key, and matching them by title+employer alone
    would make a new posting with the same title in another city, or a re-posting, look already seen."""
    h = history.get(v["legacy_key"])
    return h if h is not None and "location" not in h else None


def mark_new(kept, history, today=None, days=None):
    """'fresh': history has never seen it (first found by THIS search) - used for the local AI and the search statistics.
    'new': first found within the last `days` days (dashboard.new_for_days, default 7) - what the dashboard shows under
    New matches. Before 16 Nov 2026 'new' meant 'fresh', so a second search on the same day moved every job you had
    not looked at yet out of New matches into the seen-before tab. History is looked up under today's key or under the
    title+employer key that earlier versions used, so history written before the identity change still counts."""
    today = today or datetime.now().strftime("%Y-%m-%d")
    cutoff = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=7 if days is None else days)).strftime("%Y-%m-%d")
    for v in kept:
        h = history.get(v["key"]) or legacy(history, v)
        v["fresh"] = h is None
        v["new"] = h is None or (h.get("first_seen") or "") >= cutoff     # first found exactly `days` days ago still counts
        v["first_seen"] = (h or {}).get("first_seen") or today


def update_history(history, kept, today):
    """Add this run's vacancies to history. Existing entries are only ever extended (last_seen), and an
    entry found under the old key keeps its original first_seen date. Nothing is removed here."""
    for v in kept:
        old = history.get(v["key"]) or legacy(history, v) or {}
        h = history.setdefault(v["key"], {"first_seen": old.get("first_seen", today)})
        h.update(last_seen=today, title=v["title"], employer=v["employer"], url=v["url"], location=v["location"])
    return history


def carried_again(jobs, history=None, today=None, new_days=None):
    """Jobs of an earlier search shown again by this one (the kept list, or the free jobs a paid-only search carries): none is 'fresh' (it was found before) and
    `new` is read again against today's history, as a search does, so a job first found weeks ago does not count under New matches."""
    now = datetime.now().astimezone()
    jobs = [v for v in jobs if not v.get("closed") and not deadline_passed(v.get("application_deadline"), now)]
    if history is not None:
        # review of 1 Dec, LOW 6: the kept list carried the `new` flags of the search that made it, so after several searches that read nothing a
        # job first found weeks ago still counted under New matches. Read them again against today's history, as a search does.
        old = {id(j): (j.get("new"), j.get("first_seen")) for j in jobs}
        mark_new([j for j in jobs if j.get("key")], history, today=today, days=new_days)
        for j in jobs:
            if j.get("fresh"):                              # history does not know it (moved, or a trial run): keep what the list said
                j["new"], j["first_seen"] = old[id(j)]
    for j in jobs:
        j["fresh"] = False                                  # found before, by the search that made the list
        if j.get("earlier"):
            j["new"] = False                                # AZ-6.F2: a repost of a job you decided on is never a new match
    return jobs


def keep_last_good(found, statuses, stats, when, history=None, today=None, new_days=None):
    """AZ-6.F5, F6: when this search read nothing at all (no source answered, or every source answered with no advert) and found no job, the previous
    list is kept: -> that list ({jobs, history, near_misses}) with every job no longer 'fresh' (it was found before), and stats['kept_from'] =
    {when, run_id, why: 'down' | 'empty', this_search}; else None. A search that read adverts and kept none (say, after a change to what you look for)
    is a real empty list and replaces the old one. A chain of such searches keeps the date of the last search that did read adverts."""
    from jf.core import failures
    down = failures.search_down(statuses)
    if found or not (down or not stats.get("retrieved")):
        return None
    try:
        prev = advert_store.last_results_or_none(RESULTS_FILE)
    except (OSError, ValueError) as e:
        from jf.core import errlog
        errlog.warn("Keeping the last list: reading last_results.json", e, "This search's empty list was written instead.")
        return None
    if not isinstance(prev, dict) or not prev.get("jobs"):
        return None
    earlier = (prev.get("stats") or {}).get("kept_from") or {}
    stats["kept_from"] = {"when": earlier.get("when") or prev.get("when") or "", "run_id": earlier.get("run_id") or prev.get("run_id") or "",
                          "why": "down" if down else "empty", "this_search": when}
    jobs = carried_again([dict(j) for j in prev["jobs"] if isinstance(j, dict)], history, today, new_days)
    return {"jobs": jobs, "history": prev.get("history") or {}, "near_misses": prev.get("near_misses") or []}


def remote_note(wanted, vacancies):
    """W68: '' normally; one plain sentence when the person asked for remote jobs in their country and none of the results is remote
    (the sources that say which jobs are remote may not cover the country, and nothing else told them)."""
    if not wanted:
        return ""
    if any(v.get("remote") is True or str(v.get("area", "")).startswith("Remote") for v in vacancies):
        return ""
    return ("You asked for remote jobs in your country. None of the free sources that say which jobs are remote found one this time, "
            "so the results are jobs in your towns only. A free key in Settings > Connections can add more.")


STOPPED_EARLY = False      # the person pressed Stop once: sources still waiting were let go and the rest was written

TEXT_FIELDS = ("title", "employer", "location", "country", "market", "area", "description", "responsibilities", "requirements", "seniority",
               "employment_type", "source", "source_id", "url", "apply_url", "published", "last_checked", "intl")


def _door(res):
    """AZ-S-D6: a source's answer checked once, before any shared step reads it. -> (jobs, read, note, problems). The count of adverts read
    is a number; each item is an advert record whose text fields are text (a number becomes its text, nothing becomes ""); an item that is
    not one is skipped and said as a problem line of that source. Every outside site can answer with such a value the day it changes."""
    if not hasattr(res, "jobs"):                        # Result, or a source's own object of the same shape
        return [], 0, "", ["the answer could not be read (" + type(res).__name__ + "), so nothing from it was used"]
    items = getattr(res, "jobs", None)
    items = items if isinstance(items, (list, tuple)) else []
    raw_problems, read, note = getattr(res, "problems", None), getattr(res, "read", 0), getattr(res, "note", "")
    problems = [str(p) for p in raw_problems] if isinstance(raw_problems, (list, tuple)) else [str(raw_problems)] if raw_problems else []
    jobs, bad = [], 0
    for v in items:
        if not isinstance(v, dict):
            bad += 1
            continue
        for k in TEXT_FIELDS:
            x = v.get(k)
            if x is None:
                if k in v:
                    v[k] = ""
            elif isinstance(x, (int, float)) and not isinstance(x, bool):
                v[k] = str(x)
            elif not isinstance(x, str):
                break
        else:
            if not isinstance(v.get("found_by"), set):
                v["found_by"] = set(v.get("found_by") or []) if isinstance(v.get("found_by"), (list, tuple, set)) else set()
            jobs.append(v)
            continue
        bad += 1
    if bad:
        problems.append(f"{bad} advert(s) in its answer could not be read and were skipped")
    read = read if isinstance(read, int) and not isinstance(read, bool) and read >= 0 else 0
    return jobs, read or len(jobs), note if isinstance(note, str) else "", problems


def collect(source_list, cfg, ctx, stats):
    """Run every source side by side. A source that fails, is rate-limited or is not configured is reported
    and returns nothing; it can never stop the others. Returns (vacancies, [(name, class, message)])."""
    from jf.profile.places import radius_km
    from jf.sources.registry import source_enabled

    geo_places = getattr(ctx.get("geo"), "places", {})
    markets = dict.fromkeys(market for market, _ in ctx.get("places", ()))
    radius_places = [market for market in markets if radius_km(geo_places.get(market, {}))]

    def run(src):
        name, key, fn = src
        c = cfg.get(key, {})
        if not source_enabled(key, c):
            return name, "warn", "switched off in your settings", []
        try:
            res = fn(c, ctx)
        except NotConfigured as e:
            return name, "warn", f"not used - {e}", []
        except Exception as e:
            # second batch item 3: the whole error is kept (last_run.json, Statistics) and the traceback logged
            from jf.core import errlog
            errlog.warn(f"source {name}", e, "The search carried on without it.")
            stats.setdefault("source_problems", {})[name] = [f"FAILED - {type(e).__name__}: {str(e)[:500]}"]
            source_rows.note_failed(stats, key)
            return name, "bad", f"FAILED - {short_err(e)}", []
        jobs, read, note, problems = _door(res)            # AZ-S-D6: a wrong value from one source never stops the search
        if limitation := source_rows.radius_notice(key, radius_places, cfg):
            note = " · ".join(part for part in (note, limitation) if part)
        stats["adverts_read"][name] += read
        source_rows.note(stats, key, read)
        unfinished = getattr(res, "unfinished", False) is True
        if unfinished:
            source_rows.note_unfinished(stats, key)
        msg = f"{len(jobs):,} vacancies retrieved" + (f" ({note})" if note else "")
        if problems:
            stats.setdefault("source_problems", {})[name] = [p[:500] for p in problems]   # all of them, not only six
            msg += f"; {len(problems)} problem(s): " + "; ".join(problems[:6])
        return name, ("warn" if problems or unfinished else "ok"), msg, jobs

    global STOPPED_EARLY
    from concurrent.futures import wait, FIRST_COMPLETED
    from jf import stop_request
    raw, statuses = [], []
    pool = ThreadPoolExecutor(max(1, len(source_list)))
    futures = {pool.submit(run, src): src for src in source_list}
    pending, done_by = set(futures), {}
    while pending:                       # H3 (audit 20): wait, but look at the Stop button now and then
        done, pending = wait(pending, timeout=2, return_when=FIRST_COMPLETED)
        for f in done:
            done_by[futures[f][0]] = f.result()
        if pending and stop_request.asked():
            STOPPED_EARLY = True
            pool.shutdown(wait=False, cancel_futures=True)
            break
    for name, key, fn in source_list:    # in the order the sources are listed, as before
        if name in done_by:
            _, cls, msg, jobs = done_by[name]
        else:
            cls, msg, jobs = "warn", "stopped by you before it had answered; what the other sources found was kept", []
        say(f"  {name}: {msg[:300]}")
        statuses.append((name, cls, msg))
        for v in jobs:
            v["_source_name"] = name
        raw.extend(jobs)
    if not STOPPED_EARLY:
        pool.shutdown(wait=True)
    return raw, statuses


def _lock_sentence(held, seconds):
    """R128-2: the sentence for a refused second start, from the catalogue in the profile's language (who holds the lock and how long ago too)."""
    from jf import i18n, search_lock
    return search_lock.held_sentence(held, seconds, i18n.language(load_json(paths.P("config.json"), {})))


PAID_ONLY = ("linkedin_search",)        # --paid-only (S8-16): the saved results of the paid runs and nothing else


def _refs(v):
    """The ways one advert is known: its source id and its canonical address, for each source that listed it (what core.dedupe matches on first)."""
    from jf.core import canonical_url
    out = set()
    for r in (v.get("sources") if isinstance(v.get("sources"), list) else None) or [{"source": v.get("source") or "", "url": v.get("url") or "", "id": v.get("source_id") or ""}]:
        if not isinstance(r, dict):
            continue
        fam = str(r.get("source") or "").split(" (")[0].split(" + ")[0]
        if r.get("id"):
            out.add(("id", f"{fam}|{r['id']}"))
        if canonical_url(r.get("url") or ""):
            out.add(("url", canonical_url(r["url"])))
    return out


def _same_advert(old, new):
    """core.dedupe's own tests for one carried job and one new job: the same id or address, the same employer, title and place from another source, or
    (M17-11) the same job in the same place with the same text under another employer's name (a recruiter's repost)."""
    from jf.core import cross_listing_match, distinct_requisitions, fallback_key, loose_title_key, place_key, same_advert_text, source_family
    from jf.core import smartrecruiters_job_match, smartrecruiters_posting
    from jf.profile.countries import advert_country_codes
    try:
        if distinct_requisitions(old, new):
            return False
        if _refs(old) & _refs(new):
            return True
        old_country, new_country = advert_country_codes(old), advert_country_codes(new)
        if old_country and new_country and old_country != new_country:
            return False
        posting, job = smartrecruiters_posting(old), smartrecruiters_job_match(old)
        if (posting and posting == smartrecruiters_posting(new)) or (
                job and job == smartrecruiters_job_match(new) and place_key(old) == place_key(new)):
            return True
        if fallback_key(old) == fallback_key(new) and source_family(old) != source_family(new) and cross_listing_match(old, new):
            return True
        return (len(old.get("description") or "") >= 200 and len(new.get("description") or "") >= 200 and bool(loose_title_key(old))
                and (loose_title_key(old), place_key(old)) == (loose_title_key(new), place_key(new))
                and same_advert_text(old["description"], new["description"]))
    except (KeyError, TypeError, AttributeError):      # a saved job of an older shape: matched by key only
        return False


def merge_paid_only(new_jobs, previous, new_statuses, history=None, today=None, new_days=None):
    """(jobs, statuses) for a --paid-only search (S8-16, Opus review of da2643a8 and bd84d74a): the jobs the paid results just gave, then the previous search's jobs that this
    search did not find again (by key, or the same advert by core.dedupe's own tests, so a recruiter's repost is one job), unchanged; the statuses are the real list of
    (name, class, message) triples: the new ones, then the previous ones of the sources this search did not ask. The free-source jobs stay on Decide."""
    from jf.core import keep_original_posting
    new_jobs = list(new_jobs)
    by_key = {v.get("key"): v for v in new_jobs}
    untouched = []
    for old in (previous or {}).get("jobs") or []:
        if not isinstance(old, dict):
            continue
        match = by_key.get(old.get("key")) or next((v for v in new_jobs if _same_advert(old, v)), None)
        if match is None:
            untouched.append(dict(old))
        else:
            keep_original_posting(match, old)
    carried = carried_again(untouched, history, today, new_days)
    new_statuses = [tuple(s) for s in new_statuses or []]
    asked = {s[0] for s in new_statuses}
    older = [tuple(s) for s in (previous or {}).get("statuses") or [] if isinstance(s, (list, tuple)) and len(s) == 3 and s[0] not in asked]
    return new_jobs + carried, new_statuses + older


def carry_paid_only_stats(stats, previous, statuses):
    """Search diagnostics after a --paid-only search (Opus review of bd84d74a): each source not asked keeps its numbers (read, in area) and its problems from the
    search that asked it, so 'ok: 524 vacancies retrieved' is not drawn with Read 0. The search log line is written before this, from this run's own numbers."""
    old = (previous or {}).get("stats") or {}
    asked = {s[0] for s in statuses or []}
    for name, *_ in [tuple(s) for s in (previous or {}).get("statuses") or [] if isinstance(s, (list, tuple)) and len(s) == 3]:
        if name in asked:
            continue
        for k in ("adverts_read", "in_area"):
            if isinstance((old.get(k) or {}).get(name), int):
                stats[k][name] = old[k][name]
        if (old.get("source_problems") or {}).get(name):
            stats.setdefault("source_problems", {})[name] = old["source_problems"][name]


def sources_to_search(argv=None):
    """The sources one search reads: all of them, or with --paid-only (a paid run started with 'Free sources' unticked) only the saved results of the
    paid runs, so the jobs it just fetched are assessed and no free source is asked."""
    argv = sys.argv if argv is None else argv
    return [s for s in SOURCES if s[1] in PAID_ONLY] if "--paid-only" in argv else list(SOURCES)


def main():
    """A search takes the search lock first (version 3, stage D): never two searches at once, whoever started them.
    A redraw (--report-only) does not search and needs no lock."""
    if "--report-only" in sys.argv:
        return _main()
    from jf import search_lock
    import os
    import time
    held = search_lock.acquire(os.environ.get("JF_BY") or "Job Finder")
    if held:
        say(_lock_sentence(held, time.time() - float(held.get("started") or time.time())))
        return 3
    from jf import stop_request
    stop_request.clear()                         # a Stop asked for before this search began is not for this one
    try:
        if "--companies-only" in sys.argv:       # takes the lock (no search at the same time) but tidies and backs up nothing
            return _main()
        _tidy()
        code = _main()
        _auto_backup()
        if STOPPED_EARLY:            # H3: sources let go at Stop may still be running in their threads; end the process now, everything is written
            say("Stopped by you: what the sources that had answered found was kept.")
            search_lock.release()
            sys.stdout.flush()
            os._exit(code or 0)
        return code
    finally:
        search_lock.release()


def _auto_backup():
    """The automatic backup, when one is due (default every 24 hours; jf/backup.py auto). After the search, so the
    copy holds what it found; still inside the lock, so nothing is writing your files meanwhile."""
    from jf import backup
    r = backup.auto()
    if r:
        say(("Automatic backup: " + r["text"].splitlines()[0]) if r["ok"] else "Automatic backup failed: " + r["text"])


def _recover_paid(cfg):
    """What a paid run still owes (jf/linkedin_search.py recover): said in the search log; a problem there never stops the search."""
    try:
        from jf import search_lock
        linkedin_search.recover(cfg, out=lambda line: say("Paid searches: " + line), alive=search_lock._alive, started=search_lock.process_start)
    except Exception as e:                 # noqa: BLE001 - the search goes on; the whole error is in state\errors.log
        from jf.core import errlog
        errlog.warn("paid run recovery", e, "The search carried on without it.")
        say("Paid searches: what an earlier paid run still owes could not be settled this time (see state\\errors.log); tried again at the next search.")


def _tidy():
    """Second batch item 6: old backup copies and old paid-run files beyond the newest 20 (jf/core/prune.py). Done while
    this search holds the lock, so no other search writes them."""
    from jf.core import prune
    try:
        days = int(((load_json(paths.P("config.json"), {}) or {}).get("linkedin_search") or {}).get("keep_days", 14))
    except (ValueError, TypeError):
        days = 14
    gone = prune.tidy(paths.profile_dir(), keep_days=max(days, 14))
    gone += prune.sweep_safety(paths.profile_dir())                    # D10-08: safety folders past their 30 days
    try:
        from jf.data import trash
        trash.prune(paths.profile_dir())                              # D10-08: what was deleted waits 30 days, then goes
    except Exception as e:                                            # noqa: BLE001 - tidying never stops a search
        from jf.core import errlog
        errlog.warn("Tidy: pruning the Trash", e, "The Trash is pruned by the next search.")
    if gone:
        say(f"Tidied: {len(gone)} old file(s) removed ({', '.join(gone[:5])}{' ...' if len(gone) > 5 else ''}).")


NO_RESULTS = "No search results yet - run a search (More > Search free sources only)."


def read_last_results():
    """last_results.json for a redraw, or None after saying plainly why not (second batch item 10): missing, damaged
    or incomplete gives one answer instead of a crash; a damaged one is noted in state\\errors.log."""
    try:
        try:
            last = advert_store.last_results(RESULTS_FILE)       # ADVERT-STORE-01 part 2: from the store when it holds exactly this file
        except FileNotFoundError:
            last = None
        if last is not None:
            for k in ("jobs", "statuses", "ai_status", "stats", "history", "near_misses"):
                last[k]
            last["stats"]["rejected"]
    except (ValueError, KeyError, TypeError) as e:
        from jf.core import errlog
        errlog.warn("Redraw: reading last_results.json", e, "The file is made again by the next search.")
        say("The last search results (last_results.json) could not be read. " + NO_RESULTS)
        return None
    if last is None:
        say(NO_RESULTS)
    return last


def _main():
    paths.profile_dir().mkdir(parents=True, exist_ok=True)      # a new profile folder is made here, never by resolving it
    say("Job Finder")
    say("==========")
    redraw = "--report-only" in sys.argv
    config_path = paths.P("config.json")
    cfg = load_json(config_path, None, read_only=True) if redraw else load_json(config_path, None)
    if cfg is None:
        say("config.json is missing or could not be read." if redraw else "config.json is missing - it must sit next to job_finder.py.")
        return 1
    if redraw:   # redraw report.html from the last search, without searching again
        last = read_last_results()
        if last is None:
            return 0 if not RESULTS_FILE.exists() else 1      # nothing to redraw yet is not a fault (walk W3)
        last["stats"]["rejected"] = Counter(last["stats"]["rejected"])
        report.RUN_ID = last.get("run_id") or ""      # a redraw keeps the id of the search it is drawn from
        from jf import companies
        if companies.ENABLED:             # a lookup made since the search (the Company websites screen) shows on the cards
            companies.apply_cached(last["jobs"])
        report.write_report(cfg, last["jobs"], [tuple(s) for s in last["statuses"]], last["ai_status"], last["stats"],
                            last["history"], last["near_misses"], last.get("when"))
        say(f"Report redrawn from the search of {last.get('when', '?')}: {report.REPORT_FILE}")
        return 0
    note = marks_store.sync(cfg)      # merge marks backed up from the dashboard (Downloads\jobfinder-marks.json)
    if note:
        say("Marks: " + note)
    if "--companies-only" in sys.argv:    # 'Look up now' on the Company websites screen: up to 12 employers, then a redraw
        last = read_last_results()
        if last is None:
            return 1
        from jf import companies
        if not (cfg.get("company_sites") or {}).get("enabled", True):
            say("Company websites are switched off. Switch them on under Statistics > Company websites.")
            return 0
        try:
            companies.look_up_now(last["jobs"], say=say, cfg=cfg)
        except Exception as e:            # noqa: BLE001
            from jf.core import errlog
            errlog.record("company websites (Look up now)", e)
            say("Company websites: the lookup stopped (see state\\errors.log).")
            return 1
        companies.apply_cached(last["jobs"])
        last["stats"]["rejected"] = Counter(last["stats"]["rejected"])
        report.RUN_ID = last.get("run_id") or ""      # a redraw keeps the id of the search it is drawn from
        report.write_report(cfg, last["jobs"], [tuple(s) for s in last["statuses"]], last["ai_status"], last["stats"],
                            last["history"], last["near_misses"], last.get("when"))
        say(f"Report redrawn: {report.REPORT_FILE}")
        return 0
    employers = load_json(paths.P("employers.json"), {})
    discovered = load_json(DISCOVERED_FILE, {})
    geo = Geo(cfg)
    stats = {"adverts_read": Counter(), "in_area": Counter(), "rejected": Counter(), "ai": {}}

    cv_text, cv_name, cv_note = read_cv(cfg)
    say("CV: " + cv_note)
    matcher = Matcher(cfg, employers, geo, cv_text)
    stats["cv"] = {"read": bool(cv_text), "file": cv_name, "note": cv_note + (
        f"; {len(matcher.cv_terms)} experience areas from it are matched against every full advert" if cv_text
        else " - the short profile text in config.json was used instead")}

    from jf import searches as _searches
    override = next((arg.split("=", 1)[1] for arg in sys.argv[1:] if arg.startswith("--search-adjustment=")), None)
    if override is None:
        _searches.ensure(cfg, matcher.cv_terms)    # creates searches.json from your profile on first use (costs nothing)
    excluded = matcher.excluded_employers
    from jf import watchlist as _watchlist
    from jf.sources.registry import starter_pages
    watch = _watchlist.search_sites(employers, discovered, cfg, excluded)    # the watch list when there is one (S25), else employers.json
    ctx = {"geo": geo, "roles": cfg["target_roles"], "places": geo.search_terms(), "career_sites": watch,
           "starter_pages": starter_pages(cfg, excluded),
           "paid_cutoff": linkedin_search.window_cutoff(cfg.get("linkedin_search") or {}),     # one window for reading and counting paid runs
           "previous_results": advert_store.last_results_or_none}     # the last search, for the alert e-mails it read wrongly (sources do not import the store)
    ctx["queries"] = _role_aliases.queries(ctx["roles"], ctx)      # the roles plus their local-language words (jf/role_aliases.py): job boards are written in the local language
    ctx["queries_by_country"] = _role_aliases.scoped_queries(ctx["roles"], ctx, cfg)
    from jf import occupations as _occupations
    ctx["occupations"] = _occupations.for_search(cfg)              # the person's occupations as ESCO codes: a source that files adverts by occupation is also asked by code
    ctx["occupation_codes"] = _occupations.codes(ctx["occupations"])  # the codes each source searches by (JobSearch occupation groups, ESCO URIs)
    ctx["occupation_codes"]["eu_uncoded_roles"] = _occupations.roles_without_codes(       # the roles a search by code leaves out, asked by words (EURES);
        ctx["roles"], [c for g in ctx["occupation_codes"]["eu_groups"] for c in g.get("codes") or []])    # worked out here: a source never imports the occupation reader (test_layers)

    # ON-05: each named search that is on runs with its own roles, places and queries; with only the main search it is the run of today
    selected = next((arg.split("=", 1)[1] for arg in sys.argv[1:] if arg.startswith("--named-search=")), None)
    from jf import i18n, named_searches as named
    try:
        adjustment = json.loads(override) if override is not None else None
        if override is not None and not isinstance(adjustment, dict):
            raise named.InvalidAdjustment("invalid")
        runs = _named_runs.plan(cfg, geo, matcher, Geo, lambda c, g: Matcher(c, employers, g, cv_text), selected_id=selected, adjustment=adjustment)
    except _named_runs.SearchUnavailable as exc:
        say(str(exc))
        return 1
    except (named.InvalidAdjustment, json.JSONDecodeError):
        say(i18n.t("dash.adjust.failed", i18n.language(cfg)))
        return 1
    if runs.note:                                   # a damaged named_searches.json: the main search ran alone, and Health and Statistics say so
        say("  " + runs.note)
        stats.setdefault("source_problems", {})["Your searches"] = [runs.note]
    runs[0].ctx = ctx if runs[0].cfg is cfg else None
    for r in runs:
        if r.ctx is None:
            r.ctx = {"geo": r.geo, "roles": r.cfg["target_roles"], "places": r.geo.search_terms(), "career_sites": watch}
            r.ctx["queries"] = _role_aliases.queries(r.ctx["roles"], r.ctx)
            r.ctx["queries_by_country"] = _role_aliases.scoped_queries(r.ctx["roles"], r.ctx, r.cfg)
            r.ctx["occupations"] = _occupations.for_search(r.cfg)
            r.ctx["occupation_codes"] = _occupations.codes(r.ctx["occupations"])

    if selected is None:
        _recover_paid(cfg)    # reconcile a previous paid run before reading cached results on the ordinary path

    # ---- 1. collect from every source
    chosen_sources = sources_to_search()
    say(f"Searching {len(chosen_sources)} sources ..." if len(chosen_sources) == len(SOURCES) else "Reading the results of your paid searches (no free source is asked) ...")
    if not runs.multi:
        raw, statuses = collect(chosen_sources, cfg, ctx, stats)
    else:
        shared, per_search = _named_runs.split_sources(chosen_sources, runs)
        raw, statuses = collect(shared, cfg, ctx, stats)     # imports, saved paid runs, recruiter and employer pages: once, for every search
        _named_runs.tag(raw, None, runs)
        for r in runs:
            say(f"Search '{r.name}' ...")
            before = dict(stats.get("source_problems") or {})
            got, st = collect(per_search, r.cfg, r.ctx, stats)
            _named_runs.keep_problems_apart(stats, before, r)
            _named_runs.tag(got, r, runs)
            raw += got
            statuses += _named_runs.statuses(st, r, runs)
    outcome = {}   # id(vacancy) or canonical link -> what happened to it (for the import log)

    # ---- 2. label geography (the source's own location text is kept); keep only areas that are in scope
    in_area, other = [], Counter()
    for v in raw:
        vgeo = _named_runs.place(v, runs)
        if v.get("_remote_excluded"):
            other[v["area"]] += 1
            outcome[id(v)] = "not assessed: " + REMOTE_OUTSIDE
            continue
        if (not v["market"] or v.get("place_unclear")) and v.get("alert_location"):
            # A job from one of your LinkedIn alerts whose own location line is a borough or just a country
            # ('Hammersmith And Fulham', 'United Kingdom'): LinkedIn listed it under the alert's place, so that
            # place decides whether it is in your search area. The job's own location text is kept.
            area, market, in_scope = vgeo.area(v["alert_location"])
            if in_scope:
                v["area"], v["market"], v["country"] = area, market, vgeo.country(market)
                v.pop("place_unclear", None)      # your alert's city is a better answer than 'country only'
                v["found_by"].add(f"location label from your alert's place: {v['alert_location']}")
        if v.get("user_import") and not v["location"]:
            v["area"] = "Location unknown"   # you chose this job yourself: kept, and the card says so
        if v["market"] or v.get("geo_pending") or v["area"] == "Location unknown":
            in_area.append(v)
            stats["in_area"][v["_source_name"]] += 1
        else:
            if v["area"]:
                other[v["area"]] += 1
            if v.get("user_import") or v.get("alert_location"):
                outcome[id(v)] = f"not assessed: outside your search area ({v['location'] or v.get('alert_location')})"
    unique = dedupe(in_area)
    # AZ-6.F1: each advert keeps its own key across searches (from its id or link seen before), so a mark never moves to another opening
    stats["identity"] = advert_identity.settle_keys(unique, load_history(), marks_store.load())
    stats["retrieved"], stats["unique"], stats["out_of_scope_areas"] = len(raw), len(unique), dict(other)
    say(f"{len(raw):,} retrieved, {len(in_area):,} in your search area, {len(unique):,} unique after de-duplication.")
    stats["remote_note"] = remote_note(any(r.geo.remote_in_country for r in runs), in_area)
    if stats["remote_note"]:
        say("    " + stats["remote_note"])

    # ---- 3. central matching: title screen, then fetch full adverts, then full assessment
    rejected, shortlist, near_misses = [], [], []

    def note(v, text):
        outcome[id(v)] = text
        for r in v.get("sources", []):
            if r["url"]:
                outcome[canonical_url(r["url"])] = text

    def reject(v, reason, near=False, detail=""):
        """`reason` is what is counted (one row per reason on Health and Statistics); `detail` is this advert's own value (its date,
        place or error), kept in the line written for the job and never in the count (Health audit D2: 98 old adverts were 59 rows)."""
        full = f"{reason} ({detail})" if detail else reason
        note(v, "rejected: " + full)
        stats["rejected"][reason.split(":")[0]] += 1
        rejected.append((full, v["title"], v["employer"], v["location"], v["source"], v["url"]))
        if near:
            near_misses.append(dict(reason=full, title=v["title"], employer=v["employer"], location=v["location"],
                                    area=v.get("area", ""), source=v["source"], url=v["url"],
                                    published=v["published"]))

    kept = []
    my_words = learning.load()        # your 'Words I never want' (dashboard > Settings > What to leave out)
    for v in unique:
        if v.get("details_needed"):     # a bare link you imported: nothing to judge yet
            matcher.placeholder(v)
            kept.append(v)
            continue
        word = learning.manual_hit(v["title"], my_words)
        reason = f"your exclude word '{word}'" if word else _named_runs.screen(v, runs)
        (reject(v, reason) if reason else shortlist.append(v))
    say(f"{len(shortlist):,} titles that fit; fetching full adverts where needed ...")
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda v: add_detail(v, _named_runs.geo_of(v, runs)), shortlist))
    try:
        previous_results = advert_store.last_results_or_none() if "--paid-only" in sys.argv else None
    except (OSError, ValueError):
        previous_results = None
    if runs.multi:
        for v in shortlist:
            if remote_only(v):
                _named_runs.place(v, runs, final=True)
    # second batch item 3: every advert that could not be opened, kept in last_run.json and shown under Statistics
    stats["detail_errors"] = [{"source": v.get("source", ""), "title": v.get("title", ""), "employer": v.get("employer", ""),
                               "url": v.get("url", ""), "error": v.get("_detail_error_full") or v["detail_error"]}
                              for v in shortlist if v.get("detail_error")][:300]
    recruiters.save_cache(ctx)                    # recruiter job pages opened this time are reused for a week
    my_marks = marks_store.load()
    now = datetime.now().astimezone()
    today_d = now.date()
    max_age = int(cfg.get("max_advert_age_days") or MAX_ADVERT_AGE_DAYS)
    before = len(shortlist)
    shortlist = merge_late(shortlist)              # duplicates that only show once the place / advert is known
    if previous_results:
        advert_identity.protect_requisition_keys(shortlist, previous_results.get("jobs") or [])
    if before != len(shortlist):
        say(f"  {before - len(shortlist)} more duplicate(s) merged once the full adverts were read.")
    _word_stats = _named_runs.prepare(shortlist, runs)                   # scoring S4/S8: which words are specific in THIS search (no leadership score changes); saved below for an exact re-score
    stats["word_stats"] = _word_stats
    for v in shortlist:
        if v.get("closed") or (v.get("_board_closed") and not v.get("employer_page")):
            reject(v, "the source marks this role as filled or closed")
            continue
        if deadline_passed(v.get("application_deadline"), now):
            reject(v, "application deadline has passed", detail=str(v["application_deadline"])[:10])
            continue
        if v.get("_recruiter_page") and v.get("detail_error"):
            reject(v, "recruiter advert could not be opened", detail=v["detail_error"])
            continue
        if v.get("_recruiter_page"):
            again = _named_runs.screen(v, runs)              # judged again on the job page's own title
            if again:
                reject(v, again)
                continue
        if v.get("_recruiter_page") and not v["market"]:
            if v["location"]:
                reject(v, "outside your search area", detail=v["location"])
            else:
                reject(v, "recruiter advert names no place inside your search area")
            continue
        if not v["market"] and v["area"] != "Location unknown":
            reject(v, "outside your search area (location confirmed from the full advert)")
            continue
        if too_old(v, today_d, max_age) and not marks_store.status_of(my_marks.get(v.get("key"))):
            # a job you saved, applied for or rejected keeps its card and its assessment
            reject(v, f"advert older than {max_age} days", detail=f"published {v['published'][:10]}")
            continue
        reason = _named_runs.assess(v, runs)
        if "sector_preference" in v:
            published = v.get("published")
            v["older_posting"] = bool(published and too_old({"published": published}, today_d, max_age))
            if v["sector_preference"] == 0 and (not published or v["older_posting"]):
                v["sector_preference"] = 1
        (reject(v, reason, near=True) if reason else kept.append(v))
    kept.sort(key=lambda v: (-v["score"], -v.get("rank_key", 0)))

    history = load_history()
    mark_new(kept, history, days=(cfg.get("dashboard") or {}).get("new_for_days", 7))
    # AZ-6.F2: a repost of a job you applied for, rejected or saved is not a new job; its card says what you decided before
    stats["identity"]["earlier"] = advert_identity.earlier_decisions(kept, my_marks)

    # ---- 4. optional local AI reading of the strongest new, full adverts
    say("Local AI (Ollama) ...")
    # Readings from earlier searches are kept (state/ai_readings.json) and folded in again, also with --no-ai: they cost
    # nothing and without them a job's AI reading lasted one search only.
    today_iso = datetime.now().date().isoformat()
    ai_store = load_state("ai_readings", {})
    reused = matcher.reuse_ai(kept, ai_store, today_iso)
    if "--no-ai" in sys.argv:
        ai_status = "skipped for this run (--no-ai)"
    else:
        # Not read: adverts the rules already score below the floor (dropped whatever the AI says - it can only lower a
        # score) and adverts read before. The rest are read best first, new ones before older ones, up to max_jobs a
        # search, so jobs that lost their reading before 16 Nov 2026 catch up over a few searches.
        ai_floor = cfg.get("scores", {}).get("borderline_floor", 40)
        todo = [v for v in kept if v["key"] not in reused and v["info"] == "full"
                and (v["score"] >= ai_floor or v.get("_tier") == "top")]
        todo.sort(key=lambda v: (not v["fresh"], -v["score"], -v.get("rank_key", 0)))
        ai_status = matcher.ai_review(todo, stats)
    matcher.remember_ai(kept, ai_store, today_iso)
    save_state("ai_readings", ai_store)
    # the facts the local AI crunch read from these adverts (state/advert_facts.jsonl, by advert content): the measured level step and
    # occupation reading, as in devtools/verdict_bench.py; each by the named search that kept it; an advert with no saved facts keeps its verdict
    stats.setdefault("ai", {})["crunch_facts"] = len(_named_runs.apply_saved_facts(kept, runs))
    if reused:
        ai_status += f"; {len(reused)} reading(s) from earlier searches used again"
    stats.setdefault("ai", {})["reused"] = len(reused)
    say("    " + ai_status)
    # ---- learning from what you rejected, saved and applied for (soft: it re-ranks and explains, never removes)
    all_marks = marks_store.load()
    model = learning.learn(all_marks, learning.load(), learning.protected_from(cfg), cfg.get("looking"))
    learning.save(model)
    moved = 0
    for v in kept:
        if learning.apply(v, model, marked=bool(marks_store.status_of(all_marks.get(v["key"])))):
            if v["category"] != "Manual review":
                matcher.categorise(v)
            moved += 1
    on = sum(1 for r in model["rules"] if not r.get("off"))
    say(f"Learning: {on} rule(s) from {model['rejected']} rejected and {model['kept']} saved/applied jobs; {moved} job(s) re-ranked.")
    stats["learning"] = {"rules": on, "moved": moved}
    _named_runs.apply_stated_languages(kept, runs)
    kept.sort(key=list_order)          # CV7: a title only near an asked role comes after the clear matches (jf.matching.list_order)
    flag_possible_duplicates(kept)        # recruiter and employer with the same title in the same city: both cards say so
    floor = cfg.get("scores", {}).get("borderline_floor", 40)
    # An executive role (VD, CEO, managing director, country manager ...) is never dropped for a low score: it stays
    # visible as 'Low relevance' (Rejected tab) so you can judge it yourself. The audit of 16 Nov 2026 found Stockholm
    # VD adverts scoring 35-39 vanishing from the dashboard because their industry is outside your core sectors.
    # Learning never removes a job: the drop is judged on the score BEFORE the learned adjustment.
    # Nor does the local AI remove a job: the drop is judged on the rule score. A job the AI lowered below the floor stays
    # visible under Low relevance (and in history, so it is not read again next time).
    drop = [v for v in kept if v["category"] == "Not relevant" and v.get("rule_score", v["score"]) < floor
            and v.get("_tier") != "top"]
    for v in drop:
        reject(v, f"assessed in full but scored below {floor}", near=True)
    kept = [v for v in kept if not any(v is d for d in drop)]

    # ---- each employer's own website (and LinkedIn company page) for the card's Research row: read from LinkedIn's public
    # job and company pages, a few employers per search, every answer kept in state\company_sites.json. Never changes a
    # score or a category; a failure here is written to errors.log and the search carries on.
    if (cfg.get("company_sites") or {}).get("enabled", True) and "--no-companies" not in sys.argv:
        try:
            from jf import companies
            from jf.core import errlog
            stats["company_sites"] = companies.update(kept, say=say, limit=int((cfg.get("company_sites") or {}).get(
                "per_search", companies.PER_SEARCH)), cfg=cfg)
        except Exception as e:        # noqa: BLE001
            errlog.record("company websites (looking up employers' websites)", e)
            say("Company websites: skipped this search (see state\\errors.log).")

    # ---- 5. statistics, report, history, employer discovery
    for v in kept:
        where = (("Title only" if v.get("basis") == "Insufficient information" else "Needs review")
                 if v["category"] == "Manual review" else "Low relevance tab"
                 if v["category"] == "Not relevant" else "New matches" if v["new"] else "Older or reviewed")
        note(v, f"shown in {where} - {v['category'].lower()}" + (f", score {v['score']}" if v["score"] else ""))
    stats["imports"] = []
    for r in ctx.get("imports", []):
        v = r.pop("_v", None)
        if not r["outcome"] and v is not None:
            r["outcome"] = (outcome.get(id(v)) or outcome.get(canonical_url(v["url"]))
                            or "not assessed (see Search diagnostics)")
        r["outcome"] = r["outcome"] or ("not imported" if r["problems"] else "")
        stats["imports"].append(r)
    linkedin_search.update_stats(kept, keep_days=int(linkedin_search.settings(cfg).get("keep_days", 14)), cutoff=ctx["paid_cutoff"])   # what each search brought in, over the keep period
    # job e-mails of the last month (confirmations, rejections, interviews), linked to the jobs - read-only, and only
    # shown as suggestions on the dashboard; nothing is marked until you click
    if (cfg.get("mail_tracking") or {}).get("enabled", True) and "--no-mail" not in sys.argv:
        from jf import mail as mailpkg, mail_track
        provider = None
        try:   # the 'mail' section (Gmail, other IMAP, Outlook/Microsoft) or the older linkedin.mailbox; None = mail tracking is off
            provider = mailpkg.get_provider(cfg)
        except mailpkg.MailError as e:
            stats["mail"] = e.message
            mail_track.record_read(False, e.message)                 # AZ silent A3: shown on the Job e-mails panel and Connections, not only in this log
            say("    job e-mails not read: " + e.message)
        if provider is not None:
            say("Reading job e-mails (last month, read-only) ...")
            _, mail_status = mail_track.update(None, kept, marks_store.load(), provider=provider,
                                               days=int((cfg.get("mail_tracking") or {}).get("days_back", mail_track.DAYS)))
            say("    " + mail_status)
            stats["mail"] = mail_status
    stats["kept"] = len(kept)
    stats["markets"] = dict(Counter(v["market"] for v in kept))
    stats["areas"] = dict(Counter(v["area"] for v in kept))
    stats["categories"] = dict(Counter(v["category"] for v in kept))
    stats["intl"] = dict(Counter(v["intl"] for v in kept))
    stats["basis"] = dict(Counter(v["basis"] for v in kept))
    stats["intl_confirmed"] = sum(1 for v in kept if v["intl"] == "Confirmed")
    stats["uk_domestic_rejected"] = sum(1 for n in near_misses if n["reason"].startswith("confirmed UK-domestic"))
    stats["manual_review"] = sum(1 for v in kept if v["category"] == "Manual review")
    stats["cv_assessed"] = sum(1 for v in kept if v["cv_assessed"])
    stats["no_full_advert"] = sum(1 for v in kept if v["info"] != "full")
    # how much of the result depends on the watch list: a vacancy counts as 'broad' if any market-wide
    # source found it, and as 'watch list only' if nothing but an employer career site did
    only_watch = [v for v in kept if all(f.startswith("Career site:") for f in v["found_by"])]
    stats["from_broad"] = len(kept) - len(only_watch)
    stats["from_watch_list_only"] = len(only_watch)
    stats["matches_from_broad"] = sum(1 for v in kept if v["category"][0] in "EGP" and v not in only_watch)
    stats["matches_from_watch_list_only"] = sum(1 for v in only_watch if v["category"][0] in "EGP")
    useful = Counter()
    for v in kept:
        if v["category"] != "Not relevant":
            useful.update(v["found_by"])
    stats["useful_terms"] = useful.most_common()

    today = datetime.now().strftime("%Y-%m-%d")
    # one line per search, for the Statistics page (kept for good; a few hundred bytes per search)
    slog = load_state("search_log", {"runs": []})
    slog["runs"].append({"when": datetime.now().isoformat(timespec="seconds"), "read": sum(stats["adverts_read"].values()),
                         "in_area": len(in_area), "unique": len(unique), "kept": len(kept),
                         "matches": sum(1 for v in kept if v["category"][0] in "EG"),   # N7-03: good matches = Excellent and Good everywhere; Potential is counted apart
                         "potential": sum(1 for v in kept if v["category"][0] == "P"),
                         "first_found": sum(1 for v in kept if v["fresh"]),
                         "by_market": dict(Counter(v["market"] for v in kept if v["category"][0] in "EGP")),
                         "trial": "--no-history" in sys.argv,
                         **({"named_search_id": runs[0].id} if len(runs) == 1 else {}),
                         **({"adjusted_search": adjustment["field"]} if adjustment is not None else {}),
                         **({"paid_only": True} if "--paid-only" in sys.argv else {}),       # a search of the saved paid results only: Statistics does not count it as a full search
                         # second batch item 4: what failed in this search, so a repeated failure can be seen
                         "failed": failures.of_search(stats), **source_rows.record(stats),      # what each source returned and which did not answer (Settings > Search sources)
                         "paused": failures.paused_of_search(stats)})     # sites that asked us to slow down: a streak only once it lasts
    save_state("search_log", slog)
    shown = update_history(dict(history), kept, today)   # a copy: the file on disk is only written below
    run_id = os.environ.get("JF_RUN_ID") or datetime.now().strftime("%Y%m%d%H%M%S")      # B2 (audit 20): the same id in every file of this search
    report.RUN_ID = run_id
    when = datetime.now().strftime("%d %B %Y, %H:%M")
    # B2 (audit 20): the end of a search is written in a fixed order, the page LAST. results first (everything the page is drawn
    # from), then statistics, history, the lists, and only then the page. A kill in between leaves a page whose run id differs
    # from last_results.json; the next start or page request draws it again from the results (page.redraw_if_out_of_step).
    # ADVERT-STORE-01: a copy for later features (the screens still read the JSON). Before last_results.json is replaced, so the first store's one-time
    # import still finds the previous search there. A trial run leaves the store alone, as it leaves history.json; a store fault never stops the search.
    if "--no-history" not in sys.argv:
        advert_store.save_run(kept, run_id, when=datetime.now())
    else:
        advert_store.import_before_trial()          # the trial run replaces last_results.json below: read the previous search first; the trial itself is never stored
    # AZ-6.F5, F6: a search that read nothing (every source failed, or no source gave a single advert) does not wipe the list you were working through.
    # The previous list stays on screen with one line that says why; this search's own numbers (the Done line, the notification) stay this search's.
    found, prev_history = kept, {}
    previous = keep_last_good(kept, statuses, stats, when, history=history, today=today,
                              new_days=(cfg.get("dashboard") or {}).get("new_for_days", 7))
    if previous:
        kept, prev_history = previous["jobs"], previous.get("history") or {}
        near_misses = near_misses or previous.get("near_misses") or []
        say(f"Nothing was read in this search; the list from {stats['kept_from']['when']} is kept on screen.")
    # S8-16 with AZ-6.F5: a --paid-only search always shows the statuses of the sources it did not ask (carried from the previous result) and their numbers; the jobs are
    # this search's merged into the previous list, unless keep_last_good kept that list because this search read nothing (then it is shown as it is)
    shown_jobs, shown_statuses = kept, statuses
    if previous_results is not None and "--paid-only" in sys.argv:
        merged_jobs, shown_statuses = merge_paid_only(found, previous_results, statuses, history=history, today=today,
                                                      new_days=(cfg.get("dashboard") or {}).get("new_for_days", 7))
        shown_jobs = kept if previous else merged_jobs
        carry_paid_only_stats(stats, previous_results, statuses)
    # everything the report was drawn from, so it can be redrawn later with --report-only
    results_text = json.dumps(
        {"run_id": run_id, "when": when, "jobs": shown_jobs, "statuses": shown_statuses, "ai_status": ai_status, "stats": stats,
         **({"trial": True} if "--no-history" in sys.argv else {}),         # the advert store never imports a trial run's file into its history
         "near_misses": near_misses, "history": {**{v["legacy_key"]: h for v in shown_jobs if v.get("legacy_key") and (h := legacy(shown, v) or prev_history.get(v["legacy_key"]))
                                                   and "location" not in h},       # AZ-6.F46: an early version's entry, so a redraw can tell an old key the page may carry
                                                 **{v["key"]: shown.get(v["key"]) or prev_history.get(v["key"], {}) for v in shown_jobs}}},
        ensure_ascii=False, default=lambda o: sorted(o) if isinstance(o, set) else dict(o))
    write_atomic(RESULTS_FILE, results_text)
    # ADVERT-STORE-01 part 2: the same text kept in the store, so the screens read it from there (a trial run too: the screens show it); a fault leaves them on the file
    advert_store.save_results(results_text, RESULTS_FILE)
    write_atomic(STATS_FILE, json.dumps({**stats, "sources": shown_statuses, "ai_status": ai_status, "when": today,
                                         "run_id": os.environ.get("JF_RUN_ID", "")},         # S6.9: the wizard checks THIS run's id, not file times
                                        indent=1, ensure_ascii=False, default=dict))
    if "--no-history" in sys.argv:
        say("history.json left untouched (--no-history).")
    else:
        # a job no search has seen for 3 months is forgotten (the owner, 17 Nov 2026; was 12 months). Your marks are kept in
        # marks.json, so saved jobs and applications are not affected
        keep_after = (datetime.now() - timedelta(days=HISTORY_DAYS)).strftime("%Y-%m-%d")
        shown = {k: h for k, h in shown.items() if h.get("last_seen", today) >= keep_after}
        for k, m in marks_store.load().items():          # what you did with each job travels with its history entry
            if k in shown and marks_store.status_of(m):
                shown[k]["status"] = marks_store.status_of(m)
        # through a temporary file (version 3, stage D; audit B3): a crash half-way never leaves a broken history.json
        from jf.core import safefile
        safefile.backup(HISTORY_FILE)                   # a dated copy in state\backups, the newest 10 kept
        safefile.write_atomic(HISTORY_FILE, json.dumps(shown, indent=0, ensure_ascii=False))      # L4: a temporary file named per process
        # employers whose relevant vacancies link to a known recruitment platform join the watch list
        added = 0
        for v in kept:
            hit = ats.discover(v["apply_url"]) or ats.discover(v["url"])
            if hit and hit[1] not in watch.get(hit[0], []) and hit[1] not in discovered.get(hit[0], []) \
                    and not any(x in employer_key(hit[1]) for x in excluded):
                discovered.setdefault(hit[0], []).append(hit[1])
                added += 1
        if added:
            safefile.write_atomic(DISCOVERED_FILE, json.dumps(discovered, indent=1))       # L5
            say(f"{added} employer career site(s) discovered and added to employers_discovered.json.")
    report.write_csv(shown_jobs, shown)
    report.write_rejected(rejected)
    report.write_report(cfg, shown_jobs, shown_statuses, ai_status, stats, shown, near_misses, when)
    new = [v for v in found if v["new"]]
    say(f"Done: {sum(1 for v in new if v['category'][0] in 'EGP')} new matches, "
        f"{sum(1 for v in new if v['category'] == 'Manual review')} new for manual review, "
        f"{sum(1 for v in new if v['category'] == 'Not relevant')} borderline, {len(found) - len(new)} shown before, "
        f"{sum(stats['rejected'].values()):,} rejected. ('new' = first found in the last "
        f"{(cfg.get('dashboard') or {}).get('new_for_days', 7)} days; {sum(1 for v in found if v['fresh'])} found for the first time now.)")
    say(f"Assessed against the CV with the full advert: {stats['cv_assessed']}; without a full advert: "
        f"{stats['no_full_advert']}; read by local AI: {stats['ai'].get('reviewed', 0)}"
        + (f" ({stats['ai']['model']})" if stats["ai"].get("model") else "") + ".")
    say(f"Report: {report.REPORT_FILE}")
    return 0


def search_and_open():
    code = main()
    import os
    if code == 0 and sys.platform == "win32" and not os.environ.get("JF_NO_OPEN"):   # JF_NO_OPEN: started from the web UI
        from jf import launch
        launch.open_file(report.REPORT_FILE)
    return code


def cli():
    """Run what the command line asks for; every crash is written in full to state\\errors.log (jf/core/errlog.py),
    the window or log keeps its one plain line."""
    from jf.core import errlog
    where = "job_finder.py " + " ".join(sys.argv[1:])
    try:
        _cli()
    except KeyboardInterrupt:
        say("Stopped.")
        sys.exit(1)
    except json.JSONDecodeError as e:
        errlog.record(where, e)
        say(f"A settings file (config.json, employers.json or history.json) is not valid JSON: {e}")
        sys.exit(1)
    except KeyError as e:
        errlog.record(where, e)
        say(f"config.json is missing the setting {e}.")
        sys.exit(1)
    except Exception as e:
        errlog.record(where, e)
        say(f"Unexpected error: {type(e).__name__}: {e} (the full detail is in state\\errors.log)")
        sys.exit(1)


def _cli():
    if "--scheduled" in sys.argv:   # the free search the in-app timer starts (D-34: only while Job Finder is open); older versions started it from Task Scheduler
        from jf import morning
        from jf.web import launch_key
        sys.exit(morning.run(main, launch_key=launch_key))
    if "--schedule" in sys.argv:    # off: removes this install's own Windows entry from an earlier version; on no longer exists (the timer is in Settings > Reminders)
        from jf import schedule
        arg = sys.argv[sys.argv.index("--schedule") + 1] if len(sys.argv) > sys.argv.index("--schedule") + 1 else ""
        sys.exit(schedule.cli("on" if arg == "on" else "off"))
    if any(a in sys.argv for a in ("--linkedin-searches", "--linkedin-run", "--generate-searches", "--connect-apify")):
        from jf import linkedin_search as _ls, search_menu, searches as _searches
        args = sys.argv
        if "--connect-apify" in args:
            sys.exit(search_menu.connect())
        if "--generate-searches" in args:
            cfg_, cv_ = search_menu._profile()
            _, msg_ = _searches.regenerate(cfg_, cv_, reset_blocks="--reset-blocks" in args,
                                           published=_ls.settings(cfg_)["published_within"])
            say("Regenerated: " + msg_)
            sys.exit(0)
        if "--linkedin-run" in args:
            spec_ = args[args.index("--linkedin-run") + 1] if len(args) > args.index("--linkedin-run") + 1 else "enabled"
            sys.exit(search_menu.run_searches(spec_ if not spec_.startswith("--") else "enabled", yes="--yes" in args,
                                              dry_run="--dry-run" in args, then_search=None if "--no-search" in args else search_and_open,   # S8-16: the dashboard decides what runs after a paid run
                                             
                                              expect_plan=args[args.index("--plan-id") + 1] if "--plan-id" in args else None,
                                              board=args[args.index("--board") + 1] if "--board" in args and args[args.index("--board") + 1:][:1] in (["linkedin"], ["indeed"], ["glassdoor"]) else "linkedin"))
        sys.exit(search_menu.menu(then_search=search_and_open))
    if "--ui" in sys.argv:   # Open Job Finder.bat: the dashboard with Run buttons (this PC only, stops when closed)
        from jf.web import server as control
        sys.exit(control.serve(open_browser="--no-browser" not in sys.argv, say=say))
    if "--connect-gmail" in sys.argv:   # command-window version of Settings > 5. Connections
        from jf import mail_setup
        sys.exit(mail_setup.run())
    if "--add-job" in sys.argv:   # command-window version of the dashboard's Add a job (also takes saved pages)
        from jf import add_job
        sys.exit(add_job.run([a for a in sys.argv[1:] if a != "--add-job"], search=search_and_open))
    sys.exit(main())


if __name__ == "__main__":
    cli()
