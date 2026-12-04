"""The test seam (R42-3): lets a test or a walker press the connect cards (mail, keys, Apify token, Claude key, Reed/Adzuna/Jooble) through to
the pass path without a real host, a real key or the real Windows Credential Manager.

OFF unless the PROCESS ENVIRONMENT sets it (set before starting Job Finder; never from the page, a request, config.json or a profile file):
  JOBFINDER_TEST_STUB       http://127.0.0.1:<port>   every key-test request (Apify, Anthropic, OpenAI, Reed, Adzuna, Jooble ...) and every cloud AI call (the letter,
                            CV tailoring, advert reading: jf.ai.providers) goes to this local stub, same path and query, with the real host in the header
                            X-Stub-Original-Host so one stub can answer for several services; and the keys are kept in <profile>/state/test_vault.json
                            (plain text: a test file, never the Credential Manager), for the whole process. The LOCAL AI (Ollama) is not touched: set
                            Ollama's address in the profile (config.json ollama.url) to the stub to walk it.
  JOBFINDER_TEST_STUB_IMAP  127.0.0.1:<port>          the mail card connects to this local plain IMAP stub instead of the provider's host
Only this computer is accepted (127.0.0.1, localhost, ::1). Any other value leaves the seam OFF and says why in Services.test_seam["error"].
Kind: test double wiring. Terms: none (no outside host is contacted). Rate: none. Cache: none. Fixtures: tests/test_test_seam.py."""
import json
import os
import threading
from urllib.parse import urlsplit

ENV_HTTP, ENV_IMAP = "JOBFINDER_TEST_STUB", "JOBFINDER_TEST_STUB_IMAP"
LOOPBACK = ("127.0.0.1", "localhost", "::1")
_LOCK = threading.Lock()


def config(environ=None):
    """{"on", "http", "imap": (host, port) | None, "error"} from the environment."""
    env = os.environ if environ is None else environ
    raw, imap_raw, err = (env.get(ENV_HTTP) or "").strip(), (env.get(ENV_IMAP) or "").strip(), ""
    out = {"on": False, "http": "", "imap": None, "error": ""}
    if not raw:
        return out
    u = urlsplit(raw)
    if u.scheme not in ("http", "https") or (u.hostname or "") not in LOOPBACK or not u.port:
        out["error"] = f"{ENV_HTTP} must be a local address such as http://127.0.0.1:8899; the seam stays off"
        return out
    out["on"], out["http"] = True, f"{u.scheme}://{u.netloc}"
    if imap_raw:
        host, _, port = imap_raw.rpartition(":")
        if host in LOOPBACK and port.isdigit():
            out["imap"] = (host, int(port))
        else:
            out["error"] = f"{ENV_IMAP} must be a local host:port such as 127.0.0.1:1143; the mail card stays real"
    return out


def stub_http(base):
    """A transport with the shape of setup_api.real_http: -> (status, text); the call goes to the stub, the real host named in a header."""
    def call(method, url, headers, body):
        import requests
        u = urlsplit(url)
        h = dict(headers or {})
        h["X-Stub-Original-Host"] = u.netloc
        target = base + u.path + ("?" + u.query if u.query else "")
        r = requests.request(method, target, headers=h, json=body, timeout=20)
        return r.status_code, r.text
    return call


class FileBackend:
    """Keys in a JSON file of the profile (a test only). The interface secrets_store takes: save, load, delete."""
    def _path(self):
        from jf.core import paths
        return paths.P("state", "test_vault.json")

    def _read(self):
        try:
            d = json.loads(self._path().read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, d):
        p = self._path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(d), encoding="utf-8")

    def save(self, secret, user, name):
        with _LOCK:
            d = self._read()
            d[name] = secret
            self._write(d)
        return True

    def save_if_empty(self, secret, user, name):
        with _LOCK:
            d = self._read()
            if d.get(name):
                return "kept"
            d[name] = secret
            self._write(d)
            return "moved"

    def load(self, name):
        return self._read().get(name, "")

    def delete(self, name):
        with _LOCK:
            d = self._read()
            had = name in d
            d.pop(name, None)
            self._write(d)
        return had


def backend():
    """The key store the whole process uses when the seam is on (jf.profile.secrets_store asks): the profile's test file. None when the seam is off."""
    return FileBackend() if config()["on"] else None


def stub_base():
    """The local stub's address when the seam is on, else ''. The cloud AI calls (letter, CV tailoring, advert reading, the key tests: jf.ai.providers
    default_transport) go there too, with the real host in X-Stub-Original-Host."""
    return config()["http"]


def imap_factory(host, port):
    """The mail connection when the seam is on: plain IMAP to the local stub, whatever host the provider card named."""
    import imap_tools.mailbox as _m            # imap_tools' own module holds the stdlib client (the mail layer's one borrow, B01)
    h, p = config()["imap"]
    return _m.imaplib.IMAP4(h, p)


def apply(svc):
    """Called once by setup_api.Services: swaps the transport and the mail connection (the key store and the cloud AI transport follow the environment themselves) when the environment asks, and says what it did."""
    c = config()
    if c["on"]:
        svc.http = stub_http(c["http"])
        if c["imap"]:
            svc.imap_factory = imap_factory
    return {"on": c["on"], "error": c["error"], "imap": bool(c["imap"])}
