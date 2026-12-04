"""Scrub private profile text and credentials from diagnostic output."""
import unicodedata

from jf.core import errlog, known_secrets
from jf.core.redact import _is_secret_field


MAX_DETAIL = 16_000


def _inline_credentials(value):
    """Legacy settings can still contain passwords a locked vault could not import."""
    if isinstance(value, dict):
        for key, child in value.items():
            if isinstance(child, str) and _is_secret_field(key):
                yield from known_secrets._variants(child)
            elif isinstance(child, (dict, list)):
                yield from _inline_credentials(child)
    elif isinstance(value, list):
        for child in value:
            yield from _inline_credentials(child)


def _redact_cv(text, terms):
    """Use the cloud guard's normalization while keeping the diagnostic text around each matched part."""
    source = unicodedata.normalize("NFKC", text)
    chars, offsets = [], []
    for pos, char in enumerate(source):
        for part in char.lower():
            if part.isalnum():
                chars.append(part)
                offsets.append(pos)
    joined = "".join(chars)
    ranges = []
    for word in terms:
        pos = joined.find(word)
        while pos != -1:
            stop = pos + len(word)
            ranges.append((offsets[pos], offsets[stop - 1] + 1))
            pos = joined.find(word, pos + 1)
    if not ranges:
        return text
    parts, prev_end = [], 0
    spans = iter(sorted(ranges))
    start, end = next(spans)
    for next_start, next_end in spans:
        if next_start <= end:
            end = max(end, next_end)
        else:
            parts.extend((source[prev_end:start], "<private>"))
            prev_end, start, end = end, next_start, next_end
    parts.extend((source[prev_end:start], "<private>", source[end:]))
    return "".join(parts)


def scrubber(cfg, secrets=()):
    """Build one scrubber for a browser report or support copy, even when a CV could not be read."""
    from jf.ai import providers
    from jf.profile import cv_summary

    try:
        private = providers.private_material(cfg)
        # A migrated profile without its original CV can still use this local matching excerpt.
        old = cv_summary.fallback(cfg)
        private.extend(providers._finer_pieces(old))
        terms = {providers._norm(piece) for piece in private} - {""}
    except (OSError, ValueError, TypeError, AttributeError):
        return lambda text: "<private details omitted>" if text else ""
    supplied = {str(key) for key in secrets if key}
    keys = sorted(set(known_secrets.known_secrets()) | supplied | set(_inline_credentials(cfg)), key=len, reverse=True)

    def scrub(text):
        text = str(text or "")
        if len(text) > MAX_DETAIL:
            return "<details too long>"
        for key in keys:
            if key:
                text = text.replace(key, "<key>")
        if terms and text:
            text = _redact_cv(text, terms)
        return errlog.scrub(text, by_value=False)

    return scrub
