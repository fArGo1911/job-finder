"""One rule for paid searching (SOURCES-TAB, design SEARCH-SOURCES-AND-FEW-RESULTS section 3).

Before: two stored switches that could disagree: linkedin_search.paid_runs (Settings > Scoring, "Allow paid searches") and paid.sites (Settings > Connections).
A paid run needed both. Now: paid searching is on exactly when a site has a search chosen (and the terms and key are accepted); paid_runs only mirrors that,
so every reader of the old value keeps working. `fold` turns an old settings file into that shape without changing what it meant. A tick is only ever moved aside
(paid.sites_kept) by fold or an Off, and is deleted only when the person chooses sites. Every writer of paid_runs goes through this module (review 0445, findings 1, 2, 5, 6)."""
import copy

# Sources available for new paid runs. Historical receipts use their original board.
SITES = ("indeed", "glassdoor")


def _names(s):
    if not isinstance(s, list):
        return []
    return [x for x in dict.fromkeys(str(v).strip().lower() for v in s) if x in SITES]      # read as the runtime gate reads a name


def _sites(cfg):
    p = cfg.get("paid") if isinstance(cfg, dict) else None
    return _names(p.get("sites")) if isinstance(p, dict) else []


def _kept(cfg):
    p = cfg.get("paid") if isinstance(cfg, dict) else None
    return _names(p.get("sites_kept")) if isinstance(p, dict) else []


def fold(cfg):
    """The settings with the two paid values made one. Pure: returns a copy. A profile with no paid block is returned as it is (never set up = off)."""
    out = copy.deepcopy(cfg) if isinstance(cfg, dict) else {}
    p = out.get("paid")
    if not isinstance(p, dict):
        return out
    ls = out.get("linkedin_search")
    ls = ls if isinstance(ls, dict) else {}
    sites = _sites(out)
    if ls.get("paid_runs") is not True and sites:        # the old switch was off: nothing is chosen; the ticks are kept aside
        p["sites_kept"] = sites
        sites = []
    p["sites"] = sites
    out["linkedin_search"] = dict(ls, paid_runs=bool(sites))
    return out


def choose(cfg, sites):
    """The person chose these sites (none = Not searched). Both stored values in step; kept ticks are dropped only when sites are chosen."""
    out = fold(cfg)
    if not isinstance(out.get("paid"), dict):
        out["paid"] = {}
    chosen = _names(list(sites or []))
    out["paid"]["sites"] = chosen
    if chosen:
        out["paid"].pop("sites_kept", None)
    out["linkedin_search"] = dict(out.get("linkedin_search") or {}, paid_runs=bool(chosen))
    return out


def switch(cfg, on):
    """The Run bar's and LinkedIn Off's switch. -> (new settings, ok). On brings back the ticks kept aside; with no site anywhere it stays off (ok False).
    Off moves the ticks aside, so a later On restores them."""
    out = fold(cfg)
    if not isinstance(out.get("paid"), dict):       # never set up (no paid block): the run gate refuses it anyway ("missing"); the switch keeps its old meaning
        out["linkedin_search"] = dict(out.get("linkedin_search") or {}, paid_runs=bool(on))
        return out, True
    sites = _sites(out)
    if on:
        sites = sites or _kept(out)
        if not sites:
            return out, False
        return choose(out, sites), True
    if sites and isinstance(out.get("paid"), dict):
        out["paid"]["sites_kept"] = sites
        out["paid"]["sites"] = []
    out["linkedin_search"] = dict(out.get("linkedin_search") or {}, paid_runs=False)
    return out, True


def would_rearm(cfg):
    """The sites that switching paid searching On would bring back: ticks kept aside that the tab showed as Not searched. [] when sites are already chosen."""
    out = fold(cfg)
    return [] if _sites(out) else _kept(out)


def after_key_saved(cfg, now):
    """The Apify key was just tested: terms accepted and key tested now, LinkedIn features on. Paid searching is on only if a site is chosen (before: always on, re-arming ticks that were off)."""
    out = fold(cfg)
    out["features"] = dict(out.get("features") or {}, linkedin=True)
    out["paid"] = dict(out.get("paid") or {}, terms_accepted_at=now, token_ok_at=now)
    out["paid"].setdefault("sites", [])
    out["linkedin_search"] = dict(out.get("linkedin_search") or {}, paid_runs=bool(_sites(out)))
    return out


def on(cfg, board="linkedin"):
    """Is paid searching on for this site: chosen, terms accepted, key tested. Anything unreadable is off."""
    p = cfg.get("paid") if isinstance(cfg, dict) else None
    if not isinstance(p, dict):
        return False
    return bool(board in _sites(cfg) and str(p.get("terms_accepted_at") or "").strip() and str(p.get("token_ok_at") or "").strip()
                and (cfg.get("linkedin_search") or {}).get("paid_runs") is True)
