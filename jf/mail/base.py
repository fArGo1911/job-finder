"""The shape every mail provider has. Job Finder only ever READS mail: a provider has no way to send, move, label or delete.

A provider is used in two steps: headers() lists the e-mails since a date (sender, subject, date, message id only), the
caller keeps the ones that look like job e-mails, then fetch() returns the raw text of just those."""
from jf import i18n


class MailError(Exception):
    """A failure in plain words: 'message' says what went wrong, 'button' is the label of the button that fixes it."""

    def __init__(self, message, button="Try again"):
        super().__init__(message)
        self.message = message
        self.button = button

    def __str__(self):
        return self.message


def offline_error():
    """No internet: the catalogue's own words (shared.error.offline) and its one recovery button."""
    e = i18n.t("shared.error.offline")
    return MailError(e["what"], e["action_label"])


class MissingPart(MailError):
    """A Python part the mail readers need is not installed (R45-6): the plain sentence, never a traceback; every caller that handles MailError shows it."""

    def __init__(self, part=""):
        super().__init__("Mail needs a part that is not installed: run Install.bat again.", "Run Install.bat")
        self.part = part


class MailProvider:
    id = ""
    label = ""

    def test(self):
        """-> (ok, lines). Plain sentences for the screen; the secret is never in them."""
        raise NotImplementedError

    def headers(self, since_date, folder=None):
        """Iterate dicts {uid, from, subject, date, message_id} for e-mails since the date (a date, datetime or 'YYYY-MM-DD'); IMAP and .eml
        folders add in_reply_to and references (the thread, step M fetch by thread)."""
        raise NotImplementedError

    def fetch(self, uids):
        """Iterate the raw RFC822 bytes of the given uids. Reading does not mark anything as read."""
        raise NotImplementedError

    def open_url(self, message_id):
        """A web address that opens this e-mail in the mailbox's own web page, or '' if there is none."""
        return ""

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False
