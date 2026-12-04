"""Gmail over IMAP with an app password (Google sign-in is deliberately not used). Same read-only rules as imap.py, which
borrows imap_tools (Apache-2.0) for the connection, search and fetch."""
import re
from datetime import date, datetime, timedelta
from urllib.parse import quote

from imap_tools import AND
from imap_tools.errors import ImapToolsError

from jf import i18n

from .base import MailError, offline_error
from .imap import ImapProvider, _as_date

HOST, PORT = "imap.gmail.com", 993


class GmailProvider(ImapProvider):
    id = "gmail"
    label = "Gmail"
    LOGIN_REFUSED = ("Gmail refused the sign-in. App passwords need 2-Step Verification turned on in your Google account. "
                     "Work or school accounts and accounts with Advanced Protection cannot make app passwords. "
                     "Check the username and paste the 16-letter app password again.")

    def __init__(self, username, secret_getter, folder="INBOX", imap_factory=None, host=HOST, port=PORT):
        super().__init__(host or HOST, port or PORT, username, secret_getter, folder, imap_factory)

    # headers(since_date, folder, gm_raw=...) is ImapProvider's: gm_raw is an optional Gmail search ('X-GM-RAW') that lets
    # Gmail do the word filtering; without it the search is 'SINCE <date>' only, the same as every other IMAP server.

    def all_mail_folder(self):
        """Gmail's 'All Mail' folder, whatever language Gmail is set to (the server marks it \\All); else the configured folder. A read-only LIST."""
        box = self._connect()
        try:
            folders = box.folder.list()
        except OSError:
            raise offline_error()
        except ImapToolsError:
            return self.folder
        for f in folders:
            if "\\All" in f.flags:
                return f.name
        return self.folder

    def thread_uids(self, since_date, msgids, folder=None):
        """UIDs (in All Mail) of the mail since the date in the Gmail threads of the given Message-IDs (step M, fetch by thread: a reply
        'Tuesday works' to a stored job mail names no search word). Read-only: X-GM-RAW 'rfc822msgid:' finds each stored mail (a year
        further back), FETCH (X-GM-THRID) reads its thread id only, SEARCH X-GM-THRID lists the thread. An id that is not a plain
        address is never put into the search."""
        ids = list(dict.fromkeys(m for m in (str(x).strip().strip("<>") for x in msgids or ()) if re.fullmatch(r"[\w.@+=-]+", m)))
        if not ids:
            return []
        box = self._select(folder or self.all_mail_folder())
        start = since_date if isinstance(since_date, datetime) else datetime.combine(since_date, datetime.min.time()) if isinstance(since_date, date) else datetime.fromisoformat(str(since_date)[:10])
        roots = []
        for i in range(0, len(ids), 20):
            roots += self._ids(box, start - timedelta(days=365), " OR ".join("rfc822msgid:" + m for m in ids[i:i + 20]))
        if not roots:
            return []
        out = []
        try:
            typ, data = box.client.uid("FETCH", ",".join(dict.fromkeys(roots)), "(X-GM-THRID)")
            threads = list(dict.fromkeys(t.decode() for d in (data or ()) if isinstance(d, bytes) for t in re.findall(rb"X-GM-THRID (\d+)", d)))
            crit = str(AND(date_gte=_as_date(start))).strip("()")
            for t in threads:
                typ, data = box.client.uid("SEARCH", crit, "X-GM-THRID", t)
                if typ == "OK" and data and data[0]:
                    out += data[0].decode().split()
        except OSError:
            raise offline_error()
        except ImapToolsError:
            raise MailError(i18n.t("mail.err.search_failed"))       # catalogue row; the button is MailError's own "Try again"
        return list(dict.fromkeys(out))

    def open_url(self, message_id):
        mid = str(message_id or "").strip().strip("<>")
        return "https://mail.google.com/mail/u/0/#search/" + quote("rfc822msgid:" + mid, safe="") if mid else ""
