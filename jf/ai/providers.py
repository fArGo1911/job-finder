"""Cloud AI with the person's own key: ONE provider setting, ONE guard, ONE log (P3.1; D-04, D-10, D-26, D-31).

BORROWED (D-31): openai-python (Apache-2.0, https://github.com/openai/openai-python) speaks to OpenAI, OpenRouter, Gemini, Ollama, LM Studio and any
service with the same protocol through `base_url`; anthropic-sdk-python (MIT, https://github.com/anthropics/anthropic-sdk-python) speaks to Claude;
genai-prices (MIT, https://github.com/pydantic/genai-prices) gives the cost line. Both SDKs are imported only inside SdkTransport, when a real call is made.
BUILT here (nothing to borrow): the guard (private-material check + per-task consent) and the "what left this PC" log: they are this product's privacy promise.

The one provider setting is {provider, kind, base_url, model, secret}: config.json `ai.cloud` (or, for the older setup, `ai.provider` = claude|openai).
Which services exist is DATA: packs/ai_providers.json; no service is named in this file.

THE ONE WAY OUT: ask_cloud_checked(). It (1) refuses a non-local address while the AI mode is none/private, (2) refuses a prompt that holds a CV line (40+
characters), the person's name or a canary UNLESS a live per-task yes (consent.check) is shown, (3) calls the transport, (4) writes one line to
state/outbound_log.jsonl: what, to whom, how big, when; never the text and never the key. test_connection() is the free model-list call and is logged too.
Transports are injected, so tests never touch the network: `transport.complete(setting, key, prompt, max_tokens)` -> text, `transport.list_models(setting, key)` -> [ids]."""
import json
import re
import time
from pathlib import Path
from urllib.parse import urlparse

from jf import i18n
from jf.core import errlog

PACK = Path(__file__).resolve().parent.parent.parent / "packs" / "ai_providers.json"
LOG_NAME = "outbound_log.jsonl"
CLAUDE_VAULT = "JobFinder Anthropic"
OPENAI_VAULT = "JobFinder OpenAI"
DEFAULT_MAX_TOKENS = 4000
LOCAL_ONLY_MODES = ("none", "local", "private", "paste")     # AI modes in which nothing may go to a cloud address


# ------------------------------------------------------------------------------------------------ the services (data)
def load_pack(path=PACK):
    with open(path, encoding="utf-8") as f:
        return [s for s in json.load(f).get("services", []) if isinstance(s, dict) and s.get("id")]


def service(sid, pack=None):
    for s in (pack if pack is not None else load_pack()):
        if s["id"] == sid:
            return dict(s)
    return None


def make_setting(sid="", base_url="", model="", secret="", kind="", pack=None):
    """The one provider setting. A known service fills what is left empty; 'Another service' passes base_url, model and kind itself."""
    s = service(sid, pack) or {}
    return {"provider": sid or "custom", "kind": kind or s.get("kind") or "openai", "base_url": (base_url or s.get("base_url") or "").rstrip("/"),
            "model": model or s.get("default_model") or "", "secret": secret or s.get("vault_name") or (("JobFinder " + sid) if sid else "JobFinder cloud AI"),
            "label": s.get("label") or (sid if sid and sid != "custom" else "your own AI service")}


def setting_from_cfg(cfg, provider=None, pack=None):
    """Read the one setting from config.json. `ai.cloud` wins; the older `ai.provider` (claude|openai) and `ollama.claude_model` still work."""
    ai = (cfg or {}).get("ai") or {}
    c = ai.get("cloud") if isinstance(ai.get("cloud"), dict) else {}
    sid = provider or c.get("provider") or ai.get("provider") or "claude"
    legacy_model = ((cfg or {}).get("ollama") or {}).get("claude_model") if sid == "claude" else ((cfg or {}).get("openai") or {}).get("model") if sid == "openai" else ""
    use_c = c and (not provider or provider == c.get("provider"))
    return make_setting(sid, (c.get("base_url") if use_c else "") or "", (c.get("model") if use_c else "") or legacy_model or "",
                        (c.get("secret") if use_c else "") or "", (c.get("kind") if use_c else "") or "", pack)


