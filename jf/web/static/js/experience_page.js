// S17 / S73 'Your experience': the page #/experience and its two steps, #/experience?import=linkedin (choose the file, see what is in it, tick lines to add) and
// #/experience?review=linkedin (check the drafts one by one). Every word comes from packs/experience_copy.json, which the list route returns; this file holds none of its own.
// Nothing is sent anywhere: a file the person chooses is read by this PC's own server (D-01); every change is saved by the route as it is made, with an Undo.
const XS = {data: null, view: 'home', prev: null, path: '', token: '', name: '', ticked: new Set(), filter: 'waiting', msg: '', undo: null, pick: {}, last: '', editing: '', busy: false, loading: false, failed: false, folded: {}, more: {}};
const xc = (k, o) => {       // R61-14: a count of one uses the word's _one form when the deck has it ('1 line', not '1 lines')
  const c = (XS.data || {}).copy || {}, key = o && o.n === 1 && c[k + '_one'] != null ? k + '_one' : k;
  return String(c[key] == null ? '' : c[key]).replace(/\{(\w+)\}/g, (_, n) => (o && o[n] != null ? o[n] : ''));
};
const xPost = (action, body) => window.JF_CTL.post('/api/experience/' + action, body || {});
const xStrength = {did: 'strength_did', led: 'strength_led', part: 'strength_part', similar: 'strength_similar'};
const XS_ROWS = 12;                 // rows shown in a group before "+N more" (S73 section 7)
const XS_OPEN = 3;                  // groups open at first
const xWaiting = () => (XS.data ? XS.data.waiting : 0);

function xParse() {                 // the address -> the view
  const h = location.hash || '';
  XS.view = h.indexOf('review=linkedin') > 0 ? 'review' : h.indexOf('import=linkedin') > 0 ? 'import' : 'home';
}
function xHash() { return XS.view === 'review' ? '#/experience?review=linkedin' : XS.view === 'import' ? '#/experience?import=linkedin' : '#/experience'; }
function xGo(view) { XS.view = view; XS.msg = ''; XS.undo = null; history.pushState(history.state, '', xHash()); render(); window.scrollTo(0, 0); }

function xLoad(then) {
  if (XS.loading) return;
  if (!window.JF_CTL) { setTimeout(() => xLoad(then), 150); return; }      // the page's own sender is not there yet
  XS.loading = true; XS.failed = false;
  xPost('list').then(r => { if (!r || r.ok === false) throw new Error(String(r && r.message)); XS.data = Object.assign({}, XS.data || {}, r); })
    .catch(e => { jfWarn(String(e && e.message), e); XS.failed = true; })
    .finally(() => { XS.loading = false; if (then) then(); else render(); });
}
const xTake = r => { if (r && r.ok !== false && r.groups) { XS.data = Object.assign({}, XS.data, r, {copy: XS.data.copy}); return true; } return false; };
const xSay = (r, k) => { XS.msg = (r && r.message) || xc(k); };

function xBack(to) { return `<p class="xback"><a data-xgo="${to}">${esc(xc('back_home'))}</a></p>`; }
function xMsg() {
  const u = XS.undo ? ` <button class="btn small" data-xa="undo">${esc(xc('undo'))}</button>` : '';
  return `<p class="when" id="x-msg" role="status" aria-live="polite">${esc(XS.msg)}${u}</p>`;
}

// ---- Everything I've done (the tab itself): the checked lines, the band for the drafts that wait, the doors to the import
function xHomeHtml() {
  const d = XS.data, w = d.waiting;
  const own = (d.own || []).length ? `<section class="xgroup" data-xown="1"><h3>${esc(xc('own_title'))}</h3><ul>${d.own.map(line => `<li>${esc(line.text)}</li>`).join('')}</ul></section>` : '';
  const checked = d.groups.filter(g => g.checked).map(g => `<section class="xgroup"><h3>${esc(g.title)}${g.position ? ' · ' + esc(g.position) : ''}</h3>${g.dates ? `<p class="when">${esc(g.dates)}</p>` : ''}`
    + `<ul>${g.lines.filter(l => l.confirmed).map(l => `<li>${esc(l.text)}</li>`).join('')}${g.role_only && g.confirmed ? `<li>${esc(xc('role_held'))}</li>` : ''}</ul></section>`).join('');
  const band = w ? `<p class="xband">${esc(xc('band', {n: w}))} <a data-xgo="review" class="btn small">${esc(xc('review_them'))}</a></p>` : '';
  const shortOk = d.short.filter(s => s.confirmed);
  return `<h2>${esc(xc('tab_title'))}</h2><p class="when">${esc(xc('tab_help'))}</p>${band}`
    + (own || checked || shortOk.length ? own + checked + (shortOk.length ? `<section class="xgroup"><h3>${esc(xc('short_title'))}</h3><p>${shortOk.map(s => `<span class="xchip">${esc(s.text)}</span>`).join(' ')}</p></section>` : '')
      : `<p class="when">${esc(xc('empty'))}</p>`)
    + `<p><button class="btn xmain" data-xgo="import">${esc(xc('import_go'))}</button></p>`;
}

