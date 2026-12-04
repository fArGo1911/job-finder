"""Detect, install and verify the programs Job Finder needs (stage D). Every outside effect goes through an injectable
`Env`, so tests use fakes and nothing real is ever started by a test.

Rules (owner, 17 Nov 2026): each item is DETECTED first and the version/path shown. Missing -> one clear 'Install it for me'
button that does it AFTER a visible click, from the official source only (winget's own catalogue, Ollama's own pull,
pip), then verifies by detecting again. Already there -> nothing is installed; short instructions are shown instead.
No silent installs. A Windows permission prompt (UAC) may appear: the message says so beforehand. Every failure is a plain
message with ONE recovery button. Configuration is returned as a patch for the caller to save (this module writes nothing).

winget ids checked against the local winget catalogue on 17 Nov 2026 (source 'winget'): Python.Python.3.12, Ollama.Ollama, Google.Chrome (the browser item; Edge ships with Windows and needs no install)."""
import os
import re
import shutil
import subprocess
from jf.core import errlog

WINGET_IDS = {"python": "Python.Python.3.12", "ollama": "Ollama.Ollama", "browser": "Google.Chrome"}
# I15-10: every winget install names its version (what the audit tested), so two people installing a week apart get the same program. The browser is left
# unpinned on purpose: winget keeps only the latest Google Chrome, and a pinned version would soon fail. Python and Ollama: see THIRD-PARTY-LICENSES.md.
WINGET_VERSIONS = {"python": "3.12.10", "ollama": "0.40.18"}
# I15-20: what a person is told before pressing the button (Ollama alone is about 3.4 GB on disk, before any model)
SIZE_NOTES = {"python": "about 30 MB, 1 to 3 minutes", "ollama": "about 3.5 GB on disk, 5 to 10 minutes", "browser": "about 600 MB, 2 to 5 minutes"}
DOWNLOAD_PAGES = {"python": "https://www.python.org/downloads/windows/", "ollama": "https://ollama.com/download", "browser": "https://www.google.com/chrome/"}
ITEMS = ("python", "packages", "ollama", "model", "browser")
VENV_PYTHON = r".venv\Scripts\python.exe"      # the Python Install.bat makes; the launcher starts only this one (R45-6)
LABEL = {"python": "Python 3.12 or newer", "packages": "Job Finder's packages (in its own .venv)", "ollama": "Ollama (the private AI program)",
         "model": "The AI model", "browser": "A Chromium browser (only for recruiter sites that need a real browser; Edge is already on your PC)"}
OPTIONAL = {"ollama", "model", "browser"}

HOW_TO = {
    "python": "Python is installed. Nothing to do. If Job Finder will not start, run the installer again.",
    "packages": "The packages are installed. If a page is missing after an update, run the installer again.",
    "ollama": "Ollama is installed. If it is not running, start it from the Start menu (look for the llama icon near the clock), then press Check again.",
    "model": "The model is downloaded. To use a different one, press Choose another model and pick a size that suits this PC.",
    "browser": "A browser Job Finder can use is installed (Edge, Chrome or Brave). Job Finder only uses it, hidden, to read recruiter sites that need a real browser; it is never used for your own browsing. To pick a different one, press Choose a browser.",
}
MESSAGES = {
    "no_winget": ("Windows' installer (winget) was not found on this PC, so Job Finder cannot install {item} for you.", "Open the download page"),
    "install_failed": ("{item} could not be installed (the installer stopped with code {code}). Nothing else was changed.", "Try again"),
    "denied": ("Windows did not give permission to install {item}. Press Install it for me again and choose Yes when Windows asks.", "Install it for me"),
    "not_found_after": ("{item} was installed but Job Finder still cannot find it. Close this window and open Job Finder again.", "Check again"),
    "pull_failed": ("The model {model} could not be downloaded. Check your internet connection and free disk space ({size} GB needed).", "Try again"),
    "ollama_first": ("Install Ollama first, then download the model.", "Install it for me"),
    "pip_failed": ("The packages could not be installed. This is usually a missing internet connection.", "Try again"),
    "no_python": ("Python 3.12 or newer is needed first.", "Install it for me"),
}
DENIED_CODES = (1602, 1223, 740, 2316632065)       # user cancelled / elevation refused (msiexec, winget, Windows)


