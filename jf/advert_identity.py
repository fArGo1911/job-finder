"""AZ-6.F1 (A-to-Z audit, 1 Dec 2026): a job keeps its own key from one search to the next.

The problem. jf.core.dedupe() gives the first advert of a title + employer + place the plain key and every further opening with the same three a key made
from its id or link. Which one is "first" depends on the order of THIS search's adverts. When one of two openings closed, or the two came back in the
other order, the other opening took the plain key, and with it the person's mark ("Rejected", "Applied 1 Dec") from marks.json, history and the tracker.

The fix, at the cause. After dedupe, each advert's key is settled from what is known about the advert itself, never from its place in the batch:
  1. Known identity. An advert whose source id or canonical link was seen before under a key takes that key back. Evidence, strongest first:
     the job snapshot kept with a mark (marks.json: the advert the person actually saved, applied for or rejected), the advert store's references
     (adverts.db advert_refs: every id and link an advert has had), and history.json's link per key.
  2. Otherwise the advert keeps the key dedupe gave it, unless that key is already settled on another advert of this search (a second opening), or
     the key carries a mark whose own advert text is a different advert (another opening of the same title after the first closed). Then it gets
     the key dedupe gives a second opening (from its id or link), so it starts with no mark.
An employer's repost under a new link (same text, nothing known about the new link) still keeps the key and the mark (audit F3, kept on purpose).

Nothing is rewritten in marks.json or history.json: keys keep the scheme they always had, so every existing mark stays on the key it is on. The fix only
stops a key moving to another advert. Reading the store is read-only; a store that is missing, locked or damaged is skipped (history and marks still
answer). BUILT because: this is the matching step of the store's own reference table (adverts.db advert_refs, JobSpy's site-prefixed id idea, recorded
in jf/advert_store.py); nothing to borrow for a key that must stay compatible with files the person already has.
Kind: local files only; no network."""
import hashlib
import json
import sqlite3
from pathlib import Path

from jf.core import canonical_url, errlog, fallback_key, same_advert_text, source_family
from jf.profile.countries import advert_country_codes

MIN_TEXT = 200          # below this an advert text proves nothing about being the same advert (dedupe uses the same floor)


def _refs(v):
    """[(kind, value)] an advert is known by: ('id', 'family|id') and ('url', canonical link), from the advert and every source that listed it."""
    from jf.advert_store import refs_of             # the store's own definition, so the store and this step agree on what a reference is
    try:
        return refs_of(v)
    except Exception as e:                          # noqa: BLE001 - an odd record is simply not known
        errlog.warn("advert_identity._refs", e, "A record with an odd shape was treated as having no known reference.")
        return []


def _store_keys(refs, path=None):
    """{ref: key} from adverts.db, read-only. {} when there is no store or it cannot be read now."""
    from jf import advert_store
    p = path or advert_store.db_path()
    out = {}
    try:
        if not p.exists():
            return out
        con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True, timeout=2)
    except (OSError, sqlite3.Error):
        return out
    try:
        for kind, value in refs:
            row = con.execute("SELECT a.key FROM advert_refs r JOIN adverts a ON a.advert_id = r.advert_id WHERE r.kind = ? AND r.value = ?",
                              (kind, value)).fetchone()
            if row and row[0]:
                out[(kind, value)] = row[0]
    except sqlite3.Error:
        return {}
    finally:
        con.close()
    return out


def _text_of(job):
    """An advert's full text. A search's own record holds it in `description`; the page's snapshot kept with a mark (jf/web/page.py job_record)
    holds it in `advert` and has no `description` (review of 1 Dec 2026, HIGH 1: reading `description` alone made every real snapshot look empty)."""
    return str((job or {}).get("description") or (job or {}).get("advert") or "")


def _plain(text):
    """One form for any advert text: list markers dropped, whitespace collapsed, cut to what the page keeps (ADVERT_KEEP)."""
    from jf.core import ADVERT_KEEP
    lines = (ln.strip() for ln in str(text or "").splitlines())
    return " ".join(ln[2:] if ln.startswith(("- ", "• ")) else ln for ln in lines if ln)[:ADVERT_KEEP]


def _pair(ref, v):
    """The marked advert's text and v's, in the SAME form (re-review A, 1 Dec: the page's snapshot keeps `advert`, one line per paragraph with list
    items as "- ...", capped at 15000 characters; a search record has that too and also `description`, the plain text, uncapped; the store keeps
    `description`. Comparing one form with the other failed for every advert that opens with a list or runs past 15000 characters). The same
    field on both sides when both have it, else one normal form for both."""
    for f in ("description", "advert"):
        a, b = str((ref or {}).get(f) or ""), str((v or {}).get(f) or "")
        if a and b:
            return a, b
    return _plain(_text_of(ref)), _plain(_text_of(v))


