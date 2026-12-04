"""One line in state/outbound_log.jsonl for a send that is not a cloud AI call (audit 11 M8): a search, a mail sign-in, a paid run, a key test.
The same file and the same fields as jf.ai.providers.log_send (what, to whom, how big, when), so the "what left this PC" list shows them together.
Never the text, never a key. Standard library only; a failed write is never raised (the send is not hidden by it, and it is not blocked by it)."""
import json
import time
from urllib.parse import urlparse

LOG_NAME = "outbound_log.jsonl"


def log_event(what, to="", kind="", ok=True, code=""):
    """what: a short plain phrase ('Search started', 'Mail sign-in (read-only)', 'Key test: Reed'); to: a host name or address, or plain words."""
    host = urlparse(to).hostname if "://" in str(to) else str(to)
    entry = {"when": time.strftime("%Y-%m-%d %H:%M:%S"), "what": str(what)[:80], "to": str(host or "")[:120], "provider": kind, "model": "",
             "chars": 0, "words": 0, "cv_text": False, "ok": bool(ok), "code": code}
    try:
        from jf.core import paths
        p = paths.P("state", LOG_NAME)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:                                  # noqa: BLE001  # deliberate: recording a send must never become a fault of its own
        pass
    return entry
