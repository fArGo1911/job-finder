"""The default currency for a pay amount: the main currency of the country of the person's first place (design rule 22.3). The person can always change it.
BORROWED from Unicode CLDR (release-46-1, Unicode License v3): the data is packs/country_currency.json, built by devtools/build_country_currency.py from CLDR's
currencyData and its territory names in six languages; nothing about a country or a currency is written in this code. A country with several current
currencies gets the first one CLDR lists (its main one). A country the pack does not know gives '' (the box stays empty, never a guess)."""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from jf.core import errlog

PACK = Path(__file__).resolve().parent.parent / "packs" / "country_currency.json"


@lru_cache(maxsize=1)
def _pack():
    try:
        d = json.loads(PACK.read_text(encoding="utf-8"))
        return d["currency"], d["names"]
    except (OSError, ValueError, KeyError) as e:
        errlog.warn("currency_default._pack", e, "No default currency is offered.")
        return {}, {}


def _fold(s):
    s = unicodedata.normalize("NFKD", str(s or "").casefold())
    return re.sub(r"\s+", " ", "".join(c for c in s if not unicodedata.combining(c))).strip(" .,")


def for_country(country):
    """'Spain', 'España', 'Malaysia', 'nigeria', 'SE' -> 'EUR', 'EUR', 'MYR', 'NGN', 'SEK'; '' when the country is not known."""
    currency, names = _pack()
    code = names.get(_fold(country))
    return currency.get(code, "") if code else ""
