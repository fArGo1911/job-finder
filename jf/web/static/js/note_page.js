// S80 / P5.9 A short note to one person: the panel that opens from a person on the People view (follow_page.js draws the button and the panel through ntButtonHtml and
// ntPanelHtml). Every word comes from the note/copy_words route (packs/note_copy.json, with its Swedish rows in the catalogue); this file holds none of its own.
// Nothing is sent anywhere: the note is built from fixed lines and the person's own sentences by routes on this PC, the text goes to the clipboard only when Copy is pressed,
// and I sent it records the person's own word. Only the optional help (E10) can reach a cloud AI, after its own question, with the advert text alone.
const NT = {words: null, loading: false, failed: false, s: null};
const nw = (k, o) => String(((NT.words || {})[k]) == null ? '' : NT.words[k]).replace(/\{(\w+)\}/g, (_, n) => (o && o[n] != null ? o[n] : ''));
const ntPost = (route, body) => window.JF_CTL.post('/api/setup/note/' + route, Object.assign({today: ymd(new Date())}, body || {}));
const NT_MAX = 300;
let ntTimer = 0;

function ntWordsLoad() {                  // the words, once; the page draws again when they are here
  if (NT.words || NT.loading || NT.failed || !window.JF_CTL) return;
  NT.loading = true;
  ntPost('copy_words').then(a => { if (!a || !a.ok) throw new Error('note words'); NT.words = a.copy; })
    .catch(e => { jfWarn(String(e && e.message), e); NT.failed = true; }).finally(() => { NT.loading = false; render(); });
}
const ntFirst = p => { const parts = String(p.name || '').trim().split(/\s+/); return parts.length > 1 && parts[0].replace(/\.$/, '').length > 1 ? parts[0] : String(p.name || ''); };
const ntChars = t => Array.from(String(t || ''));
const ntShowing = p => !!(NT.s && p && NT.s.id === p.id);
const ntJobBody = () => { const j = fbJob(NT.s.key), reqs = fbReqsOf(NT.s.key).map(r => r.text); return {id: NT.s.id, job_key: NT.s.key, title: j.title || '', employer: j.employer || '', requirements: reqs}; };

function ntButtonHtml(p) {                // the button on the person's panel (S68 E6); a person with no job gets the one line that says what to do
  ntWordsLoad(); if (!NT.words) return '';
  if (!p.links.length) return `<span class="when">${esc(nw('no_person_job', {name: p.name}))}</span>`;
  return `<button class="btn small primary" data-nt="open" data-id="${esc(p.id)}">${esc(nw('open'))}</button>`;
}

function ntOpen(p, key) {
  NT.s = {id: p.id, key: key || p.links[0].job_key, name: p.name, first: ntFirst(p), links: p.links.map(l => l.job_key), built: null, text: '', chk: null, ai: null, own: '', cands: null, copied: false, sentDay: '',
    ask: false, aiAsk: false, aiBusy: false, aiTexts: [], msg: '', cut: false, details: false, failed: false};
  render(); ntBuild({});
}
function ntBuild(o) {                     // build (or rebuild with a chosen own sentence); a saved draft for this job comes back as it was
  const s = NT.s; if (!s) return Promise.resolve();
  return ntPost('build', Object.assign(ntJobBody(), {chosen: o.chosen || undefined, skip: o.skip || []})).then(a => {
    if (!NT.s || NT.s !== s) return;
    if (!a || !a.ok) { s.failed = true; return render(); }
    s.built = a; s.ai = a.ai; s.own = ((a.lines || []).find(l => l.kind === 'own') || {}).text || ''; s.cands = null;
    if (a.saved && !o.fresh) { s.text = a.saved.text; s.copied = !!a.saved.copied_at; s.sentDay = a.saved.sent_at || ''; s.chk = null; render(); ntCheck(false); }
    else { s.text = a.text; s.chk = a.check; s.copied = false; render(); if (o.fresh) ntCheck(true); }
  }).catch(e => { jfWarn(String(e && e.message), e); s.failed = true; render(); });
}
function ntCheck(save) {                  // the sentence check on the note as it stands; the draft is kept as you type (save)
  const s = NT.s; if (!s) return;
  ntPost('check', Object.assign(ntJobBody(), {text: s.text, ai: s.aiTexts, save: !!save})).then(a => {
    if (!NT.s || NT.s !== s || !a || !a.ok) return;
    s.chk = a.check; ntLive();
  });
}
function ntLive() {                       // only the part under the box is drawn again, so typing is never interrupted
  const el = document.getElementById('nt-live'); if (el && NT.s) el.innerHTML = ntLiveHtml();
}