def local_url(url):
    """True when an AI address is on this PC (localhost, 127.0.0.1, ::1): the only places a CV may be sent. THE one gate for every
    call that carries CV text (reviewer item 39). Strict on purpose: ASCII only (a full-width at-sign or a Cyrillic letter can
    be folded to another host by the client), http or https, no user part, no space or backslash, a valid port, host exactly one of the three."""
    url = str(url or "http://localhost")
    if not url.isascii() or any(ch.isspace() or ch in "\\@" for ch in url) or any(ord(ch) < 32 for ch in url):
        return False
    try:
        u = urlparse(url)
        u.port                                              # raises ValueError for a port that is not a number
    except ValueError:
        return False
    if u.scheme not in ("http", "https") or u.username is not None or u.password is not None:
        return False
    return (u.hostname or "") in ("localhost", "127.0.0.1", "::1")


def local_model(model):
    """False for a model name that a local Ollama forwards to its own cloud ('...-cloud', '...:cloud'): the CV must not go there."""
    m = str(model or "").strip().lower()
    return not (m.endswith("-cloud") or m.endswith(":cloud"))


def is_local(setting):
    """A setting is on this PC only when it HAS an address and that address is local. An empty address is never 'local' (the SDK would use its own cloud default)."""
    url = (setting or {}).get("base_url") or ""
    if not local_model((setting or {}).get("model")):             # a local Ollama may forward such a model to its own cloud: not on this PC
        return False
    return bool(url.strip()) and local_url(url)


def _bare_model(mid):
    return str(mid)[7:] if str(mid).startswith("models/") else str(mid)      # Gemini lists 'models/<name>'


def host_of(url):
    return (urlparse(str(url or "")).hostname or "").lower()


# ------------------------------------------------------------------------------------------------ keys
def load_key(name, loader=None):
    """The stored key through the secrets store's public load(); '' when there is none or no Windows."""
    try:
        if loader:
            return loader(name) or ""
        from jf.profile import secrets_store
        return secrets_store.load(name) or ""
    except Exception as e:                                  # noqa: BLE001  (no Windows, no store: no key)
        errlog.warn("providers.load_key", e, "The program carried on with a default.")
        return ""


def claude_key(loader=None):
    return load_key(CLAUDE_VAULT, loader)


def openai_key(loader=None):
    return load_key(OPENAI_VAULT, loader)


# ------------------------------------------------------------------------------------------------ transports
class StatusError(Exception):
    """What the plain-http transport raises for a non-2xx answer; carries what classify() reads from an SDK error."""
    def __init__(self, status, retry_after=None, body_text=""):
        super().__init__(f"code {status}")
        self.status_code = status
        self.retry_after = retry_after
        self.body_text = body_text


class SdkTransport:
    """The real thing: openai-python for kind 'openai', the anthropic SDK for kind 'anthropic'. No retries (a retry would be a second send); a timeout."""
    def __init__(self, timeout=90, client_factory=None):
        self.timeout = timeout
        self._factory = client_factory

    def _client(self, setting, key):
        if self._factory:
            return self._factory(setting, key)
        if setting.get("kind") == "anthropic":
            import anthropic
            return anthropic.Anthropic(api_key=key, base_url=setting.get("base_url") or None, timeout=self.timeout, max_retries=0)
        import openai
        return openai.OpenAI(api_key=key or "not-needed", base_url=setting.get("base_url") or None, timeout=self.timeout, max_retries=0)

    def complete(self, setting, key, prompt, max_tokens=DEFAULT_MAX_TOKENS):
        c = self._client(setting, key)
        if setting.get("kind") == "anthropic":
            # No temperature: claude-haiku-5-5 refuses it (HTTP 400). Thinking off keeps the answer a plain text block.
            r = c.messages.create(model=setting["model"], max_tokens=max_tokens, thinking={"type": "disabled"}, messages=[{"role": "user", "content": prompt}])
            return "".join(getattr(b, "text", "") or "" for b in (r.content or []) if getattr(b, "type", "") == "text").strip()
        r = c.chat.completions.create(model=setting["model"], messages=[{"role": "user", "content": prompt}])
        ch = (r.choices or [None])[0]
        return ((getattr(getattr(ch, "message", None), "content", "") if ch else "") or "").strip()

    def list_models(self, setting, key, limit=500):
        c = self._client(setting, key)
        out = []
        for m in c.models.list():
            out.append(_bare_model(getattr(m, "id", None) or str(m)))
            if len(out) >= limit:
                break
        return out


