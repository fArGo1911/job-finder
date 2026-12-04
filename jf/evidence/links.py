"""evidence/links.json: per saved job, its requirements and which of the person's statements the PERSON said cover them (P5.2; DATA-MODELS section 2).
{"schema":1,"jobs":{"<job key>":{"requirements":[{"id":"rq_1","text","must","theme"}],"matches":{"rq_1":{"statements":["st_.."],"verdict":"covered|partly|gap|not_relevant","by":"user|auto"}}}}}
Only what the person did is stored (by "user": Add it, or Use the existing one); what Job Finder works out itself is computed by jf/evidence/fit.py every time and never
written, so it can never go stale or claim something nobody confirmed. BUILT: a small user-owned JSON file in the shape the data model fixes."""
import json
from pathlib import Path

from jf.core import paths
from jf.core import safefile

SCHEMA = 1
VERDICTS = ("covered", "partly", "gap", "not_relevant")
BY = ("user", "auto")


def links_file():
    return paths.P("evidence", "links.json")


class LinksError(ValueError):
    pass


class Links:
    def __init__(self, path=None):
        self.path = Path(path) if path else links_file()
        self.read_only = False
        self.data = {"schema": SCHEMA, "jobs": {}}
        existed = self.path.exists()
        data, ok = safefile.read_json(self.path, lambda d: not isinstance(d, dict) or not isinstance(d.get("jobs", {}), dict))
        if not ok:
            self.read_only = True
        elif data:
            if isinstance(data.get("schema"), int) and data["schema"] > SCHEMA:
                self.read_only = True
            data.setdefault("jobs", {})
            data.setdefault("schema", SCHEMA)
            self.data = data
        self.set_aside = existed and data is None and ok

    def _job(self, key, create=False):
        jobs = self.data["jobs"]
        if key not in jobs and create:
            jobs[key] = {"requirements": [], "matches": {}}
        job = jobs.get(key)
        if job is not None:
            job.setdefault("requirements", [])
            job.setdefault("matches", {})
        return job

    def save(self):
        if self.read_only:
            raise LinksError("This file was saved by a newer Job Finder. You can read it, not change it.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        safefile.write_atomic(self.path, json.dumps(self.data, indent=1, ensure_ascii=False))

    def requirements(self, key):
        job = self._job(key)
        return list(job["requirements"]) if job else []

    def matches(self, key):
        job = self._job(key)
        return dict(job["matches"]) if job else {}

    def set_requirements(self, key, reqs):
        """Remember the job's requirements ([{text, must, theme}]); a requirement with the same words keeps its id and any match the person made.
        -> the list with ids."""
        job = self._job(key, create=True)
        old = {r["text"].strip().lower(): r["id"] for r in job["requirements"]}
        used = set(old.values())
        n, out = 0, []
        for r in reqs:
            text = str(r.get("text") or "").strip()
            if not text:
                continue
            rid = old.get(text.lower())
            if not rid:
                while f"rq_{n + 1}" in used:
                    n += 1
                n += 1
                rid = f"rq_{n}"
                used.add(rid)
            out.append({"id": rid, "text": text, "must": bool(r.get("must")), "theme": r.get("theme") or ""})
        job["requirements"] = out
        job["matches"] = {k: v for k, v in job["matches"].items() if k in {r["id"] for r in out}}
        self.save()
        return list(out)

    def set_match(self, key, rid, statements, verdict="covered", by="user"):
        if verdict not in VERDICTS or by not in BY:
            raise LinksError("Unknown verdict or source.")
        job = self._job(key)
        if not job or rid not in {r["id"] for r in job["requirements"]}:
            raise LinksError("That requirement is not on this job.")
        cur = job["matches"].get(rid, {})
        ids = list(dict.fromkeys(list(cur.get("statements", [])) + list(statements)))
        job["matches"][rid] = {"statements": ids, "verdict": verdict, "by": by}
        self.save()

    def drop_dangling(self, known_statement_ids):
        """A match pointing at a statement that no longer exists is dropped on the next save. -> the list of (job, requirement, statement) dropped."""
        gone = []
        for key, job in self.data["jobs"].items():
            for rid, m in list(job.get("matches", {}).items()):
                keep = [s for s in m.get("statements", []) if s in known_statement_ids]
                gone += [(key, rid, s) for s in m.get("statements", []) if s not in known_statement_ids]
                if keep:
                    m["statements"] = keep
                else:
                    del job["matches"][rid]
        if gone:
            self.save()
        return gone
