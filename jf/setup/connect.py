"""Settings > 5. Connections: test, store and remove the Gmail app password and the Apify token (R.2 M3: moved from jf/web/server.py so
that jf/checkup.py and the dashboard share one copy without the setup layer importing the server). A key is never returned,
logged or written to a file. jf/web/server.py wraps these two and also forgets its cached connection status."""
import json
import re

from jf.core import paths


def _scrub(text, secret):
    """Never send a key back to the page, even inside an error message."""
    return text.replace(secret, "...") if secret else text


NO_ADDRESS = "Type your Gmail address in Settings > Connections first, then press Test again."


def connect_gmail(action, key="", address="", remember_address=None, hold=None):
    """Settings > 5. Connections, Gmail (was tools\\Connect Gmail.bat): 'save' tests a new app password and stores it
    only if Gmail accepts it; 'test' tries the stored one; 'remove' deletes it. The same test and the same Windows
    Credential Manager entry as `job_finder.py --connect-gmail`. The key is never returned, logged or written to a file."""
    from jf import mail_setup
    from jf.profile import vault
    from jf.core import load_json
    key = re.sub(r"\s+", "", str(key or ""))
    cfg = load_json(paths.P("config.json"), {})
    user = (cfg.get("linkedin", {}).get("mailbox") or {}).get("username")
    # R40-1: `address` is the Gmail address typed on the card when none is kept in config.json yet; it is tested with the key and handed to
    # remember_address(address) only when Gmail accepts the pair
    address = str(address or "").strip()
    if action == "save" and address and address != user:
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", address):
            return {"ok": False, "text": "That does not look like an e-mail address (for example a name, then @gmail.com). Nothing was stored."}
        user = address
        cfg = json.loads(json.dumps(cfg))
        cfg.setdefault("linkedin", {}).setdefault("mailbox", {})["username"] = address
    if not vault.available():
        return {"ok": False, "text": "This step needs Windows."}
    if action == "remove":
        held = vault.load()                                                   # kept in memory for the Undo window only, never sent to the page
        if not vault.delete():
            return {"ok": False, "text": "There was no stored key to remove."}
        out = {"ok": True, "text": "Removed. Job Finder no longer reads your mailbox."}
        if held and hold:                                                     # `hold` is given by the web layer (it keeps the Undo window): setup never imports it
            out["undo"] = hold(held, user or "")
        return out
    if not user:
        return {"ok": False, "text": NO_ADDRESS}
    if action == "test":
        key = vault.load()
        if not key:
            return {"ok": False, "text": "No key is stored yet. Paste an app password below."}
    elif action != "save":
        return {"ok": False, "text": "unknown action"}
    elif not key:
        return {"ok": False, "text": "Paste the 16-letter app password first."}
    ok, lines = mail_setup.test_key(key, cfg)
    text = "\n".join(lines)
    if action == "save" and (len(key) != 16 or not key.isalpha()):
        text = f"That has {len(key)} characters; an app password is 16 letters.\n" + text
    if not ok:
        return {"ok": False, "text": _scrub(text + ("\nNothing was stored." if action == "save" else ""), key)}
    if action == "save":
        got = vault.save_outcome(key, user)
        if got not in ("saved", "replaced"):
            return {"ok": False, "text": vault.not_stored_text(got)}
        if remember_address and address and (cfg.get("linkedin", {}).get("mailbox") or {}).get("username") == address:
            remember_address(address)
        text += "\nStored in Windows Credential Manager as 'JobFinder Gmail'. Job Finder reads your alerts at every search from now on."
    else:
        text += "\nThe stored key still works."
    return {"ok": True, "text": _scrub(text, key)}


def _seam_client_factory():
    """R54-3: when the test seam is on (a walk or a test, never the page), the Apify card asks the local stub, the same as the Claude card; else None (the real host)."""
    from jf import apify
    return apify.stub_client_factory()


def connect_apify(action, token=""):
    """Settings > 5. Connections, Apify (was tools\\Connect Apify.bat): 'save' asks Apify who a new token belongs to
    (free; nothing is started or spent) and stores it only if Apify accepts it; 'test' does the same with the stored
    token. Same Windows Credential Manager entry as `job_finder.py --connect-apify`. Never returned or logged."""
    from jf import apify, linkedin_search as ls, paid_service
    from jf.profile import vault
    token = re.sub(r"\s+", "", str(token or ""))
    if not vault.available():
        return {"ok": False, "text": "This step needs Windows."}
    if action == "test":
        token = vault.load(ls.VAULT_NAME)
        if not token:
            from jf import i18n
            from jf.core import load_json, paths
            return {"ok": False, "text": i18n.t("chk.no_token", i18n.language(load_json(paths.P("config.json"), {})))}
    elif action != "save":
        return {"ok": False, "text": "unknown action"}
    elif not token:
        return {"ok": False, "text": "Paste the Apify API token first."}
    ok, line, user = apify.test_token(token, _seam_client_factory())
    if not ok:
        return {"ok": False, "text": _scrub(line + ("\nNothing was stored." if action == "save" else ""), token)}
    if action == "save":
        try:
            paid_service.invalidate_saved_access()
        except (OSError, ValueError):
            return {"ok": False, "text": "Could not reset the previous Apify access check. The new key was not saved."}
        got = vault.save_outcome(token, user, ls.VAULT_NAME)
        if got not in ("saved", "replaced"):
            return {"ok": False, "text": vault.not_stored_text(got).replace("The key", "The token").replace("key", "token")}
        line += "\nStored in Windows Credential Manager as 'JobFinder Apify'. Nothing is spent until you confirm a cost."
    else:
        line += "\nThe stored token still works."
    return {"ok": True, "text": _scrub(line, token)}
