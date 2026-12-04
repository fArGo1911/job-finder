"""The gentle Stop (audit 20 H3): the first press on Stop asks a free search to stop waiting for sources that have not answered, keep what the others
found, and write it; the second press ends it at once. The ask is a small file in the profile's state folder that the search looks at while it waits."""
import time

from jf.profile.state import state_dir


def _file():
    return state_dir() / "stop_search.flag"


def ask():
    try:
        _file().parent.mkdir(parents=True, exist_ok=True)
        _file().write_text(str(time.time()), encoding="utf-8")
    except OSError:
        pass


def asked():
    return _file().exists()


def clear():
    try:
        _file().unlink()
    except OSError:
        pass