def _result_job(con, key, results_file):
    """The job the person last saw under this key: the newest of the store's kept result sets that has it, else last_results.json itself (re-review C,
    1 Dec: a --no-history trial run, the wizard's first list, is never stored as adverts, but its text is in the result sets and in that file;
    a store that does not exist yet has neither). {} when none. Read-only."""
    job = None
    if con is not None:
        try:
            row = con.execute("SELECT job FROM result_jobs j JOIN results r ON r.run_id = j.run_id WHERE j.key = ? ORDER BY r.seq DESC, j.position LIMIT 1", (key,)).fetchone()
            job = json.loads(row[0]) if row else None
        except (sqlite3.Error, ValueError, TypeError):
            job = None
    if job is None and results_file is not None:
        try:
            data = json.loads(Path(results_file).read_text(encoding="utf-8"))
            job = next((j for j in data.get("jobs", []) if isinstance(j, dict) and j.get("key") == key), None)
        except (OSError, ValueError, AttributeError):
            job = None
    return job if isinstance(job, dict) else {}


def _stored_adverts(keys, path=None):
    """{key: {'description': text, 'refs': {ref}}}: what the programme last held under each of these keys, read-only. This is the only record of the
    advert a rejected or reviewed mark was made on, because the page keeps no snapshot with those marks (page.js act(): the job is kept only when
    saved or applied). Order: adverts.db's advert; else the search the person last saw under that key (the store's kept result sets, then
    last_results.json), which is the only place a trial run's adverts are. {} when nothing can be read now.
    Limit, said plainly: a source that gives only a snippet (under MIN_TEXT characters) proves nothing about being the same advert, so such a mark
    still goes to the first opening with the same title, employer and place."""
    from jf import advert_store
    p = path or advert_store.db_path()
    out = {}
    if not keys:
        return out
    results_file = p.parent / advert_store.RESULTS_NAME
    con = None
    try:
        if p.exists():
            con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True, timeout=2)
    except (OSError, sqlite3.Error):
        con = None
    try:
        for key in keys:
            row = None
            if con is not None:
                try:
                    row = con.execute("SELECT advert_id, description, job_location, address_country FROM adverts WHERE key = ? ORDER BY last_seen DESC, advert_id LIMIT 1", (key,)).fetchone()
                    if not row:
                        old = con.execute("SELECT advert_id FROM advert_refs WHERE kind = 'key' AND value = ?", (key,)).fetchone()
                        row = con.execute("SELECT advert_id, description, job_location, address_country FROM adverts WHERE advert_id = ?", (old[0],)).fetchone() if old else None
                except sqlite3.Error:
                    con.close()
                    con = None
                    row = None
            if row:
                refs = {(k, v) for k, v in con.execute("SELECT kind, value FROM advert_refs WHERE advert_id = ? AND kind IN ('id', 'url')", (row[0],))}
                out[key] = {"description": str(row[1] or ""), "refs": refs, "job_location": row[2], "address_country": row[3]}
                continue
            job = _result_job(con, key, results_file)
            if job:
                out[key] = {"description": _text_of(job), "refs": set(_refs(job)), "_location_countries": advert_country_codes(job)}
    finally:
        if con is not None:
            con.close()
    return out


def _info_refs(m):
    """The link kept in a mark's `info` (every decided mark has one, the rejected ones too): the advert the person decided on was at this address."""
    info = m.get("info") if isinstance(m, dict) and isinstance(m.get("info"), dict) else {}
    u = canonical_url(str(info.get("url") or ""))
    return [("url", u)] if u and ("?" in u or "/" in u.split("?")[0].strip("/")) else []


def _known(marks, history):
    """{ref: key} from marks (the snapshot's refs, and the link kept in `info`), then {ref: key} from history links. A ref two keys claim is left
    out of that layer (it proves nothing)."""
    def layer(pairs):
        seen, out = {}, {}
        for ref, key in pairs:
            seen.setdefault(ref, set()).add(key)
        for ref, keys in seen.items():
            if len(keys) == 1:
                out[ref] = next(iter(keys))
        return out
    from_marks = []
    for key, m in (marks or {}).items():
        job = (m or {}).get("job") if isinstance(m, dict) else None
        if isinstance(job, dict) and (job.get("key") in (None, key)):
            from_marks += [(r, key) for r in _refs(job)]
        if _decided(m):
            from_marks += [(r, key) for r in _info_refs(m)]
    from_history = []
    for key, h in (history or {}).items():
        url = canonical_url((h or {}).get("url") or "") if isinstance(h, dict) else ""
        if url:
            from_history.append((("url", url), key))
    return layer(from_marks), layer(from_history)


