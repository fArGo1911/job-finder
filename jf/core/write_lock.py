"""A reentrant lock shared by request threads and processes using the same profile."""
from __future__ import annotations

import hashlib
import os
import sys
import threading
from pathlib import Path

from jf.core import paths


class ProfileWriteLock:
    """Serialize read-modify-write file operations for one profile across threads and processes.

    A Windows named mutex is used on the supported desktop platform. Other platforms use
    an exclusive advisory lock in the profile's state folder so headless tests have the same
    cross-process contract. Acquisition errors are raised; callers must not proceed unlocked.
    """

    def __init__(self):
        """Create the per-process reentrant guard; the profile identity is resolved at entry time."""
        self._thread_lock = threading.RLock()
        self._local = threading.local()

    @staticmethod
    def _windows_unc_to_wsl(profile):
        """Whether a Windows profile points into WSL's separately locked Linux filesystem."""
        path = str(profile).replace("/", "\\").casefold()
        return path.startswith("\\\\wsl$\\") or path.startswith("\\\\wsl.localhost\\")

    @staticmethod
    def _wsl_windows_mount(profile):
        """Whether a WSL profile path is on a Windows mount with non-interoperable locks."""
        parts = str(profile).replace("\\", "/").split("/")
        return len(parts) >= 3 and parts[0] == "" and parts[1].casefold() in ("mnt", "wsl")

    @staticmethod
    def _running_wsl():
        """Recognise WSL so POSIX locks are not mistaken for Windows file locks."""
        if not sys.platform.startswith("linux"):
            return False
        try:
            return Path("/proc/sys/fs/binfmt_misc/WSLInterop").exists() or "microsoft" in Path("/proc/version").read_text(encoding="utf-8").casefold()
        except OSError:
            return False

    @staticmethod
    def _profile_path():
        """Resolve the profile while refusing paths whose peer-platform lock cannot be joined."""
        raw = paths.profile_dir()
        if os.name == "nt" and ProfileWriteLock._windows_unc_to_wsl(raw):
            raise OSError("Job Finder cannot lock a WSL profile from Windows; use a local Windows profile.")
        profile = Path(raw).resolve()
        if (os.name != "nt" and sys.platform.startswith("linux")
                and ProfileWriteLock._running_wsl() and ProfileWriteLock._wsl_windows_mount(profile)):
            raise OSError("Job Finder cannot safely lock a Windows-mounted profile from WSL.")
        return profile

    @staticmethod
    def _mutex_name():
        """Return a machine-wide mutex name for the current profile, without exposing its path."""
        profile = os.path.normcase(str(ProfileWriteLock._profile_path()))
        digest = hashlib.sha256(profile.encode("utf-8")).hexdigest()
        return "Global\\JobFinder-ProfileWrite-" + digest

    @staticmethod
    def _process_enter():
        """Acquire the profile-wide OS lock or raise; store the handle for matching release."""
        if os.name == "nt":
            import ctypes

            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p)
            kernel.CreateMutexW.restype = ctypes.c_void_p
            kernel.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
            kernel.WaitForSingleObject.restype = ctypes.c_uint32
            kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
            kernel.CloseHandle.restype = ctypes.c_bool
            handle = kernel.CreateMutexW(None, False, ProfileWriteLock._mutex_name())
            if not handle:
                raise ctypes.WinError(ctypes.get_last_error())
            result = kernel.WaitForSingleObject(handle, 0xFFFFFFFF)
            if result not in (0, 0x80):  # WAIT_OBJECT_0 or WAIT_ABANDONED
                error = ctypes.WinError(ctypes.get_last_error()) if result == 0xFFFFFFFF else OSError("Could not acquire the profile write mutex")
                kernel.CloseHandle(handle)
                raise error
            return ("windows", kernel, handle)

        import fcntl

        profile = ProfileWriteLock._profile_path()
        lock_path = profile / "state" / "profile-write.lock"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        stream = lock_path.open("a+b")
        try:
            stream.seek(0, os.SEEK_END)
            if stream.tell() == 0:
                stream.write(b"\0")
                stream.flush()
            stream.seek(0)
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            return ("posix", stream)
        except Exception:
            stream.close()
            raise

    @staticmethod
    def _process_exit(handle):
        """Release and close the OS lock handle acquired at outermost entry."""
        kind = handle[0]
        if kind == "windows":
            _, kernel, mutex = handle
            try:
                import ctypes

                kernel.ReleaseMutex.argtypes = (ctypes.c_void_p,)
                kernel.ReleaseMutex.restype = ctypes.c_bool
                if not kernel.ReleaseMutex(mutex):
                    raise ctypes.WinError(ctypes.get_last_error())
            finally:
                kernel.CloseHandle(mutex)
        else:
            import fcntl

            _, stream = handle
            try:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
            finally:
                stream.close()

    def __enter__(self):
        """Acquire the local reentrant lock and, at outermost depth, the cross-process lock."""
        self._thread_lock.acquire()
        depth = getattr(self._local, "depth", 0)
        try:
            if depth == 0:
                self._local.process_handle = self._process_enter()
            self._local.depth = depth + 1
        except Exception:
            self._thread_lock.release()
            raise
        return self

    def __exit__(self, exc_type, exc, tb):
        """Release the cross-process lock at outermost exit, then release one local level."""
        depth = self._local.depth - 1
        try:
            if depth == 0:
                handle = self._local.process_handle
                del self._local.process_handle
                self._process_exit(handle)
        finally:
            self._local.depth = depth
            self._thread_lock.release()
        return False


_PROFILE_WRITE_LOCK = ProfileWriteLock()


def profile_write_lock():
    """Return the one process-wide profile lock shared by the web and data layers."""
    return _PROFILE_WRITE_LOCK
