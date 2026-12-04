"""Several CVs (the owner, 18 Nov 2026): one main CV and any number of versions, and a recommendation on each job of which to send.

Where they live: every CV lives in the `cvs` folder next to job_finder.py; the main CV is the one config.json's cv_file names (cvs/cv.pdf); every other .pdf / .docx / .txt in it
is a version (a file that is a byte-for-byte copy of the main CV is left out). The label is what is in brackets in
the file name - "Anna Berger - CV (SaaS & CPaaS).docx" is "SaaS & CPaaS" - else the file name; the main CV is "Main CV" unless its name
has brackets too.

How it works (nothing is hard-coded, nothing is asked of the local AI):
  1. READ: each CV's text is read the same way the scoring reads the main CV (jf/matching.read_cv).
  2. INDEX: its words and word pairs are counted per 1,000 characters. A term every CV uses equally (carrier, A2P, P&L) says nothing about
     which to send, so a term is worth how much MORE this CV uses it than the busiest of the others (x3, at most 6). What is left is each
     version's own vocabulary: "saas", "chatbot", "crm" on the SaaS version; "operator", "interconnect" on the telecom one. Terms found
     in more than a fifth of the job adverts (customer, technology, work) are ignored when recommending.
  3. RE-INDEX: the index is kept in state\\cv_index.json with the size and time of every file. Replace or add a file in `cvs` and the
     next search or redraw reads it again by itself; "Read the CVs again" on Settings does it at once.
  4. RECOMMEND: a job's title (counted three times) and advert are matched against each version's own vocabulary; the version with the
     most is recommended. With no clear winner (no own words in the advert, or the top two within 15%) the main CV is recommended.
Scoring and the local AI keep using the main CV only, so scores stay comparable and no extra AI work is made."""
import hashlib
import re
import shutil
from datetime import datetime
from pathlib import Path

from jf import core
from jf import i18n
from jf.core import paths as _pp
from jf.profile import state as pstate  # noqa: E402
from jf.core import errlog
from jf.matching.lexicon import pair_ok

def folder():
    """The cvs folder of the profile, looked up at call time; a test may set cvs.FOLDER."""
    return globals().get("FOLDER") or _pp.P("cvs")


def __getattr__(name):
    if name == "FOLDER":
        return folder()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


CACHE = "cv_index"
ENABLED = True           # the test suite switches this off (tests/test_aaa_isolation.py): it would read the real cvs folder
EXTS = (".pdf", ".docx", ".txt")


class Damaged(ValueError):
    """A Word or PDF file that cannot be opened (refused by add). The caller may say it in its own words."""
MARGIN = 1.15            # the best version must beat the second by this factor, else the main CV is recommended
MIN_TERMS = 2            # a version needs at least this many of its own words in the job before it can win (the owner, 18 Nov: 'wholesale' in a fashion advert)
MIN_SCORE = 3.0          # and have at least this much of its own vocabulary in the job
STOP = set("""the and for with that this from are was were has have had not but you your our their they them his her its who which
will would can could may might also into over under per than then more most such other any all each both between within across
through about after before during while where when what how why been being being able including include includes etc one two
three new years year based well high key large across present oct nov dec jan feb
mar apr may jun jul aug sep
middle east africa asia europe european latam emea mena apac nordic nordics baltic gulf region regional global international
career built building played management sales strategy strategic executive leadership commercial business partnerships relationships
services senior director head team teams growth role roles company companies""".split())      # places and filler say nothing about which CV to send


STOP |= set("""och att det som för med har till från ett den inte jag var vi på av en är om kan ska skulle hos inom mot under över bland samt eller även
efter innan genom både alla andra några mycket mer mest såsom bland utan sedan
ansvarade ansvarat ansvar ansvarig arbetade arbeta arbete arbetat erfarenhet erfarenheter procent personer år månader fokus ledde ledde
bland bidrog hjälpte deltog drev skapade utvecklade""".split())      # everyday Swedish words and CV filler: they are in every CV and say nothing about which one to send (R126-4)