function ntRowsHtml(rows) {
  return rows.map(r => `<li><span>${esc(r.text)}</span> <span class="chip${r.source === 'none' ? ' bad' : ''}">${r.source === 'none' ? '✕' : '✓'} ${esc(r.label)}</span></li>`).join('');
}
function ntLiveHtml() {
  const s = NT.s, c = s.chk, n = ntChars(s.text).length, over = n > NT_MAX, b = s.built || {};
  const why = !c ? '' : over ? nw('too_long', {k: n - NT_MAX}) : c.blocked ? nw(c.blocked_lines.length === 1 ? 'blocked' : 'blocked_many', {n: c.blocked_lines.length}) : !s.text.trim() ? nw('label_empty') : '';
  const can = !!(c && c.can_copy) && !over;
  const hasOwn = !!s.own || (b.lines || []).some(l => l.kind === 'own');
  const sent = s.sentDay ? `<p class="when">${esc(nw('marked_sent'))} ${esc(niceDate(s.sentDay))}</p>` : '';
  const task = !s.ask ? '' : `<div class="fbform" role="group" aria-label="${esc(nw('task_ask'))}"><span>${esc(nw('task_ask'))}</span>
    <button class="btn small primary" data-nt="sent" data-task="1">${esc(nw('task_yes'))}</button> <button class="btn small" data-nt="sent" data-task="0">${esc(nw('task_no'))}</button></div>`;
  const cands = !s.cands ? '' : s.cands.length ? `<div class="fbkinds" role="group" aria-label="${esc(nw('swap_pick'))}">${s.cands.map((x, i) => `<button class="chip" data-nt="pick" data-i="${i}">${esc(x.text)} · ${esc(nw(x.source === 'cv' ? 'label_cv' : 'label_you'))}</button>`).join('')}</div>` : `<p class="when">${esc(nw('swap_none'))}</p>`;
  return `<p class="when" id="nt-count" role="status" aria-live="polite" aria-label="${esc(nw('count_label'))}"><b>${esc(nw('count', {n}))}</b>${over ? ' · ' + esc(nw('too_long', {k: n - NT_MAX})) : ''}${s.cut ? ' · ' + esc(nw('cut')) : ''}</p>
    ${b.no_first_name ? `<p class="when">${esc(nw('greeting_plain_said'))}</p>` : ''}${b.none_fit ? `<p class="when">${esc(nw('none_fit'))}</p>` : ''}${b.no_advert ? `<p class="when">${esc(nw('no_advert'))}</p>` : ''}
    ${c ? `<ul class="fbq" aria-label="${esc(nw('sources'))}">${ntRowsHtml(c.rows)}</ul>` : ''}
    <div class="mbtns">${hasOwn ? `<button class="btn small" data-nt="swap">${esc(nw('swap'))}</button>` : ''}<button class="btn small ghost" data-nt="again">${esc(nw('again'))}</button></div>${cands}
    <div class="mbtns"><button class="btn small primary" data-nt="copy"${can ? '' : ` disabled title="${esc(why)}"`}>${esc(nw('copy'))}</button>
    <button class="btn small" data-nt="ask"${s.copied ? '' : ` disabled title="${esc(nw('copy_first'))}"`}>${esc(nw('sent'))}</button>${s.copied ? '' : `<span class="when why-off">${esc(nw('copy_first'))}</span>`}</div>
    ${!can && why ? `<p class="when" role="alert">${esc(why)}</p>` : ''}${task}${sent}<p class="when" id="nt-msg" role="status" aria-live="polite">${esc(s.msg)}</p>`;
}
function ntAiHtml() {                     // E10: only when an AI is set up; the AI on this PC needs no question, a cloud AI one question first
  const s = NT.s, a = s.ai || {};
  if (!a.local && !a.cloud) return '';
  if (s.aiBusy) return `<p class="when" role="status">${esc(nw('asking', {provider: a.local ? '' : a.provider}))}</p>`;
  if (s.aiAsk) return `<div class="fbform" role="group" aria-label="${esc(nw('ai_question', {provider: a.provider}))}"><span>${esc(nw('ai_question', {provider: a.provider}))}</span>
    <button class="btn small primary" data-nt="aiyes">${esc(nw('ai_yes'))}</button> <button class="btn small" data-nt="aino">${esc(nw('ai_no'))}</button></div>`;
  return `<button class="btn small" data-nt="ai">${esc(a.local ? nw('ai_local') : nw('ai_ask', {provider: a.provider}))}</button>${s.aiErr ? ` <span class="when" role="alert">${esc(s.aiErr)}</span>` : ''}`;
}
function ntPanelHtml(p) {
  if (!NT.words) return '';
  const s = NT.s;
  const job = s.links.length > 1 ? `<label>${esc(nw('job'))} <select data-nt="job">${s.links.map(k => `<option value="${esc(k)}"${k === s.key ? ' selected' : ''}>${esc(fbTitle(k))}</option>`).join('')}</select></label>` : `<p class="when">${esc(fbTitle(s.key))}</p>`;
  const back = `<a data-nt="close" tabindex="0" role="button">${esc(nw('back'))}</a>`;
  if (s.failed) return `<section class="fbpanel" role="region" aria-label="${esc(nw('title', {first: s.first}))}"><h3>${esc(nw('title', {first: s.first}))}</h3><p class="when" role="alert">${esc(nw('load_failed'))}</p><div class="mbtns">${back}</div></section>`;
  return `<section class="fbpanel ntpanel" role="region" aria-label="${esc(nw('title', {first: s.first}))}"><div class="shead"><h3>${esc(nw('title', {first: s.first}))}</h3><div class="mbtns">${back}</div></div>
    <p class="when">${esc(nw('nothing_sent'))}</p>${job}
    <label>${esc(nw('box_label'))}<textarea id="nt-box" rows="7" data-nt="box">${esc(s.text)}</textarea></label>
    <div id="nt-live">${ntLiveHtml()}</div>
    <details${s.details ? ' open' : ''} data-nt="details"><summary>${esc(nw('details'))}</summary><h4>${esc(nw('sources'))}</h4>
      <ul class="fbq">${s.chk ? s.chk.rows.map(r => `<li>${esc(r.text)} <span class="when">${esc(r.label)}</span></li>`).join('') : ''}</ul>${ntAiHtml()}</details></section>`;
}

