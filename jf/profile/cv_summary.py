"""Remove the old CV excerpt from settings and keep a local fallback only when the original cannot be read."""
import json
import re
from pathlib import Path

from jf.core import paths, safefile


KEY = "profile_summary"
FALLBACK = Path("cvs") / ".legacy" / "profile-summary.txt"


def fallback(cfg):
    """Return the legacy background for matching when no usable primary CV was read."""
    inline = cfg.get(KEY)
    if isinstance(inline, str) and inline.strip():
        return inline
    try:
        return safefile._read_retry(paths.P(FALLBACK))
    except (OSError, UnicodeError):
        return ""


def _without_contacts(excerpt, cfg):
    from jf.cv.pdf import EMAIL, PHONE, YEAR_RANGE

    excerpt = EMAIL.sub(" ", excerpt)
    excerpt = PHONE.sub(lambda m: m.group() if YEAR_RANGE.fullmatch(m.group()) else " ", excerpt)
    name = cfg.get("profile_name")
    if isinstance(name, str) and name.strip():
        excerpt = re.sub(r"(?<!\w)" + re.escape(name.strip()) + r"(?!\w)", " ", excerpt, flags=re.IGNORECASE)
    return excerpt.strip()


def _settings_snapshots(path):
    yield from path.parent.glob("config.backup-*.json")
    yield from safefile.backups_of(path).glob("config-*.json")


def _scrub_settings_snapshots(path):
    for copy in _settings_snapshots(path):
        if copy.is_symlink() or copy.resolve() != copy.absolute():
            continue
        try:
            raw = safefile._read_retry(copy)
            data = json.loads(raw)
        except (FileNotFoundError, ValueError):
            continue
        if isinstance(data, dict) and KEY in data:
            data.pop(KEY)
            safefile.write_atomic(copy, json.dumps(data, ensure_ascii=False, indent=2), keep_backup=False)


def migrate(path, cfg=None, *, scrub_history=False):
    """Migrate a readable legacy settings file before returning it, without making another raw settings snapshot."""
    path = Path(path)
    if cfg is None:
        try:
            cfg = json.loads(safefile._read_retry(path))
        except (FileNotFoundError, ValueError):
            if scrub_history:
                _scrub_settings_snapshots(path)
            return None
    if not isinstance(cfg, dict) or KEY not in cfg:
        if scrub_history:
            _scrub_settings_snapshots(path)
        return cfg
    with safefile.locked(path):
        try:
            current = json.loads(safefile._read_retry(path))
        except (FileNotFoundError, ValueError):
            if scrub_history:
                _scrub_settings_snapshots(path)
            return cfg
        if isinstance(current, dict) and KEY in current:
            from jf.matching import read_cv

            excerpt = current[KEY]
            dest = path.parent / FALLBACK
            if isinstance(excerpt, str) and excerpt.strip() and not read_cv(current, profile=path.parent)[0]:
                if dest.parent.resolve() != dest.parent.absolute() or dest.is_symlink():
                    raise OSError("The legacy CV data folder is redirected.")
                dest.parent.mkdir(parents=True, exist_ok=True)
                excerpt = _without_contacts(excerpt, current)
                if excerpt:
                    safefile.write_atomic(dest, excerpt, keep_backup=False)
            _scrub_settings_snapshots(path)
            current = dict(current)
            current.pop(KEY)
            safefile.write_atomic(path, json.dumps(current, ensure_ascii=False, indent=2), keep_backup=False)
        elif scrub_history:
            _scrub_settings_snapshots(path)
        return current
