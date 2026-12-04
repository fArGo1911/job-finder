"""Run Job Finder from the dashboard: a small web server on THIS PC only (127.0.0.1).

`Open Job Finder.bat` starts it and opens the dashboard in your browser; closing its window (or the Quit button)
stops it. The only thing that can run on its own is the scheduled free search, which you switch on or off in
Settings > 4. Reminders. The Run buttons start `job_finder.py` with the same flags as a command window would, one job
at a time, and show its output live. Settings > 5. Connections stores the Gmail and Apify keys in Windows Credential
Manager (the key goes from the page to this server only, and is never sent back or logged).

Safety:
- listens on 127.0.0.1 only, and refuses any request whose Host header is not 127.0.0.1/localhost;
- every action needs a secret token that exists only in the page this server served (blocks other web pages
  from driving it);
- spending money (Apify) is two steps: "Check cost" shows the estimate and returns a one-time code, and
  "Run" only works with that code, so nothing can spend without the cost having been shown first;
- only report.html, the CSV exports and last_run.json are served; marks are written to marks.json only.
"""
from jf.core.text import read_text_file
import json
import os
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import threading
import time
import types
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from jf import advert_store, i18n, launch, schedule, schedule_timer, search_lock
from jf.core import errlog
from jf.core.write_lock import profile_write_lock
from jf.matching import learning
from jf.tracker import marks as marks_store
from jf.core import paths
from jf.core import safefile
from jf.profile import config_secrets
from jf.core import BASE, load_json
from jf.setup import connect as setup_connect
from jf.setup.connect import _scrub
from jf import morning  # noqa: E402  (B10: the profile hash in the token refusal)
from jf.morning import PORT_RANGE, _SUMMARY, already_running, search_summary  # noqa: F401  (moved to the app layer in R.2 M3)


def logs_dir():
    """state/search_logs in the profile (one log per run started here, the newest KEEP_LOGS kept), looked up at call time; a test may set control.LOGS."""
    return globals().get("LOGS") or paths.P("state", "search_logs")


def __getattr__(name):
    if name == "LOGS":
        return logs_dir()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")



KEEP_LOGS = 10
SERVE = {"report.html": "text/html; charset=utf-8", "results.csv": "text/csv; charset=utf-8",
         "rejected.csv": "text/csv; charset=utf-8", "last_run.json": "application/json; charset=utf-8"}
ACTIONS = {   # label, arguments to job_finder.py
    "search": ("Search", []),
    "search_noai": ("Search without local AI", ["--no-ai"]),
    "redraw": ("Redraw dashboard", ["--report-only"]),
    # the Company websites screen's 'Look up now': up to 12 employers, 8 seconds apart, then a redraw (not a search)
    "companies": ("Look up company websites", ["--companies-only"]),
}
NONCE_TTL = 600


