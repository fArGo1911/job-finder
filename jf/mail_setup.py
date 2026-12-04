"""Connect Gmail: one-time step that lets Job Finder read your LinkedIn alert emails. On the dashboard this is
Settings > 5. Connections (jf/web/server.py connect_gmail); `job_finder.py --connect-gmail` is the same step in a
command window.

It asks for a Gmail APP PASSWORD (16 letters, made at https://myaccount.google.com/apppasswords - not your
normal Google password), tries it against Gmail at once, and only if it works stores it in Windows
Credential Manager. Nothing is written to config.json and nothing is shown on screen."""
import re

from jf import linkedin
from jf.profile import vault
from jf.core import paths
from .core import load_json, short_err


def test_key(key, cfg=None):
    """Try an app password against Gmail (read-only). Returns (ok, lines to show). Used by this command-line step and
    by Settings > Connections on the dashboard; the key itself is never part of the lines."""
    cfg = cfg if cfg is not None else load_json(paths.P("config.json"), {})
    mb = cfg.get("linkedin", {}).get("mailbox", {})
    try:
        jobs, n = linkedin.from_mailbox(dict(mb, app_password=key), cfg.get("linkedin", {}).get("max_alert_age_days", 45))
    except Exception as e:
        refused = "imaplib" in type(e).__module__
        said = str(e).replace(key, "...") if key else str(e)   # scrub BEFORE cutting, so no part of the key is left
        why = f"{type(e).__name__}: {said[:120]}" if key and key in str(e) else short_err(e)
        lines = ["Gmail refused the sign-in." if refused else f"It did not work: {why}"]
        if refused:
            lines += ["  - Is it an APP password (16 letters), not your normal Google password?",
                      "  - App passwords need 2-Step Verification switched on in your Google account.",
                      f"  - Server said: {said[:160]}"]
        return False, [x.replace(key, "...") if key else x for x in lines]
    return True, [f"It works: {n} alert emails found, {len(jobs)} job entries read."] + [
        f"    {v['title'][:50]} | {v['employer'][:30]} | {v['location'][:28]}" for v in jobs[:5]]


def run(ask=input, secret=input, out=print):   # plain visible input: hidden input does not accept Ctrl+V on Windows
    cfg = load_json(paths.P("config.json"), {})
    mb = cfg.get("linkedin", {}).get("mailbox", {})
    out("Connect Job Finder to your LinkedIn alert emails")
    out("================================================")
    out(f"  Account : {mb.get('username') or '(not set in config.json)'}")
    out(f"  Reads   : emails from {mb.get('sender', 'jobalerts-noreply@linkedin.com')} under the label "
        f"'{mb.get('folder')}', last {mb.get('days_back', 14)} days")
    out("  Access  : read-only. Nothing is marked read, moved or deleted.")
    out("")
    if not vault.available():
        out("This step needs Windows.")
        return 1
    if not mb.get("username"):
        out("Add your Gmail address to config.json (linkedin > mailbox > username) first.")
        return 1
    if vault.load():
        choice = ask("A key is already stored. [T]est it, [R]eplace it, [D]elete it, or Enter to leave: ").strip().lower()
        if choice.startswith("d"):
            out("Deleted. Job Finder will no longer read your mailbox." if vault.delete() else "Could not delete it.")
            return 0
        if not choice:
            return 0
        key = vault.load() if choice.startswith("t") else ""
    else:
        key = ""
    if not key:
        out("Paste the 16-letter Gmail app password (Ctrl+V or right-click) and press Enter.")
        out("It looks like: abcd efgh ijkl mnop. Your normal Google password or a passkey will not work.")
        key = re.sub(r"\s+", "", secret("App password: "))
        if not key:
            out("Nothing entered - nothing changed.")
            return 0
        if len(key) != 16 or not key.isalpha():
            out(f"That has {len(key)} characters; an app password is 16 letters. Trying it anyway ...")
    out("Testing against Gmail ...")
    ok, lines = test_key(key, cfg)
    for line in lines:
        out(line)
    if not ok:
        out("Nothing was stored.")
        return 1
    if vault.save(key, mb["username"]):
        out("")
        out("Stored in Windows Credential Manager as 'JobFinder Gmail'. Job Finder reads your alerts on every search")
        out("from now on. To stop it: run this again and choose Delete, or remove the app password at Google.")
        return 0
    out("The key works but Windows could not store it. Nothing was saved.")
    return 1
