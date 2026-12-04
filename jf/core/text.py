"""Text helpers (R.2 M2). Standard library only."""


def unaccent(s):
    """'Täby' -> 'Taby', 'Södertälje' -> 'Sodertalje', 'Malmö' -> 'Malmo'."""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c))


def _other_letter(c):
    """A letter of another script than Latin: Greek, Cyrillic, Armenian, Hebrew, Arabic, CJK and the rest. Latin-1 signs that count as letters
    (ª º µ), modifier letters (ʻ ʼ ˆ), letter-like symbols (ℓ) and the styled mathematical letters some titles are written in are not."""
    import unicodedata
    if not c.isalpha() or ord(c) < 0x250 or unicodedata.category(c) == "Lm" or 0x2100 <= ord(c) <= 0x214F or 0x1D400 <= ord(c) <= 0x1D7FF:
        return False
    return "LATIN" not in unicodedata.name(c, "")


def other_script(s):
    """True when the text holds a word written in another script: two letters of another script in a row. A single look-alike letter inside
    a Latin word (a Cyrillic 'а' in 'mаnager') does not count, so such a title keeps the key it always had."""
    s = str(s or "")
    return any(_other_letter(a) and _other_letter(b) for a, b in zip(s, s[1:]))


def key_text(s, sep="", wide=None):
    """The letters and digits of a lower-case text for a matching key (language step 0, MAIN4, 30 Nov 2026). A text in Latin letters keeps
    the key it always had (a-z, 0-9, å, ä, ö; every other run of characters becomes sep), so no saved key changes. A text with a word in
    another script (Greek, Cyrillic, ...) keeps every letter and digit of every script, case-folded and without accents (a Greek title in
    capitals drops its accents), so it no longer reduces to nothing and two different jobs in Greek no longer share a key. wide forces
    either form, so that two texts compared with each other are read the same way (an excluded 'Café Nero' against 'Café Nero Ελλάς').
    Step 1 replaces this with one shared text key."""
    import re
    import unicodedata
    s = str(s or "")
    if other_script(s) if wide is None else wide:
        t = unicodedata.normalize("NFD", s.casefold())
        t = unicodedata.normalize("NFC", "".join(c for c in t if not unicodedata.combining(c)))
        return re.sub(r"[\W_]+", sep, t)
    return re.sub(r"[^a-z0-9åäö]+", sep, s)


def decode_text(raw):
    """Bytes of a text file the person made -> str. A BOM decides (UTF-8, UTF-16); else strict UTF-8; else Windows-1252, which is what Notepad's "ANSI" and old Word save, so a Swedish CV saved that way keeps its a-ring, a-umlaut and o-umlaut instead of becoming replacement marks."""
    raw = bytes(raw or b"")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def read_text_file(path):
    """decode_text of a file on disk."""
    from pathlib import Path
    return decode_text(Path(path).read_bytes())
