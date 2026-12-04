"""The Employers page (S25): one prefix, answered by jf/employers_api.py. (R.2 M6b: the route main added to the dashboard server.)"""
from jf import employers_api


def employers(h, p, b, ctx):
    code, out = employers_api.handle(p[len("/api/employers/"):], b)
    return h.reply(code, out)


ROUTES = {}
PREFIXES = {"/api/employers/": employers}
