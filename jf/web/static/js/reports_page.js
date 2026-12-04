// S32 'Make a report' (J7.11): the page #/follow-up/report. Loaded before page.js, which draws it (st.tab === 'report') and shows its link on Follow up.
// Every word comes from the catalogue the list route returns (packs/report_copy.json); this file holds none of its own. Nothing is sent anywhere:
// a report is copied to the clipboard or saved as a file by the browser (D-09/D-16); every change is saved by the route as it is made.
const RS = {list: null, copy: null, prev: null, past: null, sel: '', msg: '', undo: null, busy: false, loading: false, failed: false, over: null, shown: '', all: false, overviewMonth: '', overview: false, dateReview: false, dateEdit: null};
const RS_FMT = {text: 'fmt_text_long', xlsx: 'fmt_xlsx_long', pdf: 'fmt_pdf_long', docx: 'fmt_docx_long'};
const RS_FMT_SHORT = {text: 'fmt_text', xlsx: 'fmt_xlsx', pdf: 'fmt_pdf', docx: 'fmt_docx'};
const RS_MAKE = {text: 'make_text', xlsx: 'make_xlsx', pdf: 'make_pdf', docx: 'make_docx'};
const RS_MIME = {xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', pdf: 'application/pdf', docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'};
const RS_PERIOD = {since_last: 'per_since_last', this_month: 'per_this_month', last_month: 'per_last_month', week: 'per_week', dates: 'per_dates'};
const RS_FOR = {other: 'for_other', me: 'for_me'};
const RS_INC = {applications: 'inc_applications', interviews: 'inc_interviews', searches: 'inc_searches', other: 'inc_other'};
const rc = (k, o) => String(((RS.copy || {})[k]) == null ? '' : RS.copy[k]).replace(/\{(\w+)\}/g, (_, n) => (o && o[n] != null ? o[n] : ''));
const rpPost = (action, body) => window.JF_CTL.post('/api/reports/' + action, body || {});
const rpCur = () => (RS.list ? RS.list.reports : []).find(r => r.id === RS.sel) || null;
const rpTake = r => { if (!r || r.ok === false) return false; RS.list = r; RS.copy = r.copy || RS.copy; if (!rpCur()) RS.sel = (r.selected || (r.reports[0] || {}).id || ''); return true; };
const rpErr = k => (RS.fieldErr && RS.fieldErr.field === k ? `<p class="when" role="alert" id="rp-err-${k}"><b class="dueflag">${esc(RS.fieldErr.text)}</b></p>` : '');       // S32.12: the refusal stands under its own field
const rpDays = () => rc('days').split(',');