_EXTRA = frozenset()     # the owner's own name and places, set from the profile by index(): filler that must not steer the choice of CV


def tokens(text, extra=None):
    """The words of a text, lower case, then the pairs of neighbouring words that are not stop words. A letter-spaced heading
    ('S a a S') is single letters and drops out; the same words are in the profile text under it."""
    drop = _EXTRA if extra is None else extra
    words, pairs = [], []
    for part in re.split(r"[\r\n,;|\u2022]+|\s[-\u2013\u2014]\s", (text or "").lower()):       # R131-1: a pair never spans a line, a list item or a heading and the line under it
        run = []
        for w in (x.strip(".-/") for x in re.findall(r"[a-zåäö0-9][a-zåäö0-9+&./-]*", part)):
            if re.fullmatch(r"[\d./-]+", w):          # a number or a date range ('2013-2018') ends a phrase: it is no part of one
                run = []
            elif len(w) > 2 and w not in STOP and w not in drop:
                words.append(w)
                if run and pair_ok(run[-1], w):
                    pairs.append(f"{run[-1]} {w}")
                run = [w]
        run = []
    return words + pairs


def label_of(path, main):
    m = re.search(r"\(([^)]+)\)", path.stem)
    return m.group(1).strip() if m else ("Main CV" if main else path.stem)


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def files(cfg):
    """[(Path, is_main)]: the main CV first, then the versions in the cvs folder (not a copy of the main one)."""
    out, seen = [], set()
    named = (cfg or {}).get("cv_file") or ""
    if named and _pp.P(named).is_file():
        out.append((_pp.P(named), True))
        seen.add(_sha(_pp.P(named)))
    if folder().is_dir():
        for p in sorted(folder().iterdir(), key=lambda p: p.name.lower()):
            if p.is_file() and p.suffix.lower() in EXTS and not p.name.startswith(("~", ".")):
                h = _sha(p)
                if h not in seen:
                    seen.add(h)
                    out.append((p, False))
    return out


def _relname(p):
    """The CV's name relative to the profile folder; the full path when the file lives outside it (cv_file may name any file: it must not raise)."""
    try:
        return str(p.relative_to(_pp.profile_dir())).replace("\\", "/")
    except ValueError:
        return str(p).replace("\\", "/")


def _sig(paths):
    return [[_relname(p), p.stat().st_size, int(p.stat().st_mtime)] for p, _ in paths]


def _build(paths):
    from jf.matching import read_cv
    versions = []
    for p, main in paths:
        rel = _relname(p)
        text, _, note = read_cv({"cv_file": rel})
        counts = {}
        for t in tokens(text):
            counts[t] = counts.get(t, 0) + 1
        versions.append({"file": rel, "label": label_of(p, main), "main": main, "chars": len(text), "note": note, "counts": counts})
    n = len(versions)
    for v in versions:
        # how much more this CV uses a term than the busiest of the others (per 1,000 characters, so a longer CV is not favoured)
        rate = lambda o, t: 1000 * o["counts"].get(t, 0) / max(1, o["chars"])
        w = {t: min(6.0, 3 * (rate(v, t) - max((rate(o, t) for o in versions if o is not v), default=0))) for t in v["counts"]}
        v["weights"] = {t: round(x, 2) for t, x in w.items() if n > 1 and x >= 0.5}
        v["top"] = [t for t, _ in sorted(v["weights"].items(), key=lambda x: (-x[1], -len(x[0]), x[0]))[:14]]
    for v in versions:
        del v["counts"]                                   # only after every version has been compared with every other
    return versions


