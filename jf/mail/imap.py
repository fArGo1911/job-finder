"""Read-only IMAP mailbox (iCloud, Gmail, Yahoo, Fastmail, or any IMAP server).

BORROWED from imap_tools (https://github.com/ikvk/imap_tools, Apache-2.0, pinned in requirements.txt, 18 Nov 2026, D-31):
the connection, LOGIN, folder SELECT, search-query building (AND(date_gte=...)), batched FETCH and the message parser.
What is ours is only the read-only rule and the plain-English errors.

Read-only by behaviour, not by trust: the folder is opened with folder.set(readonly=True), the search is 'SINCE <date>' only
(no CHARSET unless Gmail's own word search is asked for) and every fetch is mark_seen=False (BODY.PEEK), so nothing is marked
read. The only commands this file ever causes are LOGIN, SELECT (read-only), UID SEARCH, UID FETCH, LIST (Gmail's All Mail
lookup) and LOGOUT. An app password can in theory do more than read; Job Finder only ever reads."""
import email
import email.policy
import re
import ssl
from datetime import date, datetime

import imap_tools
from imap_tools import AND
from imap_tools.errors import ImapToolsError, MailboxFolderSelectError, MailboxLoginError, MailboxUidsError

from .base import MailError, offline_error, MailProvider

# verified=False: host and port are from memory and must be checked on the provider's own page before they are relied on
PRESETS = {
    "icloud": {"label": "iCloud Mail", "host": "imap.mail.me.com", "port": 993, "verified": True,
               "short_username": True, "note": "Use an app-specific password, not your Apple Account password."},
    "gmail": {"label": "Gmail", "host": "imap.gmail.com", "port": 993, "verified": True,
              "note": "Needs 2-Step Verification and an app password."},
    "yahoo": {"label": "Yahoo Mail", "host": "imap.mail.yahoo.com", "port": 993, "verified": False,
              "note": "Create an app password in Account Security."},
    "fastmail": {"label": "Fastmail", "host": "imap.fastmail.com", "port": 993, "verified": False,
                 "note": "Create an app password under Connected apps and API tokens."},
}

CERT_REFUSED = ("The mail server could not prove who it is, so Job Finder did not sign in. "
                "This can happen on public Wi-Fi.")

BATCH = 25
TIMEOUT = 40


def _as_date(d):
    if isinstance(d, str):
        d = datetime.fromisoformat(d[:10])
    if isinstance(d, datetime):
        d = d.date()
    if not isinstance(d, date):
        raise ValueError("since_date must be a date")
    return d


def _default_client(host, port):
    """The real connection: imap_tools opens the TLS socket; its client is what the mailbox wrapper drives."""
    return imap_tools.MailBox(host, port, timeout=TIMEOUT, ssl_context=ssl.create_default_context()).client


class _Box(imap_tools.mailbox.BaseMailBox):
    """imap_tools' mailbox over a client the factory made (so tests hand it a fake, production hands it the real one)."""

    def __init__(self, client):
        self._given = client
        super().__init__()

    def _get_mailbox_client(self):
        return self._given


