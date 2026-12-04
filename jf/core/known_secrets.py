"""The keys Job Finder holds for this profile, as the exact text of each value, so a log, a backup or a "Copy details" block can
hide them by value (audit 11 H3). Shape-matching (errlog.scrub) misses a key that stands alone or sits in a web address; this does not.

Read from the key store, never written anywhere, never shown. Every failure means "nothing extra to hide": it never raises.
Standard library only at import time (errlog uses it)."""
from base64 import b64encode
import time
from . import errlog

MIN_LEN = 4                           # a whole key
PIECE_LEN = 6                         # one half of an id:key pair
_provider = None                      # set by jf.profile.secrets_store (the layer that owns the key store); none = nothing known
_cache = {"at": 0.0, "key": None, "values": []}


def _variants(value):
    """The value, its Basic authentication form, the halves of an 'id:key' pair, and an app password with its spaces removed."""
    out = {value} if len(value) >= MIN_LEN else set()
    if len(value) >= MIN_LEN:
        # Some providers use the API key as the Basic username with an empty password.
        out.add(b64encode((value + ":").encode("utf-8")).decode("ascii"))
    if ":" in value:
        out.update(p.strip() for p in value.split(":") if len(p.strip()) >= PIECE_LEN)
    for v in list(out):
        if " " in v:
            out.add(v.replace(" ", ""))
    return out


def set_provider(fn):
    """fn(profile_folder) -> the stored key values (text)."""
    global _provider
    _provider = fn
    forget()


def known_secrets(max_age=0, profile=None):
    """Every stored key value of this profile (longest first). max_age: seconds a recent answer may be reused (0 = ask the store now)."""
    try:
        from jf.core import paths
        here = str(profile or paths.profile_dir())
        now = time.monotonic()
        if max_age and _cache["key"] == here and now - _cache["at"] < max_age:
            return list(_cache["values"])
        found = set()
        for v in (_provider(here) if _provider else ()):
            found |= _variants(v)
        values = sorted(found, key=len, reverse=True)
        _cache.update(at=now, key=here, values=values)
        return list(values)
    except Exception as e:                                      # noqa: BLE001 - no key store here: nothing extra to hide
        errlog.warn("known_secrets.known_secrets", e, "The program carried on with a default.")
        return []


def forget():
    """Drop the short-lived answer (a test, or a key just saved)."""
    _cache.update(at=0.0, key=None, values=[])


def hide(text, values=None, max_age=0):
    """text with every known key value replaced by '...'."""
    text = str(text)
    for v in (known_secrets(max_age) if values is None else values):
        if v in text:
            text = text.replace(v, "...")
    return text
