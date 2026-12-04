// BM.1 / S68 Follow up screens: the Board view of All applications, To do (#/follow-up/tasks), People (#/employers/recruiters?view=people) and
// Interview questions (#/follow-up/questions). Loaded before page.js, which draws them (st.tab 'tasks', 'people', 'questions'; the board inside 3 Follow up).
// Every word comes from packs/follow_copy.json (the tracker/copy route); this file holds none of its own. Nothing is sent anywhere (D-09/D-16): every
// call is to this PC, and each change is saved by its route as it is made, with an Undo in the message.
const FB = {copy: null, board: null, tasks: null, people: null, questions: null, loading: false, failed: false, view: 'table', msg: '', theme: '', kind: '',
  person: '', add: false, addp: false, menu: '', iv: '', all: {}, fin: false, over: null, err: '', draft: {}, details: false};
try { if (localStorage.getItem('jf-follow-view') === 'board') FB.view = 'board'; } catch (e) { /* a private window: the table */ }
// C13-M3: before the words arrive nothing is drawn; a word the pack lacks shows its key (as tr does), so a gap is seen
const fbc = (k, o) => String(!FB.copy ? '' : FB.copy[k] == null ? k : FB.copy[k]).replace(/\{(\w+)\}/g, (_, n) => (o && o[n] != null ? o[n] : ''));
const fbPost = (route, body) => window.JF_CTL.post('/api/setup/tracker/' + route, Object.assign({today: ymd(new Date())}, body || {}));
const FB_COLS = ['applied', 'screening', 'interviewing', 'offer'];
const FB_FIN = ['accepted', 'declined_by_me', 'rejected', 'withdrawn', 'closed_no_reply', 'job_closed'];
const FB_MOVES = {applied: ['screening', 'interviewing', 'offer', 'rejected', 'withdrawn', 'declined_by_me', 'closed_no_reply'], screening: ['interviewing', 'offer', 'rejected', 'withdrawn', 'declined_by_me', 'closed_no_reply'],
  interviewing: ['next_round', 'offer', 'rejected', 'withdrawn', 'declined_by_me', 'closed_no_reply'], offer: ['accepted', 'declined_by_me', 'rejected', 'withdrawn', 'closed_no_reply']};      // every way the table's stage select can end an application (WALKER2 low)
const FB_MV = {screening: 'mv_screening', interviewing: 'mv_interview', next_round: 'mv_next_round', offer: 'mv_offer', accepted: 'mv_accepted', rejected: 'mv_rejected', withdrawn: 'mv_withdrawn', declined_by_me: 'mv_declined', closed_no_reply: 'mv_closed'};
const FB_ERR = {text_empty: 'err_text_empty', text_long: 'err_text_long', date_past: 'err_date_past', date_bad: 'err_date_bad', app_needed: 'err_app_needed',
  name_empty: 'err_name', note_long: 'err_note', date_order: 'err_date_order'};
const fbTab = () => (['tasks', 'people', 'questions', 'prepare', 'application'].includes(st.tab) ? st.tab : '');
const fbHash = {tasks: '#/follow-up/tasks', questions: '#/follow-up/questions', people: '#/employers/recruiters?view=people'};
const fbHashOf = tab => (tab === 'application' && FB.app ? '#/application/' + encodeURIComponent(FB.app.key) : tab === 'prepare' && FB.prep ? '#/application/' + encodeURIComponent(FB.prep.key) + '/prepare' + (FB.prep.iv ? '?interview=' + encodeURIComponent(FB.prep.iv) : '') : fbHash[tab] || '');
function fbFromHash(h) {                  // the tab an address names ('' when it names none of ours); the Prepare address carries the application and the interview
  const am = /^#\/application\/([^/?]+)$/.exec(h);
  if (am) { const k = decodeURIComponent(am[1]); if (!FB.app || FB.app.key !== k) FB.app = {key: k, data: null, loading: false, move: '', set: false}; return 'application'; }
  const m = /^#\/application\/([^/?]+)\/prepare(?:\?interview=([^&]*))?/.exec(h);
  if (m) { const k = decodeURIComponent(m[1]); if (!FB.prep || FB.prep.key !== k) { FB.prep = {key: k, iv: m[2] ? decodeURIComponent(m[2]) : '', focus: ''}; FB.pdata = null; } return 'prepare'; }
  if (String(h).startsWith(fbHash.people)) return 'people';
  return {[fbHash.tasks]: 'tasks', [fbHash.questions]: 'questions'}[String(h).split('&')[0]] || '';
}
const FB_HEAD = /^(additional information|about (you|us|the (role|job))|requirements?|responsibilities|qualifications|skills|what we offer|benefits|the role|job (summary|description))\s*:?$/i, FB_NICE = /\b(advantage|desirable|preferred|a plus|nice to have|bonus|beneficial)\b/i;
const fbReqsOf = k => { const j = fbJob(k); return j.requirements ? reqLines(j.requirements).split('\n').filter(t => t && !FB_HEAD.test(t.trim())).map(text => ({text, must: !FB_NICE.test(text)})) : []; };   // headings are not requirements; an advantage is not a must-have (R62-3)
const fbReqsAll = () => Object.fromEntries((D.jobs || []).filter(j => j.requirements).map(j => [j.key, fbReqsOf(j.key)]));
const fbJob = k => (D.jobs || []).find(j => j.key === k) || {};
const fbName = k => fbJob(k).title || fbc('card_gone');   // R137-21: a job that is not in the results is never named by its key
const fbTitle = k => { const j = fbJob(k); return j.title ? fbc('task_for', {role: j.title, employer: j.employer || ''}) : fbc('card_gone'); };
const fbLive = () => FB.board ? FB.board.columns.filter(c => FB_COLS.includes(c.state)).flatMap(c => c.items) : [];
const FB_KINDS = ['video', 'phone', 'on_site', 'assessment_centre'];
const fbKindHtml = () => `<label>${esc(fbc('iv_kind'))} <select data-fbf="kind">${FB_KINDS.map(k => `<option value="${k}">${esc(fbc('prep_kind_' + k))}</option>`).join('')}</select></label>`;   // the kind is shown and chosen, never assumed
const fbWhen = d => niceDate(String(d || '').slice(0, 10));
const fbRelative = date => {
  const days = (Date.parse(date) - Date.parse(today)) / 86400000;
  return Number.isFinite(days) ? new Intl.RelativeTimeFormat(document.documentElement?.lang || 'en-GB', {numeric: 'auto'}).format(days, 'day') : '';
};
const fbFollowWhen = date => [fbRelative(date), niceDate(date)].filter(Boolean).join(' · ');

function fbLoad(force) {                  // the words, then the board, the tasks, the people and the questions: all on this PC, one pass
  if (!window.JF_CTL || FB.loading || (FB.copy && !force)) return;
  FB.loading = true; FB.failed = false;
  // the old marks are imported first: asked for together, the board could be read before the import had finished and show nothing on first open
  const get = () => fbPost('import').then(() => Promise.all([fbPost('board', {requirements: fbReqsAll()}), fbPost('task_list'), fbPost('people'), fbPost('questions', {theme: FB.theme})])).then(([b, t, p, q]) => {
    if (![b, t, p, q].every(x => x && x.ok)) throw new Error('follow up data');
    FB.board = b; FB.tasks = t; FB.people = p; FB.questions = q;
    fbMendScreening(b);
  });
  (FB.copy ? Promise.resolve() : fbPost('copy').then(c => { if (!c || !c.ok) throw new Error('follow up words'); FB.copy = c.copy; })).then(get)
    .catch(e => { jfWarn(String(e && e.message), e); FB.failed = true; }).finally(() => { FB.loading = false; render(); });
}
const fbReload = () => { FB.loading = false; if (FB.app) FB.app.data = null; fbLoad(true); };
const fbWait = () => (FB.copy && FB.board ? '' : `<p class="when">${esc(FB.failed ? fbc('load_failed') : fbc('loading'))}</p>`);
function fbSay(text, undo) { FB.msg = text; if (typeof toast === 'function') toast(text, undo || null); }
function fbSyncMark(key, label) {         // the table still reads the old stage word: keep it the same when the old list has one for the stage
  if (!label || !marks[key]) return false;
  marks[key].stage = label; marks[key].t = decisionTime(marks[key]); save();
  return true;
}
function fbReloadStage(key, label) {
  if (!fbSyncMark(key, label)) return fbReload();
  // The Board imports marks before reading the tracker. Wait for the new stage so that import cannot restore the old one.
  return syncMarksNow().then(saved => { if (saved && saved.ok) fbReload(); else fbRefuse(saved); });
}
function fbMendScreening(b) {             // (a mark with stage_at was set by the person in the table: left as they chose it) an application moved to Screening before the old list had the word kept its mark at Applied: the table and Statistics said Applied
  const col = ((b && b.columns) || []).find(c => c.state === 'screening');
  for (const it of (col && col.items) || []) if (marks[it.job_key] && !marks[it.job_key].stage_at && stageOf(marks[it.job_key]) === ST.applied) fbSyncMark(it.job_key, ST.screening);
}
function fbRefuse(a, field) {             // a refusal says what was wrong in the person's words; what they typed stays
  FB.err = fbc(FB_ERR[a && a.code] || 'err_save'); FB.field = field || ''; render();
  setTimeout(() => { const el = document.querySelector('[data-fbf="' + (FB.field || '') + '"]'); if (el) el.focus(); }, 0);
}

