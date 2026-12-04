"""Microsoft sign-in by device code (personal and work accounts), for reading mail through Microsoft Graph.

BORROWED from msal (https://github.com/AzureAD/microsoft-authentication-library-for-python, MIT) and msal-extensions
(https://github.com/AzureAD/microsoft-authentication-extensions-for-python, MIT), both pinned in requirements.txt, 18 Nov 2026
(D-31): the device-code protocol, token refresh and the encrypted token cache (Windows DPAPI: readable only by your Windows
account). No token is ever written to config.json or Credential Manager by Job Finder. What is ours: the plain-English errors,
the registration steps, and running msal's blocking wait in a background thread so the page can ask 'done yet?'.

You register your OWN small Microsoft app once (REGISTRATION_STEPS); Job Finder then shows a short code, you type it on
Microsoft's own page, and Microsoft hands Job Finder a token that can only read mail (Mail.Read).

`app` arguments are an msal.PublicClientApplication (tests pass a fake with the same methods)."""
import re
import threading

from .base import MailError, offline_error
from jf.core import errlog

SCOPES = ["Mail.Read"]                   # offline_access (the refresh token) is added by msal itself
CACHE_FILE = "microsoft_token_cache.bin"

_GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

REGISTRATION_WARNING = ("This needs a free Microsoft Azure account and takes about 10 minutes. Microsoft app passwords do not "
                        "work for IMAP on Microsoft 365, so this is the only way to read Outlook or Microsoft 365 mail. "
                        "If you would rather not, use an app password with Gmail, iCloud, Yahoo or Fastmail, or skip mail.")

REGISTRATION_STEPS = [
    "Open Microsoft's app page: go to entra.microsoft.com, then Entra ID, then App registrations.",
    "Press “New registration”. Name it Job Finder. For the account type choose “Any Entra ID Tenant + Personal Microsoft accounts”. Press “Register”.",
    "Open Authentication and turn on 'Allow public client flows'. Press Save.",
    "Open API permissions, then Add a permission, then Microsoft Graph, then Delegated permissions, and tick Mail.Read. Press “Add permissions”.",
    "Open Overview and copy the Application (client) ID. It is a code like 11111111-2222-3333-4444-555555555555. Paste it into Job Finder.",
    "Press Connect. Job Finder shows a short code and opens the Microsoft sign-in page. Type the code there and press Yes.",
]


def validate_client_id(text):
    """True if the text is an Application (client) ID: a GUID. It is not a secret."""
    return bool(_GUID.fullmatch((text or "").strip()))


def _failure(doc):
    """The plain MailError for a Microsoft error document (msal returns the same error / error_description fields)."""
    code = str((doc or {}).get("error") or "")
    text = str((doc or {}).get("error_description") or "")
    both = code + " " + text
    if "AADSTS700016" in both:
        return MailError("Microsoft does not know this app id. Copy the Application (client) ID again.", "Check the app id")
    if "AADSTS7000218" in both:
        return MailError("In your app's Authentication page, turn on 'Allow public client flows', Save, then press Connect again.",
                         "Connect again")
    if any(c in both for c in ("AADSTS65001", "AADSTS90094", "AADSTS165000")):
        return MailError("Your organisation does not allow this app. Use a personal mailbox, or skip mail.", "Skip mail")
    if code == "expired_token" or "AADSTS70019" in both or "expired" in both.lower():
        return MailError("The code ran out after 15 minutes. Press Connect for a new one.", "Connect")
    if code == "authorization_declined":
        return MailError("You pressed No at Microsoft. Press Connect to try again.", "Connect")
    return MailError("Microsoft did not accept the sign-in. Press Connect to try again.", "Connect")


def cache_path():
    from jf.core import paths
    return paths.P("state", CACHE_FILE)


def make_app(client_id, path=None):
    """The real msal app: public client, tenant 'common' (msal's default authority), DPAPI-encrypted token cache on disk."""
    import msal
    from msal_extensions import PersistedTokenCache, build_encrypted_persistence
    path = path or cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    cache = PersistedTokenCache(build_encrypted_persistence(str(path)))
    return msal.PublicClientApplication(client_id.strip(), token_cache=cache)


