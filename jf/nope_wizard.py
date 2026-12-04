"""The setup wizard's step "What decides a no for you" (owner YES, 30 Nov 2026): the lowest level the person would take, the least pay, industries they do
not want, and companies they never want to see. There is no new store. Every answer goes where the program (and the matcher's owners, CV7 and ON06) read it:
  level      config looking.level (a level id from the starter levels) and looking.seniority (its words): the matcher's own level
  pay        config looking.pay_floor = {amount: whole number, currency: three letters, period: year | month | hour}; absent = no floor. An advert that
             STATES a lower pay in the same currency is hidden; an advert with no stated pay, or in another currency, is kept (no exchange rates).
             looking.salary (old free text) is left as it is and never written here.
  industries config looking.industries_no (a list of names the person does NOT want). Never looking.industries: that one means "open to" (evidence/bias.py).
  companies  employers.json 'excluded', one name at a time through jf.web.server.hide_employer (left out from the next search)
The save goes through the same door as Settings > What I'm looking for (jf.web.server.looking_call) for the level, and sends the person's roles and
deal-breakers back unchanged, so this step never rewrites target_roles or excluded_titles. The pay floor and industries_no are written by a second
config save of this module (ON06's jf.pay_floor.set_floor will replace the pay write when it lands).
Routes (added to jf.setup_api.ROUTES):
  nope/get  {}                                                  -> {ok, level, levels, pay_floor, industries, companies, default_currency}
  nope/save {level, amount, currency, period, industries, companies} -> {ok} or {ok: false, code, message, button}
Skipping is the wizard's own wizard/skip {step: "nope"}. Words come from packs/wizard_copy.json (step 'nope')."""
import json
import re

from jf.core import errlog, paths

MAX_ITEMS = 40
MAX_LEN = 80
PERIODS = ("year", "month", "hour")


def _setup():
    from jf import setup_api          # imported when used: setup_api imports this module for its routes
    return setup_api


def _server():
    from jf.web import server         # the same door Settings uses; web layer only
    return server


def _names(value):
    """A list (or comma-separated text) -> clean names, no blanks, no repeats (case ignored), a sane length."""
    items = value if isinstance(value, list) else re.split(r"[,\n;]", str(value or ""))
    out, seen = [], set()
    for it in items:
        n = re.sub(r"\s+", " ", str(it)).strip()[:MAX_LEN]
        if n and n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return out[:MAX_ITEMS]


def _amount(raw):
    """Numbers are read generously (design rule 23.2): '90k', '90 000', '90,000', '£90,000', 'kr 90.000' -> 90000. None when it is not a number."""
    s = re.sub(r"[\s '_]", "", str(raw if raw is not None else "")).lower()
    s = re.sub(r"^(?:[£€$¥]|kr|sek|eur|gbp|usd)+|(?:[£€$¥]|kr|sek|eur|gbp|usd)+$", "", s)
    mult = 1000 if s.endswith("k") else 1
    s = s[:-1] if mult == 1000 else s
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", s):          # 90,000 and 90.000 are thousands separators
        s = re.sub(r"[.,]", "", s)
    else:
        s = s.replace(",", ".")
    try:
        return int(round(float(s) * mult))
    except ValueError:
        return None


def _floor(b):
    """-> (pay_floor dict or None, ok). No amount = no floor (None, True). An amount needs a three-letter currency and a known period, else (None, False)."""
    if not str(b.get("amount") if b.get("amount") is not None else "").strip():
        return None, True
    amount = _amount(b.get("amount"))
    if amount is None:
        return None, False
    currency = str(b.get("currency") or "").strip().upper()
    period = str(b.get("period") or "").strip().lower()
    if amount <= 0 or not re.fullmatch(r"[A-Z]{3}", currency) or period not in PERIODS:
        return None, False
    return {"amount": amount, "currency": currency, "period": period}, True


def _excluded():
    f = paths.P("employers.json")
    try:
        data = json.loads(f.read_text(encoding="utf-8-sig")) if f.is_file() else {}
    except (OSError, ValueError) as e:
        errlog.warn("nope_wizard._excluded", e, "No companies are shown as left out.")
        return []
    return [e for e in (data.get("excluded") or []) if isinstance(e, str) and e.strip()]


def _default_currency(svc):
    """The main currency of the first saved place's country (design rule 22.3): shown in the Currency box until the person has chosen one."""
    try:
        from jf import currency_default
        first = next(iter(svc.control().places_api("list", {}).get("places") or []), None) or {}
        return currency_default.for_country(first.get("country"))
    except Exception as e:      # noqa: BLE001  (no places yet or an unreadable list: the box stays empty)
        errlog.warn("nope_wizard._default_currency", e, "The currency box stayed empty.")
        return ""


def _get(b, svc):
    sa = _setup()
    looking = (sa._cfg(svc).get("looking") or {})
    said = sa._copy_in_profile_language(json.loads(json.dumps(sa.wizard.load_copy())))      # the level names in the profile's language, as the looking-for step shows them
    levels = [{"id": l["id"], "label": l["label"]} for l in next(s for s in said["steps"] if s["id"] == "looking_for")["levels"]]
    level = str(looking.get("level") or "")
    pf =looking.get("pay_floor") if isinstance(looking.get("pay_floor"), dict) else {}
    return {"ok": True, "level": level if level in {l["id"] for l in levels} else "", "levels": levels,
            "pay_floor": {"amount": pf.get("amount"), "currency": str(pf.get("currency") or ""), "period": str(pf.get("period") or "")} if pf.get("amount") else None,
            "industries": [str(x) for x in (looking.get("industries_no") or [])], "companies": _excluded(), "default_currency": _default_currency(svc)}


def _save(b, svc):
    sa, srv = _setup(), _server()
    sa._cfg(svc)                                                        # a profile with no config yet gets its defaults first
    floor, ok = _floor(b)
    if not ok:
        return sa.fail("nope", "pay")
    answers = srv.looking_call("get", {})["answers"]                    # the person's roles and deal-breakers, sent back unchanged
    levels = {l["id"] for l in sa._starter()["levels"]}
    level = str(b.get("level") or "")
    answers["level"] = level if level in levels else ""                 # an unknown level is "not chosen", never Senior
    industries = _names(b.get("industries"))
    try:
        srv.looking_call("save", {"answers": answers})

        def mut(c):
            lk = dict(c.get("looking") or {})
            lk["industries_no"] = industries
            if floor:
                lk["pay_floor"] = floor
            else:
                lk.pop("pay_floor", None)
            c["looking"] = lk
        sa._save(svc, mut)
        wanted = _names(b.get("companies"))
        have = {e.lower() for e in _excluded()}
        for name in wanted:
            if name.lower() not in have:
                srv.hide_employer(name, True)
    except (OSError, ValueError) as e:
        errlog.warn("nope_wizard._save", e, "The answers were not saved.")
        return sa.fail("nope", "unreadable")
    return {"ok": True}


ROUTES = {"nope/get": _get, "nope/save": _save}