def ensure_ollama(cfg=None, popen=None, answers=None):
    """Start Ollama (the local AI) if it is installed, switched on in config.json and nothing answers on this PC yet.
    Does not wait: the search reads its sources for minutes before it first asks the AI. Never raises; returns
    'running', 'started', 'off', 'not installed' or 'failed' (so a test can see which). Only ever the exact
    ollama.exe, hidden and detached, never anything started by a pattern."""
    if popen is None and os.environ.get("JF_NO_OLLAMA_START"):      # the test suite's switch
        return "off"
    try:
        import socket
        c =((cfg if cfg is not None else _cfg()) or {}).get("ollama") or {}
        if c.get("enabled") is False:
            return "off"
        url = (c.get("url") or "http://localhost:11434").lower()
        from jf.ai import providers as ai_providers
        if not ai_providers.local_url(url):
            return "off"                              # an AI on another machine is not ours to start
        port = int(re.search(r":(\d+)", url.split("//", 1)[1]).group(1)) if re.search(r":(\d+)", url.split("//", 1)[1]) else 11434
        if (answers or (lambda p: socket.create_connection(("127.0.0.1", p), timeout=0.7).close() or True))(port):
            return "running"
    except OSError:
        pass
    except Exception as e:           # config unreadable etc.: the search must still start
        errlog.warn("control: checking whether Ollama runs", e)
        return "failed"
    try:
        import shutil
        exe = shutil.which("ollama") or os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe")
        if not exe or not os.path.exists(exe):
            return "not installed"
        flags = (getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
                 | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        (popen or subprocess.Popen)([exe, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True)
        return "started"
    except Exception as e:
        errlog.warn("control: starting Ollama for the search", e)
        return "failed"

PANEL = """<script>/* logging fix 4: catch the page's script errors from the start; control.py's script sends them to errors.log */
window.JF_ERRQ=window.JF_ERRQ||[];(function(){const q=o=>window.JF_SENDERR?window.JF_SENDERR(o):window.JF_ERRQ.push(o);
addEventListener('error',e=>{if(e.message||e.error)q({message:String(e.message||e.error),source:e.filename||'',line:e.lineno||0,col:e.colno||0,stack:String((e.error&&e.error.stack)||'')});});
addEventListener('unhandledrejection',e=>{const r=e.reason;if(r&&r.jfShown)return;q({message:'Unhandled promise rejection: '+String((r&&r.message)||r),stack:String((r&&r.stack)||'')});});})();</script>
<section id="ctl" class="ctl" aria-label="Run bar"><div class="ctlrow"><span class="split"><button class="btn primary" id="se-go" title="The free sources and the local AI. Nothing is spent"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg><span id="se-go-t">Free search</span><span id="se-go-s" data-i18n="vocab.search_short">Search</span></button>
<details class="ctlmore"><summary class="btn primary caret" aria-label="Search options"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></summary>
<div class="ctlmenu">
<fieldset class="srcpick" id="srcpick"><legend id="src-h">Search these sources</legend>
<label class="srcrow"><input type="checkbox" data-src="free" checked><span class="srcname" id="src-free-n">Free sources</span><span class="when" id="src-free-c">No cost</span></label>

<label class="srcrow"><input type="checkbox" data-src="indeed"><span class="srcname">Indeed</span><span class="when" data-srccost="1">Paid: you see the cost and confirm first</span></label>
<label class="srcrow"><input type="checkbox" data-src="glassdoor"><span class="srcname">Glassdoor</span><span class="when" data-srccost="1">Paid: you see the cost and confirm first</span></label>
<p class="when" id="src-where">Which sources: Settings > Search sources.</p></fieldset>
<div id="legacy-run" hidden>
<button class="btn ghost" data-act="redraw" title="Show the page again from the last search. Nothing is searched.">Refresh from the last search</button>
<button class="btn ghost" id="ck-go" title="Check your files, disk space, CV, Gmail, Apify (nothing is spent), the local AI, the scheduled searches and a few job sources">Check my setup</button>
<button class="btn ghost" id="se-free" data-act="search" title="The free sources and the local AI. No paid LinkedIn searches, nothing is spent"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5L20 7"/></svg><span data-i18n="vocab.free_search">Free search</span></button>
<button class="btn paidsw off" id="paid-sw" role="switch" aria-checked="false" title="Optional paid searches through Apify. Review the cost before approving each run.">Paid searches: Off</button>

<button class="btn ghost" id="in-check">Indeed searches: check cost</button>
<button class="btn ghost" id="gd-check">Glassdoor searches: check cost</button>
</div>
<button class="btn ghost" data-act="search_noai" title="Faster: rules only, the local AI does not read the adverts">Search without local AI</button>
</div></details></span>
<span id="ctl-state"><i></i><span>Ready</span></span>
<span class="ctlproxy" hidden><button class="btn ghost" id="aj-open" title="Add a job you found yourself: paste its link and, if you can, its text"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>Add a job</button><button class="btn ghost" id="bk-go" title="Save a dated copy of the whole Job Finder folder (your history, marks, CV and settings) as one zip on your Desktop. Not encrypted, no password; if your Desktop is synced to the cloud the copy leaves this computer.">Back up Job Finder</button><button class="btn ghost" id="hl-go" data-tab="health"></button><button class="btn ghost" id="restart" title="Stop Job Finder and start it again with the latest code, then reload this page. Not while a search is running.">Restart</button><button class="btn ghost" id="quit">Quit Job Finder</button></span></div><div id="ctl-conn"></div><div id="ctl-timer" role="alert" hidden></div><div id="ctl-damaged" role="alert"></div>
<p class="when" id="src-none" role="status" hidden></p>
<div id="ctl-prog" hidden><div class="bar"><i></i></div><span id="ctl-step"></span> <a id="ctl-logtoggle">show the detailed log</a></div>
<dialog id="aj-box" class="jfdlg" aria-labelledby="aj-h"><h3 id="aj-h">Add a job</h3><p class="when" id="aj-intro">Add a job you found yourself. Paste the link and the advert text: with the text it is scored now.</p>
<label class="ajl" for="aj-url">Job link</label><input id="aj-url" placeholder="Job link (https://...)" maxlength="600">
<label class="ajl" for="aj-title">Job title</label><input id="aj-title" placeholder="Job title" maxlength="160"><label class="ajl" for="aj-emp">Employer</label><input id="aj-emp" placeholder="Employer" maxlength="120">
<label class="ajl" for="aj-loc">Place</label><input id="aj-loc" placeholder="Place, e.g. the city you search" maxlength="120">
<label class="ajl" for="aj-text">Advert text</label><textarea id="aj-text" rows="5" placeholder="Advert text (optional but recommended)"></textarea>
<button class="btn" id="aj-go">Add this job</button> <button class="btn ghost" id="aj-no">Cancel</button> <span id="aj-out" class="when"></span></dialog>
<dialog id="li-box" class="jfdlg" aria-labelledby="li-h"><h3 id="li-h">Paid LinkedIn searches</h3><pre id="li-text"></pre>
<div id="li-cost" hidden><p id="li-cost-text"></p><progress id="li-meter" aria-labelledby="li-cost-text"></progress></div>
<div id="li-repair"></div>
<button class="btn" id="li-go">Spend this and run the LinkedIn searches</button>
<button class="btn ghost" id="li-skip" hidden>Search without the paid part</button>
<button class="btn ghost" id="li-no">Cancel</button></dialog>
<button class="btn ghost" id="li-return" hidden>Return to estimate</button>
<dialog id="ck-box" aria-labelledby="ck-title"><div class="ckhead"><h3 id="ck-title">Check my setup</h3><button class="btn ghost" id="ck-no" title="Close (Esc)">Close</button></div>
<p id="ck-sum"></p><ul id="ck-list"></ul><div class="ckfoot"><span class="when">Nothing is spent and nothing of yours is changed by this check.</span><button class="btn" id="ck-again">Check again</button></div></dialog>
<pre id="ctl-log" hidden></pre></section>
<style>.ctl{margin:8px 0 0;padding:7px 12px;border:1px solid var(--line);border-radius:8px;background:var(--panel)}
#li-return[hidden]{display:none}
.toprow>.ctl{margin:0;padding:0;border:0;background:none}
.toprow>.ctl>#ctl-prog,.toprow>.ctl>#ctl-log,.toprow>.ctl>#src-none,.toprow>.ctl>#ctl-conn,.toprow>.ctl>#ctl-damaged{width:0;min-width:100%}   /* R-W5-2: a long line under the run bar wraps in the bar and never widens it, so Find keeps its width */
.paidsw{font-weight:600}.paidsw.on{background:rgba(63,158,90,.18);border-color:#3f9e5a;color:var(--ok-text)}.paidsw.off{background:var(--panel2,var(--panel2));color:var(--muted,var(--muted))}
.ctlrow{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.ctl pre{max-height:260px;overflow:auto;white-space:pre-wrap;
font-size:12px;margin:8px 0 0}.ctl button[disabled]{opacity:.45;cursor:wait}.ctlrow .btn{padding:6px 12px}
#se-go-s{display:none}
#ctl-state{display:inline-flex;align-items:center;gap:7px;font-size:13px;color:var(--muted,var(--muted));padding:4px 9px;border:0;border-radius:9999px;background:none;white-space:nowrap}
#ctl-state i{width:7px;height:7px;border-radius:50%;background:#3f9e5a;flex:none}#ctl-state.run i,#ctl-state.warn i{background:var(--accent)}#ctl-state.bad i{background:#e56053}
#ctl-state.warn{color:var(--warn-text);border-color:#5a4a22}#ctl-state.bad{color:var(--bad-text);border-color:#5a2a2a}
#ctl-conn{font-size:13px;color:var(--warn-text);text-align:right;margin-top:4px}#ctl-conn:empty{display:none}
#ctl-timer{font-size:14px;margin-top:6px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}#ctl-timer[hidden]{display:none}
#ctl-damaged{font-size:14px;color:#ffd6d6;background:#4a1a1a;border:1px solid #a33;border-radius:6px;padding:7px 11px;margin-top:6px}#ctl-damaged:empty{display:none}
#ctl-damaged p{margin:2px 0}
#ctl-err{position:fixed;left:50%;bottom:24px;transform:translateX(-50%);z-index:1000;max-width:680px;display:flex;gap:14px;align-items:center;
background:#5a1414;border:1px solid #e56053;color:#ffe3e3;padding:10px 14px;border-radius:8px;box-shadow:0 8px 22px rgba(0,0,0,.6);font-size:14.5px}
#ctl-err[hidden]{display:none}.srcpick{border:0;margin:0;padding:4px 8px 6px}.srcpick legend{font-weight:600;padding:2px 3px}.srcrow{display:flex;gap:8px;align-items:baseline;padding:4px 3px;cursor:pointer;white-space:normal}.srcrow .srcname{min-width:82px}.srcrow .when{font-size:12.5px}#src-where{margin:6px 3px 0;font-size:12.5px}#li-go[hidden],#li-skip[hidden]{display:none}#ctl-err p{margin:0}
.ctlmenu .mnote{font-size:12.5px;color:var(--faint);padding:6px 11px 4px;border-top:1px solid var(--line2);margin-top:4px;white-space:nowrap}
#se-go.stopmode{background:#c84b43;border-color:#e56053;color:#fff}#se-go.stopmode:hover{background:#d9574e}
#restart{margin-left:auto;color:var(--muted)}#restart:hover{color:var(--text)}#restart+#quit{margin-left:0}#quit{margin-left:auto;color:var(--muted)}#quit:hover{color:var(--text)}
.ctlmore{position:relative}.ctlmore summary{list-style:none}.ctlmore summary::-webkit-details-marker{display:none}
.ctlmore summary svg{width:13px;height:13px}.ctlmore[open] summary svg{transform:rotate(180deg)}
.ctlmenu{color:var(--text);position:absolute;top:calc(100% + 4px);left:0;z-index:20;min-width:220px;display:flex;flex-direction:column;padding:4px;
background:var(--panel);border:1px solid var(--line);border-radius:8px;box-shadow:0 8px 22px rgba(0,0,0,.55)}
@media(max-width:700px){.ctlmenu{z-index:31}}
.ctlmenu .btn{border-color:transparent;background:none;justify-content:flex-start;width:100%}.ctlmenu .btn:hover{background:var(--panel2);border-color:var(--line)}
#ctl-prog{margin-top:8px;font-size:13.5px}#ctl-prog .bar{height:8px;border-radius:5px;background:#1b2a3f;overflow:hidden;margin-bottom:5px}
#ctl-prog .bar i{display:block;height:100%;width:0;background:#d8b25a;transition:width .6s}#ctl-prog a{cursor:pointer;margin-left:8px;opacity:.8}
#aj-box{margin-top:10px}#aj-box input,#aj-box textarea{display:block;width:100%;max-width:760px;margin:5px 0;padding:7px 9px;border-radius:8px;border:1px solid var(--line);
background:#0a1220;color:inherit;font:inherit}
#ck-box,.jfdlg{width:min(820px,92vw);max-height:84vh;overflow:auto;padding:16px 20px;font-size:14.5px;color:#dce6ef;background:var(--panel);
border:1px solid var(--line);border-radius:10px;box-shadow:0 14px 40px rgba(0,0,0,.7)}#ck-box::backdrop,.jfdlg::backdrop{background:rgba(3,8,16,.6)}
.jfdlg h3{margin:0 0 8px;font-size:17px}.jfdlg pre{max-height:none}#aj-box.jfdlg{margin:auto}
.ckhead,.ckfoot{display:flex;align-items:center;gap:12px;justify-content:space-between}.ckhead h3{margin:0;font-size:17px}
.ckfoot{margin-top:6px}.ckfoot .when{font-size:13px;color:var(--faint)}
#ck-sum{margin:12px 0 8px;font-weight:600}#ck-list{list-style:none;padding:0;margin:0 0 8px}
#ck-list li{display:flex;gap:10px;padding:5px 0;border-bottom:1px solid var(--line2)}#ck-list b{flex:0 0 210px;font-weight:600}
#ck-list i{width:9px;height:9px;border-radius:50%;background:#3f9e5a;flex:none;margin-top:6px}#ck-list .warn i{background:var(--accent)}
#ck-list .bad i{background:#e56053}#ck-list span{overflow-wrap:anywhere}</style>"""

def _put_before(html, anchor, add, slot):
    """html with `add` written just before the first `anchor`. The served page is patched by exact text (audit 13 M1): when the anchor is not there the feature
    would silently be missing, so the miss is written to the error log (once a run) and the page is served as it was."""
    if anchor not in html:
        errlog.warn("report page: slot '%s' not found" % slot, None, "The page was served without it; its anchor text changed in jf/web/page.py.")
        return html
    return html.replace(anchor, add + anchor, 1)


def _panel():
    """The Run bar with the hover words of the Indeed and Glassdoor cost buttons put on from packs/dashboard_copy.json (words live in the pack, not here).
    A missing or damaged pack leaves the buttons without a hover line; they still work."""
    from jf import pack_copy
    from jf.core import paths
    c = load_json(Path(__file__).resolve().parent.parent.parent / "packs" / "dashboard_copy.json", {})
    c = pack_copy.over(c, "dashboard_copy", pack_copy.lang_of(load_json(paths.P("config.json"), {})))           # S14-24: with packs/dashboard_copy.sv-SE.json over it for a Swedish profile
    tip, out, attr = c.get("cost_tip", ""), PANEL, "title"
    for bid, site in (c.get("sites") or {}).items():
        if tip and isinstance(site, str):
            out = out.replace(f'id="{bid}">', f'id="{bid}" {attr}="' + tip.replace("{site}", site).replace('"', "&quot;") + '">', 1)
    return out


SCRIPT = """<script>(function(){
let T='%TOKEN%', $=s=>document.querySelector(s);
// logging fix 4 (17 Nov 2026): every POST goes through send(). When Job Finder does not answer, answers with a fault, the
// page belongs to an earlier start (wrong token) or a mark is refused, a red message says the change was not made
// (before, a failed save of a mark was silent). Callers still get the answer's {error} as before.
function failMsg(t){let d=$('#ctl-err');if(!d){d=document.createElement('div');d.id='ctl-err';d.setAttribute('role','alert');document.body.appendChild(d);}
 const p=document.createElement('p'),b=document.createElement('button');p.textContent=t;b.className='btn ghost';b.textContent=_tx('ctl.close');
 b.onclick=()=>{d.hidden=true;};d.replaceChildren(p,b);d.hidden=false;clearTimeout(failMsg.t);failMsg.t=setTimeout(()=>{d.hidden=true;},30000);}
function send(p,b,what){what=what||_tx('ctl.what');
 return fetch(p,{method:'POST',headers:{'X-JF-Token':T,'Content-Type':'application/json'},body:JSON.stringify(b||{})}).then(r=>
  r.json().catch(()=>({error:_tx('ctl.err_unreadable',{n:r.status}),unreadable:true})).then(j=>{
   if(r.status===403){failMsg(_tx('ctl.err_restart',{what:what}));
    setTimeout(()=>location.reload(),2500);}   // 18 Nov 2026: it used to say 'Press F5'; your drafts and marks are kept in the browser
   else if(r.status>=500||j.unreadable||(p==='/api/marks'&&!r.ok))failMsg(_tx('ctl.err_why',{what:what,why:j.error||('HTTP '+r.status)}));
   return j;}),
  e=>{failMsg(_tx('ctl.err_noanswer',{what:what}));
   const x=new Error('Job Finder did not answer ('+p+')');x.jfShown=true;throw x;});}
window.JF_CTL={sync:(function(){let t=0,pend=null,retry=0,sending=false;
// E9-01: marks that could not be sent are kept and sent again by themselves until the program answers; the red line says "Not saved yet"
const arm=()=>{if(!retry)retry=setInterval(()=>{if(pend)flush();else{clearInterval(retry);retry=0;}},5000);};
// R119-1: a program that was started again has a new token. The page reads it from the page the program serves and sends the kept marks again with it (no reload, so nothing is lost); the red line stays until a save is accepted
const fresh=()=>fetch('/',{cache:'no-store'}).then(r=>r.ok?r.text():'').then(h=>{const k=/let T='([^']+)'/.exec(h);if(k&&k[1]!==T){T=k[1];return true;}return false;},()=>false);
// R137-6: a toast that says a mark was saved is taken away when the save failed, so the page says only the true thing (once: the five-second retries leave later toasts alone)
const unsay=()=>{if(failMsg.mine)return;const o=$('#toast');if(o&&o.classList)o.classList.remove('show');};
const settle=(request,result)=>{for(const resolve of request.waiters)resolve(Object.assign({},result||{}, {acknowledged:request.acknowledged}));};
const flush=again=>{if(sending||!pend)return Promise.resolve(null);const request=pend;pend=null;sending=true;
  const send=(retried)=>fetch('/api/marks',{method:'POST',headers:{'X-JF-Token':T,'Content-Type':'application/json'},body:JSON.stringify({marks:request.marks,removed_fields:request.removed_fields,profile:window.JF_PROFILE||''})}).then(r=>{
    // re-review E: a page from before Delete all my data or Replace everything is refused (409 stale_page): it reloads, and the load sets its copy aside
    if(r.status===409)return r.json().catch(()=>({})).then(j=>{if(j&&j.code==='stale_page'){try{sessionStorage.setItem('jf-stale-note','1');}catch(e){}try{location.reload();}catch(e){}return {error:'stale_page',stale:true};}return {error:(j&&j.error)||'not_saved'};});
    if(r.status===403)return fresh().then(ok=>{if(ok&&!retried)return send(true);return {error:'restarted'};});
    return r.json().catch(()=>({error:'unreadable'})).then(j=>r.ok&&j&&!j.error?j:{error:(j&&j.error)||'not_saved'});
  }).catch(()=>({error:'offline'}));
  return send(!!again).then(result=>{sending=false;
    if(result&&result.stale){if(pend){settle(pend,result);pend=null;}settle(request,result);return result;}          // never sent again: the page is reloading
    if(result&&result.ok){const d=$('#ctl-err');if(d&&failMsg.mine){d.hidden=true;failMsg.mine=false;}settle(request,result);if(!pend&&retry){clearInterval(retry);retry=0;}if(pend&&!t)t=setTimeout(()=>{t=0;flush();},0);return result;}
    if(pend){request.waiters.push(...pend.waiters);request.acknowledged=pend.acknowledged;request.marks=pend.marks;request.removed_fields=pend.removed_fields;pend=request;}
    else pend=request;
    unsay();failMsg(_tx('dash.run.not_saved'));failMsg.mine=true;arm();return result;
  });};
const queue=(m,removed,acknowledged,now)=>new Promise(resolve=>{const waiter=resolve;
  if(pend){pend.marks=m;pend.removed_fields=removed||{};pend.acknowledged=acknowledged||{};pend.waiters.push(waiter);}
  else pend={marks:m,removed_fields:removed||{},acknowledged:acknowledged||{},waiters:[waiter]};
  clearTimeout(t);t=now?0:setTimeout(()=>{t=0;flush();},400);if(now)flush();
});
const f=function(m,removed,acknowledged){return queue(m,removed,acknowledged,false);};f.now=function(m,removed,acknowledged){return queue(m,removed,acknowledged,true);};return f;})(),   // sync waits for the accepted payload; sync.now saves at once
 post:(p,b)=>send(p,b).then(j=>{if(p==='/api/run'&&j&&!j.error&&typeof j.running==='boolean')paint(j);return j;}),   // R61-19: a run a panel starts (Add a firm, Undo, re-read the CVs) is a run this page started, so it reloads when that run has finished
 whynot:(q)=>send('/api/whynot',{q:q}),
 words:(list)=>send('/api/excludes',{words:list},'Saving your word list'),
 rule:(kind,value,off)=>send('/api/rule',{kind:kind,value:value,off:off},'Switching the rule')};
const api=(p,b)=>b===undefined?fetch(p,{headers:{'X-JF-Token':T}}).then(r=>r.json()):send(p,b);
// the page's own script errors (caught from the start by the catcher in the Run bar) go to state\\errors.log
(function(){const seen=new Set();let n=0;
 window.JF_SENDERR=o=>{
  const values=[...document.querySelectorAll('input[type="password"]')].flatMap(e=>[e.value,e.value.trim(),e.value.replace(/\\s+/g,'')]).filter(Boolean);
  values.sort((a,b)=>b.length-a.length);
  o={...o};
  for(const field of ['message','source','stack']) if(typeof o[field]==='string') {
   for(const value of values) o[field]=o[field].split(value).join('...');
  }
  const k=o.message+'|'+o.line;if(seen.has(k)||++n>20)return;seen.add(k);
  o.tab=(typeof st!=='undefined'&&st&&st.tab)||'';fetch('/api/clienterror',{method:'POST',headers:{'X-JF-Token':T,'Content-Type':'application/json'},
  body:JSON.stringify(o)}).catch(()=>{});};
 (window.JF_ERRQ||[]).forEach(window.JF_SENDERR);window.JF_ERRQ=[];})();
if(typeof render==='function')try{render();updateBackup();}catch(e){window.JF_SENDERR({message:'Drawing the page again failed: '+String(e&&e.message||e),stack:String(e&&e.stack||'')});}   // draw again now that the page knows it can save (exclude words, rule switches)
let busy=false,wasRunning=false,showLog=false;
$('#ctl-logtoggle').onclick=()=>{showLog=!showLog;$('#ctl-logtoggle').textContent=showLog?_tx('dash.run.log_hide'):_tx('dash.run.log_show');$('#ctl-log').hidden=!showLog;};
// Add a job and the LinkedIn cost box open as their own windows (the owner, 17 Nov 2026: "don't cramp everything into one
// place"); the code that shows and hides them keeps using .hidden, which now opens and closes the window
['#aj-box','#li-box'].forEach(s=>{const d=$(s);Object.defineProperty(d,'hidden',{configurable:true,get:()=>!d.open,
 set:v=>{if(v&&d.open)d.close();else if(!v&&!d.open)d.showModal();}});
 d.addEventListener('click',e=>{if(e.target!==d)return;const r=d.getBoundingClientRect();
  if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)d.close();});});
$('#aj-open').onclick=()=>{$('#aj-box').hidden=!$('#aj-box').hidden;$('#aj-out').textContent='';};
$('#aj-no').onclick=()=>{$('#aj-box').hidden=true;};
$('#aj-go').onclick=()=>{const v=id=>$('#'+id).value.trim();
 api('/api/addjob',{url:v('aj-url'),title:v('aj-title'),employer:v('aj-emp'),location:v('aj-loc'),text:v('aj-text')}).then(r=>{
  if(r.error){$('#aj-out').textContent=r.error;return;}
  const u=r.understood,placed=!!(r.card&&r.card.key&&window.JF_ADDED&&window.JF_ADDED(r.card));
  const at=u.employer?tr('add.at',{employer:u.employer}):'',text=u.description_chars?tr('add.kept',{n:u.description_chars.toLocaleString(I18N.language||'en-GB')}):tr('add.no_text');
  const end=r.card&&r.card.outside?tr('add.end_outside'):r.card&&r.card.score!==undefined?tr('add.end_scored'):tr('add.end_next'),saved=placed?(r.card.outside?tr('add.on_saved_out',{place:r.card.outside}):tr('add.on_saved')):'';
  $('#aj-out').textContent=tr('add.added',{title:u.title||tr('add.no_title'),at:at,text:text,end:end})+saved;
  ['aj-url','aj-title','aj-emp','aj-loc','aj-text'].forEach(i=>$('#'+i).value='');
  if(placed)$('#aj-box').hidden=true;});};   // R44-1: once the job is on Saved the dialog has done its work (the page says so in its message); when it is not placed the answer stays here
function lock(on){document.querySelectorAll('#ctl button').forEach(b=>b.disabled=on&&b.id!=='quit'&&b.id!=='se-go');}   // se-go is Stop while a search runs
// 18 Nov 2026 (the owner): the Search everything button IS the stop button while a search runs - the same place, no extra button.
// It can be pressed by mistake (it can spend money), so Stop is the only thing it offers while anything is running.
const SEGO=$('#se-go'),SEHTML=SEGO.innerHTML,SETITLE=SEGO.title,STOPSVG='<svg viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>',STOPHTML=()=>STOPSVG+_tx('vocab.stop_search');
let paidStep=false;
function _tx(k,f){   // R144-2: available when the page's first draw calls JF_CTL.post
 if(typeof tr==='function')return tr(k,f);
 const el=document.getElementById('i18n');if(!el)return k;
 try{
  const s=(JSON.parse(el.textContent).catalogue||{})[k];
  return s==null?k:s.replace(/\\{(\\w+)\\}/g,(m,n)=>(f&&f[n]!=null)?f[n]:m);
 }catch(e){return k;}
}
const _put=(sel,txt,attr)=>{const e=document.querySelector(sel);if(!e||/^dash\\.run\\./.test(txt))return;if(attr)e.setAttribute(attr,txt);else e.textContent=txt;};   // a key shown as it is means the catalogue is not there yet: keep the English
function runWords(){if(!SEGO.classList.contains('stopmode'))_put('#se-go',(srcPaid().length?_tx('dash.run.go_title'):_tx('dash.run.go_title_free')),'title');
 _put('.ctlmore summary',_tx('dash.run.options'),'aria-label');_put('#se-free',_tx('dash.run.free_title'),'title');
 _put('[data-act=search_noai]',_tx('dash.run.noai'));_put('[data-act=search_noai]',_tx('dash.run.noai_title'),'title');
 _put('#in-check',_tx('dash.run.check_cost_indeed'));_put('#gd-check',_tx('dash.run.check_cost_glassdoor'));
 _put('[data-act=redraw]',_tx('dash.run.redraw'));_put('[data-act=redraw]',_tx('dash.run.redraw_title'),'title');
 _put('#ck-go',_tx('dash.run.check'));_put('#ck-go',_tx('dash.run.check_title'),'title');
 _put('#ctl-logtoggle',showLog?_tx('dash.run.log_hide'):_tx('dash.run.log_show'));
 _put('#src-h',_tx('src.title'));_put('#src-free-n',_tx('src.free'));_put('#src-free-c',_tx('src.free_cost'));document.querySelectorAll('[data-srccost]').forEach(e=>{e.textContent=_tx('src.paid_cost');});_put('#src-where',_tx('src.where'));
 _put('#li-h',_tx('dash.run.li_head'));_put('#li-skip',_tx('dash.run.li_skip'));_put('#li-no',_tx('dash.run.cancel'));_put('#li-return',_tx('li.plan.return'));
 _put('#ck-title',_tx('dash.run.check'));_put('#ck-no',_tx('dash.run.ck_close'));_put('#ck-no',_tx('dash.run.ck_close_title'),'title');
 _put('#ck-again',_tx('dash.run.ck_again'));_put('#ck-box .ckfoot .when',_tx('dash.run.ck_foot'));
 if(!$('#bk-go').disabled)_put('#bk-go',_tx('dash.run.bk_btn'));_put('#restart',_tx('dash.run.restart_btn'));_put('#restart',_tx('dash.run.restart_title'),'title');_put('#quit',_tx('dash.run.quit_btn'));}
addEventListener('jf-language',()=>{runWords();if(typeof paidLook==='function')paidLook();if(typeof poll==='function')poll();});   // R55-3: Svenska chosen, repaint Search and the status word at once
function stopMode(on){if(on){SEGO.disabled=false;SEGO.classList.add('stopmode');if(SEGO.innerHTML!==STOPHTML()){SEGO.innerHTML=STOPHTML();SEGO.title=_tx('dash.run.stop_title');}}
 else if(SEGO.classList.contains('stopmode')){SEGO.classList.remove('stopmode');SEGO.innerHTML=SEHTML;SEGO.title=SETITLE;runWords();}}
function stopSearch(){
 if(!confirm(_tx('dash.run.stop_q')+'\\n\\n'+_tx('dash.run.stop_lost')
  +(paidStep?'\\n\\n'+_tx('dash.run.stop_paid'):''))){return;}
 api('/api/stop',{}).then(()=>poll());}
// the paid switch and the main button say, in words and colour, whether the search button spends money (the owner, 18 Nov 2026)
function paidLook(){if(!SEGO.classList.contains('stopmode'))SEGO.title=(srcPaid().length?_tx('dash.run.go_title'):_tx('dash.run.go_title_free'));const sw=$('#paid-sw');sw.classList.toggle('on',paidOn);sw.classList.toggle('off',!paidOn);sw.setAttribute('aria-checked',paidOn?'true':'false');
 sw.title=_tx('dash.run.paid_a')+' '+_tx('dash.run.paid_b')+' '+_tx('dash.run.paid_c')+(paidCap?' '+_tx('dash.run.paid_cap',{cap:paidCap.toFixed(2)}):'');
 sw.textContent=paidOn?_tx('dash.run.paid_on'):_tx('dash.run.paid_off');const t=$('#se-go-t');const sh=$('#se-go-s');if(sh)sh.textContent=_tx('vocab.search_short');if(t&&!SEGO.classList.contains('stopmode'))t.textContent=srcPaid().length?_tx('vocab.search_everything'):_tx('vocab.search_everything_free');}
$('#paid-sw').onclick=()=>{if(busy){alert(_tx('dash.run.paid_busy'));return;}
 api('/api/paid/toggle',{on:!paidOn}).then(r=>{if(r&&r.confirm){if(confirm(_tx('dash.run.paid_rearm',{sites:r.confirm.map(s=>({linkedin:'LinkedIn',indeed:'Indeed',glassdoor:'Glassdoor'})[s]||s).join(', ')})))return api('/api/paid/toggle',{on:true,confirmed:true});return r;}return r;}).then(r=>{if(r&&r.error)alert(r.error);poll();});};
function paint(s){if(s.refused&&typeof toast==='function')toast(s.refused,null);if(chain&&!s.running&&!s.elsewhere){chain=false;setTimeout(nextPaid,0);}busy=s.running;lock(s.running);paidStep=s.paid_step===true;stopMode(s.running||!!s.elsewhere);const wasPaid=paidOn;paidOn=s.paid===true;if(paidOn&&!wasPaid&&$('#src-none').textContent===_tx('src.paid_off'))srcNone(false);paidCap=s.paid_cap||0;paidLook();$('#in-check').hidden=s.paid!==true;if(!paidOn&&wasPaid&&nonce){nonce='';$('#li-go').hidden=true;}
 const displayLabel=s.label_text||s.label;
 // the pill stays short so the Run bar keeps one row; which search is running is said on the progress line underneath
 state(s.running?_tx('vocab.status_running',{n:s.seconds}):(s.label?(displayLabel+': '+(s.code===0?(searchDown()?_tx('dash.run.s_problem'):_tx('dash.run.s_finished')):s.stopped?_tx('dash.run.s_stopped'):_tx('dash.run.s_problem'))):_tx('vocab.status_ready')),
  s.running?'run':(s.label&&s.code!==0&&s.code!==null&&!s.stopped)?'bad':'');
 const pr=s.progress||{};$('#ctl-prog').hidden=!(s.running||(s.label&&(s.log||s.failed_text)));
 $('#ctl-prog .bar i').style.width=(s.running?(pr.pct||2):100)+'%';$('#ctl-step').textContent=(s.paid_line&&!s.running?s.paid_line+' ':'')+(s.running?(s.stopping?_tx('dash.run.stopping'):displayLabel+' - '+(pr.key?_tx(pr.key,pr.args):(pr.text||_tx('dash.run.starting')))):(s.code===0?(searchDown()?(downSites()?_tx('dash.run.down_sites'):_tx('dash.run.down')):_tx('dash.run.done')):s.stopped?_tx('dash.run.you_stopped'):(s.failed_text||_tx('dash.run.problem'))));
 if(s.log){$('#ctl-log').textContent=s.log;$('#ctl-log').hidden=!(showLog||(!s.running&&s.code!==0&&s.code!==null&&!s.stopped));if(!$('#ctl-log').hidden)$('#ctl-log').scrollTop=1e9;}
 // one status pill: green Ready when Gmail, Apify and the local AI are all fine; otherwise it says what is not, the advice
 // shows beside it, and the full detail is the pill's tooltip
 if(s.conn){const c=s.conn,p=[];
  // U-18: Gmail and Apify are optional extras, so a missing one is not a warning on every screen (it stays in the pill's tooltip)
  // second batch item 12: the line keeps to the short instruction; the cause and the full advice are in the tooltip
  if(!c.ai&&!c.ai_off)p.push([_tx('dash.run.ai_down'),(c.ai_fix?c.ai_fix.split(/[;(]/)[0].trim():_tx('dash.run.see_tip'))+' - '+_tx('dash.run.works_without')]);
  $('#ctl-state').title=_tx('dash.run.tip_gmail',{state:c.gmail?_tx('dash.run.connected'):_tx('dash.run.not_connected')})+'\\n'+_tx('dash.run.tip_apify',{state:c.apify?_tx('dash.run.connected'):_tx('dash.run.not_connected')})
   +'\\n'+_tx('dash.run.tip_ai',{state:c.ai?_tx('dash.run.ai_running'):c.ai_off?_tx('dash.run.ai_off'):(c.ai_why||_tx('dash.run.ai_notrunning'))+(c.ai_fix?'. '+c.ai_fix+' '+_tx('dash.run.ai_extra'):'')})+p.map(x=>'\\n'+x[0]+' - '+x[1]).join('');
  if(!s.running&&p.length&&$('#ctl-state span').textContent===_tx('vocab.status_ready'))state(p.length===1?p[0][0]:_tx('dash.run.conn_missing',{n:p.length}),'warn');
  if(window.JF_GMAIL_OFF!==!c.gmail){window.JF_GMAIL_OFF=!c.gmail;if(window.drawNext)drawNext();}   // the 'Waiting for you' line
  if(JSON.stringify(c)!==JSON.stringify(window.JF_CONN)){window.JF_CONN=c;if(typeof st!=='undefined'&&st.tab==='profile'&&typeof render==='function'&&!connTyping())render();}   // Settings > 5. Connections
  $('#ctl-conn').textContent=s.running?'':p.map(x=>(p.length>1?x[0]+': ':'')+x[1]).join(' \\u00b7 ');}
 // version 3, stage D: a search this page did not start (the morning search, a command window) holds the search
 // lock - the buttons wait, the pill says so; when it has finished the page reloads (now, or when you are back on it)
 if(s.elsewhere){const e=s.elsewhere,mins=Math.max(0,Math.round((Date.now()/1000-e.started)/60));busy=true;lock(true);
  state(_tx('dash.run.else_running',{mins}),'run');$('#ctl-prog').hidden=false;$('#ctl-prog .bar i').style.width='50%';
  $('#ctl-step').textContent=e.by==='the scheduled search'?_tx('dash.run.else_sched'):_tx('dash.run.else_other',{by:e.by||'Job Finder'});}
 // logging fix 2: a marks.json or learned.json that could not be read was set aside (never written over); said here in
 // red until the damaged copy is moved or deleted
 const dmg0=(s.damaged||[]).map(f=>{const m=f.split('.')[0]+'.json';return '<p><b>'+_tx('dash.run.dmg_head',{m})+'</b> '+_tx('dash.run.dmg_body',{f})+' '+(m==='marks.json'?_tx('dash.run.dmg_marks')
  :_tx('dash.run.dmg_other'))+' '+_tx('dash.run.dmg_tail')+'</p>'
  // second batch item 8: offer to put back the newest good copy - only on your yes
  +((o=>o&&o.backup?'<p><button class="btn small" data-repair="'+f+'">'+_tx('dash.run.dmg_put',{when:o.when,count:o.count,what:m==='marks.json'?_tx('dash.run.dmg_marks_w'):_tx('dash.run.dmg_entries_w')})+'</button></p>':'')
   ((s.repair||[]).find(x=>x.damaged===f)));}).join('');
 (s.notices||[]).forEach(n=>{if(n.kind==='answers_set_aside')window._jfNotes=(window._jfNotes||[]).concat([_tx('dash.run.answers_aside')]);if(n.kind==='settings_restored')window._jfNotes=(window._jfNotes||[]).concat([n.when?_tx('dash.run.cfg_back',{when:n.when}):_tx('dash.run.cfg_none')]);});   // E9-04: said once, until OK
 const dmg=dmg0+(s.updated?'<p>'+_tx('dash.run.updated')+' <button class="btn small" data-restart="1">'+_tx('dash.run.updated_btn')+'</button></p>':'')+(window._jfNotes||[]).map((t,i)=>'<p>'+t+' <button class="btn small" data-note="'+i+'">'+_tx('dash.run.cfg_ok')+'</button></p>').join('');
 const cut=s.cut_off?'<p>'+_tx('dash.run.cut_off')+'</p>':'';
 if($('#ctl-damaged').innerHTML!==cut+dmg)$('#ctl-damaged').innerHTML=cut+dmg;
 const own=wasRunning&&!s.running;
 if(own)finished(s);
 else if(lastSeen!==null&&s.last_search&&s.last_search!==lastSeen&&!s.running&&!s.elsewhere){
  try{sessionStorage.setItem('jobfinder-finished',JSON.stringify({text:_tx('dash.run.new_outside'),at:Date.now()}));}catch(e){}
  if(document.hasFocus())setTimeout(()=>location.reload(),1200);else reloadWaiting=true;}
 if(s.last_search)lastSeen=s.last_search;
 // the automatic backup (setting and newest copy) for Settings > 4. Reminders
 if(s.auto_backup&&JSON.stringify(s.auto_backup)!==JSON.stringify(window.JF_AUTOBACKUP)){window.JF_AUTOBACKUP=s.auto_backup;if(typeof st!=='undefined'&&st.tab==='profile'&&typeof render==='function'&&!connTyping())render();}
 // D-34: the in-app timer. A timed search missed while Job Finder was closed is asked about here, once (the words come from the status, packs/timer_copy.json)
 if(s.timer){window.JF_TIMER=s.timer;const tc=(k,o)=>String(s.timer.copy[k]).replace(/\\{(\\w+)\\}/g,(_,n)=>o[n]),box=$('#ctl-timer'),at=s.timer.ask;
  if(!at){box.hidden=true;box.replaceChildren();delete box.dataset.ask;}
  else if(box.dataset.ask!==at){box.dataset.ask=at;box.replaceChildren();const q=document.createElement('span');q.textContent=tc('ask',{time:at.slice(11,16)});box.appendChild(q);
   for(const [run,key] of [[true,'run_now'],[false,'not_now']]){const b=document.createElement('button');b.className='btn small';b.dataset.timerask=run?'1':'0';b.textContent=tc(key,{});box.appendChild(b);}
   box.hidden=false;}}
 // Settings > 4. Reminders shows the in-app timer (window.JF_TIMER) and, from Task Scheduler, only whether this install still has an old own entry (window.JF_SCHEDULE.own_task)
 if(s.schedule&&JSON.stringify(s.schedule)!==JSON.stringify(window.JF_SCHEDULE)){window.JF_SCHEDULE=s.schedule;if(typeof st!=='undefined'&&st.tab==='profile'&&typeof render==='function'&&!connTyping())render();}
 // logging fix 5: the newest scheduled run (time and result) for the same panel
 if(JSON.stringify(s.scheduled_last||null)!==JSON.stringify(window.JF_SCHEDLAST===undefined?undefined:window.JF_SCHEDLAST)){window.JF_SCHEDLAST=s.scheduled_last||null;if(typeof st!=='undefined'&&st.tab==='profile'&&typeof render==='function'&&!connTyping())render();}
 // second batch item 5: errors written in the last 24 hours, for the bell
 if(JSON.stringify(s.errors_24h||[])!==JSON.stringify(window.JF_ERRORS24||[])){window.JF_ERRORS24=s.errors_24h||[];if(window.drawBell)drawBell();}
 wasRunning=s.running;}
let lastSeen=null;
// a redraw would empty a key box you are typing in: wait until it is empty again
function connTyping(){return [...document.querySelectorAll('input[data-connkey]')].some(i=>i.value);}
// version 3, stage C: when a search started here finishes, a browser notification if you are in another window or tab
// ('Search finished: 3 new matches'). The page reloads only when you are back on it (document.hasFocus, not
// document.hidden: a window behind another app still counts as visible), so clicking the notification lands on the
// new results. The browser asks once for permission, when you start a search. Only while Job Finder is open.
let reloadWaiting=false;
function searchDown(){try{return JSON.parse(document.getElementById('data').textContent).search_down===true;}catch(e){return false;}}   // H1: no source answered (page.py)
function downSites(){try{return JSON.parse(document.getElementById('data').textContent).search_down_kind==='sites';}catch(e){return false;}}   // every site answered with a fault of its own (503): not the internet
function finishedText(s){const m=s.summary;if(s.stopped)return _tx('dash.run.you_stopped');if(s.code!==0)return _tx('dash.run.fin_problem');
 if(m&&m.down&&m.down_kind==='sites')return _tx('dash.run.fin_down_sites');
 if(m&&m.down)return _tx('dash.run.fin_down');
 if(m&&m.empty)return _tx('dash.run.fin_empty',{when:m.kept_from||''});   // AZ-6.F5: no source gave a single advert; the last list is kept
 if(searchDown())return downSites()?_tx('dash.run.fin_down_sites'):_tx('dash.run.fin_down');
 if(!m)return _tx('dash.run.fin_done');
 return m.new?((m.new===1?_tx('dash.run.fin_new_one'):_tx('dash.run.fin_new_many',{n:m.new}))+(m.good?', '+_tx('dash.run.fin_good',{n:m.good}):'')+'.'):_tx('dash.run.fin_none');}
function finished(s){
 const reload=s.code===0&&s.reload;
 if(reload)try{sessionStorage.setItem('jobfinder-finished',JSON.stringify({text:finishedText(s),at:Date.now()}));}catch(e){}
 if(s.search&&!document.hasFocus()&&window.Notification&&Notification.permission==='granted'){
  try{const n=new Notification(s.code===0?_tx('dash.run.note_done'):_tx('dash.run.note_stop'),{body:finishedText(s),tag:'jobfinder-search'});
   n.onclick=()=>{window.focus();n.close();if(reloadWaiting)location.reload();};}catch(e){}}
 if(!reload)return;
 if(document.hasFocus())setTimeout(()=>location.reload(),1200);else reloadWaiting=true;}
window.addEventListener('focus',()=>{if(reloadWaiting)setTimeout(()=>location.reload(),300);});
// A key added to JF_CTL later must be new: R118-1 reused `sync` and replaced the marks saver, so no mark was saved. A reused key stops the page with an error at once.
const addCtl=o=>{for(const k in o){if(k in window.JF_CTL)throw new Error('JF_CTL.'+k+' already exists');}Object.assign(window.JF_CTL,o);};
addCtl({finished:finished,finishedText:finishedText,waiting:()=>reloadWaiting,status:()=>api('/api/status'),seen:()=>api('/api/status').then(s=>{if(s&&s.last_search)lastSeen=s.last_search;}).catch(()=>{})});   // for the browser checks
function askNotify(){try{if(window.Notification&&Notification.permission==='default')Notification.requestPermission();}catch(e){}}
function state(t,c){$('#ctl-state span').textContent=t;$('#ctl-state').className=c||'';}
function poll(){api('/api/status?notices=1').then(paint).catch(()=>{state(_tx('dash.run.closed'),'bad');});}
// 'More' is a small menu: it closes after a choice and on a click anywhere else
document.addEventListener('click',e=>{const q=e.target.closest('[data-timerask]');if(q){q.disabled=true;api('/api/schedule/ask',{run:q.dataset.timerask==='1'}).then(poll);}});
document.addEventListener('click',e=>{const m=$('.ctlmore');if(m&&m.open&&(!m.contains(e.target)||e.target.closest('.ctlmenu .btn')))m.open=false;});
runWords();setInterval(poll,1500);poll();
document.querySelectorAll('#ctl [data-act]').forEach(b=>b.onclick=()=>{if(b.dataset.act!=='redraw')askNotify();api('/api/run',{action:b.dataset.act}).then(paint);});   // Run bar only: the job cards use data-act too
let firstBoard='',nonce='',mode='li',paidOn=false,paidCap=0,queue=[],chain=false,viaPicker=false;   // viaPicker: the paid run was started from the Search button's source picker (not from a 'check cost' button)
let planSeq=0, repairFrom=null;
// one Search with a source picker (the owner, 26 Nov): what is ticked is remembered in this browser; a paid source is never ticked until the person ticks it, and every paid run still shows its cost and waits for a yes
const SRC={free:true,indeed:false,glassdoor:false};
try{const k=JSON.parse(localStorage.getItem('jf-sources')||'null');if(k&&typeof k==='object'&&typeof k.free==='boolean')SRC.free=k.free;}catch(e){}   // only the free tick is remembered: every visit starts with the paid sources unticked
function srcNone(on,key){const p=document.getElementById('src-none');if(!p)return;p.textContent=on?(key?_tx('src.paid_off'):_tx('src.none')):'';p.hidden=!on;}   // R95-4: a plain line under the button, no browser alert
function srcPaid(){try{return Object.keys(SRC).filter(k=>k!=='free'&&SRC[k]===true);}catch(e){return [];}}   // SRC is read before it exists on the first draw
document.querySelectorAll('[data-src]').forEach(c=>{c.checked=SRC[c.dataset.src]===true;c.addEventListener('change',()=>{SRC[c.dataset.src]=c.checked;try{localStorage.setItem('jf-sources',JSON.stringify({free:SRC.free}));}catch(e){}srcNone(false);paidLook();});});
function thenPaid(){return mode!=='all'&&!chain&&viaPicker&&!SRC.free;}   // S8-16: assess the fetched paid jobs afterwards only for the last board of a Search-button run with Free unticked
function nextPaid(){const b=queue.shift();if(!b)return;const last=!queue.length;plan(last&&SRC.free?'all':'li',b==='linkedin'?undefined:b,b===firstBoard);}
$('#li-box').addEventListener('close',()=>{if(!$('#li-box').open){nonce='';planSeq++;}});   // Esc or a click beside it also discards a pending estimate
function resumeEstimate(){
 const kept=repairFrom;if(!kept)return;
 repairFrom=null;$('#li-return').hidden=true;
 // Let the setting's save finish rendering before its return address changes.
 setTimeout(()=>{if(location.hash!==kept.hash)location.hash=kept.hash;plan(...kept.args);},0);
}
$('#li-return').onclick=resumeEstimate;
window.addEventListener('jf-paid-fixed',e=>{if(repairFrom?.kind===e.detail)resumeEstimate();});
function repairInSettings(kind,args){
 repairFrom={kind,args,hash:location.hash||'#/decide'};
 $('#li-box').hidden=true;$('#li-return').hidden=false;
 location.hash='#/settings/sources';
 const focus=tries=>{if(!repairFrom||repairFrom.kind!==kind||location.hash!=='#/settings/sources')return;
  const field=$(kind==='key'?'#conn-apify input[data-connkey]':'#paidcard input[data-pdcap]');
  if(field){field.scrollIntoView({block:'center'});field.focus({preventScroll:true});}else if(tries)setTimeout(()=>focus(tries-1),100);};
 setTimeout(()=>focus(20),0);
}
function showEstimateFeedback(r,args){
 const cost=r.cost,known=Number.isFinite(cost?.estimated_usd)&&cost.estimated_usd>=0&&Number.isFinite(cost.limit_usd)&&cost.limit_usd>0;
 $('#li-cost').hidden=!known;
 if(known){$('#li-cost-text').textContent=_tx('li.plan.headroom',{estimate:cost.estimated_usd.toFixed(2),limit:cost.limit_usd.toFixed(2)});
  $('#li-meter').max=cost.limit_usd;$('#li-meter').value=Math.min(cost.estimated_usd,cost.limit_usd);}
 const box=$('#li-repair');box.replaceChildren();
 for(const kind of r.repair||[]){
  const button=document.createElement('button');button.type='button';button.className='btn small ghost';button.dataset.paidRepair=kind;
  button.textContent=kind==='key'?_tx('li.plan.connect_key'):_tx('li.plan.edit_limit');
  button.onclick=()=>repairInSettings(kind,args);box.append(button);
 }
 for(const issue of r.places||[]){
  const form=document.createElement('form');form.className='words-add';
  const label=document.createElement('label'),input=document.createElement('input'),save=document.createElement('button'),notice=document.createElement('span');
  label.append(issue.notice+' ',input);input.value=issue.place;input.maxLength=100;input.required=true;
  input.placeholder=_tx('li.plan.fix_place_hint');save.className='btn small';save.textContent=_tx('li.plan.fix_place');notice.setAttribute('role','status');
  form.append(label,save,notice);box.append(form);
  form.onsubmit=e=>{e.preventDefault();save.disabled=true;$('#li-go').disabled=true;
   api('/api/li/place',{board:args[1]||'linkedin',id:issue.id,place:input.value}).then(result=>{
    if(result?.ok)plan(...args);else notice.textContent=result?.error||_tx('dash.run.no_answer');
   }).catch(()=>{notice.textContent=_tx('dash.run.no_answer');}).finally(()=>{save.disabled=false;$('#li-go').disabled=false;});};
 }
}
// 'Search everything': show what the paid LinkedIn part would cost; on yes, it runs and then the full search follows
function plan(m,brd,first){const seq=++planSeq,args=[m,brd,first];mode=m;nonce='';srcNone(false);$('#li-go').hidden=true;
 const show=r=>{if(seq!==planSeq)return;nonce=r.nonce||'';$('#li-text').textContent=r.text;showEstimateFeedback(r,args);$('#li-box').hidden=false;
 _put('#li-h',_tx('li.plan.title_for',{board:brd==='indeed'?'Indeed':brd==='glassdoor'?'Glassdoor':'LinkedIn'}));
 $('#li-go').hidden=!nonce;$('#li-go').textContent=m==='all'?_tx('dash.run.li_go_all'):brd==='indeed'?_tx('dash.run.li_go_indeed'):brd==='glassdoor'?_tx('dash.run.li_go_glassdoor'):_tx('dash.run.li_go');
 $('#li-skip').hidden=m!=='all';};
 api('/api/li/plan',Object.assign(brd?{board:brd}:{},first?{first:true}:{})).then(show).catch(()=>show({text:_tx('dash.run.no_answer')}));}
$('#se-go').onclick=()=>{if(SEGO.classList.contains('stopmode')){stopSearch();return;}
 const P=srcPaid();
 if(!P.length){if(!SRC.free){srcNone(true);return;}srcNone(false);api('/api/run',{action:'search'}).then(paint);return;}
 queue=P.slice();firstBoard=queue[0];chain=false;viaPicker=true;nextPaid();};   // The estimate can offer repairs while paid searches are off, but cannot switch them on.
$('#in-check').onclick=()=>{viaPicker=false;plan('li','indeed',true);};
$('#gd-check').onclick=()=>{viaPicker=false;plan('li','glassdoor',true);};
// More > Back up Job Finder: one dated zip on the Desktop (jf/backup.py); the answer says where and what is not in it
$('#bk-go').onclick=()=>{const b=$('#bk-go');b.disabled=true;b.textContent=_tx('dash.run.bk_busy');
 const say=t=>typeof toast==='function'?toast(t,null):alert(t);   // R43-3: the answer is on the page (the browser's alert box left no trace); the Restore list then looks again
 api('/api/backup',{}).then(r=>{say(String(r.text||r.error||_tx('dash.run.no_answer')).split(String.fromCharCode(10))[0]);window.dispatchEvent(new Event('jf-backup-made'));}).catch(()=>say(_tx('dash.run.bk_failed')))
 .finally(()=>{b.disabled=false;b.textContent=_tx('dash.run.bk_btn');});};
// More > Check everything (second batch item 7): one plain answer per thing Job Finder depends on; nothing is spent
function check(){const b=$('#ck-go'),a=$('#ck-again'),d=$('#ck-box');b.disabled=a.disabled=true;if(!d.open)d.showModal();$('#ck-list').innerHTML='';
 $('#ck-sum').textContent=_tx('dash.run.ck_wait');const esc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
 api('/api/check',{}).then(r=>{if(!r||!r.items){$('#ck-sum').textContent=(r&&r.error)||_tx('dash.run.no_answer');return;}$('#ck-sum').textContent=r.summary;
  $('#ck-list').innerHTML=r.items.map(x=>'<li class="'+esc(x.state)+'"><i></i><b>'+esc(x.name)+'</b><span>'+esc(x.text)+'</span></li>').join('');})
 .catch(()=>{$('#ck-sum').textContent=_tx('dash.run.ck_failed');}).finally(()=>{b.disabled=a.disabled=false;});}
// second batch item 8: put back a damaged file's newest good copy - never on its own, only after this yes
$('#ctl-damaged').addEventListener('click',e=>{if(e.target.closest('[data-restart]')){const r=$('#restart');if(r)r.click();return;}const k=e.target.closest('[data-note]');if(k){(window._jfNotes||[]).splice(+k.dataset.note,1);$('#ctl-damaged').innerHTML=(window._jfNotes||[]).map((t,i)=>'<p>'+t+' <button class="btn small" data-note="'+i+'">'+_tx('dash.run.cfg_ok')+'</button></p>').join('');return;}
const b=e.target.closest('[data-repair]');if(!b)return;const f=b.dataset.repair,m=f.split('.')[0]+'.json';
 if(!confirm(_tx('dash.run.rep_q',{m})+'\\n\\n'+(m==='marks.json'?_tx('dash.run.rep_marks')+' ':'')
  +_tx('dash.run.rep_body',{m,f})))return;
 b.disabled=true;api('/api/repair',{damaged:f}).then(r=>alert(r.text||r.error||_tx('dash.run.no_answer'))).catch(()=>{}).finally(()=>{b.disabled=false;poll();});});
$('#ck-go').onclick=()=>{const m=$('.ctlmore');if(m)m.open=false;check();};$('#ck-again').onclick=check;$('#ck-no').onclick=()=>$('#ck-box').close();
$('#ck-box').addEventListener('click',e=>{if(e.target===e.currentTarget){const r=e.currentTarget.getBoundingClientRect();
 if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.currentTarget.close();}});   // a click beside it closes it
$('#li-no').onclick=()=>{queue=[];nonce='';$('#li-box').hidden=true;};
$('#li-skip').onclick=()=>{queue=[];nonce='';$('#li-box').hidden=true;api('/api/run',{action:'search'}).then(paint);};
$('#li-go').onclick=()=>{if(!nonce)return;askNotify();chain=queue.length>0;const n=nonce;nonce='';$('#li-box').hidden=true;api('/api/li/run',{nonce:n,then_search:mode==='all',then_paid:thenPaid()}).then(paint);};
$('#restart').onclick=()=>{
  send('/api/restart',{},'Restart').then(j=>{
    if(!j.ok){if(j.error)alert(j.error);return;}
    document.body.insertAdjacentHTML('afterbegin','<p id="rs-msg" style="padding:8px">'+_tx('dash.run.restarting')+'</p>');
    // first wait until the old copy has stopped answering, then until the new one answers (any answer: it has a new token)
    let tries=0,down=false;
    const again=()=>{if(tries>60)$('#rs-msg').textContent=_tx('dash.run.no_return');else setTimeout(wait,500);};
    const wait=()=>{tries++;fetch('/api/status').then(()=>{if(down)location.reload();else again();},()=>{down=true;again();});};
    setTimeout(wait,500);
  }).catch(()=>{});
};
// re-review E3 (1 Dec): a page that was refused as older than a delete or replace reloaded at once; say so after the load, and that the last change must be done again
try{if(sessionStorage.getItem('jf-stale-note')){sessionStorage.removeItem('jf-stale-note');setTimeout(()=>failMsg(_tx('ctl.stale_page')),700);}}catch(e){}
$('#quit').onclick=()=>{if(confirm(_tx('dash.run.quit_q'))){api('/api/quit',{}).then(()=>{document.body.insertAdjacentHTML('afterbegin','<p style="padding:8px">'+_tx('dash.run.stopped')+'</p>');});}};
})();</script>"""


# ---- Settings ('What I'm looking for'): the title and function lists in config.json, editable from the dashboard
PROFILE_LISTS = [   # (key in config.json, where it lives, label)
    ("target_roles", "", "Job titles I'm looking for (they also make the LinkedIn searches)"),
    ("executive_titles", "matching", "Words that make a title executive level"),
    ("senior_titles", "matching", "Words that make a title director / head level"),
    ("general_management_titles", "matching", "General management titles (count without a function)"),
    ("strong_commercial_functions", "matching", "Functions I want"),
    ("commercial_functions", "matching", "Related areas that also count"),
    ("other_functions", "matching", "Functions I don't want (unless a wanted function is also in the title)"),
    ("technology_executive_titles", "matching", "Technology leadership: executive titles"),
    ("technology_director_titles", "matching", "Technology leadership: director / head titles"),
    ("excluded_titles", "matching", "Never these (junior or wrong roles)"),
]


EVERYDAY = {"target_roles", "excluded_titles"}     # shown first on the settings page; the other word lists are 'Advanced'


_WRITE_LOCK = profile_write_lock()


def write_keeping_endings(path, text):
    """Write a settings file the way it already is: Windows (CRLF) or Unix (LF) line endings. Otherwise saving one
    setting changes every line of the file (config.json has CRLF, employers.json LF). Via a temporary file."""
    try:                                                   # a refused read must not turn a CRLF file into LF: it is tried again (review of bdfa7fbd)
        nl = "\r\n" if b"\r\n" in safefile._retry(lambda: path.read_bytes()[:4000]) else "\n"
    except FileNotFoundError:
        nl = "\n"
    path.parent.mkdir(parents=True, exist_ok=True)         # the profile folder may not exist yet (first save from the dashboard)
    with _WRITE_LOCK:                                      # R61-28: requests arrive at the same time; one temporary file shared by two saves left a doubled tail
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            tmp.write_text(text, encoding="utf-8", newline=nl)
            safefile._retry(lambda: tmp.replace(path))      # Windows refuses the replace while another request reads or copies the file: tried again every few ms for up to 4 s (saves are rare, readers many)
        finally:
            tmp.unlink(missing_ok=True)


def _cfg():
    from jf.profile import cv_summary
    p = paths.P("config.json")
    try:
        d = json.loads(safefile._read_retry(p))
        if isinstance(d, dict):
            return cv_summary.migrate(p, d)
    except ValueError:
        pass
    safefile.heal_config(p)                  # E9-04: damaged settings are put back from the newest good copy
    return cv_summary.migrate(p, json.loads(safefile._read_retry(p)))


LEVELS = {"High": 20, "Medium": 13, "Low": 7, "Off": 0}       # industry priority -> points in the match score


def level_of(points):
    return "Off" if not points else "High" if points >= 18 else "Medium" if points >= 11 else "Low"


def _list_labels(lang=None):
    """The label of each word list on Settings > What I am looking for, in the profile's language."""
    from jf import i18n
    return {
        "target_roles": i18n.t("plist.target_roles", lang),
        "executive_titles": i18n.t("plist.executive_titles", lang),
        "senior_titles": i18n.t("plist.senior_titles", lang),
        "general_management_titles": i18n.t("plist.general_management_titles", lang),
        "strong_commercial_functions": i18n.t("plist.strong_commercial_functions", lang),
        "commercial_functions": i18n.t("plist.commercial_functions", lang),
        "other_functions": i18n.t("plist.other_functions", lang),
        "technology_executive_titles": i18n.t("plist.technology_executive_titles", lang),
        "technology_director_titles": i18n.t("plist.technology_director_titles", lang),
        "excluded_titles": i18n.t("plist.excluded_titles", lang),
    }

def profile_get(cfg=None):
    cfg = cfg or _cfg()
    from jf import i18n
    lang = i18n.language(cfg)
    labels = _list_labels(lang)
    lists = [{"key": k, "label": labels.get(k, label), "items": list((cfg.get(where) if where else cfg).get(k, []) if where else cfg.get(k, [])),
              "everyday": k in EVERYDAY}
             for k, where, label in PROFILE_LISTS]
    # places: each area's place names (Stockholm area: Stockholm, Solna, Kista ...), editable like the other lists
    lists += [{"key": "area:" + a["name"], "label": i18n.t("plist.area", lang, name=a["name"], market=a["market"]), "name": a["name"], "market": a["market"], "items": list(a.get("match", [])),
               "everyday": True}
              for a in cfg.get("areas", []) if a.get("in_scope", True)]
    return {"lists": lists,
            "intl": {m: bool(p.get("require_international_scope")) for m, p in cfg.get("locations", {}).items()},
            "paid": _paid_on(cfg), "paid_cap": _paid_cap(cfg),
            "industries": [{"name": g["name"], "level": level_of(g.get("points", 0)), "points": g.get("points", 0),
                            "terms": len(g.get("terms", []))} for g in cfg.get("matching", {}).get("industries", [])]}


def _with(cfg, lists, intl=None, industries=None, paid=None):
    import copy
    new = copy.deepcopy(cfg)
    clean = lambda xs: list(dict.fromkeys(str(x).strip() for x in xs if str(x).strip()))[:400]
    for k, where, _ in PROFILE_LISTS:
        if isinstance(lists.get(k), list):
            (new[where] if where else new)[k] = clean(lists[k])
    for a in new.get("areas", []):
        if isinstance(lists.get("area:" + a["name"]), list):
            a["match"] = clean(lists["area:" + a["name"]]) or a.get("match", [])   # an area never ends up with no places
    # `paid` is accepted and ignored: the paid choice lives in Search sources (jf/paid_rule.py); a stale value from an open page must never overwrite it (review 0445, finding 1)
    for m, on in (intl or {}).items():
        if m in new.get("locations", {}):
            new["locations"][m]["require_international_scope"] = bool(on)
    for g in new.get("matching", {}).get("industries", []):
        lvl = (industries or {}).get(g["name"])
        if lvl in LEVELS and lvl != level_of(g.get("points", 0)):
            g["points"] = LEVELS[lvl]
    return new


def profile_preview(lists):
    """Re-run the title screen with the edited lists over every title the last search saw (kept and rejected) and
    report what would change. Honest limit: the full assessment of a newly accepted title happens at the next search."""
    from jf.core import csv_safe
    from jf.profile.geo import Geo
    from jf.matching import Matcher
    cfg = _cfg()
    employers = json.loads((paths.P("employers.json")).read_text(encoding="utf-8")) if (paths.P("employers.json")).exists() else {}
    after = _with(cfg, lists)
    old_m, new_m = Matcher(cfg, employers, Geo(cfg), ""), Matcher(after, employers, Geo(after), "")
    seen = {}
    try:
        for v in advert_store.last_jobs():
            seen[(v["title"], v["employer"])] = v.get("location", "")
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError) as e:
        errlog.warn("Preview changes: reading last_results.json", e)
    try:
        with (paths.P("rejected.csv")).open(encoding="utf-8-sig", newline="") as fh:
            for r in csv_safe.dict_reader(fh):          # the apostrophe that keeps a formula from running is taken off again
                seen.setdefault((r.get("Job title") or "", r.get("Employer") or ""), r.get("Location") or "")
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        errlog.warn("Preview changes: reading rejected.csv", e)
    gained, lost = [], []
    for (title, employer), loc in seen.items():
        a, b = old_m.screen({"title": title, "employer": employer}), new_m.screen({"title": title, "employer": employer})
        if a and not b:
            gained.append(f"{title} - {employer}")
        elif b and not a:
            lost.append(f"{title} - {employer} ({b})")
    return {"titles_checked": len(seen), "gained": len(gained), "lost": len(lost),
            "gained_examples": sorted(gained)[:12], "lost_examples": sorted(lost)[:12]}


def profile_save(lists, intl=None, industries=None, paid=None):
    import shutil
    from datetime import datetime
    cfg = _cfg()
    backup = paths.P(f"config.backup-{datetime.now():%Y%m%d-%H%M%S}.json")
    config_secrets.copy_redacted(paths.P("config.json"), backup)
    new = _with(cfg, lists, intl, industries, paid)
    write_keeping_endings(paths.P("config.json"), json.dumps(new, indent=2, ensure_ascii=False))
    note = ""
    if new.get("target_roles") != cfg.get("target_roles"):
        try:                                   # the LinkedIn searches follow your titles (custom searches and on/off kept)
            from jf import linkedin_search, search_menu, searches
            c, cv_terms = search_menu._profile()
            _, msg = searches.regenerate(c, cv_terms, published=linkedin_search.settings(c)["published_within"])
            note = "LinkedIn searches regenerated: " + msg
        except Exception as e:
            note = f"LinkedIn searches not regenerated ({type(e).__name__}: {e})"
    return {"ok": True, "backup": backup.name, "note": note}


def looking_call(what, b):
    """'What I'm looking for' (jf/matching/looking_for.py): get the saved answers + starting sets, draft from the CV (the LOCAL AI only), preview what
    would match on the last search (writes nothing), save (a dated backup first, through profile_save)."""
    from jf.matching import looking_for as lf
    b = b if isinstance(b, dict) else {}
    cfg = _cfg()
    if what == "get":
        saved = cfg.get("looking") or {}
        ans = lf.clean_answers(dict(saved, roles=cfg.get("target_roles", [])))      # the titles in config.json are the truth; edits under Titles and places show here
        ans["places"] = [a.get("name") for a in cfg.get("areas", []) if a.get("in_scope", True) and a.get("name")] if not saved.get("places") else ans["places"]
        if not ans.get("direction"):                                  # "Stay in my field" is pre-selected only when a CV was read (S4 E2); with none, nothing is chosen
            try:
                from jf.cv import manager as _cvm
                ans["direction"] = "stay" if _cvm.overview(cfg) else ""
            except Exception as e:                                    # noqa: BLE001 - no CV list: nothing chosen
                errlog.warn("looking-for page: reading the CV list", e, "No direction was pre-selected.")
                ans["direction"] = ""
        from jf import setup_api
        levels = setup_api._starter()["levels"]                      # U-17: the same four levels as the wizard
        ans["level"] = str((saved or {}).get("level") or "") if str((saved or {}).get("level") or "") in {l["id"] for l in levels} else ""
        try:                                                          # "hides N" per step, from the last search (none yet: no numbers)
            last = advert_store.last_jobs()
        except (OSError, ValueError):
            last = []
        from jf import levels as _lv
        hides = _lv.hides_by_level([{"title": j.get("title", ""), "text": (j.get("description") or "")[:3000]} for j in last], [l["id"] for l in levels]) if last else {}
        try:                                                          # the Leave out line: words and employers (read only)
            from jf.core import load_json
            excluded = [e for e in (load_json(paths.P("employers.json"), {}) or {}).get("excluded", []) if e]
        except Exception as e:                                        # noqa: BLE001 - no file or an odd one: no number
            errlog.warn("looking-for page: reading the Leave out list", e, "No number was shown.")
            excluded = []
        emps = len(excluded)
        gone = lf.hidden_by_leave_out([{"title": j.get("title", ""), "text": (j.get("description") or "")[:3000], "employer": j.get("employer", "")} for j in last],
                                      ans.get("deal_breakers") or [], excluded) if last else None
        from jf import i18n
        lang = i18n.language(cfg)                                     # sv14e: the field words come from the catalogue rows the page already uses
        fields = [dict(f, label=i18n.t("set.lk.f." + f["key"] + ".label", lang), help=i18n.t("set.lk.f." + f["key"] + ".help", lang),
                       example=i18n.t("set.lk.f." + f["key"] + ".example", lang)) for f in lf.FIELDS]
        directions = [(k, i18n.t("set.lk.dir." + k, lang)) for k, _w in lf.DIRECTIONS]
        return {"answers": ans, "fields": fields, "directions": directions, "levels": [dict(l, label=i18n.t("set.lk.level." + str(l.get("id")), lang)) if i18n.t("set.lk.level." + str(l.get("id")), lang) != "set.lk.level." + str(l.get("id")) else l for l in levels], "hides": hides,
                "left_out": {"words": len(ans.get("deal_breakers") or []), "employers": emps, "hides": gone}}
    if what == "draft":
        from jf.cv import tailor
        from jf.matching import read_cv
        from jf.ai import providers as ai_providers
        if not ai_providers.local_url((cfg.get("ollama") or {}).get("url")):          # the CV goes to the AI on THIS PC only
            return {"ok": False, "fallback": "own", "reason": "Your AI address is not on this PC, so your CV was not sent. Type your roles in the boxes instead."}
        text, _, note = read_cv(cfg)
        if not text:
            return {"ok": False, "fallback": "own", "reason": f"Your CV could not be read ({note}). Type your roles in the boxes instead."}
        return lf.draft_from_cv(text, lambda prompt: tailor._ask_ai(cfg, prompt))      # the local AI on this PC; nothing else is ever asked
    if what == "suggest":                 # S4 E8 on the Settings page: roles you could move to, with the skills they share (every direction but Stay)
        from jf import setup_api, role_ideas, bank as _bank
        if not setup_api._suggestion_directions((cfg.get("looking") or {}).get("direction")):
            return {"suggestions": []}
        from jf.matching import read_cv
        text = (read_cv(cfg) or ("", "", ""))[0]
        try:
            evidence = [st["text"] for st in _bank.confirmed(_bank.load(paths.profile_dir() / "evidence" / "bank.json"))]
        except (OSError, ValueError, KeyError, TypeError):
            evidence = []
        direction = (cfg.get("looking") or {}).get("direction")     # R-W2-1: each direction its own levels (Just starting out: first jobs only)
        return {"suggestions": role_ideas.explain(text, own_titles=list(cfg.get("target_roles") or []), evidence=evidence, direction=direction)["ideas"]}
    if what == "preview":
        try:
            jobs = advert_store.last_jobs()
        except (OSError, ValueError):
            jobs = []
        jobs = [{"title": j.get("title", ""), "text": (j.get("description") or "")[:3000], "city": j.get("market") or j.get("area") or "",
                 "location": j.get("location", "")} for j in jobs]
        ans = lf.clean_answers(b.get("answers"))
        ans["level"] = str((b.get("answers") or {}).get("level") or "") if isinstance(b.get("answers"), dict) else ""      # R73-2: the level is part of what would match
        return lf.preview(ans, jobs)
    if what == "save":
        import copy
        a = lf.clean_answers(b.get("answers"))
        from jf import setup_api
        levels = {l["id"]: l["label"] for l in setup_api._starter()["levels"]}
        chosen = str((b.get("answers") or {}).get("level") or "") if isinstance(b.get("answers"), dict) else ""
        a["level"] = chosen if chosen in levels else ""
        if a["level"]:
            a["seniority"] = levels[a["level"]]                      # the words the rest of the program reads (as the wizard writes them)
        elif a["seniority"] and a["seniority"] == levels.get(str((cfg.get("looking") or {}).get("level") or "")):
            a["seniority"] = ""                                      # MAIN3: a level taken away takes its own words with it (other words, e.g. drafted from the CV, stay)
        matching = cfg.get("matching") or {}
        before = [str(x).lower() for x in (cfg.get("looking") or {}).get("deal_breakers", [])]      # a deal-breaker you took out of the box leaves the search too
        kept = [x for x in matching.get("excluded_titles", []) if str(x).lower() not in before]
        lists = {"target_roles": a["roles"] or cfg.get("target_roles", []),
                 "excluded_titles": list(dict.fromkeys(kept + a["deal_breakers"]))}
        r = profile_save(lists)
        new = copy.deepcopy(_cfg())
        new["looking"] = dict(new.get("looking") or {}, **a)          # keeps what the wizard wrote that this page does not edit (stage)
        write_keeping_endings(paths.P("config.json"), json.dumps(new, indent=2, ensure_ascii=False))
        return r
    return {"error": "unknown action"}


# ---- 'Scoring' on the settings page: the weights, the outside-telecom rule, the match levels and the industry points
def _tx(key, lang):
    """A catalogue row in the profile's language (sv14e)."""
    from jf import i18n
    return i18n.t(key, lang)


SCORE_LABELS = {
    "executive": lambda lang: _tx("set.sc.l.executive", lang),
    "director": lambda lang: _tx("set.sc.l.director", lang),
    "regional": lambda lang: _tx("set.sc.l.regional", lang),
    "mid_level": lambda lang: _tx("set.sc.l.mid_level", lang),
    "team": lambda lang: _tx("set.sc.l.team", lang),
    "commercial": lambda lang: _tx("set.sc.l.commercial", lang),
    "strategic": lambda lang: _tx("set.sc.l.strategic", lang),
    "pnl": lambda lang: _tx("set.sc.l.pnl", lang),
    "international": lambda lang: _tx("set.sc.l.international", lang),
    "cv_match": lambda lang: _tx("set.sc.l.cv_match", lang),
    "preferred_employer": lambda lang: _tx("set.sc.l.preferred_employer", lang),
}      # the catalogue rows (sv14e); scoring_get says them in the profile's language


def scoring_get(cfg=None):
    from jf import i18n
    from jf.matching import OUTSIDE_CORE, SCORE_WEIGHTS
    cfg = cfg or _cfg()
    m = cfg.get("matching", {})
    w = {**SCORE_WEIGHTS, **(m.get("score_weights") or {})}
    return {"weights": [{"key": k, "label": SCORE_LABELS[k](i18n.language(cfg)), "points": w[k], "default": SCORE_WEIGHTS[k]} for k in SCORE_WEIGHTS],
            "outside": {**OUTSIDE_CORE, **(m.get("outside_core") or {})},
            "bands": {k: cfg.get("scores", {}).get(k) for k in ("excellent", "good", "potential", "borderline_floor")},
            "industries": [{"name": g["name"], "points": g.get("points", 0), "core": bool(g.get("core"))}
                           for g in m.get("industries", [])]}


def _num(x, lo, hi):
    try:
        f = float(x)
    except (TypeError, ValueError):
        raise ValueError(f"'{x}' is not a number")
    if not lo <= f <= hi:
        raise ValueError(f"{f:g} is outside the allowed range {lo:g} to {hi:g}")   # the page sends text, so f, not x
    return int(f) if f == int(f) else f


def _with_scoring(cfg, s):
    """cfg with the scoring settings s (as scoring_get returns them, edited) applied. Raises ValueError if s is bad."""
    import copy
    from jf.matching import SCORE_WEIGHTS
    new = copy.deepcopy(cfg)
    m = new.setdefault("matching", {})
    w = {x["key"]: _num(x["points"], 0, 40) for x in s.get("weights", []) if x.get("key") in SCORE_WEIGHTS}
    m["score_weights"] = {**SCORE_WEIGHTS, **w}
    o = s.get("outside") or {}
    m["outside_core"] = {"pivot": _num(o.get("pivot", 50), 0, 100), "factor": _num(o.get("factor", 0.6), 0, 1),
                         "cap": _num(o.get("cap", 79), 0, 100)}
    b = s.get("bands") or {}
    bands = {k: _num(b.get(k, cfg["scores"].get(k)), 0, 100) for k in ("excellent", "good", "potential", "borderline_floor")}
    if not bands["excellent"] > bands["good"] > bands["potential"] > bands["borderline_floor"]:
        raise ValueError("the levels must go down: excellent > good > potential > low-relevance floor")
    new["scores"] = {**new.get("scores", {}), **bands}
    pts = {g["name"]: _num(g["points"], 0, 40) for g in s.get("industries", []) if "name" in g}
    for g in m.get("industries", []):
        if g["name"] in pts:
            g["points"] = pts[g["name"]]
    return new


def _rescore(cfg, jobs, cv_text, employers, store, today):
    """Score copies of the last search's jobs with cfg, as a search would (rules, then the kept local AI readings;
    learning is left out). -> {key: (score, category)}"""
    import copy
    from jf.profile.geo import Geo
    from jf.matching import Matcher
    m = Matcher(cfg, employers, Geo(cfg), cv_text)
    out, todo = {}, []
    for v in jobs:
        c = copy.deepcopy(v)
        if c.get("info") == "none" or m.screen(c) or m.assess(c):
            continue
        todo.append(c)
    m.reuse_ai(todo, copy.deepcopy(store), today)
    m.apply_saved_facts(todo)          # the crunch's saved facts, as the search folds them in (jf/crunch_facts.py)
    for c in todo:
        out[c["key"]] = (c["score"], c["category"])
    return out


def scoring_preview(s):
    """Re-score the last search with the edited scoring and say what would move. Nothing is saved."""
    from datetime import date
    from jf.profile.state import load_state
    from jf.matching import read_cv
    try:
        cfg = _cfg()
        after = _with_scoring(cfg, s)
    except ValueError as e:
        return {"error": str(e)}
    try:
        jobs = advert_store.last_jobs()
    except (OSError, ValueError) as e:
        if not isinstance(e, FileNotFoundError):
            errlog.warn("Preview scoring: reading last_results.json", e)
        return {"error": NO_RESULTS}
    employers = json.loads((paths.P("employers.json")).read_text(encoding="utf-8")) if (paths.P("employers.json")).exists() else {}
    cv_text = read_cv(cfg)[0]
    store, today = load_state("ai_readings", {}), date.today().isoformat()
    old, new = _rescore(cfg, jobs, cv_text, employers, store, today), _rescore(after, jobs, cv_text, employers, store, today)
    title = {v["key"]: f"{v['title']} - {v['employer']}" for v in jobs}
    levels = ["Excellent match", "Good match", "Potential match", "Manual review", "Not relevant"]
    count = lambda d: {lv: sum(1 for _, c in d.values() if c == lv) for lv in levels}
    moves = []
    for k, (s1, c1) in old.items():
        s2, c2 = new.get(k, (s1, c1))
        if s2 != s1 or c2 != c1:
            moves.append({"job": title.get(k, k), "from": s1, "to": s2, "from_level": c1, "to_level": c2})
    moves.sort(key=lambda x: (x["from_level"] == x["to_level"], -abs(x["to"] - x["from"])))
    return {"checked": len(old), "before": count(old), "after": count(new), "moved": sum(1 for x in moves if x["from"] != x["to"]),
            "level_changes": sum(1 for x in moves if x["from_level"] != x["to_level"]), "examples": moves[:25]}


def scoring_save(s):
    import shutil
    from datetime import datetime
    try:
        cfg = _cfg()
        new = _with_scoring(cfg, s)
    except ValueError as e:
        return {"error": str(e)}
    backup = paths.P(f"config.backup-{datetime.now():%Y%m%d-%H%M%S}.json")
    config_secrets.copy_redacted(paths.P("config.json"), backup)
    write_keeping_endings(paths.P("config.json"), json.dumps(new, indent=2, ensure_ascii=False))
    return {"ok": True, "backup": backup.name}


# The old unchecked 'Draft a cover letter' is gone (D-34/D-37): the letter card in the setup page replaces it. The figure reader stays for the tests and the gate.
from jf.cv.cover_check import figures as _figures  # noqa: E402,F401  (tests read it here)


def _my_marks():
    """Your marks from marks.json in the profile (the folder that holds last_results.json), or {}."""
    try:
        d = json.loads((paths.P("marks.json")).read_text(encoding="utf-8"))
        return d.get("marks", {}) if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        errlog.warn("reading marks.json for the server", e, "Your marks were not used for this answer.")
        return {}


def _job_of(key):
    """One job (with its full advert) from the last search, or the copy kept with your mark; None when there is neither."""
    try:
        v = advert_store.last_job(key)              # ADVERT-STORE-01 part 2: one indexed row instead of the whole file
    except (OSError, ValueError):
        v = None
    if not v:
        snap = (_my_marks().get(key) or {}).get("job")
        if isinstance(snap, dict) and snap.get("title"):
            v = dict(snap, employer=snap.get("employer") or "", description=snap.get("description") or snap.get("advert") or "", advert=snap.get("advert") or "")
    return v


def tailor_blocked(what, b, searching):
    """Reading an advert with the LOCAL AI while a search is using it would fight the search for the same model (as Tailor CV refuses).
    Asking Claude (the user's own key) and every other Tailor CV step do not use the local AI, so they go on."""
    from jf.cv import tailor
    if what in ("essence", "recommend") and searching and not (isinstance(b, dict) and b.get("use_claude") is True) and not tailor.paste_mode(_safe_cfg()):
        return "A search is running and using the local AI. Try again when it has finished, or use Claude instead if you have added a key."
    return ""


def tailor_call(what, b):
    """The Tailor CV panel (jf/cv/tailor.py): 'essence' of one advert (optionally by Claude), 'answer' one question, 'seed' the common questions,
    'bank' your saved answers, 'forget' one, 'build' the new CV."""
    from jf.cv import tailor
    b = b if isinstance(b, dict) else {}
    if what == "answer":
        return {"ok": tailor.save(str(b.get("ask") or ""), str(b.get("answer") or ""), str(b.get("wording") or ""))}
    if what == "seed":
        try:
            cfg = _cfg()
            roles, looking = cfg.get("target_roles") or [], cfg.get("looking") or {}
        except (OSError, ValueError, AttributeError):
            cfg, roles, looking = {}, [], {}            # no profile yet: the plain questions
        try:
            from jf.cv import manager
            has_cv = bool(manager.files(cfg))
        except (OSError, ValueError, AttributeError):
            has_cv = False
        from jf import i18n
        lang = i18n.language(cfg)
        return {"items": tailor.seed_items(roles, level=str(looking.get("level") or ""), stage=str(looking.get("stage") or ""), lang=lang, job=_job_of(str(b.get("key") or "")) if b.get("key") else None),
                "note": tailor.common_notes(has_cv, lang=lang)}
    if what == "bank":
        from jf import i18n
        lang = i18n.language(_cfg())
        return {"rows": [dict(r, shown=tailor.shown_ask(str(r.get("ask") or ""), lang)) for r in tailor.everything()]}
    if what == "forget":
        from jf.evidence import trash
        removed = []

        def keep_answer(row):
            removed.append(trash.add("answer", row[1], {"record": "answer", "file": "answer_bank.db"}, {"values": list(row)}))

        ok = tailor.forget(str(b.get("ask") or ""), keep=keep_answer)
        return {"ok": ok, "trash_id": removed[0] if ok and removed else ""}
    if what == "openfolder":     # the folder is fixed here (cv-tailored, where new CVs are saved); the page never sends a path
        folder = tailor.out_dir()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            launch.open_folder(folder)
            return {"ok": True}
        except (OSError, AttributeError) as e:
            errlog.warn("Tailor CV could not open the cv-tailored folder", e, "Open the cv-tailored folder beside job_finder.py yourself.")
            return {"ok": False, "error": "Windows would not open the folder: it is the cv-tailored folder beside job_finder.py."}
    v = _job_of(str(b.get("key") or ""))
    if not v:
        return {"error": "this job is not in the last search any more - run a search first"}
    cfg = _cfg()
    if what == "essence":
        return tailor.essence(cfg, v, use_claude=b.get("use_claude") is True, pasted=b["pasted"] if isinstance(b.get("pasted"), str) else None)
    if what == "recommend":      # on demand only (the button or the chip was pressed): reads the advert's essence, then counts what each CV says
        r = tailor.essence(cfg, v)
        if r.get("error"):
            return r
        from jf.cv import manager as cvs
        labels = {c["file"]: c["label"] for c in cvs.overview(cfg)}
        return tailor.recommend_cv(r.get("items") or [], labels)
    answers = [a for a in (b.get("answers") or []) if isinstance(a, dict)][:40]
    return tailor.build(cfg, v, str(b.get("cv") or ""), answers, use_bridge=b.get("use_bridge") is not False, dry=b.get("dry") is True)


def _claude_mode(connected):
    """R56-2: a connected Claude key must be usable: ai.mode 'none' (or unset) becomes 'cloud', which still asks a yes for every task and never sends the CV without
    its own consent. A private or local mode the person chose is left alone. Removing the key puts a mode this card set back to 'none'. Never raises."""
    try:
        cfg = _cfg()
        if not isinstance(cfg, dict) or not cfg:
            return                                       # no settings yet: nothing to change (and never a file made of one key)
        ai = dict(cfg.get("ai") if isinstance(cfg.get("ai"), dict) else {})
        mode = ai.get("mode")
        if connected and mode in (None, "", "none"):
            ai["mode"] = "cloud"
        elif not connected and mode == "cloud" and not isinstance(ai.get("cloud"), dict):
            ai["mode"] = "none"                          # only the Claude card's own cloud mode: a service set up on the Cloud AI card keeps its mode
        else:
            return
        _save_cfg(dict(cfg, ai=ai))
    except (OSError, ValueError, TypeError) as e:
        errlog.warn("setting the AI mode after the Claude key changed", e, "The key is stored; turn the cloud AI on under Settings > AI help.")


def connect_claude(action, key=""):
    """Settings > Connections, Claude (optional: Tailor CV can ask Claude to read an advert when the local AI is down). 'save' tests the key
    with the smallest possible request (a fraction of a cent, your click is the yes) and stores it in Windows Credential Manager only if
    Anthropic accepts it; 'test' does the same with the stored key; 'remove' deletes it. The key is never returned or logged."""
    from jf.cv import tailor
    from jf.profile import vault
    key = re.sub(r"\s+", "", str(key or ""))
    _conn["value"] = None
    if not vault.available():
        return {"ok": False, "text": "This step needs Windows."}
    if action == "remove":
        gone = vault.delete(tailor.VAULT)
        _claude_mode(False)
        return {"ok": gone, "text": "The Claude key was removed from Windows Credential Manager."}
    if action == "test":
        key = vault.load(tailor.VAULT)
        if not key:
            return {"ok": False, "text": "No Claude key is stored yet. Paste your Anthropic API key below."}
    elif action != "save":
        return {"ok": False, "text": "unknown action"}
    elif not key:
        return {"ok": False, "text": "Paste the Anthropic API key first."}
    from jf.ai import providers as ai_providers          # the key test is the service's FREE model-list call (nothing is asked of the AI, nothing is charged); it is logged as a send
    try:
        from jf import setup_api
        from jf.setup import setup_checks
        svc = setup_api.Services()          # R40-4: the same http as the wizard's key test, so a test or a walk with a fake http never reaches the real host
        transport = None if svc.http is setup_api.real_http else setup_checks.transport_for_http(svc.http)
        r = ai_providers.test_connection(ai_providers.setting_from_cfg(_cfg(), "claude"), key, transport=transport)
    except Exception as e:                         # noqa: BLE001
        return {"ok": False, "text": _scrub(f"Could not reach Anthropic ({type(e).__name__}). Nothing was stored.", key)}
    if not r["ok"]:
        return {"ok": False, "text": _scrub(ai_providers.plain_message(r, "Anthropic") + (" Nothing was stored." if action == "save" else ""), key)}
    if action == "save":
        got = vault.save_outcome(key, "", tailor.VAULT)
        if got not in ("saved", "replaced"):
            return {"ok": False, "text": vault.not_stored_text(got)}
        _claude_mode(True)
    return {"ok": True, "text": "The key works" + (" and is stored in Windows Credential Manager. It is used only when you press 'Use Claude instead' in Tailor CV, and only the advert's text is sent, never your CV." if action == "save" else ".")}


def whynot(q):
    """Find a job by title words, employer or link in the last search: shown (which tab) or rejected (which rule)."""
    from jf.core import csv_safe
    import re
    from jf import live_words
    q = q.strip()
    if len(q) < 3:
        return {"hits": [], "note": "Type at least 3 characters: a title, an employer or a job link."}
    jid = re.search(r"\d{7,}", q)                                  # a LinkedIn / ATS job number in a pasted link
    words = [w for w in re.findall(r"[\wåäö&+-]+", q.lower()) if len(w) > 1] if not jid else []
    def hit(*fields):
        text = " ".join(f or "" for f in fields).lower()
        return (jid.group(0) in text) if jid else all(w in text for w in words)
    hits = []
    mine = _my_marks()               # your own marks decide the list first, as on the dashboard (tabOf in report.py)
    try:
        last = advert_store.last_results()
        for v in last.get("jobs", []):
            if hit(v.get("title"), v.get("employer"), v.get("url"), " ".join(r.get("url", "") for r in v.get("sources", []))):
                m = mine.get(v.get("key")) or {}
                where = ("Applied" if m.get("applied") else "Rejected by me" if m.get("rejected") else "Saved" if m.get("saved")
                         else "Low relevance tab" if v["category"] == "Not relevant"
                         else "Older or reviewed" if m.get("reviewed")
                         else ("Title only" if v.get("basis") == "Insufficient information" else "Needs review")
                         if v["category"] == "Manual review" else "New matches")
                hits.append({"title": v["title"], "employer": v["employer"], "location": v["location"], "url": v["url"],
                             "outcome": live_words.whynot_shown(where, v["category"], v["score"]), "shown": True})
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError) as e:
        errlog.warn("Look in what the search rejected: reading last_results.json", e)
    try:
        with (paths.P("rejected.csv")).open(encoding="utf-8-sig", newline="") as fh:
            for r in csv_safe.dict_reader(fh):          # the apostrophe that keeps a formula from running is taken off again
                if hit(r.get("Job title"), r.get("Employer"), r.get("Link")):
                    hits.append({"title": r.get("Job title"), "employer": r.get("Employer"), "location": r.get("Location"),
                                 "url": r.get("Link"), "outcome": live_words.whynot_rejected(r.get("Reason")), "shown": False})
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        errlog.warn("Look in what the search rejected: reading rejected.csv", e)
    try:
        places = " / ".join((_cfg().get("locations") or {}))
    except (OSError, ValueError):
        places = ""
    note = "" if hits else live_words.whynot_none(places)
    return {"hits": hits[:25], "more": max(0, len(hits) - 25), "note": note}


