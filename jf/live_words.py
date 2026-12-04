"""S14 (audit 14): the sentences the program builds while it runs, said in the language of the profile.

A sentence put together in code ("Shown: Applied (Good, score 82)", the cost line of a task, the answer of the free-form search) used to be written as an English
f-string, so a Swedish profile saw English. Here each one is a catalogue row with {placeholders}, asked for by name: say("live.whynot_shown", where=..., category=..., score=...).
The language is read from the profile (config.json) every time, so a language switch shows on the very next call; with no profile or no row the English text comes back
(English cannot change). BUILT here, not borrowed (a dozen lines over jf/i18n.py)."""
from . import i18n


def language():
    """The language in force for the profile on this computer (the reference when there is none or it cannot be read)."""
    try:
        from jf.core import load_json, paths
        return i18n.language(load_json(paths.P("config.json"), {}))
    except Exception:  # deliberate: a sentence in English beats no sentence   # noqa: BLE001
        return i18n.REFERENCE


def say(row, lang=None, **fill):
    """The row's text in `lang` (default: the profile's language), filled with the placeholders given."""
    return i18n.t(row, lang or language(), **fill)


def occupations_not_a_list(lang=None):
    return i18n.t("setup.occupations.not_a_list", lang or language())


def occupations_none_given(lang=None):
    return i18n.t("setup.occupations.none_given", lang or language())


def occupations_none_known(lang=None):
    return i18n.t("setup.occupations.none_known", lang or language())


# One function per sentence, each asking for its row by a literal name (the wording standard finds a row's use by reading a literal call that asks for it).
def cost_words(words, lang=None):
    return i18n.t("live.cost_words", lang or language(), words=words)


def cost_local(words, lang=None):
    return i18n.t("live.cost_local", lang or language(), words=words)


def cost_price(base, price, service, lang=None):
    return i18n.t("live.cost_price", lang or language(), base=base, price=price, service=service)


def cost_press(base, lang=None):
    return i18n.t("live.cost_press", lang or language(), base=base)


PAID_WORDS = {                                         # the paid-search chooser's words (jf/paid_actors.py)
    "title": lambda lang: i18n.t("live.paid_title", lang), "reset": lambda lang: i18n.t("live.paid_reset", lang),
    "earlier": lambda lang: i18n.t("live.paid_earlier", lang), "unavailable": lambda lang: i18n.t("live.paid_unavailable", lang),
    "list_error": lambda lang: i18n.t("live.paid_list_error", lang), "note": lambda lang: i18n.t("live.paid_note", lang),
    "checked_note": lambda lang: i18n.t("live.paid_checked_note", lang), "curious": lambda lang: i18n.t("live.apify_curious", lang),
}


def paid(name, lang=None):
    return PAID_WORDS[name](lang or language())


def first_empty(lang=None):
    return i18n.t("live.first_empty", lang or language())


WHERE = {                                              # the tab the free-form search says a job is on (English value -> its row)
    "Applied": "dash.tab.applied", "Rejected by me": "dash.tab.rejected", "Saved": "dash.tab.saved",
    "Low relevance tab": "live.where_low", "Older or reviewed": "dash.tab.seen", "Title only": "dash.tab.titleonly",
    "Needs review": "dash.tab.review", "New matches": "dash.tab.new",
}


def where(name, lang=None):
    """The name of the tab a job is on, in the profile's language; a name with no row is returned as it is."""
    if name == "Low relevance tab":
        return i18n.t("live.where_low", lang or language())
    return say(WHERE[name], lang) if name in WHERE else name


def whynot_shown(where_name, category, score, lang=None):
    """'Shown: Applied (Good, score 82)' said in the language."""
    return i18n.t("live.whynot_shown", lang or language(), where=where(where_name, lang), category=category, score=score)


def whynot_rejected(reason, lang=None):
    return i18n.t("live.whynot_rejected", lang or language(), reason=reason or "")


def whynot_none(places, lang=None):
    """The note under a free-form search that found nothing; `places` is the person's own place names, or "" for none."""
    lang = lang or language()
    return i18n.t("live.whynot_none", lang, places=places or i18n.t("better.places_default", lang)) + " " + i18n.t("live.whynot_add", lang)

def limit_rtw_in_passing(lang=None):
    """The reason shown when an advert says the right to work sideways (jf/limits.py implied_limits)."""
    return i18n.t("live.limit_rtw_in_passing", lang or language())


def limit_advert_language(language_name, lang=None):
    """The reason shown when an advert names no language and is written in one (jf/limits.py implied_limits)."""
    return i18n.t("live.limit_advert_language", lang or language(), language=language_name)


def level_at(level, lang=None):
    """The card step when the advert's seniority (read by the domain crunch) is at the person's level (Matcher.apply_crunch)."""
    return i18n.t("live.level_at", lang or language(), level=level)


def level_above(level, lang=None):
    """The card step when the advert's seniority is one rung above the person's level (Matcher.apply_crunch)."""
    return i18n.t("live.level_above", lang or language(), level=level)


def level_below(level, lang=None):
    """The card step when the advert's seniority is below the person's level (Matcher.apply_crunch)."""
    return i18n.t("live.level_below", lang or language(), level=level)


def level_below_line(level, lang=None):
    """The card step when the advert's seniority is an individual level (junior, mid, senior) below the person's: below the pass line (Matcher.apply_crunch, verdict work (b))."""
    return i18n.t("live.level_below_line", lang or language(), level=level)


def manager_below_line(level, lang=None):
    """The card step when the advert is read as a manager below the person's level and its title names no higher level: below the pass line (Matcher.apply_crunch, CV5)."""
    return i18n.t("live.manager_below_line", lang or language(), level=level)


def scope_narrow(scope, lang=None):
    """The card step when the advert's scope is one country or less and the person looks for international roles (Matcher.apply_crunch)."""
    return i18n.t("live.scope_narrow", lang or language(), scope=scope)


def scope_wide(scope, lang=None):
    """The card step when the advert's scope is several countries or worldwide (Matcher.apply_crunch)."""
    return i18n.t("live.scope_wide", lang or language(), scope=scope)


def sector_other(sector, lang=None):
    """The card step when the employer's sector, read with a checked quote, is none of the sectors the search asks for (Matcher.apply_crunch)."""
    return i18n.t("live.sector_other", lang or language(), sector=sector)


def advert_written_in(language_name, lang=None):
    """The card fact when an advert is written in a language the person's CV does not list: shown, never a filter (Matcher.apply_crunch)."""
    return i18n.t("live.advert_written_in", lang or language(), language=language_name)
