"""Where the PERSON's files live (stage B0, DESIGN-GENERIC-REVIEW.md 2.1). Program files (job_finder.py, .venv, the .bat) stay on core.BASE;
everything that belongs to the user (config.json, searches.json, marks.json, cvs/, state/ ...) is looked up through P(...) at call time.

Order: environment variable JOBFINDER_PROFILE, a one-line profile.txt beside the program, the legacy rule (a config.json beside the program
means the program folder IS the profile: how the owner's folder looks), else %LOCALAPPDATA%\\JobFinder\\profiles\\default.
resolve() is pure (creates and writes nothing) and profile_dir() evaluates it on every call, never cached, so tests can patch the variable."""
import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

ENV_VAR = "JOBFINDER_PROFILE"


def program_dir():
    return Path(__file__).resolve().parent.parent.parent


def resolve(program_dir, env=None, localappdata=None):
    program_dir = Path(program_dir)
    env = os.environ if env is None else env
    named = str(env.get(ENV_VAR) or "").strip()
    if named:
        return Path(named)
    pointer = program_dir / "profile.txt"
    if pointer.is_file():
        try:
            lines = [ln.strip() for ln in pointer.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
        except (OSError, UnicodeError):
            lines = []
        if lines:
            q = Path(lines[0])
            return q if q.is_absolute() else Path(program_dir) / q       # a relative line is relative to the program, not to the folder the program was started from
    if (program_dir / "config.json").is_file():
        return program_dir
    local = localappdata if localappdata is not None else (env.get("LOCALAPPDATA") or os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local"))
    return Path(local) / "JobFinder" / "profiles" / "default"


_TEST_FALLBACK = []


def under_test():
    """True in a test run: JF_UNDER_TEST=1 (set by tests/test_aaa_isolation.py and devtools/suite_shard.py, and inherited by a program a
    test starts), or Python started by unittest or pytest. jf/core/errlog.py then refuses any log outside the temporary folder (Health D0)."""
    if os.environ.get("JF_UNDER_TEST") == "1":
        return True
    argv0 = str(sys.argv[0] if sys.argv else "").replace("\\", "/").lower()
    return "unittest" in sys.modules and ("/unittest/" in argv0 or argv0.endswith(("unittest", "pytest", "py.test")) or "pytest" in sys.modules)


def in_temp(p):
    """True when the path lies inside the system's temporary folder (where every test profile and test log lives)."""
    try:
        t = Path(tempfile.gettempdir()).resolve()
        q = Path(p).resolve()
        return q == t or t in q.parents
    except OSError:
        return False


def _test_run_without_profile():
    """True when Python was started by unittest or pytest and no profile variable is set: a test file run ALONE (T12-01). tests/test_aaa_isolation.py
    only loads in a full discover run, so a single file would otherwise use the program folder, which in the owner's checkout is his real data."""
    if str(os.environ.get(ENV_VAR) or "").strip():
        return False
    return under_test()


def _test_fallback_profile():
    if not _TEST_FALLBACK:
        d = Path(tempfile.mkdtemp(prefix="jf-alone-profile-"))
        atexit.register(shutil.rmtree, d, True)
        _TEST_FALLBACK.append(d)
    return _TEST_FALLBACK[0]


def profile_dir():
    p = resolve(program_dir())
    if _test_run_without_profile() and not in_temp(p):
        return _test_fallback_profile()      # never the real folder from a test run
    return p


def P(*parts):
    return profile_dir().joinpath(*parts)


def is_real_profile():
    """False while the profile is a temporary folder (the suite, or a test that points the variable at one): automatic backups only run on a real one."""
    try:
        p = profile_dir().resolve()
        t = Path(tempfile.gettempdir()).resolve()
        return not (p == t or t in p.parents)
    except OSError:
        return True