// ---- 3 Follow up: the status line, a row's actions, a date in words ----
const fbPl = (n, one, many) => fbc(n === 1 ? one : many, {n});
// c = {due, interviews, mail, tasks, next: {date, title, employer} or null, any}: -> {text, next, act} (act: which part to show, or '')
function fbStatus(c) {
  const parts = [c.due ? fbPl(c.due, 'st_due_one', 'st_due') : '', c.interviews ? fbPl(c.interviews, 'st_iv_one', 'st_iv') : '',
    c.tasks ? fbPl(c.tasks, 'status_tasks_one', 'status_tasks') : '', c.mail ? fbPl(c.mail, 'st_mail_one', 'st_mail') : ''].filter(Boolean);
  if (parts.length) return {text: parts.join(fbc('st_sep')), next: c.due ? fbc('st_next_due') : c.mail ? fbc('st_next_mail') : '', act: c.due ? 'due' : c.mail ? 'mail' : ''};
  if (c.next) return {text: fbc('st_none'), next: fbc(c.next.employer ? 'st_next_date' : 'st_next_date_alone', {date: fbFollowWhen(c.next.date), title: c.next.title, employer: c.next.employer}), act: ''};
  return {text: fbc(c.any === false ? 'st_new' : 'st_none'), next: '', act: ''};
}
function fbStatusHtml(c) {
  const s = fbStatus(c);
  const dueTarget = FB.view === 'board' && FB.board?.total ? 'fb-board' : 'mj-cards';
  return `<p class="fbstatus" id="fb-status"><b>${esc(s.text)}</b> ${esc(s.next)}${s.act ? ` <button class="btn small" data-jump="${s.act === 'due' ? dueTarget : 'mj-mail'}">${esc(fbc(s.act === 'due' ? 'st_go_due' : 'st_go_mail'))}</button>` : ''}</p>`;
}
// a date is written in words (26 Nov 2026, never 11/26/2026), with the browser's picker laid over it
const fbDt = (attrs, value, label, empty, cls, relative = false) => {
  const when = relative && value ? fbRelative(value) : '';
  const exact = value ? `<time${when ? ' class="when"' : ''} datetime="${esc(value)}">${esc(niceDate(value))}</time>` : esc(empty);
  return `<label class="dt${value ? '' : ' empty'}${cls ? ' ' + cls : ''}"><span class="dtl">${esc(label)}</span><span class="dtv">${when ? esc(when) : ''}${exact}</span><input type="date" ${attrs} value="${esc(value || '')}" aria-label="${esc(label)}"></label>`;
};
const fbRowDates = (m, due) => fbDt('data-track="applied_at"', m.applied_at, fbc('dt_applied'), fbc('dt_set')) + ' ' + fbDt('data-track="follow_up"', m.follow_up, fbc('dt_follow'), fbc('dt_set'), due ? 'fudue' : '', true);
// one main action on a row (Followed up), the rest behind More with a sentence each
function fbRowActions(k, m, asking) {
  const e = esc(k), closed = CLOSED_STAGE.test(stageOf(m));
  const item = (btn, help) => `<div class="rowitem">${btn}<span class="when">${esc(fbc(help))}</span></div>`;
  return (m.follow_up && !asking ? `<button class="btn small ok" data-fudone="${e}">${ICON.done}${esc(fbc('row_done'))}</button>` : '')
    + `<button class="btn ghost small" data-fb="appopen" data-k="${e}" title="${esc(fbc('row_open_help'))}">${esc(fbc('row_open'))}</button>`
    + `<details class="rowmore"><summary class="btn ghost small">${esc(fbc('row_more'))}</summary><div class="rowmenu">`
    + (m.follow_up && !asking ? item(`<button class="btn ghost small" data-fudismiss="${e}">${esc(fbc('row_dismiss'))}</button>`, 'row_dismiss_help') : '')
    + (closed ? item(`<button class="btn ghost small" data-apstage="${e}" data-to="${ST.applied}">${esc(fbc('row_reopen'))}</button>`, 'row_reopen_help')
      : item(`<button class="btn ghost small" data-apstage="${e}" data-to="${ST.withdrawn}">${esc(fbc('row_withdraw'))}</button>`, 'row_withdraw_help'))
    + item(`<button class="btn ghost small" data-apremove="${e}">${esc(fbc('row_remove'))}</button>`, 'row_remove_help') + '</div></details>';
}

// ---- 3 Follow up: the switch, the links and the Board ----
function followNav() {
  if (!window.JF_CTL) return '';
  if (!FB.copy && !FB.loading && !FB.failed) fbLoad();
  if (!FB.copy || !FB.board) return '';
  const n = FB.tasks.count, due = n.due;
  return `<section class="fbnav" id="fb-nav">${accHtml()}<div class="fbhead"><span class="seg" role="group" aria-label="${esc(fbc('view_label'))}" title="${esc(fbc('view_help'))}">
    ${['table', 'board'].map(v => `<button class="btn small${FB.view === v ? ' on' : ''}" data-fb="view" data-v="${v}" aria-pressed="${FB.view === v}">${esc(fbc('view_' + v))}</button>`).join('')}</span>
    <span class="fbmore">${esc(fbc('also_label'))} <a data-tab="tasks">${esc(n.open ? fbc('link_todo', {n: n.open}) : fbc('link_todo_plain'))}</a> · <a data-tab="people">${esc(fbc('link_people_plain'))}</a> · <a data-tab="questions">${esc(fbc('link_questions'))}</a></span>
    ${due ? `<span class="chip bad">${esc(due === 1 ? fbc('status_tasks_one') : fbc('status_tasks', {n: due}))}</span>` : ''}</div></section>`;
}
const fbSoon = c => [c.next_interview?.at, c.next_follow_up?.due].filter(Boolean).sort()[0] || '9999';
function fbCard(c) {
  const j = fbJob(c.job_key), nx = c.next_interview, fu = c.next_follow_up;
  const chips = [];
  if (nx) chips.push(`<span class="chip on">${esc(fbc('chip_interview', {date: fbWhen(nx.at)}))}</span>`);
  if (fu) chips.push(`<span class="chip${fu.due <= today ? ' bad' : ''}">${esc(fbc(fu.due <= today ? 'chip_follow_due' : 'chip_follow', {date: fbFollowWhen(fu.due)}))}</span>`);
  const ivId = (nx || {}).id || '';
  if (c.ready) chips.push(`<button class="chip" data-fb="prep" data-k="${esc(c.job_key)}" data-iv="${esc(ivId)}" data-first="${esc(c.ready.first_missing || '')}" title="${esc(fbc('ready_why'))}">${esc(fbc('ready', {a: c.ready.have, b: c.ready.total}))}</button>`);
  if (c.tasks) chips.push(`<span class="chip">${esc(c.tasks === 1 ? fbc('chip_tasks_one') : fbc('chip_tasks', {n: c.tasks}))}</span>`);
  if (c.people) chips.push(`<span class="chip">${esc(c.people === 1 ? fbc('chip_people_one') : fbc('chip_people', {n: c.people}))}</span>`);
  const title = esc(fbName(c.job_key));
  const moves = FB_MOVES[c.state] || [];
  const menu = FB.menu === c.job_key ? `<div class="fbmenu" role="menu" aria-label="${esc(fbc('move'))}">${moves.map(m => `<button role="menuitem" class="btn small" data-fb="move" data-k="${esc(c.job_key)}" data-to="${m}">${esc(fbc(FB_MV[m]))}</button>`).join('')}
    <a data-jumpto="mj-cards" data-tab="mine" data-fb="table">${esc(fbc('move_page'))}</a></div>` : '';
  const form = FB.iv === c.job_key ? `<form class="fbiv" data-fb="ivform" data-k="${esc(c.job_key)}"><label>${esc(fbc('iv_at'))} <input type="datetime-local" data-fbf="iv-at"></label> ${fbKindHtml()}
    <button class="btn small primary" type="submit">${esc(fbc('iv_add'))}</button> <button class="btn small ghost" type="button" data-fb="ivcancel">${esc(fbc('cancel'))}</button>
    ${FB.err && FB.field === 'iv-at' ? `<p class="when" role="alert">${esc(FB.err)}</p>` : ''}</form>` : '';
  return `<li class="fbcard" tabindex="0" data-fbcard="${esc(c.job_key)}"><h4>${j.url ? `<a href="${esc(j.url)}" target="_blank" rel="noopener" title="${esc(fbc('open_job'))}">${title}</a>` : title}</h4>
    <span class="when">${esc(j.employer || '')}${c.state === 'interviewing' && c.round ? ' · ' + esc(fbc('chip_round', {r: c.round})) : ''}</span>
    <div class="fbchips">${chips.join('')}</div>
    <button class="btn small ghost" data-fb="appopen" data-k="${esc(c.job_key)}">${esc(fbc('app_open'))}</button>
    ${nx ? `<button class="btn small" data-fb="prep" data-k="${esc(c.job_key)}" data-iv="${esc(ivId)}" data-first="">${esc(fbc('prep'))}</button>` : ''}
    ${moves.length ? `<button class="btn small" data-fb="menu" data-k="${esc(c.job_key)}" aria-haspopup="menu" aria-expanded="${FB.menu === c.job_key}">${esc(fbc('move'))} ▾</button>` : ''}${menu}${form}</li>`;
}
function boardHtml() {
  const by = {}; for (const c of FB.board.columns) by[c.state] = c.items;
  if (!FB.board.total) return `<section class="mpanel"><p class="when">${esc(fbc('board_none'))}</p></section>`;
  const cols = FB_COLS.map(s => {
    const items = (by[s] || []).slice().sort((a, b) => fbSoon(a).localeCompare(fbSoon(b)) || String(fbJob(a.job_key).employer || '').localeCompare(String(fbJob(b.job_key).employer || '')));
    const shown = FB.all[s] ? items : items.slice(0, 7), name = fbc('col_' + s);
    return `<div class="fbcol" role="group" aria-label="${esc(fbc('board_count', {stage: name, n: items.length}))}"><h3>${esc(name)} <span class="when">${items.length}</span></h3>
      ${items.length ? `<ul>${shown.map(fbCard).join('')}</ul>` : `<p class="when">${esc(fbc('board_empty', {stage: name}))}</p>`}
      ${items.length > 7 ? `<button class="btn small ghost" data-fb="all" data-s="${s}">${esc(FB.all[s] ? fbc('board_less') : fbc('board_more', {n: items.length}))}</button>` : ''}</div>`;
  }).join('');
  const fin = FB_FIN.flatMap(s => by[s] || []);
  const last = `<div class="fbcol" role="group" aria-label="${esc(fbc('board_count', {stage: fbc('col_finished'), n: fin.length}))}"><h3>${esc(fbc('col_finished'))} <span class="when">${fin.length}</span></h3>
    <p class="when">${esc(fbc('board_finished_note'))}</p>${fin.length ? `<button class="btn small" data-fb="fin">${esc(FB.fin ? fbc('board_hide_finished') : fbc('board_show_finished'))}</button>` : ''}
    ${FB.fin ? `<ul>${fin.map(c => `<li class="fbcard"><h4>${esc(fbName(c.job_key))}</h4><span class="when">${esc(fbJob(c.job_key).employer || '')} · ${esc(c.label)}</span></li>`).join('')}</ul>` : ''}</div>`;
  return `<section class="mpanel"><div class="fbboard" id="fb-board">${cols}${last}</div><p class="when" id="fb-msg" role="status" aria-live="polite">${esc(FB.msg)}</p></section>`;
}
function fbMove(key, to) {
  FB.menu = '';
  if (to === 'interviewing' || to === 'next_round') { FB.iv = key; FB.err = ''; render(); return; }       // the stage changes only when the interview is added
  fbPost('move', {job_key: key, state: to}).then(a => {
    if (!a || !a.ok) throw new Error('move');
    if (to === 'accepted') fbAccept(key);
    fbSay(fbc('moved', {label: fbc(FB_MV[to] || 'mv_' + to)}) + (a.stopped ? ' · ' + fbc('stopped') : ''), () => fbPost('move_undo', {job_key: key}).then(u => fbReloadStage(key, u && u.ok ? u.mark_stage : null)));
    return fbReloadStage(key, a.mark_stage);
  }).catch(e => { jfWarn(String(e && e.message), e); FB.msg = fbc('err_save'); render(); });
}
function fbInterview(key, at, kind) {
  if (!at) { FB.err = fbc('err_date_empty'); FB.field = 'iv-at'; return render(); }
  const app = fbLive().find(c => c.job_key === key);
  fbPost('interview_set', {job_key: key, at, kind: kind || undefined, round: app && app.state === 'interviewing' ? (app.round || 1) + 1 : undefined}).then(a => {
    if (!a || !a.ok) return fbRefuse(a, 'iv-at');
    FB.iv = ''; FB.err = '';
    fbSay(fbc('moved', {label: fbc('col_interviewing')}), () => fbPost('move_undo', {job_key: key}).then(u => fbReloadStage(key, u && u.ok ? u.mark_stage : null)));
    return fbReloadStage(key, a.mark_stage);
  });
}