def _run_since(r, since):
    """True when the logged run began at or after `since` (seconds since 1970): it belongs to this attempt (AZ silent F4)."""
    if since is None:
        return True
    try:
        return datetime.fromisoformat(str(r.get("when"))).timestamp() >= since - 5
    except (TypeError, ValueError):
        return False


def paid_line_after(code, since=None, attempt_id=None):
    """Summarize every receipt from this paid attempt. Legacy callers without its ID see the latest run."""
    try:
        from jf import linkedin_search as _ls
        runs = _ls.logged_runs()
        if attempt_id:
            runs = [r for r in runs if r.get("attempt_id") == attempt_id]
        else:
            runs = [r for r in runs[-1:] if _run_since(r, since)]
        if not runs:
            if code == 0:
                return ""
            if attempt_id:
                return "No paid receipt was recorded. Check Runs in your Apify account to confirm any charge."
            return "Paid search did not run. Nothing was spent."

        r = runs[-1]
        totals = _ls.receipt_totals(runs)
        n = totals["items"]
        jobs = f"{n} {'job' if n == 1 else 'jobs'}"
        cost = totals["cost_usd"]
        confirmed = totals["known_cost_usd"]
        exact = any(r.get("pricing_model") == "PAY_PER_EVENT" for r in runs)
        pending = any(r.get("charge_pending_since") is not None for r in runs)
        amount = lambda value: _ls.charge_amount(value) if exact else f"{value:.2f}"
        uncertainty = ""
        if cost is None:
            uncertainty = _ls.CHARGE_PENDING if pending else "The total cost is unknown."
            if confirmed:
                uncertainty += f" Confirmed charges: ${amount(confirmed)}."
            if not pending:
                uncertainty += " See Runs in your Apify account."
        suffix = ". " + uncertainty if uncertainty else f", cost ${amount(cost)}."
        if r.get("user_stop") and r.get("status") == _ls.STOP_UNCONFIRMED:
            return f"Apify has not confirmed cancellation yet. {jobs} kept" + suffix
        if r.get("user_stop") and r.get("status") == "ABORTED":
            return f"Apify confirmed cancellation: {jobs} kept" + suffix
        if note := _ls.source_issue_message({**r, "n_items": n}):
            rate_limited = r.get("source_issue") == "rate_limited" or (not r.get("source_issue") and r.get("rate_limited"))
            if n == 0 and rate_limited and r.get("board", "linkedin") == "linkedin":
                try:
                    earlier = len(advert_store.last_jobs() or [])
                except (OSError, ValueError, AttributeError):
                    earlier = 0
                if earlier == 1:
                    note += " Your earlier job is still in the list."
                elif earlier > 1:
                    note += f" Your {earlier} earlier jobs are still in the list."
            return note + (" " + uncertainty if uncertainty else f" Cost ${amount(cost)}.")
        if r.get("start_unclear"):
            return f"Apify could not confirm whether it started the last batch. {jobs} kept" + suffix
        if code == 0 and all(run.get("status") == "SUCCEEDED" for run in runs):
            return f"Paid search finished: {jobs}" + suffix
        if n or any(run.get("run_id") or _ls._receipt_cost(run) is not None for run in runs):
            return f"Paid search ended early: {jobs} kept" + suffix
        return "Paid search did not run. Nothing was spent."
    except Exception as e:                                  # noqa: BLE001  (a missing log must not break the status; the cause goes to the error log)
        errlog.warn("the paid-search line after a run", e, "The status carries no paid line this time.")
        return ""


