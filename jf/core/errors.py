"""The two exceptions every source shares (R.2 M2: split out of jf/core/__init__.py). Standard library only."""


class NotConfigured(Exception):
    """The source cannot run until the user supplies something (a key, alert emails ...)."""


class NoNetwork(NotConfigured):
    """JOBFINDER_NO_NETWORK is set (a test running the whole program, tests/test_no_network_in_tests.py): nothing leaves the PC, and the
    source is reported as not used, never as failed."""


def refuse_if_offline():
    """Raise NoNetwork when JOBFINDER_NO_NETWORK is set: called by every path a request leaves by (jf/polite.py, jf/core/http.py)."""
    import os
    if os.environ.get("JOBFINDER_NO_NETWORK"):
        raise NoNetwork("no network in this run (JOBFINDER_NO_NETWORK)")


class RateLimited(Exception):
    """The service answered HTTP 429. `seconds` is what its Retry-After header asked for (0 if absent)."""
    def __init__(self, seconds=0):
        super().__init__(f"rate-limited (HTTP 429, Retry-After {seconds}s)")
        self.seconds = seconds
