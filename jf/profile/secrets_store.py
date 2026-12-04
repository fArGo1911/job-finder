"""Secrets (API keys, app passwords) in Windows Credential Manager, through keyring.

BORROWED from keyring (https://github.com/jaraco/keyring, MIT, pinned in requirements.txt, 18 Nov 2026, D-31): the Credential
Manager access (its Windows backend). The old hand-written ctypes code is gone. keyring keeps a secret as UTF-16 under the
target name, exactly what Job Finder's own earlier code wrote, so every entry made before ('JobFinder Gmail' ...) is still read.

What is ours: one save() that replaces rather than piles up, a READ-BACK check after every save (True only if the value
comes back identical), 'local machine' persistence, and plain answers instead of exceptions.
Microsoft sign-in tokens are NOT kept here: msal-extensions keeps them in its own encrypted cache (jf/mail/microsoft.py).

The backend is anything with save(secret, user, name), load(name) and delete(name); tests pass an in-memory one so the real
Credential Manager is never touched."""
import hashlib
import json
from pathlib import Path
import sys
from jf.core import errlog

SERVICE_USER = "Job Finder"           # the account label of an entry that has no e-mail address of its own
MAX_CHARS = 1200                      # Windows holds 2,560 bytes (1,280 UTF-16 characters) per credential; keys are far shorter


def available():
    return sys.platform == "win32"


def _write_lock():
    """Serialize automatic import with explicit saves against the same profile vault."""
    from jf.core import paths, safefile
    return safefile.locked(paths.P("config.json"))


class KeyringBackend:
    """save/load/delete over keyring. Anything that goes wrong is an empty or False answer, never an exception."""

    def _kr(self):
        import keyring
        if available():
            try:                                   # stay on this PC: not roamed to other machines of a Windows domain
                keyring.get_keyring().persist = "local machine"
            except Exception as e:                      # noqa: BLE001  (a backend without 'persist')
                errlog.warn("secrets_store._kr", e, "The program carried on with a default.")
                pass
        return keyring

    def load(self, name):
        try:
            cred = self._kr().get_credential(name, None)      # None = whoever stored it (older entries carry an e-mail address)
            return (cred.password if cred else "") or ""
        except Exception as e:                          # noqa: BLE001  (no backend, locked store ...)
            errlog.warn("secrets_store.load", e, "The program carried on with a default.")
            return ""

    def save(self, secret, user, name):
        with _write_lock():
            try:
                kr = self._kr()
                old = kr.get_credential(name, None)
            except Exception as e:                          # noqa: BLE001
                errlog.warn("secrets_store.save", e, "The program carried on with a default.")
                return False
            try:
                if old is not None:                    # replace, never leave a second copy under a compound name
                    kr.delete_password(name, old.username)
                kr.set_password(name, user or SERVICE_USER, secret)
                back = kr.get_credential(name, None)   # read back here, so a wrong answer can still restore the old secret
                if back is None or back.password != secret:
                    raise RuntimeError("read-back differs")
                return True
            except Exception as e:                          # noqa: BLE001  (locked store, failed delete, bad read-back): put the working secret back
                errlog.warn("secrets_store.save", e, "The program carried on with a default.")
                if old is not None:
                    try:
                        kr.set_password(name, old.username, old.password)
                    except Exception as e:                  # noqa: BLE001
                        errlog.warn("secrets_store.save", e, "The program carried on with a default.")
                        pass
                return False

    def save_if_empty(self, secret, user, name):
        """Keep an existing credential, or create one after confirming the target is empty."""
        with _write_lock():
            try:
                kr = self._kr()
                old = kr.get_credential(name, None)
                if old is not None:
                    return "kept" if old.password else "failed"
                kr.set_password(name, user or SERVICE_USER, secret)
                back = kr.get_credential(name, None)
                return "moved" if back is not None and back.password == secret else "failed"
            except Exception:                  # a locked or unreadable vault is not empty
                return "failed"

    def delete(self, name):
        try:
            kr = self._kr()
            old = kr.get_credential(name, None)
            if old is None:
                return False
            kr.delete_password(name, old.username)
            return True
        except Exception as e:                          # noqa: BLE001
            errlog.warn("secrets_store.delete", e, "The program carried on with a default.")
            return False


_DEFAULT = KeyringBackend()


def _backend(backend):
    if backend is not None:
        return backend
    from jf import test_seam            # off unless the process environment asks (see jf/test_seam.py): then a profile file, never the Credential Manager
    return test_seam.backend() or _DEFAULT


