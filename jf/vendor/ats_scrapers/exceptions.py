# Source: https://github.com/kalil0321/ats-scrapers/blob/2dbcf9a51c633057113bc2fb4b3a704dc69ede45/src/ats_scrapers/exceptions.py @ 2dbcf9a51c (18 Nov 2026)
# Licence: MIT
# Copyright: Copyright (c) 2026 Kalil Bouzigues
# Changed: nothing
"""Exception hierarchy for ats-scrapers."""


class ATSScrapersError(Exception):
    """Base class for all ats-scrapers errors."""


class ManifestError(ATSScrapersError):
    """Raised when the dataset manifest cannot be fetched or parsed."""


class StorageError(ATSScrapersError):
    """Raised when reading from or writing to remote storage fails."""


class ScraperError(ATSScrapersError):
    """Raised when an ATS scraper fails to fetch or parse jobs."""


class CompanyNotFoundError(ScraperError):
    """Raised when a company is not present on the requested ATS."""