function ntClose() { NT.s = null; render(); }
function ntSetText(text, save) {
  const s = NT.s; s.text = text; const box = document.getElementById('nt-box'); if (box && box.value !== text) box.value = text;
  s.chk = null; ntLive(); ntCheck(save);
}
function ntCopy() {
  const s = NT.s; if (!s || !s.chk || !s.chk.can_copy) return;
  ntPost('copy', Object.assign(ntJobBody(), {text: s.text, ai: s.aiTexts})).then(a => {
    if (!NT.s || NT.s !== s) return;
    if (!a || !a.ok) { s.msg = (a && a.message) || nw('load_failed'); return ntLive(); }
    const done = () => { s.copied = true; s.msg = a.message || nw('copied'); render(); };
    const box = document.getElementById('nt-box');
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(a.text).then(done, () => { if (box) { box.select(); document.execCommand('copy'); } done(); });
    else { if (box) { box.select(); document.execCommand('copy'); } done(); }
  });
}
function ntSent(withTask) {
  const s = NT.s; if (!s) return;
  ntPost('sent', Object.assign(ntJobBody(), {task: !!withTask, days: 7})).then(a => {
    if (!a || !a.ok) { s.ask = false; s.msg = (a && a.message) || nw('load_failed'); return render(); }
    s.ask = false; s.sentDay = ymd(new Date()); s.msg = nw('marked_sent'); render();
    toast(nw('marked_sent'), () => ntPost('sent_undo', {id: s.id, job_key: s.key, before: a.before, task_id: a.task ? a.task.id : undefined}).then(() => { s.sentDay = a.before || ''; if (NT.s === s) render(); fbReload(); }));
    if (withTask) fbReload();
  });
}
function ntSwap() {
  const s = NT.s; if (!s) return;
  if (s.cands) { s.cands = null; return ntLive(); }
  ntPost('swap', Object.assign(ntJobBody(), {current: s.own || undefined})).then(a => { if (!NT.s || NT.s !== s || !a || !a.ok) return; s.cands = a.candidates || []; ntLive(); });
}
function ntUseLine(i) {
  const s = NT.s, c = s && s.cands && s.cands[i]; if (!c) return;
  const before = s.text, was = s.chk;
  s.cands = null;
  ntBuild({chosen: c.text, fresh: true}).then(() => toast(nw('changed'), () => { if (NT.s === s) { s.text = before; s.chk = was; render(); ntCheck(true); } }));
}
function ntAgain() {
  const s = NT.s; if (!s) return;
  const before = s.text, was = s.chk;
  s.aiTexts = []; s.msg = nw('started_again');
  ntBuild({fresh: true}).then(() => { toast(nw('started_again'), () => { if (NT.s === s) { s.text = before; s.chk = was; render(); ntCheck(true); } }); });
}
function ntAiRun(mode, token) {
  const s = NT.s; if (!s) return;
  s.aiBusy = true; s.aiErr = ''; render();
  ntPost('ai', Object.assign(ntJobBody(), {mode, consent_token: token})).then(a => {
    s.aiBusy = false;
    if (!a || !a.ok) { s.aiErr = (a && a.message) || nw('ai_failed'); return render(); }
    s.aiTexts.push(a.text);
    const ask = nw('ask'), cur = s.text;
    const next = cur.includes(ask) ? cur.replace(ask, a.text + ' ' + ask) : cur + ' ' + a.text;
    const cut = ntChars(next).length > NT_MAX; s.cut = cut;
    s.text = ntChars(next).slice(0, NT_MAX).join(''); s.chk = null; s.details = true; render(); ntCheck(true);
  }).catch(e => { jfWarn(String(e && e.message), e); s.aiBusy = false; s.aiErr = nw('ai_failed'); render(); });
}