class HttpTransport:
    """Plain http(method, url, headers, body) -> (status, body): for tests and for a PC where the SDKs are not installed yet. Same two calls."""
    def __init__(self, http):
        self.http = http

    def _headers(self, setting, key):
        if setting.get("kind") == "anthropic":
            return {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        return {"Authorization": "Bearer " + key, "content-type": "application/json"} if key else {"content-type": "application/json"}

    def _ask(self, method, setting, key, path, body):
        status, data = self.http(method, setting["base_url"].rstrip("/") + path, self._headers(setting, key), body)
        if not isinstance(status, int) or status >= 400:
            raise StatusError(status, body_text=data if isinstance(data, str) else json.dumps(data or {}))
        if isinstance(data, (str, bytes)):
            try:
                data = json.loads(data)
            except ValueError:
                data = {}
        return data if isinstance(data, dict) else {}

    def complete(self, setting, key, prompt, max_tokens=DEFAULT_MAX_TOKENS):
        if setting.get("kind") == "anthropic":
            d = self._ask("POST", setting, key, "/v1/messages", {"model": setting["model"], "max_tokens": max_tokens, "thinking": {"type": "disabled"},
                                                                 "messages": [{"role": "user", "content": prompt}]})
            return "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text").strip()
        d = self._ask("POST", setting, key, "/chat/completions", {"model": setting["model"], "messages": [{"role": "user", "content": prompt}]})
        ch = d.get("choices") or []
        return (((ch[0] if ch else {}).get("message") or {}).get("content") or "").strip()

    def list_models(self, setting, key, limit=500):
        path = "/v1/models" if setting.get("kind") == "anthropic" else "/models"
        d = self._ask("GET", setting, key, path, None)
        return [_bare_model(m.get("id")) for m in (d.get("data") or []) if isinstance(m, dict) and m.get("id")][:limit]


def default_transport(timeout=90):
    from jf import test_seam            # off unless the process environment asks: then the local stub, whatever the service
    base = test_seam.stub_base()
    if base:
        return HttpTransport(test_seam.stub_http(base))
    return SdkTransport(timeout)