def label_words(label, lang):
    """A run's label ('Redraw dashboard') in the profile's language (sv14f); a label not in the table is shown as it is."""
    if not lang or lang == i18n.REFERENCE:
        return label
    table = {"Search": lambda: i18n.t("act.search", lang), "Search without local AI": lambda: i18n.t("act.search_noai", lang),
             "Redraw dashboard": lambda: i18n.t("act.redraw", lang), "Look up company websites": lambda: i18n.t("act.companies", lang),
             "Paid search, step 1 of 2: paid LinkedIn searches": lambda: i18n.t("act.paid1", lang),
             "Paid search, step 2 of 2: full search with the local AI": lambda: i18n.t("act.paid2", lang),
             "Paid search, step 2 of 2: assess the paid results with the local AI": lambda: i18n.t("act.paid3", lang),
             "LinkedIn searches (Apify)": lambda: i18n.t("act.linkedin", lang)}
    if label in table:
        return table[label]()
    m = re.fullmatch(r"(.+) searches \(Apify\)", label or "")
    if m:
        return i18n.t("act.board", lang, board=m.group(1))
    m = re.fullmatch(r"Paid search, step 1 of 2: (.+) searches", label or "")        # S8-16: the paid run of one board, then the assessment
    return i18n.t("act.paid1_board", lang, board=m.group(1)) if m else label


