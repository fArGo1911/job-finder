"""Every model call in one place (ARCHITECTURE.md section 2, R.2 M5).

ask_local() is the ONE way the program talks to the local Ollama: matching's advert reading, the Tailor and the cover letter all go
through it. It refuses an address that is not on this PC BEFORE any request, so advert text and CV wording cannot reach a remote
machine by that route. The cloud route is providers.ask_cloud_checked (mode check, never-send list, per-task consent, send log); no other
module posts to an AI address (tests/test_cloud_guard.py and tests/test_ai_ask.py read the source and fail if one does)."""
import re

import requests

from jf.ai import providers


# No proxy for a local call: a proxy named in HTTP_PROXY / ALL_PROXY would carry advert and CV wording off this PC. The call fails closed
# (asks requests which proxy the environment would use for this address) rather than passing a proxies argument, which the sources
# standard forbids everywhere (tests/test_standards_sources.py).
_COUNTS = ("eval_count", "eval_duration", "prompt_eval_count", "prompt_eval_duration", "total_duration", "load_duration")


def ask_local(cfg, messages, *, model=None, temperature=0.0, seed=None, json_format=False, extra_timeout=0, num_ctx=None, keep_alive=None,
              schema=None, stats=None, num_predict=None):
    """One chat with the local Ollama named in cfg['ollama'] (url, model, timeout_seconds). `messages` is the chat list.
    num_ctx (the context size in tokens) and keep_alive (how long Ollama keeps the model loaded, for example "30m") are sent only when given.
    schema (a JSON schema dict) is sent as Ollama's format, so the answer can only be JSON of that shape (structured outputs); it implies JSON.
    stats (a dict) is filled with Ollama's counts when it gives them: eval_count (tokens generated), eval_duration, prompt_eval_count and
    the other *_duration values (nanoseconds). num_predict caps the tokens the model may write (sent only when given): without it a
    model that rambles, as JSON mode can with endless whitespace, writes until someone stops Ollama, and every other request waits.
    Returns the answer text: as sent when json_format or schema is set, otherwise with any <think> block removed. Never goes through a proxy.
    Raises RuntimeError before any request if the address is not on this PC or a proxy setting would carry the call, and when Ollama does
    not answer HTTP 200."""
    c = (cfg or {}).get("ollama") or {}
    url = (c.get("url") or "http://localhost:11434").rstrip("/")
    if not providers.local_url(url):
        raise RuntimeError("the AI address in config.json is not on this PC, so nothing was sent")
    if any(requests.utils.get_environ_proxies(url + "/api/chat").get(k) for k in ("http", "https", "all")):
        raise RuntimeError("a proxy setting (HTTP_PROXY or ALL_PROXY) would carry the local AI call off this PC, so nothing was sent; "
                           "add %s to NO_PROXY" % url.split("//", 1)[-1].split(":")[0])
    if not providers.local_model(model if model is not None else c.get("model", "")):
        raise RuntimeError("the AI model is a cloud model, so it is not on this PC and nothing was sent")
    options = {"temperature": temperature}
    if seed is not None:
        options["seed"] = seed
    if num_ctx is not None:
        options["num_ctx"] = int(num_ctx)
    if num_predict is not None:
        options["num_predict"] = int(num_predict)
    body = {"model": model if model is not None else c.get("model", ""), "stream": False, "think": False, "options": options,
            "messages": messages}
    if keep_alive is not None:
        body["keep_alive"] = keep_alive
    if schema is not None:
        body["format"] = schema
    elif json_format:
        body["format"] = "json"
    r = requests.post(url + "/api/chat", timeout=c.get("timeout_seconds", 180) + extra_timeout, json=body)
    status = getattr(r, "status_code", 200)
    if isinstance(status, int) and status != 200:
        raise RuntimeError(f"Ollama answered HTTP {status}: {str(getattr(r, 'text', ''))[:120]}")
    r.raise_for_status()
    data = r.json()
    if stats is not None:
        stats.update({k: data[k] for k in _COUNTS if isinstance(data.get(k), (int, float))})
    text = data["message"]["content"]
    return text if (json_format or schema is not None) else re.sub(r"(?s)<think>.*?</think>", "", text).strip()
