"""The setup wizard's LinkedIn contacts step (owner order, 30 Nov 2026): the person drops LinkedIn's own data export (a .zip or the Connections .csv)
and Job Finder reads it with the parser it already has (jf/tracker/contacts.py). Nothing new is read: from a .zip ONLY Connections.csv is taken, the
rest of the archive is never opened; nothing is sent anywhere; e-mail addresses are ignored.

Routes (added to jf.setup_api.ROUTES):
  contacts/import {name, data (base64)} -> {ok, count, recruiters} or {ok: false, code, message, button}
  contacts/skip   {}                    -> {ok}  (the person chose to go on without it; Health keeps a visible reminder)
  contacts/get    {}                    -> {ok, count, recruiters, skipped, file, date, outside}
  contacts/card   {}                    -> {ok, words, steps, ...contacts/get}: the Settings card's words (the wizard step's own words) and the steps "Run setup again" offers
  contacts/remove {}                    -> {ok, count, outside}  (the file is set aside, not deleted; contacts/undo puts it back)
  contacts/undo   {}                    -> {ok, count}
The same routes and words serve the wizard step and Settings > Your data.
The file is kept as linkedin_import/Connections.csv in THIS profile's folder, one of the places jf.tracker.contacts already reads. Words come from
packs/wizard_copy.json (step 'contacts', failures)."""
import base64
import io
import json
import zipfile
from datetime import datetime
from pathlib import Path

from jf.core import errlog, paths

MAX_UPLOAD_BYTES = 25 * 1024 * 1024         # the small 'Connections' download is well under 1 MB; a Complete export can be hundreds of MB and is refused plainly
MAX_CSV_BYTES = 50 * 1024 * 1024            # the same cap the reader applies to Connections.csv inside an archive


def _setup():
    from jf import setup_api          # imported when used: setup_api imports this module for its routes
    return setup_api


def _target():
    return paths.P("linkedin_import") / "Connections.csv"


def _csv_bytes(name, raw):
    """-> (bytes of the Connections csv, '') or (None, failure code)."""
    ext = ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""
    if ext == ".csv":
        return raw, ""
    if ext != ".zip":
        return None, "wrong_type"
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            member = next((n for n in z.namelist() if n.rsplit("/", 1)[-1].lower() == "connections.csv"), None)
            if member is None:
                return None, "no_connections"
            if z.getinfo(member).file_size > MAX_CSV_BYTES:
                return None, "too_big"
            return z.read(member), ""
    except (zipfile.BadZipFile, OSError, RuntimeError):
        return None, "unreadable"


def _summary(people):
    """{count, recruiters}. The recruiter count comes from jf.tracker.recruiter_pick (the one place that decides who is a recruiter, six languages, the
    person's own corrections) once it is on main; until then the reader's own flag is used. One function, no second rule here."""
    try:
        from jf.tracker import recruiter_pick
        c = recruiter_pick.summary(people=people)["counts"]
        return {"count": int(c["total"]), "recruiters": int(c["recruiters"])}
    except ImportError:
        return {"count": len(people), "recruiters": sum(1 for p in people if p.get("recruiter"))}


def current():
    """The contacts the reader finds now (the same answer the dashboard gets): ([people], name of the file)."""
    from jf.tracker import contacts
    return contacts.load()


def _import(b, svc):
    sa = _setup()
    name = str(b.get("name") or "")
    try:
        raw = base64.b64decode(str(b.get("data") or ""), validate=False)
    except ValueError:
        raw = b""
    if not raw:
        return sa.fail("contacts", "no_file")
    if len(raw) > MAX_UPLOAD_BYTES:
        return sa.fail("contacts", "too_big")
    data, code = _csv_bytes(name, raw)
    if data is None:
        return sa.fail("contacts", code)
    from jf.tracker import contacts
    target = _target()
    tmp = target.with_name("Connections.new.csv")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(data)
        people, _ = contacts.load([tmp])
        if not people:                                   # not a connections list (no 'First Name' header, or no names): nothing is kept
            tmp.unlink()
            return sa.fail("contacts", "unreadable")
        tmp.replace(target)
        if _held().exists():
            _held().unlink()
    except OSError as e:
        errlog.warn("contacts_wizard._import", e, "The LinkedIn file was not kept.")
        try:
            tmp.unlink()
        except OSError:
            pass
        return sa.fail("contacts", "unreadable")

    def clear_skip(st):
        sk = st.get("skipped") if isinstance(st.get("skipped"), dict) else {}
        sk.pop("contacts", None)
        st["skipped"] = sk
    st = sa.load_state()
    clear_skip(st)
    sa.save_state(st)
    return dict(_summary(people), ok=True)


def _skip(b, svc):
    sa = _setup()
    st = sa.load_state()
    sk = st.get("skipped") if isinstance(st.get("skipped"), dict) else {}
    sk["contacts"] = datetime.now().isoformat(timespec="seconds")
    st["skipped"] = sk
    sa.save_state(st)
    return {"ok": True}


def skipped():
    sk = _setup().load_state().get("skipped")
    return bool(isinstance(sk, dict) and sk.get("contacts"))


def _held():
    return paths.P("linkedin_import") / "removed-Connections.csv"       # not matched by the reader's file patterns, so a removed file is not read


def _state():
    """What Settings shows: how many contacts, the date of the file, and whether the reader still finds contacts somewhere this card did not put them."""
    people, name = current()
    mine = _target()
    date = datetime.fromtimestamp(mine.stat().st_mtime).strftime("%Y-%m-%d") if mine.is_file() else ""
    return dict(_summary(people), skipped=skipped(), file=name, date=date, outside=bool(people) and not mine.is_file(), can_undo=_held().is_file())


def _get(b, svc):
    return dict(_state(), ok=True)


def _localised():
    sa = _setup()
    return sa._copy_in_profile_language(json.loads(json.dumps(sa.wizard.load_copy())))


def _card(b, svc):
    sa = _setup()
    cp = _localised()
    step = next(s for s in cp["steps"] if s["id"] == "contacts")
    words = dict(cp["settings"]["contacts"], **{k: step[k] for k in ("button", "failures", "lost_title", "lost", "explain", "privacy")})
    steps = [{"id": i, "title": next(s for s in cp["steps"] if s["id"] == i)["title"]} for i in sa.START_PATHS[sa.start_path()]]
    return dict(_state(), ok=True, words=words, steps=steps, run_again=cp["settings"]["run_again"])


def _remove(b, svc):
    mine = _target()
    if mine.is_file():
        try:
            held = _held()
            if held.exists():
                held.unlink()
            mine.replace(held)
        except OSError as e:
            errlog.warn("contacts_wizard._remove", e, "Your contacts were not removed.")
            return _setup().fail("contacts", "unreadable")
    return dict(_state(), ok=True)


def _undo(b, svc):
    held, mine = _held(), _target()
    if not held.is_file() or mine.exists():          # nothing to put back, or a newer file was added since: never overwrite it
        return dict(_state(), ok=False, code="nothing_to_undo", message=_localised()["settings"]["contacts"]["nothing_to_undo"], button="OK")
    held.replace(mine)
    return dict(_state(), ok=True)


ROUTES = {"contacts/import": _import, "contacts/skip": _skip, "contacts/get": _get, "contacts/card": _card, "contacts/remove": _remove, "contacts/undo": _undo}
