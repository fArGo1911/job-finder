"""Reporting: the job-search dashboard (report.html) and the CSV exports, in British English.

The dashboard is one self-contained file. Python embeds the vacancies as data; the page's own script
draws the cards, tabs and filters. Saved / rejected / reviewed marks are kept in the browser's local
storage only. This module presents what the matching engine decided - it changes no score or category."""
import html
import json
import os
import re
from collections import Counter
from pathlib import Path
from datetime import datetime
from urllib.parse import quote_plus

from jf import companies, linkedin, linkedin_search, searches
from jf.core import _web_only, csv_safe, failures
from jf.matching import learning
from jf.tracker import marks as marks_store
from jf import pack_copy
from jf.core import paths
from jf.core import load_json
from jf.profile.state import load_state
from jf.core import errlog

def _named(const, name):
    """A file of the profile, looked up at call time; a test may set the module constant of that name."""
    return globals().get(const) or paths.P(name)


def report_file():
    return _named("REPORT_FILE", "report.html")


def csv_file():
    return _named("CSV_FILE", "results.csv")


def rejected_file():
    return _named("REJECTED_FILE", "rejected.csv")


def __getattr__(name):
    if name in ("REPORT_FILE", "CSV_FILE", "REJECTED_FILE"):
        return {"REPORT_FILE": report_file, "CSV_FILE": csv_file, "REJECTED_FILE": rejected_file}[name]()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def write_csv(jobs, history):
    with csv_file().open("w", newline="", encoding="utf-8-sig") as f:
        w = csv_safe.writer(f)          # adverts are hostile input: no cell becomes a live formula (OWASP CSV Injection)
        w.writerow(["Match score", "Category", "Review reason", "Role type", "Job title", "Employer", "Location",
                    "Country", "Seniority", "Employment type", "Industry", "International scope", "Source", "Found by",
                    "Why it matches", "Gaps and concerns", "Local AI reading", "Assessed with CV", "Published",
                    "First seen", "Last checked", "Vacancy link", "Application link", "LinkedIn link",
                    "LinkedIn alert keyword", "Responsibilities (extract)", "Required experience (extract)",
                    "New this run", "Area", "Assessed by", "All sources and links"])
        for v in jobs:
            w.writerow([v["score"], v["category"], v["review_reason"], v["role_type"], v["title"], v["employer"],
                        v["location"], v["country"], v["seniority"], v["employment_type"], v.get("industry", ""),
                        v["intl"], v["source"], "; ".join(sorted(v["found_by"])), v["good"], v["gaps"], v["ai"],
                        "Yes" if v["cv_assessed"] else "No - no full advert", v["published"],
                        history.get(v["key"], {}).get("first_seen", v["last_checked"]), v["last_checked"], v["url"],
                        v["apply_url"], v.get("linkedin_url", ""), v.get("alert_keyword", ""),
                        v["responsibilities"][:600], v["requirements"][:600], "Yes" if v["new"] else "No",
                        v["area"], v["basis"],
                        " | ".join(f"{r['source']}: {r['url']}" for r in v.get("sources", []))])


def write_rejected(rows):
    with rejected_file().open("w", newline="", encoding="utf-8-sig") as f:
        w = csv_safe.writer(f)          # adverts are hostile input: no cell becomes a live formula (OWASP CSV Injection)
        w.writerow(["Reason", "Job title", "Employer", "Location", "Source", "Link"])
        w.writerows(sorted(rows))


# ---------------------------------------------------- plain-language wording ---

OUTSIDE_QUOTES = re.compile(r';\s(?=(?:[^"]*"[^"]*")*[^"]*$)')
WORDING = [  # (engine phrase starts with, what the card says)
    ("executive-level title", "Executive-level role"),
    ("senior (director / head-of) title", "Director / head-of level"),
    ("regional manager / lead title", "Regional lead or manager level"),
    ("leads a team / sits in leadership", "Leads a team or sits in the leadership group"),
    ("p&l ownership", "Owns a P&L"),
    ("budget / revenue-target ownership", "Owns a budget or revenue target"),
    ("preferred employer", "On your preferred-employer list"),
    ("no team leadership described", "No team leadership described"),
    ("little strategic responsibility described", "Little strategic responsibility described"),
    ("no p&l or budget ownership mentioned", "No P&L or budget ownership mentioned"),
    ("outside your core industries", "Outside your core industries (scored a little lower)"),
    ("not telecom", "Outside telecom"),
    ("advert names none of the experience areas in your cv", "The advert names none of your core experience areas"),
    ("advert text not available", "No advert text was available - open the advert to judge it yourself"),
    ("only a short extract of the advert was available", "Only a short extract of the advert was available"),
]


def plain(item):
    """One engine reason -> one line a person would write."""
    t = item.strip().rstrip(".")
    low = t.lower()
    for start, text in WORDING:
        if low.startswith(start):
            return text
    m = re.match(r'(?i)international responsibility (?:stated in the advert|found by the local ai and checked in the advert) \((.*)\)$', t)
    if m:
        return "International responsibility in the advert: " + m.group(1).replace('"...', "“…").replace('..."', "…”").replace('"', "”")
    m = re.match(r"(?i)(commercial leadership|strategic responsibility) \((.*)\)$", t)
    if m:
        return f"{m.group(1).capitalize()}: {m.group(2)}"
    m = re.match(r"(?i)industry: (.*?) \((.*)\)$", t)
    if m:
        return f"Industry: {m.group(1)[:1].upper() + m.group(1)[1:]}"
    m = re.match(r"(?i)matches your cv: (.*)$", t)
    if m:
        return "Matches your experience in " + m.group(1)
    m = re.match(r"(?i)international scope (unclear|uk-domestic): (.*)$", t)
    if m:
        return f"International scope {m.group(1).lower()} - {m.group(2)}"
    t = re.sub(r"\bcv\b", "CV", t, flags=re.I)
    t = re.sub(r"\bp&l\b", "P&L", t, flags=re.I)
    return t[:1].upper() + t[1:]


def _letters_made():
    """{job key or 'title|employer': day of the newest saved letter}: the job card's 'Letter made' chip (audit J-M7). Never raises: no letters is {}."""
    try:
        from jf.evidence import letter_save
        return letter_save.made_days()
    except Exception as e:                                    # noqa: BLE001 - a card without the chip is better than no page
        errlog.warn("page._letters_made", e, "The program carried on with a default.")
        return {}


def reasons(text):
    return [plain(x) for x in OUTSIDE_QUOTES.split((text or "").strip().rstrip(".")) if x.strip()]


def summary(v, needs_intl=False):
    """A two-sentence, human answer to 'why is this here?'."""
    role = {"Executive responsibility": "An executive-level role", "Regional commercial leadership":
            "A regional commercial leadership role", "Senior functional leadership": "A senior leadership role"}.get(
                v["role_type"], "A role")      # N1: no level is claimed for a role found by the person's own roles ('Your own roles'), whoever the person is
    ind = v.get("industry") or ""
    first = role + (f" in {ind[:1].lower() + ind[1:]}" if ind else "") + "."
    if v.get("details_needed"):
        return ("Only the link was imported, so there is nothing to assess yet. Open the advert and save the page "
                "(Ctrl+S) into the import folder, or add its description with Add a job on the dashboard.")
    if v.get("partial") and v["description"]:
        return first + f" Only part of the advert was saved ({v.get('partial_reason') or 'it looks cut off'}), so it has " \
                       "not been fully assessed - save the whole advert to get a complete assessment."
    if v["info"] == "extract" and str(v.get("basis") or "").startswith("Rule-based"):      # MATCH-TRUST (audit id 88): scored on the extract (W66), so it was assessed
        return first + " Only a short extract of the advert was available; it was assessed on that extract and your CV."
    if v["info"] != "full":
        return first + " Only the title or a short extract was available, so it has not been assessed against your CV."
    if v["intl"] == "Confirmed":
        second = "The advert states international responsibility."
    elif needs_intl:             # the market's config.json setting require_international_scope
        second = "The advert does not make clear whether the role is international - check before applying."
    elif v["role_type"] == "Your own roles" or role == "A role":
        return "" if first == "A role." else first        # N1: no international question for a role found by the person's own roles, nor for a role of no named leadership type (J-M2: such a card never said it was meant for a leader); U-9: a bare 'A role.' says nothing, so no sentence
    else:
        second = "International responsibility is not stated in the advert."
    return first + " " + second


def _lines(v):
    """The advert's responsibilities and requirements as short lines for the card (core.section_lines)."""
    from jf.core import section_lines
    return section_lines(v.get("advert") or v.get("description") or "")


def job_counts(jobs):
    """F2 (stats truth audit, 30 Nov 2026): the Search details numbers (places, match levels, international scope, how assessed) counted over the SAME
    jobs the page ships and the drills open (all of `jobs`, application records included), never over the last search's own stats, which hold fewer."""
    return {"areas": dict(Counter(v["area"] or v["market"] for v in jobs)), "markets": dict(Counter(v["market"] for v in jobs)),
            "categories": dict(Counter(v["category"] for v in jobs)), "intl": dict(Counter(v["intl"] for v in jobs)),
            "basis": dict(Counter(v["basis"] for v in jobs))}


def legacy_carry(v, history):
    """AZ-6.F46: the old title + employer key the page may carry a mark from (page.js copies marks[legacy] to the job's key), or ''. Only a key an
    early version wrote counts: its history entry has no location (the rule of job_finder.legacy, which refuses the rest because the same title
    in another town, or a re-posting, would take the mark). One job per old key: see one_legacy_each."""
    k = v.get("legacy_key") or ""
    h = (history or {}).get(k) if k and k != v.get("key") else None
    return k if isinstance(h, dict) and "location" not in h else ""


def one_legacy_each(records):
    """AZ-6.F46: an old key that two jobs of this list share (the same title and employer in two towns) is carried to neither: which one the old
    mark was made on is not known. Changes the records in place."""
    from collections import Counter
    n = Counter(r.get("legacy") for r in records if r.get("legacy"))
    for r in records:
        if r.get("legacy") and n[r["legacy"]] > 1:
            r["legacy"] = ""
    return records