def _decided(m):
    return isinstance(m, dict) and any(m.get(f) for f in ("saved", "applied", "rejected", "reviewed"))


def _marked(m, stored=None):
    """(the advert a decided mark was made on, its {ref}) from the mark's snapshot, else from adverts.db; None when neither has a full text."""
    if not _decided(m):
        return None
    job = m.get("job") if isinstance(m.get("job"), dict) else None
    if job and len(_text_of(job)) >= MIN_TEXT:
        return job, set(_refs(job))
    if stored and len(stored.get("description") or "") >= MIN_TEXT:
        return stored, set(stored.get("refs") or ())
    return None


def _is_marked_advert(v, m, stored=None):
    """True only on evidence that v IS the advert the mark was made on: the same id or link, or the same advert text (a repost)."""
    got = _marked(m, stored)
    if got is None:
        return False
    ref, own = got
    if own & set(_refs(v)):
        return True
    old_country, new_country = advert_country_codes(ref), advert_country_codes(v)
    if old_country and new_country and old_country != new_country:
        return False
    a, b = _pair(ref, v)
    return len(a) >= MIN_TEXT and len(b) >= MIN_TEXT and same_advert_text(a, b)


def _other_opening(v, m, stored=None):
    """True when the mark on a key was made on a different advert than v: both texts are full and they are not the same advert (a repost's text is).
    The marked advert is the snapshot kept with the mark (saved, applied); with no usable snapshot (rejected, reviewed) it is what adverts.db last
    held under the key (`stored`). With neither, nothing proves another opening and the key stays (an employer's repost keeps its mark, audit F3)."""
    got = _marked(m, stored)
    if got is None:
        return False
    ref, own = got
    if own & set(_refs(v)):
        return False                   # the same id or link: the same advert, whatever its text says now
    old_country, new_country = advert_country_codes(ref), advert_country_codes(v)
    if old_country and new_country and old_country != new_country:
        return True
    a, b = _pair(ref, v)
    if len(a) < MIN_TEXT or len(b) < MIN_TEXT or a == b:
        return False
    return not same_advert_text(a, b)


def _second_key(v, taken):
    """The key dedupe gives a second opening (title + employer + place, then the id or link), made unique in this search."""
    fb = fallback_key(v)
    sid = f"{source_family(v)}|{v['source_id']}" if v.get("source_id") else ""
    base = f"{fb}|{sid or canonical_url(v.get('url') or '')}"
    key, n = hashlib.sha1(base.encode("utf-8")).hexdigest()[:16], 1
    while key in taken:
        n += 1
        key = hashlib.sha1(f"{base}|{n}".encode("utf-8")).hexdigest()[:16]
    return key


def protect_requisition_keys(jobs, earlier):
    """A retained result keeps its key if a different requisition acquires the same title-and-place key."""
    from jf.core import distinct_requisitions
    previous = {v["key"]: v for v in earlier if isinstance(v, dict) and v.get("key")}
    taken = set(previous) | {v["key"] for v in jobs}
    for v in jobs:
        old = previous.get(v["key"])
        if old is not None and distinct_requisitions(old, v):
            v["key"] = _second_key(v, taken)
            taken.add(v["key"])


