// P7.2 / WIRE.3: Settings > Your data: the 'earlier Job Finder' card (S67 E1, E2, E7) and Advanced > the delete-everything screen with its dialog (S66 E6, E10).
// Loaded before page.js, which draws yourDataHtml() inside the Your data tab. Every word comes from the catalogue (set.data.yd_*); this file holds none.
// Nothing here runs by itself: each change is one press, every call is to this PC, and the delete is sent only from the dialog's own button.
const yd = {sum: null, earlier: null, loading: false, open: false, confirm: false, prev: null, busy: false, msg: '', bmsg: '', done: null, undone: ''};
const ydPost = (route, body) => window.JF_CTL.post('/api/setup/data/' + route, body || {});
function ydLoad() {
  if (yd.loading) return; yd.loading = true;
  Promise.all([ydPost('summary'), ydPost('upgrade/earlier')])
    .then(([s, e]) => { yd.sum = s && s.ok ? s : {}; yd.earlier = e && e.ok ? e : {}; })
    .catch(err => { jfWarn('reading what Your data shows', err); yd.sum = {}; yd.earlier = {}; })
    .finally(() => { yd.loading = false; render(); });
}
const YD_KINDS = {applications: () => tr('set.data.yd_k_applications'), decisions: () => tr('set.data.yd_k_decisions'), entries: () => tr('set.data.yd_k_entries'), cvs: () => tr('set.data.yd_k_cvs'), letters: () => tr('set.data.yd_k_letters')};
const ydCounts = c => Object.keys(YD_KINDS).filter(k => c && +c[k] > 0).map(k => c[k] + ' ' + YD_KINDS[k]()).join(', ');
// R144-1: a refusal says why in the page's language: one catalogue row per route code (set.data.yd_upg_no_<code>); the server's English text is never shown
const YD_NO = {none_found: () => tr('set.data.yd_upg_no_none_found'), backup: () => tr('set.data.yd_upg_no_backup'), backup_folder: () => tr('set.data.yd_upg_no_backup_folder'), backup_differs: () => tr('set.data.yd_upg_no_backup_differs'), new_inside: () => tr('set.data.yd_upg_no_new_inside'), new_not_empty: () => tr('set.data.yd_upg_no_new_not_empty'), move: () => tr('set.data.yd_upg_no_move'), write: () => tr('set.data.yd_upg_no_write'), no_upgrade: () => tr('set.data.yd_upg_no_no_upgrade'), folder_gone: () => tr('set.data.yd_upg_no_folder_gone'), no_date: () => tr('set.data.yd_upg_no_no_date'), too_old: () => tr('set.data.yd_upg_no_too_old'), rename: () => tr('set.data.yd_upg_no_rename'), pointer: () => tr('set.data.yd_upg_no_pointer')};
function ydWhy(r, fallbackKey) { return r && r.code && YD_NO[r.code] ? YD_NO[r.code]() : tr(fallbackKey); }
function ydUpgradeHtml() {
  const e = yd.earlier || {}, u = (yd.sum || {}).upgrade || {};
  if (!e.found && !u.can_undo) return '';
  const found = e.found ? `<h3>${esc(tr('set.data.yd_upg_title'))}</h3>
    <p class="when">${esc(tr('set.data.yd_upg_found', {folder: e.old_folder}))}${ydCounts(e.counts) ? ' ' + esc(tr('set.data.yd_upg_counts', {counts: ydCounts(e.counts)})) : ''}</p>
    <h4>${esc(tr('set.data.yd_br_title'))}</h4><p class="when">${esc(tr('set.data.yd_br_why'))}</p>
    <p><button class="btn" data-ydbrowser="1"${yd.busy ? ' disabled' : ''}>${esc(tr('set.data.yd_br_save'))}</button></p>
    ${yd.bmsg ? `<p class="when" role="status">${esc(yd.bmsg)}</p>` : ''}
    <p class="when">${esc(tr('set.data.yd_upg_why'))}</p>
    <p><button class="btn primary" data-ydupgrade="1"${yd.busy ? ' disabled' : ''}>${esc(tr('set.data.yd_upg_btn'))}</button></p>` : '';
  const undo = u.can_undo ? `<p class="when">${esc(tr('set.data.yd_upg_done_line', {date: u.upgraded}))} ${esc(tr('set.data.yd_upg_days', {days: u.days_left}))}
    <button class="btn ghost" data-ydupundo="1"${yd.busy ? ' disabled' : ''}>${esc(tr('set.data.yd_upg_undo'))}</button></p>` : '';
  return `<section class="mpanel" id="yd-upgrade">${found}${undo}${yd.undone ? `<p class="when" role="status">${esc(yd.undone)}</p>` : ''}</section>`;
}
function ydDialogHtml() {
  const p = yd.prev || {};
  const disabled = yd.busy || !p.ok || p.search_running ? ' disabled' : '';
  const lines = [esc(tr('set.data.yd_dlg_body', {counts: tr('set.data.yd_dlg_counts', {files: p.files || 0}), folder: p.destination || ''}) + ' ' + tr('set.data.yd_dlg_cannot')),
    esc((p.keys_stored || []).length ? tr('set.data.yd_dlg_keys', {n: p.keys_stored.length}) : ''),   // R61-30: the keys really stored, not the names that could be
    esc(p.backups_move ? tr('set.data.yd_dlg_backups_move') : tr('set.data.yd_dlg_backups_stay', {backup_folder: p.backup_folder || ''}))].filter(Boolean);
  const elsewhere = (p.elsewhere || []).length ? `<p class="when">${esc(tr('set.data.yd_dlg_elsewhere'))}</p><ul>${p.elsewhere.map(i => `<li>${esc(i.what)}: ${esc(i.where)}</li>`).join('')}</ul>` : '';
  return `<div class="ydmask">
   <div class="mpanel yddlg" role="dialog" aria-modal="true" aria-labelledby="yd-dt">
    <h3 id="yd-dt">${esc(tr('set.data.yd_dlg_title'))}</h3>
    ${p.ok ? `${lines.map(l => `<p>${l}</p>`).join('')}<p>${esc(tr('set.data.yd_dlg_permanent_why'))}</p>${elsewhere}` : ''}
    ${p.search_running ? `<p class="when">${esc(tr('set.data.yd_dlg_running'))}</p>` : ''}
    ${yd.msg ? `<p class="problem" role="alert">${esc(yd.msg)}</p>` : ''}
    <p><button class="btn primary" data-ydkeep="1" autofocus${yd.busy ? ' disabled' : ''}>${esc(tr('set.data.yd_dlg_keep'))}</button>
     <button class="btn ghost danger" data-ydgo="1"${disabled}>${esc(tr('set.data.yd_dlg_go'))}</button>
     <button class="btn ghost danger" data-ydgo="permanent"${disabled}>${esc(tr('set.data.yd_dlg_permanent'))}</button></p>
    ${yd.busy ? `<p role="status">${esc(tr('set.data.yd_dlg_busy'))}</p>` : ''}</div></div>`;
}
function ydDeleteHtml() {
  const d = yd.done;
  const after = d && d.permanent ? `<p class="when" role="status">${esc(tr('set.data.yd_dlg_unverified', {n: (d.unverified_recovery || []).length}))}
    <button class="btn primary" data-ydfresh="1">${esc(tr('set.data.yd_done_fresh'))}</button></p>
    ${(d.unverified_recovery || []).length ? `<ul>${d.unverified_recovery.map(name => `<li>${esc(name)}</li>`).join('')}</ul>` : ''}
    ${Object.keys(d.legacy_copies || {}).length ? `<ul>${Object.keys(d.legacy_copies).map(name => `<li>${esc(name)}
      <button class="btn ghost danger" data-ydlegacy="${esc(name)}"${yd.busy ? ' disabled' : ''}>${esc(tr('set.data.yd_legacy_btn'))}</button></li>`).join('')}</ul>` : ''}
    ${yd.msg ? `<p class="problem" role="alert">${esc(yd.msg)}</p>` : ''}`
    : d ? `<p class="when" role="status">${esc(tr('set.data.yd_done', {folder: d.folder}))}
    <button class="btn primary" data-ydfresh="1">${esc(tr('set.data.yd_done_fresh'))}</button>
    <button class="btn ghost" data-ydputback="${esc(d.folder)}"${yd.busy ? ' disabled' : ''}>${esc(tr('set.data.yd_done_undo'))}</button></p>` : '';
  return `<section class="mpanel" id="yd-advanced"><details data-ydadv="1"${yd.open ? ' open' : ''}><summary><b>${esc(tr('set.data.yd_adv'))}</b> <small class="when">${esc(tr('set.data.yd_adv_use'))}</small></summary>
   ${yd.open || d ? `<p><button class="btn ghost danger" data-yddelete="1"${yd.busy ? ' disabled' : ''}>${esc(tr('set.data.yd_delete_btn'))}</button> <span class="when">${esc(tr('set.data.yd_delete_use'))}</span></p>${after}` : ''}</details>${yd.confirm ? ydDialogHtml() : ''}</section>`;
}
function yourDataHtml() {
  if (!window.JF_CTL) return '';
  if (yd.sum === null) { ydLoad(); return `<section class="mpanel" id="yd-load"><p class="when">${esc(tr('set.data.loading'))}</p></section>`; }
  return ctCardHtml() + lgCardHtml() + ctRunAgainHtml() + ydUpgradeHtml() + ydDeleteHtml();
}
// ONBOARD3: Settings > Connections: Job Finder's own paid search. The SAME routes and words as the wizard's card (jf/paid_service.py); one free check, the choice saves as it is made,
// a run is never started here. Hidden when the service is not offered at all.
const sv = {r: null, loading: false, busy: false, msg: '', revision: 0};
const svPost = (route, body) => window.JF_CTL.post('/api/setup/paid_service/' + route, body || {});
function svcAfterApifySave() { sv.revision++; sv.r = null; sv.msg = ''; }
document.addEventListener('jf-language', svcAfterApifySave);
function svLoad() {
  if (sv.loading) return; sv.loading = true;
  const revision = sv.revision;
  svPost('get').then(r => { if (revision === sv.revision) sv.r = r && r.ok ? r : {failed: true}; })
    .catch(err => { jfWarn('reading the paid search card', err); if (revision === sv.revision) sv.r = {failed: true}; })
    .finally(() => { sv.loading = false; render(); });
}
function svcCardHtml() {
  if (!window.JF_CTL) return '';
  if (sv.r === null) { svLoad(); return ''; }
  if (sv.r.failed || (!sv.r.available && !(sv.r.alternatives || []).length)) return '';
  const r = sv.r, w = r.words, s = r.settings || {}, ready = r.state === 'ready', active = r.use === 'service';
  const alt = (r.alternatives || []).map(a => `<li><button class="btn small${a.id === r.active_alternate ? ' sel' : ''}" data-svactor="${esc(a.id)}" aria-pressed="${a.id === r.active_alternate}"${sv.busy ? ' disabled' : ''}>${esc(s.use.replace('{actor}', a.label))}</button></li>`).join('');
  const chosen = (r.alternatives || []).find(a => a.id === r.active_alternate);
  const otherOpen = typeof profOpen !== 'undefined' && profOpen.has('__sv_tools');
  const preferred = r.available ? `<h3>${esc(s.name || w.title)}</h3><p class="when">${esc(s.preferred || w.text)}</p>
   ${s.store_url ? `<p><a href="${esc(s.store_url)}" target="_blank" rel="noopener noreferrer">${esc(w.store_link)}</a></p>` : ''}
   <p class="when" id="svc-state">${esc(sv.busy ? w.checking : r.state_text)}</p>
   <p><button class="btn${ready ? '' : ' primary'}" data-svcheck="1"${sv.busy ? ' disabled' : ''}>${esc(w.check)}</button> <span class="when">${esc(w.free_note)}</span></p>
   <p><button class="btn primary${active ? ' sel' : ''}" data-svuse="service" aria-pressed="${active}"${ready && !sv.busy ? '' : ' disabled'}>${esc(w.use_service)}</button></p>
   ${ready ? '' : `<p class="when" id="svc-unlock">${esc(w.unlock)}</p>`}` : '';
  const alternates = alt ? `<ul>${alt}</ul>` : `<p><button class="btn" data-svuse="tools" aria-pressed="${r.use === 'tools'}">${esc(w.use_tools)}</button></p>`;
  return `<section class="mpanel" id="svc-card">${preferred}
   <details data-plist="__sv_tools"${otherOpen ? ' open' : ''}><summary>${esc(s.alternates || w.use_tools)}</summary>${alternates}</details>
   ${active || chosen ? `<p class="when" role="status" id="svc-chosen">${esc(active ? w.chosen_service : s.alternative_chosen.replace('{actor}', chosen.label))}</p>` : ''}
   ${sv.msg ? `<p class="when" role="status">${esc(sv.msg)}</p>` : ''}<p class="when">${esc(w.free_only)}</p></section>`;
}
document.addEventListener('click', e => {
  if (!window.JF_CTL || !e.target.closest) return;
  const check = e.target.closest('[data-svcheck]'), use = e.target.closest('[data-svuse]'), alt = e.target.closest('[data-svactor]');
  if (sv.busy || !(check || use || alt)) return;
  const revision = sv.revision;
  sv.busy = true; sv.msg = ''; render();
  const reply = alt ? window.JF_CTL.post('/api/setup/paid_actors/choose', {board: 'linkedin', id: alt.dataset.svactor}).then(r => r?.ok ? svPost('get') : r)
    : check ? svPost('check') : svPost('choose', {use: use.dataset.svuse});
  reply.then(r => {
    if (r?.ok && typeof cov !== 'undefined') cov.r = null;
    if (revision !== sv.revision) return;
    if (r?.ok) sv.r = r; else sv.msg = r?.message || '';
  }).catch(err => jfWarn('updating the paid search choice', err))
    .finally(() => { sv.busy = false; render(); });
});
// ONBOARD3: Settings > Your data: the languages you speak (config 'languages' = {code: level 1-5 | null}). The SAME routes and words as the wizard step (jf/languages_wizard.py);
// the list starts from what is saved, else from what the CV says; Save confirms it for the matcher. Nothing is typed in this file.
const lg = {r: null, loading: false, edit: null, msg: ''};
const lgPost = (route, body) => window.JF_CTL.post('/api/setup/languages/' + route, body || {});
function lgLoad() {
  if (lg.loading) return; lg.loading = true;
  lgPost('get').then(r => { lg.r = r && r.ok ? r : {failed: true}; if (lg.r.ok) lg.edit = Object.assign({}, Object.keys(lg.r.saved).length ? lg.r.saved : lg.r.found); })
    .catch(err => { jfWarn('reading the languages card', err); lg.r = {failed: true}; })
    .finally(() => { lg.loading = false; render(); });
}
function lgCardHtml() {
  if (!window.JF_CTL) return '';
  if (lg.r === null) { lgLoad(); return ''; }
  if (lg.r.failed) return '';
  const w = lg.r.words, names = {}; lg.r.known.forEach(k => { names[k.code] = k.name; });
  const rows = Object.keys(lg.edit).map(c => `<p><b>${esc(names[c] || c)}</b> <select data-lglevel="${esc(c)}" aria-label="${esc(names[c] || c)}">${w.levels.map(l => `<option value="${l.id === null ? '' : l.id}"${(lg.edit[c] === null ? null : lg.edit[c]) === l.id ? ' selected' : ''}>${esc(l.label)}</option>`).join('')}</select>
    <button class="btn small" data-lgremove="${esc(c)}">${esc(w.remove)}</button></p>`).join('');
  return `<section class="mpanel" id="lg-card"><h3>${esc(w.title)}</h3><p class="when">${esc(w.explain)} ${esc(w.privacy)}</p>
   ${rows || `<p class="when">${esc(w.none_found)}</p>`}
   <p><select data-lgadd="1" aria-label="${esc(w.add)}"><option value="">${esc(w.add)}</option>${lg.r.known.filter(k => !(k.code in lg.edit)).map(k => `<option value="${esc(k.code)}">${esc(k.name)}</option>`).join('')}</select>
    <button class="btn small primary" data-lgsave="1">${esc(w.button)}</button></p>
   ${lg.msg ? `<p class="when" role="status" id="lg-msg">${esc(lg.msg)}</p>` : ''}</section>`;
}
document.addEventListener('change', e => {
  const t = e.target; if (!t || !t.dataset || !lg.edit) return;
  if (t.dataset.lglevel) lg.edit[t.dataset.lglevel] = t.value === '' ? null : Number(t.value);
  if (t.dataset.lgadd && t.value) { lg.edit[t.value] = null; render(); }
});
document.addEventListener('click', e => {
  if (!window.JF_CTL || !e.target.closest || !lg.edit) return;
  const rm = e.target.closest('[data-lgremove]'), sv2 = e.target.closest('[data-lgsave]');
  if (rm) { delete lg.edit[rm.dataset.lgremove]; render(); }
  if (sv2) lgPost('save', {languages: lg.edit}).then(r => { lg.msg = r && r.ok ? lg.r.words.saved : ((r && r.message) || ''); if (r && r.ok) lg.r.saved = r.languages; }).catch(err => jfWarn('saving the languages', err)).finally(() => render());
});
// ONBOARD (owner, 30 Nov 2026): the LinkedIn contacts card and 'Run setup again'. The words are the wizard step's own (jf/contacts_wizard.py contacts/card), so the wizard and
// Settings say the same thing; this file holds none. Add or replace a file, remove it with Undo; replacing keeps follow-ups and recruiter choices (it writes only the contacts file).
const ct = {r: null, loading: false, msg: '', pick: ''};
const ctPost = (route, body) => window.JF_CTL.post('/api/setup/contacts/' + route, body || {});
const ctFill = (s, o) => String(s).replace(/\{(\w+)\}/g, (m, k) => (o && k in o ? o[k] : m));
function ctLoad() {
  if (ct.loading) return; ct.loading = true;
  ctPost('card').then(r => { ct.r = r && r.ok ? r : {failed: true}; })
    .catch(err => { jfWarn('reading the LinkedIn contacts card', err); ct.r = {failed: true}; })
    .finally(() => { ct.loading = false; render(); });
}
function ctCardHtml() {
  if (ct.r === null) { ctLoad(); return `<section class="mpanel" id="ct-load"><p class="when">${esc(tr('set.data.loading'))}</p></section>`; }
  if (ct.r.failed) return '';
  const r = ct.r, w = r.words;
  const state = r.count ? ctFill(w.state_added, {count: r.count, recruiters: r.recruiters, date: r.date || '-'}) : (r.skipped ? w.state_skipped : w.state_none);
  return `<section class="mpanel" id="ct-card"><h3>${esc(w.title)}</h3>
   <p class="when" id="ct-state">${esc(state)}</p>${r.outside ? `<p class="when">${esc(w.outside)}</p>` : ''}
   <p class="when">${esc(w.explain)} ${esc(w.privacy)}</p>
   <input type="file" accept=".zip,.csv" class="sr" id="ct-file" data-ctfile="1" aria-label="${esc(w.button)}">
   <p><button class="btn${r.count ? '' : ' primary'}" data-ctchoose="1">${esc(r.count ? w.replace : w.button)}</button>
    ${r.count && !r.outside ? `<button class="btn" data-ctremove="1">${esc(w.remove)}</button>` : ''}
    ${r.can_undo ? `<button class="btn ghost" data-ctundo="1">${esc(w.undo)}</button>` : ''}</p>
   <p class="when" role="status" id="ct-msg">${esc(ct.msg)}</p></section>`;
}
function ctRunAgainHtml() {
  if (!ct.r || ct.r.failed || !ct.r.steps) return '';
  const w = ct.r.run_again, pick = ct.pick || ct.r.steps[0].id;
  return `<section class="mpanel" id="ct-again"><h3>${esc(w.title)}</h3><p class="when">${esc(w.explain)}</p>
   <p><label for="ct-step">${esc(w.pick_label)}</label> <select id="ct-step" data-ctstep="1">${ct.r.steps.map(s => `<option value="${esc(s.id)}"${s.id === pick ? ' selected' : ''}>${esc(s.title)}</option>`).join('')}</select>
   <button class="btn" data-ctrun="1">${esc(w.button)}</button></p></section>`;
}
async function ctUpload(f) {
  const data = await new Promise((res, rej) => { const x = new FileReader(); x.onload = () => res(String(x.result).split(',')[1] || ''); x.onerror = rej; x.readAsDataURL(f); }).catch(e => { jfWarn('reading the LinkedIn file', e); return ''; });
  const had = ct.r && ct.r.count, w = ct.r.words;
  const r = await ctPost('import', {name: f.name, data});
  ct.msg = r && r.ok ? ctFill(had ? ct.r.words.replaced : ct.r.words.state_added, {count: r.count, recruiters: r.recruiters, date: localDay(new Date())}) : (r && r.message) || w.failures.unreadable.message;
  ct.r = null; render();
}
document.addEventListener('change', e => {
  if (e.target && e.target.dataset && e.target.dataset.ctstep) { ct.pick = e.target.value; return; }
  if (e.target && e.target.dataset && e.target.dataset.ctfile && e.target.files[0]) ctUpload(e.target.files[0]);
});
document.addEventListener('click', e => {
  if (!window.JF_CTL || !e.target.closest) return;
  const t = s => e.target.closest(s);
  if (t('[data-ctchoose]')) { const f = document.getElementById('ct-file'); if (f) f.click(); return; }
  if (t('[data-ctremove]')) { ctPost('remove').then(r => { ct.msg = r && r.ok ? ct.r.words.removed : ((r && r.message) || ''); ct.r = null; render(); }); return; }
  if (t('[data-ctundo]')) { ctPost('undo').then(r => { ct.msg = r && r.ok ? ct.r.words.undone : ((r && r.message) || ct.r.words.nothing_to_undo); ct.r = null; render(); }); return; }
  if (t('[data-ctrun]')) { const s = document.getElementById('ct-step'); location.href = '/setup?at=' + encodeURIComponent(s ? s.value : 'cv'); }
});
// D10-03: the browser's own copy of the decisions, drafts and hidden employers goes with the data (the next person's page must not show or send them)
function ydForgetBrowser() {
  try { Object.keys(localStorage).filter(k => /^(jobfinder-|jf-)/.test(k)).forEach(k => localStorage.removeItem(k)); } catch (e) { jfWarn('clearing the browser store after the data was removed', e); }
  try { marks = {}; hiddenEmps = []; drafts.clear(); } catch (e) { jfWarn('clearing the page copy after the data was removed', e); }
}
const ydClose = () => { yd.confirm = false; yd.msg = ''; render(); };
document.addEventListener('toggle', e => { const d = e.target; if (d && d.dataset && d.dataset.ydadv && yd.open !== !!d.open) { yd.open = !!d.open; render(); } }, true);
document.addEventListener('keydown', e => { if (e.key === 'Escape' && yd.confirm && !yd.busy) { e.preventDefault(); ydClose(); } });
document.addEventListener('click', e => {
  if (!window.JF_CTL || !e.target.closest) return;
  const t = s => e.target.closest(s);
  if (t('[data-yddelete]')) {
    yd.msg = ''; yd.prev = null;
    ydPost('delete/preview').then(r => { yd.prev = r && r.ok ? r : null; yd.confirm = true; if (!yd.prev) yd.msg = tr('set.data.yd_dlg_err'); })
      .catch(err => { jfWarn('asking what the delete would do', err); yd.prev = {}; yd.confirm = true; yd.msg = tr('set.data.yd_dlg_err'); })
      .finally(() => { render(); setTimeout(() => { const k = document.querySelector('[data-ydkeep]'); if (k) k.focus(); }, 0); });
    return;
  }
  if (t('[data-ydkeep]') && !yd.busy) { ydClose(); return; }
  const remove = t('[data-ydgo]');
  if (remove && !yd.busy && yd.prev && yd.prev.ok && !yd.prev.search_running) {
    const request = {confirmed: true};
    if (remove.dataset.ydgo === 'permanent') request.permanent = true;
    yd.busy = true; yd.msg = ''; render();
    ydPost('delete/run', request).then(r => {
      if (r && r.ok) { yd.done = r; yd.confirm = false; ydForgetBrowser(); if (!(r.unverified_recovery || []).length) location.assign('/setup'); }
      else if (r && r.code === 'partial') yd.msg = tr('set.data.yd_dlg_partial');
      else yd.msg = (r && r.message) || tr('set.data.yd_dlg_err');
    })
      .catch(err => { jfWarn('deleting all the data', err); yd.msg = tr('set.data.yd_dlg_err'); }).finally(() => { yd.busy = false; render(); });
    return;
  }
  const legacy = t('[data-ydlegacy]');
  if (legacy && !yd.busy && yd.done && yd.done.permanent) {
    const name = legacy.dataset.ydlegacy;
    const receipt = yd.done.legacy_copies[name];
    if (!receipt || !confirm(tr('set.data.yd_legacy_confirm', {name}))) return;
    yd.busy = true; yd.msg = ''; render();
    ydPost('delete/legacy', {name, receipt, confirmed: true}).then(r => {
      if (r && r.ok) { yd.done.unverified_recovery = r.unverified_recovery; yd.done.legacy_copies = r.legacy_copies; }
      else yd.msg = (r && r.message) || tr('set.data.yd_legacy_err');
    }).catch(err => { jfWarn('deleting a confirmed recovery copy', err); yd.msg = tr('set.data.yd_legacy_err'); })
      .finally(() => { yd.busy = false; render(); });
    return;
  }
  if (t('[data-ydfresh]')) { if (yd.done && yd.done.permanent) location.assign('/setup'); else location.reload(); return; }
  if (t('[data-ydputback]') && !yd.busy) {          // D10-03: the way back from a screen (the engine keeps the moved folder 30 days)
    yd.busy = true; yd.msg = '';
    ydPost('delete/undo', {folder: t('[data-ydputback]').dataset.ydputback}).then(r => { if (r && r.ok) location.reload(); else yd.msg = (r && r.message) || tr('set.data.yd_dlg_err'); })
      .catch(err => { jfWarn('putting the deleted data back', err); yd.msg = tr('set.data.yd_dlg_err'); }).finally(() => { yd.busy = false; render(); });
    return;
  }
  if (t('[data-ydbrowser]') && !yd.busy) {          // S67 E2: the page's own browser-only data, written to a new file; counts come back
    yd.busy = true; yd.bmsg = '';
    ydPost('browser/save', {hidden_employers: hiddenEmps, drafts: [...drafts].filter(p => p[1] && !p[1].busy), marks: marks}).then(r => {
      yd.bmsg = r && r.ok ? tr('set.data.yd_br_done', {employers: r.hidden_employers, drafts: r.drafts, marks: r.marks}) : ((r && r.message) || tr('set.data.yd_br_err')); })
      .catch(err => { jfWarn('saving what only the browser knows', err); yd.bmsg = tr('set.data.yd_br_err'); }).finally(() => { yd.busy = false; render(); });
    return;
  }
  if (t('[data-ydupgrade]') && !yd.busy) {          // S67 E4: one press, confirmed true; the engine backs up first and never writes to the old folder
    yd.busy = true; yd.undone = ''; render();
    ydPost('upgrade/run', {confirmed: true}).then(r => { yd.undone = r && r.ok ? tr('set.data.yd_upg_ok') : ydWhy(r, 'set.data.yd_upg_err'); if (r && r.ok) { yd.sum = null; yd.earlier = null; } })
      .catch(err => { jfWarn('upgrading from the earlier version', err); yd.undone = tr('set.data.yd_upg_err'); }).finally(() => { yd.busy = false; render(); });
    return;
  }
  if (t('[data-ydupundo]') && !yd.busy && confirm(tr('set.data.yd_upg_confirm'))) {
    yd.busy = true;
    ydPost('upgrade/undo').then(r => { if (r && r.ok) { yd.undone = tr('set.data.yd_upg_undone'); yd.sum = null; yd.earlier = null; } else yd.undone = ydWhy(r, 'set.data.yd_dlg_err'); })
      .catch(err => { jfWarn('undoing the upgrade', err); yd.undone = tr('set.data.yd_dlg_err'); }).finally(() => { yd.busy = false; render(); });
  }
});