def progress(log, label=""):
    """Where a running job is, in plain words and as a percentage, read from its own output."""
    import re
    if not log:
        return {}
    log = re.sub(r"(?m)^\d\d:\d\d:\d\d ", "", log)       # the time say() puts before each line (JF_LOG_TIMES)
    head = list(re.finditer(r"(?m)^(?:Personal )?Job Finder$", log))     # the log's first line (S0: the product is "Job Finder"; older logs say "Personal Job Finder")
    part = log[head[-1].end():] if head else ""
    if not part:                                        # the paid LinkedIn run comes before the search
        from jf.linkedin_search import CHARGE_PENDING
        if log.rfind(CHARGE_PENDING) > log.rfind("Starting run"):
            return {"pct": 90, "text": CHARGE_PENDING, "key": "dash.run.p_charge_pending"}
        if "Starting run" in log:
            return {"pct": 8, "text": "Step 1 of 5: LinkedIn is being searched through Apify (usually a few minutes) ...", "key": "dash.run.p_apify"}
        if "Apify" in (label or ""):
            key = "dash.run.p_apify_start"
            return {"pct": 4, "text": i18n.t(key), "key": key}
        return {"pct": 2, "text": "Starting ...", "key": "dash.run.p_starting"}
    paid = "Starting run" in log
    step = lambda n: f"Step {n + (1 if paid else 0)} of {5 if paid else 4}: "
    sa = lambda n: {"n": n + (1 if paid else 0), "t": 5 if paid else 4}      # R139-3: the numbers of the step line, so the page words it in its own language
    base = 15 if paid else 0
    span = (100 - base) / 100
    at = lambda pct: int(base + pct * span)
    if "Report redrawn" in part or "\nReport:" in part:
        return {"pct": 100, "text": "Finished.", "key": "dash.run.done"}
    if "Learning:" in part:
        return {"pct": at(96), "text": step(4) + "writing the dashboard ...", "key": "dash.run.p_write", "args": sa(4)}
    ai = re.findall(r"AI reading (\d+)/(\d+)", part)
    if ai:
        n, m = int(ai[-1][0]), int(ai[-1][1])
        return {"pct": at(62 + 33 * n / max(1, m)), "text": step(3) + f"the local AI is reading advert {n} of {m} ...", "key": "dash.run.p_ai_read", "args": dict(sa(3), a=n, b=m)}
    if "Local AI (Ollama)" in part:
        return {"pct": at(62), "text": step(3) + "the local AI is starting ...", "key": "dash.run.p_ai_start", "args": sa(3)}
    if "fetching full adverts" in part:
        return {"pct": at(52), "text": step(2) + "opening the full adverts of the titles that passed ...", "key": "dash.run.p_adverts", "args": sa(2)}
    total = re.search(r"Searching (\d+) sources", part)
    if total:
        rows = re.findall(r"(?m)^  \S.*?: (.*)$", part.split("Searching", 1)[1])
        done, answered = len(rows), sum(1 for r in rows if not r.startswith("FAILED"))        # R97-3: a source that failed has not answered
        n = int(total.group(1))
        return {"pct": at(4 + 44 * min(done, n) / max(1, n)), "text": step(1) + f"reading the job sources ({min(answered, n)} of {n} have answered) ...", "key": "dash.run.p_sources", "args": dict(sa(1), a=min(answered, n), b=n)}
    return {"pct": at(2), "text": "Starting ...", "key": "dash.run.p_starting"}


_conn = {"at": 0.0, "value": None}


def _mail_unproven():
    """Language codes whose mail reading is not yet proven ('check_only' in packs/mail_language_status.json). A missing or damaged file gives [] (nothing is said)."""
    try:
        import json
        from pathlib import Path
        d = json.loads((Path(__file__).resolve().parents[2] / "packs" / "mail_language_status.json").read_text(encoding="utf-8"))
        return sorted(k for k, v in (d.get("languages") or {}).items() if (v or {}).get("status") != "full")
    except Exception as e:
        errlog.warn("connections: reading packs/mail_language_status.json", e, "The note about unproven mail languages is left out.")
        return []


def connections():
    """What is connected, for the line under the Run bar. Only yes / no leaves this function, never a key."""
    out = {"gmail": False, "apify": False, "ai": False, "claude": False, "mail_unproven": _mail_unproven()}
    try:
        from jf.profile import vault
        out["gmail"], out["apify"], out["claude"] = bool(vault.load()), bool(vault.load("JobFinder Apify")), bool(vault.load("JobFinder Anthropic"))
    except Exception as e:
        errlog.warn("connections: reading the keys from Windows Credential Manager", e, "Shown as not connected.")
    try:                                     # AZ silent A2: "Connected" only when the last mail reading worked; read fresh like the keys
        from jf.profile.state import load_state as _load_state
        out["mail_read"] = _load_state("mail_events", {}).get("last_read")
    except Exception as e:                   # noqa: BLE001
        errlog.warn("connections: reading the last mail reading", e, "Shown from the stored key only.")
        out["mail_read"] = None
    if _conn["value"] is not None and time.time() - _conn["at"] < 60:        # only the slow local-AI probe is kept for a minute; the keys are read fresh (R48-3: a key saved on the Cloud AI card shows at once)
        return dict(_conn["value"], gmail=out["gmail"], apify=out["apify"], claude=out["claude"], mail_read=out["mail_read"])
    url = ""
    try:
        import re
        import requests
        oc = _cfg().get("ollama") or {}
        url, model = (oc.get("url") or "").rstrip("/"), oc.get("model", "")
        if oc.get("enabled") is False:
            out["ai_why"] = "switched off in your settings"
            out["ai_off"] = True                  # the owner chose no local AI (setup: "Use no AI for now"): not a fault (walk W4)
        elif not url:
            out["ai_why"] = "no local AI is set up"
            out["ai_off"] = True                  # R137-24: no local AI address configured is not "Ollama not running" (no "Quit Ollama" advice for a person with no AI)
        elif __import__("jf.ai.providers", fromlist=["x"]).local_url(url):
            r = requests.get(url + "/api/tags", timeout=1.5)
            r.raise_for_status()
            names = [m.get("name") for m in (r.json().get("models") or [])]
            if model and model not in names:     # second batch item 12: running, but the model a search needs is missing
                from jf.matching import ai_fix
                out.update(ai_why=f"Ollama runs, but the model '{model}' is not installed", ai_fix=ai_fix(None, model))
            else:
                out["ai"] = True
        else:
            out["ai_why"] = "the Ollama address in config.json is not on this PC"
    except Exception as e:      # usually: Ollama is not running (written once per server run)
        from jf.matching import ai_cause, ai_fix
        out["ai_why"] = ai_cause(e, url)        # second batch item 2: the real cause, shown in the pill's line
        out["ai_fix"] = ai_fix(e)               # item 12: how to start it again
        errlog.warn("connections: asking the local AI (Ollama) whether it runs", e, "Shown as not connected.")
    try:                                                  # R116-6: the reason and the way to start it again are said in the profile's language
        from jf import dynamic_words, i18n as _i18n
        _lg = _i18n.language(_cfg())
        for _k in ("ai_why", "ai_fix"):
            if out.get(_k):
                out[_k] = dynamic_words.say(out[_k], _lg)
    except Exception as e:                                # noqa: BLE001 - the English words are the fallback
        errlog.warn("connection status: translating its words", e, "The English words were kept.")
    _conn.update(at=time.time(), value=out)
    return out


def connect_gmail(action, key="", address=""):
    """Settings > 5. Connections, Gmail: see jf/setup/connect.py. Also makes the status pill look again at the next poll. `address` is the Gmail
    address typed on the card (R40-1); it is written to config.json (linkedin > mailbox > username) only once Gmail has accepted it with the key."""
    _conn["value"] = None
    if action == "remove":
        from jf import connections
        return setup_connect.connect_gmail(action, key, address, hold=connections.hold_gmail_key)
    return _gmail_through_the_mail_card(action, key, address)


def _gmail_through_the_mail_card(action, key, address):
    """R49-1: this row used to be a second, older Gmail implementation (jf/setup/connect.py + mail_setup.test_key) that failed with KeyError: 'host' on a fresh profile and
    bypassed the test seam. Save and Test now go through the ONE route the first-run mail card uses (setup_api mail/save, mail/test), so both screens answer alike."""
    from jf import mail as mailpkg, setup_api
    from jf.profile import vault
    if not vault.available():
        return {"ok": False, "text": "This step needs Windows."}
    svc = setup_api.Services()
    cfg = _cfg()
    name = mailpkg.SECRET_NAMES["gmail"]
    user = str(address or "").strip() or str((cfg.get("mail") or {}).get("username") or "") or str(((cfg.get("linkedin") or {}).get("mailbox") or {}).get("username") or "")
    if action == "test":
        key = svc.vault.load(name)
        if not key:
            return {"ok": False, "text": "No key is stored yet. Paste an app password below."}
    elif action != "save":
        return {"ok": False, "text": "unknown action"}
    key = re.sub(r"\s+", "", str(key or ""))        # an app password has no spaces (as the command-line step does)
    if user and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", user):
        return {"ok": False, "text": "That does not look like an e-mail address (for example a name, then @gmail.com). Nothing was stored."}
    r = setup_api.ROUTES["mail/save" if action == "save" else "mail/test"]({"provider": "gmail", "username": user, "password": key}, svc)
    if not r.get("ok"):
        return {"ok": False, "text": _scrub(str(r.get("message") or "It did not work.") + (" Nothing was stored." if action == "save" else ""), re.sub(r"\s+", "", str(key or "")))}
    text = "\n".join(r.get("lines") or [])
    if action == "save":
        text += "\nStored in Windows Credential Manager. Job Finder reads your job e-mails at every search from now on."
    return {"ok": True, "text": text}


def connect_apify(action, token=""):
    """Settings > 5. Connections, Apify: see jf/setup/connect.py. Also makes the status pill look again at the next poll."""
    _conn["value"] = None
    return setup_connect.connect_apify(action, token)


TIMER = {"state": None, "runner": None}          # D-34: what the in-app timer keeps while Job Finder is open (the question waiting, the Run button's runner)
TIMER_TICK_SECONDS = 30


def _timer_copy():
    """Every word the Reminders card and the question line draw (packs/timer_copy.json)."""
    from jf import pack_copy
    return pack_copy.current("timer_copy")                      # S14-24: with packs/timer_copy.sv-SE.json over it for a Swedish profile


