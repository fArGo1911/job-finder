"""Keeps secrets out of files (R-04). BUILT because nothing in keyring or the standard library does this job for Job Finder's own files.

What it does:
- redacted(obj): a copy of settings with every key, app password and token blanked, at every depth. Used for every copy of config.json
  that is written (the dated config.backup-* copies and the settings inside a backup zip), so a copy never holds a secret.
- inline_mail_password(cfg): True when the settings still hold an app password typed into the old mailbox section. It is never read any more;
  mail_notice() says so once, in plain words, and points to Settings > Connections (Windows Credential Manager).
- scrub(text, *secrets): the text with each known secret (and anything shaped like a key in a URL or header) replaced, for errors and logs.
Nothing here reads or writes Windows Credential Manager."""
import json
import re
from pathlib import Path

from jf.core.redact import MASK, SECRET_FIELDS, copy_redacted, redacted, redacted_text  # noqa: F401  (re-exported)

NOTICE_FLAG = "inline_mail_password_told"


def inline_mail_password(cfg):
    mb = ((cfg or {}).get("linkedin") or {}).get("mailbox") or {}
    mail = (cfg or {}).get("mail") or {}
    return bool((isinstance(mb, dict) and mb.get("app_password")) or (isinstance(mail, dict) and mail.get("app_password")))


def mail_notice(cfg, lang=None, flags=None):
    """The one plain sentence for an app password found in the settings file, or '' (none found, or already told). flags: a dict kept by the
    caller (a state file); the sentence is given once per flags dict."""
    if not inline_mail_password(cfg):
        return ""
    if flags is not None:
        if flags.get(NOTICE_FLAG):
            return ""
        flags[NOTICE_FLAG] = True
    from jf import i18n
    return i18n.t("sec.inline_mail_password", lang) + " " + i18n.t("sec.inline_mail_password2", lang)


def moved_notice(flags, lang=None):
    """R96-6: the one sentence saying Job Finder moved the app password from the settings file into Windows Credential Manager; '' when it did not or was told."""
    if not isinstance(flags, dict) or not flags.get("mail_pw_moved") or flags.get("mail_pw_moved_told"):
        return ""
    flags["mail_pw_moved_told"] = True
    from jf import i18n
    return i18n.t("sec.mail_pw_moved", lang)


_LONG = re.compile(r"(?i)((?:api[_-]?key|app[_-]?key|app[_-]?password|password|token|authorization)[\"'=:\s]+(?:bearer\s+|basic\s+)?)([^\s\"'&,;]{6,})")


def scrub(text, *secrets):
    """text with each given secret (and a value after a word like password= or api_key=) replaced by '...'."""
    out = str(text)
    for s in secrets:
        if s and len(str(s)) >= 3:
            out = out.replace(str(s), "...")
    return _LONG.sub(lambda m: m.group(1) + "...", out)
