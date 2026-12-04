"""Mail providers: one read-only shape (base.MailProvider) for Gmail, other IMAP mailboxes and Microsoft Graph.

get_provider(cfg) reads config.json's  "mail": {"provider": "none|gmail|imap|microsoft|eml", "username", "host", "port",
"folder", "client_id"}. 'none' (or no section and no old mailbox) means mail tracking is off and NOTHING is connected to.
The older  linkedin.mailbox  section is understood in memory; no file is rewritten."""
from .base import MailError, MailProvider, MissingPart

def missing_part(err):
    """A mail reader that needs a Python part that is not installed (R45-6): MissingPart, so the mail card says so in plain words and the rest of the setup keeps working."""
    return MissingPart(getattr(err, "name", None) or "imap_tools")


LEGACY_SECRET = "JobFinder Gmail"          # the name jf.profile.vault has always used
SECRET_NAMES = {"gmail": LEGACY_SECRET, "imap": "JobFinder Mail"}      # Microsoft keeps no secret of its own: msal-extensions holds the token


def legacy_to_mail(cfg):
    """The old linkedin.mailbox section as a 'mail' section, or None if it is off or incomplete. Writes nothing."""
    mb = ((cfg or {}).get("linkedin") or {}).get("mailbox") or {}
    if not (mb.get("enabled") and mb.get("username")):
        return None
    host = str(mb.get("host") or "imap.gmail.com")
    gmail = "gmail" in host.lower() or "googlemail" in host.lower()
    return {"provider": "gmail" if gmail else "imap", "username": mb["username"], "host": host,
            "port": mb.get("port", 993), "folder": mb.get("folder") or "INBOX",
            "secret_name": LEGACY_SECRET}


def mail_settings(cfg):
    """The effective 'mail' section: the new one if present (even 'none'), else the mapped old one, else None."""
    cfg = cfg or {}
    if isinstance(cfg.get("mail"), dict) and cfg["mail"].get("provider"):
        return cfg["mail"]
    return legacy_to_mail(cfg)


def get_provider(cfg, vault=None, http=None, imap_factory=None, ms_app=None):
    """-> a MailProvider, or None when mail is off. vault: anything with load(name) (default: jf.profile.secrets_store over Credential Manager)."""
    m = mail_settings(cfg)
    kind = str((m or {}).get("provider") or "none").lower()
    if kind == "none":
        return None
    if vault is None:
        from . import secrets_default
        vault = secrets_default()
    name = m.get("secret_name") or SECRET_NAMES.get(kind, "JobFinder Mail")
    # an app password typed into config.json is NOT read (R-04): the key lives in Windows Credential Manager (Settings > Connections)
    factory = {"imap_factory": imap_factory} if imap_factory else {}
    if kind == "eml":
        from .eml import EmlFolderProvider
        return EmlFolderProvider(m.get("folder", ""))
    if kind == "gmail":
        try:
            from .gmail import GmailProvider
        except ImportError as e:
            raise missing_part(e) from None
        return GmailProvider(m.get("username", ""), lambda: vault.load(name), m.get("folder") or "INBOX",
                             host=m.get("host") or "imap.gmail.com", port=m.get("port") or 993, **factory)
    if kind == "imap":
        try:
            from . import imap as _imap
        except ImportError as e:
            raise missing_part(e) from None
        preset = _imap.PRESETS.get(str(m.get("preset") or "").lower(), {})
        host = m.get("host") or preset.get("host")
        if not host:
            raise MailError("No mail server is set. Choose a provider or type the server name.", "Choose a provider")
        return _imap.ImapProvider(host, m.get("port") or preset.get("port") or 993, m.get("username", ""),
                                  lambda: vault.load(name), m.get("folder") or "INBOX",
                                  short_username=bool(preset.get("short_username")), **factory)
    if kind == "microsoft":
        from . import oauth_device
        from .graph import GraphProvider
        client_id = m.get("client_id", "")
        if not oauth_device.validate_client_id(client_id):
            raise MailError("The Application (client) ID is missing or wrong. Copy it again from Microsoft.", "Check the app id")
        cache = {}

        def token():                          # msal refreshes silently from its encrypted cache; nothing is kept in a file or the vault
            if "t" not in cache:
                cache["t"] = oauth_device.access_token(client_id, ms_app)
            return cache["t"]
        return GraphProvider(client_id, token, http)
    raise MailError(f"Mail provider '{kind}' is not known. Choose another or skip mail.", "Skip mail")


def secrets_default():
    """The default secret reader: jf.profile.secrets_store (long secrets in several parts, short ones as before)."""
    from jf.profile import secrets_store

    class _Reader:
        @staticmethod
        def load(name):
            return secrets_store.load(name)
    return _Reader