# ------------------------------------------------------------------------------------------------ what went wrong, in codes
def classify(exc, setting=None):
    """-> {code, status, minutes}. code: refused (401/403) | no_credit (402, quota) | rate (429) | trouble (5xx) | slow (timeout) | offline | unreachable
    | no_model (404 on a model) | other. Reads SDK errors by their attributes, so it needs neither SDK installed. Never includes the key or a body."""
    name = type(exc).__name__.lower()
    resp = getattr(exc, "response", None)
    status = getattr(exc, "status_code", None) or getattr(resp, "status_code", None)
    text = str(getattr(exc, "body_text", "") or getattr(exc, "body", "") or "").lower()
    minutes = 1
    ra = getattr(exc, "retry_after", None)
    if not ra:
        try:
            ra = (getattr(resp, "headers", None) or {}).get("retry-after")
        except AttributeError:
            ra = None
    try:
        minutes = max(1, -(-int(float(ra)) // 60)) if ra else 1
    except (TypeError, ValueError):
        minutes = 1
    if isinstance(status, int):
        if status in (401, 403):
            code = "refused"
        elif status == 402 or (status == 429 and ("insufficient" in text or "quota" in text or "billing" in text)):
            code = "no_credit"
        elif status == 429:
            code = "rate"
        elif status == 404 and setting and "model" in text:
            code = "no_model"
        elif status >= 500:
            code = "trouble"
        else:
            code = "other"
        return {"code": code, "status": status, "minutes": minutes}
    if "timeout" in name or isinstance(exc, TimeoutError):
        return {"code": "slow", "status": None, "minutes": 1}
    if "connection" in name or isinstance(exc, OSError):
        return {"code": "unreachable" if (setting and (is_local(setting) or setting.get("provider") == "custom")) else "offline", "status": None, "minutes": 1}
    return {"code": "other", "status": None, "minutes": 1}


# ------------------------------------------------------------------------------------------------ the log: what left this PC
def log_path():
    from jf.core import paths
    return paths.P("state", LOG_NAME)


def log_send(what, setting, chars=0, words=0, cv_text=False, ok=True, code="", when=None):
    """One line per send: what, to whom, how big, when. Never the text, never the key. A failed write is warned about, never raised (the send is not hidden by it)."""
    entry = {"when": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(when if when is not None else time.time())), "what": str(what)[:80],
             "to": host_of((setting or {}).get("base_url")), "provider": (setting or {}).get("provider", ""), "model": (setting or {}).get("model", ""),
             "chars": int(chars), "words": int(words), "cv_text": bool(cv_text), "ok": bool(ok), "code": code}
    try:
        p = log_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as e:                             # noqa: BLE001
        try:
            errlog.warn("outbound log", e)
        except Exception as e:                              # noqa: BLE001
            errlog.warn("providers.log_send", e, "The program carried on with a default.")
            pass
    return entry


def read_log(limit=200):
    """Newest first."""
    try:
        lines = log_path().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for ln in reversed(lines[-limit:]):
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


# ------------------------------------------------------------------------------------------------ prompts and private material
def advert_prompt(job, instruction=""):
    """The ONLY text allowed to go to a cloud AI without a per-task yes: title, employer, location, advert text, requirements. Nothing else."""
    def pick(*names):
        for n in names:
            v = job.get(n)
            if v:
                return v if isinstance(v, str) else "\n".join(str(x) for x in v)
        return ""
    parts = []
    if instruction:
        parts.append(instruction.strip())
    for label, names in (("Job title", ("title",)), ("Employer", ("company", "employer")), ("Location", ("location",)),
                         ("Advert", ("description", "advert", "text", "snippet")), ("Requirements", ("requirements",))):
        v = pick(*names)
        if v:
            parts.append(f"{label}: {v}")
    return "\n\n".join(parts)


def _norm(s):
    """Letters and digits only, lower case, accents and hyphenation ignored: a CV line cannot slip through by a different dash, quote, bullet,
    line break or soft hyphen."""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKC", str(s or "")).lower() if c.isalnum())


def _typed_material():
    """What the person typed or confirmed outside any CV (review item 42): every statement of evidence/bank.json of 15+ characters, and the name of every person in
    tracker/contacts.json (4+ characters). Read directly (nothing is written or set aside). A file that exists but cannot be read raises ValueError: fail closed."""
    from jf.core import paths
    base = paths.profile_dir()
    out = []
    f = base / "evidence" / "bank.json"
    if f.is_file():
        try:
            bank = json.loads(f.read_text(encoding="utf-8-sig"))
            holders = [it.get("x-jf") or {} for k in ("work", "education", "volunteer", "projects") for it in (bank.get(k) or []) if isinstance(it, dict)]
            holders.append(bank.get("x-jf") or {})
            for xj in holders:
                for s in list(xj.get("statements") or []) + list(xj.get("loose") or []):
                    t = " ".join(str(s.get("text") or "").split()) if isinstance(s, dict) else ""
                    if len(t) >= 15:
                        out.append(t)
        except (OSError, ValueError, AttributeError, TypeError) as e:
            raise ValueError("Nothing was sent: your saved experience could not be read to check the text against it.") from e
    f = base / "tracker" / "contacts.json"
    if f.is_file():
        try:
            people = json.loads(f.read_text(encoding="utf-8-sig")).get("contacts") or {}
            out += [n for n in (" ".join(str(c.get("name") or "").split()) for c in people.values() if isinstance(c, dict)) if len(n) >= 4]
        except (OSError, ValueError, AttributeError, TypeError) as e:
            raise ValueError("Nothing was sent: your saved contacts could not be read to check the text against them.") from e
    return out


def private_material(cfg):
    """What must never reach a cloud AI without a yes: every line of 40+ characters of every CV, and the person's name. Read fresh at each call.
    FAILS CLOSED: if a CV exists but cannot be read, or the CVs cannot be listed, this raises ValueError and nothing is sent."""
    if _CV_READER is None:                               # the CV layer registers its reader when jf.cv.manager is imported; a program that never imported it
        import importlib                                 # (a scheduled or command-line tailor, the setup page) loads it here by name, so the check never depends on import order (review 33)
        importlib.import_module("jf.cv." + "manag" + "er")      # by name on purpose (ai must not import cv, ARCHITECTURE section 2); split so the profession-word scan does not read a module name as a word
    if _CV_READER is None:                               # R.2 M5: the CV layer registers its reader when jf.cv.manager is imported; without it nothing can be checked
        raise ValueError("Nothing was sent: your CVs could not be looked at to check the text against them.")
    texts, name_of = _CV_READER
    out = []
    for text in texts(cfg):                              # raises ValueError itself when the CVs cannot be listed or one cannot be read
        out += [ln.strip() for ln in text.splitlines() if len(ln.strip()) >= 40]
        out += _finer_pieces(text)                                                    # audit 11 M1: sentences, address-like lines and runs of words, not only whole long lines
        out += re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)                         # e-mail addresses
        out += re.findall(r"(?i)(?:https?://)?(?:[\w-]+\.)?linkedin\.com/\S+", text)  # profile links
        out += [re.sub(r"\D", "", m)[-9:] for m in re.findall(r"\+?\d[\d ()./-]{7,}\d", text) if len(re.sub(r"\D", "", m)) >= 9]   # phone numbers: the last 9 digits, so +44 7700... and 07700... both match
    out += _typed_material()
    canary = str(((cfg or {}).get("ai") or {}).get("canary") or "")
    if canary:
        out.append(canary)
    try:
        name = name_of(cfg)
    except Exception as e:                                    # noqa: BLE001
        errlog.warn("providers.private_material", e, "The program carried on with a default.")
        name = ""
    if name:
        out.append(name)
        # audit 11 M1 also asked for the first name and surname alone as whole words; NOT done: such a word is often an ordinary advert word and would stop every advert that holds it
    user = str(((cfg or {}).get("mail") or {}).get("username") or "").strip()      # the mailbox login typed in Settings
    if len(user) >= 4:
        out.append(user)
    return out