function rpLoad(then) {                  // the list (and the catalogue), then the preview of the selected report
  if (RS.loading) return;
  RS.loading = true; RS.failed = false;
  rpPost('list').then(r => { if (!rpTake(r)) throw new Error(String(r && r.message)); return rpPreview(true); })
    .catch(e => { jfWarn(String(e && e.message), e); RS.failed = true; })
    .finally(() => { RS.loading = false; if (then) then(); else render(); });
}
function rpPreview(quiet) {
  const r = rpCur(); if (!r) { RS.prev = null; return Promise.resolve(); }
  const request = {};
  RS.previewRequest = request;
  return rpPost('preview', {id: r.id, period: RS.over || undefined}).then(p => {
    if (RS.previewRequest !== request) return;
    RS.prev = p && p.ok !== false ? p : null;
    RS.shown = r.id;
    if (!quiet) rpPaint();
  });
}
function rpPaint() {                     // redraw the page's own sections without losing the field you are in
  for (const id of ['rp-banner', 'rp-list', 'rp-prev', 'rp-past', 'rp-msg']) { const el = document.getElementById(id); if (el) el.outerHTML = rpSection(id); }
  const t = document.getElementById('rp-text'); if (t) { t.focus(); t.select(); }       // S32.18: a refused clipboard leaves the text selected, ready to copy
}
function rpSection(id) {
  return {'rp-banner': rpBannerHtml, 'rp-list': rpListHtml, 'rp-prev': rpPrevHtml, 'rp-past': rpPastHtml, 'rp-msg': rpMsgHtml}[id]();
}
function rpMsgHtml() {
  const undo = (RS.undo ? ` <button class="btn small" data-rp="undo">${esc(rc('undo'))}</button>` : RS.skipUndo ? ` <button class="btn small" data-rp="unskip">${esc(rc('undo'))}</button>` : RS.fieldUndo ? ` <button class="btn small" data-rp="fundo">${esc(rc('undo'))}</button>` : '')
    + (RS.fallback ? ` <button class="btn small" data-rp="astext">${esc(rc('text_instead'))}</button>` : '');
  return `<p class="when" id="rp-msg" role="status" aria-live="polite">${esc(RS.msg)}${undo}</p>`;
}
function rpDuePhrase(r) {
  const d = r.due;
  if (!d || !d.kind) return rc('row_due_none');
  return rc('row_due', {phrase: d.kind === 'month_day' ? rc('phrase_month', {n: d.value}) : rc('phrase_week', {day: rpDays()[d.value] || ''})});
}
function rpDueMark(r) {
  if (r.due_state === 'today') return `<b class="dueflag">${esc(rc('due_today'))}</b>`;
  if (r.due_state === 'overdue') return `<b class="dueflag">${esc(rc('due_overdue', {date: niceDate(r.due_date)}))}</b>`;
  return r.due_state === 'in' ? esc(r.due_n === 1 ? rc('due_in_one') : rc('due_in', {n: r.due_n})) : '';
}
function reportBellRefresh(then) {       // the bell asks for the reports due (same rows as the banner); the page shell calls this when it draws the bell
  if (!window.JF_CTL) return false;
  rpPost('bell').then(a => { RS.bell = a && a.ok !== false ? a : null; if (then) then(); }).catch(e => jfWarn(String(e && e.message), e));
  return true;
}
function rpBannerHtml() {                // E17: the reports whose reminder time has come and that are not made yet (same rows as the bell)
  const rows = (RS.list && RS.list.banner) || [];
  if (!rows.length) return '<div id="rp-banner" hidden></div>';
  return `<section class="mpanel" id="rp-banner" role="status"><div class="shead"><h3>${esc(rc('banner_title'))}</h3></div>${rows.map(b =>
    `<p><b>${esc(b.text)}</b> <button class="btn small" data-rp="select" data-id="${esc(b.id)}">${esc(rc('banner_open'))}</button> <button class="btn small" data-rp="skip" data-id="${esc(b.id)}">${esc(tr('report.skip.button'))}</button></p>`).join('')}</section>`;
}
function rpListHtml() {
  const rs = RS.list.reports;
  if (!rs.length) return `<div id="rp-list" class="empty"><b>${esc(rc('empty'))}</b></div>`;
  const rows = rs.map(r => `<button class="rprow${r.id === RS.sel ? ' on' : ''}" data-rp="select" data-id="${esc(r.id)}" role="option" aria-selected="${r.id === RS.sel}">
    <b>${esc(r.name)}</b> <span class="when">${esc(r.for === 'other' ? rc('row_for', {recipient: r.recipient}) : rc('row_for_me'))} · ${esc(rpDuePhrase(r))} · ${esc(rc(RS_FMT_SHORT[r.format] || 'fmt_text'))}
    · ${esc(r.made ? rc('last_made', {date: niceDate(r.made.slice(0, 10))}) : rc('not_made'))} ${r.skipped ? '· ' + esc(tr('report.skip.skipped', {date: niceDate(r.skipped)})) : ''} ${rpDueMark(r)}</span></button>`).join('');
  return `<div id="rp-list" class="mrows" role="listbox">${rows}</div>`;
}
function rpFormHtml() {
  const r = rpCur(); if (!r) return '<div id="rp-form"></div>';
  const radio = (name, val, cur, key, extra) => `<label><input type="radio" name="${name}" value="${esc(val)}"${cur === val ? ' checked' : ''} data-rpf="${name}"> ${esc(rc(key))}</label>${extra || ''}`;
  const dueKind = r.due && r.due.kind ? r.due.kind : 'none';
  const dayOpts = rpDays().map((n, i) => `<option value="${i}"${dueKind === 'week_day' && r.due.value === i ? ' selected' : ''}>${esc(n)}</option>`).join('');
  const people = [...new Set(RS.list.reports.map(x => x.recipient).concat((RS.list.past || []).map(x => x.recipient)).filter(Boolean))];
  const periods = Object.keys(RS_PERIOD).filter(k => k !== 'week' || dueKind === 'week_day');
  const pd = r.period_dates || {}, sugg = RS.list.suggestions || [], picked = sugg.find(x => x.id === r.recipient_from_pack);
  const cols = Object.entries(RS.list.columns).map(([k, label]) => `<label class="chk"><input type="checkbox" data-rpf="column" value="${esc(k)}"${r.columns.includes(k) ? ' checked' : ''}> ${esc(label)}</label>`).join(' ');
  const names = r.columns.map(k => `<label>${esc(RS.list.columns[k])} <input type="text" data-rpf="colname" data-col="${esc(k)}" value="${esc((r.column_names || {})[k] || '')}" placeholder="${esc(RS.list.columns[k])}"></label>`).join(' ');
  const fmts = Object.keys(RS_FMT).map(f => radio('format', f, r.format, RS_FMT[f])).join(' ');
  const counts = (RS.prev && RS.prev.counts) || {}, acts = RS.list.activities || [];
  const incs = Object.keys(RS_INC).filter(k => k !== 'other' || acts.length || r.include.includes('other')).map(k => `<label class="chk"><input type="checkbox" data-rpf="include" value="${k}"${r.include.includes(k) ? ' checked' : ''}> ${esc(rc(RS_INC[k]))} (${counts[k] == null ? 0 : counts[k]})</label>`).join(' ');
  const now0 = new Date(), today = `${now0.getFullYear()}-${String(now0.getMonth() + 1).padStart(2, '0')}-${String(now0.getDate()).padStart(2, '0')}`;      // the person's own date, not the UTC one (R44-4)
  const actRows = acts.map(a => `<p><input type="date" data-rpf="actedit" data-id="${esc(a.id)}" data-part="date" value="${esc(a.date)}"> <input type="text" data-rpf="actedit" data-id="${esc(a.id)}" data-part="text" value="${esc(a.text)}" maxlength="120">
    <button class="btn small" data-rp="actdel" data-id="${esc(a.id)}">${esc(rc('other_remove'))}</button></p>`).join('');
  return `<section class="mpanel" id="rp-form"><div class="shead"><h3>${esc(r.name)}</h3><span class="when" id="rp-saved"></span></div>
   <p><b>${esc(rc('for_label'))}</b> ${Object.keys(RS_FOR).map(k => radio('for', k, r.for || 'me', RS_FOR[k])).join(' ')}</p><p class="when">${esc(rc('for_why'))}</p>
   ${r.for === 'other' ? `<p><label><b>${esc(rc('recipient_label'))}</b> <input type="text" data-rpf="recipient" list="rp-people" value="${esc(r.recipient)}" maxlength="120" placeholder="${esc(rc('recipient_example'))}"></label>
     ${rpErr('recipient')}<datalist id="rp-people">${people.map(x => `<option value="${esc(x)}">`).join('')}${sugg.map(x => `<option value="${esc(x.name)}" label="${esc(rc('from_pack', {country: x.country}))}">`).join('')}</datalist></p><p class="when">${esc(rc('recipient_why'))}</p>
     ${picked && picked.columns ? `<p class="when">${esc(rc('pack_layout', {recipient: r.recipient}))} <button class="btn small" data-rp="usecols">${esc(rc('use_columns'))}</button></p>` : ''}` : ''}
   <p><label><b>${esc(rc('name_label'))}</b> <input type="text" data-rpf="name" value="${esc(r.name)}" maxlength="60"></label></p><p class="when">${esc(rc('name_why'))}</p>
   <p><b>${esc(rc('due_label'))}</b> ${radio('due', 'month_day', dueKind, 'due_month', ` <input type="number" min="1" max="31" data-rpf="dueday" value="${dueKind === 'month_day' ? r.due.value : ''}">`)}
     ${radio('due', 'week_day', dueKind, 'due_week', ` <select data-rpf="dueweek">${dayOpts}</select>`)} ${radio('due', 'none', dueKind, 'due_none')}</p>${rpErr('due')}<p class="when">${esc(rc('due_why'))} ${esc(rc('due_example'))}</p>
   <p><b>${esc(rc('include_label'))}</b> ${incs}</p><p class="when">${esc(rc('include_why'))}</p>
   <details><summary>${esc(rc('other_title'))} (${acts.length})</summary>${actRows}
    <p><input type="date" data-rpf="actnew-date" value="${today}"> <input type="text" data-rpf="actnew-text" maxlength="120" placeholder="${esc(rc('other_example'))}"> <button class="btn small" data-rp="actadd">${esc(rc('other_add'))}</button></p>
    <p class="when">${esc(rc('other_why'))}</p></details>
   <p><b>${esc(rc('format_label'))}</b> ${fmts}</p><p class="when">${esc(rc('format_why'))}</p>
   <details><summary>${esc(rc('more_label'))} · ${esc(r.remind_phrase || '')}</summary>
    ${r.due && r.due.kind ? rpRemindHtml(r) : ''}
    <p><b>${esc(rc('period_label'))}</b> ${periods.map(k => radio('period', k, r.period, RS_PERIOD[k])).join(' ')}
      ${r.period === 'dates' ? `<input type="date" data-rpf="pfrom" value="${esc(pd.from || '')}"> <input type="date" data-rpf="pto" value="${esc(pd.to || '')}">` : ''}</p><p class="when">${esc(rc('period_why'))}</p>
    <p><b>${esc(rc('columns_label'))}</b> ${cols}</p><p class="when">${esc(rc('columns_why'))}</p></details>
   <details><summary>${esc(rc('adv_label'))}</summary><p><b>${esc(rc('colnames_label'))}</b> ${names}</p><p class="when">${esc(rc('colnames_why'))}</p>
    <p><button class="btn small" data-rp="delete">${esc(rc('delete'))}</button></p></details></section>`;
}
function rpRemindHtml(r) {               // E9 Remind me: days before (0-7) and a time; empty days = from the start of the due day
  const m = r.remind || {};
  return `<p><b>${esc(rc('remind_label'))}</b> <input type="number" min="0" max="7" data-rpf="remind-days" aria-label="${esc(rc('remind_label'))}" value="${m.days == null ? '' : m.days}">
    ${esc(rc('remind_days'))} <input type="time" data-rpf="remind-time" aria-label="${esc(rc('remind_time'))}" value="${esc(m.time || '')}"></p><p class="when">${esc(rc('remind_why'))}</p>`;
}
function rpDatesHtml(rows) {
  if (!rows || !rows.length) return '';
  const edit = RS.dateEdit;
  const base = '<h4 id="rp-undated-title">' + esc(rc('undated_title')) + '</h4>';
  if (!RS.dateReview) return base + `<button class="btn small" data-rp="date-review">${esc(rc('undated_review', {n: rows.length}))}</button>`;
  return base + '<ul>' + rows.map(row => {
    const name = row.title || rc('undated_unnamed');
    const label = row.employer ? name + ' · ' + row.employer : name;
    if (!edit || edit.key !== row.key) {
      return `<li>${esc(label)} <button class="btn small" data-rp="date-edit" data-key="${esc(row.key)}" aria-label="${esc(rc('undated_edit_for', {name}))}">${esc(rc('undated_edit'))}</button></li>`;
    }
    return `<li>${esc(label)}<form id="rp-date-form">
      <label>${esc(rc('undated_date'))} <input required name="day" type="date" value="${esc(edit.day)}"></label>
      <button class="btn primary small" type="submit"${edit.busy ? ' disabled' : ''}>${esc(rc('undated_save'))}</button>
      <button class="btn small" type="button" data-rp="date-cancel"${edit.busy ? ' disabled' : ''}>${esc(rc('undated_cancel'))}</button>
      ${edit.error ? `<p role="alert">${esc(edit.error)}</p>` : ''}</form></li>`;
  }).join('') + '</ul>';
}