def timer_status(cfg=None):
    """What the Reminders card draws: {enabled, times, last_run, ask}. `ask` is the missed time waiting for 'Run it now?', or None."""
    cfg = cfg if cfg is not None else _safe_cfg()
    state = TIMER["state"]
    return {"copy": _timer_copy(), "enabled": schedule_timer.enabled(cfg), "times": schedule_timer.times_of(cfg), "last_run": (cfg.get("schedule") or {}).get("last_run") if isinstance(cfg.get("schedule"), dict) else None,
            "ask": state["ask"] if state else None}


def schedule_set(b):
    """Settings > 4. Reminders, Switch on / Switch off: writes config.json only (D-34); timed free searches run only while Job Finder is open. No Windows entry is made."""
    try:
        new = schedule_timer.set_enabled(_cfg(), bool(b.get("on")), b.get("times") if isinstance(b.get("times"), list) else None)
    except ValueError as e:
        return {"ok": False, "text": str(e), "timer": timer_status()}
    _save_cfg(new)
    return {"ok": True, "text": "", "timer": timer_status(new)}


def schedule_cleanup():
    """Reminders card, 'Remove it': deletes ONLY this install's own Windows entry that an earlier version made (jf/schedule.py cleanup; the owner's own task is refused there).
    Returns the state read back from Task Scheduler."""
    ok, out = schedule.cleanup()
    return {"ok": ok, "text": "" if ok else out[:300], "schedule": schedule.status(), "timer": timer_status()}


def timer_answer(run_now, now=None):
    """The answer to 'A timed search was due while Job Finder was closed. Run it now?'. Yes starts the free search; no is remembered so it is not asked again."""
    state, runner = TIMER["state"], TIMER["runner"]
    if state is None or runner is None:
        return {"ok": False, "timer": timer_status()}
    cfg = _cfg()
    new = schedule_timer.answer(state, cfg, now or datetime.now(), bool(run_now), lambda label, args: runner.start(label, args))
    _save_timer_stamps(new)
    return {"ok": True, "timer": timer_status(new)}


def _timer_step(runner, state, now):
    """One look at the clock (the loop calls it every half minute); a failure is written to the error log and the loop carries on."""
    try:
        try:
            cfg = _cfg()
        except FileNotFoundError:       # I15-07: a brand-new install has no config.json until the wizard makes it; nothing is wrong, so nothing is logged
            return
        new = schedule_timer.tick(state, cfg, now, runner.running(), lambda label, args: runner.start(label, args))
        if new is not None:
            _save_timer_stamps(new)
    except Exception as e:      # noqa: BLE001  one bad read must not stop the timer for the rest of the session
        errlog.record("the in-app timer", e)
    try:                        # AZ silent C1: the hourly automatic backup also runs with no tab open (before: only from the page's status polls)
        auto_backup_tick(searching=bool(runner.running() or (getattr(runner, "elsewhere", None) and runner.elsewhere())))
    except Exception as e:      # noqa: BLE001
        errlog.record("the in-app timer (automatic backup)", e)


def _timer_loop(runner, state, stop):
    while not stop.wait(TIMER_TICK_SECONDS):
        _timer_step(runner, state, datetime.now())


def add_job(b):
    """'Add a job' on the dashboard: the same text file `job_finder.py --add-job` writes into the import folder."""
    import re
    from jf import add_job as aj, linkedin_pages as lp, rolephrase
    url, text = str(b.get("url") or "").strip().strip('"'), str(b.get("text") or "").strip()
    if url and not re.match(r"https?://", url):
        return {"error": "That is not a web link. It must start with https://"}
    if not url and len(text) < 40:
        return {"error": "Paste the job's link, or at least a few lines of the advert text."}
    fields = lp.parse_text(f"URL: {url}\n---\n{text}" if url and text else (text or url))[0]
    fields["url"] = fields.get("url") or url
    for k, key in (("title", "title"), ("employer", "employer"), ("location", "location")):
        v = str(b.get(k) or "").strip()[:200]
        if v:
            fields[key] = v
    for k in ("title", "employer", "location", "url"):
        fields.setdefault(k, "")
    if not fields["title"]:
        if len(text) < 40:
            return {"error": "Job Finder cannot read that link here. Type the job's title, or paste the advert text."}
        lines = text.splitlines()
        headline = lines[0].strip()
        title = rolephrase.title_part(headline)
        if len(lines) < 3 or lines[1].strip() or title.casefold() != headline.casefold() or not rolephrase.is_title_phrase(title):
            return {"error": i18n.t("add.need_title", _profile_language())}
        fields["title"] = headline
    name = aj.write_text_file(fields, aj.folder())
    return {"ok": True, "file": name, "card": _added_card(aj.folder() / name),
            "understood": {"title": fields["title"], "employer": fields["employer"], "location": fields["location"],
                           "url": fields["url"], "description_chars": len(fields.get("description") or "")}}


def _score_added(v, cfg, employers, cv_text):
    """Score a job added by hand the way a search does (title screen, then the rules; no AI), when its advert text was pasted. -> {score, category, basis,
    fit[], concerns[]} or {} when there is no text, the title screen or the rules would drop it, or anything fails: the card then says 'not assessed yet'
    as before (the OWED item of the page lane: a pasted advert is scored at once, not at the next search)."""
    import copy
    import re as _re
    if len(str(v.get("description") or "")) < 40:
        return {}
    try:
        from jf.profile.geo import Geo
        from jf.matching import Matcher
        c = copy.deepcopy(v)
        m = Matcher(cfg, employers, Geo(cfg), cv_text)
        if m.screen(c, force=True) or m.assess(c):    # G2: a job you added by hand is scored whatever its title
            return {}
        from jf.web.page import reasons      # R136-4: the same reason lines every other card has (capital first letter, no full stop), so the page can say them in Swedish
        return {"score": c["score"], "category": c["category"], "basis": c.get("basis") or "Rule-based",
                "fit": reasons(c.get("good")), "concerns": reasons(c.get("gaps"))}
    except Exception as e:                    # noqa: BLE001 - never lose the added job because scoring failed
        errlog.warn("Add a job: scoring the pasted advert", e, "The card says it is not assessed yet; the next search scores it.")
        return {}


def _added_card(path):
    """Workflow stage 3: a job added on the dashboard becomes a saved card at once. Its key is worked out exactly as the
    next search will (the import reader, then the place, then the de-duplication key), so the search's own card for it
    takes the saved card's place instead of making a second one. None when that cannot be done: no title. A place outside
    the search area still gives the card, marked 'outside' (R38-2: the search leaves it out, so it is kept as you added it and not assessed)."""
    try:
        from datetime import datetime
        from jf import linkedin_pages as lp
        from jf.core import fallback_key
        from jf.profile.geo import Geo
        from jf.linkedin import to_vacancy
        saved_at = datetime.fromtimestamp(path.stat().st_mtime)
        f = lp.parse_text(read_text_file(path), saved_at)[0]
        if not f.get("title"):
            return None
        src = ("LinkedIn (added by you)" if "linkedin.com" in f["url"] or not f["url"]
               else f"Added by you ({lp.site_name(f['url'])})")
        v = to_vacancy(f, src, path.name, saved_at)
        Geo(_cfg()).place(v)
        if not v["location"] and not v.get("_remote_excluded"):
            v["area"] = "Location unknown"            # as the search does for a job you chose yourself
        card = {"key": fallback_key(v), "title": v["title"], "employer": v["employer"], "location": v["location"],
                "area": v["area"], "market": v["market"] or "", "url": v["url"], "source": src, "advert": v.get("advert") or v["description"]}
        if not (v["market"] or v.get("geo_pending") or v["area"] == "Location unknown"):
            card["outside"] = v["location"] or v["area"]      # still saved when you added it by hand
        else:
            try:
                from jf.matching import read_cv
                cfg = _cfg()
                emp = load_json(paths.P("employers.json"), {})
                card.update(_score_added(v, cfg, emp if isinstance(emp, dict) else {}, read_cv(cfg)[0]))
            except Exception as e:             # noqa: BLE001
                errlog.warn("Add a job: reading what scoring needs", e, "The card says it is not assessed yet; the next search scores it.")
        return card
    except Exception as e:
        errlog.warn("Add a job: making the saved card", e, f"File {path.name}; the job is still saved and is assessed at the next search.")
        return None


PAUSED_KEY = "paused_sites"


def _watch_ids():
    """{site id: platform} for every employer career site on the watch list (employers.json plus employers_discovered.json)."""
    out = {}
    for src in (load_json(paths.P("employers.json"), {}).get("career_sites") or {}, load_json(paths.P("employers_discovered.json"), {})):
        for platform, ids in (src or {}).items():
            for i in ids or []:
                out.setdefault(str(i), platform)
    return out


def site_of(text):
    """The watch-list site an errors.log entry is about ('SuccessFactors joblistings.colt.net: ...', 'klaviyo (ashby): HTTP
    404'), or ''. A plain-word id (bird, tide) only counts next to its platform name, so ordinary prose never matches."""
    low = str(text or "")[:600]
    best = ""
    for site, platform in _watch_ids().items():
        pats = [rf"(?<![\w.-]){re.escape(site)}\s*\({re.escape(platform)}\)", rf"{re.escape(platform)}\s+{re.escape(site)}(?![\w.-])"]
        if any(re.search(p, low, re.I) for p in pats) and len(site) > len(best):
            best = site
    return best


def paused_sites():
    return [str(x) for x in load_json(paths.P("employers.json"), {}).get(PAUSED_KEY, [])]


def pause_site(site, pause=True):
    """'Stop watching this site' (and 'Watch again') on a problem: employers.json 'paused_sites' gains or loses the id; the
    search leaves a paused site out. Nothing else in the file changes (a dated copy goes to state\\backups first)."""
    site = str(site or "").strip()
    if site not in _watch_ids():
        return {"error": "That site is not on your watch list."}
    f = paths.P("employers.json")
    text = f.read_text(encoding="utf-8") if f.exists() else "{}"
    data = json.loads(text) if text.strip() else {}
    if not re.search(r'(?m)^\s*"' + PAUSED_KEY + r'"\s*:\s*\[', text):      # first use: add an empty list, layout kept
        i = text.rstrip().rfind("}")
        head = text[:i].rstrip()
        text = head + ("" if head.endswith("{") else ",") + f'\n  "{PAUSED_KEY}": []\n' + text[i:]
        json.loads(text)
    cur = [x for x in data.get(PAUSED_KEY, []) if x != site]
    data[PAUSED_KEY] = cur + ([site] if pause else [])
    safefile.backup(f)
    write_keeping_endings(f, replace_list(text, PAUSED_KEY, data[PAUSED_KEY], data))
    return {"ok": True, "paused": data[PAUSED_KEY]}


def toggle_source(key, enabled):
    """Statistics > Sources: Switch off / Switch on for one source (config.json: <section>.enabled). A dated copy of
    config.json is kept first, in the folder beside it as the other settings do, and the page's message has Undo."""
    import shutil
    from datetime import datetime
    from jf.sources import SOURCE_KEYS, registry
    if key not in SOURCE_KEYS.values():
        return {"error": "Unknown source."}
    cfg = _cfg()
    cur = cfg.get(key, {} if key in registry.OPT_IN else None)
    if not isinstance(cur, dict):
        return {"error": "That source has no settings section to switch."}
    if registry.source_enabled(key, cur) != bool(enabled):
        config_secrets.copy_redacted(paths.P("config.json"), paths.P(f"config.backup-{datetime.now():%Y%m%d-%H%M%S}.json"))
        new = dict(cfg)
        new[key] = dict(cur, enabled=bool(enabled))
        write_keeping_endings(paths.P("config.json"), json.dumps(new, indent=2, ensure_ascii=False))
    return {"ok": True, "enabled": bool(enabled)}


def _save_cfg(new, backup=True):
    """config.json saved with a dated copy of the old one first (like every other Settings save). The reports save passes backup=False: its own edits would push every real earlier settings version out of the kept copies."""
    import shutil
    from datetime import datetime
    if backup and paths.P("config.json").is_file():
        config_secrets.copy_redacted(paths.P("config.json"), paths.P(f"config.backup-{datetime.now():%Y%m%d-%H%M%S}.json"))
    new = dict(new)
    new.pop("profile_summary", None)
    write_keeping_endings(paths.P("config.json"), json.dumps(new, indent=2, ensure_ascii=False))


def _save_timer_stamps(new):
    """B9 (audit 20, L3): the timer saves only its own two stamps (schedule.last_run and schedule.asked), into the settings as they are NOW, so a
    setting the person saved while the timer was thinking is never written over, and no dated copy of config.json is made for a stamp."""
    cur = _cfg()
    sched = dict(cur.get("schedule")) if isinstance(cur.get("schedule"), dict) else {}
    mine = (new or {}).get("schedule") if isinstance((new or {}).get("schedule"), dict) else {}
    for k in ("last_run", "asked"):
        if k in mine:
            sched[k] = mine[k]
    cur["schedule"] = sched
    _save_cfg(cur, backup=False)


def cvs_api(action, b):
    """Settings > Your CVs: list, add (the file's bytes come from the page's file picker), replace, rename, main, remove (to cvs/trash), restore, purpose.
    Every answer is {ok, ...} or {error: plain sentence}; nothing is ever deleted."""
    import base64
    import tempfile
    from pathlib import Path
    from jf.cv import manager as cvs
    cfg = {}
    tr = lambda key: cvs.tr(key, cfg)          # the profile's language, read when the sentence is needed
    try:
        cfg = _cfg() if paths.P("config.json").is_file() else {}
        out, new = None, None
        if action == "list":
            marks = marks_store.load()
            rows = cvs.list_cvs(cfg)
            for r in rows:
                r["jobs"] = cvs.sent_to(r["file"], marks)
            tr = cvs.folder() / cvs.TRASH
            versions = [{"file": v["file"], "label": v["label"], "main": v["main"], "chars": v["chars"], "top": v["top"], "note": v["note"]} for v in cvs.index(cfg)]     # what the page's cards read (D.cvs)
            return {"ok": True, "cvs": rows, "versions": versions, "trash": sorted(p.name for p in tr.iterdir() if p.is_file())[-10:] if tr.is_dir() else []}
        if action == "add":
            name = Path(str(b.get("name") or "")).name
            raw = base64.b64decode(str(b.get("data") or ""), validate=False)
            if not name:
                return {"error": tr("cvs.err.no_file")}
            if not raw:
                return {"error": tr("cvs.err.empty")}                      # E9-12
            if Path(name).suffix.lower() in (".txt", ".md") and len(raw) > 2 * 1024 * 1024:
                return {"error": tr("cvs.err.text_too_large")}
            if len(raw) > 15 * 1024 * 1024:
                return {"error": tr("cvs.err.too_large")}
            with tempfile.TemporaryDirectory() as td:
                src = Path(td) / name
                src.write_bytes(raw)
                out, new = cvs.add(cfg, src, replace=bool(b.get("replace")))
        elif action == "rename":
            out, new = cvs.rename(cfg, str(b.get("file") or ""), str(b.get("name") or ""))
        elif action == "main":
            out, new = cvs.set_main(cfg, str(b.get("file") or ""))
        elif action == "refuse":      # the setup wizard takes back a CV it refused: it goes where Settings > CVs puts a refused file
            out, new = cvs.refuse(cfg, str(b.get("file") or ""))
            out = Path(out).name
        elif action == "remove":
            out, new = cvs.remove(cfg, str(b.get("file") or ""))
            out = Path(out).name
        elif action == "restore":
            out, new = cvs.restore(cfg, str(b.get("trash") or ""))
        elif action == "purpose":
            out, new = cvs.set_purpose(cfg, str(b.get("file") or ""), str(b.get("text") or "")[:300])
        else:
            return {"error": "unknown action"}
        if new is not None and new != cfg:
            _save_cfg(new)
        return {"ok": True, "result": out}
    except FileExistsError as e:
        return {"error": str(e), "exists": True}
    except cvs.Damaged as e:
        return {"error": str(e), "damaged": True}
    except (ValueError, FileNotFoundError, OSError) as e:
        return {"error": str(e) or tr("cvs.err.did_not_work")}


def places_api(action, b):
    """Settings > Your cities: add a city (with spellings and commuter towns), remove one, change its spellings. Saved with a dated copy of config.json."""
    from jf.profile import places
    try:
        cfg = _cfg() if paths.P("config.json").is_file() else {}
        if action == "list":
            return {"ok": True, "places": places.list_places(cfg)}
        if action == "add":
            out, new = places.add_place(cfg, b.get("city"), b.get("country"), b.get("variants") or "", b.get("commute") or "",
                                        radius=b.get("radius"))
        elif action == "remove":
            out, new = places.remove_place(cfg, b.get("city"))
            from jf.evidence import trash
            out["trash_id"] = trash.add("place", out["city"], {"record": "place", "file": "config.json"},
                                        places.removed_place(cfg, new, out["city"]))
        elif action == "update":
            out, new = places.update_place(cfg, b.get("city"), b.get("variants"), b.get("commute"), radius=b.get("radius"))
        else:
            return {"error": "unknown action"}
        _save_cfg(new)
        return {"ok": True, "result": out, "places": places.list_places(new)}
    except (ValueError, OSError) as e:
        return {"error": str(e) or "That did not work."}


def set_paid(on, confirmed=False):
    """The Run bar's 'Paid LinkedIn searches: ON/OFF' (config.json linkedin_search.paid_runs). Off = Search everything is free only and
    no paid run can start; on = it still shows the cost and waits for your yes. A dated copy of config.json is kept first."""
    import shutil
    from datetime import datetime
    cfg = _cfg()
    from jf import paid_rule
    if on and not confirmed and paid_rule.would_rearm(cfg):          # ticks the tab showed as Not searched: say which, and wait for the yes
        return {"confirm": paid_rule.would_rearm(cfg)}
    new, ok = paid_rule.switch(cfg, bool(on))
    if not ok:                                  # On with no paid search chosen anywhere: nothing is switched on, and the person is told where to choose
        from jf import i18n
        return {"error": i18n.t("src.paid_off", i18n.language(cfg))}
    if new != cfg:
        config_secrets.copy_redacted(paths.P("config.json"), paths.P(f"config.backup-{datetime.now():%Y%m%d-%H%M%S}.json"))
        write_keeping_endings(paths.P("config.json"), json.dumps(new, indent=2, ensure_ascii=False))
    return {"ok": True, "paid": _paid_on(new)}


def set_company_sites(on):
    """Statistics > Company websites: the switch (config.json company_sites.enabled; absent counts as on). The rest of the file stays; a dated copy is kept first."""
    import shutil
    from datetime import datetime
    cfg = _cfg()
    cur = bool((cfg.get("company_sites") or {}).get("enabled", True))
    if cur != bool(on):
        config_secrets.copy_redacted(paths.P("config.json"), paths.P(f"config.backup-{datetime.now():%Y%m%d-%H%M%S}.json"))
        new = dict(cfg)
        new["company_sites"] = dict(cfg.get("company_sites") or {}, enabled=bool(on))
        write_keeping_endings(paths.P("config.json"), json.dumps(new, indent=2, ensure_ascii=False))
    return {"ok": True, "on": bool(on)}


def toggle_search(sid, enabled):
    """Switch one generated or custom LinkedIn search on or off (searches.json 'enabled'); the next search uses it. A dated
    copy of searches.json is kept first, and the page's message has Undo (the same call the other way)."""
    from jf import searches
    data = searches.load()
    if not data:
        return {"error": "There are no searches yet: press check cost to generate them."}
    for s in data.get("searches", []):
        if s.get("id") == sid:
            if bool(s.get("enabled")) != bool(enabled):
                safefile.backup(searches.searches_file())
                s["enabled"] = bool(enabled)
                searches.save(data)
            return {"ok": True, "enabled": bool(enabled), "on": sum(1 for x in data["searches"] if x.get("enabled")),
                    "total": len(data["searches"])}
    return {"error": "No such search."}


def _search_panel():
    """The LinkedIn searches panel drawn again from the last search (redraw_report_blocks), so a changed list shows at once; '' when nothing can be drawn."""
    return redraw_report_blocks().get("li-search", "")


def add_search(words, place):
    """Health step 12: 'Add a search' on the searches panel: one custom search (searches.add_custom: never overwritten by Make them again), switched on.
    A dated copy of searches.json is kept first. Nothing is run or spent."""
    from jf import searches
    words, place = " ".join(str(words or "").split())[:200], " ".join(str(place or "").split())[:100]
    if not words or not place:
        return {"error": i18n.t("lis.add_need")}
    data = searches.load()
    if not data:
        return {"error": i18n.t("lis.add_none_yet")}
    if any(str(x.get("query") or "").casefold() == words.casefold() and str(x.get("location") or "").casefold() == place.casefold()
           for x in data.get("searches", [])):
        return {"error": i18n.t("lis.add_have")}          # the same words and place in other letter case is the same search at LinkedIn
    safefile.backup(searches.searches_file())
    s = searches.add_custom(data, words, words, place)
    if s is None:
        return {"error": i18n.t("lis.add_have")}
    panel = _search_panel()
    return {"ok": True, "id": s["id"], "on": sum(1 for x in data["searches"] if x.get("enabled")), "total": len(data["searches"]), "panel": panel,
            "stale": not panel}


def regenerate_searches():
    """Health step 12: 'Make them again from my profile': searches.regenerate from the profile and CV (custom searches and your On/Off choices are kept).
    A dated copy of searches.json is kept first. Nothing is run or spent."""
    from jf import linkedin_search, search_menu, searches
    cfg, cv_terms = search_menu._profile()
    if searches.searches_file().is_file():
        safefile.backup(searches.searches_file())
    data, _ = searches.regenerate(cfg, cv_terms, published=linkedin_search.settings(cfg)["published_within"])
    panel = _search_panel()
    return {"ok": True, "on": sum(1 for x in data["searches"] if x.get("enabled")), "total": len(data["searches"]), "panel": panel, "stale": not panel}