class Env:
    """The real world. Tests pass an object with the same methods."""
    def run(self, cmd, timeout=3600, on_line=None):
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        except OSError:
            return 127, ""
        out = []
        try:
            for line in p.stdout:
                out.append(line)
                if on_line:
                    on_line(line.rstrip())
            p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            return 124, "".join(out)
        return p.returncode, "".join(out)

    def which(self, name):
        return shutil.which(name)

    def exists(self, path):
        return os.path.exists(path)

    def venv_python(self):
        here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        return os.path.join(here, *VENV_PYTHON.split("\\"))

    def requirements(self):
        return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "requirements.txt")


def _ollama(env):
    """The ollama program: on PATH, else where Ollama installs itself per user (%LOCALAPPDATA%\\Programs\\Ollama), else None."""
    p = env.which("ollama")
    if p:
        return p
    local = os.environ.get("LOCALAPPDATA", "")
    cand = os.path.join(local, "Programs", "Ollama", "ollama.exe") if local else ""
    return cand if cand and env.exists(cand) else None


def _ver(text):
    m = re.search(r"(\d+\.\d+(?:\.\d+)*)", text or "")
    return m.group(1) if m else ""


def _python_exe(env, cmd):
    """I15-13: the file of the Python that answered (sys.executable), not the first 'python' on PATH, which can be the Windows Store stub. '' when it cannot say."""
    try:
        rc, out = env.run(cmd[:-1] + ["-c", "import sys;print(sys.executable)"], timeout=30)
    except Exception as e:       # noqa: BLE001
        errlog.warn("installer._python_exe", e, "The program carried on with a default.")
        return ""
    last = (out or "").strip().splitlines()[-1].strip() if (out or "").strip() else ""
    absolute = os.path.isabs(last) or re.match(r"^[A-Za-z]:[\\/]", last) is not None       # a Windows path is absolute here too, whatever system runs the check
    return last if rc == 0 and absolute and last.lower().endswith(".exe") else ""


def detect(item, env=None, model=None):
    """-> {item, label, present, version, path, optional}. Never installs anything."""
    env = env or Env()
    res = {"item": item, "label": LABEL[item], "present": False, "version": "", "path": "", "optional": item in OPTIONAL}
    if item == "python":
        for cmd in (["py", "-3", "--version"], ["python", "--version"]):
            rc, out = env.run(cmd, timeout=30)
            v = _ver(out)
            if rc == 0 and v and tuple(int(x) for x in v.split(".")[:2]) >= (3, 12):
                return dict(res, present=True, version=v, path=_python_exe(env, cmd) or env.which(cmd[0]) or cmd[0])
    elif item == "packages":
        py = env.venv_python()
        if env.exists(py):
            rc, out = env.run([py, "-c", "import requests, pypdf, playwright; print('ok')"], timeout=60)
            if rc == 0 and "ok" in out:
                return dict(res, present=True, version="ok", path=py)
    elif item == "ollama":
        path = _ollama(env)           # PATH, or the per-user folder a fresh install lands in (the running program's PATH has not changed)
        rc, out = env.run([path, "--version"], timeout=30) if path else (127, "")
        if rc == 0:
            return dict(res, present=True, version=_ver(out), path=path or "ollama")
    elif item == "model":
        rc, out = env.run([_ollama(env) or "ollama", "list"], timeout=30)
        names = [ln.split()[0] for ln in out.splitlines()[1:] if ln.strip()] if rc == 0 else []
        if model and model in names:
            return dict(res, present=True, version=model, path="ollama")
        return dict(res, models=names)
    elif item == "browser":
        from jf.setup import browsers
        found = browsers.installed(env.exists, getattr(env, "environ", None))
        if found:
            return dict(res, present=True, version=found[0]["label"], path=found[0]["path"], all=[b["id"] for b in found])
    return res


def detect_all(env=None, model=None):
    env = env or Env()
    return [detect(i, env, model) for i in ITEMS]


