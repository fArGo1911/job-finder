"""P6.4g: the language a letter is written in. The setting (config.json letters.language) is 'own' (the person's own language, the default), 'advert' (the advert's language) or the
code of a language the person picks. The detection is jf.cvprofile.language_of (None = English or too short to tell). Only the AI-written letter can follow it: 'Your own sentences'
are the person's own words and stay as they are. The provenance check (jf/evidence/letter.py) is not touched by this module. Pure; nothing is sent.
BUILT because no module chose a letter's language."""
from . import cvprofile

LANGS = ("en", "sv", "de", "es", "nl", "fr")                  # English and the keys of packs/function_words.json
NAMES = {"en": "English", "sv": "Swedish", "de": "German", "es": "Spanish", "nl": "Dutch", "fr": "French"}    # said to the AI, never shown
GREETINGS = {"en": ("Dear hiring team,", "Kind regards,"), "sv": ("Hej,", "Med vänliga hälsningar,"), "de": ("Sehr geehrte Damen und Herren,", "Mit freundlichen Grüßen,"),
             "es": ("Estimado equipo de selección:", "Atentamente,"), "nl": ("Beste selectieteam,", "Met vriendelijke groet,"), "fr": ("Madame, Monsieur,", "Cordialement,")}
MIN_WORDS = 8                                                 # the same bar as language_of: shorter text states no language


def choice_of(cfg):
    """The saved choice: 'own', 'advert' or a language code; anything else, including a damaged value, is 'own'."""
    letters = (cfg or {}).get("letters") if isinstance(cfg, dict) else None
    v = str((letters or {}).get("language") or "") if isinstance(letters, dict) else ""
    return v if v in ("advert",) + LANGS else "own"


def _language(text):
    """The language code of a text, 'en' for English, or None when it is too short to tell."""
    if len(str(text or "").split()) < MIN_WORDS:
        return None
    return cvprofile.language_of(text) or "en"


def resolve(choice, advert_text="", cv_text=""):
    """The language code to write in. 'advert' falls back to the person's own language when the advert is too short to tell; an unknown choice is 'own'."""
    own = _language(cv_text) or "en"
    if choice == "advert":
        return _language(advert_text) or own
    if choice in LANGS:
        return choice
    return own


def greeting_signoff(code):
    """(greeting, sign-off) in the language; English for a code with none."""
    return GREETINGS.get(code) or GREETINGS["en"]
