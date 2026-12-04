"""The score breakdown on a job card (BM.7, S74): one prefix, answered by jf/job_api.py."""
from jf import job_api


def job(h, p, b, ctx):
    code, out = job_api.handle(p[len("/api/job/"):], b)
    return h.reply(code, out)


ROUTES = {}
PREFIXES = {"/api/job/": job}