// ---- Step A: choose the file, see what is in it, tick the lines to add
function xStepsBody() {            // the five steps to get the file; drawn only inside the info panel
  return `<ol class="xsteps">${[1, 2, 3, 4, 5].map(n => `<li><span class="xno">${n}</span> ${esc(xc('step' + n))}</li>`).join('')}</ol><p class="when">${esc(xc('steps_note'))}</p>`;
}
function xInfo() {                 // the same small button on the import page, the Recruiters card and the Make it better row; the steps are not on the page until it is pressed
  if (!XS.data) return '';
  const k = 'linkedin-steps';
  return infoBtn(k, xc('info_label')) + (infoOpen(k) ? infoPanel(k, xc('step_title'), xStepsBody(), xc('info_close')) : '');
}
function xGroupsOf(entries) {          // entries of the preview, by job (title + position), the short ones by kind
  const m = new Map();
  for (const e of entries) { const k = e.section === 'skills' || e.section === 'certificates' || e.section === 'languages' ? e.section : e.section + '|' + e.title + '|' + e.position + '|' + e.dates; if (!m.has(k)) m.set(k, []); m.get(k).push(e); }
  return [...m.entries()];
}
function xPreviewHtml() {
  const p = XS.prev; if (!p) return '';
  if (p.nothing_new) return `<p class="when" role="status">${esc(xc('nothing_new', {k: p.already}))}</p><p><button class="btn" data-xa="again">${esc(xc('choose_another'))}</button></p>`;
  const c = p.counts, n = XS.ticked.size;
  const found = xc('found', {jobs: c.jobs, studies: c.studies, projects: c.projects, volunteering: c.volunteering, skills: c.skills + c.certificates + c.languages, lines: c.lines + c.roles, already: p.already});
  const det = `<details class="xdet"><summary>${esc(xc('show_details'))}</summary><p class="when">${esc(xc('detail_files', {files: p.files.join(', ')}))}`
    + `${c.dates_blank ? ' ' + esc(xc('dates_blank', {n: c.dates_blank})) : ''}${p.skipped ? ' ' + esc(xc('rows_skipped', {n: p.skipped})) : ''}</p></details>`;
  const rows = xGroupsOf(p.entries).map(([k, es]) => {
    const head = es[0].section === 'skills' || es[0].section === 'certificates' || es[0].section === 'languages' ? xc('short_' + es[0].section) : [es[0].title, es[0].position, es[0].dates].filter(Boolean).join(' · ');
    const all = es.every(e => XS.ticked.has(e.key));
    return `<section class="xgroup"><h3><label><input type="checkbox" data-xtickgroup="${esc(k)}"${all ? ' checked' : ''}> ${esc(head)}</label></h3><ul class="xlist">`
      + es.map(e => `<li><label><input type="checkbox" data-xtick="${esc(e.key)}"${XS.ticked.has(e.key) ? ' checked' : ''}> ${e.kind === 'role' ? `<i>${esc(xc('role_line'))}</i>` : esc(e.text)}</label></li>`).join('') + '</ul></section>';
  }).join('');
  return `<p class="xfound" role="status">${esc(found)}</p>${det}${rows}`
    + `<p><button class="btn xmain" data-xa="add"${n && !p.read_only ? '' : ' disabled'}>${esc(xc('add', {n}))}</button> <span class="when">${esc(p.read_only ? xc('err_read_only') : xc('add_help'))}</span></p>`;
}
function xImportHtml() {
  return xBack('home') + `<h2>${esc(xc('title'))}</h2>${xMsg()}<p>${esc(xc('how'))}</p><div>${xInfo()}</div><p class="when">${esc(xc('privacy'))}</p>`
    + `<p><label class="btn xmain" for="x-file">${esc(xc('choose'))}</label><input type="file" id="x-file" accept=".zip,.csv" hidden> <span class="when">${esc(xc('or_type'))}</span> `
    + `<input type="text" id="x-path" data-xf="path" value="${esc(XS.path)}" aria-label="${esc(xc('path_label'))}" placeholder="${esc(xc('path_label'))}"> <button class="btn small" data-xa="read">${esc(xc('read_it'))}</button></p>`
    + `<div id="x-prev">${xPreviewHtml()}</div>`;
}