def settle_keys(groups, history=None, marks=None, store_path=None, use_store=True):
    """Give each advert of this search (dedupe's output) its own lasting key; changes v['key'] in place and returns
    {'kept_by_identity': n, 'moved_off': n} for the search log. See the module text for the rules."""
    refs = {id(v): _refs(v) for v in groups}
    all_refs = list(dict.fromkeys(r for rs in refs.values() for r in rs))
    by_mark, by_history = _known(marks, history)
    by_store = _store_keys(all_refs, store_path) if use_store and all_refs else {}
    taken, settled, moved = {}, set(), 0
    # 1. known identity, strongest evidence first; an advert whose refs point at two keys takes the one dedupe gave it if it is among them, else the first found
    for layer in (by_mark, by_store, by_history):
        for v in groups:
            if id(v) in settled:
                continue
            found = list(dict.fromkeys(layer[r] for r in refs[id(v)] if r in layer))
            found = [k for k in found if k not in taken]
            if not found:
                continue
            key = v["key"] if v["key"] in found else found[0]
            if key != v["key"]:
                moved += 1
            v["key"] = key
            taken[key] = v
            settled.add(id(v))
    # 2. the rest keep dedupe's key unless it is taken or its mark was made on a different advert
    def needs_store(k):
        m = (marks or {}).get(k)
        return _decided(m) and not (isinstance(m.get("job"), dict) and len(_text_of(m["job"])) >= MIN_TEXT)
    open_keys = [v["key"] for v in groups if id(v) not in settled and v["key"] not in taken and needs_store(v["key"])]
    stored = _stored_adverts(list(dict.fromkeys(open_keys)), store_path) if use_store else {}
    # re-review B (1 Dec): when the holder of a marked key is another opening, the marked advert itself may be in this search too (reposted under a
    # new link, listed after it, so dedupe gave it a second-opening key). It takes the key back first, whatever the order the source listed them in.
    for v in groups:
        k = v["key"]
        if id(v) in settled or k in taken or not _other_opening(v, (marks or {}).get(k), stored.get(k)):
            continue
        fk = fallback_key(v)
        twin = next((w for w in groups if w is not v and id(w) not in settled and fallback_key(w) == fk
                     and _is_marked_advert(w, marks[k], stored.get(k))), None)
        if twin is not None:
            twin["key"] = k
            taken[k] = twin
            settled.add(id(twin))
            moved += 1
    for v in groups:
        if id(v) in settled:
            continue
        key = v["key"]
        if key in taken or _other_opening(v, (marks or {}).get(key), stored.get(key)):
            key = _second_key(v, set(taken) | {g["key"] for g in groups if g is not v})
            moved += 1
        v["key"] = key
        taken[key] = v
    return {"kept_by_identity": len(settled), "moved_off": moved}


# ------------------------------------------------------------------ AZ-6.F2: a repost of a job you already decided on ---

def _day(m):
    if m.get("applied") and isinstance(m.get("applied_at"), str):
        return m["applied_at"][:10]
    try:
        from datetime import datetime
        return datetime.fromtimestamp(float(m.get("t")) / 1000).strftime("%Y-%m-%d") if m.get("t") else ""
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def _status(m):
    return next((s for s in ("applied", "rejected", "saved") if m.get(s)), "")


def earlier_decisions(kept, marks):
    """AZ-6.F2: a job you applied for, rejected or saved that comes back under another key (a recruiter's repost under its own name and link, or the
    employer's under a new title line) is not a new job. Each such advert gets v['earlier'] = {key, status, employer, title, day} and is no longer new
    or fresh, so it is not counted as a new match and its card says what you decided before. Matched, carefully:
      * the snapshot kept with an applied or saved job: the same advert text (same_advert_text: a light edit passes, two openings of one employer do not);
      * otherwise (a rejected job keeps only its title, employer and place; an applied advert edited past that test): the same title (at least 12 letters, so 'Sales Director' alone proves nothing) in the
        same market, from a different employer one of which is a recruitment firm (the rule flag_possible_duplicates already uses within one search).
    -> how many adverts were linked. Nothing is merged and no mark is copied: the earlier decision is shown, the new card is yours to decide."""
    from jf.core import AGENCY, employer_key, title_key
    decided = [(k, m, advert_country_codes(m.get("job") or m.get("info") or {}))
               for k, m in (marks or {}).items() if isinstance(m, dict) and _status(m)]
    if not decided:
        return 0
    n = 0
    for v in kept:
        if (marks or {}).get(v["key"]) and _status(marks[v["key"]]):
            continue                                     # already decided under its own key: its own mark says so
        tk = title_key(v.get("title") or "")
        country = advert_country_codes(v)
        hit = None
        for k, m, marked_country in decided:
            if k == v["key"] or (country and marked_country and country != marked_country):
                continue
            job = m.get("job") if isinstance(m.get("job"), dict) else None
            pair = _pair(job, v) if job else ("", "")
            if len(pair[0]) >= MIN_TEXT and len(pair[1]) >= MIN_TEXT and same_advert_text(*pair):
                hit = (k, m, job)
                break
            # a different text is not the end: an applied advert edited and reposted by a recruiter under its own name still meets the title rule
            info = m.get("info") if isinstance(m.get("info"), dict) else (job or {})
            if not info or len(tk) < 12 or title_key(info.get("title") or "") != tk:
                continue
            if not info.get("market") or info.get("market") != v.get("market"):
                continue
            a, b = employer_key(info.get("employer") or ""), employer_key(v.get("employer") or "")
            agency = bool(AGENCY.search(v.get("employer") or "")) or str(v.get("source") or "").startswith("Recruiter:") or bool(AGENCY.search(info.get("employer") or ""))
            if a and b and a != b and agency:
                hit = (k, m, info)
                break
        if hit:
            k, m, src = hit
            v["earlier"] = {"key": k, "status": _status(m), "employer": src.get("employer") or "", "title": src.get("title") or "", "day": _day(m)}
            v["new"] = v["fresh"] = False
            n += 1
    return n
