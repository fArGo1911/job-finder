"""Setup wizard: the step state machine and its wording lookup (stage D). Pure logic: no page, no network, no disk writes.
The page code (wired later, 'GO D-PAGES') asks this module what to show and tells it what happened.

State is a plain dict so the page can keep it: {"order": [...ids], "at": id, "status": {id: "done"|"skipped"}, "results": {id: {...}}}.
Rules (owner, 17 Nov 2026): one task per step; progress "Step n of 8"; Back always; only optional steps can be skipped; every
step can be re-run; running the wizard again on a filled profile changes nothing until the user presses a step's own button.
All wording lives in packs/wizard_copy.json."""
import copy
import json
import os

COPY_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "packs", "wizard_copy.json")
_COPY = None


def load_copy(path=None):
    global _COPY
    if path is None and _COPY is not None:
        return _COPY
    with open(path or COPY_FILE, encoding="utf-8") as f:
        data = json.load(f)
    if path is None:
        _COPY = data
    return data


def _steps(c=None):
    return (c or load_copy())["steps"]


def step_ids(c=None):
    """Every step, in order. The one place that says which steps there are (the copy file's order); setup_api and the page read it from here."""
    return [s["id"] for s in _steps(c)]


def step_copy(step_id, c=None):
    """The copy of one step, found by its id (never by its place in the list: a new step shifts the places)."""
    return _step(step_id, c)


def required_ids(c=None):
    """The steps that must be done to finish the wizard; the optional ones (mail, LinkedIn) can be skipped."""
    return [s["id"] for s in _steps(c) if not s["optional"]]


def welcome_time(c=None):
    """The welcome page's length line, with the question and step counts taken from the steps, never typed into the wording."""
    c = c or load_copy()
    required = len(required_ids(c))
    return c["welcome"]["time"].format(questions=required - 1, n=required, total=len(step_ids(c)))      # the free path: its first search is step n of every step on it, optional ones included


def _step(step_id, c=None):
    for s in _steps(c):
        if s["id"] == step_id:
            return s
    raise KeyError(step_id)


def new_state(c=None):
    order = [s["id"] for s in _steps(c)]
    return {"order": order, "at": order[0], "status": {}, "results": {}}


def progress(state, c=None):
    """-> {n, total, text, percent} for the progress line and bar."""
    ids = step_ids(c)                         # "Step n of N" counts every step, optional ones included (owner, 30 Nov 2026); the page's own list is jf/setup_steps.path_ids
    total = len(ids)
    if state["at"] not in ids:
        return {"n": None, "total": total, "text": "", "percent": 100}
    i = ids.index(state["at"])
    text = (c or load_copy())["common"]["progress"].format(n=i + 1, total=total)
    return {"n": i + 1, "total": total, "text": text, "percent": round(100 * i / total)}


def view(state, c=None):
    """Everything the page needs to draw the current step."""
    s = _step(state["at"], c)
    i = state["order"].index(state["at"])
    return {"id": s["id"], "title": s["title"], "task": s["task"], "explain": s["explain"], "privacy": s["privacy"],
            "button": s["button"], "optional": s["optional"], "can_skip": s["optional"], "can_back": i > 0,
            "status": state["status"].get(s["id"], ""), "progress": progress(state, c)}


def _go(state, step_id):
    new = copy.deepcopy(state)
    new["at"] = step_id
    return new


def complete(state, result=None):
    """The step's own button worked: mark done, keep what it found, move on (the last step stays put)."""
    new = copy.deepcopy(state)
    sid = new["at"]
    new["status"][sid] = "done"
    if result is not None:
        new["results"][sid] = result
    i = new["order"].index(sid)
    if i + 1 < len(new["order"]):
        new["at"] = new["order"][i + 1]
    return new


def skip(state, c=None):
    """Only optional steps may be skipped; a required one raises (the page never shows Skip for it)."""
    sid = state["at"]
    if not _step(sid, c)["optional"]:
        raise ValueError(f"step '{sid}' cannot be skipped")
    new = copy.deepcopy(state)
    new["status"][sid] = "skipped"
    i = new["order"].index(sid)
    if i + 1 < len(new["order"]):
        new["at"] = new["order"][i + 1]
    return new


def back(state):
    i = state["order"].index(state["at"])
    return _go(state, state["order"][max(0, i - 1)])


def goto(state, step_id):
    """Re-run any step (from Settings). Changes only the position, never a result."""
    if step_id not in state["order"]:
        raise KeyError(step_id)
    return _go(state, step_id)


def failure(step_id, code, c=None, **fill):
    """-> {message, button} with placeholders filled. Unknown codes give a generic message, never a traceback."""
    s = _step(step_id, c)
    f = (s.get("failures") or {}).get(code)
    if not f:
        return {"message": "This step did not work. Press Try again; if it keeps happening, use Copy details under More.",
                "button": "Try again"}
    return {"message": _fill(f["message"], fill), "button": _fill(f["button"], fill)}


def _fill(text, values):
    for k, v in values.items():
        text = text.replace("{" + k + "}", str(v))
    return text


def finished(state):
    required = [s["id"] for s in _steps() if not s["optional"]]
    return all(state["status"].get(r) == "done" for r in required)