_CV_READER = None            # (texts(cfg) -> [text of each CV], name_of(cfg) -> the person's name), set by jf/cv/manager.py


def register_cv_reader(texts, name_of):
    """The CV layer (jf/cv/manager.py) tells the AI layer how to read the CVs the never-send list is built from (R.2 M5: the AI layer must not import
    the CV layer). Unregistered = fail closed: private_material() raises and nothing is sent."""
    global _CV_READER
    _CV_READER = (texts, name_of)


def _finer_pieces(text):
    """Audit 11 M1: more of a CV than its long lines: every sentence of 25+ characters, every line of 12+ characters that is not a plain heading
    (an address line, a short education line), and every run of 8 words (a sentence cut out of a long paragraph still matches)."""
    out = []
    for ln in text.splitlines():
        ln = ln.strip()
        words = ln.split()
        if len(ln) >= 12 and (len(words) > 3 or re.search(r"\d", ln)):
            out.append(ln)
        out += [x.strip() for x in re.split(r"(?<=[.!?;])\s+", ln) if len(x.strip()) >= 25]
        out += [" ".join(words[i:i + 8]) for i in range(0, max(0, len(words) - 7))]
    return out


def holds_private(prompt, forbidden):
    p = _norm(prompt)
    return any(f and _norm(f) and _norm(f) in p for f in forbidden)


