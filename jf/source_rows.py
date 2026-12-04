"""One Settings row per source, with current eligibility and its latest recorded attempt kept separately."""

MORE = ("career_sites", "linkedin")


def note(stats, key, n):
    """A source returned n adverts (added up when a source reports twice)."""
    by = stats.setdefault("read_by_source", {})
    by[key] = by.get(key, 0) + int(n or 0)


def note_failed(stats, key):
    stats.setdefault("silent_sources", [])
    if key not in stats["silent_sources"]:
        stats["silent_sources"].append(key)


def note_unfinished(stats, key):
    keys = stats.setdefault("unfinished_sources", [])
    if key not in keys:
        keys.append(key)


def radius_notice(key, named, cfg):
    """Disclose when a location-aware source searched without the selected radius."""
    from jf import i18n
    if key in {"adzuna", "linkedin", "linkedin_search", "recruiters", "career_sites"}:
        return ""
    return i18n.t("src.radius_unavailable", i18n.language(cfg), places=", ".join(named)) if named else ""


def record(stats):
    """What the search log keeps: {by_source, silent}."""
    out = {"by_source": dict(stats.get("read_by_source") or {}), "silent": list(stats.get("silent_sources") or [])}
    if stats.get("unfinished_sources"):
        out["unfinished"] = list(stats["unfinished_sources"])
    return out


def _free_history(runs):
    history, older = {}, False
    for r in runs or ():
        if not isinstance(r, dict) or r.get("trial") or r.get("paid_only"):
            continue
        counts = r.get("by_source")
        older |= not isinstance(counts, dict)
        counts = counts if isinstance(counts, dict) else {}
        silent = {key for key in r["silent"] if isinstance(key, str)} if isinstance(r.get("silent"), list) else set()
        unfinished = {key for key in r["unfinished"] if isinstance(key, str)} if isinstance(r.get("unfinished"), list) else set()
        for key in counts.keys() | silent | unfinished:
            n = counts.get(key)
            n = n if type(n) is int and n >= 0 else None
            if key in unfinished:
                state = "unfinished"
            elif key in silent:
                state = "partial" if n else "silent"
            elif n is not None:
                state = "last"
            else:
                continue
            history[key] = {"state": state, "n": n, "when": r.get("when") or ""}
    return history, {"state": "old" if older else "never", "n": None, "when": ""}


def build(lines, countries, runs, has_key=None):
    """Group the registry rows without turning a skipped source into a new attempt."""
    has_key = has_key or (lambda k: False)
    mine = {str(c).lower() for c in countries or []}
    history, default = _free_history([runs] if isinstance(runs, dict) else runs)
    out = {"free": [], "signup": [], "paid": [], "more": [], "other": []}
    seen = set()
    for x in lines:
        key = x.get("key")
        if not key or key in seen:
            continue
        seen.add(key)
        covers = [str(c).lower() for c in x.get("countries") or []]
        everywhere = "*" in covers
        row = {"key": key, "label": x.get("label", key), "covers": [] if everywhere else covers,
               "needs_key": bool(x.get("needs_key")), "eligibility": "included", **history.get(key, default)}
        if x.get("paid"):
            row["eligibility"] = "paid"
            out["paid"].append(row)
        elif not everywhere and not (mine & set(covers)):
            row["eligibility"] = "outside"
            out["other"].append(row)
        elif key in MORE:
            out["more"].append(row)
        elif x.get("needs_key"):
            if not has_key(key):
                row["eligibility"] = "needs_key"
            out["signup"].append(row)
        else:
            out["free"].append(row)
    return out


def paid_history(runs, board):
    """Summarize the most recent paid attempt for this board, including its completed batches."""
    matching = [r for r in runs if (r.get("board") or "linkedin") == board]
    if not matching:
        return {"state": "never", "n": None, "when": ""}
    last = matching[-1]
    attempt = last.get("attempt_id")
    batches = [r for r in matching if r.get("attempt_id") == attempt] if attempt else [last]
    counts = [r["n_items"] for r in batches if type(r.get("n_items")) is int and r["n_items"] >= 0]
    n = sum(counts)
    statuses = {str(r.get("status") or "").upper() for r in batches}
    if any(r.get("start_unclear") for r in batches) or statuses & {"READY", "RUNNING", "TIMING-OUT", "ABORTING"}:
        state = "pending"
    elif any(r.get("source_issue") or r.get("rate_limited") or r.get("error") for r in batches) or statuses - {"SUCCEEDED", ""}:
        state = "partial" if n else "stopped" if "ABORTED" in statuses else "failed"
    elif any(r.get("without_body") for r in batches):
        state = "incomplete_ads"
    else:
        state = "last" if statuses == {"SUCCEEDED"} and len(counts) == len(batches) else "recorded"
    return {"state": state, "n": n if state in ("last", "partial", "incomplete_ads") else None, "when": last.get("when") or ""}
