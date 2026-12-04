"""Prints a plain checklist of what this PC has (Python, packages, Ollama, model, a browser) and the setup checks. Read-only: writes and
installs nothing. Run by Install.bat as `python -m jf.setup.install_report`; the in-app wizard shows the same list with buttons."""
import sys

from jf.setup import installer


def lines(env=None):
    out = []
    for it in installer.ITEMS:
        v = installer.view(it, env)
        out.append((v["label"], v["present"], v["found"] if v["present"] else "not found. The wizard offers 'Install it for me'." + (" (optional)" if v["optional"] else "")))
    try:
        from jf.setup import setup_checks
        for c in setup_checks.checklist():
            out.append((c["item"], bool(c["ok"]), c["message"]))
    except Exception as e:  # noqa: BLE001 - a failed check is reported, never fatal
        out.append(("Setup checks", False, f"could not run ({type(e).__name__})"))
    return out


def main():
    for item, ok, msg in lines():
        print(f"  [{'ok' if ok else '--'}] {item}: {msg}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