// ---- Step B: check the drafts one by one
function xChips(l) {
  const cur = XS.pick[l.id] || l.strength || '';       // R61-15: a line nobody answered has no strength, so no chip is on and Tick waits (the last pick is not carried over)
  return `<span class="xchips" role="radiogroup" aria-label="${esc(xc('strength_label'))}">${['did', 'led', 'part', 'similar'].map(s => `<button class="xchip${cur === s ? ' on' : ''}" role="radio" aria-checked="${cur === s}" data-xa="pick" data-id="${l.id}" data-s="${s}">${esc(xc(xStrength[s]))}</button>`).join('')}</span>`;
}
function xLineHtml(l) {
  if (XS.editing === l.id) return `<li class="xrow"><textarea data-xf="edit" data-id="${l.id}" rows="2" maxlength="600">${esc(l.text)}</textarea> <button class="btn small" data-xa="editsave" data-id="${l.id}">${esc(xc('edit_done'))}</button> <button class="btn small" data-xa="editcancel">${esc(xc('cancel'))}</button></li>`;
  const cur = XS.pick[l.id] || l.strength || '';       // R61-15: a line nobody answered has no strength, so no chip is on and Tick waits (the last pick is not carried over)
  const tick = l.confirmed ? `<button class="btn small on" data-xa="untick" data-id="${l.id}">${esc(xc('ticked'))}</button>`
    : `<button class="btn small" data-xa="tick" data-id="${l.id}"${cur ? '' : ' disabled'} title="${esc(cur ? '' : xc('tick_need'))}">${esc(xc('tick'))}</button>${cur ? '' : `<span class="when"> ${esc(xc('tick_need'))}</span>`}`;
  return `<li class="xrow"><p>${esc(l.text)}</p>${xChips(l)}<span class="xacts">${tick} <button class="btn small" data-xa="edit" data-id="${l.id}">${esc(xc('edit'))}</button> <button class="btn small" data-xa="remove" data-id="${l.id}">${esc(xc('remove'))}</button></span></li>`;
}
function xGroupHtml(g, i) {
  const show = XS.filter === 'all' || (XS.filter === 'waiting' ? g.waiting > 0 : g.checked > 0);
  if (!show) return '';
  const lines = g.lines.filter(l => XS.filter === 'all' || (XS.filter === 'waiting') === !l.confirmed);
  const open = XS.folded[g.id] == null ? i < XS_OPEN : !XS.folded[g.id];
  const cap = XS.more[g.id] ? lines.length : XS_ROWS;
  const role = g.role_only ? `<li class="xrow"><i>${esc(xc('role_line'))}</i> ${g.confirmed ? `<button class="btn small on" data-xa="untick_item" data-id="${g.id}">${esc(xc('ticked'))}</button>` : `<button class="btn small" data-xa="tick_item" data-id="${g.id}">${esc(xc('role_tick'))}</button>`}</li>` : '';
  return `<details class="xgroup" data-xfold="${g.id}"${open ? ' open' : ''}><summary><b>${esc(g.title)}</b>${g.position ? ' · ' + esc(g.position) : ''} <span class="when">${esc(g.dates)}</span> `
    + `<span class="xbadge${g.on_cv ? ' on' : ''}">${esc(xc(g.on_cv ? 'on_cv' : 'not_on_cv'))}</span></summary><ul class="xlist">${(XS.filter !== 'checked' ? role : '')}${lines.slice(0, cap).map(xLineHtml).join('')}`
    + `${lines.length > cap ? `<li><button class="btn small" data-xa="more" data-id="${g.id}">${esc(xc('more', {n: lines.length - cap}))}</button></li>` : ''}</ul></details>`;
}
function xShortHtml() {
  const list = XS.data.short.filter(s => XS.filter === 'all' || (XS.filter === 'waiting') === !s.confirmed);
  if (!list.length) return '';
  return `<details class="xgroup" open><summary><b>${esc(xc('short_title'))}</b></summary><p>${list.map(s => `<span class="xchip2">${esc(s.text)} <button class="btn small${s.confirmed ? ' on' : ''}" data-xa="${s.confirmed ? 'untick_item' : 'tick_item'}" data-id="${s.id}">${esc(xc(s.confirmed ? 'ticked' : 'tick'))}</button></span>`).join(' ')}</p></details>`;
}
function xFilterCounts(d) {               // the number on each filter: waiting + checked = all, the same numbers the progress line and the done line use
  const checked = d.checked + d.short.filter(s => s.confirmed).length;
  return {waiting: d.waiting, checked, all: d.waiting + checked};
}
function xReviewHtml() {
  const d = XS.data, w = d.waiting, total = w + d.checked + d.short.filter(s => s.confirmed).length, counts = xFilterCounts(d);
  const chips = ['waiting', 'checked', 'all'].map(f => `<button class="xchip${XS.filter === f ? ' on' : ''}" data-xa="filter" data-f="${f}">${esc(xc('filter_' + f))} (${counts[f]})</button>`).join(' ');
  const done = !w ? `<p class="xdone" role="status">${esc(xc('done', {n: d.checked + d.short.filter(s => s.confirmed).length}))} <a href="#/decide" data-tab="new">${esc(xc('see_jobs'))}</a> <a data-xgo="home">${esc(xc('back_home'))}</a></p>` : '';
  return xBack('home') + `<h2>${esc(xc('review_title'))}</h2><p>${esc(xc('review_help'))}</p>${xMsg()}${done}`
    + `<p class="when" id="x-progress" role="progressbar" aria-valuemin="0" aria-valuemax="${total}" aria-valuenow="${total - w}">${esc(xc('progress', {n: w}))}</p><p class="xfilters">${chips}</p>`
    + d.groups.map(xGroupHtml).join('') + xShortHtml()
    + (w ? `<p><button class="btn" data-xa="remove_unchecked">${esc(xc('remove_unchecked'))}</button> <span class="when">${esc(xc('leave_any_time'))}</span></p>` : '');
}