def scope(name, profile=None):
    """The name a secret is kept under in the real Credential Manager. Walk W59: the store is per Windows user, so a second profile on the
    same PC (a scratch profile, another person's folder) saw the owner's Gmail, Apify and Claude keys as 'Connected'. Now every profile keeps
    its own entries: 'JobFinder Gmail [3fa9c1d2]', the suffix being made from the profile folder. The owner's own folder (the program folder,
    which holds his config.json: paths.profile_dir() is paths.program_dir()) keeps the plain names exactly as they were stored, so nothing
    is moved or re-read and his keys keep working; no other profile can see them."""
    from jf.core import paths
    try:
        here, owner = Path(profile if profile is not None else paths.profile_dir()).resolve(), paths.program_dir().resolve()
    except OSError:
        return name
    if not name or here == owner:
        return name
    return f"{name} [{hashlib.sha1(str(here).lower().encode('utf-8')).hexdigest()[:8]}]"


def _scoped(name, backend, profile=None):
    """Only the real store is scoped: a backend a test passes in is used with the plain names it was given."""
    return scope(name, profile) if backend is None else name


def save(secret, user="", name="", backend=None):
    """Store the secret, replacing what was there, then READ IT BACK. True only if the same text comes back."""
    return _save(secret, user, _scoped(name, backend), backend)


def _save(secret, user, name, backend):
    secret = secret or ""
    if not secret or len(secret) > MAX_CHARS:
        return False
    be = _backend(backend)
    if not be.save(secret, user, name):
        return False
    return be.load(name) == secret


def save_if_empty(secret, user, name, *, backend=None, profile=None):
    """Import a legacy credential without using the operation that replaces an existing one."""
    if not secret or len(secret) > MAX_CHARS:
        return "failed"
    be = _backend(backend)
    target = _scoped(name, backend, profile)
    insert = getattr(be, "save_if_empty", None)
    if insert is not None:
        return insert(secret, user, target)
    if be.load(target):
        return "kept"
    return "moved" if be.save(secret, user, target) and be.load(target) == secret else "failed"


def save_outcome(secret, user="", name="", backend=None):
    """save(), but says what happened to the key that was there: 'saved' (nothing was there before), 'replaced' (the new one
    is stored and read back), 'kept' (the new one was not stored, the old one is still there and unchanged), 'lost' (the new
    one was not stored and the old one is gone) or 'failed' (nothing was there and nothing was stored). The state is read
    from the store afterwards, not assumed."""
    name = _scoped(name, backend)
    be = _backend(backend)
    before = be.load(name) or ""
    if _save(secret, user, name, backend):
        return "replaced" if before else "saved"
    after = be.load(name) or ""
    if not before:
        return "failed"
    return "kept" if after == before else "lost"


def load(name="", backend=None):
    """The secret, or '' if there is none."""
    return _backend(backend).load(_scoped(name, backend)) or ""


def delete(name="", backend=None, profile=None):
    """Remove it. True if something was removed."""
    return bool(_backend(backend).delete(_scoped(name, backend, profile)))


KNOWN_KEY_NAMES = ("JobFinder Gmail", "JobFinder Mail", "JobFinder Apify", "JobFinder Anthropic", "JobFinder OpenAI")


def key_names(profile):
    """Every key name this profile could hold: the known ones plus any named in its config.json."""
    names = list(KNOWN_KEY_NAMES)
    try:
        cfg = json.loads((Path(profile) / "config.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        cfg = {}
    if isinstance(cfg, dict):
        mail = cfg.get("mail")
        if isinstance(mail, dict) and isinstance(mail.get("secret_name"), str):
            names.append(mail["secret_name"])
        for src in (cfg.get("sources") or {}).values() if isinstance(cfg.get("sources"), dict) else ():
            if isinstance(src, dict) and isinstance(src.get("secret"), str):
                names.append(src["secret"])
    return list(dict.fromkeys(n for n in names if n.strip()))


def _stored_values(profile):
    """The text of every key this profile has stored (for hiding it in a log; audit 11 H3). Never raises."""
    out = []
    for name in key_names(profile):
        try:
            v = load(name)
        except Exception as e:                                   # noqa: BLE001 - an unreadable entry hides nothing
            errlog.warn("secrets_store._stored_values", e, "The program carried on with a default.")
            continue
        if isinstance(v, str) and v:
            out.append(v)
    return out


from jf.core import known_secrets as _known   # noqa: E402  (the logs ask for the values through this; core cannot import upward)
_known.set_provider(_stored_values)