def job_record(v, history, needs_intl=False):
    sources = [{"source": r["source"], "url": r["url"]} for r in v.get("sources", [])]
    url = v["url"] or next((r["url"] for r in sources if r["url"]), "")
    return {
        "key": v["key"], "legacy": legacy_carry(v, history), "title": v["title"], "employer": v["employer"],
        "location": v["location"], "area": v["area"] or v["market"], "market": v["market"],
        "published": v["published"], "first_seen": history.get(v["key"], {}).get("first_seen", v["last_checked"]),
        "last_published": v.get("last_published", ""), "source_listed": v.get("source_listed", ""),
        "score": v["score"], "category": v["category"], "review_reason": v["review_reason"], "country_only": bool(v.get("place_unclear")), "intl": v["intl"], "near_role": bool(v.get("near_role")),
        "sector_preference": v.get("sector_preference", 1),
        "older_posting": bool(v.get("older_posting")),
        "basis": v["basis"], "cv_assessed": bool(v.get("cv_assessed")), "role_type": v["role_type"], "seniority": v["seniority"],
        "employment_type": v["employment_type"], "industry": v.get("industry", ""), "source": v["source"],
        "sources": sources, "url": url,
        "apply_url": v["apply_url"] if v["apply_url"] != url else "", "linkedin_url": v.get("linkedin_url", ""),
        "alert_keyword": v.get("alert_keyword", ""), "company_page": v.get("company_page", ""),
        "company_site": v.get("company_site", ""), "company_site_check": bool(v.get("company_site_check")),
        "fit": reasons(v["good"]), "concerns": reasons(v["gaps"]),
        "ai": v["ai"], "summary": summary(v, needs_intl), "responsibilities": v["responsibilities"][:900],
        "requirements": v["requirements"][:900], "responsibilities_lines": _lines(v)["resp"], "requirements_lines": _lines(v)["req"], "found_by": sorted(v["found_by"]), "new": bool(v["new"]), "fresh": bool(v.get("fresh", v["new"])),
        "preferred": bool(v.get("preferred")), "full": v["info"] == "full", "learned": v.get("learned", 0), "maybe_same": v.get("maybe_same", ""),
        "earlier": v.get("earlier") or None,      # AZ-6.F2: you decided on this job before, under another listing
        "calc": v.get("calc") or None,
        "advert": (v.get("advert") or v.get("description") or "")[:15000],
    }


def _compact_card(card):
    text = card.get("advert") or card.get("description")
    if not isinstance(text, str) or not text:
        return card
    card = dict(card, advert_length=len(text), advert_preview=text[:1500 if card.get("added") else 700])
    card.pop("advert", None)
    card.pop("description", None)
    return card


def compact_marks(marks):
    """Keep the summary of each saved job in the response and its original advert in the profile."""
    return {key: dict(mark, job=_compact_card(mark["job"]))
            if isinstance(mark, dict) and isinstance(mark.get("job"), dict) else mark
            for key, mark in marks.items()}


def compact_report_adverts(doc, live_marks):
    """Use small cards in the authenticated desktop page, keeping the standalone HTML readable as a file."""
    before, slot, rest = doc.partition('<script type="application/json" id="data">')
    raw, end, after = rest.partition('</script>')
    if not end:
        return doc
    data = json.loads(raw)
    data["jobs"] = [_compact_card(card) for card in data.get("jobs", [])]
    if isinstance(data.get("marks"), dict):
        # A standalone report may be the only remaining copy of a snapshot.
        backed = {key: mark for key, mark in data["marks"].items()
                  if isinstance((live := live_marks.get(key)), dict) and isinstance((job := live.get("job")), dict)
                  and (job.get("advert") or job.get("description"))}
        data["marks"].update(compact_marks(backed))
    return before + slot + json.dumps(data, ensure_ascii=False).replace('</', '<\\/') + end + after


from jf import i18n  # noqa: E402
from jf import dynamic_words as _dw  # noqa: E402

_LANG = ""          # the report's language, set by write_report; the details paragraphs below are written once with it

# Health step 11 (audit section 7): the Settings tab where the rule behind a rejection reason is changed; a reason with no tab of its own gets no button
WHY_RULES = (("your exclude word", "leave-out"), ("outside your search area", "places"), ("recruiter advert names no place inside your search area", "places"))


def why_key(reason):
    """The counted part of a rejection reason (job_finder.reject counts reason.split(':')[0]; a detail in brackets is the advert's own value)."""
    return re.sub(r" \((?:published|last seen)[^)]*\)$", "", str(reason or "").split(":")[0]).strip()


def why_rule_tab(reason):
    k = why_key(reason)
    return next((tab for start, tab in WHY_RULES if k.startswith(start)), "")


def why_rows(rejected, near):
    """One row per rejection reason: 'n x reason', 'Show them' when every advert with that reason is in the filtered-out table below (so the list
    equals the number), 'Change the rule' when a setting of the person's decides it. Numbers are the search's own counts, never recounted here."""
    e = html.escape
    in_table = Counter(why_key(n.get("reason")) for n in near or ())
    out = []
    for r, n in Counter(rejected or {}).most_common():
        k = why_key(r)
        show = (f" <button class='btn small' data-why-show='{e(k, True)}' title='{e(i18n.t('why.show_tip', _LANG or None))}'>"
                f"{e(i18n.t('why.show', _LANG or None))}</button>") if n and in_table.get(k) == n else ""
        tab = why_rule_tab(r)
        change = (f" <a href='#' class='btn small' data-tab='profile' data-openstab='{tab}'>{e(i18n.t('why.change', _LANG or None))}</a>") if tab else ""
        out.append(f"<li>{n:,} &times; {e(_dw.say(r, _LANG))}{show}{change}</li>")
    return "".join(out)


def _geo_or_none(cfg):
    """The person's places, so a job titled like an alert's search word in one of them counts as read right (Health 4b)."""
    try:
        from jf.profile.geo import Geo
        return Geo(cfg)
    except Exception as e:
        errlog.warn("page._geo_or_none", e, "Only countries and words such as 'Area' counted as places.")
        return None


def misread_block(misread, _tx, days=45):
    """Health 4b: the jobs the last search read wrongly from alert e-mails, each with the title it was shown under and its right
    title and employer; the count in the heading is the number of rows in the list. The next search reads the e-mails again."""
    if not misread:
        return ""
    e = html.escape

    def item(g):
        link = f" <a href='{e(g['url'], True)}' target='_blank' rel='noopener'>Open</a>" if g.get("url") else ""
        rej = "; " + e(_tx("li.misread_rejected")) if g["was_rejected"] else ""
        return (f"<li><b>{e(g['title'])}</b>{' &ndash; ' + e(g['employer']) if g['employer'] else ''}"
                f" <span class='when'>{e(_tx('li.misread_was'))} &ldquo;{e(g['was_title'][:60])}&rdquo;{rej}</span>{link}</li>")
    items = "".join(item(g) for g in misread)
    rows = sum(len(g.get("_rows", [])) for g in misread)      # the Imported total counts rows: say how many lines these jobs are
    lines = " " + e(_tx("li.misread_rows").format(rows=rows)) if rows != len(misread) else ""
    return (f"<details class='allprob' id='misread' open><summary><b>{len(misread)}</b> &times; {e(_tx('li.misread_sum'))}"
            f" <button class='btn small' data-runfree='1'>{e(_tx('next.search_free'))}</button></summary>"
            f"<p class='when'>{e(_tx('li.misread_why'))}{lines} {e(_tx('li.misread_next_one') if days == 1 else _tx('li.misread_next').format(days=days))}</p><ul>{items}</ul></details>")


def imports_panel(records, folder_name, _tx=None, misread=None, days=45, *, cfg=None, diagnostics=None):
    """Show import outcomes with working actions and pass their technical details to Health."""
    from jf import health_actions
    e = html.escape
    lang = _LANG or None
    how = " ".join([i18n.t("tech.imp_how", _LANG or None, dir=e(folder_name)), i18n.t("tech.imp_how2", _LANG or None), i18n.t("tech.imp_how3", _LANG or None)])
    if not records:
        return (f"<details class='diag' id='imports'><summary>{_tx('li.imported_none') if _tx else 'Imported by you (0)'}</summary>"
                f"<p class='when'>{how}</p></details>",
                f"LinkedIn: nothing imported yet. {how}")
    full = sum(1 for r in records if r["description"] == "complete")
    partial = sum(1 for r in records if r["description"] == "partial")
    failed = sum(1 for r in records if r["outcome"] == "not imported")
    # 18 Nov 2026 (the owner: every section needs an action): the imports are grouped by what happened to them, and each group says what
    # you can do - nothing (the same job came in twice), change the places you search, look at the jobs, save one the rules
    # dropped, or open one that could not be read. A 300-row log of every alert e-mail is no use to anyone.
    groups = {}
    # Health 4b: a job the rules judged on a shifted row is listed once, in the 'read wrongly' block; a shifted row that was only
    # 'the same job as another imported file' stays in its group under its right title and employer (its place is not known)
    judged = [g for g in (misread or []) if g.get("judged")]
    listed = {id(x) for g in judged for x in g.get("_rows", [])}
    right = {k: v for g in (misread or []) if not g.get("judged") for k, v in g.get("_fixed", {}).items()}
    for r in records:
        if id(r) in listed:
            continue
        if id(r) in right:
            r = dict(r, title=right[id(r)][0], employer=right[id(r)][1], location="")
        o = r["outcome"] or ""
        if o.startswith("same job as another"):
            key, label, act = "dup", "The same job came in more than once (the fuller copy was used)", "none"
        elif o.startswith("not assessed: outside your search area"):
            place = o[o.find("(") + 1:o.rfind(")")] if "(" in o else "elsewhere"
            key, label, act = "area", "Outside your search area", "area"
            r = dict(r, location=(r["location"] or place))
        elif o.startswith("rejected:"):
            reason = o[len("rejected:"):].strip().split(":")[0].strip()
            key, label, act = "rej:" + reason, f"Left out by the rules: {reason}", "save"
        elif o.startswith("shown in"):
            where = "Title only" if "Title only" in o else "Needs review" if "Needs review" in o else "New matches"
            key, label, act = "shown:" + where, f"Shown in {where}", "tab:" + {"Title only": "titleonly", "Needs review": "review", "New matches": "new"}[where]
        elif o == "not imported":
            key, label, act = "fail", i18n.t("li.import_failed", lang), "open"
        else:
            key, label, act = "other:" + o[:40], o[:80] or "No outcome", "open"
        url = _web_only(str(r.get("url") or "").strip())
        name = r.get("file") or ""
        manual = None
        if key == "fail" and cfg is not None and Path(name).suffix.lower() == ".txt":
            candidate = health_actions.find_import_file(cfg, name)
            if (candidate is not None and candidate.resolve() == candidate.absolute()
                    and sum((folder / name).is_file() for folder in health_actions.import_folders(cfg)) == 1):
                manual = name
        if diagnostics is not None and (key == "fail" or r.get("problems")):
            diagnostics.append({"file": name, "problems": r.get("problems") or []})
        if (act == "open" and not (url or manual)) or (act == "save" and not url):
            continue
        r = dict(r, url=url, manual=manual)
        g = groups.setdefault(key, {"label": label, "act": act, "rows": []})
        g["rows"].append(r)

    def import_row(r, act):
        url = r["url"]
        link = (f" <a href='{e(url, True)}' target='_blank' rel='noopener' data-i18n='report.file.link'>"
                f"{e(i18n.t('report.file.link', lang))}</a>") if url else ""
        save = ""
        if act == "save" and url:
            payload = json.dumps({"title": r["title"], "employer": r["employer"], "location": r["location"], "url": url,
                                  "source": "LinkedIn (imported by you)"}, ensure_ascii=False)
            save = f" <button class='btn small' data-nearsave='{e(payload, True)}' title='Put it on your Apply list'>Save it</button>"
        remove = (f" <button type='button' class='btn small' data-hact='remove_file' data-hfile='{e(r['manual'], True)}'"
                  f" data-i18n='hc.act.remove_file' hidden>{e(i18n.t('hc.act.remove_file', lang))}</button>") if r["manual"] else ""
        local = " data-import-local hidden" if r["manual"] and not url else ""
        label = r["title"] or r.get("file") or i18n.t("li.import_failed", lang)
        where = (" &ndash; " + e(r["employer"]) if r["employer"] else "") + (" · " + e(r["location"]) if r["location"] else "")
        return f"<li{local}><b>{e(label)}</b>{where}{link}{save}{remove}</li>"

    gone = {"area": "Add the place to Settings > Cities if you want these.", "save": "Wrong? Save it to your Apply list."}
    blocks = []
    if "area" in groups:       # one group for every place outside the area, the biggest places named in its heading
        places = {}
        for r in groups["area"]["rows"]:
            places[r["location"]] = places.get(r["location"], 0) + 1
        top = ", ".join(f"{p} {n}" for p, n in sorted(places.items(), key=lambda kv: -kv[1])[:4])
        groups["area"]["label"] = f"Outside your search area ({top}{', ...' if len(places) > 4 else ''})"
    for key, g in sorted(groups.items(), key=lambda kv: -len(kv[1]["rows"])):
        act = g["act"]
        rows = g["rows"]
        if act == "none":
            rows = [r for r in rows if r["url"]]
            if not rows:
                blocks.append(f"<p class='when'><b>{len(g['rows'])}</b> &times; {e(g['label'])}</p>")
                continue
        if act == "area":
            button = " <button class='btn small' data-sug-titles='1' title='Open Settings, where the places are'>Open Settings</button>"
        elif act.startswith("tab:"):
            button = f" <button class='btn small' data-tab='{act[4:]}'>Show them in Decide</button>"
        else:
            button = ""
        items = "".join(import_row(r, act) for r in rows[:60]) + (f"<li class='when'>and {len(rows) - 60} more</li>" if len(rows) > 60 else "")
        guidance = f"<p class='when'>{e(gone[act])}</p>" if act in gone else ""
        local = " data-import-local hidden" if all(r["manual"] and not r["url"] for r in rows[:60]) else ""
        blocks.append(f"<details class='allprob'{local}{' open' if key == 'fail' else ''}>"
                      f"<summary><b>{len(g['rows'])}</b> &times; {e(g['label'])}{button}</summary>{guidance}<ul>{items}</ul></details>")
    if _tx:
        summary = (_tx("li.imported_sum_f") if failed else _tx("li.imported_sum")).format(n=len(records), full=full, partial=partial, failed=failed)
    else:
        summary = (f"Imported by you ({len(records)}: {full} with the full advert, {partial} partial"
                   f"{', ' + str(failed) + ' could not be read' if failed else ''})")
    count = len(diagnostics or [])
    health = (f"<p class='when'><span data-i18n-key='li.import_health_count' data-i18n-fill='{{&quot;n&quot;:{count}}}'>"
              f"{e(i18n.t('li.import_health_count', lang, n=count))}</span> "
              f"<button type='button' class='btn small' data-tab='health' data-jumpto='hl-import-diagnostics' "
              f"data-i18n='stats.health_open'>{e(i18n.t('stats.health_open', lang))}</button></p>") if count else ""
    panel = (f"<details class='diag' id='imports'{' open' if failed else ''}><summary>{e(summary)}</summary>"
             f"<p class='when'>{how}</p>{health}{misread_block(judged, _tx, days) if _tx else ''}{''.join(blocks)}</details>")
    line = (f"LinkedIn: {len(records)} imported by you ({full} full advert{'s' if full != 1 else ''}"
            f"{', ' + str(partial) + ' partial' if partial else ''}{', ' + str(failed) + ' could not be read' if failed else ''})"
            f" &middot; <a data-tech='imports'>details</a>")
    return panel, line