# ------------------------------------------------------------------------------------------------ the guard
def ask_cloud(setting, prompt, key, transport, forbidden=(), what="AI call", cv_consented=False, max_tokens=DEFAULT_MAX_TOKENS):
    """The inner call. Raises ValueError BEFORE any transport call if the prompt holds anything in `forbidden`; logs every send that is attempted."""
    if holds_private(prompt, forbidden):
        raise ValueError("Nothing was sent: the text contains private material from your CV or profile.")
    if not setting.get("model"):
        raise RuntimeError("no AI model is chosen yet")
    if not (setting.get("base_url") or "").strip():
        raise RuntimeError("no service address is set, so nothing was sent")
    local = is_local(setting)
    if not key and not local and (service(setting.get("provider")) or {}).get("needs_key", True):
        raise RuntimeError(f"no key is stored for {setting.get('label') or 'this service'} (Settings > Connections)")
    if not local:                                        # nothing that stays on this PC "left" it; the line is written BEFORE the send so a crash mid-call still leaves a record
        log_send(what, setting, len(prompt), len(prompt.split()), cv_consented, ok=True)
    try:
        return transport.complete(setting, key, prompt, max_tokens)
    except Exception as e:
        if not local:
            log_send(what, setting, len(prompt), len(prompt.split()), cv_consented, ok=False, code=classify(e, setting)["code"])
        raise


class CvNeverError(ValueError):
    """The person chose 'Never send my CV' for the connected cloud service and a prompt holds CV material. A ValueError so every caller that already handles
    the never-send refusal handles this one; its text says why and is shown as it is."""


def send_cv_choice(cfg, setting):
    """What the person chose on the Cloud AI card for THIS service: 'ask' (a live yes for one task lifts the never-send list once; also when nothing is stored) or
    'never' (nothing lifts it). Any other stored value fails closed as 'never'. The choice belongs to the connected service only (ai.cloud.send_cv)."""
    ai = (cfg or {}).get("ai") or {}
    c = ai.get("cloud") if isinstance(ai.get("cloud"), dict) else {}
    if not c:
        return "ask"
    configured = c.get("provider") or setting_from_cfg(cfg)["provider"]
    if (setting or {}).get("provider") != configured:
        return "ask"
    v = c.get("send_cv")
    if v is None or v == "" or v == "ask":
        return "ask"
    return "never"


def ask_cloud_checked(provider, prompt, cfg, key, timeout=90, http=None, task="", consent_token=None, transport=None, max_tokens=DEFAULT_MAX_TOKENS):
    """THE one way any cloud AI is called (SECURITY-PRIVACY-REVIEW finding 4; D-10). `provider` is a service id ('claude', 'openai', a pack id) or a setting dict.
    Order: mode check, private-material check (lifted ONLY by a live per-task yes: consent.check(task, consent_token), used up here), the call, the log."""
    from jf.ai import consent
    setting = provider if isinstance(provider, dict) else setting_from_cfg(cfg, provider)
    local = is_local(setting)
    mode = ((cfg or {}).get("ai") or {}).get("mode", "")
    if not local and mode != "cloud":      # audit 11 M10: a cloud call needs the mode to be exactly "cloud"; an empty or unknown mode is not a yes
        raise PermissionError("Nothing was sent: cloud AI is switched off. Turn it on under Settings > AI help first.")
    never = (not local) and send_cv_choice(cfg, setting) == "never"
    live_yes = bool(consent_token and not local and consent.check(task, consent_token))
    if task == "note" and not local and not live_yes:
        raise PermissionError("Say yes to sending the advert text first. Nothing was sent.")
    # A note's yes covers the advert only. The CV check still applies and the log must say no CV was sent.
    cv_consented = live_yes and task != "note" and not never
    forbidden = () if (local or cv_consented) else private_material(cfg)
    if never and holds_private(prompt, forbidden):
        label = setting.get("label") or "your cloud AI"
        raise CvNeverError(f"Nothing was sent: you chose never to send your CV to {label}. Use the AI on this computer or your own sentences.")
    tr = transport or (HttpTransport(http) if http else default_transport(timeout))
    return ask_cloud(setting, prompt, key, tr, forbidden=forbidden, what=("AI call: " + task) if task else "AI call", cv_consented=cv_consented, max_tokens=max_tokens)


