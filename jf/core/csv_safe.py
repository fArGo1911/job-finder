"""Adverts are hostile input (SAFETY queue 5; OWASP "CSV Injection"): a CSV file Job Finder writes holds advert titles, employers and text that
anyone who posts an advert controls. A cell that starts with = + - @ (or a tab or carriage return) is run as a formula when the file is opened in
Excel or LibreOffice (=HYPERLINK(...), =WEBSERVICE(...), DDE), so every text cell that starts with one of them is written with a leading
apostrophe, as OWASP advises; the spreadsheet then shows the text and runs nothing. Numbers Job Finder itself computed (the match score) stay
numbers. Every csv writer in jf/ goes through writer() (tests/test_csv_injection.py holds the whole family to it), and Job Finder's own readers
of those files take the apostrophe off again (dict_reader()), so a title read back is the advert's own title.
Kind: own code. Borrowed: the rule from OWASP's CSV Injection page (the OWASP page on CSV Injection)."""
import csv

DANGER = ("=", "+", "-", "@", "\t", "\r")
_BACK = DANGER + ("\n",)          # a carriage return read without newline="" comes back as a line feed


def cell(v):
    """The value as it is safe to write: a text that a spreadsheet would run gets a leading apostrophe; numbers and other text are unchanged."""
    if isinstance(v, str) and v.startswith(DANGER):
        return "'" + v
    return v


def uncell(v):
    """The value as it was before cell(): the apostrophe cell() added is taken off (a text that really began with an apostrophe is left)."""
    if isinstance(v, str) and len(v) > 1 and v[0] == "'" and v[1:].startswith(_BACK):
        return v[1:]
    return v


class _Writer:
    def __init__(self, w):
        self._w = w

    def writerow(self, row):
        return self._w.writerow([cell(v) for v in row])

    def writerows(self, rows):
        for r in rows:
            self.writerow(r)


def writer(f, **kw):
    """csv.writer(f) whose every text cell goes through cell()."""
    return _Writer(csv.writer(f, **kw))


def dict_reader(f, **kw):
    """csv.DictReader(f) for a file Job Finder wrote (open it with newline=""): each value goes through uncell()."""
    for row in csv.DictReader(f, **kw):
        yield {k: uncell(v) for k, v in row.items()}
