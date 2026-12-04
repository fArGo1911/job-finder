"""'Add a firm' on the Recruiters tab (W62): one prefix, answered by jf/recruiters_api.py."""
from jf import recruiters_api


def recruiters(h, p, b, ctx):
    code, out = recruiters_api.handle(p[len("/api/recruiters/"):], b)
    return h.reply(code, out)


ROUTES = {}
PREFIXES = {"/api/recruiters/": recruiters}
