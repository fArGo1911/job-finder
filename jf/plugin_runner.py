"""The child side of a plugin run (SOURCE-PLUGINS-01 part 2, PLUGIN-SAFETY-01). jf/plugins.py starts this file as its own process:

    python -I -B -X utf8 plugin_runner.py <plugin file> <item limit> <byte limit>

with the search on standard input as JSON ({query, location, country, posted_within_days, max_items}) and nothing else. It imports nothing
from Job Finder, so the plugin's process holds no profile, settings, CV, marks or keys.

What it does, in order: keeps the real standard output for its own lines and points file 1 at standard error (so a plugin's own print cannot
spoil the answer); wraps socket.getaddrinfo, socket.socket.connect and connect_ex so each host the plugin reaches is written down at once
(BORROWED: the same three wraps as the suite's socket guard, tests/test_aaa_isolation.py); loads the plugin from its file; calls
search(query, location, country, posted_within_days, max_items); cuts a list over the limits.

Its standard output is JSON lines: {"host": "..."} the moment a new host is reached (so the parent has them even when the plugin then hangs
or crashes), then one last line, {"items": [...], "cut": ...} or {"failed": true}.

The host list is a LOG, not a block: the plugin is ordinary Python with the person's rights and could reach the network another way (for
example through the low-level _socket module or another program). That is why a plugin is off until the person switches it on.
A plugin that raises or exits: the error is printed to standard error and the process exits non-zero. One that hangs is stopped by the parent."""
import importlib.util
import json
import os
import socket
import sys
import threading
import traceback

HOSTS_KEPT = 100
HOST_CHARS = 255
ROOM = 64 * 1024                      # bytes kept free under the limit for the host lines and the cut note


class Lines:
    """The parent's channel: one JSON object per line, written whole (a plugin's threads may look up hosts at the same time)."""

    def __init__(self, fd):
        self.out, self.lock = os.fdopen(fd, "wb"), threading.Lock()

    def send(self, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8") + b"\n"
        with self.lock:
            self.out.write(data)
            self.out.flush()


def watch(lines):
    """Write down each host the plugin looks up or connects to. A record, never a refusal."""
    real_lookup, real_connect, real_connect_ex = socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex
    seen = set()

    def note(host):
        if isinstance(host, bytes):
            host = host.decode("ascii", "replace")
        if isinstance(host, str) and host and host[:HOST_CHARS] not in seen and len(seen) < HOSTS_KEPT:
            seen.add(host[:HOST_CHARS])
            try:
                lines.send({"host": host[:HOST_CHARS]})
            except (OSError, ValueError):
                pass                 # the parent has gone: nothing is left to tell

    def lookup(host, *args, **kwargs):
        note(host)
        return real_lookup(host, *args, **kwargs)

    def connect(self, address):
        if isinstance(address, (tuple, list)) and address:
            note(address[0])
        return real_connect(self, address)

    def connect_ex(self, address):
        if isinstance(address, (tuple, list)) and address:
            note(address[0])
        return real_connect_ex(self, address)

    socket.getaddrinfo = lookup
    socket.socket.connect = connect
    socket.socket.connect_ex = connect_ex


def cut(items, max_items, max_bytes):
    """-> (items kept, {"returned", "kept"} or None). At most max_items, and no more than fit in max_bytes once written as JSON."""
    kept, used = [], 2
    for item in items[:max_items]:
        size = len(json.dumps(item, ensure_ascii=False).encode("utf-8")) + 1
        if used + size > max_bytes - ROOM:
            break
        kept.append(item)
        used += size
    return kept, (None if len(kept) == len(items) else {"returned": len(items), "kept": len(kept)})


def load(path):
    spec = importlib.util.spec_from_file_location("jobfinder_plugin", path)
    if spec is None or spec.loader is None:
        raise ImportError("the plugin file could not be loaded")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv):
    lines = Lines(os.dup(1))
    os.dup2(2, 1)                    # anything the plugin writes to standard output goes to standard error instead
    sys.stdout = sys.stderr
    path, max_items, max_bytes = argv[1], int(argv[2]), int(argv[3])
    ask = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    sys.stdin = open(os.devnull, encoding="utf-8")
    watch(lines)
    try:
        module = load(path)
        result = module.search(ask.get("query"), ask.get("location"), ask.get("country"), ask.get("posted_within_days"), ask.get("max_items"))
        note = None
        if isinstance(result, (list, tuple)):
            result, note = cut(list(result), min(max_items, int(ask.get("max_items") or max_items)), max_bytes)
        lines.send({"items": result, "cut": note})
    except BaseException:            # deliberate: the plugin's own error (SystemExit included) is printed below for the parent, which reports it
        traceback.print_exc()
        sys.stderr.flush()
        try:
            lines.send({"failed": True})
        except (OSError, ValueError):
            pass                     # the parent has gone: nothing is left to tell
        return 1
    return 0


if __name__ == "__main__":
    code = main(sys.argv)
    sys.stderr.flush()
    os._exit(code)                   # the answer is written: a thread the plugin left running does not keep the process alive