function experienceHtml() {
  if (!XS.data) { if (!XS.loading) xLoad(); return `<p class="when" role="status">${esc(XS.failed ? '' : '…')}</p>`; }
  return `<div class="xwrap" id="x-page">${XS.view === 'review' ? xReviewHtml() : XS.view === 'import' ? xImportHtml() : xHomeHtml()}</div>`;
}

// ---- actions
function xRepaint() { render(); }
function xDo(action, body, then) {
  if (XS.busy) return;
  XS.busy = true;
  xPost(action, body).then(r => { if (!r || r.ok === false) { XS.msg = (r && r.message) || xc('err_unreadable'); XS.undo = null; return r; } xTake(r); then && then(r); return r; })
    .catch(e => { jfWarn(String(e && e.message), e); XS.msg = xc('err_unreadable'); })
    .finally(() => { XS.busy = false; xRepaint(); });
}
function xRead(body) {
  XS.msg = xc('working'); XS.prev = null; XS.ticked = new Set(); xRepaint();
  xPost(body.data ? 'upload' : 'preview', body).then(r => {
    if (!r || r.ok === false) { XS.msg = (r && r.message) || xc('err_unreadable'); XS.prev = null; return; }
    XS.msg = ''; XS.prev = r; if (r.token) { XS.token = r.token; XS.name = r.name || ''; XS.path = ''; }
  }).catch(e => { jfWarn(String(e && e.message), e); XS.msg = xc('err_unreadable'); }).finally(xRepaint);
}
function xFile(f) {
  if (!f) return;
  const rd = new FileReader();
  rd.onload = () => { const s = String(rd.result || ''); xRead({data: s.slice(s.indexOf(',') + 1), name: f.name}); };
  rd.onerror = () => { XS.msg = xc('err_unreadable'); xRepaint(); };
  rd.readAsDataURL(f);
}

