"""The dashboard server's POST routes, one module per area (R.2 M6b). Each module has ROUTES {path: handler} and PREFIXES {prefix: handler};
a handler is f(h, p, b, ctx): h the request handler (h.reply), p the path, b the JSON body, ctx the server's runner, stop and client_errors.
Handlers read the server module at call time (S.name), so a test that patches jf.web.server.name still lands."""
from jf.web.api import employers, experience, follow, health, job, labels, made, profile, recruiters, reports, run, settings, tailor

ROUTES = {}
PREFIXES = {}
for _m in (run, profile, settings, tailor, health, employers, recruiters, job, reports, made, experience, follow, labels):
    ROUTES.update(_m.ROUTES)
    PREFIXES.update(_m.PREFIXES)