def view(item, env=None, model=None, size_gb=None):
    """What the page shows for one item: found text, then either 'Already installed' + instructions, or the one install button."""
    d = detect(item, env, model)
    if d["present"]:
        found = f"Already installed{' (' + d['version'] + ')' if d['version'] and d['version'] != 'ok' else ''}" + (f" at {d['path']}" if d["path"] else "")
        return dict(d, state="present", found=found, instructions=HOW_TO[item], button="", skip=False)
    if item == "model":
        extra = f" ({size_gb} GB download; it can take a while)" if size_gb else ""
        button = "Install it for me" + extra
    else:
        button = "Install it for me"
    if item in ("python", "ollama", "browser"):
        note = f"This is {SIZE_NOTES[item]}. Windows may ask your permission to install it; that is Windows' own question, and you can say No."
    elif item == "model":
        note = "The model downloads from Ollama's own library and stays on this PC. Progress is shown."
    else:
        note = "Installs only into Job Finder's own .venv folder."
    return dict(d, state="missing", found="Not found on this PC.", instructions=note, button=button, skip=item in OPTIONAL)


def _fail(kind, **fill):
    m, b = MESSAGES[kind]
    return {"ok": False, "code": kind, "message": m.format(**fill), "button": b.format(**fill)}


def install(item, env=None, model=None, size_gb="?", on_line=None, config_patch=None):
    """Install one MISSING item after a visible click, then verify. Present items are never touched.
    -> {ok, message, version?, config?} or the failure dict {ok False, code, message, button}."""
    env = env or Env()
    label = LABEL[item].split(" (")[0]
    before = detect(item, env, model)
    if before["present"]:
        return {"ok": True, "message": f"{label} was already installed; nothing was changed.", "version": before["version"], "installed": False}
    if item in ("python", "ollama", "browser"):
        if not env.which("winget"):
            return _fail("no_winget", item=label)
        cmd = ["winget", "install", "--id", WINGET_IDS[item], "-e", "--source", "winget"]
        if item in WINGET_VERSIONS:
            cmd += ["--version", WINGET_VERSIONS[item]]
        if item in ("python", "ollama"):
            cmd += ["--scope", "user"]
        rc, out = env.run(cmd + ["--accept-package-agreements", "--accept-source-agreements"], on_line=on_line)
        if rc in DENIED_CODES or "cancel" in (out or "").lower() and rc != 0:
            return _fail("denied", item=label)
        if rc != 0:
            return _fail("install_failed", item=label, code=rc)
    elif item == "packages":
        if not detect("python", env)["present"]:
            return _fail("no_python")
        py = env.venv_python()
        if not env.exists(py):
            rc, _ = env.run(["py", "-3", "-m", "venv", os.path.dirname(os.path.dirname(py))], timeout=300)
            if rc != 0:
                return _fail("pip_failed")
        rc, _ = env.run([py, "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", env.requirements()], on_line=on_line)
        if rc != 0:
            return _fail("pip_failed")
    elif item == "model":
        if not detect("ollama", env)["present"]:
            return _fail("ollama_first")
        rc, _ = env.run([_ollama(env) or "ollama", "pull", model], on_line=on_line)       # progress lines go to on_line
        if rc != 0:
            return _fail("pull_failed", model=model, size=size_gb)
    after = detect(item, env, model)                                       # verify: never trust the exit code alone
    if not after["present"]:
        return _fail("not_found_after", item=label)
    out = {"ok": True, "installed": True, "version": after["version"], "message": f"{label} is installed and working.", "path": after["path"]}
    if item == "ollama":
        out["config"] = {"ollama": {"url": "http://localhost:11434"}}
    if item == "model":
        out["config"] = {"ollama": {"url": "http://localhost:11434", "model": model}}
    return out


def test_call(env=None, model=None):
    """A working check of the local AI: 'ollama list' shows the model. (No prompt is sent; the CV is never involved.)"""
    d = detect("model", env or Env(), model)
    return {"ok": d["present"], "message": f"The model {model} is ready." if d["present"] else f"The model {model} is not available yet."}