def retry_site(site):
    """'Try again now' on a problem: read that one site once, the way the search does, and say what came back."""
    site = str(site or "").strip()
    platform = _watch_ids().get(site)
    if not platform:
        return {"error": "That site is not on your watch list."}
    from jf.sources import ats
    from jf.profile.geo import Geo
    try:
        cfg = _cfg()
        geo = Geo(cfg)
        ctx = {"geo": geo, "roles": cfg["target_roles"], "places": geo.search_terms(), "career_sites": {platform: [site]}}
        res = ats.read_all({platform: [site]}, ctx)
    except Exception as e:                      # noqa: BLE001
        return {"ok": False, "text": f"Could not read {site}: {type(e).__name__}"}
    if res.problems:
        return {"ok": False, "text": f"{site} still fails: {res.problems[0]}"}
    return {"ok": True, "text": f"{site} answered: {len(res.jobs)} job(s) listed. It will be read in the next search."}


FIXED_DAYS = 7           # S52.11: "Fixed since" stays this long, then the entry leaves the list


def _stamp(text):
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(text).replace(" ", "T")[:19])
    except ValueError:
        return None


def _say_in_language(entries):
    """R101-2: an entry Job Finder wrote itself in English (the note kept in errors.log) is shown in the profile's language when its words have a catalogue row."""
    from jf import i18n
    try:
        lang = i18n.language(_cfg())
    except (OSError, ValueError):
        return
    if lang == i18n.REFERENCE:
        return
    known = {i18n.t("srv.data_backup_search_running", i18n.REFERENCE): lambda: i18n.t("srv.data_backup_search_running", lang)}
    for e in entries:
        for english, said in known.items():
            if english in (e.get("text") or ""):
                e["text"] = e["text"].replace(english, said())


def problem_entries(n=40, now=None):
    """errlog.recent plus, for each entry about a watch-list site, the site, whether it is paused, and whether a later
    search read it without a problem since the entry was written ('fixed', with 'fixed_at' = the first such search).
    A fixed entry leaves after FIXED_DAYS days (S52.11)."""
    from datetime import datetime, timedelta
    now = now or datetime.now()
    entries = errlog.recent(n)
    _say_in_language(entries)
    log = load_state_safe("search_log")
    runs = [r for r in (log.get("runs") if isinstance(log, dict) else []) or [] if isinstance(r, dict) and r.get("when") and not r.get("paid_only")]      # a paid-only search asked no free site: it cannot say one is fixed
    paused = set(paused_sites())
    out = []
    for e in entries:
        e["site"] = site_of(e["where"] + " " + e.get("text", ""))
        e["paused"] = e["site"] in paused
        e["fixed"], e["fixed_at"] = False, ""
        if e["site"]:
            since = ""
            for r in runs:                     # the searches after the entry: fixed = the newest ones read the site without a problem, since the first of that streak
                if r["when"] <= e["at"]:
                    continue
                failed = " ".join(str(k) + " " + str(v) for k, v in (r.get("failed") or {}).items()).lower()
                since = "" if e["site"].lower() in failed else (since or r["when"])
            e["fixed"], e["fixed_at"] = bool(since), since
        gone = _stamp(e["fixed_at"]) if e["fixed"] else None
        if gone and now - gone > timedelta(days=FIXED_DAYS):
            continue
        out.append(e)
    return out


