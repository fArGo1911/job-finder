"""Per-task consent before CV wording may go to a cloud AI (D-10). Nothing here sends anything.

A person's yes is for ONE task and ONE use: grant(task) returns a one-time token that expires after ten minutes; the cloud path
calls check(task, token) and the token is used up. No yes, a wrong task, an old yes or a second use all answer False.
Setup never grants one and the config flag `ai.cloud_cv_consent` stays False (jf/setup_api.py)."""
import secrets
import threading
import time

TTL = 600
_LOCK = threading.Lock()
_GRANTS = {}                      # token -> (task, expires)


def grant(task, now=None):
    task = str(task or "").strip()
    if not task:
        raise ValueError("a consent is for a named task")
    tok = secrets.token_hex(16)
    with _LOCK:
        _GRANTS[tok] = (task, (now if now is not None else time.time()) + TTL)
    return tok


def check(task, token, now=None):
    """True once for a live token granted for exactly this task; the token is used up either way."""
    with _LOCK:
        hit = _GRANTS.pop(str(token or ""), None)
    if not hit:
        return False
    t, exp = hit
    return t == str(task or "") and (now if now is not None else time.time()) <= exp


def revoke_all():
    with _LOCK:
        _GRANTS.clear()
