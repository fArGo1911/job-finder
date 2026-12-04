"""An example Job Finder plugin. It uses no network: it returns two invented adverts, so it can be listed, run and checked anywhere.

The employers, places and web addresses below are made up (".example" is a name reserved for examples and never belongs to a real site).
Replace ADVERTS with a real lookup in your own plugin and keep the shape of each advert."""

NAME = "Example plugin"
MARKETS = ["gb", "ie"]

FULL_TEXT = ("This is the whole advert text, not a search snippet. The role covers {what}. You will work with a small team, keep clear "
             "records and report to the team lead each week. Hours are agreed with the team. Training is given on the first day, and "
             "someone will be on hand to answer questions during the first month. To apply, use the link given with this advert.")

ADVERTS = [
    {"title": "Example Assistant", "hiringOrganization": "Sample Works Ltd", "jobLocation": "Exampleton",
     "url": "https://jobs.sample-board.example/adverts/1001", "datePosted": "2026-11-20", "identifier": "sample-1001",
     "source": "Sample Board", "description": FULL_TEXT.format(what="day-to-day support for the office"),
     "employmentType": "FULL_TIME", "addressCountry": "GB", "inLanguage": "en"},
    {"title": "Example Coordinator", "hiringOrganization": "Placeholder Trading Co", "jobLocation": "Sampleford",
     "url": "https://jobs.sample-board.example/adverts/1002", "datePosted": "2026-11-22", "identifier": "sample-1002",
     "source": "Sample Board", "description": FULL_TEXT.format(what="organising the team's week and its supplies"),
     "employmentType": "PART_TIME", "addressCountry": "IE", "inLanguage": "en"},
]


def search(query, location, country, posted_within_days, max_items):
    """Return a list of adverts, at most max_items. A real plugin would use the five values to ask its site; this one ignores them."""
    return [dict(a) for a in ADVERTS[:max_items or len(ADVERTS)]]
