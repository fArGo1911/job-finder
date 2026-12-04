"""The CV tailoring calls. (R.2 M6b: cut out of jf/web/server.py make_handler._post, same code.)"""

from jf.web import server as S


# Tailor CV: the essence, your answers, a new CV
def tailor_essence(h, p, b, ctx):
    busy = S.tailor_blocked(p.rsplit("/", 1)[1], b, ctx.runner.running() or ctx.runner.elsewhere())
    if busy:
        return h.reply(409, {"error": busy})
    return h.reply(200, S.tailor_call(p.rsplit("/", 1)[1], b))


ROUTES = {
    "/api/tailor/essence": tailor_essence,
    "/api/tailor/answer": tailor_essence,
    "/api/tailor/build": tailor_essence,
    "/api/tailor/seed": tailor_essence,
    "/api/tailor/bank": tailor_essence,
    "/api/tailor/forget": tailor_essence,
    "/api/tailor/recommend": tailor_essence,
    "/api/tailor/openfolder": tailor_essence,
}
PREFIXES = {}
