"""Checks the setup wizard and a future `--check-install` use. Nothing here writes anything or spends money.

Every function takes the things it talks to (version, disk, memory, nvidia-smi, HTTP) as arguments, so tests use fakes.
The HTTP callable is http(method, url, headers, json) -> (status, body); body is a dict, or text."""
import ctypes
import importlib.util
import json
import os
import shutil
import subprocess
import sys

from jf import i18n
from jf.core import errlog

OLLAMA_URL = "http://localhost:11434/api/tags"
OLLAMA_DOWNLOAD = "https://ollama.com/download"
MODELS_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "packs", "models.json")
MIN_PYTHON = (3, 12)

B_DOWNLOAD_PAGE = "Open the Ollama download page"
B_CHECK = "Check again"
B_NO_AI = "Continue without AI"
B_TEST_KEY = "Test the key"


def _n(x):
    return f"{x:g}"


def _res(ok, message, button=""):
    return {"ok": ok, "message": message, "button": button}


# ------------------------------------------------------------------------------------------------ the PC
def check_python(version_info=None):
    v = version_info if version_info is not None else sys.version_info
    found = f"{v[0]}.{v[1]}"
    if tuple(v[:2]) >= MIN_PYTHON:
        return _res(True, f"Python {found} is fine.")
    return _res(False, f"Python {found} is too old. Job Finder needs Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer.")


def free_disk_gb(path=".", usage=shutil.disk_usage):
    try:
        return round(usage(path).free / 1024 ** 3, 1)
    except OSError:
        return None


def _real_total_ram_bytes():
    if sys.platform == "win32":
        class _MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        ms = _MS()
        ms.dwLength = ctypes.sizeof(_MS)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
            return ms.ullTotalPhys
        return None
    try:                                                   # Linux (WSL test runs only)
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError):
        pass
    return None


def ram_gb(reader=_real_total_ram_bytes):
    try:
        b = reader()
    except Exception as e:                                      # noqa: BLE001  (a failed read is "unknown", never a crash)
        errlog.warn("setup_checks.ram_gb", e, "The program carried on with a default.")
        return None
    return round(b / 1024 ** 3, 1) if b else None


def _real_runner(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=False).stdout