def index(cfg, force=False):
    """The versions with their own vocabulary, read again when a file was added, replaced or removed (or force). [] with no CV at all."""
    paths = files(cfg) if ENABLED else []
    if not paths:
        return []
    global _EXTRA
    _EXTRA = frozenset(stop_words(cfg) - STOP)
    sig = _sig(paths) + [sorted(_EXTRA)]
    cached = pstate.load_state(CACHE, {})
    if not force and cached.get("sig") == sig and cached.get("versions"):
        return cached["versions"]
    versions = _build(paths)
    try:
        pstate.save_state(CACHE, {"sig": sig, "versions": versions})
    except OSError:
        pass                                              # it is rebuilt at the next redraw; nothing else depends on it
    return versions


def common_terms(texts, share=0.2):
    """Terms found in more than `share` of the job adverts (customer, technology, work ...): they tell nothing about which CV to send."""
    n, df = len(texts), {}
    for t in texts:
        for w in set(tokens(t)):
            df[w] = df.get(w, 0) + 1
    return {w for w, c in df.items() if n >= 20 and c > share * n}


def recommend(title, body, versions, common=frozenset()):
    """{'pick': file, 'scores': {file: points}, 'why': [terms]} for one job, or None when there is only one CV to send."""
    if len(versions) < 2:
        return None
    t_set, b_set = set(tokens(title)), set(tokens(body))
    scores, why = {}, {}
    for v in versions:
        hits = {t: v["weights"][t] * (3 if t in t_set else 1) for t in v["weights"] if (t in t_set or t in b_set) and t not in common}
        scores[v["file"]] = round(sum(hits.values()), 1) if len(hits) >= MIN_TERMS else 0.0      # one stray word is not evidence
        why[v["file"]] = [t for t, _ in sorted(hits.items(), key=lambda x: -x[1])[:3]]
    main = next((v["file"] for v in versions if v["main"]), versions[0]["file"])
    ranked = sorted(scores.items(), key=lambda x: -x[1])
    best, second = ranked[0], ranked[1]
    pick = best[0] if best[1] >= MIN_SCORE and best[1] >= second[1] * MARGIN else main
    return {"pick": pick, "scores": scores, "why": why.get(pick, []) if pick == best[0] and best[1] > 0 else []}


def text_of(cfg, file):
    """The text of one of the versions (by the file name the page sends), or '' when it is not one of them."""
    from jf.matching import read_cv
    for p, _ in files(cfg):
        if _relname(p) == file:
            return read_cv({"cv_file": file})[0]
    return ""


def overview(cfg):
    """For the Settings section: each CV with what makes it different."""
    return [{"file": v["file"], "label": v["label"], "main": v["main"], "chars": v["chars"], "top": v["top"], "note": v["note"]}
            for v in index(cfg)]


# ---- managing the CVs (stage B2): every changing function returns (result, new_cfg) and never writes config.json itself ----
TRASH = "trash"
BAD_CHARS = set('\\/:*?"<>|')


def _words(text):
    return {w for w in re.findall(r"[^\W\d_]+", (text or "").lower()) if len(w) > 2}


def person_name(cfg):
    """The CV owner's name: the first line of the main CV when it looks like a name, else the outreach full_name setting, else ''."""
    cfg = cfg or {}
    said = str((cfg.get("outreach") or {}).get("full_name") or "").strip()
    if said or not cfg.get("cv_file"):               # the setting wins and no file is read for it
        return said
    try:
        f = _pp.P(cfg["cv_file"])
        st = f.stat()
        key = (str(f), st.st_size, int(st.st_mtime))
    except (OSError, ValueError):
        return ""
    if key in _NAME_CACHE:                           # the PDF is parsed once per file version, not at every call
        return _NAME_CACHE[key]
    try:
        from jf.matching import read_cv
        text = read_cv(cfg)[0]
    except Exception as e:
        errlog.warn("cv_list.person_name", e, "The program carried on with a default.")
        text = ""
    found = ""
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        w = line.split()
        if (2 <= len(w) <= 4 and len(line) <= 40 and all(x[:1].isupper() for x in w)
                and re.fullmatch(r"[^\W\d_]+(?:[ '.-]+[^\W\d_]+)+", line) and not (_words(line) & _NOT_A_NAME)):
            found = line
        break
    _NAME_CACHE[key] = found
    return found