function rpFocusDateRow(key) {
  const button = [...document.querySelectorAll('[data-rp="date-edit"]')].find(b => b.dataset.key === key);
  (button || document.querySelector('#rp-preview-title'))?.focus();
}

function rpPrevHtml() {
  const r = rpCur(), p = RS.prev;
  if (!r || !p) return '<section class="mpanel" id="rp-prev"></section>';
  const ov = RS.over || {from: p.from, to: p.to};
  const head = rc('sheet_title') + ' · ' + (r.for === 'other' ? r.recipient : rc('for_me_head')) + ' · ' + niceDate(p.from) + ' - ' + niceDate(p.to);
  const table = p.none ? `<p class="when">${esc(p.message)}</p>`
    : `<div class="rscroll"><table class="rtab"><thead><tr>${p.headings.map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${p.rows.map(x => `<tr>${r.columns.map(k => `<td>${esc(x.cells[k])}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`
      + (p.more ? `<p class="when">${esc(rc('more_rows', {n: p.more}))}</p>` : '');
  const extra = Object.values(p.parts || {}).map(x => `<h4>${esc(x.title)}</h4>` + (x.count ? `<div class="rscroll"><table class="rtab"><thead><tr>${x.headings.map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${x.rows.map(y => `<tr>${y.cells.map(c => `<td>${esc(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`
      + (x.more ? `<p class="when">${esc(rc('more_rows', {n: x.more}))}</p>` : '') : `<p class="when">${esc(rc('part_none'))}</p>`)).join('');
  const apps = r.include.includes('applications');
  const included = p.included_counts || {applications: p.count};
  const total = Object.values(included).reduce((n, count) => n + count, 0);
  const unit = apps && r.include.length === 1 ? (total === 1 ? 'count_one' : 'count')
    : (total === 1 ? 'count_items_one' : 'count_items');
  const summary = rc(unit, {from: niceDate(p.from), to: niceDate(p.to), n: total});
  return `<section class="mpanel" id="rp-prev"><div class="shead"><h3 id="rp-preview-title" tabindex="-1">${esc(head)}</h3></div>
   <p class="when"><b>${esc(summary)}</b> ${esc(p.note)}</p>${apps ? table : ''}${extra}${rpDatesHtml(p.undated)}
   ${p.unconfirmed ? `<p class="when">${esc(p.unconfirmed)} <a data-tab="mine" data-jumpto="mj-mail">${esc(rc('confirm_them'))}</a></p>` : ''}
   <p class="when">${esc(rc('footer'))}</p>
   <p class="when">${esc(rc('period_label'))} <input type="date" data-rpf="over-from" value="${esc(ov.from)}"> <input type="date" data-rpf="over-to" value="${esc(ov.to)}"> ${esc(rc('over_why'))} ${esc(p.swapped)}</p>
   <p><button class="btn primary" data-rp="make" data-fmt="${esc(r.format)}"${RS.busy ? ' disabled' : ''}>${esc(RS.busy ? rc('making') : rc(RS_MAKE[r.format] || 'make_text'))}</button>
   ${Object.keys(RS_MAKE).filter(f => f !== r.format).map(f => `<button class="btn small" data-rp="make" data-fmt="${f}">${esc(rc(RS_FMT_SHORT[f]))}</button>`).join(' ')}</p>
   ${RS.text ? `<p class="when">${esc(rc('error_clipboard'))} ${esc(rc('select_text'))}</p><textarea readonly rows="8" id="rp-text">${esc(RS.text)}</textarea>` : ''}</section>`;
}
function rpPastHtml() {
  const rows = RS.all && RS.past ? RS.past : RS.list.past;
  if (!rows.length) return `<section class="mpanel" id="rp-past"><div class="shead"><h3>${esc(rc('past_title'))}</h3></div><p class="when">${esc(rc('past_none'))}</p></section>`;
  const alive = new Set(RS.list.reports.map(r => r.id));
  const countText = m => {
    const parts = Object.keys(m.counts || {});
    const unit = parts.length === 1 && parts[0] === 'applications' ? (m.count === 1 ? 'past_count_one' : 'past_count')
      : (m.count === 1 ? 'past_items_one' : 'past_items');
    return rc(unit, {n: m.count});
  };
  const rowsHtml = rows.map((m, i) => {
    const missing = m.format === 'text' && !m.file_name ? tr('report.past.text_no_file') : tr('report.past.gone');
    const reason = esc(m.file_ambiguous ? tr('report.past.ambiguous') : missing);
    return `<tr><td>${esc(m.name || rc('past_unnamed'))}${alive.has(m.report_id) ? '' : ' ' + esc(rc('past_deleted'))}</td><td>${esc(m.recipient || rc('for_me_head'))}</td><td>${esc(niceDate((m.made_at || '').slice(0, 10)))}</td>
    <td>${esc(niceDate(m.from))} - ${esc(niceDate(m.to))}</td><td>${esc(countText(m))}</td><td>${esc(rc(RS_FMT_SHORT[m.format] || 'fmt_text'))}</td>
    <td><button class="btn small rlink" data-rp="open" data-i="${i}"${m.file_here ? '' : ` disabled title="${reason}"`}>${esc(tr('report.past.open'))}</button>${m.file_here ? '' : `<span class="when why-off">${reason}</span>`}
    <button class="btn small rlink" data-rp="again" data-i="${i}" data-fmt="text"${alive.has(m.report_id) ? '' : ' disabled'}>${esc(rc('past_copy'))}</button>
    <button class="btn small rlink" data-rp="again" data-i="${i}" data-fmt="${esc(m.format)}"${alive.has(m.report_id) ? '' : ' disabled'}>${esc(rc('past_again'))}</button></td></tr>`;
  }).join('');
  const head = ['past_col_report', 'past_col_for', 'past_col_made', 'past_col_period', 'past_col_count', 'past_col_format'].map(k => `<th>${esc(rc(k))}</th>`).join('');
  const more = !RS.all && RS.list.past_total > RS.list.past.length ? `<button class="btn small" data-rp="all">${esc(rc('past_show_all', {n: RS.list.past_total}))}</button>` : '';
  return `<section class="mpanel" id="rp-past"><div class="shead"><h3>${esc(rc('past_title'))}</h3></div><div class="rscroll"><table class="rtab"><thead><tr>${head}<th></th></tr></thead><tbody>${rowsHtml}</tbody></table></div>
    <p class="when">${esc(rc('past_today'))} ${more}</p></section>`;
}
function reportsHtml() {
  if (!window.JF_CTL) return '';
  if (!RS.list) { if (!RS.loading && !RS.failed) rpLoad(); return `<p class="when">${esc(RS.failed ? '' : '...')}</p>`; }
  return `<section class="mpanel"><div class="shead"><h3>${esc(rc('title'))}</h3><div class="mbtns"><a data-tab="mine" data-pgback="1">${esc(pgBackText(rc('back')))}</a>
    <button class="btn small" data-rp="add"${RS.list.reports.length >= RS.list.limit ? ` disabled title="${esc(rc('add_limit'))}"` : ''}>${esc(rc('add'))}</button>${RS.list.reports.length < RS.list.limit ? '' : `<span class="when why-off">${esc(rc('add_limit'))}</span>`}</div></div>${rpMsgHtml()}</section>
    ${rpBannerHtml()}${rpListHtml()}${rpFormHtml()}${rpPrevHtml()}${rpPastHtml()}`;
}
const ACTIVITY_LABELS = {applications: 'overview_applications', received: 'overview_received', pending: 'overview_pending',
  interviews: 'overview_interviews', searches: 'overview_searches', other: 'overview_other', undated: 'undated_title'};
const ACTIVITY_STATUS = {confirmed: 'overview_confirmed', pending: 'overview_waiting', duplicate: 'overview_duplicate'};

function rpMonthRange(month) {
  if (!/^\d{4}-\d{2}$/.test(month)) return null;
  const [year, number] = month.split('-').map(Number);
  if (!year || number < 1 || number > 12) return null;
  const last = new Date(0);
  last.setFullYear(year, number, 0);
  return {from: month + '-01', to: month + '-' + last.getDate()};
}

function rpMonth() {
  try { RS.overviewMonth ||= sessionStorage.getItem('jf.follow_up_month') || ''; } catch (error) { jfWarn('remembering report month', error); }
  if (!rpMonthRange(RS.overviewMonth)) RS.overviewMonth = ymd(new Date()).slice(0, 7);
  return RS.overviewMonth;
}

function rpActivityApp(key, name) {
  return `<button class="linkbtn" data-fb="appopen" data-k="${esc(key)}">${esc(name || rc('undated_unnamed'))}</button>`;
}

function rpActivityRow(key, row) {
  if (key === 'received' || key === 'pending') {
    const name = row.subject || row.title || rc('overview_mail_unnamed');
    const target = row.application_key ? `<p>${rpActivityApp(row.application_key, row.application_title)}
      ${esc(row.application_employer)} · ${esc(row.application_date ? niceDate(row.application_date) : rc('overview_date_unknown'))}
      · ${esc(row.cv_label ? rc('overview_cv', {cv: row.cv_label}) : rc('overview_cv_unknown'))}</p>` : '';
    return `<li>${esc(niceDate(row.date))} · ${esc(name)} ${esc(row.employer)}
      <span class="when">· ${esc(rc(ACTIVITY_STATUS[row.status]))}</span>${target}</li>`;
  }
  if (key === 'undated') return `<li>${esc(row.title || rc('undated_unnamed'))} ${esc(row.employer)}</li>`;
  if (key === 'applications') {
    const c = row.cells;
    return `<li>${esc(niceDate(c.date_applied))} · ${rpActivityApp(row.key, c.title)} ${esc(c.employer)}</li>`;
  }
  const [day, first, second] = row.cells;
  if (key === 'interviews') return `<li>${esc(niceDate(day))} · ${rpActivityApp(row.key, first)} ${esc(second)}</li>`;
  if (key === 'searches') return `<li>${esc(niceDate(day))} · ${esc(rc('overview_run', {read: first, matches: second}))}</li>`;
  return `<li>${esc(niceDate(day))} · ${esc(first)}</li>`;
}

function rpActivityHtml() {
  const data = RS.activity;
  if (!data) {
    if (RS.activityError) return `<p class="when" role="alert">${esc(rc('overview_failed'))}
      <button class="btn small" data-rp-activity-refresh>${esc(rc('overview_retry'))}</button></p>`;
    return '<p class="when" aria-busy="true">…</p>';
  }
  return Object.entries(ACTIVITY_LABELS).map(([key, label]) => {
    const rows = data.rows[key] || [];
    const count = `${esc(rc(label))} <b>${esc(String(data.counts[key] ?? 0))}</b>`;
    if (!rows.length) return `<p class="when" data-rp-activity-empty="${key}" tabindex="-1">${count}</p>`;
    const jump = key === 'pending' ? `<button class="btn small" data-rp-activity-inbox>${esc(rc('overview_review'))}</button>`
      : key === 'undated' ? `<button class="btn small" data-tab="report" data-rp-overview data-rp-undated>${esc(rc('overview_correct'))}</button>` : '';
    return `<details data-rp-activity="${key}"${RS.activityOpen?.[key] ? ' open' : ''}>
      <summary>${count}</summary>
      <ul>${rows.map(row => rpActivityRow(key, row)).join('')}</ul>
      ${jump}</details>`;
  }).join('');
}

function rpActivityPaint() {
  const region = document.querySelector('#rp-activity-groups');
  if (!region) return;
  const focused = document.activeElement?.closest('[data-rp-activity]');
  region.innerHTML = rpActivityHtml();
  if (focused) {
    const key = focused.dataset.rpActivity;
    region.querySelector(`[data-rp-activity="${key}"] summary, [data-rp-activity-empty="${key}"]`)?.focus({preventScroll: true});
  }
}

function rpRefreshOverview(force = false) {
  if (!window.JF_CTL || st.tab !== 'mine' || !RS.copy) return;
  const month = rpMonth();
  if (RS.activityRequest?.month === month && !force) return;
  const request = {month};
  RS.activityRequest = request;
  rpPost('overview', {period: rpMonthRange(month)}).then(answer => {
    if (RS.activityRequest !== request) return;
    RS.activity = answer && answer.ok ? answer : null;
    RS.activityError = !RS.activity;
  }).catch(error => {
    if (RS.activityRequest !== request) return;
    jfWarn('reading activity overview', error);
    RS.activityError = true;
    RS.activity = null;
  }).finally(() => {
    if (RS.activityRequest !== request) return;
    RS.activityRequest = null;
    rpActivityPaint();
  });
}

function reportsLink() {
  if (!window.JF_CTL) return '';
  if (!RS.copy) { if (!RS.loading && !RS.failed) rpLoad(); return ''; }
  const month = rpMonth();
  rpRefreshOverview();
  return `<section class="mpanel" id="rp-overview" aria-labelledby="rp-activity-title">
    <div class="shead"><h3 id="rp-activity-title">${esc(rc('overview_title'))}</h3></div>
    <p><label>${esc(rc('overview_month'))} <input type="month" required min="0001-01" max="9999-12" id="rp-overview-month" value="${esc(month)}"></label>
      <button class="btn small" data-tab="report" data-rp-overview>${esc(rc('link'))}</button></p>
    <div id="rp-activity-groups">${rpActivityHtml()}</div></section>`;
}

document.addEventListener('toggle', e => {
  const key = e.target.dataset?.rpActivity;
  if (key && e.target.isConnected) (RS.activityOpen ||= {})[key] = e.target.open;
}, true);
window.addEventListener('focus', () => rpRefreshOverview(true));
document.addEventListener('jf-tracker-changed', () => rpRefreshOverview(true));

document.addEventListener('change', e => {
  if (e.target.id !== 'rp-overview-month' || !e.target.reportValidity() || !rpMonthRange(e.target.value)) return;
  RS.overviewMonth = e.target.value;
  try { sessionStorage.setItem('jf.follow_up_month', RS.overviewMonth); } catch (error) { jfWarn('remembering report month', error); }
  RS.activity = null;
  RS.activityError = false;
  rpActivityPaint();
  rpRefreshOverview();
});

document.addEventListener('click', e => {
  if (e.target.closest('[data-rp-activity-refresh]')) rpRefreshOverview(true);
  if (e.target.closest('[data-rp-activity-inbox]')) {
    const panel = document.querySelector('#mj-mail');
    panel?.scrollIntoView();
    const heading = panel?.querySelector('h3');
    if (heading) { heading.tabIndex = -1; heading.focus({preventScroll: true}); }
  }
});

document.addEventListener('click', e => {
  const entry = e.target.closest('[data-tab="report"]');
  if (!entry || st.tab === 'report') return;
  RS.dateEdit = null;
  RS.dateReview = false;
  if (entry.hasAttribute('data-rp-overview')) {
    const month = document.querySelector('#rp-overview-month');
    if (!month.reportValidity()) { e.stopImmediatePropagation(); return; }
    RS.over = rpMonthRange(month.value);
    if (!RS.over) { e.stopImmediatePropagation(); return; }
    RS.dateReview = entry.hasAttribute('data-rp-undated');
    RS.overview = true;
  } else if (RS.overview) {
    RS.over = null;
    RS.overview = false;
  }
  RS.prev = null;
  if (RS.list) rpPreview(false).then(() => {
    if (RS.dateReview) {
      const heading = document.querySelector('#rp-undated-title');
      if (heading) { heading.tabIndex = -1; heading.focus(); }
    }
  });
});

document.addEventListener('submit', async e => {
  if (e.target.id !== 'rp-date-form') return;
  e.preventDefault();
  const edit = RS.dateEdit;
  if (!edit || edit.busy) return;
  edit.day = e.target.elements.day.value;
  edit.busy = true;
  rpPaint();
  try {
    const result = await window.JF_CTL.post('/api/setup/tracker/application_date',
                                          {job_key: edit.key, expected: null, date: edit.day});
    if (RS.dateEdit !== edit) return;
    if (result && (result.ok || ['date_conflict', 'not_found'].includes(result.code))) {
      RS.dateEdit = null;
      if (!result.ok) RS.msg = rc('undated_conflict');
      RS.activity = null;
      await rpPreview(false);
      rpFocusDateRow(edit.key);
      return;
    }
    edit.error = rc(result?.code === 'date_bad' ? 'undated_invalid' : 'error_save');
  } catch (error) {
    jfWarn(String(error && error.message), error);
    edit.error = rc('error_save');
  } finally {
    if (RS.dateEdit === edit) {
      edit.busy = false;
      rpPaint();
      document.querySelector('#rp-date-form input')?.focus();
    }
  }
});

function rpInField() {                  // R67-11: a late redraw of the whole form must never swallow a box the person is typing in (it put the day back to 1 and dropped focus)
  const el = document.activeElement; return !!(el && el.dataset && el.dataset.rpf && el.closest && el.closest('#rp-form') && ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName) && !['radio', 'checkbox'].includes(el.type));
}
function rpSave(fields, redraw, undoing) {         // every field saves as it is changed (D-22); a refusal puts the old value back and says why
  const r = rpCur(); if (!r) return;
  const before = {}; for (const k of Object.keys(fields)) before[k] = JSON.parse(JSON.stringify(r[k] === undefined ? null : r[k]));      // S32.10: what Undo (or Ctrl+Z) puts back
  rpPost('update', {id: r.id, fields}).then(a => {
    if (rpTake(a)) { RS.msg = rc('saved', {time: new Date().toLocaleTimeString('en-GB', {hour: '2-digit', minute: '2-digit'})}); RS.undo = null; RS.skipUndo = null; RS.fieldErr = null; RS.fieldUndo = undoing ? null : {id: r.id, before}; return rpPreview(true).then(() => { if (redraw && !rpInField()) render(); else rpPaint(); if (RS.focusDay) { RS.focusDay = false; const d = document.querySelector('[data-rpf="dueday"]'); if (d) { d.focus(); d.select(); } } }); }
    if (a && a.field) { RS.fieldErr = {field: a.field, text: a.message}; RS.msg = ''; render(); return; }
    RS.msg = a && a.message ? a.message : rc('error_save'); render();
  }).catch(e => { jfWarn(String(e && e.message), e); RS.msg = rc('error_save'); render(); });
}
function rpAct(route, body) {            // other activity I added (E19): add, edit; a refusal says why and keeps what was typed
  rpPost(route, body).then(a => { if (rpTake(a)) { RS.msg = rc('saved', {time: new Date().toLocaleTimeString('en-GB', {hour: '2-digit', minute: '2-digit'})}); RS.undo = null; return rpPreview(true); } RS.msg = a.message; }).then(() => render());
}
function rpDownload(name, b64) {
  const bin = atob(b64), bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([bytes], {type: RS_MIME[name.split('.').pop()] || 'application/octet-stream'}));
  a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}
function rpMake(id, fmt, period) {
  if (RS.busy) return;
  RS.busy = true; RS.text = null; rpPaint();
  rpPost('make', {id, format: fmt, period: period || RS.over || undefined}).then(a => {
    RS.fallback = !!(a && a.button === 'text');
    if (!a || a.ok === false) { RS.msg = a && a.message ? a.message : rc('error_save'); if (a && a.field) { RS.fieldErr = {field: a.field, text: a.message}; RS.msg = ''; } return; }
    RS.msg = a.message;
    if (a.text != null) {
      return navigator.clipboard.writeText(a.text).catch(e => { jfWarn(String(e && e.message), e); RS.text = a.text; RS.msg = ''; });
    }
    if (a.b64) { rpDownload(a.file_name, a.b64); RS.msg = [a.message, rc('download_where')].filter(Boolean).join(' '); }
  }).catch(e => { jfWarn(String(e && e.message), e); RS.msg = rc('error_save'); })
    .finally(() => { RS.busy = false; rpPost('list').then(rpTake).then(() => { render(); const t = document.getElementById('rp-text'); if (t) { t.focus(); t.select(); } }); });
}

document.addEventListener('click', e => {
  const b = e.target.closest('[data-rp]'); if (!b || !RS.list) return;
  const act = b.dataset.rp, r = rpCur();
  if (act === 'date-review') {
    RS.dateReview = true;
    rpPaint();
    document.querySelector('[data-rp="date-edit"]')?.focus();
  } else if (act === 'date-edit' && !RS.dateEdit?.busy) {
    RS.dateEdit = {key: b.dataset.key, day: ''};
    rpPaint();
    document.querySelector('#rp-date-form input')?.focus();
  } else if (act === 'date-cancel' && !RS.dateEdit?.busy) {
    const key = RS.dateEdit.key;
    RS.dateEdit = null;
    rpPaint();
    rpFocusDateRow(key);
  }
  else if (act === 'skip') rpPost('skip', {id: b.dataset.id}).then(a => { if (rpTake(a)) { RS.skipUndo = {id: b.dataset.id}; RS.fieldUndo = null; RS.msg = tr('report.skip.done', {date: niceDate(a.until)}); return rpPreview(true); } RS.msg = a.message; }).then(() => render());
  else if (act === 'unskip' && RS.skipUndo) { const id = RS.skipUndo.id; RS.skipUndo = null; rpPost('unskip', {id}).then(a => { RS.msg = ''; if (rpTake(a)) return rpPreview(true); RS.msg = a.message; }).then(() => render()); }
  else if (act === 'open') { const m = (RS.all && RS.past ? RS.past : RS.list.past)[+b.dataset.i]; if (m) rpPost('open_past', {made_at: m.made_at, file_name: m.file_name}).then(a => { RS.msg = a && a.ok === false ? a.message : ''; rpPaint(); }); }
  else if (act === 'select') { RS.sel = b.dataset.id; RS.fieldErr = null; RS.dateEdit = null; if (!RS.overview) RS.over = null; RS.text = null; RS.msg = ''; rpPreview(true).then(() => render()); }
  else if (act === 'add') rpPost('add').then(a => { if (rpTake(a)) { RS.sel = a.selected; if (!RS.overview) RS.over = null; RS.msg = ''; return rpPreview(true); } RS.msg = a.message; }).then(() => render());
  else if (act === 'delete' && r) rpPost('delete', {id: r.id}).then(a => { if (!rpTake(a)) { RS.msg = a.message; return; } RS.sel = (a.reports[0] || {}).id || ''; RS.msg = rc('deleted', {name: a.deleted}); RS.undo = {trash_id: a.trash_id}; return rpPreview(true); }).then(() => render());
  else if (act === 'undo' && RS.undo) rpPost('restore', {trash_id: RS.undo.trash_id}).then(a => { RS.undo = null; if (rpTake(a)) { RS.sel = a.selected; RS.msg = ''; return rpPreview(true); } RS.msg = a.message; }).then(() => render());
  else if (act === 'make' && r) rpMake(r.id, b.dataset.fmt);
  else if (act === 'usecols' && r) { const sg = (RS.list.suggestions || []).find(x => x.id === r.recipient_from_pack); if (sg && sg.columns) rpSave({columns: sg.columns, column_names: sg.column_names || {}}, true); }
  else if (act === 'actadd') { const t = document.querySelector('[data-rpf="actnew-text"]'), d = document.querySelector('[data-rpf="actnew-date"]'); rpAct('activity_add', {text: t.value, date: d.value}); }
  else if (act === 'actdel') { rpPost('activity_remove', {id: b.dataset.id}).then(a => { if (rpTake(a)) { RS.undo = {trash_id: a.trash_id}; RS.msg = rc('other_removed'); return rpPreview(true); } RS.msg = a.message; }).then(() => render()); }
  else if (act === 'fundo' && RS.fieldUndo && r && r.id === RS.fieldUndo.id) { const u = RS.fieldUndo; RS.fieldUndo = null; rpSave(u.before, true, true); }
  else if (act === 'astext' && r) { RS.fallback = false; rpMake(r.id, 'text'); }
  else if (act === 'all') rpPost('past').then(a => { RS.all = true; RS.past = a.past; rpPaint(); });
  else if (act === 'again') {
    const m = (RS.all && RS.past ? RS.past : RS.list.past)[+b.dataset.i];
    if (m) rpMake(m.report_id, b.dataset.fmt, {from: m.from, to: m.to});
  }
});
document.addEventListener('click', e => {            // S32.19: the bell row's two buttons
  const s = e.target.closest('[data-bellskip]'), d = e.target.closest('[data-bellday]');
  if (s) rpPost('skip', {id: s.dataset.bellskip}).then(a => {
    if (!a || a.ok === false) { toast(a && a.message ? a.message : rc('error_save'), null); return; }
    toast(tr('report.skip.done', {date: niceDate(a.until)}), () => rpPost('unskip', {id: s.dataset.bellskip}).then(() => reportBellRefresh(() => drawBell())));
    reportBellRefresh(() => drawBell());
  });
  if (d) { RS.sel = d.dataset.bellday; RS.list = null; setTimeout(() => { const f = document.querySelector('[data-rpf="due"]'); if (f) f.focus(); }, 700); }       // the button also carries data-tab="report", which opens the screen
});
document.addEventListener('keydown', e => {            // S32.10: Ctrl+Z outside a text box takes back the last change; inside one it is the box's own undo
  if (!((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') || !RS.fieldUndo || !RS.list || document.getElementById('rp-form') === null) return;
  const t = e.target || {}; if (['INPUT', 'TEXTAREA'].includes(t.tagName) && !['checkbox', 'radio'].includes(t.type) || t.isContentEditable) return;
  const r = rpCur(); if (!r || r.id !== RS.fieldUndo.id) return;
  e.preventDefault(); const u = RS.fieldUndo; RS.fieldUndo = null; rpSave(u.before, true, true);
});
document.addEventListener('change', e => {
  const f = e.target.closest('[data-rpf]'); if (!f || !RS.list || document.getElementById('rp-form') === null) return;
  const r = rpCur(), k = f.dataset.rpf; if (!r) return;
  if (k === 'for') rpSave({for: f.value, recipient: f.value === 'me' ? '' : r.recipient}, true);
  else if (k === 'recipient') { const sg = (RS.list.suggestions || []).find(x => x.name === f.value.trim()); rpSave({recipient: f.value.trim(), recipient_from_pack: sg ? sg.id : null}, true); }
  else if (k === 'name') rpSave({name: f.value.trim()});
  else if (k === 'include') rpSave({include: [...document.querySelectorAll('[data-rpf="include"]')].filter(x => x.checked).map(x => x.value)}, true);
  else if (k === 'actedit') { const row = [...document.querySelectorAll('[data-rpf="actedit"]')].filter(x => x.dataset.id === f.dataset.id); rpAct('activity_update', {id: f.dataset.id, date: row.find(x => x.dataset.part === 'date').value, text: row.find(x => x.dataset.part === 'text').value}); }
  else if (k === 'format') rpSave({format: f.value}, true);
  else if (k === 'due') { RS.focusDay = f.value === 'month_day'; rpSave({due: f.value === 'none' ? null : {kind: f.value, value: f.value === 'month_day' ? (parseInt((document.querySelector('[data-rpf="dueday"]') || {}).value, 10) || 1) : parseInt(document.querySelector('[data-rpf="dueweek"]').value, 10)}}, true); }
  else if (k === 'dueday') rpSave({due: {kind: 'month_day', value: parseInt(f.value, 10)}});
  else if (k === 'dueweek') rpSave({due: {kind: 'week_day', value: parseInt(f.value, 10)}});
  else if (k === 'remind-days' || k === 'remind-time') {         // empty days clears the reminder; the time is kept when only the days change
    const d = (document.querySelector('[data-rpf="remind-days"]') || {}).value, t = (document.querySelector('[data-rpf="remind-time"]') || {}).value || '';
    rpSave({remind: d === '' ? null : {days: parseInt(d, 10), time: t}}, true);
  }
  else if (k === 'period') rpSave({period: f.value}, true);
  else if (k === 'pfrom' || k === 'pto') rpSave({period_dates: {from: document.querySelector('[data-rpf="pfrom"]').value, to: document.querySelector('[data-rpf="pto"]').value}});
  else if (k === 'column') rpSave({columns: [...document.querySelectorAll('[data-rpf="column"]')].filter(x => x.checked).map(x => x.value)}, true);
  else if (k === 'colname') { const n = {...(r.column_names || {})}; if (f.value.trim()) n[f.dataset.col] = f.value.trim(); else delete n[f.dataset.col]; rpSave({column_names: n}); }
  else if (k === 'over-from' || k === 'over-to') {          // this time only: the report's own period is not changed
    RS.over = {from: document.querySelector('[data-rpf="over-from"]').value, to: document.querySelector('[data-rpf="over-to"]').value};
    if (RS.over.from && RS.over.to) rpPreview(false); else RS.over = null;
  }
});
document.addEventListener('jf-language', () => { RS.list = null; RS.copy = null; });      // the words come with the list: the next draw asks again in the new language