def load_state_safe(name):
    try:
        return json.loads((paths.P("state") / f"{name}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def hide_employer(name, hide=True):
    """'Never show <employer>' on a card: employers.json 'excluded' gains (or loses) the name. Whole-word match from
    the next search on (jf/matching.names_employer)."""
    name = " ".join(str(name or "").split())[:120]
    if len(name) < 2:
        return {"error": "no employer name"}
    f = paths.P("employers.json")
    text = f.read_text(encoding="utf-8") if f.exists() else ""
    data = json.loads(text) if text else {}
    cur = [e for e in data.get("excluded", []) if e.strip().lower() != name.lower()]
    data["excluded"] = cur + ([name] if hide else [])
    safefile.backup(f)                   # a dated copy in state\backups, the newest 10 kept
    write_keeping_endings(f, replace_list(text, "excluded", data["excluded"], data))
    return {"ok": True, "excluded": data["excluded"]}


def replace_list(text, key, items, data, width=116):
    """Rewrite only the list under top-level `key`, keeping the rest of a hand-written JSON file (comments in
    '_about', blank lines, the career-site layout) exactly as it was. Falls back to a plain rewrite if the file cannot
    be edited in place safely; either way the result must read back as `data`."""
    m = re.search(r'(?m)^(\s*)"' + re.escape(key) + r'"\s*:\s*(?=\[)', text or "")
    if m:
        try:
            start = m.end()
            _, end = json.JSONDecoder().raw_decode(text, start)
            one = json.dumps(items, ensure_ascii=False)
            if len(m.group(0).lstrip()) + len(m.group(1)) + len(one) > width:   # wrap like career_sites
                pad = " " * (len(m.group(0).split("\n")[-1]) + 1)   # under the first item, after '['
                lines, line = [], ""
                for s in (json.dumps(x, ensure_ascii=False) for x in items):
                    if line and len(pad) + len(line) + len(s) + 2 > width:
                        lines.append(line + ",")
                        line = ""
                    line += (", " if line else "") + s
                one = "[" + ("\n" + pad).join(lines + [line]) + "]"
            new = text[:start] + one + text[end:]
            if json.loads(new) == data:
                return new
        except ValueError:
            pass
    return json.dumps(data, indent=2, ensure_ascii=False)


def last_search_time():
    """When the last search finished (last_results.json's time), so an open page notices a search it did not start."""
    try:
        return (paths.P("last_results.json")).stat().st_mtime
    except OSError:
        return None


def _paid_on(cfg):
    from jf import paid_rule
    from jf.linkedin_search import paid_on
    return paid_on(paid_rule.fold(cfg))          # the screens say what the one rule says (review 0445, finding 6)


def _paid_cap(cfg):
    """The most one paid run can cost (config max_spend_usd_per_run), for the screens to name beside the estimate."""
    from jf.linkedin_search import settings
    try:
        return float(settings(cfg)["max_spend_usd_per_run"])
    except (TypeError, ValueError, AttributeError):
        return 0.5


def _safe_cfg():
    try:
        return _cfg()
    except (OSError, ValueError):
        return {}


def paid_enabled():
    """Is the paid-search switch on? Read from config.json each time, so the page follows a change at once."""
    try:
        return _paid_on(_cfg())
    except (OSError, ValueError):       # config.json missing or unreadable: paid stays OFF
        return False


# second batch item 10: the one plain answer when last_results.json is missing or cannot be read
NO_RESULTS = "No search results yet - run a search (More > Search free sources only)."

_auto = {"checked": 0.0, "shown_at": 0.0, "last": None}


def auto_backup_tick(searching=False):
    """The automatic backup while the dashboard is open (jf/backup.py auto): checked at the first status poll and then
    once an hour, in its own thread, never during a search (the search does it itself when it ends), and only when the
    server runs on the real Job Finder folder (never for a test or a private copy). Returns the newest automatic backup
    for Settings > 4. Reminders, read again at most once a minute."""
    from jf import backup

    now = time.time()
    if paths.is_real_profile() and not searching and now - _auto["checked"] >= 3600:
        _auto["checked"] = now
        threading.Thread(target=backup.auto, name="automatic backup", daemon=True).start()
    if now - _auto["shown_at"] >= 60:
        _auto.update(shown_at=now, last=backup.last_auto() if paths.is_real_profile() else None, hours=backup.every_hours(), attempt=backup.last_attempt())
    return {"hours": _auto.get("hours", backup.DEFAULT_HOURS), "keep": backup.AUTO_KEEP, "folder": backup.AUTO_DIR, "last": _auto["last"],
            "attempt": _auto.get("attempt"),                  # AZ silent C2: the card says when the last automatic try failed, and why
            "note": backup.privacy_note(backup.default_dir(), _profile_language())}


_PROGRAM_SOURCE = Path(__file__).resolve().parent.parent
_changed = {"at": 0.0, "source": None, "value": False}
_changed_lock = threading.Lock()


def _program_stamp():
    """Track program files without comparing their archive timestamps with this PC's clock."""
    files = {}
    try:
        for pattern in ("*.py", "*.js"):
            for path in _PROGRAM_SOURCE.rglob(pattern):
                try:
                    info = path.stat()
                except FileNotFoundError:
                    continue
                if stat.S_ISREG(info.st_mode):
                    files[path] = (info.st_mtime_ns, info.st_size, info.st_ino)
    except OSError:
        return None
    return files


def files_changed():
    """Ask for a restart after a change to the running program, polling at most every 20 seconds."""
    with _changed_lock:
        now = time.monotonic()
        if not _changed["value"] and now - _changed["at"] >= 20:
            _changed["at"] = now
            current = _program_stamp()
            if current is not None:
                if _changed["source"] is None:
                    _changed["source"] = current
                else:
                    _changed["value"] = current != _changed["source"]
        return _changed["value"]


def fault_sentence(e):
    """E9-05: the plain sentence for an unexpected fault: no error class, no file name; the detail stays in errors.log."""
    from jf import i18n
    lang = _profile_language()
    if isinstance(e, (ImportError, AttributeError, NameError)) and files_changed():
        return i18n.t("dash.run.err_updated", lang)
    if isinstance(e, (PermissionError, OSError)):
        return i18n.t("dash.run.err_write", lang)
    if isinstance(e, (json.JSONDecodeError, UnicodeDecodeError)):
        return i18n.t("dash.run.err_damaged", lang)
    return i18n.t("dash.run.err_other", lang)


def _profile_language():
    """The language of the profile (config profile.ui_language), English when there is none; for sentences this server builds itself."""
    from jf import i18n
    try:
        return i18n.language(load_json(paths.P("config.json"), {}))
    except Exception as e:  # noqa: BLE001 - never lose a status answer for its words
        errlog.warn("server words: reading the profile language", e, "English was used.")
        return i18n.REFERENCE


def _repair_offers():
    """Second batch item 8: for each damaged copy beside the program, the backup that would be put back (only read
    when there is a damaged copy, so the status poll stays cheap)."""
    if not safefile.damaged_files(paths.profile_dir()):
        return []
    from jf.tracker import repair
    return repair.offers()


_recent_err = {"key": None, "value": []}


def recent_errors():
    """The times of the errors written to state\\errors.log in the last 24 hours (not warnings), for the bell (second
    batch item 5). Read again when the log changes, and every 10 minutes as the 24 hours move on."""
    try:
        st = errlog.ERRORS.stat()
        key = (str(errlog.ERRORS), st.st_mtime_ns, st.st_size, int(time.time() // 600))
    except OSError:
        return []
    if _recent_err["key"] != key:
        _recent_err.update(key=key, value=errlog.errors_since(24))
    return _recent_err["value"]


_sched_last = {"key": None, "value": None}


def scheduled_last():
    """Settings > 4. Reminders: the newest scheduled run, {at, result, ok}, or None (logging fix 5). Read again only
    when state\\scheduled_search.log has changed."""
    from jf import morning
    try:
        st = morning.LOG.stat()
    except OSError:
        return None
    key = (str(morning.LOG), st.st_mtime_ns, st.st_size)
    if _sched_last["key"] != key:
        _sched_last.update(key=key, value=morning.last_run())
    return _sched_last["value"]


def new_log(label):
    """A new log file for one run in state\\search_logs, named by its start time and what it is; the oldest are
    removed so KEEP_LOGS remain (only these logs)."""
    from datetime import datetime
    LOGS = logs_dir()
    LOGS.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:40] or "run"
    path = LOGS / f"{datetime.now():%Y%m%d-%H%M%S}-{slug}.log"
    n = 1
    while path.exists():
        n += 1
        path = LOGS / f"{datetime.now():%Y%m%d-%H%M%S}-{slug}-{n}.log"
    path.write_text(f"===== {label}, started {datetime.now():%Y-%m-%d %H:%M:%S}\n", encoding="utf-8")
    for old in sorted(LOGS.glob("[0-9]" * 8 + "-*.log"))[:-KEEP_LOGS]:
        try:
            old.unlink()
        except OSError:          # still open (a run that was stopped): try again next time
            pass
    return path


def kill_tree(pid):
    """End one process and the ones it started, by its exact id (never by name or pattern)."""
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True, timeout=20)
        else:
            os.kill(int(pid), 15)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass


FAILED_SHOWN = 600       # seconds a failed run's red pill and log stay on the page (walk W25)


class Runner:
    """One job at a time, output kept in a log file (state\\search_logs, one per run) and shown live."""
    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None
        self.stopped = False     # the last run was stopped by you (not a failure)
        self.stopping = False    # Stop was pressed once: the search is finishing and keeping what it found
        self.label, self.code, self.started, self.reload = "", None, 0.0, False
        self.nonce, self.nonce_at, self.plan_id = "", 0.0, ""
        self.cost_seq = 0
        self.queue = []          # 'Search everything': the steps still to run after this one, if it succeeds
        self.log_path = None     # this run's log in state\search_logs (shown live on the page)
        self.ended = 0.0         # when the last run ended (a failed run's red pill and log are shown for FAILED_SHOWN seconds only, walk W25)

    def running(self):
        alive = self.proc is not None and self.proc.poll() is None
        return alive or bool(self.queue and self.code in (None, 0) and self.proc is not None)

    def elsewhere(self):
        """A search this dashboard did not start (the morning search, a search from a command window) holding the
        search lock, as {pid, started, by}, or None (version 3, stage D)."""
        h = search_lock.holder()
        return h if h and not (self.proc is not None and int(h.get("pid", 0)) == self.proc.pid) else None

    STOP_GRACE = 90

    def _kill_later(self, proc):
        for _ in range(self.STOP_GRACE):
            if proc.poll() is not None:
                return
            time.sleep(1)
        kill_tree(proc.pid)

    def stop(self):
        """Stop the search (18 Nov 2026, the owner: the Search everything button becomes Stop while it runs). The steps still
        queued never start. Ends this search's own process and the processes it started, by exact process id - or, for a
        search this page did not start (the morning search, a command window), the process that holds the search lock.
        Returns 'own', 'elsewhere' or '' (nothing was running). A search that is stopped has written no history, so
        nothing is lost; the lock it held is released by the next search (its process no longer exists)."""
        with self.lock:
            self.queue = []
            if self.proc is not None and self.proc.poll() is None:
                self.stopped = True
                from jf import linkedin_search as _ls
                if "--linkedin-run" in getattr(self, "args", ()):
                    # Apify may have accepted the run while its ID is still on the way back.
                    if not self.stopping:
                        _ls.request_stop()
                        self.stopping = True
                        threading.Thread(target=self._kill_later, args=(self.proc,), daemon=True).start()
                    return "own"
                from jf import stop_request
                if self.gentle_stop_possible() and not stop_request.asked():
                    stop_request.ask()                  # H3 (audit 20): the first press lets the search keep what it found; a second ends it at once
                    self.stopping = True
                    self.stopped = False
                    return "gentle"
                kill_tree(self.proc.pid)
                if self.proc.poll() is None:            # taskkill refused or failed: end the process itself, never leave Stop doing nothing
                    try:
                        self.proc.kill()
                    except OSError:
                        pass
                return "own"
            h = self.elsewhere()
            if h and int(h.get("pid", 0)) not in (0, os.getpid()):
                kill_tree(int(h["pid"]))
                return "elsewhere"
            return ""

    def gentle_stop_possible(self):
        """A free search (not a redraw, a lookup or a paid step) can write what it has when asked to stop."""
        a = set(getattr(self, "args", ()))
        return not (a & {"--report-only", "--companies-only", "--linkedin-run", "--add-job"})

    def start(self, label, args, reload=True, then=(), run_id=""):
        with self.lock:
            if self.running() or (args != ACTIONS["redraw"][1] and self.elsewhere()):
                return False          # a refused start must not replace the run id the running search (and the next chained one) uses
            self.run_id = run_id
            self.stopped = False
            self.stopping = False
            self.paid_line = ""
            self.queue = list(then)
            self._launch(label, args, reload, append=False)
            return True

    def _launch(self, label, args, reload, append):
        if not append or self.log_path is None:     # each run its own file; the steps of 'Search everything' share one
            self.log_path = new_log(label)
        if not set(args) & {"--report-only", "--no-ai", "--companies-only"}:
            ensure_ollama()                          # 18 Nov 2026, the owner: a search starts the local AI itself (it is read ~4 minutes in)
        paid_attempt = ""
        if "--linkedin-run" in args and "--dry-run" not in args:
            from jf import linkedin_search
            linkedin_search.clear_stop()
            paid_attempt = secrets.token_hex(16)
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", JF_NO_OPEN="1", JF_BY="the dashboard",
                   JF_LOG_TIMES="1", JF_RUN_ID=getattr(self, "run_id", "") or "", JF_PAID_ATTEMPT_ID=paid_attempt)
        fh = open(self.log_path, "ab")
        self.proc = subprocess.Popen([sys.executable, str(BASE / "job_finder.py")] + args, cwd=str(BASE), stdout=fh,
                                     stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env)
        self.args = list(args)
        self.label, self.code, self.started, self.reload = label, None, time.time(), reload
        threading.Thread(target=self._wait, args=(fh, paid_attempt), daemon=True).start()

    def _wait(self, fh, paid_attempt):
        code = self.proc.wait()
        fh.close()
        self.code = code
        self.ended = time.time()
        if paid_attempt:
            self.paid_line = paid_line_after(code, attempt_id=paid_attempt)          # kept when a later free step fails
        with self.lock:
            if self.queue and code == 0:           # the next step of 'Search everything'
                label, nxt = self.queue[0]            # taken off the queue only after it has launched: while it launches (the local AI is looked for first) the run still counts as running, never "finished" between two steps
                self._launch(label, nxt, self.reload, append=True)
                if self.queue:
                    self.queue.pop(0)             # (Stop may have emptied it while the step launched)
            else:
                self.queue = []                    # a step failed: stop, nothing more runs

    def status(self, notices=False):
        # R124-1: the notices (a damaged settings file put back) are handed over only to the caller that will show them (the dashboard's own poll asks with ?notices=1);
        # the setup page, a Restart wait or an action's answer never use them up
        try:
            whole = self.log_path.read_text(encoding="utf-8", errors="replace") if self.label and self.log_path else ""
        except OSError:
            whole = ""
        log = whole[-6000:]
        run = self.running()
        code = None if run else (self.proc.returncode if self.proc else None)
        searched = bool(self.label) and self.label not in (ACTIONS["redraw"][0], ACTIONS["companies"][0])   # a redraw or a website lookup is not a search: no notification
        _lg = i18n.language(_safe_cfg())
        label_shown, failed_text = self.label, ""
        if not run and code not in (None, 0) and not self.stopped and self.ended and time.time() - self.ended > FAILED_SHOWN:
            whole = log = ""                         # an old failure's log is not shown again on every screen after a reload (walk W25); the log file stays on disk
            if searched:                             # AZ silent D1: a search that stopped with a problem stays red, with when, until a later run; a person
                failed_text = i18n.t("dash.run.problem_earlier", _lg,      # who walked away must not come back to "Ready" and the old list as if nothing happened
                                     when=datetime.fromtimestamp(self.ended).strftime("%H:%M" if datetime.fromtimestamp(self.ended).date() == datetime.now().date() else "%Y-%m-%d %H:%M"))
            else:                                    # a redraw or a lookup that failed long ago is cleared, as before (W25)
                code, label_shown = None, ""
        return {"running": run, "label": label_shown, "label_text": label_words(label_shown, _lg), "code": code, "failed_text": failed_text, "stopped": bool(self.stopped and not run), "stopping": bool(self.stopping and run),
                "seconds": int(time.time() - self.started) if run else 0, "log": log, "reload": self.reload,
                "paid": paid_enabled(), "paid_cap": _paid_cap(_safe_cfg()), "paid_line": getattr(self, "paid_line", ""),
                "paid_step": run and "--linkedin-run" in getattr(self, "args", ()),
                "progress": progress(whole if run else "", self.label), "conn": connections(),
                "search": searched, "summary": search_summary() if searched and not run and code == 0 else None,
                "elsewhere": None if run else self.elsewhere(), "cut_off": (not run) and search_lock.cut_off(), "last_search": last_search_time(),
                "schedule": schedule.status(), "timer": timer_status(), "damaged": safefile.damaged_files(paths.profile_dir()), "scheduled_last": scheduled_last(),
                "errors_24h": recent_errors(), "repair": _repair_offers(), "notices": safefile.take_notices() if notices else [], "updated": files_changed(),
                "auto_backup": auto_backup_tick(searching=bool(run or self.elsewhere()))}

    def capture(self, args, *, plan_result=None):
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", JF_NO_OPEN="1")
        env.pop("JF_PAID_PLAN_RESULT", None)
        if plan_result is not None:
            env["JF_PAID_PLAN_RESULT"] = str(plan_result)
        r = subprocess.run([sys.executable, str(BASE / "job_finder.py")] + args, cwd=str(BASE), capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=120, env=env, stdin=subprocess.DEVNULL)
        return r.returncode, (r.stdout + r.stderr)

    def capture_paid_plan(self, args):
        # A new private directory for each cost check keeps the result apart from stdout and stderr.
        with tempfile.TemporaryDirectory(prefix="jf-paid-plan-") as folder:
            path = Path(folder) / "refusal.json"
            code, text = self.capture(args, plan_result=path)
            refusal = None
            if code != 0:
                try:
                    with path.open("rb") as result:
                        data = result.read(2049)
                    if len(data) <= 2048:
                        refusal = json.loads(data)
                except (OSError, ValueError, RecursionError):
                    pass
            return code, text, refusal


def rebuild_cut_off_report(f):
    """B1 (audit 20): a report.html that does not end with </html> was cut off (a search killed while it wrote). Draw it again
    from last_results.json (what --report-only does); with no usable results the page is left to the first-start page.
    Returns True when the page was rebuilt."""
    cut = False
    try:
        text = f.read_bytes().decode("utf-8", "replace")
        last = advert_store.last_results_or_none()
        from jf.web import page as _pg
        cut = not text.rstrip().lower().endswith("</html>")
        if not cut and not _pg.out_of_step(text, last):     # B2: a page from another search than last_results.json is drawn again too
            return False
        cfg = _cfg()
        from collections import Counter
        from jf.web import page as report
        last["stats"]["rejected"] = Counter(last["stats"]["rejected"])
        report.RUN_ID = last.get("run_id") or ""
        report.write_report(cfg, last["jobs"], [tuple(s) for s in last["statuses"]], last["ai_status"], last["stats"],
                            last["history"], last["near_misses"], last.get("when"))
        errlog.warn("report page: it was cut off or from another search than the results", ValueError("report.html did not end"), "The page was rebuilt from the last finished search.")
        return True
    except Exception as e:                # noqa: BLE001 - nothing to rebuild from: the first-start page is shown
        if cut:
            try:
                f.unlink()
            except OSError:
                pass
        errlog.warn("report page: rebuilding a cut-off page", e, "The first-start page is shown until the next search.")
        return False




DRAWN_ONCE = ("diagnostics", "li-search", "whynot")      # the Health blocks the server writes once into the page in its language (the Health details, the LinkedIn searches panel)


def _details_block(doc, block_id):
    """The whole <details ... id=block_id> element of the page (it may hold details of its own), "" when the page has none."""
    m = re.search(r"<details class=[\"']diag[\"'] id=[\"']%s[\"']" % re.escape(block_id), doc)
    if not m:
        return ""
    at = i = m.start()
    depth = 0
    while True:                        # the block holds details of its own: count them to find its end
        nxt = [(doc.find(t, i), t) for t in ("<details", "</details>") if doc.find(t, i) >= 0]
        if not nxt:
            return ""
        i, t = min(nxt)
        depth += 1 if t == "<details" else -1
        i += len(t)
        if depth == 0:
            return doc[at:i]


def redraw_report_in_language():
    """The Health details block of redraw_report_blocks() (html), "" when nothing was drawn."""
    return redraw_report_blocks().get("diagnostics", "")


def redraw_report_blocks():
    """The page's own words that are written once (the Health details: CV line, exports, search terms; the LinkedIn searches panel) are in the language the report was
    drawn in, so a language switch draws the report again from last_results.json in the new language (the same draw as --report-only). Returns {block id: html} for
    each DRAWN_ONCE block, for the open page to put in place of its own; {} when nothing was drawn: nothing to draw from, or a failure, leaves the page as it is (the next
    search draws it in the new language)."""
    try:
        last = advert_store.last_results_or_none()
        if not isinstance(last, dict) or not last.get("jobs") and not last.get("stats"):
            return {}
        cfg = _cfg()
        from collections import Counter
        from jf.web import page as report
        last["stats"]["rejected"] = Counter(last["stats"]["rejected"])
        report.RUN_ID = last.get("run_id") or ""
        report.write_report(cfg, last["jobs"], [tuple(s) for s in last["statuses"]], last["ai_status"], last["stats"],
                            last["history"], last["near_misses"], last.get("when"))
        doc = paths.P("report.html").read_text(encoding="utf-8")
        return {k: v for k, v in ((b, _details_block(doc, b)) for b in DRAWN_ONCE) if v}
    except Exception as e:                # noqa: BLE001 - the page stays as it was
        errlog.warn("report page: drawing it again in the new language", e, "The page keeps its old words until the next search.")
        return {}


def bare_first_page(path="report.html"):
    """R124-2: the plain first-start page, in the profile's language, with its own copy of the catalogue and a tr() over it, so the Run bar (which asks tr() for its words) never shows a raw
    key such as dash.run.ai_down. The catalogue blob is filled with the language in force when the page is served."""
    try:
        from jf import i18n
        lang = i18n.language(_cfg() if paths.P("config.json").is_file() else {})
        title, none = i18n.t("first.title", lang), i18n.t("first.none_yet", lang)
        tab_title = i18n.t("pg.title", lang, page=i18n.t("pg.decide", lang))      # R124-2: the browser tab says the page, like the dashboard's tabs do
    except Exception as e:       # noqa: BLE001 - English is the fallback
        errlog.warn("first-start page: the profile's language could not be read", e)
        lang, title, none = "en-GB", "Job Finder", ""
        tab_title = "Job Finder"
    esc = lambda x: str(x).replace("&", "&amp;").replace("<", "&lt;")
    return (('<!DOCTYPE html><html lang="%s"><head><meta charset="utf-8"><title>%s</title></head>' % (esc(lang), esc(tab_title))
             + '<style>.btn{background:transparent;color:inherit;border:1px solid currentColor;border-radius:6px;padding:6px 12px;font:inherit;cursor:pointer}'
               '.btn:hover{opacity:.8}svg{width:1em;height:1em;vertical-align:-.125em}</style>'
               '<body style="background:#0a1020;color:#eaf2f8;font-family:Segoe UI,sans-serif;margin:24px">'
               '<h1>%s</h1><p>%s</p><div class="tiles"></div>' % (esc(title), none)
             + '<script type="application/json" id="i18n">{}</script>'
               "<script>let I18N={language:'" + esc(lang) + "',catalogue:{}};try{I18N=JSON.parse(document.getElementById('i18n').textContent)}catch(e){}"
               r"const tr=(k,f)=>{const s=(I18N.catalogue||{})[k];return s==null?k:(f?s.replace(/\{(\w+)\}/g,(m,n)=>n in f?f[n]:m):s)};</script></body></html>")).encode("utf-8")


def first_dashboard():
    """The dashboard with no jobs in it (walk W1): a profile that has a config.json but no search yet still gets the full page, so
    Settings, What I'm looking for and the CV page can be reached before the first search. None when it cannot be drawn
    (no config, or a config the page cannot be drawn from): the plain first-start page is then used."""
    try:
        from jf.web import page as report
        cfg = _cfg()
        from collections import Counter
        report.write_report(cfg, [], [], "off", {"adverts_read": Counter(), "in_area": Counter(), "rejected": Counter(), "ai": {"model": "none"}, "cv": {"read": False, "file": "", "note": "No CV read yet"}, "useful_terms": []})
        return paths.P("report.html").read_bytes()
    except Exception as e:                # noqa: BLE001  (the plain page below is the answer; the cause goes to the error log)
        errlog.warn("first dashboard: drawing the empty page", e, "The plain first-start page is shown instead.")
        return None


def _first_run():
    """True while the setup wizard should be shown instead of the dashboard (never for a folder that already has a config.json and no wizard in progress)."""
    from jf import setup_api
    return setup_api.needs_setup()


def not_opened_page():
    """AZ privacy 15: what a caller sees that did not come through Job Finder's own start address (another program, another Windows
    account, a bookmark in a fresh browser). Says how to open Job Finder; shows nothing of the person's data."""
    import html as _html
    from jf import i18n
    lg = i18n.language(_safe_cfg())
    return ('<!doctype html><html lang="%s"><meta charset="utf-8"><title>Job Finder</title>'
            '<style>body{font-family:system-ui,sans-serif;max-width:40em;margin:3em auto;line-height:1.5}</style>'
            '<body><h1>%s</h1><p>%s</p><p>%s</p></body></html>'
            % (_html.escape(lg), _html.escape(i18n.t("srv.not_opened_title", lg)), _html.escape(i18n.t("srv.not_opened_text", lg)),
               _html.escape(i18n.t("srv.not_opened_why", lg))))


def make_handler(token, runner, port, stop, launch=None):
    """`launch`: this run's start key (jf/web/launch_key.py). Without one a key nobody knows is drawn, so the pages stay closed (fail closed)."""
    from jf.web import launch_key
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"{launch_key.page_host()}.localhost:{port}"}     # the last: where the browser holds the page cookie
    launch = launch or launch_key.new_launch_key()
    page_secret = launch_key.page_secret()
    client_errors = [0]          # script errors the page has reported since this server started
    ctx = types.SimpleNamespace(runner=runner, stop=stop, client_errors=client_errors)      # what the route handlers in jf/web/api are given

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, code, body, ctype="application/json; charset=utf-8"):
            if isinstance(body, dict) and ctype.startswith("application/json"):      # S14-12: every JSON answer, setup routes or dashboard routes, is said in the profile's language
                from jf import setup_api
                body = setup_api._in_profile_language(body)
            data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")                      # audit 11 L1: no other page may frame this one
            self.send_header("Content-Security-Policy", "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.send_header("Referrer-Policy", "no-referrer")               # audit 11 L2: job sites do not learn the local address
            try:
                self.end_headers()
                self.wfile.write(data)
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                # the asker hung up first (for example a second start checking 'is Job Finder running?'): nothing to
                # do, and no traceback in the Job Finder window (the owner saw one, 16 Nov 2026)
                self.close_connection = True

        def ok_host(self):
            if self.headers.get("Host") not in hosts:
                self.reply(403, {"error": "wrong host"})
                return False
            return True

        def has_page_session(self):
            """AZ privacy 15 / R-23: pages, results files and the token go only to the browser that came through this run's start address."""
            if launch_key.has_session(self.headers.get("Cookie"), page_secret, port):
                return True
            self.reply(403, not_opened_page(), "text/html; charset=utf-8")
            return False

        def open_with_key(self):
            """GET /open?k=<start key>: the one address Job Finder opens itself; swaps the key for the page cookie and goes to the page."""
            from urllib.parse import parse_qs
            k = (parse_qs(self.path.partition("?")[2]).get("k") or [""])[0]
            if not secrets.compare_digest(k, launch):
                return self.reply(403, not_opened_page(), "text/html; charset=utf-8")
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Set-Cookie", launch_key.set_cookie_header(page_secret, port))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def same_site(self):
            if launch_key.cross_site(self.headers, port):
                self.reply(403, {"error": "cross_site"})          # a code, not a sentence: no person reads it (the browser sent it for another site)
                return False
            return True

        def authed(self):
            if not secrets.compare_digest(self.headers.get("X-JF-Token") or "", token):
                self.reply(403, {"error": "missing or wrong token", "profile": morning.profile_hash()})   # B10 (audit 20): a hash only
                return False
            return True

        def body(self):
            n = int(self.headers.get("Content-Length") or 0)
            try:
                return json.loads(self.rfile.read(n) or b"{}") if n <= 25_000_000 else {}
            except ValueError:
                return {}

        def guarded(self, fn, method):
            """Run one request; an unexpected fault is written in full to state\\errors.log and answered with a
            plain 500, so the page can say that it failed instead of waiting on a closed connection."""
            try:
                fn()
            except errlog.QUIET:
                self.close_connection = True
            except Exception as e:
                errlog.record(f"dashboard server, {method} {self.path.split('?')[0]}", e)
                self.reply(500, {"error": fault_sentence(e)})

        def do_GET(self):
            self.guarded(self._get, "GET")

        def do_POST(self):
            self.guarded(self._post, "POST")

        def download_profile(self):
            """Stream a verified copy to the authenticated browser's Downloads folder."""
            from shutil import copyfileobj
            from jf import backup

            if not self.same_site():
                return
            with _WRITE_LOCK:
                if runner.running() or runner.elsewhere():
                    return self.reply(409, {"error": "Wait for the search to finish before downloading your data."})
                result = backup.make(managed_only=True)
                if not result.get("ok"):
                    return self.reply(500, {"error": result.get("text") or "Your data could not be downloaded."})
                with Path(result["path"]).open("rb") as archive:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/zip")
                    self.send_header("Content-Disposition", 'attachment; filename="Job Finder data.zip"')
                    self.send_header("Content-Length", str(os.fstat(archive.fileno()).st_size))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    copyfileobj(archive, self.wfile)

        def _get(self):
            if not self.ok_host():
                return
            path = self.path.split("?")[0].lstrip("/") or "report.html"
            if path == "api/status":
                return self.reply(200, runner.status(notices="notices=1" in self.path.partition("?")[2].split("&"))) if self.authed() else None
            if path == "open":
                return self.open_with_key()
            if not self.has_page_session():
                return
            if path == "download-profile":
                return self.download_profile()
            if path == "setup" or (path == "report.html" and _first_run()):     # P2 SETUP: the setup wizard (first start, or from Settings)
                from jf import setup_api
                return self.reply(200, setup_api.page_html(token), "text/html; charset=utf-8")
            if path not in SERVE:
                return self.reply(404, {"error": "not found"})
            f = paths.P(path)
            if not f.exists() and path != "report.html":
                return self.reply(404, "Run a search first: there is no " + path + " yet.", "text/plain; charset=utf-8")
            if path == "report.html" and f.exists():
                rebuild_cut_off_report(f)
            data = f.read_bytes() if f.exists() else (first_dashboard() if path == "report.html" else None) or bare_first_page(path)     # first start: a page with the Run buttons, nothing else
            if path == "report.html":
                html = data.decode("utf-8")
                live_marks = marks_store.load()
                try:
                    from jf.web import page as _page
                    html = _page.refresh_scripts(html)       # R57-1b: a report.html built by an older version gets this version's scripts
                    html = _page.compact_report_adverts(html, live_marks)
                    live_marks = _page.compact_marks(live_marks)
                except Exception as e:                       # noqa: BLE001 - the page as it was is still served
                    errlog.warn("report page: refreshing its scripts", e, "The page was served as it was written.")
                if "<!--jf-runbar-->" in html:     # the Run bar sits in the header, under the title row
                    html = html.replace("<!--jf-runbar-->", _panel(), 1)
                else:                              # a page drawn before the Stitch layout, or the first-start page
                    html = html.replace('<div class="tiles">', _panel() + '<div class="tiles">', 1)
                html = _put_before(html, "</body>", SCRIPT.replace("%TOKEN%", token), "scripts at the end of the page")
                # marks.json as it is NOW (the page's own copy is from the last redraw): a fresh browser, a private
                # window or another port then sees every mark made since the last search (button test, 17 Nov 2026)
                live = json.dumps(live_marks, ensure_ascii=False).replace("<", "\\u003c")
                html = _put_before(html, '<script type="application/json" id="data">', f'<script type="application/json" id="livemarks">{live}</script>', "live marks")
                # Job Finder's language (S53, P6.3): the catalogue as config.json says NOW, so a switch made since the last search shows at once (the generated page has its own copy for a plain file)
                try:
                    from jf import i18n, pack_copy
                    pc = i18n.page_catalogue(_cfg() if paths.P("config.json").is_file() else {})
                    pc["health_copy"] = pack_copy.load("health_copy", pc["language"])       # the Health words of the language NOW (the page's own copy may have been written in another)
                    cat = json.dumps(pc, ensure_ascii=False).replace("</", "<\\/")
                    if 'id="first-empty"' in html:     # the bare first-start page (no report yet): its one sentence and its language come from the catalogue too
                        import html as _html
                        from jf import live_words
                        html = re.sub(r'(<p id="first-empty">).*?(</p>)', lambda m: m.group(1) + _html.escape(live_words.first_empty(pc["language"])) + m.group(2), html, count=1, flags=re.S)
                        html = html.replace('<html lang="en-GB">', '<html lang="%s">' % _html.escape(pc["language"]), 1)
                    html, n_cat = re.subn(r'<script type="application/json" id="i18n">.*?</script>', lambda m: '<script type="application/json" id="i18n">' + cat + '</script>', html, count=1, flags=re.S)
                    if not n_cat:
                        errlog.warn("report page: slot 'language catalogue' not found", None, "The page was served with the language it was written in.")
                except Exception as e:
                    print("language catalogue not refreshed:", e)
                import hashlib       # which profile this page belongs to, so a browser's marks from another profile at the same address are set aside (walk R52-10); a hash, never the path
                pid = hashlib.sha256(str(paths.profile_dir()).lower().encode("utf-8")).hexdigest()[:12]
                gen = marks_store.generation()               # re-review G: no token (the file could not be kept) serves the old-format id, so nothing is set aside for nothing
                pid += ("-" + gen) if gen else ""             # AZ-6.F42, F43: after Delete all my data or Replace everything the browser's copy of the marks is set aside, never sent back
                html = _put_before(html, '<script type="application/json" id="livemarks">', f'<script>window.JF_PROFILE="{pid}";</script>', "profile id")
                from jf import setup_api
                if setup_api.setup_paused():
                    html = _put_before(html, '<script type="application/json" id="livemarks">', '<script>window.JF_SETUP_PAUSED=true;</script>', "paused setup")
                data = html.encode("utf-8")
            self.reply(200, data, SERVE[path])

        def _post(self):
            if not (self.ok_host() and self.same_site() and self.authed()):
                return
            p, b = self.path.split("?")[0], self.body()
            if p.startswith("/api/setup/"):          # P2 SETUP: every wizard call (jf/setup_api.py); answers are {ok, ...} or one message + one button
                from jf import setup_api
                code, out = setup_api.handle(p[len("/api/setup/"):], b, setup_api.Services(runner))
                return self.reply(code, out)
            from jf.web import api      # R.2 M6b: one module per area in jf/web/api; each handler is f(handler, path, body, ctx)
            fn = api.ROUTES.get(p) or next((f for prefix, f in api.PREFIXES.items() if p.startswith(prefix)), None)
            if fn:
                return fn(self, p, b, ctx)
            self.reply(404, {"error": "not found"})

    H.page_cookie = f"{launch_key.cookie_name(port)}={launch_key.session_value(page_secret, port)}"     # what the browser holds after the start address (tests send it)
    return H


class OneServer(ThreadingHTTPServer):
    """Never shares its address. Python's HTTP server sets SO_REUSEADDR, which on Windows lets a second program
    listen on a port that is already in use; here the port is taken exclusively instead."""
    allow_reuse_address = False

    def handle_error(self, request, client_address):
        """A caller that hangs up early (a second start asking 'is Job Finder running?', a closed tab) is not a fault:
        no traceback in the Job Finder window for it (the owner saw one, 16 Nov 2026). Anything else is printed as before
        and written in full to state\\errors.log."""
        import sys as _sys
        if isinstance(_sys.exc_info()[1], errlog.QUIET):
            return
        errlog.record(f"dashboard server (request from {client_address[0] if client_address else '?'})")
        super().handle_error(request, client_address)

    def server_bind(self):
        import socket
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def _thread_fault(args, _before=threading.excepthook):
    """A fault in one of the server's own threads (the search runner, a shutdown) is written to state\\errors.log
    too, then shown in the window as before."""
    if not issubclass(args.exc_type, errlog.QUIET):
        errlog.record(f"dashboard server, thread {getattr(args.thread, 'name', '?')}", args.exc_value)
    _before(args)


RESTART = [False]      # set by /api/restart; serve() then exits with RESTART_CODE and Open Job Finder.bat starts it again
RESTART_CODE = 75


def serve(open_browser=True, say=print):
    threading.excepthook = _thread_fault
    token, runner = secrets.token_urlsafe(24), Runner()
    from jf.web import launch_key
    from jf import launch as jf_launch           # the NO-WINDOWS launcher: `launch` below is this run's launch word
    launch = launch_key.new_launch_key()        # AZ privacy 15: this run's start address; the pages open only through it
    srv = None
    from jf import program_lock
    other = program_lock.acquire()                                  # D10-07: one Job Finder per data folder
    if other:
        url = f"http://127.0.0.1:{other.get('port') or PORT_RANGE[0]}/"
        say(f"Job Finder is already running on this data folder at {url} - opening it. This window can be closed.")
        if open_browser:
            jf_launch.open_url(launch_key.open_url(other.get('port') or PORT_RANGE[0]))     # its own start address (state/launch.json of this profile)
        return 0
    _changed.update(at=time.monotonic(), source=_program_stamp(), value=False)
    drawn = False
    for port in PORT_RANGE:
        if already_running(port, morning.profile_hash()):
            # a second double-click on the shortcut: show the Job Finder that is already open instead of starting
            # another one (before 16 Nov 2026 a second copy took the same address and both said 'running')
            url = f"http://127.0.0.1:{port}/"
            program_lock.release()
            say(f"Job Finder is already running at {url} - opening it. This window can be closed.")
            if open_browser:
                jf_launch.open_url(launch_key.open_url(port))
            return 0
        if not drawn:      # review HIGH: a new cookie secret each start (kept only over a restart the page asked for); review 0350 #3: drawn
            launch_key.start_secret()   # only once this start holds the folder and no other copy answers, so a second start never changes the running one's
            drawn = True
        try:
            holder = {}
            srv = OneServer(("127.0.0.1", port), make_handler(token, runner, port, lambda: holder["s"].shutdown(), launch=launch))
            holder["s"] = srv
            break
        except OSError:
            continue
    if srv is None:
        program_lock.release()
        say("Could not find a free port between 8765 and 8784. Close other copies of Job Finder and try again.")
        return 1
    from jf import connections
    from jf.core import prune
    try:
        with _WRITE_LOCK:
            prune.sweep_safety(paths.profile_dir())
    except OSError as e:
        errlog.warn("expiring recovery copies at startup", e)
    connections.migrate_on_start()                                                      # R-04: an old key typed into config.json goes into Windows Credential Manager
    TIMER.update(state=schedule_timer.new_state(datetime.now()), runner=runner)         # D-34: timed free searches run only while Job Finder is open
    timer_stop = threading.Event()
    threading.Thread(target=_timer_loop, args=(runner, TIMER["state"], timer_stop), daemon=True, name="timer").start()
    program_lock.set_port(srv.server_port)
    launch_key.record(srv.server_port, launch)
    url = f"http://127.0.0.1:{srv.server_port}/"
    say(f"Job Finder is running at {url}")
    say("Keep this window open while you use the dashboard. Close it, or press Quit on the page, to stop.")
    if open_browser:
        jf_launch.open_url(launch_key.open_url(srv.server_port, launch))     # never printed: the window shows the plain address only
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        timer_stop.set()
        if runner.running():
            runner.proc.terminate()
        srv.server_close()
        launch_key.forget()
        program_lock.release()
    if RESTART[0]:
        launch_key.keep_for_restart()           # the open tab's cookie keeps working after the restart
        say("Restarting Job Finder with the latest code ...")
        return RESTART_CODE
    say("Stopped.")
    return 0