// ---- To do ----
function tasksHtml() {
  const wait = fbWait(); if (wait) return `<section class="mpanel">${wait}</section>`;
  const g = FB.tasks.groups, all = ['overdue', 'week', 'later', 'none'].filter(k => g[k].length), live = fbLive(), d = FB.draft;
  const row = r => {
    const t = r.task, who = t.contact && (FB.people.people.find(p => p.id === t.contact) || {}).name;
    return `<li class="fbtask"><input type="text" value="${esc(t.text)}" maxlength="200" data-fb="tedit" data-id="${esc(t.id)}" aria-label="${esc(fbc('task_edit_label'))}">
      <span class="when">${[r.gone ? fbc('task_gone') : r.job_key ? fbTitle(r.job_key) : '', who ? who : ''].filter(Boolean).map(esc).join(' · ')}</span>
      <input type="date" value="${esc(t.due || '')}" data-fb="tdate" data-id="${esc(t.id)}" aria-label="${esc(fbc('tasks_date'))}">
      <button class="btn small" data-fb="tdone" data-id="${esc(t.id)}">${esc(fbc('task_done'))}</button>
      <button class="btn small ghost" data-fb="tremove" data-id="${esc(t.id)}">${esc(fbc('task_remove'))}</button></li>`;
  };
  const form = !FB.add ? '' : `<form class="fbform" data-fb="taskform"><label>${esc(fbc('tasks_text'))} <input type="text" maxlength="260" data-fbf="text" value="${esc(d.text || '')}"></label>
    <label>${esc(fbc('tasks_app'))} <select data-fbf="app"><option value="">${esc(fbc('tasks_app_pick'))}</option>${live.map(c => `<option value="${esc(c.job_key)}"${d.app === c.job_key ? ' selected' : ''}>${esc(fbTitle(c.job_key))}</option>`).join('')}</select></label>
    <label>${esc(fbc('tasks_date'))} <input type="date" min="${today}" data-fbf="due" value="${esc(d.due || '')}"></label>
    <label>${esc(fbc('tasks_person'))} <select data-fbf="contact"><option value="">${esc(fbc('tasks_person_none'))}</option>${FB.people.people.map(p => `<option value="${esc(p.id)}"${d.contact === p.id ? ' selected' : ''}>${esc(p.name)}</option>`).join('')}</select></label>
    <button class="btn small primary" type="submit">${esc(fbc('tasks_commit'))}</button> <button class="btn small ghost" type="button" data-fb="taskcancel">${esc(fbc('cancel'))}</button>
    ${FB.err ? `<p class="when" role="alert">${esc(FB.err)}</p>` : ''}</form>`;
  return `<section class="mpanel"><div class="shead"><h2>${esc(fbc('tasks_title'))}</h2><div class="mbtns"><a data-tab="mine">${esc(fbc('back'))}</a>
    <button class="btn primary small" data-fb="taskadd"${live.length ? '' : ' disabled'} title="${esc(live.length ? '' : fbc('tasks_none_open'))}">${esc(fbc('tasks_add'))}</button>${live.length ? '' : `<span class="when why-off">${esc(fbc('tasks_none_open'))}</span>`}</div></div>
    <p class="when">${esc(fbc('task_reminder'))}</p>${form}<p class="when" id="fb-msg" role="status" aria-live="polite">${esc(FB.msg)}</p>
    ${all.length ? all.map(k => `<h3>${esc(fbc('tasks_group_count', {group: fbc('tasks_group_' + k), n: g[k].length}))}</h3><ul class="fbtasks">${g[k].map(row).join('')}</ul>`).join('') : `<p class="empty"><b>${esc(fbc('tasks_empty'))}</b></p>`}</section>`;
}
function fbTaskAdd(form) {
  const d = FB.draft = {text: form.querySelector('[data-fbf=text]').value, app: form.querySelector('[data-fbf=app]').value, due: form.querySelector('[data-fbf=due]').value,
    contact: form.querySelector('[data-fbf=contact]').value};
  fbPost('task_add', {text: d.text, job_key: d.app, due: d.due || null, contact: d.contact || null}).then(a => {
    if (!a || !a.ok) return fbRefuse(a, a && a.code === 'app_needed' ? 'app' : a && a.code === 'date_past' ? 'due' : 'text');
    FB.add = false; FB.draft = {}; FB.err = '';
    fbSay(fbc(a.duplicate ? 'task_added_dup' : 'task_added', {text: a.task.text}), () => fbPost('task_remove', {id: a.task.id}).then(fbReload));
    fbReload();
  });
}
function fbTaskEdit(el, id) {             // saves on leaving the field: the text and the date together
  const row = el.closest('li'), text = row.querySelector('[data-fb=tedit]').value, due = row.querySelector('[data-fb=tdate]').value || null;
  fbPost('task_edit', {id, text, due}).then(a => { if (!a || !a.ok) { fbRefuse(a, ''); return fbReload(); } fbSay(fbc('task_saved', {text: a.task.text})); fbReload(); });
}