def recruiters_panel(jobs):
    """Recruiters and executive-search firms for the dashboard's Recruiters tab: (rows, one-line summary).
    Each firm is in one of three groups:
      auto    - read in every search (its own vacancy page or job feed)
      manual  - has a vacancy page Job Finder cannot read (JavaScript-only or refuses automated reading): you check it
      contact - executive search with nothing published: you contact the firm or its consultants"""
    from jf import recruiters
    from jf.tracker import contacts
    rows = recruiters.panel_rows(jobs)
    if not rows:
        return [], ""
    by_firm = contacts.index(contacts.load()[0])
    out = []
    for r in rows:
        auto = bool(r.get("active")) and r.get("kind") in recruiters.READ_KINDS
        feed = str(r.get("feed") or "")
        vac = feed if feed.startswith("http") else (f"https://{feed}/jobs" if feed else "")
        out.append({"name": r["name"], "market": r.get("market", ""), "specialism": r.get("specialism", ""), "note": r.get("note", ""),
                    "group": "auto" if auto else "manual" if vac else "contact", "website": r.get("website", ""), "vacancies": vac,
                    "people": ("https://www.linkedin.com/search/results/people/?keywords="
                               + quote_plus(f'"{r["name"]}" (recruiter OR consultant OR partner OR headhunter)')),
                    "listed": r.get("listed"), "kept": r["kept"] if auto else None, "matches": r["matches"] if auto else None,
                    "error": r.get("error", "") if auto else "", "last_success": r.get("last_success", "") if auto else "",
                    "known": [contacts.slim(p) for p in contacts.for_employer(by_firm, r["name"])[:8]]})
    read = [r for r in out if r["group"] == "auto"]
    rm = sum(r['matches'] for r in read)
    rspec = html.escape(json.dumps({"title": "Relevant jobs from recruiters", "rel": 1, "grp": "recruiters"}), True)
    line = (f"Recruiters: {len(read)} read automatically, {sum(r['kept'] for r in read)} roles kept, "
            + (f"<button class='cellact' data-drill='{rspec}' title='Show these jobs'>{rm} matches</button>" if rm else "0 matches")
            + f"; {sum(1 for r in out if r['group'] == 'manual')} to check yourself")
    return out, line


PAID_SOURCE = linkedin_search.SOURCE


def paid_value(jobs, spent):
    """What the paid LinkedIn searches add to the matches on the dashboard now: found by them at all, found by them
    ONLY (no free source has the job), and what each of those cost across all paid runs so far."""
    matches = [v for v in jobs if v.get("category") in ("Excellent match", "Good match", "Potential match")]
    names = [{s["source"] for s in v.get("sources", [])} or {v.get("source", "")} for v in matches]
    by_paid = sum(1 for n in names if PAID_SOURCE in n)
    only = [v for v, n in zip(matches, names) if n == {PAID_SOURCE}]
    strong = sum(1 for v in only if v["category"] in ("Excellent match", "Good match"))
    return {"matches": len(matches), "by_paid": by_paid, "only": len(only), "only_good": strong,
            "per_only": (spent / len(only)) if only else None}


