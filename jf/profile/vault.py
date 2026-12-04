"""Keeps keys and app passwords in Windows Credential Manager instead of a text file (Start > 'Credential Manager' >
Windows Credentials > 'JobFinder ...').

BORROWED from keyring (MIT) through jf.profile.secrets_store; this module is only the short, older way in that the rest of the program
still calls: save(secret, user, name), load(name), delete(name), available(). Every save is read back."""
from jf.profile import secrets_store

NAME = "JobFinder Gmail"


def available():
    return secrets_store.available()


def save(secret, user="", name=NAME):
    """Store the secret. True only if it was stored and read back identical."""
    return secrets_store.save(secret, user, name)


def save_outcome(secret, user="", name=NAME):
    """'saved', 'replaced', 'kept', 'lost' or 'failed' (see secrets_store.save_outcome)."""
    before = load(name)
    if save(secret, user, name):
        return "replaced" if before else "saved"
    if not before:
        return "failed"
    return "kept" if load(name) == before else "lost"


NOT_STORED = {
    "kept": "The key works but Windows could not store it. Your earlier key is still stored and unchanged.",
    "lost": "The key works but Windows could not store it, and the earlier key is no longer stored. Enter a key again.",
    "failed": "The key works but Windows could not store it. Nothing was saved.",
}


def not_stored_text(outcome):
    return NOT_STORED.get(outcome, NOT_STORED["failed"])


def load(name=NAME):
    """The stored secret, or '' if there is none."""
    return secrets_store.load(name)


def delete(name=NAME):
    return secrets_store.delete(name)