def vram_gb(runner=_real_runner):
    """Graphics card memory in GB from nvidia-smi, or None when there is no such card or tool."""
    try:
        out = runner(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"])
    except (OSError, subprocess.SubprocessError):
        return None
    best = None
    for line in (out or "").splitlines():
        try:
            mb = float(line.strip())
        except ValueError:
            continue
        best = mb if best is None else max(best, mb)
    return round(best / 1024, 1) if best else None


# ------------------------------------------------------------------------------------------------ hardware tier
def load_tiers(path=MODELS_FILE):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["tiers"]


def pick_tier(ram, vram, tiers):
    """The biggest tier the PC can run, or None. Under 8 GB RAM no local AI is offered at all.
    A tier fits when the RAM reaches its min_ram_gb OR the graphics memory reaches its min_vram_gb."""
    if ram is None or ram < 8:
        return None
    pick = None
    for t in tiers:                                        # listed smallest to largest
        by_ram = t.get("min_ram_gb") is not None and ram >= t["min_ram_gb"]
        by_vram = t.get("min_vram_gb") is not None and vram is not None and vram >= t["min_vram_gb"]
        if by_ram or by_vram:
            pick = t
    return pick


# ------------------------------------------------------------------------------------------------ Ollama
def _body(body):
    if isinstance(body, (str, bytes)):
        try:
            return json.loads(body)
        except ValueError:
            return {}
    return body if isinstance(body, dict) else {}


def ollama_installed():
    return bool(shutil.which("ollama")) or os.path.exists(
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe"))


def ollama_status(http, installed=ollama_installed):
    """{state: not_installed | not_running | ready, ok, message, button, models}. Only ever talks to localhost."""
    url = OLLAMA_URL
    assert url.startswith("http://localhost:"), "Ollama is only asked on this PC"
    try:
        status, body = http("GET", url, {}, None)
    except OSError:
        if installed():
            return {"state": "not_running", "ok": False, "models": [], "button": B_CHECK,
                    "message": "Ollama is installed but not running. Start it from the Start menu, then press Check again."}
        return {"state": "not_installed", "ok": False, "models": [], "button": B_DOWNLOAD_PAGE,
                "message": "Ollama is not installed on this PC."}
    if status != 200:
        return {"state": "not_running", "ok": False, "models": [], "button": B_CHECK,
                "message": "Ollama is installed but not running. Start it from the Start menu, then press Check again."}
    models = [m.get("name", "") for m in (_body(body).get("models") or []) if isinstance(m, dict)]
    return {"state": "ready", "ok": True, "models": models, "button": "", "message": "Ollama is running."}


def model_status(status, model, download_gb, free_gb):
    """Is the wanted model there, and if not, is there room to download it?"""
    have = [m.lower() for m in status.get("models", [])]
    wanted = model.lower()
    if any(m == wanted or m.split(":")[0] == wanted or (":" not in wanted and m.startswith(wanted + ":")) for m in have):
        return _res(True, f"The model {model} is ready.")
    if free_gb is not None and free_gb < download_gb:
        return _res(False, f"Not enough free disk space: needs {_n(download_gb)} GB, you have {_n(free_gb)} GB.", B_NO_AI)
    return _res(False, f"The model {model} is not downloaded ({_n(download_gb)} GB).",
                f"Download this model ({_n(download_gb)} GB)")


# ------------------------------------------------------------------------------------------------ free key tests
FORBIDDEN_FRAGMENTS = ("/runs", "/acts/", "/completions")


def guard_free_url(method, url):
    """Key tests must never start paid work. Raises when the request could."""
    u = url.lower()
    if any(f in u for f in FORBIDDEN_FRAGMENTS) or (method.upper() == "POST" and "/messages" in u):
        raise RuntimeError("A key test may not call this address: " + url.split("?")[0])


def _scrub(text, secret):
    return text.replace(secret, "[key]") if secret else text


def _key_result(status, body, secret, provider, refused):
    if status in (401, 403):
        return _res(False, refused, B_TEST_KEY)
    text = body if isinstance(body, str) else json.dumps(body) if body is not None else ""
    if status == 402 or (status == 429 and "insufficient" in text.lower()):
        return _res(False, f"The account has no credit. Add credit at {provider}, then press Test again.", B_TEST_KEY)
    if status == 429:
        return _res(False, f"{provider} is busy. Wait a minute, then press Test again.", B_TEST_KEY)
    if 200 <= status < 300:
        return _res(True, "This key works. Nothing was charged.")
    return _res(False, f"{provider} gave an unexpected answer (code {status}). Press Test again in a minute.", B_TEST_KEY)


def _run_test(secret, http, method, url, headers, provider, refused):
    if not secret:
        return _res(False, "There is nothing to test yet. Paste the key first.", B_TEST_KEY)
    guard_free_url(method, url)
    from jf.core import outbound
    outbound.log_event("Key test: " + provider, url, "key test")                 # audit 11 M8
    try:
        status, body = http(method, url, headers, None)
    except OSError:
        return _res(False, i18n.t("shared.error.offline")["what"], B_TEST_KEY)
    r = _key_result(status, body, secret, provider, refused)
    r["message"] = _scrub(r["message"], secret)
    return r


def test_ai_key(provider, key, http=None, transport=None, setting=None):
    """The free key test for any AI service in packs/ai_providers.json (BORROWED transport: jf.ai.providers, openai-python / anthropic SDK; D-31).
    It asks the service which models the key can use (never a completion), is logged as a send, and never echoes the key.
    `http` (tests, or a PC without the SDKs) or `transport` replace the real SDK transport. -> {ok, message, button, code, models}."""
    from jf.ai import providers as ai_providers
    s = setting or ai_providers.make_setting(provider)
    label = {"claude": "Anthropic"}.get(provider) or s.get("label") or provider
    if not key:
        return _res(False, "There is nothing to test yet. Paste the key first.", B_TEST_KEY)
    tr = transport or (ai_providers.HttpTransport(http) if http is not None else ai_providers.default_transport(20))
    r = ai_providers.test_connection(s, key, tr)
    c = r["code"]
    if c == "ok":
        out = _res(True, "This key works. Nothing was charged.")
    elif c == "refused":
        out = _res(False, f"The key was refused. Copy it again from {label}'s key page.", B_TEST_KEY)
    elif c == "no_credit":
        out = _res(False, f"The account has no credit. Add credit at {label}, then press Test again.", B_TEST_KEY)
    elif c == "rate":
        out = _res(False, f"{label} is busy. Wait {r['minutes']} minute{'s' if r['minutes'] != 1 else ''}, then press Test again.", B_TEST_KEY)
    elif c == "offline":
        out = _res(False, i18n.t("shared.error.offline")["what"], B_TEST_KEY)
    else:
        out = _res(False, ai_providers.plain_message(r, label) + " Press Test again in a minute.", B_TEST_KEY)
    out["message"] = _scrub(out["message"], key)
    return out


def transport_for_http(http):
    """The key-test transport for a plain http function (a fake in a test or a walk): used by the dashboard's Claude key card, so it asks the same http the wizard does (R40-4)."""
    from jf.ai import providers as ai_providers
    return ai_providers.HttpTransport(http)


def test_claude_key(key, http=None, transport=None):
    return test_ai_key("claude", key, http, transport)


def test_openai_key(key, http=None, transport=None):
    return test_ai_key("openai", key, http, transport)


def test_apify_token(token, http):
    r = _run_test(token, http, "GET", "https://api.apify.com/v2/users/me",
                  {"Authorization": "Bearer " + token}, "Apify",
                  "Apify refused the token. Copy it again from Settings > Integrations in Apify.")
    if r["button"] == B_TEST_KEY:
        r["button"] = "Test the token (free)"
    return r


# ------------------------------------------------------------------------------------------------ the checklist
def checklist(version_info=None, disk=None, ram=None, vram=None, http=None, installed=ollama_installed,
              modules=("requests",), tiers=None):
    """[{item, ok, message}] for `--check-install`. Reads only; writes nothing."""
    disk = free_disk_gb(".") if disk is None else disk
    ram = ram_gb() if ram is None else ram
    vram = vram_gb() if vram is None else vram
    out = []
    py = check_python(version_info)
    out.append({"item": "Python", "ok": py["ok"], "message": py["message"]})
    out.append({"item": "Disk space", "ok": disk is not None and disk >= 5,
                "message": "Free disk space is unknown." if disk is None else
                (f"{_n(disk)} GB free." if disk >= 5 else f"Only {_n(disk)} GB free. Job Finder likes at least 5 GB.")})
    missing = [m for m in modules if importlib.util.find_spec(m) is None]
    out.append({"item": "Packages", "ok": not missing,
                "message": "All needed packages are installed." if not missing else "Missing: " + ", ".join(missing) + ". Run Install.bat again."})
    out.append({"item": "Memory (RAM)", "ok": ram is not None, "message": f"{_n(ram)} GB." if ram is not None else "Could not read the memory size."})
    out.append({"item": "Graphics memory", "ok": True, "message": f"{_n(vram)} GB." if vram is not None else "No graphics card found. That is fine."})
    if http is not None:
        o = ollama_status(http, installed)
        out.append({"item": "Local AI (Ollama)", "ok": o["ok"], "message": o["message"]})
    try:
        t = pick_tier(ram, vram, tiers if tiers is not None else load_tiers())
    except (OSError, ValueError, KeyError):
        t = None
    out.append({"item": "Local AI model", "ok": t is not None,
                "message": (f"{t['model']} would suit this PC (about {_n(t['download_gb'])} GB, estimated)." if t
                            else "This PC is too small for a local AI. Job Finder works without it.")})
    return out
