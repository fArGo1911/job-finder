"""A folder of saved e-mails (.eml) read as a mailbox: no account, no network, nothing leaves the folder.

For trying Job Finder's mail reading with e-mails you saved (or invented), and for people who save mail from a client that has no
IMAP. config.json:  "mail": {"provider": "eml", "folder": "C:/path/to/emails"}.  Read-only: files are opened for reading only;
nothing is written, moved or deleted. Only the folder itself is read (no sub-folders), and only files ending .eml."""
import email
import email.policy
import re
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

from .base import MailError, MailProvider
from jf.core import errlog

MAX_BYTES = 5_000_000          # a bigger file is skipped, not read
MAX_FILES = 2000


class EmlFolderProvider(MailProvider):
    id = "eml"
    label = "A folder of saved e-mails"

    def __init__(self, folder):
        self.folder = str(folder or "").strip()
        self.username = ""

    def _files(self):
        if not self.folder:
            raise MailError("No folder is set. Type the folder that holds your saved e-mails (.eml files).", "Choose a folder")
        p = Path(self.folder).expanduser()
        if not p.is_dir():
            raise MailError("That folder was not found. Check the path and try again.", "Check the folder")
        files = sorted(f for f in p.iterdir() if f.is_file() and f.suffix.lower() == ".eml" and f.stat().st_size <= MAX_BYTES)
        return files[:MAX_FILES]

    def test(self):
        n = len(self._files())
        return True, [f"Found {n} saved e-mail{'s' if n != 1 else ''} (.eml) in the folder. Nothing is changed in it."]

    @staticmethod
    def _when(msg):
        try:
            d = parsedate_to_datetime(str(msg["date"]))
            return d.replace(tzinfo=None) if d.tzinfo else d
        except Exception as e:
            errlog.warn("eml._when", e, "The program carried on with a default.")
            return None

    def headers(self, since_date, folder=None, gm_raw=None):
        if isinstance(since_date, str):
            since_date = datetime.fromisoformat(since_date[:10])
        if isinstance(since_date, datetime):
            since_date = since_date.date()
        for f in self._files():
            try:
                with open(f, "rb") as fh:
                    msg = email.message_from_binary_file(fh, policy=email.policy.default)
            except OSError:
                continue
            when = self._when(msg)
            if isinstance(since_date, date) and when and when.date() < since_date:
                continue
            yield {"uid": f.name, "from": re.sub(r"\s+", " ", str(msg["from"] or "")),
                   "subject": re.sub(r"\s+", " ", str(msg["subject"] or "")),
                   "date": str(msg["date"] or ""), "message_id": str(msg["message-id"] or "").strip(),
                   "in_reply_to": str(msg["in-reply-to"] or "").strip(), "references": re.sub(r"\s+", " ", str(msg["references"] or "")).strip()}

    def fetch(self, uids):
        base = Path(self.folder).expanduser()
        for u in uids:
            name = Path(str(u)).name            # a name only, never a path out of the folder
            f = base / name
            if f.suffix.lower() != ".eml" or not f.is_file():
                continue
            try:
                with open(f, "rb") as fh:
                    yield fh.read()
            except OSError:
                continue