def li_search_panel(cfg, jobs=(), _tx=None):
    """'LinkedIn Search Automation': the generated searches, what each brought in, costs, errors, suggestions."""
    e = html.escape
    pd = linkedin_search.panel_data()
    data, log, stats = pd["data"], pd["log"], pd["stats"]
    if not data:
        return ("<details class='diag' id='li-search'><summary data-i18n=\"li.unset_title\">" + (_tx('li.unset_title') if _tx else "LinkedIn Search Automation (not set up yet)") + "</summary>"
                "<p class='when' data-i18n=\"li.unset_body\">" + (_tx('li.unset_body') if _tx else "Press check cost (More menu) to generate your searches from your profile and CV. Nothing is spent until you confirm a cost.") + "</p></details>", "")
    cfg_ls = linkedin_search.settings(cfg)
    _tx = _tx or (lambda k: html.escape(i18n.t(k)))             # sv14f: every word of this panel is a catalogue row
    allv = data["searches"]
    on = [s for s in allv if s.get("enabled")]
    custom = sum(1 for s in allv if s.get("origin") == "custom")
    log = [r for r in log if isinstance(r, dict)]                # a run entry may lack a key (an older or hand-made log): read each key with a default
    log = [{"when": "", "status": "", "n_items": 0, **r} for r in log]
    last = log[-1] if log else None
    per = [stats.get(s["id"], {}) for s in allv]
    new, dup, match = (sum(p.get(k, 0) for p in per) for k in ("new", "duplicates", "matches"))
    uq, wd = stats.get("_unique") or {}, stats.get("_window_days")
    win = lambda one, many: one if wd <= 1 else many.replace("{d}", str(wd))       # 'the last day' / 'the last 14 days'
    wd_set = isinstance(wd, int) and not isinstance(wd, bool) and wd > 0
    # keep_days 0: no paid result is kept or counted, so no window is named (narrow Opus pass on fd65b0de)
    wd_none = isinstance(wd, int) and not isinstance(wd, bool) and wd <= 0
    if "matches" in uq:                  # each job once over the keep period, not a sum over searches (a job found by two counted twice)
        dup, match, new = uq["duplicates"], uq["matches"], uq.get("new", new)
    discovered = last["n_items"] if last else 0
    totals = linkedin_search.receipt_totals(log)
    spent = totals["known_cost_usd"]
    last_pending = last is not None and last.get("charge_pending_since") is not None
    any_pending = any(r.get("charge_pending_since") is not None for r in log)
    last_cost = (_tx('lis.v_cost_pending') if last_pending else
                 _tx('lis.v_cost_last').replace("{x}", linkedin_search.charge_amount((last or {}).get("cost_usd") or 0, 4)))
    all_cost = _tx('lis.v_cost_all_pending' if any_pending else 'lis.v_cost_all').replace("{x}", linkedin_search.charge_amount(spent, 4))
    est = linkedin_search.estimate(len(on), cfg)
    errors = [f"{r['when'][:16]}: {r['error']}" for r in log[-5:] if r.get("error")]
    usd = lambda x, nd=4: f"{x:.{nd}f}"
    cards = [(_tx('lis.c_searches'), _tx('lis.v_gen').replace("{n}", str(len(allv))).replace("{c}", str(custom)) + "<br>" + _tx('lis.v_on').replace("{n}", str(len(on)))),
             (_tx('lis.c_last'), (f"{e(last['when'][:16].replace('T', ' '))}<br>{e(last['status'])}" if last else _tx('lis.none_yet'))),
             (_tx('lis.c_disc'), f"{discovered:,}<br>{_tx('lis.v_disc_sub')}"),
             (_tx('lis.c_new'), f"{new}<br>{_tx('lis.v_new_sub')}"),
             (_tx('lis.c_dup'), f"{dup}<br>{win(_tx('lis.v_dup_sub_window_one'), _tx('lis.v_dup_sub_window')) if 'matches' in uq and wd_set else _tx('lis.v_dup_sub')}"),
             (_tx('lis.c_rel'), f"{match}<br>{win(_tx('lis.v_rel_sub_window_one'), _tx('lis.v_rel_sub_window')) if 'matches' in uq and wd_set else _tx('lis.v_rel_sub')}"),
             (_tx('lis.c_cost'), last_cost + "<br>" + all_cost
                      + ("<br>" + _tx('lis.v_cost_next').replace("{x}", usd(est['most_usd'], 3)) if linkedin_search.paid_on(cfg) else "")),   # no price line while paid searches are off (U-35)
             (_tx('lis.c_errors'), f"{len(errors)}" if errors else _tx('lis.none'))]
    pv = paid_value(jobs, spent)
    worth = (_tx('lis.worth').replace("{by}", str(pv['by_paid'])).replace("{matches}", str(pv['matches'])).replace("{only}", str(pv['only'])).replace("{good}", str(pv['only_good']))
             + (_tx('lis.worth_each').replace("{x}", usd(pv['per_only'], 3)) if pv["per_only"] is not None else ""))
    cards.insert(6, (_tx('lis.c_adds'), _tx('lis.v_adds1').replace("{n}", str(pv['only'])) + "<br>" + _tx('lis.v_adds2')
                     + (f"<br>{_tx('lis.v_each').replace('{x}', usd(pv['per_only'], 3))}" if pv["per_only"] is not None else "")))
    kpi = "".join(f"<div class='tile cov'><b style='font-size:13px'>{t}</b><div style='font-size:15px;line-height:1.4'>{v}</div></div>"
                  for t, v in cards)
    rows, cat = [], None
    for s in allv:
        if s["category"] != cat:
            cat = s["category"]
            rows.append(f"<tr><td colspan='9'><b>{e(cat)}</b></td></tr>")
        st = stats.get(s["id"], {})
        link = searches.linkedin_url(s["query"], s["location"], cfg_ls["published_within"])
        verdict = (f"<br><span class='chip warn' title='{_tx('lis.chip_none_tip')}'>{_tx('lis.chip_none')}</span>"
                   if s.get("enabled") and st.get("discovered", 0) >= 20 and st.get("matches", 0) == 0
                   else f"<br><span class='chip good'>{_tx('lis.chip_prod')}</span>" if st.get("matches", 0) >= 2 else "")
        switch = (f"<button class='btn small sw{' on' if s.get('enabled') else ''}' data-srch='{e(s['id'], True)}' data-on='{1 if s.get('enabled') else 0}' "
                  f"title='{_tx('lis.sw_tip_off') if s.get('enabled') else _tx('lis.sw_tip_on')}'>{_tx('lis.on') if s.get('enabled') else _tx('lis.off')}</button>")
        rows.append(
            f"<tr class='{'ok' if s.get('enabled') else ''}'><td>{switch}{verdict}</td>"
            f"<td title='{e(s['id'], True)}'>{e(s['geography'])} &middot; {e(s['form'])}<br><span class='when'>{e(s.get('about', ''))}</span></td>"
            f"<td title='{e(s['query'], True)}'>{e(s['query'][:90])}{'…' if len(s['query']) > 90 else ''}<br><span class='when'>{e(s['location'])}</span></td>"
            f"<td>{st.get('discovered', '–')}</td><td>{st.get('kept', '–')}</td><td>{st.get('new', '–')}</td>"
            f"<td>{st.get('duplicates', '–')}</td><td>{st.get('matches', '–')}</td>"
            f"<td class='nw'><a href='{e(link, True)}' target='_blank' rel='noopener'>{_tx('lis.open_li')}</a></td></tr>")
    def sug_li(x):
        btn = ((f" <button class='btn small' data-srch='{e(x['id'], True)}' data-on='1'>{_tx('lis.sw_it_off')}</button>" if x["action"] == "off" else
                f" <button class='btn small' data-sug-titles='1' title='{_tx('lis.open_titles_tip')}'>{_tx('lis.open_titles')}</button>"))
        return f"<li>{e(x['text'])}{btn}</li>"
    sug = "".join(sug_li(x) for x in pd["suggestion_actions"]) or f"<li>{_tx('lis.sug_none')}</li>"
    err = "".join(f"<li class='bad'>{e(x)}</li>" for x in errors) or f"<li>{_tx('lis.none').capitalize()}.</li>"
    _fill = dict(on=len(on), all=len(allv), when=last["when"][:10] if last else "")
    panel_sum = (_tx("li.panel_sum_run") if last else _tx("li.panel_sum_none")).format(**_fill)
    intro = " ".join((_tx('lis.i1'), _tx('lis.i2'), _tx('lis.i2b'), _tx('lis.i3'), _tx('lis.i4'), _tx('lis.i5'), _tx('lis.i6')))
    panel = f"""<details class='diag' id='li-search'><summary>{panel_sum}</summary>
<p class='when'>{intro}</p>
<p><b>{_tx('lis.worth_q')}</b> {e(worth)}. {_tx('lis.worth_tail')}</p>
<div class='tiles' style='grid-template-columns:repeat(4,minmax(0,1fr))'>{kpi}</div>
<h3>{_tx('lis.h_errors')}</h3><ul>{err}</ul>{("<p><button class='btn small' data-copy='" + e(chr(10).join(errors), True) + "'>" + _tx('lis.copy') + "</button></p>") if errors else ""}
<h3>{_tx('lis.h_sug')}</h3><ul>{sug}</ul>
<h3>{_tx('lis.h_searches')}{win(_tx('lis.h_searches_window_one'), _tx('lis.h_searches_window')) if wd_set else _tx('lis.h_searches_window_none') if wd_none else ''}</h3><table><thead><tr><th>{_tx('lis.th_on')}</th><th>{_tx('lis.th_geo')}</th><th>{_tx('lis.th_terms')}</th><th>{_tx('lis.th_disc')}</th><th>{_tx('lis.th_kept')}</th><th>{_tx('lis.th_new')}</th>
<th>{_tx('lis.th_dups')}</th><th>{_tx('lis.th_matches')}</th><th>{_tx('lis.th_link')}</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
<h3>{_tx('lis.h_add')}</h3><p class='lisadd'><input id='lis-words' maxlength='200' placeholder='{_tx('lis.add_words')}' aria-label='{_tx('lis.add_words')}'>
<input id='lis-place' maxlength='100' placeholder='{_tx('lis.add_place')}' aria-label='{_tx('lis.add_place')}'>
<button class='btn small' data-lis-add='1'>{_tx('lis.add')}</button> <button class='btn small' data-lis-regen='1' title='{_tx('lis.regen_tip')}'>{_tx('lis.regen')}</button></p></details>"""
    last_line = _tx('lis.line_never')
    if last:
        last_key = 'lis.line_charge_pending' if last_pending else 'lis.line_last_one' if last['n_items'] == 1 else 'lis.line_last'
        last_line = (_tx(last_key).replace("{d}", e(last['when'][:10])).replace("{n}", f"{last['n_items']:,}")
                     .replace("{c}", linkedin_search.charge_amount(last.get('cost_usd') or 0, 4)))
    line = (_tx('lis.line_on').replace("{on}", str(len(on))).replace("{all}", str(len(allv))) + " &middot; " + last_line
            + (f" &middot; <b><button class='cellact' data-drill='{e(json.dumps({'title': html.unescape(_tx('stat.t.paid_only')), 'rel': 1, 'paid': 1}, ensure_ascii=False), True)}' title='{_tx('lis.show')}'>{_tx('lis.line_only').replace('{only}', str(pv['only'])).replace('{matches}', str(pv['matches']))}</button> {_tx('lis.line_only2')}</b>"
               + (" " + _tx('lis.line_each').replace("{x}", usd(pv['per_only'], 3)) if pv["per_only"] is not None else "") if pv["matches"] else "")
            + f" &middot; <a data-tech='li-search'>{_tx('lis.details')}</a>")
    try:      # the on/off switch on the settings page
        from jf.linkedin_search import paid_on
        off = not paid_on(load_json(paths.P("config.json"), {}))
    except (ValueError, OSError):
        off = True
    if off:
        line = (_tx('lis.line_off') + " &middot; "
                + (_tx('lis.line_lr').replace("{d}", e(last['when'][:10])) if last else _tx('lis.line_never2'))
                + f" &middot; <a data-tech='li-search'>{_tx('lis.details')}</a>")
    return panel, line


# ------------------------------------------------------------------- the page ---

def _static(name):
    """The page style and page script live in jf/web/static (R.2 M7b); read back byte for byte, so report.html is unchanged."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", *name.split("/")), encoding="utf-8", newline="") as f:
        return f.read()


CSS = _static("css/page.css")

JS = _static("js/page.js")

JS_MADE = _static("js/made_page.js")            # S31 Made for jobs, loaded first so page.js can draw it
JS_INFO = _static("js/info_pop.js")                 # the shared info button and its popover, loaded before every page that uses it
JS_CHIPS = _static("js/chips.js")                   # ON06 the shared suggestion chip (jf/suggested.py), loaded before every page that uses it
JS_EXPERIENCE = _static("js/experience_page.js")     # S73 Your experience, loaded first so page.js can draw it
JS_REPORTS = _static("js/reports_page.js")      # S32 the Reports page, loaded first so page.js can draw it
JS_DATA = _static("js/data_page.js")            # P7.2 / WIRE.3 Your data: Delete all my data and the earlier-version card, loaded before page.js
JS_NOTE = _static("js/note_page.js")            # S80 / P5.9 the short note to a person, loaded before follow_page.js, which opens it from People
JS_FOLLOW = _static("js/follow_page.js")      # BM.1 / S68 the Follow up board, To do, People and Interview questions, loaded before page.js


_SCRIPTS = ("JS_INFO", "JS_CHIPS", "JS_EXPERIENCE", "JS_REPORTS", "JS_MADE", "JS_DATA", "JS_NOTE", "JS_FOLLOW", "JS")      # the order the page loads them in
_BLOCK_OLD = re.compile(r"<script>(?:(?!</script>).)*</script>(?:<script>(?:(?!</script>).)*</script>){6}", re.S)       # a page written before the markers
_BLOCK = re.compile(r"<!--jf-js:[0-9a-f]+-->.*?<!--/jf-js-->", re.S)


def _scripts():
    return "".join(f"<script>{globals()[n]}</script>" for n in _SCRIPTS)


def script_stamp():
    import hashlib
    return hashlib.sha1(_scripts().encode("utf-8")).hexdigest()[:12]


def script_block():
    """The page's own scripts, between markers that carry a stamp of their text, so a later program version can swap in its own (walk R57-1b).
    The page template writes the same text out by hand (tests/test_walkfix1.py keeps the two the same)."""
    return f"<!--jf-js:{script_stamp()}-->{_scripts()}<!--/jf-js-->"


def refresh_scripts(page_html):
    """A report.html written by an older version still embeds that version's scripts: after an update a fixed script never reached the page until the next search.
    Put this version's scripts in. A page with nothing recognisable is returned unchanged."""
    fresh = script_block()
    if fresh in page_html:
        return page_html
    for rx in (_BLOCK, _BLOCK_OLD):
        if rx.search(page_html):
            return rx.sub(lambda m: fresh, page_html, count=1)
    return page_html