document.addEventListener('click', e => {
  const go = e.target.closest('[data-xgo]');
  if (go && XS.data) { xGo(go.dataset.xgo); return; }
  const b = e.target.closest('[data-xa]'); if (!b || !XS.data) return;
  const a = b.dataset.xa, id = b.dataset.id;
  const src = () => (XS.token ? {token: XS.token, name: XS.name} : {path: XS.path});
  if (a === 'read') { const t = document.getElementById('x-path'); XS.path = t ? t.value : XS.path; XS.token = ''; XS.name = ''; xRead({path: XS.path}); }
  else if (a === 'again') { XS.prev = null; XS.msg = ''; XS.token = ''; xRepaint(); }
  else if (a === 'add' && XS.prev) xDo('import', Object.assign(src(), {keys: [...XS.ticked]}), r => { XS.undo = r.batch ? {batch: r.batch} : null; XS.msg = r.message; XS.prev = null; XS.ticked = new Set(); XS.token = ''; if (r.added) { XS.view = 'review'; XS.filter = 'waiting'; history.pushState(history.state, '', xHash()); } });
  else if (a === 'undo' && XS.undo) {
    const u = XS.undo; XS.undo = null;
    if (u.batch) xDo('undo', {batch: u.batch}, () => { XS.msg = ''; XS.view = XS.data.waiting ? XS.view : 'home'; });
    else if (u.trash) xDo('restore_trash', {id: u.trash}, () => { XS.msg = ''; });
    else xDo('restore', {record: u.record}, () => { XS.msg = ''; });
  }
  else if (a === 'pick') { XS.pick[id] = b.dataset.s; xRepaint(); }
  else if (a === 'tick') { const l = xLine(id), s = XS.pick[id] || (l && l.strength) || ''; xDo('tick', {id, strength: s}, () => { XS.msg = ''; XS.undo = null; }); }
  else if (a === 'untick') xDo('untick', {id});
  else if (a === 'tick_item' || a === 'untick_item') xDo(a, {id});
  else if (a === 'edit') { XS.editing = id; xRepaint(); }
  else if (a === 'editcancel') { XS.editing = ''; xRepaint(); }
  else if (a === 'editsave') { const t = document.querySelector('[data-xf="edit"][data-id="' + id + '"]'); XS.editing = ''; xDo('edit', {id, text: t ? t.value : ''}); }
  else if (a === 'remove') xDo('remove', {id}, r => { XS.msg = r.message; XS.undo = {trash: r.trash_id}; });
  else if (a === 'remove_unchecked') xDo('remove_unchecked', {}, r => { XS.msg = r.message; XS.undo = {record: r.record}; });
  else if (a === 'filter') { XS.filter = b.dataset.f; xRepaint(); }
  else if (a === 'more') { XS.more[id] = true; xRepaint(); }
});
function xLine(id) { for (const g of XS.data.groups) { const l = g.lines.find(x => x.id === id); if (l) return l; } return null; }
document.addEventListener('change', e => {
  if (!XS.data) return;
  const f = e.target;
  if (f.id === 'x-file') { xFile(f.files && f.files[0]); return; }
  if (f.dataset && f.dataset.xtick) { if (f.checked) XS.ticked.add(f.dataset.xtick); else XS.ticked.delete(f.dataset.xtick); xRepaint(); return; }
  if (f.dataset && f.dataset.xtickgroup && XS.prev) {
    const es = (xGroupsOf(XS.prev.entries).find(([k]) => k === f.dataset.xtickgroup) || [0, []])[1];
    for (const x of es) { if (f.checked) XS.ticked.add(x.key); else XS.ticked.delete(x.key); }
    xRepaint(); return;
  }
  if (f.dataset && f.dataset.xf === 'path') XS.path = f.value;
});
document.addEventListener('toggle', e => { const d = e.target; if (d && d.dataset && d.dataset.xfold) XS.folded[d.dataset.xfold] = !d.open; }, true);
// the address change (also Back between the import and the review) is handled by the one hashchange handler in page.js
document.addEventListener('jf-language', () => { XS.data = null; });      // the words come with the list: the next draw asks again in the new language
