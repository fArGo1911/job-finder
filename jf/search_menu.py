"""Command line for the LinkedIn search automation (the dashboard does the everyday parts: Search everything,
More > LinkedIn searches: check cost, Settings > 5. Connections).

    job_finder.py --linkedin-searches                     menu
    job_finder.py --linkedin-run enabled|<id,id> [--yes] [--dry-run]
    job_finder.py --generate-searches [--reset-blocks]
    job_finder.py --connect-apify
Spending always needs a typed 'y' after the cost is shown, unless --yes is given."""
import json
import os
import re
import subprocess

from jf import apify, linkedin_search as ls, i18n, paid_rule, paid_service, search_lock, searches
from jf.profile import cv_summary, vault
from jf.core import paths
from .core import load_json


def _profile():
    """(config, CV experience areas) - used to seed titles."""
    from jf.matching import lexicon
    from .matching import found, read_cv
    cfg = load_json(paths.P("config.json"), {})
    text, _, _ = read_cv(cfg)
    return cfg, found(lexicon.current()["skills"], (text or cv_summary.fallback(cfg)).lower())


def _excluded():
    return load_json(paths.P("employers.json"), {}).get("excluded", [])


test_token = apify.test_token          # R.2 M3: lives in jf/apify.py now (the setup layer needs it and may not import this module)


_REAL_INPUT = input


def connect(ask=input, out=print, client_factory=None):
    out("Connect Job Finder to your Apify account")
    out("========================================")
    out("1. Create a free account at https://apify.com if you have none (you do this yourself).")
    out("2. In the Apify console open Settings > API & Integrations and copy your API token.")
    out("3. Paste it below (Ctrl+V or right-click). It is tested at once and kept in Windows Credential Manager.")
    out("   Apify needs no LinkedIn login or cookies, and Job Finder never sends your CV or name to it.")
    out("")
    if ask is _REAL_INPUT:                # the real command window: the token is typed without being shown (S43.15); a test's own ask is used as it is
        import getpass
        ask = getpass.getpass
    token = re.sub(r"\s+", "", ask("Apify API token: "))
    if not token:
        out("Nothing entered - nothing changed.")
        return 1
    ok, line, user = test_token(token, client_factory)
    if not ok:
        out(f"{line}\nNothing was stored.")
        return 1
    out(line)
    try:
        paid_service.invalidate_saved_access()
    except (OSError, ValueError):
        out("Could not reset the previous Apify access check. The new key was not saved.")
        return 1
    if vault.save(token, user, ls.VAULT_NAME):
        out("Stored in Windows Credential Manager as 'JobFinder Apify'. Nothing is spent until you run a search "
            "and confirm its cost.")
        return 0
    out("The token works but Windows could not store it. Nothing was saved.")
    return 1


def pick(data, spec):
    """'enabled' or 'id,id' (or numbers from the list) -> the searches."""
    allv = data["searches"]
    if spec in ("enabled", "starter"):
        return searches.enabled(data)
    out, byid = [], {s["id"]: s for s in allv}
    for part in [p.strip() for p in spec.split(",") if p.strip()]:
        s = byid.get(part) or (allv[int(part) - 1] if part.isdigit() and 0 < int(part) <= len(allv) else None)
        if s:
            out.append(s)
    return out


NO_SEARCHES = "No paid searches are chosen yet. Choose them in Settings, then try again."      # R95-5: no file name; the page shows the catalogue row src.no_searches in the person's language