class ImapProvider(MailProvider):
    id = "imap"
    label = "IMAP mailbox"
    LOGIN_REFUSED = ("The mail server refused the sign-in. Check the username and the app password "
                     "(your normal password usually does not work).")

    def __init__(self, host, port, username, secret_getter, folder="INBOX", imap_factory=None, short_username=False):
        self.host, self.port, self.username = host, int(port or 993), username
        self.secret_getter = secret_getter
        self.folder = folder or "INBOX"
        self.imap_factory = imap_factory or _default_client
        self.short_username = short_username          # iCloud: the part before @ first, the full address on failure
        self._box = None
        self._selected = None

    # ---- connection ----
    def _logins(self):
        names = [self.username]
        if self.short_username and "@" in self.username:
            names.insert(0, self.username.split("@")[0])
        return names

    def _connect(self):
        if self._box is not None:
            return self._box
        secret = self.secret_getter()
        if not secret:
            raise MailError("No app password is saved for this mailbox. Enter it again.", "Enter the app password")
        from jf.core import outbound
        outbound.log_event("Mail sign-in (reads only)", self.host, "mail")        # audit 11 M8: one line per sign-in, host only, never the address or password
        try:
            box = _Box(self.imap_factory(self.host, self.port))
        except ssl.SSLCertVerificationError as e:
            raise MailError(CERT_REFUSED, "Check the mail server") from e
        except OSError:
            raise offline_error()
        last = None
        for name in self._logins():
            try:
                box.login(name, secret, initial_folder=None)
                self._box = box
                return box
            except MailboxLoginError as e:
                last = e
            except OSError:
                self._quiet_logout(box)
                raise offline_error()
            except UnicodeError:
                self._quiet_logout(box)
                raise MailError("The server cannot take that password as typed (it has a character outside the basic set). Check it.", "Check the app password")
            except Exception as e:                         # imaplib's own IMAP4.error (an 'abort' or a 'BAD') also means refused
                if type(e).__module__.split(".")[0] != "imaplib":
                    self._quiet_logout(box)
                    raise
                last = e
        try:
            box.logout()                                   # do not leave the refused connection open
        except Exception:                                  # noqa: BLE001  # deliberate: closing a connection that may already be gone
            pass
        raise MailError(self.LOGIN_REFUSED, "Check the app password") from last

    def _select(self, folder):
        box = self._connect()
        folder = folder or self.folder
        if self._selected != folder:
            try:
                box.folder.set(folder, readonly=True)
            except OSError:
                raise offline_error()
            except MailboxFolderSelectError:
                raise MailError(f"The folder '{folder}' could not be opened. Choose the folder again.", "Choose the folder")
            self._selected = folder
        return box

    @staticmethod
    def _quiet_logout(box):
        try:
            box.logout()
        except Exception:                                  # noqa: BLE001  (the connection may already be gone)  # deliberate: closing a connection that may already be gone
            pass

    def _dropped(self, e):
        """imaplib's own errors (a BAD reply, a dropped connection) are not OSErrors: say so plainly and forget the dead connection."""
        if type(e).__module__.split(".")[0] == "imaplib":
            self.close()
            raise MailError("The connection to the mail server dropped or was refused. Try again.", "Try again") from e

    def close(self):
        box, self._box, self._selected = self._box, None, None
        if box is not None:
            try:
                box.logout()
            except Exception:                              # noqa: BLE001  (closing a dead connection)  # deliberate: closing a connection that may already be gone
                pass

    # ---- the interface ----
    def test(self):
        try:
            self._select(self.folder)
        except MailError as e:
            return False, [e.message]
        return True, [f"Signed in to {self.host} as {self.username}.",
                      f"The folder '{self.folder}' opened read-only. Job Finder only reads; it never changes mail."]

    def _ids(self, box, since_date, gm_raw=None):
        """UIDs of the mail since the date. Plain 'SINCE' (no CHARSET) unless Gmail's own word search is given."""
        crit = str(AND(date_gte=_as_date(since_date))).strip("()")        # imap_tools writes 'SINCE 5-Mar-2026' (English months)
        try:
            if gm_raw:
                # Gmail's own word search goes as a UTF-8 LITERAL (RFC 3501: 8-bit text and quotes cannot sit in a quoted string),
                # the query untouched, so 'ansökan' and "next steps" mean what they say
                box.client.literal = str(gm_raw).encode("utf-8")
                typ, data = box.client.uid("SEARCH", "CHARSET", "UTF-8", crit, "X-GM-RAW")
                if typ != "OK":
                    raise MailboxUidsError(command_result=(typ, data), expected="OK")
                return data[0].decode().split() if data and data[0] else []
            return box.uids(crit, None)
        except OSError:
            raise offline_error()
        except ImapToolsError:
            raise MailError("The mail server could not search this folder.", "Try again")
        except Exception as e:
            self._dropped(e)
            raise
        finally:
            box.client.literal = None                      # never let a literal ride on the next command

    def headers(self, since_date, folder=None, gm_raw=None):
        box = self._select(folder)
        ids = self._ids(box, since_date, gm_raw)
        return self._headers_for(box, ids)

    def _headers_for(self, box, ids):
        try:
            ids = [str(i) for i in ids if str(i).strip()]
            for m in box.fetch(uid_list=ids, headers_only=True, mark_seen=False, bulk=BATCH) if ids else ():
                yield {"uid": str(m.uid or ""),
                       "from": re.sub(r"\s+", " ", m.from_values.full if m.from_values else ""),
                       "subject": re.sub(r"\s+", " ", m.subject or ""),
                       "date": m.date_str or "",
                       "message_id": ((m.headers.get("message-id") or ("",))[0]).strip(),
                       # the thread (step M): a reply names the Message-IDs it answers, so it can be tied to a stored job mail
                       "in_reply_to": " ".join(m.headers.get("in-reply-to") or ()).strip(),
                       "references": " ".join(m.headers.get("references") or ()).strip()}
        except OSError:
            raise offline_error()
        except ImapToolsError:
            raise MailError("The mail server could not give those e-mails. Try again.", "Try again")
        except Exception as e:
            self._dropped(e)
            raise

    def fetch(self, uids):
        box = self._select(self._selected)          # UIDs belong to the folder headers() selected, never to the default one (S46 P1)
        try:
            uids = [str(u) for u in uids if str(u).strip()]
            for m in box.fetch(uid_list=uids, mark_seen=False, bulk=BATCH) if uids else ():
                yield m.obj.as_bytes()
        except OSError:
            raise offline_error()
        except ImapToolsError:
            raise MailError("The mail server could not give those e-mails. Try again.", "Try again")
        except Exception as e:
            self._dropped(e)
            raise
