// S31 'Made for jobs' (J14.4): the page #/experience/made, with ?job=<key> to open at one job and ?cv=<name> to show only what was made from one CV. Loaded before page.js, which draws it
// (st.tab === 'made'). Every word comes from packs/made_copy.json, which the list route returns; this file holds none of its own. A file is named to the server by a reference the
// server handed out, never by a path, and no reference is drawn. Nothing is sent anywhere: Open and Open folder start the Windows program on this PC.
const MS = {r: null, copy: {}, find: '', sort: 'newest', cv: '', job: '', open: new Set(), details: {}, msg: '', undo: '', loading: false, failed: false, seen: false};
const mc = (k, o) => String((MS.copy || {})[k] == null ? '' : MS.copy[k]).replace(/\{(\w+)\}/g, (_, n) => (o && o[n] != null ? o[n] : ''));
const mdPost = (action, body) => window.JF_CTL.post('/api/made/' + action, body || {});
const mdDate = d => { const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(d || ''); return m ? new Date(+m[1], +m[2] - 1, +m[3]).toLocaleDateString(I18N.language || 'en-GB', {day: 'numeric', month: 'short'}) : ''; };
function mdParse() {              // #/experience/made?job=..&cv=..
  const q = new URLSearchParams((location.hash.split('?')[1] || ''));
  MS.job = q.get('job') || ''; MS.cv = q.get('cv') || ''; MS.seen = false;
}
function mdLoad() {
  if (MS.loading) return; MS.loading = true; MS.failed = false;
  mdPost('list', {find: MS.find, cv: MS.cv, sort: MS.sort}).then(r => { if (!r || !r.ok) throw new Error('no list'); MS.r = r; MS.copy = r.copy || MS.copy; })
    .catch(e => { jfWarn('reading the CVs and letters made for jobs', e); MS.failed = true; })
    .finally(() => { MS.loading = false; render(); mdFocus(); });
}
function mdFocus() {              // the row a card opened is in view and focused (S31.5)
  if (!MS.job || MS.seen) return; const el = document.querySelector('[data-mdrow="' + (window.CSS && CSS.escape ? CSS.escape(MS.job) : MS.job) + '"]'); if (!el) return;
  MS.seen = true; el.setAttribute('tabindex', '-1'); el.scrollIntoView({block: 'center'}); el.focus({preventScroll: true});
}
const mdFile = (j, f) => {
  const label = mc(f.kind === 'pdf' ? 'file_pdf' : f.kind === 'letter' ? 'file_letter' : 'file_cv') + (f.at && j.files.filter(x => x.kind === f.kind).length > 1 ? ' (' + mdDate(f.at) + ')' : '');
  return f.exists
    ? `<li class="mdfile"><span class="mdlabel">${esc(label)}</span> <button class="btn small" data-mdopen="${esc(f.ref)}" title="${esc(mc('open_tip', {file: f.name}))}" aria-label="${esc(mc('open') + ': ' + label + ', ' + j.title)}">${esc(mc('open'))}</button>
       <button class="btn small ghost" data-mdfolder="${esc(f.ref)}">${esc(mc('open_folder'))}</button></li>`
    : `<li class="mdfile"><span class="mdlabel">${esc(label)}</span> <span class="problem">${esc(mc('missing'))}</span></li>`;
};
function mdDetails(j) {
  const refs = j.files.filter(f => f.exists && f.kind !== 'pdf').map(f => f.ref); if (!refs.length) return '';
  const ref = refs[refs.length - 1], on = MS.open.has(j.key), d = MS.details[ref];
  const src = s => mc(s === 'cv' ? 'src_cv' : s === 'fixed' || s === 'label' ? 'src_label' : s === 'typed' ? 'src_typed' : 'src_you');
  const body = !on ? '' : !d ? `<p class="when">${esc(mc('loading'))}</p>` : d.lines === null ? `<p class="when">${esc(mc('details_unknown'))}</p>` : !d.lines.length ? `<p class="when">${esc(mc('details_none_added'))}</p>`
    : `<ul>${d.lines.map(x => `<li>${esc(x.text)} <span class="when">${esc(src(x.source))}</span></li>`).join('')}</ul>`;
  return `<p><button class="btn small ghost" data-mddet="${esc(j.key)}" data-mdref="${esc(ref)}" aria-expanded="${on}">${esc(mc('details'))}</button></p>${body}`;
}
function mdRow(j) {
  const title = j.orphan ? j.title : mc('row_title', {title: j.title, employer: j.employer || mc('no_employer')});
  const head = j.job_gone || j.orphan ? `<b>${esc(title)}</b>` : `<a href="#/job/${encodeURIComponent(j.key)}" data-mdjob="${esc(j.key)}"><b>${esc(title)}</b></a>`;
  const made = j.orphan ? mc('orphan') : j.from_cv ? mc('made', {date: mdDate(j.made_date || j.made_at), label: j.from_cv_name || j.from_cv}) : j.from_entries ? mc('from_entries', {date: mdDate(j.made_date || j.made_at)}) : mc('made_only', {date: mdDate(j.made_date || j.made_at)});
  return `<li class="mdrow card" data-mdrow="${esc(j.key)}" role="group" aria-label="${esc(title)}">
    <div class="mdhead">${head} <span class="when">${esc(made)}</span>${j.sent ? ` <span class="chip good">${esc(mc('sent', {date: mdDate(j.sent)}))}</span>` : ''}</div>
    ${j.job_gone && !j.orphan ? `<p class="when">${esc(mc('job_gone'))}</p>` : ''}
    <ul class="mdfiles">${j.files.map(f => mdFile(j, f)).join('')}</ul>${mdDetails(j)}
    ${j.orphan || j.job_gone ? '' : `<p><a class="btn small" href="#/apply/${encodeURIComponent(j.key)}/files" data-fcopen="${esc(j.key)}">${esc(mc('check_files'))}</a></p>`}
    <p class="when">${j.job_gone || j.orphan ? `<span title="${esc(mc('again_gone'))}">${esc(mc('again'))}</span>` : `<a href="#/apply" data-mdagain="${esc(j.key)}">${esc(mc('again'))}</a>`}
     · <button class="btn small ghost" data-mdremove="${esc(j.key)}" data-mdtitle="${esc(title)}">${esc(mc('remove'))}</button></p></li>`;
}
function madeHtml() {
  if (!window.JF_CTL) return '';
  if (MS.failed) return `<section class="mpanel" id="made"><h3>${esc(mc('title') || 'Made for jobs')}</h3><p class="problem" role="alert">${esc(mc('error_read'))}</p><button class="btn" data-mdretry="1">${esc(mc('retry'))}</button></section>`;
  if (MS.r === null) { mdLoad(); return `<section class="mpanel" id="made"><h3>Made for jobs</h3><p class="when">…</p></section>`; }
  const r = MS.r, count = r.count_missing ? mc('count_missing', {j: r.count_jobs, d: r.count_documents, m: r.count_missing}) : mc('count', {j: r.count_jobs, d: r.count_documents});
  const empty = !r.total_jobs ? `<p class="when">${esc(mc('empty'))}</p><p><a class="btn" href="#/apply" data-tab="saved">${esc(mc('go_apply'))}</a></p>`
    : !r.jobs.length ? `<p class="when" role="status">${esc(mc('find_none', {text: MS.find || MS.cv}))} <button class="btn small" data-mdclear="1">${esc(mc('clear'))}</button></p>` : '';
  return `<section class="mpanel" id="made"><p><a href="#/follow-up" data-tab="mine" data-pgback="1">${esc(pgBackText('‹ ' + mc('back')))}</a></p><p class="when" id="md-count">${esc(count)}</p>
    ${r.total_jobs ? `<p><label class="when" for="md-find">${esc(mc('find_label'))}</label> <input type="search" id="md-find" class="repto" maxlength="80" value="${esc(MS.find)}" autocomplete="off">
     <label class="pswitch"><input type="radio" name="md-sort" data-mdsort="newest"${MS.sort === 'newest' ? ' checked' : ''}> ${esc(mc('sort_newest'))}</label>
     <label class="pswitch"><input type="radio" name="md-sort" data-mdsort="employer"${MS.sort === 'employer' ? ' checked' : ''}> ${esc(mc('sort_employer'))}</label></p>` : ''}
    ${MS.cv ? `<p class="when">${esc(mc('filter_cv', {cv: MS.cv}).replace(/ · Clear$/, ''))} · <button class="btn small ghost" data-mdclear="1">${esc(mc('clear'))}</button></p>` : ''}
    ${MS.msg ? `<p class="when" role="status" aria-live="polite">${esc(MS.msg)}${MS.undo ? ` <button class="btn small" data-mdundo="${esc(MS.undo)}">${esc(mc('undo'))}</button>` : ''}</p>` : ''}
    ${empty}<ul class="mdlist">${(r.jobs || []).map(mdRow).join('')}</ul></section>`;
}
let mdTimer = null;
document.addEventListener('input', e => {
  if (e.target.id !== 'md-find') return; MS.find = e.target.value;
  clearTimeout(mdTimer); mdTimer = setTimeout(() => { mdPost('list', {find: MS.find, cv: MS.cv, sort: MS.sort}).then(r => { if (r && r.ok) { MS.r = r; const box = document.getElementById('made'); if (box) { const keep = document.getElementById('md-find'); const at = keep ? keep.selectionStart : 0; box.outerHTML = madeHtml(); const n = document.getElementById('md-find'); if (n) { n.focus(); n.setSelectionRange(at, at); } } } }); }, 150);
});
document.addEventListener('keydown', e => { if (e.target.id === 'md-find' && e.key === 'Escape' && MS.find) { MS.find = ''; MS.r = null; render(); } });
document.addEventListener('change', e => { const s = e.target.dataset && e.target.dataset.mdsort; if (s) { MS.sort = s; MS.r = null; render(); } });
document.addEventListener('click', e => {
  if (!window.JF_CTL || st.tab !== 'made') return;
  const t = x => e.target.closest(x);
  const op = t('[data-mdopen]'), fo = t('[data-mdfolder]'), det = t('[data-mddet]'), rm = t('[data-mdremove]'), un = t('[data-mdundo]');
  if (op || fo) { const ref = (op || fo).dataset.mdopen || (fo && fo.dataset.mdfolder);
    mdPost(op ? 'open' : 'open_folder', {ref}).then(r => { if (r && !r.ok) { MS.msg = r.code === 'missing' ? mc('error_missing') : mc('error_open'); MS.undo = ''; render(); } }).catch(e2 => jfWarn('opening a made file', e2)); return; }
  if (det) { const k = det.dataset.mddet, ref = det.dataset.mdref;
    if (MS.open.has(k)) MS.open.delete(k); else { MS.open.add(k); if (!MS.details[ref]) mdPost('details', {ref}).then(d => { MS.details[ref] = d && d.ok ? d : {lines: null}; render(); }).catch(e2 => jfWarn('reading a made file\'s sources', e2)); }
    render(); return; }
  if (rm) { mdPost('remove', {key: rm.dataset.mdremove}).then(r => { if (r && r.ok) { MS.msg = mc('removed', {title: rm.dataset.mdtitle}); MS.undo = r.undo; MS.r = null; render(); } }).catch(e2 => jfWarn('removing a row', e2)); return; }
  if (un) { mdPost('undo', {key: un.dataset.mdundo}).then(() => { MS.msg = ''; MS.undo = ''; MS.r = null; render(); }).catch(e2 => jfWarn('putting a row back', e2)); return; }
  if (t('[data-mdclear]')) { MS.find = ''; MS.cv = ''; MS.r = null; if (location.hash.includes('?')) history.replaceState(null, '', '#/experience/made'); render(); return; }
  if (t('[data-mdretry]')) { MS.failed = false; MS.r = null; render(); }
});
document.addEventListener('jf-language', () => { MS.r = null; });      // the words come with the list: the next draw asks again in the new language
