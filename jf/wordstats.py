"""Word statistics of one search (scoring step S4): how specific is a word, measured on the adverts being scored, not from a list of words per profession.
weight(word) = min(1, ln(N / adverts that contain the word) / ln(SPECIFIC_AT)): a word in every advert weighs 0 (manager, team, budget), a word in one advert in
SPECIFIC_AT or fewer weighs 1. The generic words in packs/role_words.json never count. Under PRIOR_BELOW adverts every other word weighs 1. The snapshot is saved with the results of the
search, so scoring a stored search again gives the same numbers. Pure; nothing is read except the pack."""
import math
from collections import Counter

from . import cvprofile

FIT = {"specific_at": 20, "prior_below": 50, "common_share": 1 / 3}


def _prior():
    from . import matching
    return frozenset(cvprofile.norm(w) for w in matching._role_words_pack()["generic_words"])


class WordStats:
    def __init__(self, n=0, df=None, prior_only=True):
        self.n, self.df, self.prior_only = int(n), dict(df or {}), bool(prior_only)
        self._prior = None

    @classmethod
    def from_vacancies(cls, vacancies):
        """Counts, per word, the adverts (title and description) that contain it."""
        df, n = Counter(), 0
        for v in vacancies or ():
            text = " ".join(str((v or {}).get(k) or "") for k in ("title", "description"))
            words = {cvprofile.norm(w) for w in cvprofile._tokens(text, 3)}
            if words:
                n += 1
                df.update(words)
        return cls(n, df, n < FIT["prior_below"])

    @classmethod
    def from_snapshot(cls, d):
        try:
            n, df = int(d["n"]), d["df"]
            if not isinstance(df, dict) or n < 1 or d.get("prior_only") not in (True, False):
                return cls()
            return cls(n, {str(k): int(v) for k, v in df.items()}, d["prior_only"])
        except (TypeError, KeyError, ValueError):
            return cls()

    def snapshot(self):
        return {"n": self.n, "df": dict(self.df), "prior_only": self.prior_only}

    def weight(self, word):
        k = cvprofile.norm(word)
        if self._prior is None:
            self._prior = _prior()
        if k in self._prior:
            return 0.0
        if self.prior_only:
            return 1.0
        d = self.df.get(k, 0)
        if d <= 0:
            return 1.0
        if d > self.n * FIT["common_share"]:                       # M17-04: a word in more than a third of the batch is never a field word, whatever the batch
            return 0.0
        return round(max(0.0, min(1.0, math.log(self.n / d) / math.log(FIT["specific_at"]))), 4)