// ---- People ----
function fbLinkHtml(p) {                  // a person with no job can be linked here, so the short note (S80) can be reached
  const live = fbLive();
  if (!live.length) return `<p class="when">${esc(fbc('people_link_none'))}</p>`;
  return `<div class="fbform" role="group" aria-label="${esc(fbc('people_link_label'))}"><label>${esc(fbc('people_link_label'))} <select data-fbf="linkjob"><option value="">${esc(fbc('people_link_pick'))}</option>${live.map(c => `<option value="${esc(c.job_key)}">${esc(fbTitle(c.job_key))}</option>`).join('')}</select></label>
    <button class="btn small primary" data-fb="plink" data-id="${esc(p.id)}">${esc(fbc('people_link'))}</button></div>`;
}
function peopleHtml() {
  const wait = fbWait(); if (wait) return `<section class="mpanel">${wait}</section>`;
  const all = FB.people.people, kinds = ['all'].concat(FB.people.kinds), list = all.filter(p => !FB.kind || p.kind === FB.kind);
  const sel = all.find(p => p.id === FB.person);
  const row = p => `<button class="mrow${p.id === FB.person ? ' on' : ''}" data-fb="pick" data-id="${esc(p.id)}"><b>${esc(p.name)}</b> <span class="when">${esc(fbc('kind_' + p.kind))}${p.role ? ' · ' + esc(p.role) : ''}
    ${p.links.map(l => ' · ' + esc(fbTitle(l.job_key))).join('')}${p.last_interview ? ' · ' + esc(fbc('people_last', {date: fbWhen(p.last_interview)})) : ''}${p.unlinked ? ' · ' + esc(fbc('people_unlinked')) : ''}</span></button>`;
  const panel = !sel ? '' : ntShowing(sel) ? ntPanelHtml(sel) : `<section class="fbpanel"><h3>${esc(sel.name)}</h3><p class="when">${esc(fbc('kind_' + sel.kind))}${sel.role ? ' · ' + esc(sel.role) : ''}</p>
    ${sel.links.length ? `<h4>${esc(fbc('people_apps'))}</h4><ul>${sel.links.map(l => `<li>${esc(fbTitle(l.job_key))}${l.state === 'interviewing' && l.round ? ' · ' + esc(fbc('chip_round', {r: l.round})) : ''}</li>`).join('')}</ul>` : ''}
    ${sel.tasks ? `<p class="when">${esc(sel.tasks === 1 ? fbc('people_tasks_one') : fbc('people_tasks', {n: sel.tasks}))}</p>` : ''}
    <label>${esc(fbc('people_note'))}<textarea rows="4" maxlength="2000" data-fb="note" data-id="${esc(sel.id)}">${esc(sel.note || '')}</textarea></label>
    ${FB.err && FB.field === 'note' ? `<p class="when" role="alert">${esc(FB.err)}</p>` : ''}
    <details${FB.details ? ' open' : ''} data-fb="details"><summary>${esc(fbc('people_details'))}</summary><p>${esc(fbc('people_email'))}: ${esc(sel.email || '')}</p><p>${esc(fbc('people_linkedin'))}: ${esc(sel.linkedin_url || '')}</p></details>
    ${sel.links.length ? '' : fbLinkHtml(sel)}
    <div class="mbtns">${ntButtonHtml(sel)}${sel.links.length ? `<button class="btn small" data-fb="unlink" data-id="${esc(sel.id)}">${esc(fbc('people_remove'))}</button>` : ''}
    <button class="btn small ghost" data-fb="pdel" data-id="${esc(sel.id)}"${sel.unlinked ? '' : ` disabled title="${esc(fbc('people_delete_why'))}"`}>${esc(fbc('people_delete'))}</button>${sel.unlinked ? '' : `<span class="when why-off">${esc(fbc('people_delete_why'))}</span>`}</div></section>`;
  const form = !FB.addp ? '' : `<form class="fbform" data-fb="personform"><label>${esc(fbc('people_name'))} <input type="text" data-fbf="name"></label>
    <label>${esc(fbc('people_kind'))} <select data-fbf="kind">${FB.people.kinds.map(k => `<option value="${k}">${esc(fbc('kind_' + k))}</option>`).join('')}</select></label>
    <label>${esc(fbc('people_role'))} <input type="text" data-fbf="role"></label>
    <button class="btn small primary" type="submit">${esc(fbc('people_commit'))}</button> <button class="btn small ghost" type="button" data-fb="pcancel">${esc(fbc('cancel'))}</button>
    ${FB.err ? `<p class="when" role="alert">${esc(FB.err)}</p>` : ''}</form>`;
  return `<section class="mpanel"><div class="shead"><h2>${esc(fbc('people_title', {n: all.length}))}</h2><div class="mbtns"><a data-tab="mine">${esc(fbc('back'))}</a>
    <button class="btn primary small" data-fb="padd">${esc(fbc('people_add'))}</button></div></div>
    <div class="fbkinds" role="group">${kinds.map(k => `<button class="chip${(FB.kind || 'all') === k ? ' on' : ''}" data-fb="kind" data-kind="${k === 'all' ? '' : k}">${esc(fbc('kind_' + k))}</button>`).join('')}</div>
    ${form}<p class="when" id="fb-msg" role="status" aria-live="polite">${esc(FB.msg)}</p>
    <div class="fbpeople"><div class="mrows">${list.length ? list.map(row).join('') : `<p class="empty"><b>${esc(fbc(all.length ? 'people_none_kind' : 'people_empty'))}</b></p>`}</div>${panel}</div></section>`;
}
let fbNoteTimer = 0;
function fbNoteSave(el) {
  clearTimeout(fbNoteTimer);
  fbNoteTimer = setTimeout(() => fbPost('person_update', {id: el.dataset.id, note: el.value}).then(a => {
    if (!a || !a.ok) return fbRefuse(a, 'note');
    FB.err = ''; const p = FB.people.people.find(x => x.id === el.dataset.id); if (p) p.note = el.value;
  }), 500);
}