_NAME_CACHE = {}
_NOT_A_NAME = {"curriculum", "vitae", "resume", "profile", "summary", "contact", "experience", "education", "skills", "career",
               "personal", "details", "executive", "director", "manager", "curriculum"}


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            if isinstance(k, str):
                yield k
            yield from _strings(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from _strings(v)


def stop_words(cfg):
    """STOP plus the owner's own name words and the words of the profile's places (cities, areas, countries): they say nothing about which CV to send."""
    extra = set(_words(person_name(cfg)))
    for s in _place_names(cfg):
        extra |= _words(s)
    return set(STOP) | extra


def _place_names(cfg):
    """Only names of places: city keys, countries, area names and markets and their spellings. Never every string of the settings (words like 'market')."""
    out = []
    locs = (cfg or {}).get("locations")
    for name, p in (locs.items() if isinstance(locs, dict) else []):
        out.append(name)
        if isinstance(p, dict):
            out += [p.get("country") or ""] + [x for x in (p.get("match") or []) if isinstance(x, str)]
    for a in (cfg or {}).get("areas") or []:
        if isinstance(a, dict):
            out += [a.get("name") or "", a.get("market") or ""] + [x for x in (a.get("match") or []) if isinstance(x, str)]
    return [x for x in out if isinstance(x, str)]


def _rel(p):
    return "cvs/" + p.name


def _row(cfg, p, main):
    from jf.matching import read_cv
    text, _, note = read_cv({"cv_file": _rel(p)})
    code = ("read" if note.startswith("read ") and text else "fail" if note.startswith("could not read") else "none" if note.startswith("no CV has been added") else "")
    if len(text) < 300 and (text or not note or "almost no text" in note):   # P0 walk (18 Nov): a short .txt was called 'a scanned PDF?';
        # a read error ('could not read', 'not installed') keeps its own words
        note = ("Almost no text could be read from this file (a scanned PDF?). Choose a Word file." if p.suffix.lower() == ".pdf"
                else "This file has very little text: a CV needs more for Job Finder to match jobs with it.")   # no count: the reader gives 0 for a short file
        code = "little_pdf" if p.suffix.lower() == ".pdf" else "little"
    return {"file": _rel(p), "name": p.stem, "main": main, "ext": p.suffix.lower().lstrip("."), "chars": len(text),
            "purpose": ((cfg or {}).get("cv_purposes") or {}).get(_rel(p), ""), "note": note,
            "note_code": code}      # R126-1: the page words the note from the catalogue by this code (the English note stays for other readers)


def list_cvs(cfg):
    return [_row(cfg, p, m) for p, m in files(cfg)]


def _trash(path, sub=""):
    """Move a CV into cvs/trash (or cvs/trash/<sub>, which the Removed or replaced count does not look at)."""
    d = folder() / TRASH / sub
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"{datetime.now():%Y%m%d-%H%M%S} {path.name}"
    n = 1
    while out.exists():
        n += 1
        out = d / f"{datetime.now():%Y%m%d-%H%M%S}-{n} {path.name}"
    shutil.move(str(path), str(out))
    return out


REFUSED = "refused"


def refuse(cfg, file):
    """The ONE place a refused file goes (R137-7): cvs/trash/refused, which the "Removed or replaced CVs" count does not look at.
    Used when Settings > CVs refuses a file it cannot open (add) and when the setup wizard takes back a CV it refused. -> (the new path, cfg)."""
    p = _find(cfg, file)
    return str(_trash(p, REFUSED)), dict(cfg or {})


def _same(a, b):
    """Two CV names are the same file on Windows when case, slashes and stray spaces differ (review of 17 Nov 2026: 'cvs/CV.pdf' removed the main 'cvs/cv.pdf')."""
    import os
    n = lambda x: os.path.normcase(os.path.normpath(str(x).strip())) if x else None
    return n(a) is not None and n(a) == n(b)


def tr(key, cfg=None, **fill):
    """A sentence of the CVs part in the profile's language (the catalogue rows cvs.err.*)."""
    return i18n.t(key, i18n.language(cfg), **fill)


def _find(cfg, file):
    p = _pp.P(file or "")
    if p.parent != folder() or not p.is_file():
        raise FileNotFoundError(tr("cvs.err.not_in_folder", cfg))
    return p


def add(cfg, source_path, replace=False):
    src = Path(source_path)
    if src.suffix.lower() not in EXTS:
        raise ValueError(i18n.t("shared.error.wrong_file")["what"])
    if not src.is_file():
        raise FileNotFoundError(tr("cvs.err.file_not_found", cfg))
    folder().mkdir(parents=True, exist_ok=True)
    old = None
    dest = folder() / src.name
    clash = [p for p in folder().iterdir() if p.is_file() and p.stem.lower() == dest.stem.lower() and p.name.lower() != dest.name.lower()]
    if clash:      # the same name with another ending ("CV.docx" beside "CV.pdf") would show as two CVs with one name; replacing never crosses endings
        raise FileExistsError(tr("cvs.err.same_name_other_ending", cfg, name=dest.stem, ext=clash[0].suffix.lstrip('.').upper()))
    if dest.exists():
        if not replace:
            raise FileExistsError(tr("cvs.err.name_exists_replace", cfg))
        old = _trash(dest)
    shutil.copy2(src, dest)
    from jf.matching import read_cv
    got, _, why = read_cv({"cv_file": _rel(dest)})
    if not got and str(why).startswith("could not read"):     # R119-2 (E9-03 for Settings): a Word or PDF file that cannot be opened is not kept
        refuse(cfg, _rel(dest))                                 # R137-7: a refused file is kept apart; it is not a removed or replaced CV
        if old is not None:                                     # the CV it was to replace comes back
            shutil.move(str(old), str(dest))
        raise Damaged(i18n.t("cvs.add.damaged", i18n.language(cfg)))
    cfg = dict(cfg or {})
    if not cfg.get("cv_file") or not _pp.P(cfg["cv_file"]).is_file():
        cfg["cv_file"] = _rel(dest)
    index(cfg, force=True)
    return _row(cfg, dest, cfg["cv_file"] == _rel(dest)), cfg


def rename(cfg, file, new_stem):
    p = _find(cfg, file)
    stem = (new_stem or "").strip()
    if not stem or len(stem) > 100 or BAD_CHARS & set(stem) or stem.startswith(".") or stem.endswith("."):
        raise ValueError(tr("cvs.err.plain_name", cfg))
    dest = p.with_name(stem + p.suffix)
    if dest.name.lower() != p.name.lower() and any(o.is_file() and o != p and o.stem.lower() == stem.lower() for o in folder().iterdir()):
        raise FileExistsError(tr("cvs.err.name_exists", cfg))
    p.rename(dest)
    cfg = dict(cfg or {})
    if _same(cfg.get("cv_file"), file) or _same(cfg.get("cv_file"), _rel(p)):
        cfg["cv_file"] = _rel(dest)
    if file in (cfg.get("cv_purposes") or {}):
        pur = dict(cfg["cv_purposes"])
        pur[_rel(dest)] = pur.pop(file)
        cfg["cv_purposes"] = pur
    return _rel(dest), cfg


def set_main(cfg, file):
    file = _rel(_find(cfg, file))
    cfg = dict(cfg or {})
    cfg["cv_file"] = file
    return file, cfg


def remove(cfg, file):
    p = _find(cfg, file)
    if _same((cfg or {}).get("cv_file"), file) or _same(_rel(p), (cfg or {}).get("cv_file")):
        raise ValueError(tr("cvs.err.main_cannot_remove", cfg))
    out = _trash(p)
    cfg = dict(cfg or {})
    pur = dict(cfg.get("cv_purposes") or {})
    key = next((k for k in pur if _same(k, file) or _same(k, _rel(p))), None)
    if key is not None:
        said = pur.pop(key)
        cfg["cv_purposes"] = pur
        # P0 walk (18 Nov): Undo / Bring back used to lose 'What it is for'; it is kept beside the trash file's name until then.
        # Entries whose trash file is gone (deleted by hand) are dropped here, so the list never grows past the trash itself.
        kept = {k: v for k, v in (cfg.get("cv_trash_purposes") or {}).items() if (Path(out).parent / k).is_file()}
        cfg["cv_trash_purposes"] = dict(kept, **{Path(out).name: said})
    return str(out), cfg


def restore(cfg, trash_name):
    """Undo a remove: a file of cvs/trash goes back to the CVs folder under its own name (the date prefix is dropped); never over an existing file."""
    t = folder() / TRASH / Path(str(trash_name or "")).name
    if not t.is_file():
        raise FileNotFoundError(tr("cvs.err.not_in_trash", cfg))
    back = re.sub(r"^\d{8}-\d{6}(?:-\d+)? ", "", t.name)
    dest = folder() / back
    if dest.exists():
        raise FileExistsError(tr("cvs.err.restore_clash", cfg))
    shutil.move(str(t), str(dest))
    cfg = dict(cfg or {})
    kept = dict(cfg.get("cv_trash_purposes") or {})
    if t.name in kept:                      # its 'What it is for' comes back with it
        cfg["cv_purposes"] = dict(cfg.get("cv_purposes") or {}, **{_rel(dest): kept.pop(t.name)})
        cfg["cv_trash_purposes"] = kept
    return _rel(dest), cfg


def set_purpose(cfg, file, text):
    _find(cfg, file)
    cfg = dict(cfg or {})
    pur = dict(cfg.get("cv_purposes") or {})
    pur[file] = (text or "").strip()
    cfg["cv_purposes"] = pur
    return pur[file], cfg


def sent_to(file, marks):
    """The job keys whose CV was this one: matched on the label (the brackets) or the tailored file's name, never the path."""
    p = Path(file)
    labels = {label_of(p, False), p.stem, p.name}
    out = []
    for key, m in (marks or {}).items():
        m = m or {}
        t = m.get("tailored") or {}
        sent = m.get("cv_sent")
        if isinstance(sent, dict):                      # AZ-6.F20: the CV the person named is a record ({file, label, ...}); "Not sure" names none
            names = {sent.get("label"), Path(sent["file"]).name if sent.get("file") else None}
        else:
            names = {sent}
        got = ({t.get("cv"), t.get("name")} | names) - {None, ""}
        if got & labels:
            out.append(key)
    return out


def private_texts(cfg):
    """Read private text even from a CV that is too short to match jobs. If the CVs cannot be listed, fail closed."""
    from jf.matching import read_cv
    out = []
    try:
        listed = files(cfg)
    except Exception as e:                               # noqa: BLE001
        raise ValueError(tr("cvs.err.nothing_sent", cfg)) from e
    for p, _ in listed:
        text = read_cv({"cv_file": str(p)}, minimum_chars=4)[0]
        if text:
            out.append(text)
    return out


def unreadable_names(cfg):
    """The file names of CVs from which no text can be read (empty, scanned or damaged): skipped by private_texts(), named on screen."""
    from jf.matching import read_cv
    try:
        listed = files(cfg)
    except Exception as e:                                    # noqa: BLE001
        errlog.warn("cv_list.unreadable_names", e, "The program carried on with a default.")
        return []
    return [p.name for p, _ in listed if not read_cv({"cv_file": str(p)})[0]]


from jf.ai import providers as _ai_providers  # noqa: E402  (cv -> ai is downward)
_ai_providers.register_cv_reader(private_texts, person_name)