def run_searches(spec="enabled", yes=False, dry_run=False, ask=input, out=print, client=None, then_search=None, expect_plan=None, board="linkedin"):
    cfg, cv = _profile()
    if board not in paid_rule.SITES:
        out(i18n.t("paid.run.board_paused", i18n.language(cfg)))
        return 1
    plan_result = os.environ.get("JF_PAID_PLAN_RESULT") if dry_run and board == "linkedin" else None

    def write_refusal(record):
        if plan_result:
            try:
                with open(plan_result, "x", encoding="utf-8") as result:
                    json.dump(record, result, allow_nan=False)
            except (OSError, ValueError):
                # The dashboard has a generic refusal if this optional result cannot be written.
                pass

    if not ls.paid_on(cfg) and not dry_run:      # the switch on the settings page; a dry run spends nothing
        out(ls.PAID_OFF)
        return 1
    if yes and not dry_run and not expect_plan and not ls.wizard_gate(cfg, board):   # S8-13 (audit 08): a yes with no cost check behind it never spends
        out("Check the cost first: run the same command with --dry-run, then give its PLAN-ID with --plan-id. Nothing was spent.")
        return 1
    data = searches.ensure(cfg, cv)
    chosen = pick(data, spec)
    if not chosen:
        out(NO_SEARCHES)
        write_refusal({"refusal": "src.no_searches"})
        return 1
    eligible, _ = ls.valid_search_locations(cfg, chosen, board)
    excluded = _excluded()
    title_excludes = data.get("settings", {}).get("title_excludes", [])
    if dry_run and eligible:        # the dashboard keeps this fingerprint and hands it back with the go-ahead
        try:
            out("PLAN-ID " + ls.plan_id(cfg, eligible, excluded, title_excludes, board))
        except ValueError as exc:
            out(str(exc))
            return 1
    if eligible:
        out(f"Selected {len(eligible)} search(es):")
        for s in eligible[:12]:
            out(f"   {s['id']:34} {s['location'][:24]:24} {s['query'][:70]}")
        if len(eligible) > 12:
            out(f"   ... and {len(eligible) - 12} more")

    def approve(est):
        return yes or ask(f"Spend up to ${est['most_usd']:.3f} on Apify to run these? Type y to run: ").strip().lower().startswith("y")
    res = ls.run(cfg, chosen, excluded, title_excludes, client=client,
                 approve=approve, dry_run=dry_run, out=out, expect_plan=expect_plan, board=board,
                 plan_refusal=write_refusal if plan_result else None, alive=search_lock._alive, started=search_lock.process_start)     # M1, N1: a closed program's run is told from a live one
    if res.get("items") and then_search:
        if yes or ask("Assess the new jobs now (runs the normal search)? (y/N): ").strip().lower().startswith("y"):
            return then_search()
    return 1 if res.get("error") or res.get("errors") else 0


def menu(ask=input, out=print, then_search=None):
    while True:
        cfg, cv = _profile()
        data = searches.ensure(cfg, cv)
        on = searches.enabled(data)
        eligible, _ = ls.valid_search_locations(cfg, on)
        log = ls.logged_runs()           # Health 4c: his own runs only
        out("")
        out("LinkedIn search automation (Apify)")
        out(f"  {len(data['searches'])} searches ({sum(1 for s in data['searches'] if s['origin'] == 'custom')} custom), "
            f"{len(on)} switched on. Last run: " + (f"{log[-1]['when'][:16]} ({log[-1]['status']}, {log[-1]['n_items']} jobs, "
                                                   f"${log[-1]['cost_usd'] or 0:.4f})" if log else "none yet"))
        if eligible:
            est = ls.estimate(len(eligible), cfg, batches=len(ls.search_batches(eligible, cfg)))
            out(f"  Running the eligible searches costs at most ${est['most_usd']:.3f}.")
        out("  1  Run the switched-on searches")
        out("  2  Run chosen searches (by number or id)")
        out("  3  Show all searches")
        out("  4  Add a custom search")
        out("  5  Regenerate searches from your profile and the building blocks")
        out("  6  Edit searches.json in Notepad (then choose 5 to apply block changes)")
        out("  7  Connect or test the Apify account")
        out("  Q  Done")
        c = ask("Choose: ").strip().lower()
        if c in ("q", ""):
            return 0
        if c == "1":
            run_searches("enabled", ask=ask, out=out, then_search=then_search)
        elif c == "2":
            run_searches(ask("Numbers or ids, separated by commas: "), ask=ask, out=out, then_search=then_search)
        elif c == "3":
            for i, s in enumerate(data["searches"], 1):
                out(f"{i:4} {'ON ' if s.get('enabled') else 'off'} {s['id']:34} {s['location'][:20]:20} {s['query'][:60]}")
        elif c == "4":
            name, q = ask("Name: ").strip(), ask("Search words (titles, OR / AND allowed): ").strip()
            loc = ask("Location, e.g. the city and country you search: ").strip()
            s = searches.add_custom(data, name or q, q, loc) if q and loc else None
            out(f"Added {s['id']} (switched on)." if s else "Not added.")
        elif c == "5":
            reset = ask("Also reset the building blocks to the defaults and your profile? (y/N): ").strip().lower().startswith("y")
            _, msg = searches.regenerate(cfg, cv, reset_blocks=reset, published=ls.settings(cfg)["published_within"])
            out("Regenerated: " + msg)
        elif c == "6":
            if os.name == "nt":
                subprocess.Popen(["notepad.exe", str(searches.searches_file())])
                out("Opened in Notepad. Save it, then come back here.")
        elif c == "7":
            connect(ask, out)