// ---- the application page (S14 E1-E6, E10): one application's stage, interviews, notes and history; the details are behind one disclosure ----
const FB_NEXT = {applied: ['screening', 'rejected'], screening: ['interviewing', 'rejected'], interviewing: ['next_round', 'offer', 'rejected'], offer: ['accepted', 'declined_by_me']};
function fbAppOpen(key) { FB.app = {key, data: null, loading: false, move: '', set: false}; FB.err = ''; FB.msg = ''; if (st.tab !== 'application') navPush(); st.tab = 'application'; render(); window.scrollTo(0, 0); }
function fbAppLoad() {
  const a = FB.app; if (!a || a.loading) return;
  a.loading = true;
  Promise.all([fbPost('application', {job_key: a.key}), fbPost('detail', {job_key: a.key})]).then(([x, d]) => {
    if (!x || !x.ok || !d || !d.ok) throw new Error('application page');
    a.data = {app: x, detail: d};
  }).catch(e => { jfWarn(String(e && e.message), e); FB.failed = true; }).finally(() => { a.loading = false; render(); });
}
function appHtml() {
  const wait = fbWait(); if (wait) return `<section class="mpanel">${wait}</section>`;
  const a = FB.app; if (!a) return '';
  if (!a.data) { if (!a.loading && !FB.failed) fbAppLoad(); return `<section class="mpanel"><p class="when">${esc(fbc('loading'))}</p></section>`; }
  const {app, detail} = a.data, j = fbJob(a.key);
  const state = app.state, next = FB_NEXT[state] || [], open = !FB_FIN.includes(state);
  const ivs = detail.interviews;
  const ivRow = i => {
    const done = i.status === 'done', gone = i.status === 'cancelled';
    const hhmm = String(i.at || '').slice(11, 16), when = fbWhen(i.at) + (hhmm && hhmm !== '00:00' ? ' ' + hhmm : '');
    return `<li class="fbtask"><b>${esc(fbc('prep_iv_short', {r: i.round, when, kind: fbc('prep_kind_' + i.kind)}))}</b> <span class="chip">${esc(fbc('app_st_' + i.status))}</span>${i.moved_from ? ` <span class="when">${esc(fbc('prep_moved', {old: fbWhen(i.moved_from)}))}</span>` : ''}
      ${gone ? '' : `<button class="btn small" data-fb="prep" data-k="${esc(a.key)}" data-iv="${esc(i.id)}" data-first="">${esc(fbc('prep'))}</button>
      <button class="btn small" data-fb="appics" data-iv="${esc(i.id)}">${esc(fbc('prep_ics'))}</button>
      ${done ? '' : `<button class="btn small" data-fb="appmove" data-iv="${esc(i.id)}">${esc(fbc('app_iv_move'))}</button> <button class="btn small ghost" data-fb="appcancel" data-iv="${esc(i.id)}">${esc(fbc('app_iv_cancel'))}</button>`}`}
      ${a.move === i.id ? `<form class="fbiv" data-fb="appmoveform" data-iv="${esc(i.id)}"><label>${esc(fbc('iv_at'))} <input type="datetime-local" data-fbf="mv-at" value="${esc(String(i.at || '').slice(0, 16))}"></label>
        <button class="btn small primary" type="submit">${esc(fbc('app_iv_move_save'))}</button> <button class="btn small ghost" type="button" data-fb="appmovecancel">${esc(fbc('cancel'))}</button></form>` : ''}</li>`;
  };
  const setForm = !a.set ? '' : `<form class="fbiv" data-fb="appsetform"><label>${esc(fbc('iv_at'))} <input type="datetime-local" data-fbf="set-at"></label> ${fbKindHtml()}
    <button class="btn small primary" type="submit">${esc(fbc('iv_add'))}</button> <button class="btn small ghost" type="button" data-fb="appsetcancel">${esc(fbc('cancel'))}</button></form>`;
  const stageBtns = next.map(m => `<button class="btn small" data-fb="appmv" data-to="${m}">${esc(fbc(FB_MV[m]))}</button>`).join('') + (open ? `<button class="btn small ghost" data-fb="appmv" data-to="withdrawn">${esc(fbc('mv_withdrawn'))}</button>` : `<button class="btn small ghost" data-fb="appmv" data-to="applied">${esc(fbc('row_reopen'))}</button>`);
  const mvForm = FB.iv === a.key ? `<form class="fbiv" data-fb="ivform" data-k="${esc(a.key)}"><label>${esc(fbc('iv_at'))} <input type="datetime-local" data-fbf="iv-at"></label> ${fbKindHtml()}
    <button class="btn small primary" type="submit">${esc(fbc('iv_add'))}</button> <button class="btn small ghost" type="button" data-fb="ivcancel">${esc(fbc('cancel'))}</button>${FB.err && FB.field === 'iv-at' ? `<p class="when" role="alert">${esc(FB.err)}</p>` : ''}</form>` : '';
  const hist = detail.stages.slice().reverse().map(x => `<li>${esc(fbWhen(x.at))} · ${esc(x.label)} · ${esc(fbc('app_by', {who: x.by}))}</li>`).join('');
  return `<section class="mpanel"><div class="shead"><h2>${esc(fbc('app_title', {role: fbName(a.key), employer: j.employer || ''}))}</h2><div class="mbtns"><a data-tab="mine">${esc(fbc('back'))}</a></div></div>
    <p class="when">${detail.stages[0] ? esc(fbc('app_applied', {date: fbWhen(detail.stages[0].at)})) : ''}${j.url ? ` · <a href="${esc(j.url)}" target="_blank" rel="noopener">${esc(fbc('open_job'))}</a>` : ''}</p>
    <h3>${esc(fbc('app_stage'))} ${esc(app.state ? fbc('state_' + app.state, {n: app.round || 1}) : app.label)}</h3><div class="mbtns">${stageBtns}</div>${mvForm}<p class="when" id="fb-msg" role="status" aria-live="polite">${esc(FB.msg)}</p>${FB.err && FB.field !== 'iv-at' ? `<p class="when" role="alert">${esc(FB.err)}</p>` : ''}
    <h3>${esc(fbc('app_interviews'))} ${open && state !== 'offer' ? `<button class="btn small${state === 'applied' || state === 'screening' ? ' primary' : ''}" data-fb="appset">${esc(fbc('app_set_iv'))}</button>` : ''}</h3>${setForm}
    ${ivs.length ? `<ul class="fbtasks">${ivs.map(ivRow).join('')}</ul>` : `<p class="when">${esc(fbc('app_no_iv'))}</p>`}
    <label class="fbnotes">${esc(fbc('app_notes'))}<textarea rows="4" maxlength="4000" data-fb="appnote" title="${esc(fbc('app_notes_help'))}">${esc((marks[a.key] || {}).note != null ? marks[a.key].note : (detail.note || ''))}</textarea></label><p class="when">${esc(fbc('app_notes_help'))}</p>
    <details><summary>${esc(fbc('app_details'))}</summary><h4>${esc(fbc('app_history'))}</h4><ul class="fbq">${hist}</ul></details></section>`;
}
let fbAppNoteTimer = 0;
function fbAppNoteSave(el) {
  clearTimeout(fbAppNoteTimer);
  fbAppNoteTimer = setTimeout(() => fbPost('application_note', {job_key: FB.app.key, text: el.value}).then(a => { if (!a || !a.ok) return fbRefuse(a, 'note'); FB.err = ''; FB.app.data.detail.note = el.value; if (marks[FB.app.key]) { marks[FB.app.key].note = el.value; marks[FB.app.key].t = Date.now(); save(); } }), 800);
}

// ---- Interview questions ----
function questionsHtml() {
  const wait = fbWait(); if (wait) return `<section class="mpanel">${wait}</section>`;
  const q = FB.questions, nx = q.next_interview, names = Object.fromEntries(q.themes.map(t => [t.id, t.label]));
  const asked = q.asked.map(r => `<li><b>${esc(r.text)}</b> <span class="chip">${esc(names[r.theme] || fbc('questions_theme_none'))}</span>
    <span class="when">${esc(fbc('questions_asked_at', {employer: fbJob(r.job_key).employer || '', date: fbWhen(r.at)}))}</span>
    <button class="btn small" data-fb="qanswer" data-k="${esc(r.job_key)}" data-iv="${esc(r.interview_id)}" data-text="${esc(r.text)}">${esc(fbc('prep_answer'))}</button>
    <button class="btn small" data-fb="quse" data-text="${esc(r.text)}"${nx ? '' : ` disabled title="${esc(fbc('questions_use_none'))}"`}>${esc(nx ? fbc('questions_use') : fbc('questions_use_none'))}</button></li>`).join('');
  const ask = q.ask.map(r => `<li>${esc(r.text)} <span class="when">${esc(fbc('questions_ask_at', {employer: fbJob(r.job_key).employer || '', date: fbWhen(r.at)}))}</span></li>`).join('');
  return `<section class="mpanel"><div class="shead"><h2>${esc(fbc('questions_title'))}</h2><div class="mbtns"><a data-tab="mine">${esc(fbc('back'))}</a></div></div>
    <label title="${esc(fbc('questions_theme_why'))}">${esc(fbc('questions_theme', {theme: ''}))}<select data-fb="theme"><option value="">${esc(fbc('questions_theme_all'))}</option>
    ${q.themes.map(t => `<option value="${esc(t.id)}"${FB.theme === t.id ? ' selected' : ''}>${esc(t.label)}</option>`).join('')}</select></label>
    <p class="when" id="fb-msg" role="status" aria-live="polite">${esc(FB.msg)}</p>
    ${q.asked.length || q.ask.length ? `<h3>${esc(fbc('questions_asked', {n: q.asked.length}))}</h3><ul class="fbq">${asked}</ul><h3>${esc(fbc('questions_ask', {n: q.ask.length}))}</h3><ul class="fbq">${ask}</ul>`
      : `<p class="empty"><b>${esc(fbc(FB.theme ? 'questions_none_theme' : 'questions_empty'))}</b></p>`}</section>`;
}

function followPageHtml() {
  if (!window.JF_CTL) return '';
  if (!FB.copy && !FB.loading && !FB.failed) fbLoad();
  return {tasks: tasksHtml, people: peopleHtml, questions: questionsHtml, prepare: prepHtml, application: appHtml}[st.tab]();
}


// ---- the Accepted panel (S14 E12): the stage is set, then this offers what else to tidy; nothing is sent ----
function fbAccept(key) {
  fbPost('application', {job_key: key}).then(a => { if (!a || !a.ok) return; FB.acc = {key, others: a.others_open, ticked: []}; render(); });
}
function accHtml() {
  const a = FB.acc; if (!a) return '';
  return `<div class="mpanel fbacc" role="region" aria-label="${esc(fbc('acc_title'))}"><h3>${esc(fbc('acc_title'))}</h3><p class="when">${esc(fbc('acc_kept'))}</p>
    <p><button class="btn small" data-fb="accbackup">${esc(fbc('acc_backup'))}</button> <span class="when" id="fb-acc-msg" role="status" aria-live="polite">${esc(a.msg || '')}</span></p>
    ${a.others.length ? `<h4>${esc(fbc('acc_others', {n: a.others.length}))}</h4><ul class="fbq">${a.others.map(k => `<li><label><input type="checkbox" data-fb="acctick" data-k="${esc(k)}"${a.ticked.includes(k) ? ' checked' : ''}> ${esc(fbTitle(k))}</label></li>`).join('')}</ul>
    <button class="btn small" data-fb="accwithdraw"${a.ticked.length ? '' : ' disabled'}>${esc(fbc('acc_withdraw'))}</button>${a.ticked.length ? '' : `<span class="when why-off">${esc(fbc('acc_withdraw_why'))}</span>`} <span class="when">${esc(fbc('acc_nothing_sent'))}</span>` : ''}
    <div class="mbtns"><button class="btn small" data-fb="accdone">${esc(fbc('acc_done'))}</button></div></div>`;
}
function fbWithdraw() {
  const keys = FB.acc.ticked.slice();
  Promise.all(keys.map(k => fbPost('move', {job_key: k, state: 'withdrawn'}))).then(() => {
    FB.acc.others = FB.acc.others.filter(k => !keys.includes(k)); FB.acc.ticked = [];
    fbSay(fbc('acc_withdrawn_msg', {n: keys.length}), () => Promise.all(keys.map(k => fbPost('move_undo', {job_key: k}))).then(fbReload));
    fbReload();
  });
}