def _when_text(d, lang):
    """'25 November 2026, 16:00' in English, '25 november 2026, 16:00' in Swedish: the month name comes from the catalogue (R114-5)."""
    from jf import i18n
    months = i18n.t("fmt.months", lang).split(",")
    name = months[d.month - 1] if len(months) == 12 else f"{d:%B}"
    return f"{d.day} {name} {d.year}, {d:%H:%M}"


def _short_when(iso):
    """'2026-11-12T07:00:31' -> '12 Nov, 07:00' (the failing-sources list)."""
    try:
        d = datetime.fromisoformat(str(iso))
        return f"{d.day} {d:%b}, {d:%H:%M}"
    except ValueError:
        return str(iso)


RUN_ID = ""      # B2 (audit 20): set by the search that draws the page; the same id is in last_results.json


def page_run_id(text):
    """The run id a drawn page carries ('' for a page drawn outside a search, or by an older version)."""
    i = text.find("<!--jf-run:")
    j = text.find("-->", i) if i >= 0 else -1
    return text[i + 11:j] if j > 0 else ""


def out_of_step(page_text, results):
    """True when last_results.json is from a different search than the page (a search was stopped between the two writes)."""
    rid = (results or {}).get("run_id") or ""
    return bool(rid) and bool(page_text) and page_run_id(page_text) != rid


def search_health_rows(cfg, jobs, marks, lang=""):
    """The Statistics rows of SEARCH-HEALTH-01 (jf/search_health.py): one per saved search, from the jobs, the marks, searches.json and the paid runs the profile
    keeps. Only the runs of the days saved adverts are kept count towards cost, so cost and adverts cover the same days. Reads files; writes nothing."""
    from datetime import timedelta
    from jf import search_health
    saved = (searches.load() or {}).get("searches", [])
    runs = linkedin_search.own_runs(load_state("apify_log", {"runs": []}).get("runs", []))   # Health 4c
    since = (datetime.now() - timedelta(days=linkedin_search.settings(cfg).get("keep_days", 14))).isoformat(timespec="seconds")
    return search_health.health(jobs, marks, saved, runs=runs, since=since, lang=lang)


def _contacts_skipped():
    """True when the person skipped the LinkedIn file in setup and has not added it since (jobs then say how to add it)."""
    try:
        from jf import contacts_wizard
        return contacts_wizard.skipped()
    except Exception as e:      # noqa: BLE001 - a missing hint must never stop the report
        errlog.warn("page._contacts_skipped", e, "The page was drawn without the hint.")
        return False