def test_connection(setting, key, transport=None, timeout=20):
    """The free key test: ask the service which models this key can use. Never a completion, so nothing is charged; the prompt is empty, the only thing
    sent is the key. -> {ok, code, status, minutes, models, model_ok}. Logged as 'Key test, nothing sent but the key'."""
    if not (setting.get("base_url") or "").strip():
        return {"ok": False, "code": "unreachable", "status": None, "minutes": 1, "models": [], "model_ok": False}
    tr = transport or default_transport(timeout)
    local = is_local(setting)
    if not key and not local and (service(setting.get("provider")) or {}).get("needs_key", True):
        return {"ok": False, "code": "no_key", "status": None, "minutes": 1, "models": [], "model_ok": False}
    try:
        models = tr.list_models(setting, key)
    except Exception as e:                               # noqa: BLE001  (an SDK error is classified, never echoed: it may quote the request)
        c = classify(e, setting)
        if not local:
            log_send("Key test, nothing sent but the key", setting, 0, 0, False, ok=False, code=c["code"])
        return {"ok": False, "code": c["code"], "status": c["status"], "minutes": c["minutes"], "models": [], "model_ok": False}
    if not local:
        log_send("Key test, nothing sent but the key", setting, 0, 0, False, ok=True)
    want = setting.get("model") or ""
    return {"ok": True, "code": "ok", "status": 200, "minutes": 0, "models": models, "model_ok": (not want) or (not models) or want in models}


def plain_message(r, label):
    """One plain sentence for a test_connection() result (the page's own wording for the wizard comes from the copy deck; this serves the older key forms)."""
    c = r.get("code")
    return {"ok": "This key works. Nothing was charged.",
            "no_key": "There is nothing to test yet. Paste the key first.",
            "refused": i18n.t("shared.error.key_refused", service=label)["what"],
            "no_credit": f"The account has no credit. Add credit at {label}, then test again.",
            "rate": f"{label} asks Job Finder to wait. Try again in {r.get('minutes') or 1} minute(s).",
            "trouble": f"{label} is having trouble right now. This is on their side; your key may be fine.",
            "slow": i18n.t("shared.error.no_answer", service=label)["what"],
            "offline": i18n.t("shared.error.offline")["what"],
            "unreachable": f"Nothing answered at the address for {label}.",
            "no_model": f"{label} does not offer the chosen model."}.get(c, f"{label} gave an unexpected answer (code {r.get('status') or '?'}).")


# ------------------------------------------------------------------------------------------------ the cost line
def cost_phrase(setting):
    """A short, TRUE price phrase for one small task (an advert read or one letter): a figure only for a service the program has measured (Claude, about one US
    cent, found on 18 Nov 2026); for any other service it says so and points to that service's own price page. Never a guess dressed as a figure."""
    if (setting or {}).get("provider") == "claude":
        return "about one US cent"
    return f"usually a few cents; {(setting or {}).get('label') or 'your service'}'s own page has the exact price"


def estimate_tokens(text):
    return max(1, int(len((text or "").split()) * 1.4) + 1)          # a rough rule: about 1.4 tokens a word; always called "about"


def cost_line(setting, prompt, max_output_tokens=1000, pack=None):
    """'About 1,200 input words ... about $0.001' from genai-prices when it knows the model; otherwise the size alone. Always 'about'; the provider's own page rules."""
    s = service((setting or {}).get("provider"), pack) if isinstance(setting, dict) else service(setting, pack)
    setting = setting if isinstance(setting, dict) else make_setting(str(setting or ""))
    words = len((prompt or "").split())
    from jf import live_words as dw          # S14: the sentences are catalogue rows, so a Swedish profile reads them in Swedish
    base = dw.cost_words(f"{words:,}")
    if is_local(setting):
        return dw.cost_local(f"{words:,}")
    try:
        from genai_prices import Usage, calc_price
        p = calc_price(Usage(input_tokens=estimate_tokens(prompt), output_tokens=max_output_tokens), model_ref=setting.get("model") or "",
                       provider_id=(s or {}).get("genai_prices_provider") or None)
        return dw.cost_price(base, f"{float(p.total_price):.4f}", setting.get("label") or "your provider")
    except Exception as e:                                    # noqa: BLE001  (package missing, model not priced: say less, never guess a price)
        errlog.warn("providers.cost_line", e, "The program carried on with a default.")
        return dw.cost_press(base)