// ---- Prepare and Debrief (S15), for one interview: the advert's requirements with your story, questions to ask, how it went ----
function fbPrepOpen(key, iv, first, textKey) {
  FB.prep = {key, iv: iv || '', focus: first || textKey || ''}; FB.pdata = null; FB.pfailed = false; FB.err = ''; FB.msg = '';
  if (st.tab !== 'prepare') navPush();
  st.tab = 'prepare'; render(); window.scrollTo(0, 0);
}
function fbPrepLoad() {
  const p = FB.prep; if (!p || FB.ploading) return;
  FB.ploading = true;
  const j = fbJob(p.key);
  fbPost('application', {job_key: p.key}).then(a => {
    if (!a || !a.ok) throw new Error('application');
    const live = a.interviews.filter(i => i.status !== 'cancelled'), pick = a.interviews.find(i => i.id === p.iv) || live[live.length - 1] || null;
    if (!pick) return {app: a, card: null};
    p.iv = pick.id;
    return fbPost('prepare', {job_key: p.key, interview_id: pick.id, requirements: fbReqsOf(p.key), employer: j.employer || '', title: j.title || ''}).then(c => {
      if (!c || !c.ok) throw new Error('prepare');
      return {app: a, card: c.card};
    });
  }).then(d => { FB.pdata = d; }).catch(e => { jfWarn(String(e && e.message), e); FB.pfailed = true; }).finally(() => {
    FB.ploading = false; render();
    if (FB.keepY != null) { window.scrollTo(0, FB.keepY); FB.keepY = null; }
    if (FB.prep && FB.prep.focus) { const el = document.querySelector('[data-story="' + FB.prep.focus.replace(/"/g, '') + '"]') || document.querySelector('[data-fb=debrief]'); if (el) { el.focus(); FB.prep.focus = ''; } }
  });
}
const fbPrepReload = () => { FB.keepY = window.scrollY; FB.pdata = null; FB.pfailed = false; render(); };       // R62-7: the place on the page is kept
let fbQ = Promise.resolve();              // saves go one after another, and the page is read again only after the last one (R62-2)
function fbStoryQueue(req, parts) {
  const p = FB.prep; if (!p) return;
  fbQ = fbQ.then(() => fbPost('prepare_story', {job_key: p.key, interview_id: p.iv, requirement: req, parts, requirements: fbReqsOf(p.key)})).then(a => { if (!a || !a.ok) { FB.err = fbc('prep_failed'); FB.msg = ''; } else FB.msg = fbc('prep_saved'); }).catch(e => jfWarn(String(e && e.message), e));
  return fbQ;
}
// R62-1: the three boxes are written one after another. Each press is kept as a draft at once (a redraw of the page puts it back) and saved a moment after typing stops, so nothing is lost
// if focus moves or the page is redrawn before the person leaves the form; leaving all three boxes saves, reads the page again and drops the drafts.
const fbStoryParts = set => { const parts = {}; set.querySelectorAll('[data-fb=storypart]').forEach(x => { parts[x.dataset.part] = x.value; }); return parts; };
let fbStoryTimer = 0;
document.addEventListener('input', e => {
  const t = e.target.closest && e.target.closest('[data-fb=storypart]'); if (!t || !FB.copy || !FB.prep) return;
  const set = t.closest('fieldset'), parts = fbStoryParts(set), req = t.dataset.req;
  (FB.draft = FB.draft || {})[req] = parts;
  clearTimeout(fbStoryTimer); fbStoryTimer = setTimeout(() => fbStoryQueue(req, parts), 800);
});
document.addEventListener('focusout', e => {
  const set = e.target.closest && e.target.closest('.fbstoryset'); if (!set || !FB.copy || !FB.prep) return;
  if (e.relatedTarget && set.contains(e.relatedTarget)) return;
  clearTimeout(fbStoryTimer);
  const req = set.dataset.fbstory; if (FB.draft && FB.draft[req]) fbStoryQueue(req, FB.draft[req]);
  fbQ.then(() => { if (req && FB.draft) delete FB.draft[req]; if (FB.prep) fbPrepReload(); });
});
function prepHtml() {
  const wait = fbWait(); if (wait) return `<section class="mpanel">${wait}</section>`;
  if (FB.pfailed) return `<section class="mpanel"><p class="when" role="alert">${esc(fbc('prep_failed'))}</p><button class="btn small primary" data-fb="prepretry">${esc(fbc('prep_retry'))}</button> <a data-tab="mine">${esc(fbc('back'))}</a></section>`;
  if (!FB.pdata) { if (!FB.ploading && !FB.failed) fbPrepLoad(); return `<section class="mpanel"><p class="when">${esc(fbc('loading'))}</p></section>`; }
  const {app, card} = FB.pdata, j = fbJob(FB.prep.key), who = {role: fbName(FB.prep.key), employer: j.employer || ''};
  const back = `<a data-tab="mine">${esc(fbc('back'))}</a>`;
  const tl = app.timeline.steps.map(x => `<span>${esc(x.label)} ${esc(fbWhen(x.at))}</span>`).join(' → ') + (app.timeline.more ? ' · ' + esc(fbc('prep_more', {n: app.timeline.more})) : '');
  if (!card) return `<section class="mpanel"><div class="shead"><h2>${esc(fbc('prep_title' + (who.employer ? '' : '_bare'), who))}</h2><div class="mbtns">${back}</div></div><p class="when fbtl" aria-label="${esc(fbc('prep_stage'))}">${tl}</p><p class="empty"><b>${esc(fbc('prep_no_iv'))}</b></p></section>`;
  const iv = app.interviews.find(i => i.id === card.interview) || {}, after = card.after;
  const switcher = app.interviews.length > 1 ? `<div class="fbkinds">${app.interviews.map(i => `<button class="chip${i.id === card.interview ? ' on' : ''}" data-fb="prep" data-k="${esc(FB.prep.key)}" data-iv="${esc(i.id)}" data-first="">${esc(fbc('chip_round', {r: i.round}))}</button>`).join('')}</div>` : '';
  const line = `${esc(fbc('prep_iv', {r: card.round, when: fbWhen(card.at) + ' ' + String(card.at || '').slice(11, 16), kind: fbc('prep_kind_' + card.kind)}))}${iv.moved ? ' · ' + esc(fbc('prep_moved', {old: fbWhen(iv.from)})) : ''}`;
  const reqs = card.requirements, haveAsked = (iv.asked || []);
  const askedTexts = haveAsked.map(q => q.text), firstOpen = (reqs.find(r => r.must && !r.story) || reqs.find(r => !r.story) || reqs[0] || {}).text || askedTexts[0] || '';
  const openReq = FB.prep.open != null ? FB.prep.open : firstOpen;
  const partsOf = (text, story, parts) => (parts && Object.values(parts).some(Boolean) ? parts : {happened: '', did: story || '', result: ''});
  const storyRow = (text, story, must, parts) => {
    const head = `<b>${esc(text)}</b>${must ? ` <span class="chip">${esc(fbc('prep_must'))}</span>` : ''}`;
    if (text !== openReq) return `<li class="fbstory">${head}${story ? ` <span class="when">${esc(story)}</span>` : ''} <button class="btn small ghost" data-fb="storyopen" data-req="${esc(text)}">${esc(fbc(story ? 'prep_story_edit' : 'prep_story_add'))}</button></li>`;
    const p = (FB.draft && FB.draft[text]) || partsOf(text, story, parts);       // R62-1: what is typed and not yet saved survives a redraw
    return `<li class="fbstory"><fieldset class="fbstoryset" data-fbstory="${esc(text)}"><legend>${head} · ${esc(fbc('prep_story'))}</legend><p class="when">${esc(fbc('prep_story_help'))}</p>
      ${['happened', 'did', 'result'].map((k, i) => `<label>${esc(fbc('prep_story_' + k))}<textarea rows="2" maxlength="400" data-fb="storypart" data-part="${k}" data-req="${esc(text)}"${i === 0 ? ` data-story="${esc(text)}"` : ''}>${esc(p[k] || '')}</textarea></label>`).join('')}</fieldset></li>`;
  };
  const ready = card.ready.total ? `<p class="fbready"><b>${esc(fbc('prep_ready', {a: card.ready.have, b: card.ready.total}))}</b>${card.ready.first_missing ? ` <a data-fb="firstmissing" data-req="${esc(card.ready.first_missing)}">${esc(fbc('prep_ready_first'))}</a>` : ''}</p>` : '';
  const felt = ['well', 'mixed', 'not_well', 'unsure'].map(w => `<button class="chip${iv.felt === w ? ' on' : ''}" data-fb="felt" data-w="${w}" aria-pressed="${iv.felt === w}">${esc(fbc('prep_felt_' + w))}</button>`).join('');
  const themes = FB.questions ? FB.questions.themes : [];
  return `<section class="mpanel"><div class="shead"><h2>${esc(fbc('prep_title' + (after ? '_after' : '') + (who.employer ? '' : '_bare'), who))}</h2><div class="mbtns">${back}
    <button class="btn small" data-fb="prepcopy">${esc(fbc('prep_copy'))}</button></div></div>
    <p class="when fbtl" aria-label="${esc(fbc('prep_stage'))}">${tl}</p>${switcher}<p><b>${line}</b></p>${card.cancelled ? `<p class="when">${esc(fbc('prep_cancelled'))}</p>` : ''}
    ${card.cancelled ? '' : `<p><button class="btn small${after ? '' : ' primary'}" data-fb="ics">${esc(fbc('prep_ics'))}</button> <span class="when">${esc(fbc('prep_iv_note'))}</span>${iv.moved ? ` <span class="when">${esc(fbc('prep_moved_note'))}</span>` : ''}</p>`}
    <p class="when" id="fb-msg" role="status" aria-live="polite">${esc(FB.msg)}</p>${FB.err ? `<p class="when" role="alert">${esc(FB.err)}</p>` : ''}${ready}
    <h3>${esc(fbc('prep_reqs'))}</h3>${reqs.length ? `<ul class="fbq">${reqs.map(r => storyRow(r.text, r.story, r.must, r.parts)).join('')}${haveAsked.map(q => storyRow(q.text, (iv.stories || {})[q.text], false, (iv.story_parts || {})[q.text])).join('')}</ul>` : `<p class="when">${esc(fbc('prep_reqs_none'))}</p>${haveAsked.length ? `<ul class="fbq">${haveAsked.map(q => storyRow(q.text, (iv.stories || {})[q.text], false, (iv.story_parts || {})[q.text])).join('')}</ul>` : ''}`}
    ${likelyHtml(card, Object.fromEntries(reqs.filter(r => r.story).map(r => [r.text, r.story])))}
    <h3>${esc(fbc('prep_ask'))}</h3><ul class="fbq">${card.ask.map(q => `<li>${esc(q)} <button class="btn small ghost" data-fb="unask" data-q="${esc(q)}">${esc(fbc('prep_ask_remove'))}</button></li>`).join('')}</ul>
    <form class="fbform" data-fb="askform"><label>${esc(fbc('prep_ask_label'))} <input type="text" data-fbf="ask"></label><button class="btn small" type="submit">${esc(fbc('prep_ask_add'))}</button></form>
    <details><summary>${esc(fbc('prep_ask_suggest'))}</summary><div class="fbkinds">${[1, 2, 3, 4].map(n => fbc('prep_ask_sug_' + n)).filter(q => !card.ask.includes(q)).map(q => `<button class="chip" data-fb="askuse" data-q="${esc(q)}">${esc(q)}</button>`).join('')}</div></details>
    <h3>${esc(fbc('prep_debrief'))}</h3><p class="when">${esc(fbc('prep_debrief_help'))}</p>
    <label>${esc(fbc('prep_how'))}<input type="text" data-fb="debrief" value="${esc(card.debrief || '')}"></label>
    <div class="fbkinds" role="group" aria-label="${esc(fbc('prep_felt'))}"><span class="when">${esc(fbc('prep_felt'))}</span>${felt}</div>
    <h4>${esc(fbc('prep_asked'))}</h4><ul class="fbq">${haveAsked.map(q => `<li>${esc(q.text)} <span class="chip">${esc((themes.find(t => t.id === q.theme) || {}).label || fbc('questions_theme_none'))}</span></li>`).join('')}</ul>
    <form class="fbform" data-fb="askedform"><label>${esc(fbc('prep_asked_label'))} <input type="text" data-fbf="asked"></label>
    <label>${esc(fbc('prep_asked_theme'))} <select data-fbf="theme"><option value="">${esc(fbc('questions_theme_none'))}</option>${themes.map(t => `<option value="${esc(t.id)}">${esc(t.label)}</option>`).join('')}</select></label>
    <button class="btn small" type="submit">${esc(fbc('prep_asked_add'))}</button></form></section>`;
}
function likelyHtml(card, stories) {                // S15 E6: one suggested question per requirement, from a fixed pattern; Not useful hides it (Undo), Write your answer opens the boxes
  if (!card.likely.length) return '';
  const row = r => `<li${r.hidden ? ' class="when"' : ''}>${esc(fbc('prep_likely_pattern', {requirement: r.requirement}))} <span class="chip">${esc(fbc('prep_likely_tag'))}</span>
    ${r.hidden ? '' : `${(stories || {})[r.requirement] ? `<span class="when">${esc(fbc('prep_story_for', {story: stories[r.requirement]}))}</span> ` : ''}<button class="btn small" data-fb="likelyanswer" data-req="${esc(r.requirement)}">${esc(fbc((stories || {})[r.requirement] ? 'prep_story_edit_this' : 'prep_answer'))}</button> <button class="btn small ghost" data-fb="likelyhide" data-req="${esc(r.requirement)}">${esc(fbc('prep_likely_hide'))}</button>`}</li>`;
  const shown = card.likely.filter(r => !r.hidden);
  return `<h3>${esc(fbc('prep_likely'))}</h3><p class="when">${esc(fbc('prep_likely_help'))}</p><ul class="fbq">${shown.map(row).join('')}</ul>`;
}
function fbPrepCall(route, body, msg) {
  const p = FB.prep;
  return fbPost(route, Object.assign({job_key: p.key, interview_id: p.iv, requirements: fbReqsOf(p.key)}, body)).then(a => {
    if (!a || !a.ok) { FB.err = fbc('prep_failed'); render(); return a; }
    FB.err = ''; if (msg) FB.msg = msg; fbPrepReload(); return a;
  });
}

document.addEventListener('click', e => {
  if (e.target.closest('[data-tab]') && FB.copy) { FB.msg = ''; FB.err = ''; FB.add = FB.addp = false; FB.menu = FB.iv = ''; }   // a new page starts without the last page's message
  const b = e.target.closest('[data-fb]'); if (!b || !FB.copy) return;
  const act = b.dataset.fb, id = b.dataset.id, key = b.dataset.k;
  const again = () => { FB.err = ''; render(); };
  if (act === 'appopen') return fbAppOpen(key);
  if (act === 'appmv') return fbMove(FB.app.key, b.dataset.to);
  if (act === 'appset') { FB.app.set = !FB.app.set; return again(); }
  if (act === 'appsetcancel') { FB.app.set = false; return again(); }
  if (act === 'appmove') { FB.app.move = FB.app.move === b.dataset.iv ? '' : b.dataset.iv; return again(); }
  if (act === 'appmovecancel') { FB.app.move = ''; return again(); }
  if (act === 'appcancel') return fbPost('interview_cancel', {job_key: FB.app.key, id: b.dataset.iv}).then(a => { if (a && a.ok) { fbSay(fbc('app_iv_cancelled')); fbReload(); } });
  if (act === 'appics') { const j = fbJob(FB.app.key); return fbPost('interview_ics', {job_key: FB.app.key, interview_id: b.dataset.iv, role: j.title || '', employer: j.employer || ''}).then(a => {
    if (!a || !a.ok) { FB.err = fbc('prep_ics_failed', {why: (a && a.message) || ''}); FB.field = ''; return render(); }
    FB.err = ''; FB.msg = fbc('prep_ics_saved', {file: a.file}) + ' ' + fbc('prep_ics_delete') + (a.allday ? ' ' + fbc('prep_ics_allday') : ''); render(); }); }
  if (act === 'prepretry') return fbPrepReload();
  if (act === 'prep') return fbPrepOpen(key, b.dataset.iv, b.dataset.first);
  if (act === 'qanswer') return fbPrepOpen(key, b.dataset.iv, '', b.dataset.text);
  if (act === 'acctick') { const a = FB.acc, i = a.ticked.indexOf(key); if (i < 0) a.ticked.push(key); else a.ticked.splice(i, 1); return render(); }
  if (act === 'accwithdraw') return fbWithdraw();
  if (act === 'accbackup') return window.JF_CTL.post('/api/setup/data/backup_now', {}).then(r => {
    const path = String((r && r.path) || ''), cut = Math.max(path.lastIndexOf(String.fromCharCode(92)), path.lastIndexOf('/'));
    FB.acc.msg = r && r.ok ? fbc('acc_backed_up', {folder: path.slice(0, cut), file: path.slice(cut + 1)}) : fbc('acc_backup_failed', {why: (r && r.message) || ''}); render(); });
  if (act === 'accdone') { FB.acc = null; return render(); }
  if (act === 'firstmissing') { const el = document.querySelector('[data-story="' + String(b.dataset.req).replace(/"/g, '') + '"]'); if (el) el.focus(); return; }
  if (act === 'felt') return fbPrepCall('prepare_felt', {word: b.dataset.w}).then(a => { if (a && a.ok) fbSay(a.felt ? fbc('prep_felt_msg', {word: fbc('prep_felt_' + a.felt)}) : fbc('prep_saved'), () => fbPrepCall('prepare_felt', {word: b.dataset.w})); });
  if (act === 'storyopen' || act === 'likelyanswer') { FB.prep.open = b.dataset.req; FB.prep.focus = b.dataset.req; return fbPrepReload(); }
  if (act === 'likelyhide') { const rq = b.dataset.req; return fbPrepCall('prepare_hide', {requirement: rq}).then(a => { if (a && a.ok) fbSay(fbc('prep_likely_msg', {question: fbc('prep_likely_pattern', {requirement: rq})}), () => fbPrepCall('prepare_hide', {requirement: rq, hide: false}).then(() => { FB.msg = ''; render(); })); }); }
  if (act === 'askuse') return fbPrepCall('prepare_ask', {question: b.dataset.q});
  if (act === 'unask') return fbPrepCall('prepare_unask', {question: b.dataset.q});
  if (act === 'ics') { const j = fbJob(FB.prep.key); return fbPost('interview_ics', {job_key: FB.prep.key, interview_id: FB.prep.iv, role: j.title || '', employer: j.employer || ''}).then(a => {
    if (!a || !a.ok) { FB.err = fbc('prep_ics_failed', {why: (a && a.message) || ''}); return render(); }
    FB.err = ''; FB.msg = fbc('prep_ics_saved', {file: a.file}) + ' ' + fbc('prep_ics_delete') + (a.allday ? ' ' + fbc('prep_ics_allday') : ''); render(); }); }
  if (act === 'prepcopy') return fbPrepCall('prepare_text', {}).then(a => { if (a && a.ok && navigator.clipboard) navigator.clipboard.writeText(a.text).then(() => { FB.msg = fbc('prep_copied'); render(); }); });
  if (act === 'view') { FB.view = b.dataset.v; try { localStorage.setItem('jf-follow-view', FB.view); } catch (x) { /* not remembered */ } return again(); }
  if (act === 'table') { FB.view = 'table'; return; }
  if (act === 'menu') { FB.menu = FB.menu === key ? '' : key; FB.iv = ''; return again(); }
  if (act === 'move') return fbMove(key, b.dataset.to);
  if (act === 'ivcancel') { FB.iv = ''; return again(); }
  if (act === 'all') { FB.all[b.dataset.s] = !FB.all[b.dataset.s]; return again(); }
  if (act === 'fin') { FB.fin = !FB.fin; return again(); }
  if (act === 'taskadd') { FB.add = true; FB.err = ''; render(); const el = document.querySelector('[data-fbf=text]'); if (el) el.focus(); return; }
  if (act === 'taskcancel') { FB.add = false; FB.draft = {}; return again(); }
  if (act === 'tdone') return fbPost('task_done', {id}).then(a => { if (!a || !a.ok) return; fbSay(fbc('task_done_msg', {text: a.task.text}), () => fbPost('task_undo', {id}).then(fbReload)); fbReload(); });
  if (act === 'tremove') return fbPost('task_remove', {id}).then(a => { if (!a || !a.ok) return; fbSay(fbc('task_cleared', {text: a.task.text}), () => fbPost('task_restore', {task: a.task}).then(fbReload)); fbReload(); });
  if (act === 'padd') { FB.addp = true; FB.err = ''; render(); const el = document.querySelector('[data-fbf=name]'); if (el) el.focus(); return; }
  if (act === 'pcancel') { FB.addp = false; return again(); }
  if (act === 'kind') { FB.kind = b.dataset.kind; return again(); }
  if (act === 'pick') { FB.person = id; FB.err = ''; return render(); }
  if (act === 'plink') { const sel = document.querySelector('[data-fbf=linkjob]'), jk = sel && sel.value, p = FB.people.people.find(x => x.id === id); if (!jk) { if (sel) sel.focus(); return; }
    return fbPost('person_attach', {job_key: jk, id}).then(a => { if (!a || !a.ok) return fbRefuse(a, ''); fbSay(fbc('people_linked', {name: p ? p.name : '', job: fbTitle(jk)}), () => fbPost('person_detach', {job_key: jk, id}).then(fbReload)); fbReload(); }); }
  if (act === 'unlink') { const p = FB.people.people.find(x => x.id === id); return fbPost('person_unlink', {id}).then(a => { if (a && a.ok) { fbSay(fbc('people_removed', {name: p ? p.name : ''})); fbReload(); } }); }
  if (act === 'pdel') return fbPost('person_delete', {id}).then(a => { if (!a || !a.ok) return fbRefuse(a, ''); FB.person = ''; fbSay(fbc('people_deleted', {name: a.person.name}), () => undoRemoved(a.trash_id, fbReload)); fbReload(); });
  if (act === 'quse') return fbPost('question_use', {text: b.dataset.text}).then(a => { if (!a || !a.ok) return fbRefuse(a, ''); const q = FB.questions.next_interview; fbSay(fbc('questions_use_msg', {employer: fbJob(a.job_key).employer || ''}), () => fbPost('prepare_unask', {job_key: a.job_key, interview_id: a.interview_id, question: b.dataset.text}).then(fbReload)); return q; });
});
document.addEventListener('submit', e => {
  const f = e.target.closest('[data-fb]'); if (!f || !FB.copy) return;
  e.preventDefault();
  if (f.dataset.fb === 'taskform') fbTaskAdd(f);
  if (f.dataset.fb === 'appsetform') {
    const key = FB.app.key, at = f.querySelector('[data-fbf=set-at]').value;
    if (!at) { FB.err = fbc('err_date_empty'); FB.field = ''; return render(); }
    return fbPost('interview_set', {job_key: key, at, kind: f.querySelector('[data-fbf=kind]').value}).then(a => {
      if (!a || !a.ok) return fbRefuse(a, '');
      FB.app.set = false; FB.err = ''; fbSay(fbc('moved', {label: fbc('col_interviewing')}));
      return fbReloadStage(key, a.mark_stage);
    });
  }
  if (f.dataset.fb === 'appmoveform') { const v = f.querySelector('[data-fbf=mv-at]').value; if (!v) return; return fbPost('interview_move', {job_key: FB.app.key, id: f.dataset.iv, at: v}).then(a => { if (!a || !a.ok) return fbRefuse(a, ''); FB.app.move = ''; FB.err = ''; fbSay(fbc('app_iv_moved')); fbReload(); }); }
  if (f.dataset.fb === 'ivform') fbInterview(f.dataset.k, f.querySelector('[data-fbf=iv-at]').value, (f.querySelector('[data-fbf=kind]') || {}).value);
  if (f.dataset.fb === 'askform') { const v = f.querySelector('[data-fbf=ask]').value; if (v.trim()) fbPrepCall('prepare_ask', {question: v}); return; }
  if (f.dataset.fb === 'askedform') { const v = f.querySelector('[data-fbf=asked]').value; if (v.trim()) fbPrepCall('asked_add', {text: v, theme: f.querySelector('[data-fbf=theme]').value}).then(() => fbPost('questions', {theme: FB.theme}).then(q => { if (q && q.ok) FB.questions = q; })); return; }
  if (f.dataset.fb === 'personform') {
    const v = n => f.querySelector('[data-fbf=' + n + ']').value;
    fbPost('person_add', {name: v('name'), kind: v('kind'), role: v('role')}).then(a => {
      if (!a || !a.ok) return fbRefuse(a, 'name');
      FB.addp = false; FB.err = ''; FB.person = a.id; fbSay(fbc('people_added', {name: v('name')}), () => fbPost('person_delete', {id: a.id}).then(fbReload)); fbReload();
    });
  }
});
document.addEventListener('change', e => {
  const t = e.target.closest('[data-fb]'); if (!t || !FB.copy) return;
  if (t.dataset.fb === 'tedit' || t.dataset.fb === 'tdate') fbTaskEdit(t, t.dataset.id);
  if (t.dataset.fb === 'storypart') {       // the three boxes of one requirement are saved together as they were typed
    const set = t.closest('fieldset'), parts = {};
    set.querySelectorAll('[data-fb=storypart]').forEach(x => { parts[x.dataset.part] = x.value; });
    fbStoryQueue(t.dataset.req, parts);       // only saves: the form stays open until focus leaves all three boxes (R62-1)
  }
  if (t.dataset.fb === 'debrief') fbPrepCall('prepare_debrief', {text: t.value}, fbc('prep_saved'));
  if (t.dataset.fb === 'theme') { FB.theme = t.value; fbReload(); }
  if (t.dataset.fb === 'details') FB.details = t.open;
});
document.addEventListener('input', e => { const t = e.target.closest('[data-fb=note]'); if (t && FB.copy) fbNoteSave(t); const u = e.target.closest('[data-fb=appnote]'); if (u && FB.copy && FB.app && FB.app.data) fbAppNoteSave(u); });
document.addEventListener('keydown', e => {
  if (!FB.copy || (e.target.closest && e.target.closest('input, textarea, select'))) return;
  if (e.key === 'Escape' && (FB.menu || FB.iv)) { const k = FB.menu || FB.iv; FB.menu = ''; FB.iv = ''; render(); const el = document.querySelector('[data-fbcard="' + k + '"] [data-fb=menu]'); if (el) el.focus(); return; }
  const card = e.target.closest && e.target.closest('[data-fbcard]');
  if (card && (e.key === 'm' || e.key === 'M')) { FB.menu = card.dataset.fbcard; render(); const el = document.querySelector('[data-fbcard="' + FB.menu + '"] [role=menuitem]'); if (el) el.focus(); }
});
// R61-21: a More menu closes on Escape (focus goes back to its button) and on a click anywhere else, the table's row menu and the board card's menu alike
function fbCloseRowMenus(except) { document.querySelectorAll('details.rowmore[open]').forEach(d => { if (d !== except) d.removeAttribute('open'); }); }
document.addEventListener('click', e => {
  const d = e.target.closest && e.target.closest('details.rowmore');
  fbCloseRowMenus(d);
  if (FB.menu && !(e.target.closest && e.target.closest('[data-fbcard="' + FB.menu + '"]'))) { FB.menu = ''; render(); }
});
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  const open = document.querySelector('details.rowmore[open]');
  if (open) { open.removeAttribute('open'); const s = open.querySelector('summary'); if (s) s.focus(); }
});
document.addEventListener('jf-language', () => { FB.copy = null; FB.failed = false; });      // the words come first: the next draw asks again in the new language
