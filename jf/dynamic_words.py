"""R116-1: the sentences a search writes into its results (a source's answer, the CV note, the local AI line, the reason a job was left out) are English in
last_results.json. The Health page says them in the profile's language: each known sentence has a catalogue row (dyn.*) and a pattern; a sentence not in the table
is left as it is (never a broken page). `say(text, lang)` -> the text in `lang`. English (the reference) is returned unchanged."""
import re

from . import i18n


def _r(pattern, say):
    return re.compile(pattern, re.S), say


def _fix(text, lang):
    return say(text, lang)


_TABLE = [
    _r(r"excluded employer \(employers\.json\)", lambda m, lg: i18n.t("dyn.rej_employer", lg)),
    _r(r"(\d[\d,]*) jobs?", lambda m, lg: i18n.t("dyn.n_jobs_one", lg) if m[1] == "1" else i18n.t("dyn.n_jobs", lg, n=m[1])),
    _r(r"(.+) read; (\d+) experience areas from it are matched against every full advert", lambda m, lg: i18n.t("dyn.cv_read_areas", lg, file=m[1], n=m[2])),
    _r(r"read .+ \(([\d,]+) characters\); (\d+) experience areas? from it (?:are|is) matched against every full advert",
       lambda m, lg: i18n.t("dyn.cv_read_chars_areas", lg, chars=m[1].replace(",", "\u00a0"), n=m[2]) if lg == "sv-SE" else m[0]),      # R146: the sentence as read_cv writes it now
    _r(r"(.+) read - the short profile text in config\.json was used instead", lambda m, lg: i18n.t("dyn.cv_read_profile", lg, file=m[1])),
    _r(r"(.+) read", lambda m, lg: i18n.t("dyn.cv_read", lg, file=m[1])),
    _r(r"assessed in full but scored below (\d+)", lambda m, lg: i18n.t("dyn.rej_scored_below", lg, n=m[1])),
    _r(r"switched off in (?:config\.json|your settings)", lambda m, lg: i18n.t("dyn.ai_off", lg)),
    _r(r"skipped for this run \(--no-ai\)", lambda m, lg: i18n.t("dyn.ai_skipped_run", lg)),
    _r(r"skipped - the Ollama address in config\.json is not on this PC", lambda m, lg: i18n.t("dyn.ai_skipped_address", lg)),
    _r(r"skipped - the Ollama model in config\.json is a cloud model, so it is not on this PC", lambda m, lg: i18n.t("dyn.ai_skipped_cloud", lg)),
    _r(r"Ollama did not answer within a few seconds \(it may be starting or busy\)", lambda m, lg: i18n.t("dyn.ai_slow", lg)),
    _r(r"Ollama is not running \(nothing answers at (.+)\)", lambda m, lg: i18n.t("dyn.ai_not_running_at", lg, url=m[1])),
    _r(r"Ollama is not running", lambda m, lg: i18n.t("dyn.ai_not_running", lg)),
    _r(r"Ollama gave an answer Job Finder could not read", lambda m, lg: i18n.t("dyn.ai_unreadable", lg)),
    _r(r"Quit Ollama from its icon by the clock and start it again from the Start menu\.", lambda m, lg: i18n.t("dyn.ai_restart", lg)),
    _r(r"Install the model: in a command window type  ollama pull (.+)  \(a large download, once\)\.", lambda m, lg: i18n.t("dyn.ai_install", lg, model=m[1])),
    _r(r"Wait a minute and look again; if it stays, quit Ollama from its icon by the clock and start it again\.", lambda m, lg: i18n.t("dyn.ai_wait", lg)),
    _r(r"Start Ollama from the Start menu \(or type  ollama serve  in a command window\); Job Finder notices within a minute\.", lambda m, lg: i18n.t("dyn.ai_start", lg)),
    _r(r"switched off in (?:config\.json \(ollama > enabled\)|your settings)", lambda m, lg: i18n.t("dyn.ai_off_enabled", lg)),
    _r(r"the Ollama address in config\.json is not on this PC", lambda m, lg: i18n.t("dyn.ai_address", lg)),
    _r(r"Ollama runs, but the model '(.+)' is not installed", lambda m, lg: i18n.t("dyn.ai_no_model", lg, model=m[1])),
    _r(r"Ollama answered with an error \(HTTP (\d+)\)", lambda m, lg: i18n.t("dyn.ai_http", lg, code=m[1])),
    _r(r"(.+) - rule-based assessment used\. To use it: (.+)", lambda m, lg: i18n.t("dyn.ai_rules_used", lg, why=say(m[1], lg), fix=say(m[2], lg))),
    _r(r"(\d+) of (\d+) vacancies read locally by (.+?) together with your CV(?:; (\d+) failed and kept their rule-based assessment)?",
       lambda m, lg: i18n.t("dyn.ai_read_cv", lg, n=m[1], total=m[2], model=m[3]) + (i18n.t("dyn.ai_failed", lg, failed=m[4]) if m[4] else "")),
]

# the reasons a job is left out: matched by their English catalogue text, so no sentence is written twice
_REASONS = [
    lambda lg: i18n.t("dyn.rej_individual", lg),
    lambda lg: i18n.t("dyn.rej_junior", lg),
    lambda lg: i18n.t("dyn.rej_not_senior", lg),
    lambda lg: i18n.t("dyn.rej_not_role", lg),
    lambda lg: i18n.t("dyn.rej_noncommercial", lg),
    lambda lg: i18n.t("dyn.rej_tech_ops", lg),
    lambda lg: i18n.t("dyn.rej_sentence", lg),
    lambda lg: i18n.t("dyn.rej_outside", lg),
    lambda lg: i18n.t("dyn.rej_closed", lg),
    lambda lg: i18n.t("dyn.rej_no_commercial", lg),
    lambda lg: i18n.t("dyn.rej_no_team", lg),
    lambda lg: i18n.t("dyn.rej_sales", lg),
    lambda lg: i18n.t("dyn.rej_callcentre", lg),
    lambda lg: i18n.t("dyn.rej_site", lg),
]


def say(text, lang):
    """`text` in `lang` when it is one of the known sentences (whole text, or a known sentence with its numbers); otherwise as it is."""
    if not isinstance(text, str) or not text or not lang or lang == i18n.REFERENCE:
        return text
    t = text.strip()
    for rx, fn in _TABLE:
        m = rx.fullmatch(t)
        if m:
            return fn(m, lang)
    for fn in _REASONS:
        if fn(i18n.REFERENCE) == t:
            return fn(lang)
    return text