class DeviceSignIn:
    """One sign-in: start() shows the code, the wait runs in a thread, poll() answers 'still waiting' (None), the result, or raises."""

    def __init__(self, app):
        self.app = app
        self.flow = None
        self.result = None
        self._thread = None

    def start(self):
        try:
            flow = self.app.initiate_device_flow(scopes=SCOPES)
        except OSError:
            raise offline_error()
        except Exception as e:                                  # noqa: BLE001  (msal raises ValueError for a bad authority/app)
            raise MailError("Microsoft did not give a code. Press Connect to try again.", "Connect") from e
        if "user_code" not in flow:
            raise _failure(flow)
        self.flow = flow

        def wait():
            try:
                self.result = self.app.acquire_token_by_device_flow(flow)
            except OSError:
                self.result = {"error": "network"}
            except Exception as e:                              # noqa: BLE001
                self.result = {"error": "failed", "error_description": type(e).__name__}
        self._thread = threading.Thread(target=wait, daemon=True)
        self._thread.start()
        return {"user_code": flow.get("user_code", ""),
                "verification_uri": flow.get("verification_uri") or "https://microsoft.com/devicelogin",
                "interval": int(flow.get("interval") or 5), "expires_in": int(flow.get("expires_in") or 900)}

    def poll(self):
        """None while Microsoft waits for you; True once signed in (the token is in the encrypted cache); else MailError."""
        if self._thread is not None and self._thread.is_alive():
            return None
        res = self.result
        if res is None:
            raise MailError("Microsoft did not give a result. Press Connect to try again.", "Connect")
        if res.get("access_token"):
            return True
        if res.get("error") == "network":
            raise offline_error()
        raise _failure(res)

    def cancel(self):
        if self.flow:
            self.flow["expires_at"] = 0                         # msal's documented way to stop the wait


_ACTIVE = {}                                                     # client id -> the sign-in being waited for
_LOCK = threading.Lock()                                         # handler threads may press Connect twice at once


def begin(client_id, app=None):
    """Start (or restart) the sign-in for this app id. -> {user_code, verification_uri, interval, expires_in}"""
    cid = client_id.strip()
    try:
        new = DeviceSignIn(app or make_app(cid))        # msal asks Microsoft for the tenant settings here: offline raises OSError
    except OSError:
        raise offline_error()
    out = new.start()
    with _LOCK:
        old = _ACTIVE.get(cid)                          # swap in the new one and cancel what it replaced in one step
        _ACTIVE[cid] = new
    if old:
        old.cancel()
    return out


def check(client_id):
    """-> None (keep waiting) or True (signed in); raises MailError. No sign-in under way is the 'press Connect' error."""
    cid = client_id.strip()
    with _LOCK:
        s = _ACTIVE.get(cid)
    if s is None:
        raise MailError("There is no sign-in under way. Press Connect.", "Connect")
    try:
        r = s.poll()
    except MailError:
        with _LOCK:
            _ACTIVE.pop(cid, None)                           # a failed sign-in is forgotten, not kept forever
        raise
    if r is not None:
        with _LOCK:
            _ACTIVE.pop(cid, None)
    return r


def access_token(client_id, app=None):
    """A current access token from the encrypted cache (msal refreshes it silently), or '' if nobody is signed in."""
    try:
        app = app or make_app(client_id)
        accounts = app.get_accounts()
        if not accounts:
            return ""
        res = app.acquire_token_silent(SCOPES, account=accounts[0])
        return (res or {}).get("access_token", "") or ""
    except OSError:
        raise offline_error()
    except MailError:
        raise
    except Exception as e:                                            # noqa: BLE001  (a cache that cannot be read: sign in again)
        errlog.warn("oauth_device.access_token", e, "The program carried on with a default.")
        return ""


def signed_in(client_id, app=None):
    try:
        return bool((app or make_app(client_id)).get_accounts())
    except Exception as e:                                            # noqa: BLE001
        errlog.warn("oauth_device.signed_in", e, "The program carried on with a default.")
        return False


def sign_out(client_id, app=None):
    """Forget the account and delete the cache file. True if an account was removed."""
    removed = False
    try:
        app = app or make_app(client_id)
        for a in app.get_accounts():
            app.remove_account(a)
            removed = True
    except Exception as e:                                            # noqa: BLE001
        errlog.warn("oauth_device.sign_out", e, "The program carried on with a default.")
        pass
    try:
        cache_path().unlink()
    except OSError:
        pass
    return removed
