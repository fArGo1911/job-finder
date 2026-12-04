"""Outlook.com, Hotmail and Microsoft 365 mail through Microsoft Graph, delegated Mail.Read. Only HTTP GET is ever sent,
so nothing can be changed, moved, sent or deleted.

http is a callable http(method, url, data=None, headers=None) -> (status, bytes), the same shape as oauth_device.http."""
import json
from datetime import date, datetime
from urllib.parse import quote, urlparse

from .base import MailError, offline_error, MailProvider


def default_http(method, url, data=None, headers=None):
    """The real HTTP (requests): -> (status, bytes). A network failure is an OSError, which the provider turns into a plain message."""
    import requests
    r = requests.request(method, url, data=data, headers=headers, timeout=30)
    return r.status_code, r.content

ROOT = "https://graph.microsoft.com/v1.0"
SELECT = "id,from,subject,receivedDateTime,internetMessageId,webLink"
PAGE_LIMIT = 40        # at most 40 pages of 50: a safety stop, not a quota


def _iso(since):
    if isinstance(since, str):
        since = datetime.fromisoformat(since[:10])
    if isinstance(since, datetime):
        since = since.date()
    if not isinstance(since, date):
        raise ValueError("since_date must be a date")
    return f"{since.isoformat()}T00:00:00Z"


class GraphProvider(MailProvider):
    id = "microsoft"
    label = "Outlook / Microsoft 365"

    def __init__(self, client_id, token_getter, http=None):
        self.client_id = client_id
        self.token_getter = token_getter
        self.http = http or default_http
        self._links = {}

    def _get(self, url):
        token = self.token_getter()
        if not token:
            raise MailError("Job Finder is not signed in to Microsoft. Press Connect.", "Connect")
        try:
            status, body = self.http("GET", url, None, {"Authorization": "Bearer " + token, "Accept": "application/json"})
        except OSError:
            raise offline_error()
        if status in (401, 403):
            raise MailError("Microsoft refused the saved sign-in. Press Connect to sign in again.", "Connect")
        if status == 429 or status >= 500:
            raise MailError("Microsoft is busy. Try again in a minute.", "Try again")
        if status != 200:
            raise MailError("Microsoft could not read the mailbox. Press Try again.", "Try again")
        return body

    def test(self):
        try:
            self._get(f"{ROOT}/me/mailFolders/inbox/messages?$top=1&$select=id")
        except MailError as e:
            return False, [e.message]
        return True, ["Signed in to Microsoft. Job Finder can read your inbox and nothing else.",
                      "It only reads; it never sends, moves or deletes mail."]

    def headers(self, since_date, folder=None):
        # folder is accepted for the shared shape; Graph is read from the inbox
        url = (f"{ROOT}/me/mailFolders/inbox/messages?$select={SELECT}&$top=50&$orderby=receivedDateTime desc"
               f"&$filter=receivedDateTime ge {_iso(since_date)}")
        url = quote(url, safe=":/?=&$,")
        pages = 0
        while url and pages < PAGE_LIMIT:
            doc = self._json(url)
            for m in doc.get("value", []):
                ea = (m.get("from") or {}).get("emailAddress") or {}
                name, addr = ea.get("name") or "", ea.get("address") or ""
                mid = m.get("internetMessageId") or ""
                if mid and m.get("webLink"):
                    self._links[mid] = m["webLink"]
                yield {"uid": m.get("id", ""), "from": f"{name} <{addr}>" if name and addr else (addr or name),
                       "subject": m.get("subject") or "", "date": m.get("receivedDateTime") or "", "message_id": mid}
            url = doc.get("@odata.nextLink")
            if url and (urlparse(url).hostname != "graph.microsoft.com" or urlparse(url).scheme != "https"):
                raise MailError("Microsoft sent an unexpected address. Try again later.", "Try again")      # the token goes nowhere else
            pages += 1

    def _json(self, url):
        body = self._get(url)
        try:
            return json.loads(body.decode("utf-8", "replace") if isinstance(body, (bytes, bytearray)) else body)
        except ValueError:
            raise MailError("Microsoft sent something Job Finder could not read. Try again.", "Try again")

    def fetch(self, uids):
        for uid in uids:
            body = self._get(f"{ROOT}/me/messages/{quote(str(uid), safe='')}/$value")
            yield bytes(body) if not isinstance(body, str) else body.encode("utf-8")

    def open_url(self, message_id):
        return self._links.get(message_id, "")
