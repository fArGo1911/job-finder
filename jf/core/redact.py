"""Blanks secrets in settings text (R-04). Lives in jf.core so the file-safety layer can use it; jf.profile.config_secrets re-exports it."""
import json
import re
from pathlib import Path

SECRET_FIELDS = ("api_key", "app_id", "app_key", "app_password", "password", "secret_key", "token", "client_secret")
MASK = ""


_ENDINGS = ("apikey", "appkey", "appid", "token", "password", "passwd", "secretkey", "clientsecret")   # compared without capitals, hyphens and underscores
_USERINFO = re.compile(r"(?<=://)([^/\s:@]+):([^/\s@]+)(?=@)")                                             # user:password@ in a web address
_QUERY = re.compile(r"(?i)([?&;](?:[\w.-]*(?:key|token|secret|password|passwd|auth|sig))=)[^&\s#\"']+")      # ?token=... , &api_key=... in a web address


def _is_secret_field(name):
    if str(name).startswith("_"):                  # a comment field ('_about_app_password') holds words, not a key
        return False
    flat = re.sub(r"[-_ ]", "", str(name).lower())
    return str(name) in SECRET_FIELDS or flat.endswith(_ENDINGS)


def _clean_string(v):
    """A web address typed into the settings (a private feed) loses its password and token parts; any other text is left as it is."""
    if "://" not in v:
        return v
    return _QUERY.sub(lambda m: m.group(1), _USERINFO.sub(lambda m: m.group(1) + ":", v))


def redacted(obj):
    """A deep copy of obj with every secret field blanked (audit 11 M3: any capitals or hyphens, and names ending in key/token/password such as accessToken,
    refresh_token, API_KEY, passwd), and the password or token part of any web address blanked. A field that only NAMES a vault entry ('secret', 'secret_name') is kept."""
    if isinstance(obj, dict):
        return {k: (MASK if _is_secret_field(k) and isinstance(v, (str, int, float)) and v != "" else redacted(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redacted(v) for v in obj]
    if isinstance(obj, str):
        return _clean_string(obj)
    return obj


def redacted_text(text):
    """Settings text with its secrets blanked. Text with no secret in it is returned exactly as it is (same bytes, same layout). Text that is not JSON
    goes through the log scrubber instead (audit 11 M3), so a half-written settings file does not carry a key into a copy."""
    try:
        data = json.loads(text.lstrip("﻿"))
    except ValueError:
        from jf.core import errlog
        return errlog.scrub(text)
    clean = redacted(data)
    if isinstance(clean, dict):
        clean.pop("profile_summary", None)
    return text if clean == data else json.dumps(clean, indent=2, ensure_ascii=False)


def copy_redacted(src, dst):
    """Copy a settings file without its secrets. A file with none is copied byte for byte. -> dst."""
    import shutil
    from jf.core import safefile        # Windows refuses the read (and the copy) while another request replaces the file: tried again (review of bdfa7fbd)
    raw = safefile._retry(lambda: Path(src).read_bytes())
    text = raw.decode("utf-8-sig", "replace")
    out = redacted_text(text)
    if out is text or out == text:
        safefile._retry(lambda: shutil.copy2(src, dst))
    else:
        Path(dst).write_text(out, encoding="utf-8")
    return dst
