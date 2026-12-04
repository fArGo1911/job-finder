"""The labelling round, "Teach Job Finder" (jf/label_round.py): POST /api/labels/<state|press|undo>. The cards are the adverts of the last
search (last_results.json); the page draws each from its own copy of the job by key. Only owner_labels.json is written, on press and Undo;
opening the round (state) only reads, and a damaged file is reported, not moved."""
from jf import advert_store, label_round as lr
from jf.web import server as S


def _jobs():
    try:
        return advert_store.last_jobs()             # the one reader of the last search (store first, then the file)
    except (OSError, ValueError):
        return []


def _state(jobs, labels):
    mine = lr.this_round(jobs, labels)          # the count, the limit and Undo are about this search's adverts only
    return {"ok": True, "counts": lr.counts(mine), "target": lr.TARGET, "least": lr.LEAST, "most": lr.MOST, "queue": lr.queue(jobs, labels)[:lr.MOST],
            "last": labels[-1]["key"] if labels and mine and labels[-1]["key"] == mine[-1]["key"] else ""}


def labels(h, p, b, ctx):
    action = p.rsplit("/", 1)[1]
    b = b if isinstance(b, dict) else {}
    try:
        with S._WRITE_LOCK:
            jobs = _jobs()
            if action == "state":
                return h.reply(200, _state(jobs, lr.load(look_only=True)["labels"]))
            if action == "press":
                key = str(b.get("key") or "")
                job = next((j for j in jobs if j.get("key") == key), None)
                return h.reply(200, _state(jobs, lr.press(key, b.get("answer"), b.get("reason") or "", b.get("reason_code") or "", job)))
            if action == "undo":
                key, labs = lr.undo({j.get("key") for j in jobs})
                return h.reply(200, dict(_state(jobs, labs), undone=key or ""))
    except lr.Damaged as e:
        return h.reply(200, {"ok": False, "error": "damaged: " + str(e), "unreadable": True})
    except KeyError:
        return h.reply(200, {"ok": False, "error": "gone"})
    except ValueError as e:
        return h.reply(400, {"ok": False, "error": str(e)})
    except OSError as e:
        return h.reply(500, {"ok": False, "error": str(e), "unreadable": True})
    return h.reply(404, {"error": "not found"})


ROUTES = {}
PREFIXES = {"/api/labels/": labels}
