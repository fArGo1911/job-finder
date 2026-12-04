"""The lowest pay a person accepts (Seat 39, owner: a wrong salary decides a no).

Saved in config.json as looking.pay_floor = {"amount": int, "currency": "XXX", "period": "year"|"month"|"hour"}; absent = no
floor. looking.salary (free text from the Looking for page) stays as the person typed it and is not read here.

Rule: a STATED pay below the floor may hide an advert; an advert with no stated pay, no stated currency, or another
currency is never hidden for pay (no exchange rates: never hide on a guess). Generic for any user and any currency.
The setter is the one place that writes the floor (Settings and the setup wizard both call it); the advert side
(reading the pay an advert states) belongs to the matcher, which calls below().
"""
import copy
import re

PERIODS = {"year": 1, "month": 12, "hour": 1950}      # 1,950 = 37.5 h x 52 weeks: a common full-time year


def _norm(amount, currency, per):
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount <= 0:
        raise ValueError("pay floor amount must be a positive number")
    cur = str(currency or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", cur):
        raise ValueError("pay floor currency must be a three-letter code")
    if per not in PERIODS:
        raise ValueError("pay floor period must be year, month or hour")
    return {"amount": int(round(amount)), "currency": cur, "period": per}


def set_floor(cfg, amount, currency="", per="year"):
    """A copy of cfg with looking.pay_floor set (or removed when amount is None). Other looking answers are kept."""
    new = copy.deepcopy(cfg or {})
    lk = dict(new.get("looking") or {})
    if amount is None:
        lk.pop("pay_floor", None)
    else:
        lk["pay_floor"] = _norm(amount, currency, per)
    new["looking"] = lk
    return new


def floor(cfg):
    """The saved floor, or None. A damaged entry counts as no floor (it never hides anything)."""
    f = ((cfg or {}).get("looking") or {}).get("pay_floor")
    if not isinstance(f, dict):
        return None
    try:
        return _norm(f.get("amount"), f.get("currency"), f.get("period", "year"))
    except ValueError:
        return None


def below(amount, currency, per, cfg):
    """True only when the advert STATES a pay, in the floor's currency, that is below the floor once both are a year."""
    f = floor(cfg)
    if not f or isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount <= 0:
        return False
    if str(currency or "").strip().upper() != f["currency"] or per not in PERIODS:
        return False
    return amount * PERIODS[per] < f["amount"] * PERIODS[f["period"]]
