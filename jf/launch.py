"""The ONE place Job Finder starts something on the person's desktop: a file in its own program, a folder or a file in Explorer, a page in the browser.

Every other module calls open_file / open_folder / reveal / open_url / choose_backup here and never os.startfile, webbrowser or an explorer process itself
(tests/test_launch_one_helper.py scans for that). With JF_NO_LAUNCH=1 nothing is opened and the call is only recorded in CALLS, so a test or a
walk can never put a window on the owner's desktop. Tests are recognised by the runner in the process; the walk servers set the variable (devtools/walk_smoke.py).
"""
import os
import subprocess
import sys
import threading
import webbrowser

_BACKUP_DIALOG = threading.Lock()

CALLS = []          # (kind, target) of every call made while JF_NO_LAUNCH=1


def disabled():
    """JF_NO_LAUNCH=1, or any test runner (unittest, pytest, or a suite shard, which sets JF_UNDER_TEST=1 because its argv[0] is devtools/suite_shard.py) in this process: tests run as `discover -s tests`, so no package init can set the variable first."""
    flag = os.environ.get("JF_NO_LAUNCH")
    if flag is not None:
        return flag == "1"
    argv0 = (sys.argv[0] if sys.argv else "").replace("\\", "/").lower()
    return os.environ.get("JF_UNDER_TEST") == "1" or "unittest" in argv0 or "pytest" in sys.modules or "pytest" in argv0


def _skip(kind, target):
    if disabled():
        CALLS.append((kind, str(target)))
        return True
    return False


def open_file(path):
    """A file in the program that belongs to it (Word for a .docx). Windows only, like the other launchers."""
    if _skip("file", path):
        return
    os.startfile(str(path))


def open_folder(path):
    """A folder in Explorer."""
    if _skip("folder", path):
        return
    if sys.platform == "win32":
        os.startfile(str(path))
    else:
        subprocess.Popen(["explorer", str(path)])


def reveal(path):
    """Explorer with this file selected."""
    if _skip("reveal", path):
        return
    subprocess.Popen(["explorer", "/select," + str(path)])


def open_url(url):
    """A page in the person's browser."""
    if _skip("url", url):
        return None
    return webbrowser.open(url)



def choose_backup(title, zip_label):
    """Ask Windows for one ZIP filename; return None if the person cancels."""
    if _skip("choose_backup", title):
        return None
    if sys.platform != "win32" or not _BACKUP_DIALOG.acquire(blocking=False):
        raise OSError("Backup chooser is not available")
    try:
        return _choose_backup_windows(title, zip_label)
    finally:
        _BACKUP_DIALOG.release()


def _choose_backup_windows(title, zip_label):
    import ctypes
    from ctypes import wintypes as w

    class OpenFileName(ctypes.Structure):
        _fields_ = [
            ("size", w.DWORD), ("owner", w.HWND), ("instance", w.HINSTANCE), ("filter", w.LPCWSTR),
            ("custom_filter", w.LPWSTR), ("custom_size", w.DWORD), ("filter_index", w.DWORD),
            ("file", w.LPWSTR), ("file_capacity", w.DWORD), ("file_title", w.LPWSTR), ("title_capacity", w.DWORD),
            ("initial_dir", w.LPCWSTR), ("title", w.LPCWSTR), ("flags", w.DWORD),
            ("file_offset", w.WORD), ("extension_offset", w.WORD), ("default_extension", w.LPCWSTR),
            ("custom", w.LPARAM), ("hook", ctypes.c_void_p), ("template", w.LPCWSTR),
            ("reserved", ctypes.c_void_p), ("reserved_size", w.DWORD), ("extended_flags", w.DWORD),
        ]

    window = ctypes.WinDLL("user32")
    window.GetForegroundWindow.argtypes = ()
    window.GetForegroundWindow.restype = w.HWND
    dialog = ctypes.WinDLL("comdlg32")
    dialog.GetOpenFileNameW.argtypes = (ctypes.POINTER(OpenFileName),)
    dialog.GetOpenFileNameW.restype = w.BOOL
    dialog.CommDlgExtendedError.argtypes = ()
    dialog.CommDlgExtendedError.restype = w.DWORD

    filename = ctypes.create_unicode_buffer(32768)
    filters = ctypes.create_unicode_buffer(zip_label + "\0*.zip\0\0")
    options = OpenFileName()
    options.size = ctypes.sizeof(OpenFileName)
    options.owner = window.GetForegroundWindow()
    options.filter = ctypes.cast(filters, w.LPCWSTR)
    options.filter_index = 1
    options.file = ctypes.cast(filename, w.LPWSTR)
    options.file_capacity = len(filename)
    options.title = title
    options.default_extension = "zip"
    # Explorer style, existing path/file, no change of working directory or recent files.
    options.flags = 0x80000 | 0x1000 | 0x800 | 0x8 | 0x02000000
    if dialog.GetOpenFileNameW(ctypes.byref(options)):
        return filename.value
    error = dialog.CommDlgExtendedError()
    if error:
        raise OSError(error, "Windows could not open the backup chooser")
    return None