def write_report(cfg, jobs, statuses, ai_status, stats, history=None, near_misses=None, when=None):
    global _LANG
    from jf import i18n as _i18n_l
    _LANG = _i18n_l.language(cfg)
    e = html.escape
    when = when or _when_text(datetime.now(), _LANG)
    history, near = history or {}, near_misses or []
    _jc = job_counts(jobs)
    stats = dict(stats, **{k: _jc[k] for k in ("areas", "categories", "intl", "basis")})      # F2: one count for the number and its list
    li = cfg.get("linkedin", {})
    area_names = [a["name"] for a in cfg.get("areas", [])] or list(cfg.get("locations") or [])      # a profile with no 'locations' yet writes a page with no places, it does not stop
    locs = cfg["locations"] if isinstance(cfg.get("locations"), dict) else {}
    saved_marks = marks_store.load()
    # who you know: your LinkedIn connections export (local file), matched on the employer and on the recruiter
    from jf import recruiters as recruiters_mod
    from jf.tracker import contacts
    people, people_file = contacts.load(contacts.own_places(cfg))
    by_firm = contacts.index(people)
    records = []
    from jf.cv import manager as cvs
    from jf.cv import tailor
    cv_versions = cvs.index(cfg)               # the main CV and the versions in the cvs folder, re-read when a file changed
    cv_text_of = lambda v: (v.get("advert") or v.get("description") or "") + " " + (v.get("requirements") or "")
    cv_common = cvs.common_terms([cv_text_of(v) for v in jobs]) if len(cv_versions) > 1 else frozenset()
    for v in jobs:
        rec = job_record(v, history, bool(locs.get(v["market"], {}).get("require_international_scope")))
        rec["cv"] = cvs.recommend(v.get("title", ""), cv_text_of(v), cv_versions, cv_common)
        if rec["cv"]:
            rec["cv"].pop("scores", None)          # the card shows the name and the reason; the numbers stay out of the page
        rec["tailor"] = tailor.must_summary(v["key"])       # '3 of 6 must-haves are a No for you', once an essence and answers exist
        knows = contacts.for_employer(by_firm, v["employer"])
        firm = next((s["source"][len("Recruiter: "):] for s in v.get("sources", []) if s["source"].startswith("Recruiter: ")), "")
        via = contacts.for_employer(by_firm, firm) if firm else []
        rec["people"] = [contacts.slim(p) for p in knows[:8]]
        rec["people_via"] = {"firm": firm, "people": [contacts.slim(p) for p in via[:8]]} if via else None
        records.append(rec)
    one_legacy_each(records)
    slog_runs = [r for r in load_state("search_log", {"runs": []}).get("runs", []) if isinstance(r, dict) and not r.get("paid_only")]      # a search of the paid results only is not a full search (S8-16)
    # per-market facts the page needs (stage B1): whether international scope is required, the company-register link
    # and the employment-service report, all from config.json 'locations' and the country packs
    from jf.profile import countries
    packs = {m: countries.for_name(p.get("country")) or {} for m, p in locs.items()}
    es = next((pk["employment_service"] for pk in packs.values() if (pk.get("employment_service") or {}).get("unemployment_report")), None)
    # H1 (Fable journey audit): no source answered at all (none ok, at least one failed outright) is not the same as
    # "nothing found"; the page and the run bar say the job sites could not be reached and offer Try again
    search_down = failures.search_down(statuses)
    search_down_kind = failures.down_kind(statuses)       # "sites" when every site answered with a fault of its own (503): the words do not blame the internet
    m_cfg = (cfg or {}).get("matching") or {}
    # G3 (audit 03): a profile with its own roles is scored by role, field words, level and place; the executive-title Scoring page describes another person's search
    own_roles = not (m_cfg.get("executive_titles") or m_cfg.get("senior_titles"))
    data = {"own_roles": own_roles, "looking_stay": ((cfg or {}).get("looking") or {}).get("direction") == "stay", "search_down": search_down, "search_down_kind": search_down_kind,
            "search_answered": bool(failures.answered_sources(statuses)),
            "kept_from": (stats or {}).get("kept_from") or None,      # AZ-6.F5, F6: this search read nothing, so the list shown is the last one that did
            "jobs": records, "areas": area_names + ["Country only - check the place", "Location unknown"],
            "cities": list(locs),
            "markets": {m: {"needs_intl": bool(p.get("require_international_scope")), "company_info": packs[m].get("company_info") or None}
                        for m, p in locs.items()},
            "employment_service": ({k: es.get(k, "") for k in ("name", "site")} if es else None),
            "sign_off": (cvs.person_name(cfg) or "").split(" ")[0],
            "network": {"file": people_file, "total": len(people), "skipped": _contacts_skipped(),
                        "recruiters": contacts.recruiter_network(people, [r["name"] for r in recruiters_mod.load()])[:150]},
            "engine_rejected": len(near), "total_rejected": sum(stats["rejected"].values()),
            # the biggest reasons jobs were left out of the last search, for the Statistics funnel (dates in a reason removed)
            "rejected_reasons": Counter(re.sub(r" \((?:published|last seen)[^)]*\)", "", k) for k, n in stats["rejected"].items()
                                        for _ in range(n)).most_common(8),
            "outreach": {k: v for k, v in (cfg.get("outreach") or {}).items() if not k.startswith("_")},
            "mail": load_state("mail_events", {"events": []}).get("events", [])[:300],
            "mail_read": load_state("mail_events", {}).get("last_read"),          # AZ silent A1: the last reading, so a failed one is said on the panel
            "mail_provider": str((cfg.get("mail") or {}).get("provider", "gmail") or "gmail"),     # R41-2: the panel names the real provider
            "mail_on": (cfg.get("mail") or {}).get("provider", "gmail") not in ("none", ""),     # walk W42: a user who chose no mail is not told mail is read
            "marks": saved_marks, "learned": learning.load(),
            "letters": _letters_made(),
            "cvs": [{"file": v["file"], "label": v["label"], "main": v["main"], "chars": v["chars"], "top": v["top"], "note": v["note"]} for v in cv_versions],
            "company_sites": companies.overview(jobs, cfg=cfg),         # the Company websites screen on Statistics
            "keys_copy": load_json(Path(__file__).resolve().parent.parent.parent / "packs" / "keys_copy.json", {}),   # the words of the ? keyboard list (S55)
            "health_copy": pack_copy.load("health_copy", pack_copy.lang_of(cfg)),   # the words of the Health page (S52): packs/health_copy.json, over it packs/health_copy.<language>.json
            # 'Employers I never want to see' (What I'm looking for, workflow stage 4), each with Show again
            "employers_excluded": [str(x) for x in load_json(paths.P("employers.json"), {}).get("excluded", []) if str(x).strip()],
            "profile": [{"key": k, "label": k.replace("_", " "), "items": (cfg.get("matching", {}) if k != "target_roles" else cfg).get(k, [])}
                        for k in ("target_roles", "executive_titles", "senior_titles", "strong_commercial_functions",
                                  "other_functions", "technology_executive_titles", "technology_director_titles", "excluded_titles")],
            # the statistics without each search's failures (second batch item 4), which only feed 'failing' below
            "search_log": [{k: x for k, x in r.items() if k != "failed"} for r in slog_runs[-200:]],
            "failing": failures.streaks(slog_runs),
            "apify_runs": [{k: r.get(k) for k in ("when", "n_items", "cost_usd", "status")}
                           for r in linkedin_search.logged_runs()],
            "search_health": search_health_rows(cfg, jobs, saved_marks, _LANG)}      # Statistics: each saved search's useful share (jf/search_health.py)
    from jf import i18n as _i18n0
    _pc0 = _i18n0.page_catalogue(cfg)
    data["import_diagnostics"] = []
    imports_html, imports_line = imports_panel(stats.get("imports", []), li.get("import_folder", "linkedin_import"), lambda k: _pc0["catalogue"].get(k, k),
                                               misread=linkedin.misread_alert_rows(stats.get("imports", []), jobs, _geo_or_none(cfg)),
                                               days=li.get("max_alert_age_days", 45), cfg=cfg, diagnostics=data["import_diagnostics"])
    ls_html, ls_line = li_search_panel(cfg, jobs, lambda k: html.escape(_pc0["catalogue"].get(k, k)))
    data["recruiters"], rc_line = recruiters_panel(jobs)         # drawn by the page as the Recruiters tab
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    # Job Finder's language (S53 E2, P6.3): the page carries the catalogue of the language in force over English, so it can draw itself in it and the switch needs no search; the server
    # refreshes this block each time it serves the page. Labels in the markup are written as data-i18n keys and filled from it (here and again by the page's script).
    from jf import i18n as _i18n
    _pc = _i18n.page_catalogue(cfg)
    _i18n_blob = json.dumps(dict(_pc, health_copy=pack_copy.load("health_copy", _pc["language"])), ensure_ascii=False).replace("</", "<\\/")
    _tx = lambda key: html.escape(_pc["catalogue"].get(key, key))       # noqa: E731
    if not stats.get("imports"):         # R91-6: the empty line says its words in the language, and again after a language switch
        _fold = html.escape(li.get("import_folder", "linkedin_import"))
        _fill = json.dumps({"folder": _fold}).replace('"', "&quot;")
        _spans = [f'<span data-i18n-key="{k}" data-i18n-fill="{_fill}">' + text.replace("{folder}", _fold) + "</span>"
                  for k, text in (("li.empty_line", _tx('li.empty_line')), ("li.empty_how1", _tx('li.empty_how1')), ("li.empty_how2", _tx('li.empty_how2')),
                                  ("li.empty_tail", _tx('li.empty_tail')))]
        imports_line = " ".join(_spans[:3])
        imports_html = (f'<details class="diag" id="imports"><summary data-i18n="li.imported_none">{_tx("li.imported_none")}</summary>'
                        f'<p class="when">{" ".join(_spans[1:])}</p></details>')
    _lang_seg = "".join(f'<button type="button" role="menuitemradio" aria-checked="{"true" if c["code"] == _pc["language"] else "false"}" data-lang-set="{html.escape(c["code"])}" lang="{html.escape(c["code"][:2])}">{html.escape(c["name"])}</button>'
                        for c in _pc["choices"])
    # one row per city (London and Stockholm are never mixed in one line), its areas beside the city total
    market_of = {a["name"]: a.get("market", a["name"]) for a in cfg.get("areas", [])}
    by_city = {}
    for a, n in stats.get("areas", {}).items():
        by_city.setdefault(market_of.get(a, a), []).append((a, n))
    def dj(title, **spec):      # a number that opens the jobs behind it
        return e(json.dumps(dict(spec, title=title, search=1), ensure_ascii=False), True)      # F2: these numbers count the last search, so the click lists the last search
    cover = "".join(
        f"<div class=\"city\"><button class=\"cellact\" data-drill='{dj('Kept jobs in ' + city, **({"loc": city} if city in set(market_of.values()) else {"area": city}))}' title=\"Show these jobs\"><b>{e(city)}</b> <em>{_jc['markets'].get(city, sum(n for _, n in rows)) if city in set(market_of.values()) else sum(n for _, n in rows)}</em></button>"
        + (" <span>" + " &middot; ".join(f"<button class=\"cellact\" data-drill='{dj('Kept jobs: ' + a, area=a)}' title=\"Show these jobs\">{n} {e(a)}</button>"
                                         for a, n in sorted(rows, key=lambda x: -x[1])) + "</span>" if len(rows) > 1 else "")
        + "</div>"
        for city, rows in sorted(by_city.items(), key=lambda kv: -sum(n for _, n in kv[1])))
    read_total = sum(stats["adverts_read"].values())
    ok_sources = sum(1 for _, cls, _ in statuses if cls == "ok")
    # a slim warning at the top only when a source actually failed or hit a limit (optional sources you have not set
    # up, or switched off, are not problems); the full detail stays under Search diagnostics
    # 18 Nov 2026 (the owner): one site of the 145-strong optional watch list timing out is not 'something went wrong in this
    # search' - it stays in Search diagnostics, and the bell raises it when the same site fails three searches running
    # (jf/core/failures.py). A whole source failing outright (cls 'bad') still shows here.
    trouble = failures.trouble(statuses)
    # walk W46: a calm note with the names only; the Python error text the sources gave stays under Search diagnostics
    # walk R98-2: when no source answered, only the 'could not reach the job sites' box says so (search_down), not this line too
    banner = ("<div class=\"problem\" hidden><b>" + (i18n.t("tech.ban_one", _LANG or None) if len(trouble) == 1 else i18n.t("tech.ban_many", _LANG or None, n=len(trouble)))
              + ":</b> " + " &middot; ".join(e(n) for n, m in trouble[:4]) + (" " + i18n.t("tech.ban_more", _LANG or None) if len(trouble) > 4 else "")
              + ". " + i18n.t("tech.ban_others", _LANG or None) + " <a data-tab=\"health\">" + i18n.t("tech.ban_what", _LANG or None) + "</a></div>") if trouble and not search_down else ""   # opens Health, where the failing sources are (step 13)

    # ---- Search diagnostics (everything technical lives here)
    # 18 Nov 2026 (the owner: no dumping grounds): the sources as a table, each with what you can do - switch it off or on (config.json,
    # with undo), copy what happened - and one button to search again now (free).
    from jf.profile import diagnostics as support_diagnostics
    from jf.sources import SOURCE_KEYS, registry

    scrub_support = None

    def support_copy(text):
        nonlocal scrub_support
        if scrub_support is None:
            scrub_support = support_diagnostics.scrubber(cfg)
        return e(scrub_support(text), True)

    def source_row(name, cls, msg):
        key = SOURCE_KEYS.get(name, "")
        on = registry.source_enabled(key, cfg.get(key))
        read_n, area_n = stats["adverts_read"].get(name, 0), stats["in_area"].get(name, 0)
        sw = (f"<button class='btn small' data-source-key='{e(key, True)}' data-on='{1 if on else 0}' title='{_tx("diag.switch_off_tip")}'>{_tx("diag.switch_off")}</button>"
              if key and on else
              f"<button class='btn small' data-source-key='{e(key, True)}' data-on='0' title='{_tx("diag.switch_on_tip")}'>{_tx("diag.switch_on")}</button>" if key else "")
        cp = (f" <button class='btn small' data-copy='{support_copy(name + ': ' + msg)}' title='{_tx("diag.copy_tip")}'>{_tx("diag.copy")}</button>" if cls != "ok" else "")
        return (f"<tr class='{cls}'><td><b>{e(name)}</b></td><td>{e(_dw.say(msg, _LANG))}</td><td>{read_n:,}</td><td>{area_n:,}</td><td class='nw'>{sw}{cp}</td></tr>")
    status_rows = ("<table><thead><tr><th>" + _tx('diag.th_source') + "</th><th>" + _tx('diag.th_what') + "</th><th>" + _tx('diag.th_read') + "</th><th>" + _tx('diag.th_area') + "</th><th>" + _tx('diag.th_do') + "</th></tr></thead><tbody>"
                   + "".join(source_row(*s) for s in statuses)
                   + f"<tr><td><b>{_tx('diag.all_sources')}</b></td><td></td><td>{sum(stats['adverts_read'].get(s[0], 0) for s in statuses):,}</td>"
                     f"<td>{sum(stats['in_area'].get(s[0], 0) for s in statuses):,}</td><td></td></tr></tbody></table>")   # U-33: a total under the per-source counts
    # second batch item 3: every problem of every source and every advert that could not be opened (the line above
    # shows six at most); also in last_run.json
    sp, de = stats.get("source_problems") or {}, stats.get("detail_errors") or []
    # second batch item 4: what has failed in several searches running (from state\search_log.json)
    # 18 Nov 2026 (open item 2): one failing watch-list site gets the Problems section's own buttons - Try again now (reads it
    # once and says what came back) and Stop watching - found with control.site_of from the same words the log uses
    from jf.web import server as _control

    def failing_site_acts(f, i):
        site = _control.site_of(f["what"] + " " + f["problem"])
        if not site:
            return ""
        if site in _control.paused_sites():
            return " <span class='chip'>Paused</span>"
        return (f" <button class='btn small' data-site-retry='{e(site, True)}' data-i='f{i}' title='Read {e(site, True)} once now and say what came back'>Try again now</button>"
                f" <button class='btn small' data-site-pause='{e(site, True)}' title='Leave {e(site, True)} out of every search (Watch again undoes it)'>Stop watching</button>"
                f"<span class='when' id='pm-f{i}'></span>")
    failing_html = ("<h3>Failing several searches running</h3><ul>" + "".join(
        f"<li class='bad'><b>{e(f['what'])}</b>: failed {f['runs']} searches running, since {e(_short_when(f['since']))} "
        f"&ndash; {e(f['problem'][:200])}<br><span class='when'>What to try: {e(f.get('advice', ''))}</span> "
        f"<button class='btn small' data-copy='{support_copy(f['what'] + ': ' + f['problem'])}'>Copy details</button>"
        + failing_site_acts(f, i)
        + (f" <button class='btn small' data-source-key='{e(SOURCE_KEYS[f['what']], True)}' data-on='1'>Switch off</button>" if f["what"] in SOURCE_KEYS else "")
        + "</li>" for i, f in enumerate(data["failing"])) + "</ul>") if data["failing"] else ""
    problems_html = failing_html
    if sp or de:
        problems_html += (
            f"<details class=\"allprob\" id=\"allproblems\"><summary>All problems in this search "
            f"({sum(len(x) for x in sp.values())} from sources, {len(de)} adverts not opened)</summary>"
            + "".join(f"<h4>{e(n)} ({len(ps)}) <button class='btn small' data-copy='{support_copy(n + chr(10) + chr(10).join(ps))}'>Copy details</button>"
                      + (f" <button class='btn small' data-source-key='{e(SOURCE_KEYS[n], True)}' data-on='1'>Switch off</button>" if n in SOURCE_KEYS else "")
                      + "</h4><ul>" + "".join(f"<li>{e(p)}</li>" for p in ps) + "</ul>"
                      for n, ps in sorted(sp.items()))
            + ("<h4>Adverts that could not be opened</h4><ul>" + "".join(
                f"<li>{e(d.get('title', ''))} &ndash; {e(d.get('employer', ''))} ({e(d.get('source', ''))}): {e(d.get('error', ''))}"
                + (f" <a href='{e(d['url'], True)}' target='_blank' rel='noopener'>Open</a>" if d.get("url") else "") + "</li>"
                for d in de) + "</ul>" if de else "")
            + "<p class=\"when\">" + _tx("tech.errors_detail") + "</p></details>")
    read = "".join(f"<li>{e(s)}: {n:,} adverts read, {stats['in_area'].get(s, 0):,} in your search area</li>"
                   for s, n in stats["adverts_read"].items())
    rej = why_rows(stats["rejected"], near)
    def drill_btn(label, title, **spec):        # a number that opens the jobs behind it (the page's openDrill)
        return (f"<button class='cellact' data-drill='{e(json.dumps(dict(spec, title=title, search=1), ensure_ascii=False), True)}' "      # search=1: the number counts the last search, so its list leaves out the jobs carried in from your saved and applied ones
                f"title='Show these jobs'>{e(label)}</button>")
    terms = "".join(f"<li><button class='cellact' data-find-term='{e(t, True)}' title='Find the jobs this term produced'>{e(t)}</button> &ndash; {n}</li>"
                    for t, n in stats["useful_terms"][:25]) or "<li>None this run.</li>"
    ar = "".join(f"<li>{e(a or 'Unlabelled')}: {n} kept</li>" for a, n in stats.get("areas", {}).items())
    oos = "".join(f"<li>{e(i18n.t('why.outside_row', _LANG or None, area=a, n=f'{n:,}'))}</li>"
                  for a, n in sorted(stats.get("out_of_scope_areas", {}).items(), key=lambda t: -t[1]))
    oos_block = (f"<h3>{_tx('why.outside_h')}</h3><ul>{oos}</ul><p><a href='#' class='btn small' data-tab='profile' data-openstab='places'>"
                 f"{_tx('why.change')}</a></p>") if oos else ""
    it, bs, cat = stats.get("intl", {}), stats.get("basis", {}), stats.get("categories", {})
    ee = lambda v: e(html.unescape(str(v or "")))        # sv14f: a name that arrives already escaped ("Alder &amp; Finch") is shown once, not twice
    near_head = (f"<table><thead><tr><th>{_tx('tech.nm_why')}</th><th>{_tx('tech.nm_role')}</th><th>{_tx('tech.nm_pub')}</th><th>{_tx('tech.nm_do')}</th></tr></thead><tbody>")
    near_rows = "".join(
        f"<tr data-why='{e(why_key(n['reason']), True)}'><td>{e(_dw.say(n['reason'], _LANG))}</td><td><b>{ee(n['title'])}</b><br>{ee(n['employer'])}<br>{ee(n['area'])} &middot; "
        f"{ee(n['location'])}<br>{_tx('tech.nm_source').replace('{source}', ee(n['source']))}</td><td>{e(n['published']) or '&ndash;'}</td>"
        f"<td class='nw'><a href='{e(n['url'], True)}' target='_blank' rel='noopener'>{_tx('tech.nm_open')}</a> "
        f"<button class='btn small' data-nearsave='{e(json.dumps({'title': n['title'], 'employer': n['employer'], 'location': n['location'], 'area': n['area'], 'url': n['url'], 'source': n['source']}, ensure_ascii=False), True)}' "
        f"title='{_tx('tech.nm_save_tip')}'>{_tx('tech.nm_save')}</button></td></tr>"
        for n in sorted(near, key=lambda n: (not n["reason"].startswith("confirmed UK-domestic"), n["reason"])))
    li_links = "".join(
        f"<a href='https://www.linkedin.com/jobs/search/?keywords={quote_plus(k)}&location={quote_plus(l)}&f_TPR=r604800' "
        f"target='_blank' rel='noopener'>{e(k)} &ndash; {e(l)}</a>"
        for l in li.get("search_locations", []) for k in li.get("search_keywords", []))
    domestic = stats.get("uk_domestic_rejected", 0)
    # Health step 11 (audit section 7): the rejection reasons and the filtered-out list are "Why you didn't see these", drawn on Decide, not under Search details on Health.
    why_not = f"""
<details class="diag" id="whynot"><summary data-i18n="why.title">{_tx('why.title')}</summary>
<p class="when" data-i18n="why.intro">{_tx('why.intro')}</p>
<h3>{_tx('diag.rej_h')}</h3><ul>{rej}</ul>
<p><a class="btn small" href="rejected.csv" download title="{_tx('diag.rej_dl_tip')}">{_tx('diag.rej_dl')}</a>
<button class="btn small" data-find-focus="1" title="{_tx('diag.rej_why_tip')}">{_tx('diag.rej_why')}</button></p>
{oos_block}
<h3>{i18n.t("tech.h_near", _LANG or None, n=len(near), domestic=domestic)}</h3>
<p class="when">{i18n.t("tech.near_hint", _LANG or None)} {i18n.t("tech.near_hint2", _LANG or None)}</p>
{(near_head + near_rows + '</tbody></table>') if near else '<p class="when">' + i18n.t('tech.none', _LANG or None) + '</p>'}
</details>"""
    diagnostics = f"""
<details class="diag" id="diagnostics"><summary data-i18n="tech.title">{_tx('tech.title')}</summary>
<h3 data-i18n="diag.sources">{_tx('diag.sources')}</h3>
{status_rows}
<ul><li class="{'ok' if stats['cv']['read'] else 'bad'}"><b>{_tx('diag.your_cv')}</b> {e(_dw.say(stats['cv']['note'], _LANG))}
 <button class="btn small" data-tab="profile" title="{_tx('diag.open_settings_tip')}">{_tx('diag.open_settings')}</button></li></ul>
{problems_html}
<div class="dgrid">
<div><h3 data-i18n="diag.assessment">{_tx('diag.assessment')}</h3><ul>
<li>{_tx('diag.open_by')}
 {drill_btn(_tx('diag.excellent').replace("{n}", str(cat.get('Excellent match', 0))), _tx('diag.t_excellent'), cat="Excellent match")}
 {drill_btn(_tx('diag.good').replace("{n}", str(cat.get('Good match', 0))), _tx('diag.t_good'), cat="Good match")}
 {drill_btn(_tx('diag.potential').replace("{n}", str(cat.get('Potential match', 0))), _tx('diag.t_potential'), cat="Potential match")}
 {drill_btn(_tx('diag.review').replace("{n}", str(cat.get('Manual review', 0))), _tx('diag.t_review'), cat="Manual review")}
 {drill_btn(_tx('diag.low').replace("{n}", str(cat.get('Not relevant', 0))), _tx('diag.t_low'), cat="Not relevant")}</li>
<li>{_tx('diag.intl')}
 {drill_btn(_tx('diag.intl_yes').replace("{n}", str(it.get('Confirmed', 0))), _tx('diag.t_intl_yes'), intl="Confirmed")}
 {drill_btn(_tx('diag.intl_unclear').replace("{n}", str(it.get('Unclear', 0))), _tx('diag.t_intl_unclear'), intl="Unclear")}</li>
<li>{_tx('diag.partial')} {drill_btn(str(bs.get('Insufficient information', 0)), _tx('diag.t_partial'), basis="Insufficient information")}</li>
<li>{_tx('diag.ai_read').replace('{n}', str(stats['ai'].get('reviewed', 0)))}{(' (' + e(stats['ai']['model']) + ')') if stats['ai'].get('model') else ''}; {_tx('diag.ai_failed').replace('{n}', str(stats['ai'].get('failed', 0)))}
 {"<button class='btn small' data-open='ck-go'>" + _tx('diag.check_ai') + "</button>" if stats['ai'].get('failed', 0) else ''}</li></ul>
</div>
<div><h3>{i18n.t("tech.h_terms", _LANG or None)}</h3><p class="when">{i18n.t("tech.terms_hint", _LANG or None)}</p><ul>{terms}</ul></div>
</div>
<h3>{i18n.t("tech.li_manual_h", _LANG or None)}</h3>
<p class="when">{i18n.t("tech.li_manual", _LANG or None)} {i18n.t("tech.li_manual2", _LANG or None)}</p>
<p class="links">{li_links}</p>
<h3>{i18n.t("tech.exports_h", _LANG or None)}</h3>
<p class="when"><a href="results.csv">{i18n.t("tech.exports", _LANG or None)}</a> &middot; <a href="rejected.csv">{i18n.t("tech.exports_rej", _LANG or None)}</a> &middot; <a href="last_run.json">{i18n.t("tech.exports_run", _LANG or None)}</a></p>
</details>"""

    page = f"""<!DOCTYPE html>
<html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_tx('pg.title').replace('{page}', _tx('pg.decide'))}</title><style>{CSS}</style></head><body>
<a class="skiplink" href="#pagename" data-skip="1">{_tx('say.skip')}</a>
<div class="fixedtop" id="fixedtop"><header class="top"><div class="toprow"><div class="brand"><h1><a class="homelink" href="#/decide" data-home="1">Job Finder</a></h1><p class="next" id="next"></p></div>
<span class="findwrap"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg><input type="search" id="find" placeholder="{_tx('dash.find.hint')}" aria-label="{_tx('find.aria')}" data-i18n-aria="find.aria" autocomplete="off"><div class="findres" id="findres" hidden></div></span>
<!--jf-runbar-->
</button></span>
<span class="bellwrap" id="bellwrap"><button class="btn ghost bell" id="bell" aria-label="{_tx('bell.aria')}" data-i18n-aria="bell.aria" aria-haspopup="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/></svg><span id="belln"></span></button><div class="bellpanel" id="bellpanel" hidden></div></span>
<button class="menubtn" type="button" id="hsettings" data-tab="profile" aria-label="{_tx('menu.settings_open_tip')}" data-i18n-aria="menu.settings_open_tip"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg><span class="mblabel" data-i18n="menu.settings_open">{_tx('menu.settings_open')}</span></button>
<button class="menubtn" type="button" data-menu="jf" aria-haspopup="true" aria-expanded="false" aria-controls="hsheet" aria-labelledby="mjf-l"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg><span id="mjf-l" hidden data-i18n="menu.jf_button">{_tx('menu.jf_button')}</span></button>
<div class="hsheet" id="hsheet" role="menu" hidden><div class="mg mg-mine" data-group="mine"><h4 data-i18n="menu.mine">{_tx('menu.mine')}</h4><button class="mi" type="button" role="menuitem" data-click="#aj-open"><span><span data-i18n="vocab.add_a_job">{_tx('vocab.add_a_job')}</span><span class="hint" data-i18n="menu.hint.add_a_job">{_tx('menu.hint.add_a_job')}</span></span></button><button class="mi" type="button" role="menuitem" data-tab="report"><span><span data-i18n="vocab.make_a_report">{_tx('vocab.make_a_report')}</span></span></button><button class="mi" type="button" role="menuitem" data-tab="stats"><span><span data-i18n="vocab.statistics">{_tx('vocab.statistics')}</span></span></button><button class="mi" type="button" role="menuitem" data-tab="experience"><span><span data-i18n="vocab.your_experience">{_tx('vocab.your_experience')}</span></span></button><p class="mnote" id="lastsearch"><span data-i18n="menu.last_search">{_tx('menu.last_search')}</span> <b>{e(when)}</b></p></div><div class="mg mg-settings" data-group="settings"><h4 data-i18n="menu.settings_group">{_tx('menu.settings_group')}</h4><button class="mi" type="button" role="menuitem" data-tab="profile"><span><span data-i18n="vocab.settings">{_tx('vocab.settings')}</span></span></button><button class="mi" type="button" role="menuitem" data-tab="profile" data-stab="connections"><span><span data-i18n="vocab.connections">{_tx('vocab.connections')}</span><span class="hint" data-i18n="menu.hint.connections">{_tx('menu.hint.connections')}</span></span></button><button class="mi" type="button" role="menuitem" data-tab="profile" data-stab="data"><span><span data-i18n="vocab.back_up_and_restore">{_tx('vocab.back_up_and_restore')}</span></span></button><button class="mi" type="button" role="menuitem" data-tab="trash"><span><span data-i18n="vocab.trash">{_tx('vocab.trash')}</span></span></button></div><div class="mg mg-program" data-group="program"><h4 data-i18n="menu.program">{_tx('menu.program')}</h4><div class="mi static" role="group"><span data-i18n="menu.appearance">{_tx('menu.appearance')}</span><span class="seg"><button type="button" role="menuitemradio" aria-checked="true" data-theme-set="dark" data-i18n="menu.dark">{_tx('menu.dark')}</button><button type="button" role="menuitemradio" aria-checked="false" data-theme-set="light" data-i18n="menu.light">{_tx('menu.light')}</button></span></div><div class="mi static" role="group" aria-labelledby="hints-lbl"><span id="hints-lbl" data-i18n="hints.label">{_tx('hints.label')}</span><span class="seg"><button type="button" role="menuitemradio" aria-checked="true" data-tips-set="on" data-i18n="menu.on">{_tx('menu.on')}</button><button type="button" role="menuitemradio" aria-checked="false" data-tips-set="off" data-i18n="menu.off">{_tx('menu.off')}</button></span></div><div class="mi static" role="group" aria-labelledby="keysw-lbl"><span id="keysw-lbl" data-i18n="keys.switch.label">{_tx('keys.switch.label')}</span><span class="seg"><button type="button" role="menuitemradio" aria-checked="true" data-keys-set="on" data-i18n="menu.on">{_tx('menu.on')}</button><button type="button" role="menuitemradio" aria-checked="false" data-keys-set="off" data-i18n="menu.off">{_tx('menu.off')}</button></span></div><div class="mi static" role="group" aria-label="{_tx('lang.ui.label')}" data-lang-group="1" title="{_tx('lang.ui.why')}"><span data-i18n="lang.ui.label">{_tx('lang.ui.label')}</span><span class="seg">{_lang_seg}</span></div><button class="mi" type="button" role="menuitem" data-dialog="help-box"><span><span data-i18n="vocab.help">{_tx('vocab.help')}</span></span></button><button class="mi" type="button" role="menuitem" data-tab="health"><span><span data-i18n="vocab.health_check">{_tx('vocab.health_check')}</span></span></button><button class="mi" type="button" role="menuitem" data-dialog="about-box"><span><span data-i18n="menu.about">{_tx('menu.about')}</span></span></button><hr><button class="mi" type="button" role="menuitem" data-click="#restart"><span><span data-i18n="menu.restart">{_tx('menu.restart')}</span><span class="hint" data-i18n="menu.restart_hint">{_tx('menu.restart_hint')}</span></span></button><button class="mi" type="button" role="menuitem" data-click="#quit"><span class="danger" data-i18n="menu.quit">{_tx('menu.quit')}</span></button></div></div><span hidden><button type="button" id="exp" title="Saves jobfinder-marks.json to your Downloads folder. The next search merges it into Job Finder, so your saved and rejected jobs survive a cleared browser."></button><input type="file" id="imp" accept=".json"></span><!--/hsheet--><dialog id="help-box" class="jfdlg" aria-labelledby="help-h"><h3 id="help-h" data-i18n="dash.help.title">{_tx('dash.help.title')}</h3><p><span data-i18n="dash.help.intro">{_tx('dash.help.intro')}</span> <span data-i18n="dash.help.intro2">{_tx('dash.help.intro2')}</span></p><ul><li><b data-i18n="dash.help.decide_b">{_tx('dash.help.decide_b')}</b>: <span data-i18n="dash.help.decide">{_tx('dash.help.decide')}</span></li><li><b data-i18n="dash.help.apply_b">{_tx('dash.help.apply_b')}</b> <span data-i18n="dash.help.and">{_tx('dash.help.and')}</span> <b data-i18n="dash.help.follow_b">{_tx('dash.help.follow_b')}</b>: <span data-i18n="dash.help.apply">{_tx('dash.help.apply')}</span></li><li><b data-i18n="dash.help.search_b">{_tx('dash.help.search_b')}</b> <span data-i18n="dash.help.search">{_tx('dash.help.search')}</span></li><li><b data-i18n="dash.help.find_b">{_tx('dash.help.find_b')}</b> <span data-i18n="dash.help.find">{_tx('dash.help.find')}</span></li><li><b data-i18n="dash.help.settings_b">{_tx('dash.help.settings_b')}</b> <span data-i18n="dash.help.settings">{_tx('dash.help.settings')}</span></li></ul><p class="when"><span data-i18n="dash.help.tips">{_tx('dash.help.tips')}</span> <button class="btn small" type="button" data-tips-show="1" data-i18n="dash.help.tips_show">{_tx('dash.help.tips_show')}</button></p><p><button class="btn" type="button" data-dialog-close="1" data-i18n="dash.help.close">{_tx('dash.help.close')}</button></p></dialog><dialog id="about-box" class="jfdlg" aria-labelledby="about-h"><h3 id="about-h" data-i18n="dash.about.title">{_tx('dash.about.title')}</h3><p><span data-i18n="dash.about.body">{_tx('dash.about.body')}</span> <span data-i18n="dash.about.body2">{_tx('dash.about.body2')}</span></p><p class="when" data-i18n="dash.about.nodata">{_tx('dash.about.nodata')}</p><p><button class="btn" type="button" data-dialog-close="1" data-i18n="dash.help.close">{_tx('dash.help.close')}</button></p></dialog>
</div>
</header>
<nav class="tabs"><button class="btn ghost backbtn" id="backbtn" data-back="1" hidden title="{_tx('chrome.back_tip')}" data-i18n-title="chrome.back_tip">&larr; <span data-i18n="chrome.back">{_tx('chrome.back')}</span></button><div id="tabs" class="tabsin"></div></nav></div>
<div class="wrap">
<h2 class="pagename" id="pagename" tabindex="-1"></h2>
{banner}
<p class="guide" id="guide"></p>
<section class="fpanel" aria-label="{_tx('chrome.filters')}" data-i18n-aria="chrome.filters">
<div class="subtabs" id="subtabs"></div>
<div class="filters">
 <input type="hidden" id="f-q">
 <select id="f-area" aria-label="{_tx('chrome.location')}" data-i18n-aria="chrome.location"></select>
 <select id="f-quality" aria-label="{_tx('chrome.quality')}" data-i18n-aria="chrome.quality"></select>
 <button class="btn ghost" id="newbtn" type="button">{_tx('dash.newbtn.label')}</button>
 <button class="btn ghost" id="advbtn" title="{_tx('chrome.more_filters_tip')}" data-i18n-title="chrome.more_filters_tip"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="M3 4h18l-7 8.5V19l-4 2v-8.5z"/></svg><span data-i18n="chrome.more_filters">{_tx('chrome.more_filters')}</span><span id="advn"></span></button>
</div>
<div class="adv" id="adv">
 <label><span data-i18n="chrome.intl">{_tx('chrome.intl')}</span><select id="f-intl"></select></label>
 <label><span data-i18n="chrome.age">{_tx('chrome.age')}</span><select id="f-age"></select></label>
 <label><span data-i18n="chrome.basis">{_tx('chrome.basis')}</span><select id="f-basis"></select></label>
 <label><span data-i18n="chrome.source">{_tx('chrome.source')}</span><select id="f-source"></select></label>
 <label><span data-i18n="chrome.role">{_tx('chrome.role')}</span><select id="f-role"></select></label>
</div>
<div class="status"><span><span id="showing"></span> &nbsp;<a id="clear" class="btn ghost small" style="display:none" data-i18n="dash.list.clear_filters">{_tx('dash.list.clear_filters')}</a></span>
 <span class="sortbox"><span class="keys" id="keyshint" tabindex="0" title="{_tx('chrome.keys_tip1')} · {_tx('chrome.keys_tip2')} · {_tx('chrome.keys_tip3')}" data-i18n="chrome.keys">{_tx('chrome.keys')}</span>
 <label class="sortlbl" for="f-sort" data-i18n="chrome.sort">{_tx('chrome.sort')}</label><select id="f-sort" aria-label="{_tx('chrome.sort_label')}" data-i18n-aria="chrome.sort_label"><option value="score" title="{_tx('chrome.sort_score_tip')}" data-i18n-title="chrome.sort_score_tip" data-i18n="chrome.sort_score">{_tx('chrome.sort_score')}</option><option value="date" data-i18n="chrome.sort_date">{_tx('chrome.sort_date')}</option>
  <option value="location" data-i18n="chrome.sort_loc">{_tx('chrome.sort_loc')}</option><option value="employer" data-i18n="chrome.sort_emp">{_tx('chrome.sort_emp')}</option></select></span></div>
</section>
<div class="onlyline" id="only" hidden></div>
<div class="bulk" id="bulk" style="display:none"></div>
<main id="list"></main>
<div id="techbox" hidden><h2 class="hl-h" data-i18n="tech.title">{_tx('tech.title')}</h2><details id="runinfo" class="diag" open><summary><b data-i18n="tech.this_search">{_tx('tech.this_search')}</b> <span data-i18n-key="tech.this_line" data-i18n-fill='{{"read": "{read_total:,}", "sources": "{ok_sources}"}}'>{_tx('tech.this_line').replace('{read}', f'{read_total:,}').replace('{sources}', str(ok_sources))}</span></summary>
<div class="covtiles">
 <div class="tile cov"><b>{_tx('tech.coverage')}</b><div class="cov">{cover}</div></div>
</div>
<p class="liline">{imports_line}</p>
<p class="liline">{ls_line}</p>
<p class="liline">{rc_line} &middot; <a data-tab="recruiters" data-i18n="tech.recruiters_link">{_tx('tech.recruiters_link')}</a></p>
</details>
<p class="when"><span data-i18n="tech.intro_a">{_tx('tech.intro_a')}</span> <span data-i18n="tech.intro_b">{_tx('tech.intro_b')}</span></p>
{imports_html}
{ls_html}
{diagnostics}
</div>
<div id="whybox" hidden>{why_not}</div>
<footer data-i18n="dash.footer.kept">{_tx('dash.footer.kept')}</footer>
</div>
<div class="toast" id="toast" role="status" aria-live="polite"><span></span><button type="button" class="tl" id="undo" data-i18n="vocab.undo">{_tx('vocab.undo')}</button><span id="why"></span></div><div class="vh" id="saynow" role="status" aria-live="polite"></div>
<script type="application/json" id="i18n">{_i18n_blob}</script>
<script type="application/json" id="data">{blob}</script>
<!--jf-run:{RUN_ID}--><!--jf-js:{script_stamp()}--><script>{JS_INFO}</script><script>{JS_CHIPS}</script><script>{JS_EXPERIENCE}</script><script>{JS_REPORTS}</script><script>{JS_MADE}</script><script>{JS_DATA}</script><script>{JS_NOTE}</script><script>{JS_FOLLOW}</script><script>{JS}</script><!--/jf-js-->
</body></html>"""
    from jf.core import safefile
    safefile.write_atomic(report_file(), page)      # B1 (audit 20): a Stop or a power cut never leaves a cut-off page