document.addEventListener('click', e => {
  if (e.target.closest('[data-fb=pick]') || e.target.closest('[data-tab]')) { if (NT.s) { NT.s = null; } return; }       // another person or page: the note panel closes, the draft stays
  const b = e.target.closest('[data-nt]'); if (!b || !NT.words) return;
  const act = b.dataset.nt, s = NT.s;
  if (act === 'open') { const p = FB.people.people.find(x => x.id === b.dataset.id); if (p && p.links.length) ntOpen(p); return; }
  if (!s) return;
  if (act === 'close') return ntClose();
  if (act === 'copy') return ntCopy();
  if (act === 'ask') { s.ask = true; return ntLive(); }
  if (act === 'sent') return ntSent(b.dataset.task === '1');
  if (act === 'swap') return ntSwap();
  if (act === 'pick') return ntUseLine(Number(b.dataset.i));
  if (act === 'again') return ntAgain();
  if (act === 'ai') { const a = s.ai || {}; if (a.local) return ntAiRun('local'); s.aiAsk = true; return render(); }
  if (act === 'aino') { s.aiAsk = false; return render(); }
  if (act === 'aiyes') { s.aiAsk = false; return ntPost('consent').then(a => { if (a && a.ok) ntAiRun('cloud', a.token); }); }
});
document.addEventListener('change', e => {
  const t = e.target.closest('[data-nt]'); if (!t || !NT.s) return;
  if (t.dataset.nt === 'job') { NT.s.key = t.value; NT.s.aiTexts = []; NT.s.msg = ''; NT.s.sentDay = ''; render(); ntBuild({}); }
  if (t.dataset.nt === 'details') NT.s.details = t.open;
});
document.addEventListener('input', e => {
  const t = e.target.closest('[data-nt=box]'); if (!t || !NT.s) return;
  let v = t.value; const chars = ntChars(v); NT.s.cut = false;
  if (chars.length > NT_MAX) { v = chars.slice(0, NT_MAX).join(''); t.value = v; NT.s.cut = true; }       // typing or pasting past 300 is cut, and the note says so
  NT.s.text = v; NT.s.copied = false; NT.s.chk = NT.s.chk && Object.assign({}, NT.s.chk, {can_copy: false}); ntLive();
  clearTimeout(ntTimer); ntTimer = setTimeout(() => ntCheck(true), 350);
});
document.addEventListener('keydown', e => {
  if (!NT.s || !NT.words) return;
  if (e.key === 'Escape' && e.target.closest && e.target.closest('.ntpanel')) { ntClose(); const b = document.querySelector('[data-nt=open]'); if (b) b.focus(); return; }
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && e.target.closest && e.target.closest('[data-nt=box]')) { e.preventDefault(); ntCopy(); }
});
