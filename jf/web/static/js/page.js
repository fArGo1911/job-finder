
const D = JSON.parse(document.getElementById('data').textContent);
// Job Finder's language (S53, P6.3): the page's catalogue is the language in force over English (packs/i18n, written by jf/i18n.py into the page and refreshed by the server); tr(key, {name: value}) is the only way
// a converted label gets its words, so none are kept here. A key the catalogue does not have shows as the key, which the test for converted labels would have caught first.
let I18N = {language: 'en-GB', choices: [], catalogue: {}};
try { I18N = JSON.parse(document.getElementById('i18n').textContent); } catch (e) { jfWarn('reading the language catalogue', e); }
const PLURAL_PARAMS = ['n', 'days', 'd', 'count', 'k'];   // W4-07: the first one in the fill decides; a count of 1 reads '<key>_one' when that row exists
const oneKey = (key, fill) => { if (!fill) return key; const p = PLURAL_PARAMS.find(x => x in fill); return p && Number(fill[p]) === 1 && ((typeof I18N !== 'undefined' && I18N.catalogue) || {})[key + '_one'] != null ? key + '_one' : key; };
const tr = (key, fill) => { key = oneKey(key, fill); const s = (I18N.catalogue || {})[key]; return s == null ? key : (fill ? s.replace(/\{(\w+)\}/g, (m, k) => k in fill ? fill[k] : m) : s); };
// what the country packs say about the markets searched (stage B1): the employment service whose activity report the
// page offers (only for a market whose pack says so), the company-register link and the cities in config order
// D-26: the report's recipient is whatever the person types (a person, an agency, themselves); the country pack only SUGGESTS one (AFN_PACK).
const REP_EXAMPLE = 'Example Agency';
const AFN_PACK = (D.employment_service || {}).name || '', AFSITE = (D.employment_service || {}).site || '';
Object.defineProperty(window, 'AFN', {get: () => String((marks['pref:report'] || {}).to || '').trim()});
const SE_SRC = n => new RegExp((AFN ? AFN.slice(0, 7) + '|' : '') + n, n.includes('boards') ? 'i' : '');
const reportFor = pre => AFN ? pre + AFN : '';
const cityList = (sep) => (D.cities || []).join(sep);
const cityWords = () => { const c = D.cities || []; return c.length < 2 ? c.join('') : c.slice(0, -1).join(', ') + ' ' + tr('list.and') + ' ' + c[c.length - 1]; };   // W4-05: 'A, B and C' in the profile language
const KEY = 'jobfinder-marks';
// re-review F (1 Dec): keyed by the profile part of the id only (before the '-'), so a removal still waiting in the browser survives the id's marks generation changing
const REMOVAL_KEY = 'jobfinder-mark-removals-' + String(window.JF_PROFILE || 'local').split('-')[0];
let marks = {};
let pendingMarkRemovals = {};
let savedMarkSnapshot = null, removalSerial = 0;
// logging, second batch item 1: a failure the page carries on from (browser storage blocked, full or damaged) is
// written to state\errors.log as a warning when served (control.py's JF_SENDERR); as a plain file it is only queued
const jfWarn = (where, e) => { const o = {kind: 'warning', message: where + ': ' + String((e && e.message) || e), stack: String((e && e.stack) || '')};
  if (window.JF_SENDERR) window.JF_SENDERR(o); else (window.JF_ERRQ = window.JF_ERRQ || []).push(o); };
// marks belong to the profile that made them: the same address can later serve another profile (a new folder, another port reused), and its first page must not
// take the old marks over; they are set aside under their own name, not deleted
// AZ-6.F42, F43: the id also changes after Delete all my data or Replace everything (a new marks generation), so the browser's old marks are set aside
// instead of being written back; an id saved before the generation existed (no '-') is the same profile
try { const pid = window.JF_PROFILE || '', was = localStorage.getItem('jobfinder-profile');
  if (pid && was && was !== pid && !(was.indexOf('-') < 0 && pid.indexOf(was + '-') === 0)) { localStorage.setItem('jobfinder-marks-other-' + was, localStorage.getItem(KEY) || '{}'); localStorage.removeItem(KEY); }
  if (pid) localStorage.setItem('jobfinder-profile', pid); } catch (e) { jfWarn('noting which profile the marks belong to', e); }
try { marks = JSON.parse(localStorage.getItem(KEY) || '{}'); } catch (e) { jfWarn('reading your marks from browser storage', e); }
try { pendingMarkRemovals = JSON.parse(localStorage.getItem(REMOVAL_KEY) || '{}'); } catch (e) { jfWarn('reading pending mark changes from browser storage', e); }
// marks made in the earlier report design (star / hide) and under the earlier vacancy keys are carried over
// AZ-6.F46: the server sends j.legacy only for an early version's key (jf/web/page.py legacy_carry); an old key two jobs share (one title and
// employer in two towns) is carried to neither, because which one the mark was made on is not known
const legacyCount = {};
for (const j of D.jobs) if (j.legacy) legacyCount[j.legacy] = (legacyCount[j.legacy] || 0) + 1;
for (const j of D.jobs) {
  const old = j.legacy && legacyCount[j.legacy] === 1 ? marks[j.legacy] : null;
  if (old && !marks[j.key] && j.legacy !== j.key) marks[j.key] = old;
  const m = marks[j.key];
  if (m) { if (m.star) { m.saved = true; delete m.star; } if (m.hide) { m.rejected = true; delete m.hide; } }
  // MAIN4 learning fix 1: a decision always keeps which job it was about (title, employer, place, industry), or learning and Statistics cannot use it (3 of 5 rejections kept none)
  if (m && (m.rejected || m.saved || m.applied || m.reviewed) && !m.info && !j.bare) m.info = {title: j.title, employer: j.employer, area: j.area, market: j.market, url: j.url, score: j.score, category: j.category, industry: j.industry};
}
// marks kept next to the program (marks.json, from earlier backups) are merged in: the newest change wins
function mergeMarks(into, other) {
  let n = 0;
  for (const [k, m] of Object.entries(other || {})) {
    if (m && typeof m === 'object' && (!into[k] || (m.t || 0) > (into[k].t || 0))) { if (into[k] && into[k].info && !m.info) m.info = into[k].info; into[k] = m; n++; }      // a newer copy that lost the job's info keeps the older copy's
  }
  return n;
}
mergeMarks(marks, D.marks);
// served: control.py puts marks.json as it is now beside the data, so marks made since the last search are not missed
try { const lm = document.getElementById('livemarks'); if (lm) mergeMarks(marks, JSON.parse(lm.textContent)); } catch (e) { jfWarn('reading marks.json as served (livemarks)', e); }
// the same backfill again now that marks.json is merged in: a decision that only marks.json held, with no job info, gets it from the listed job (the owner's bare rejections)
for (const j of D.jobs) {
  const m = marks[j.key];
  if (m && (m.rejected || m.saved || m.applied || m.reviewed) && !m.info && !j.bare) m.info = {title: j.title, employer: j.employer, area: j.area, market: j.market, url: j.url, score: j.score, category: j.category, industry: j.industry};
}
const copyMarkData = data => JSON.parse(JSON.stringify(data || {}));
const removedFieldList = () => Object.fromEntries(Object.entries(pendingMarkRemovals).filter(([, fields]) => fields && Object.keys(fields).length)
  .map(([key, fields]) => [key, Object.keys(fields)]));
function queueRemovedMarkFields() {
  if (savedMarkSnapshot) for (const [key, before] of Object.entries(savedMarkSnapshot)) {
    const current = marks[key]; if (!before || !current || typeof current !== 'object') continue;
    for (const field of Object.keys(before)) if (field !== 't' && !field.startsWith('_') && !Object.hasOwn(current, field)) {
      if (!pendingMarkRemovals[key]) pendingMarkRemovals[key] = {};
      pendingMarkRemovals[key][field] = String(Date.now()) + ':' + (++removalSerial);
    }
  }
  // A later explicit value cancels an unsent removal of that same field.
  for (const [key, fields] of Object.entries(pendingMarkRemovals)) {
    const current = marks[key];
    for (const field of Object.keys(fields || {})) if (current && Object.hasOwn(current, field)) delete fields[field];
    if (!fields || !Object.keys(fields).length) delete pendingMarkRemovals[key];
  }
}
function acknowledgeMarkRemovals(sent) {
  for (const [key, fields] of Object.entries(sent || {})) for (const [field, token] of Object.entries(fields || {})) {
    if (pendingMarkRemovals[key] && pendingMarkRemovals[key][field] === token) delete pendingMarkRemovals[key][field];
    if (pendingMarkRemovals[key] && !Object.keys(pendingMarkRemovals[key]).length) delete pendingMarkRemovals[key];
  }
  try { localStorage.setItem(REMOVAL_KEY, JSON.stringify(pendingMarkRemovals)); } catch (e) { jfWarn('saving pending mark changes in browser storage', e); }
}
// re-review E2 (1 Dec): every tab of one browser shares the one 'jobfinder-marks' key. A tab opened before Delete all my data or Replace everything (its
// served id is an older generation than the id the browser last recorded) must never write its old marks there: another tab or its own reload would read
// them as current and post them back. It keeps them under their own name instead (set aside, never lost), as the load guard does.
const storeMarks = () => {
  const pid = window.JF_PROFILE || '';
  let was = null; try { was = localStorage.getItem('jobfinder-profile'); } catch (e) { was = null; }
  const stale = !!(pid && was && was !== pid);
  localStorage.setItem(stale ? 'jobfinder-marks-other-' + pid : KEY, JSON.stringify(marks));
  localStorage.setItem(REMOVAL_KEY, JSON.stringify(pendingMarkRemovals));
};
const save =() => {
  queueRemovedMarkFields();
  savedMarkSnapshot = copyMarkData(marks);
  try { storeMarks(); }
  catch (e) { jfWarn('saving your marks in browser storage', e); }
  if (window.JF_CTL) {
    const sent = copyMarkData(pendingMarkRemovals), removed = removedFieldList();
    window.JF_CTL.sync(marks, removed, sent).then(r => { if (r && r.ok) acknowledgeMarkRemovals(r.acknowledged); });
  }
};   // when served by Open Job Finder.bat, marks.json is updated live
const syncMarksNow = () => {
  if (!window.JF_CTL || !window.JF_CTL.sync || !window.JF_CTL.sync.now) return Promise.resolve(null);
  const sent = copyMarkData(pendingMarkRemovals), result = window.JF_CTL.sync.now(marks, removedFieldList(), sent);
  return result.then(r => { if (r && r.ok) acknowledgeMarkRemovals(r.acknowledged); return r; });
};
// a job carried from a mark (an old marks.json, a restored backup, a job saved by an older version) may lack the fields a card and the filters read: they get empty defaults first, so one old mark can never stop the script.
// A function declaration (hoisted) with literal defaults only: it runs here, before the consts of the file exist.
function carriedJob(job, extra) {
  return Object.assign({title: '', employer: '', location: '', area: '', market: '', source: '', url: '', apply_url: '', industry: '', category: '', advert: '', responsibilities: '', requirements: '', summary: '', score: 0,
    sources: [], fit: [], concerns: [], found_by: [], people: [], people_via: null, review_reason: '', basis: ''}, job, extra);
}
// saved jobs that the latest search did not return stay in the Saved tab, from the snapshot kept with the mark
for (const m of Object.values(marks)) {
  if ((m.saved || m.applied) && m.job && !D.jobs.some(x => x.key === m.job.key)) D.jobs.push(carriedJob(m.job, {carried: true, new: false}));
}
save();
// opening an advert is recorded (when, how often) for the 'My job search' summary; it does not move the job anywhere
function opened(key) {
  const j = D.jobs.find(x => x.key === key); if (!j || j.bare) return;
  const m = marks[key] || (marks[key] = {});
  const now = Date.now();
  m.opened_at = m.opened_at || now; m.last_opened = now; m.opens = (m.opens || 0) + 1; m.t = now;
  m.info = {title: j.title, employer: j.employer, area: j.area, market: j.market, url: j.url, score: j.score, category: j.category, industry: j.industry};
  save();
}
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const ICON = {
  open: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>',
  save: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 4h12v16l-6-4-6 4z"/></svg>',
  saved: '<svg viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="M6 4h12v16l-6-4-6 4z"/></svg>',
  reject: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  done: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  more: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg>',
  doc: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/></svg>',
  mail: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="1"/><path d="M3 7l9 6 9-6"/></svg>',
  clock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
  search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg>',
  chart: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/></svg>',
  gear: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/></svg>',
  book: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"><path d="M2 4h6a4 4 0 0 1 4 4v13a3 3 0 0 0-3-3H2zM22 4h-6a4 4 0 0 0-4 4v13a3 3 0 0 1 3-3h7z"/></svg>',
  undo: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 4v6h6"/><path d="M3.5 15a9 9 0 1 0 2.1-9.4L3 10"/></svg>',
  people: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/></svg>'
};
// H1: with no source answered the list says so (and offers Try again); with nothing found and nothing decided it says no search has found jobs yet
function neverOrDown() {
  if (D.search_down && D.search_down_kind === 'sites') return [tr('dash.empty.down_h_sites'), tr('dash.empty.down_sites') + ' <a id="retry-search" class="btn small">' + tr('dash.empty.retry') + '</a>'];      // every site answered with a fault of its own: not the internet
  if (D.search_down) return [tr('dash.empty.down_h'), tr('dash.empty.down') + ' <a id="retry-search" class="btn small">' + tr('dash.empty.retry') + '</a>'];
  if (!D.jobs.length && !Object.keys(marks).length) return D.search_answered
    ? [tr('dash.empty.new_h'), tr('dash.empty.no_match')]
    : [tr('dash.empty.never_h'), tr('dash.empty.never')];
  return null;
}
// AZ-6.F5, F6: a search that read nothing keeps the last list; one line says so, with both dates, and it cannot be closed like a tip
function keptNote() {
  const k = D.kept_from;
  if (!k || !k.when) return '';
  const f = {when: k.this_search || '', prev: k.when};
  const text = k.why === 'empty' ? tr('dash.kept.empty', f) : D.search_down_kind === 'sites' ? tr('dash.kept.down_sites', f) : tr('dash.kept.down', f);
  return '<p class="when" id="keptnote" role="status">' + esc(text) + '</p>';
}
// R137-9: the words under an empty New matches list say only what is true: 'decided' only when something was decided; else where the jobs are
function tabCounts() { const c = {}; D.jobs.forEach(j => { const t = tabOf(j); c[t] = (c[t] || 0) + 1; }); return c; }
function newEmpty(c) {
  const decided = (c.saved || 0) + (c.applied || 0) + (c.rejected || 0) + (c.seen || 0);
  if (decided) return tr('dash.empty.new');
  if ((c.low || 0) && !(c.review || 0) && !(c.titleonly || 0)) return tr('dash.empty.new_low', {n: c.low});
  return tr('dash.empty.new_other');
}
const TABS = [      // getters: the words are read when drawn, so a language chosen later shows at once
  {id:'new', get label() { return tr('dash.tab.new'); }, get empty() { return neverOrDown() || [tr('dash.empty.new_h'), newEmpty(tabCounts())]; }},
  {id:'review', get label() { return tr('dash.tab.review'); }, get empty() { return [tr('dash.empty.review_h'), tr('dash.empty.review')]; }},
  {id:'saved', get label() { return tr('dash.tab.saved'); }, get empty() { return [tr('dash.empty.saved_h'), tr('dash.empty.saved')]; }},
  {id:'applied', get label() { return tr('dash.tab.applied'); }, get empty() { return [tr('dash.empty.applied_h'), tr('dash.empty.applied')]; }},
  {id:'seen', get label() { return tr('dash.tab.seen'); }, minor:true, get empty() { return [tr('dash.empty.seen_h'), tr('dash.empty.seen')]; }},
  {id:'titleonly', get label() { return tr('dash.tab.titleonly'); }, minor:true, get empty() { return [tr('dash.empty.titleonly_h'), tr('dash.empty.titleonly')]; }},
  {id:'rejected', get label() { return tr('dash.tab.rejected'); }, minor:true, get empty() { return [tr('dash.empty.rejected_h'), tr('dash.empty.rejected')]; }},
  {id:'low', get label() { return tr('dash.tab.low'); }, minor:true, get empty() { return [tr('dash.empty.low_h'), tr('dash.empty.low')]; }}
];
const st = {tab:'new', area:'', quality:'', intl:'', age:'', q:'', basis:'', source:'', role:'', sort:'score'};
const open = new Set();

// your 'Words I never want' (My job search): a title containing one goes to Rejected at once, unless you saved or
// applied for that job. The next search rejects such jobs too, and the paid LinkedIn searches exclude the words.
let myWords = ((D.learned || {}).manual_excludes || []).slice();
const wordRx = w => new RegExp('(?<![\\wåäö])' + w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '(?![\\wåäö])', 'i');
const myWord = j => myWords.find(w => wordRx(w).test(j.title || '')) || '';
// 'Never show this employer' (a card's Full assessment): its jobs go to Rejected by me at once and employers.json
// excludes it from the next search on. Kept in this browser as well, so the page stays right until that search.
let hiddenEmps = [];
try { hiddenEmps = JSON.parse(localStorage.getItem('jobfinder-hidden-employers') || '[]'); } catch (e) { jfWarn('reading hidden employers from browser storage', e); }
const empHidden = j => { const m = marks[j.key] || {}; return !!j.employer && !m.saved && !m.applied && hiddenEmps.includes(j.employer.toLowerCase()); };
// the full list from employers.json ('excluded'), kept up to date here, for 'Employers I never want to see' (stage 4)
let excludedEmps = (D.employers_excluded || []).slice();
const isHiddenEmp = name => { const k = String(name || '').toLowerCase(); return hiddenEmps.includes(k) || excludedEmps.some(x => x.toLowerCase() === k); };
function hideEmployer(name, on) {
  const k = name.toLowerCase();
  hiddenEmps = hiddenEmps.filter(x => x !== k).concat(on ? [k] : []);
  excludedEmps = excludedEmps.filter(x => x.toLowerCase() !== k).concat(on ? [name] : []);
  try { localStorage.setItem('jobfinder-hidden-employers', JSON.stringify(hiddenEmps)); } catch (e) { jfWarn('saving hidden employers in browser storage', e); }
  if (window.JF_CTL) window.JF_CTL.post('/api/employer', {name: name, hide: on});
  render();
  const n = D.jobs.filter(j => (j.employer || '').toLowerCase() === k).length;
  toast(on ? (n === 1 ? tr('set.emp.hidden_1', {name, n}) : tr('set.emp.hidden_n', {name, n}))
           : tr('set.emp.shown', {name}), () => hideEmployer(name, !on));   // Undo either way
}
function employersHtml() {
  const list = excludedEmps.slice().sort((a, b) => a.localeCompare(b));
  return `<h3 id="employers">${ICON.reject}${tr('set.emp.title', {n: list.length})}</h3>
  <p class="when">${tr('set.emp.left_out')}</p>
  <div class="words emps">${list.length ? list.map(x => `<span class="chip bad">${esc(x)}${/^Example /.test(x) ? ` <span class="when">${tr('set.emp.sample')}</span>` : ''}${window.JF_CTL ? `<a data-hide-emp="${esc(x)}" title="${tr('set.emp.show_again_tip')}">${tr('set.emp.show_again')}</a>` : ''}</span>`).join(' ') : `<span class="when">${tr('set.none_yet')}</span>`}</div>`;
}
function tabOf(j) {
  const m = marks[j.key] || {};
  if (m.applied) return 'applied';
  if (m.rejected) return 'rejected';
  if (m.saved) return 'saved';
  if (myWord(j) || empHidden(j)) return 'rejected';
  if (j.category === LVL.low) return 'low';
  if (m.reviewed) return 'seen';
  if (j.category === LVL.review) return j.basis === 'Insufficient information' ? 'titleonly' : 'review';
  return 'new';    // a match stays here until you Save, Reject or mark it reviewed (the owner, 16 Nov 2026: no 7-day move)
}
// Jobs you have just acted on (reviewed, saved, rejected) stay where they were until you leave the tab, so a job you
// have looked at does not vanish from under you. They show their new state (dimmed, with a chip).
const stay = new Map();
let qSigWas = '';
const REASON_LABEL = {get level() { return tr('dash.reason.level'); }, get field() { return tr('dash.reason.field'); }, get industry() { return tr('dash.reason.industry'); },
  get place() { return tr('dash.reason.place'); }, get employer() { return tr('dash.reason.employer'); }, get pay() { return tr('dash.reason.pay'); },
  get junior() { return tr('dash.reason.junior'); }, get this() { return tr('dash.reason.this'); }};
// the owner's quick pick (30 Nov 2026): one press rejects AND says why; the same six on every Reject. 'place' and 'level' stay known reasons of
// older marks but are not offered: 'junior' (LEARN1, Too junior) is the one level reason, 'pay' the one pay reason (looking.pay_floor, ON06).
const QUICK_REASONS = ['industry', 'employer', 'pay', 'junior', 'field', 'this'];
const LEARNS = ['level', 'field', 'industry', 'employer', 'junior'];          // the reasons that change a score today (jf/matching/learning.py); pay only proposes a pay floor, 'this' teaches nothing
// what the reason is about, stored with the job so learning can use it later: the advert's sector, the employer, the stated pay (none is kept with a job yet), the advert's level, its role type
const reasonCode = (why, j) => ({industry: j.industry, employer: j.employer, pay: j.salary, junior: j.seniority, level: j.seniority, field: j.role_type}[why] || '');
const INTERVIEWED_RE = /interview|offer/i, HEARD_RE = /screening|interview|offer|rejected by employer/i;     // R98-3: 'Second interview' (shown as Interview round 2) counts, as the overall line says
// C13-H4: the stored stage and level words are named ONCE, here; everywhere else the page says ST.applied or LVL.good, and shows them through stageWord / catWord.
const ST = {applied: 'Applied', screening: 'Screening', interview: 'Interview', interview2: 'Second interview', offer: 'Offer', declined: 'Declined by me', withdrawn: 'Withdrawn by me', rejected: 'Rejected by employer', closed: 'Closed'};   //ids-table
const STAGE_ROW = {'Applied': () => tr('stage.applied'), 'Screening': () => tr('stage.screening'), 'Interview': () => tr('stage.interview'), 'Second interview': () => tr('stage.second_interview'), 'Offer': () => tr('stage.offer'), 'Declined by me': () => tr('stage.declined_by_me'), 'Withdrawn by me': () => tr('stage.withdrawn_by_me'), 'Rejected by employer': () => tr('stage.rejected'), 'Closed': () => tr('stage.closed')};   //ids-table
const MAIN_CV = 'Main CV';   //ids-table  the stored label of the main CV; shown through tr('set.cvs.main_cv')
const LVL = {excellent: 'Excellent match', good: 'Good match', potential: 'Potential match', review: 'Manual review', low: 'Not relevant'};   //ids-table
const STAGES = Object.values(ST);
const stageOf = m => { const w = String((m && m.stage) || '').replace(/\s+/g, ' ').trim().toLowerCase(); return STAGES.find(x => x.toLowerCase() === w) || ST.applied; };      // the ONE place a stored stage is read (as the tracker's model.normalise_stage): 'applied', ' Applied' and a word no stage knows ('Phone screen') are the stage Applied; the result is always one of STAGES, so every count, list and finished/live decision agrees
// R44-4: a date is the date on the person's own clock, not the UTC date (after midnight local time the UTC date is still yesterday)
function localDay(d) { return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; }
let today = localDay(new Date());
// AZ-6.F37: the page stays open for days, so `today` follows the clock: render() reads it again, a once-a-minute check redraws when the day changes
// (a follow-up due today becomes due without a reload), and "Followed up" records the day it is pressed. -> true when the day changed.
function refreshToday(now) { const d = localDay(now || new Date()); if (d === today) return false; today = d; return true; }
if (typeof setInterval === 'function' && typeof document !== 'undefined' && document.addEventListener) {
  setInterval(() => { if (refreshToday() && typeof render === 'function') render(); }, 60000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden && refreshToday() && typeof render === 'function') render(); });
}
// a follow-up is due only on a live job: not on an application that was declined, rejected or closed
const CLOSED_STAGE = /Declined|Withdrawn|Rejected|Closed/;
const followDue = m => !!(m.follow_up && m.follow_up <= today && (m.applied || m.saved) && !(m.applied && CLOSED_STAGE.test(stageOf(m))));
const picked = new Set();                         // cards ticked for a bulk action
// 'New since your last visit': the jobs that were not on the dashboard the last time this browser opened it
const sinceVisit = new Set();
let sinceBase = 0;        // N7-07, R137-10: how many jobs were seen before the latest search; 0 = the first search ever: there was no earlier visit, so nothing is 'new since your last visit' (no button, no chip, no filter count: sinceVisit stays empty)
try {
  // The baseline is the set of jobs you had seen BEFORE the latest search and it stays put until the next search, so F5 or a
  // second visit does not empty the list of what is new (18 Nov 2026: the button, the card marker and the statistics tile use it).
  const runId = String(((D.search_log || []).filter(r => !r.trial).slice(-1)[0] || {}).when || '');
  let prev = JSON.parse(localStorage.getItem('jobfinder-seen-keys') || 'null');
  let meta = null;
  try { meta = JSON.parse(localStorage.getItem('jobfinder-seen-meta') || 'null'); } catch (e) { jfWarn('reading the new-job baseline from browser storage', e); }
  if (!Array.isArray(prev) && !(meta && Array.isArray(meta.base))) prev = [];      // U-31: a browser that has never looked: the first search is all new, not 0
  if (meta && meta.run === runId && Array.isArray(meta.base)) prev = meta.base;
  else if (Array.isArray(prev)) { try { localStorage.setItem('jobfinder-seen-meta', JSON.stringify({run: runId, base: prev})); } catch (e) { jfWarn('saving the new-job baseline in browser storage', e); } }
  sinceBase = Array.isArray(prev) ? prev.length : 0;
  if (sinceBase) { const p = new Set(prev); D.jobs.forEach(j => { if (!p.has(j.key) && !j.carried) sinceVisit.add(j.key); }); }
  try { localStorage.setItem('jobfinder-seen-keys', JSON.stringify(D.jobs.map(j => j.key))); } catch (e) { jfWarn('saving the jobs seen at this visit in browser storage', e); }
} catch (e) {}
// The visible 'New since last visit' button on Decide (a filter, not a menu choice): how many, how many of them good
const sinceVisitShown = () => D.jobs.filter(j => sinceVisit.has(j.key) && tabOf(j) === 'new');   // N7-07: what the 'new since your last visit' list holds (New matches); the button and the filter count both use this
function drawNewBtn() {
  const b = document.getElementById('newbtn'); if (!b) return;
  b.style.display = sinceBase ? '' : 'none';      // N7-07: not drawn on the first search ever
  const on = st.age === 'visit', list = D.jobs.filter(j => sinceVisit.has(j.key) && tabOf(j) === 'new');      // N7-07: only the list the button filters (New matches); Needs review is another sub-tab
  const g = list.filter(isGood).length;
  b.className = 'btn' + (on ? ' primary' : ' ghost');
  b.innerHTML = `${tr('dash.newbtn.label')} <b>${list.length}</b>${g ? ` &middot; ${tr('dash.newbtn.good', {n: g})}` : ''}`;
  b.title = on ? tr('dash.newbtn.on_tip') : tr('dash.newbtn.off_tip');
}
function passes(j) {
  if (st.area && (st.area.startsWith('m:') ? j.market !== st.area.slice(2) : j.area !== st.area)) return false;
  if (st.quality && j.category !== st.quality) return false;
  if (st.only === 'potential' && !isPotential(j)) return false;      // U-27: what '+N optional' opens
  if (st.intl && j.intl !== st.intl) return false;
  if (st.age === 'visit' ? !sinceVisit.has(j.key) : st.age && (st.age === 'new') !== j.new) return false;
  if (st.basis && j.basis !== st.basis) return false;
  if (st.role && j.role_type !== st.role) return false;
  if (st.source && !j.sources.some(s => s.source.split(' (')[0] === st.source) && j.source.split(' (')[0] !== st.source) return false;
  if (st.q) {
    const hay = (j.title + ' ' + j.employer + ' ' + j.location + ' ' + j.industry + ' ' + j.source + ' ' + j.fit.join(' ') + ' ' + j.concerns.join(' ') + ' ' + j.summary).toLowerCase();
    if (!st.q.split(/\s+/).every(w => hay.includes(w))) return false;
  }
  return true;
}
const filtering = () => !!(st.area || st.quality || st.intl || st.age || st.q || st.basis || st.source || st.role || st.only);
// A country named in English (the packs and the person's own typing) said in the language in force, from the browser's own region names (Intl.DisplayNames, no word list of ours);
// a name it cannot place stays as it was written, and English is never changed.
let countryCodes = null;
const countryName = c => {
  if (typeof c !== 'string' || !c || I18N.language === 'en-GB') return c;
  try {
    if (!countryCodes) {
      countryCodes = {};
      const en = new Intl.DisplayNames(['en-GB'], {type: 'region'});
      for (let a = 65; a <= 90; a++) for (let b = 65; b <= 90; b++) { const code = String.fromCharCode(a, b); let n; try { n = en.of(code); } catch (e) { continue; } if (n && n !== code) countryCodes[n.toLowerCase()] = code; }
    }
    const code = countryCodes[c.trim().toLowerCase()];
    return code ? new Intl.DisplayNames([I18N.language], {type: 'region'}).of(code) : c;
  } catch (e) { return c; }
};
// R136-1: the Scoring tab is not there for a profile that scores by its own roles (G3), so the link to it is made only where it opens something
function lkScoringLink(ownRoles) {
  return ownRoles ? '' : `<p><a href="#" class="btn" data-stab="scoring">${esc(tr('set.lk.adv_open'))}</a></p>`;
}
// R136-4: what a job you added says about itself: 'scored' (assessed at once from the advert), 'not_found' (a search ran and did not list it), else 'next' (waits for the next search)
function addedChip(j, m, lastRun) {
  if (j.score !== undefined && j.basis && j.basis !== 'Not yet assessed' && j.basis !== 'Outside your search area') return 'scored';
  return m.added_at && lastRun > m.added_at ? 'not_found' : 'next';
}
// The engine writes its reason lines, calculation labels and role types in English: said in the language in force by the line itself (English is never changed).
const reasonRules = [
  [/^Leads a team or sits in the leadership group$/, () => tr('reason.leads_team')],
  [/^Owns a P&L$/, () => tr('reason.owns_pnl')],
  [/^Owns a budget or revenue target$/, () => tr('reason.owns_budget')],
  [/^On your preferred-employer list$/, () => tr('reason.preferred')],
  [/^No team leadership described$/, () => tr('reason.no_team')],
  [/^Little strategic responsibility described$/, () => tr('reason.little_strategy')],
  [/^No P&L or budget ownership mentioned$/, () => tr('reason.no_pnl')],
  [/^Unknown: the advert does not say whether the role owns a P&L or budget$/, () => tr('reason.unknown_pnl')],
  [/^Unknown: the advert does not name its industry$/, () => tr('reason.unknown_industry')],
  [/^Outside your core industries \(scored a little lower\)$/, () => tr('reason.outside_industries')],
  [/^The advert names none of your core experience areas$/, () => tr('reason.no_core_areas')],
  [/^No advert text was available - open the advert to judge it yourself$/, () => tr('reason.no_text')],
  [/^Only a short extract of the advert was available$/, () => tr('reason.short_extract')],
  [/^International responsibility in the advert: (.*)$/, m => tr('reason.intl_stated', {x: m[1]})],
  [/^Commercial leadership: (.*)$/, m => tr('reason.commercial', {x: m[1]})],
  [/^Strategic responsibility: (.*)$/, m => tr('reason.strategic', {x: m[1]})],
  [/^Industry: (.*)$/, m => tr('reason.industry', {x: m[1]})],
  [/^Matches your experience in (.*)$/, m => tr('reason.matches_exp', {x: m[1]})],
  [/^International scope unclear - (.*)$/, m => tr('reason.scope_unclear', {x: m[1]})],
  [/^International scope uk-domestic - (.*)$/, m => tr('reason.scope_domestic', {x: m[1]})],
  [/^Mid-level commercial title$/, () => tr('reason.mid_title')],
  [/^The advert says individual contributor \(no direct reports\)$/, () => tr('reason.contributor')],
  [/^Industry outside your core sectors$/, () => tr('reason.industry_out')],
  [/^Industry outside your core sectors \((.*)\)$/, m => tr('reason.industry_out_x', {x: m[1]})],
  [/^Location not known - check it in the advert$/, () => tr('reason.place_unknown')],
  [/^The title names a role you asked for$/, () => tr('reason.title_named')],
  [/^The title is close to a role you asked for$/, () => tr('reason.title_close')],
  [/^The title has (.*), which is not in your CV or roles$/, m => tr('reason.title_extra', {x: m[1]})],
  [/^The title is your kind of job, without the field words you gave$/, () => tr('reason.title_kind')],
  [/^A job like yours, in a field your CV does not mention$/, () => tr('reason.title_kind_cv')],
  [/^The job is next to the roles you asked for$/, () => tr('reason.title_next')],
  [/^The job is a (.*), not one of the roles you asked for$/, m => tr('reason.title_other', {x: m[1]})],
  [/^The advert talks about your field: (.*)$/, m => tr('reason.field_talks', {x: m[1]})],
  [/^The advert shares part of your field: (.*)$/, m => tr('reason.field_part', {x: m[1]})],
  [/^The advert talks about your field$/, () => tr('reason.field_talks_bare')],
  [/^The advert shares part of your field$/, () => tr('reason.field_part_bare')],
  [/^The advert shares no word of your field, only words every advert has$/, () => tr('reason.field_none')],
  [/^Ranked on title, level and place$/, () => tr('reason.thin_a')],
  [/^Add your CV or entries to rank on fit$/, () => tr('reason.thin_b')],
  [/^The advert is not in the language of your CV: ranked on title, level and place$/, () => tr('reason.other_language')],
  [/^In a place you chose$/, () => tr('reason.place_ok')],
  [/^Remote or no place stated$/, () => tr('reason.place_remote')],
  [/^Not in a place you chose \((.*)\)$/, m => tr('reason.place_not', {x: m[1]})],
  [/^The description is very short \((\d+) characters\) and may be incomplete$/, m => tr('reason.very_short', {n: m[1]})],
];
const reasonLevel = {'entry': () => tr('reason.lvl_entry'), 'junior': () => tr('reason.lvl_junior'), 'mid': () => tr('reason.lvl_mid'), 'mid-level': () => tr('reason.lvl_mid'), 'senior': () => tr('reason.lvl_senior'), 'lead': () => tr('reason.lvl_lead'), 'top': () => tr('reason.lvl_top'), 'top-level': () => tr('reason.lvl_top')};
const reasonSay = x => {
  if (typeof x !== 'string' || !x || I18N.language === 'en-GB') return x;
  const lv = /^The advert asks for an? (.*) level, (above|below) yours \((.*)\)$/.exec(x);
  if (lv && reasonLevel[lv[1]] && reasonLevel[lv[3]]) return lv[2] === 'above' ? tr('reason.level_above', {a: reasonLevel[lv[1]](), u: reasonLevel[lv[3]]()}) : tr('reason.level_below', {a: reasonLevel[lv[1]](), u: reasonLevel[lv[3]]()});
  if (/^The level of the advert is your level$/.test(x)) return tr('reason.level_same');
  for (const [rx, f] of reasonRules) { const m = rx.exec(x); if (m) return f(m); }
  return x;
};
const calcWords = {
  'role fit': () => tr('calc.rolefit'), 'field fit': () => tr('calc.fieldfit'), 'level fit': () => tr('calc.levelfit'), 'how much of the advert was read': () => tr('calc.read'),
  'team leadership': () => tr('calc.team'), 'commercial leadership': () => tr('calc.commercial'), 'strategic responsibility': () => tr('calc.strategic'),
  'P&L or budget': () => tr('calc.pnl'), 'international scope': () => tr('calc.intl'), 'matches your CV': () => tr('calc.cv'),
  'industry (none found)': () => tr('calc.industry_none'),
  'not in a place you chose: not shown as a match': () => tr('calc.step_place'),
  'regional lead title': () => tr('calc.t_reg'), 'mid-level title': () => tr('calc.t_low'),
  'Your own roles': () => tr('calc.rt_own'), 'Regional commercial leadership': () => tr('calc.rt_regional'),
  'Senior functional leadership': () => tr('calc.rt_senior'), 'Technology leadership': () => tr('calc.rt_tech'), 'Mid-level commercial role': () => tr('calc.rt_mid'), 'Not known yet': () => tr('calc.rt_unknown'),
  'Level in the title': () => tr('calc.sn_title'), 'Level from the years asked': () => tr('calc.sn_years'), 'Not stated': () => tr('calc.sn_none'),
  'Mid-level': () => tr('calc.sn_mid'),
  'Confirmed': () => tr('calc.in_confirmed'), 'Unclear': () => tr('calc.in_unclear'), 'UK-domestic': () => tr('calc.in_domestic'),
};
const calcSay = x => {
  if (typeof x !== 'string' || !x || I18N.language === 'en-GB') return x;
  if (calcWords[x]) return calcWords[x]();
  let m = /^seniority \((.*)\)$/.exec(x); if (m) return tr('calc.seniority_x', {x: calcSay(m[1])});
  m = /^industry \((.*)\)$/.exec(x); if (m) return tr('calc.industry_x', {x: m[1]});
  m = /^role fit ([\d.]+) x field fit ([\d.]+) x level fit ([\d.]+) x advert read ([\d.]+)$/.exec(x); if (m) return tr('calc.step_product', {r: m[1], f: m[2], l: m[3], c: m[4]});
  return x;
};
// The card's summary and the reason it waits in Needs review are English sentences made by the engine (jf/web/page.py summary(), jf/matching): said in the language in force.
const sumWhy = w => { const m = /^the description is very short \((\d+) characters\) and may be incomplete$/.exec(w);
  return m ? tr('sum.very_short', {n: m[1]}) : ({'it looks cut off': () => tr('sum.cut_off'), 'no job description was found in the saved page': () => tr('sum.no_description'),
    "the saved page holds only the start of the description (it ends with '\u2026see more')": () => tr('sum.only_start'), 'listed on a saved search page - title only': () => tr('sum.title_only_page'),
    'only the link was imported': () => tr('sum.only_link')}[w] || (() => w))(); };
const sumRules = [
  [/^Only the link was imported, so there is nothing to assess yet\. Open the advert and save the page \(Ctrl\+S\) into the import folder, or add its description with Add a job on the dashboard\.$/, () => tr('sum.link_only') + ' ' + tr('sum.link_only2')],
  [/^Only part of the advert was saved \((.*)\), so it has not been fully assessed - save the whole advert to get a complete assessment\.$/, m => tr('sum.part_saved', {why: sumWhy(m[1])}) + ' ' + tr('sum.part_saved2')],
  [/^Only the title or a short extract was available, so it has not been assessed against your CV\.$/, () => tr('sum.not_assessed')],
  [/^Only a short extract of the advert was available; it was assessed on that extract and your CV\.$/, () => tr('sum.extract_assessed')],
  [/^The advert states international responsibility\.$/, () => tr('sum.intl_states')],
  [/^The advert does not make clear whether the role is international - check before applying\.$/, () => tr('sum.intl_unclear')],
  [/^International responsibility is not stated in the advert\.$/, () => tr('sum.intl_not_stated')],
];
const sumSay = x => {
  if (typeof x !== 'string' || !x || I18N.language === 'en-GB') return x;
  const head = /^(A role|A regional commercial leadership role|A senior leadership role)(?: in ([^.]*))?\.(?: (.*))?$/s.exec(x);
  if (head) {
    const role = {'A role': () => tr('sum.role'), 'A regional commercial leadership role': () => tr('sum.role_regional'), 'A senior leadership role': () => tr('sum.role_senior')}[head[1]]();
    return role + (head[2] ? tr('sum.role_in', {industry: head[2]}) : '') + '.' + (head[3] ? ' ' + sumSay(head[3]) : '');
  }
  for (const [rx, f] of sumRules) { const m = rx.exec(x); if (m) return f(m); }
  return x;
};
const reviewSay = x => {
  if (typeof x !== 'string' || !x || I18N.language === 'en-GB') return x;
  const one = {'scored from a short extract: the full advert text was not read': () => tr('rev.short_extract'), 'details needed: only the link was imported': () => tr('rev.link_only'),
    'insufficient information': () => tr('rev.insufficient'), 'international scope unclear': () => tr('rev.intl_unclear'),
    'international scope disputed: the advert text suggests yes, the AI reading says UK-domestic': () => tr('rev.intl_disputed')};
  return x.split('; ').map(p => { if (one[p]) return one[p](); const m = /^the advert names only the country \((.*)\) - check it is in or near (.*)$/.exec(p); if (m) return tr('rev.country_only', {where: m[1], market: m[2]}); const o = /^the advert says (.*): check it is in or near one of your places$/.exec(p); return o ? tr('rev.other_place', {where: o[1]}) : p; }).join('; ');
};
// How the score was reached: every part, then every step that changed it (caps, outside telecom, local AI, learning).
// The weights and the outside-telecom rule are on the settings page (What I'm looking for > Scoring).
// A-5: the 'How it was assessed' line says what was read (the full advert or a short extract, with or without a CV) and agrees with the score beside it
function basisLine(j) {
  if (j.basis === 'Not yet assessed') return tr('dash.card.basis_not_yet');
  if (j.basis === 'Insufficient information') return tr('dash.card.basis_thin');
  if (j.basis === 'Local AI + rules') return tr('dash.card.basis_ai');
  if (j.basis === 'Rule-based, short extract only') return tr('dash.card.basis_extract');
  return j.cv_assessed === false ? tr('dash.card.basis_rules_nocv') : tr('dash.card.basis_rules');
}
function calcHtml(j) {
  const c = j.calc;
  if (!c || !c.parts || !c.parts.length) return '';
  const sum = c.parts.reduce((s, p) => s + p[1], 0);
  // A total is printed only when it is the real starting point of the steps: the parts of an older score are added, the parts of the
  // newer score are multiplied (role fit x field fit x level fit x advert read), and a sum printed beside a product is a wrong number.
  const adds = (c.steps && c.steps.length ? c.steps[0][1] : j.score) === sum;
  const parts = c.parts.filter(p => p[1]).map((p, i) => `${i ? (adds ? '+ ' : '&times; ') : ''}${esc(calcSay(p[0]))} ${p[1]}`).join('<br>') || tr('dash.calc.nothing');
  const steps = (c.steps || []).map(s => `<br><span class="cstep">${esc(calcSay(s[0]))}: ${s[1]} &rarr; ${s[2]}</span>`).join('');
  return `<section class="dsec"><h5>${tr('dash.calc.head')}</h5><div class="calc">${parts}${adds ? `<br><b>= ${sum}</b>` : ''}${steps}
    <br><b class="final">${tr('dash.calc.final', {n: j.score})}</b></div>
    <p class="when">${tr('dash.calc.weights')}</p></section>`;
}
// 'Best match first': within each match level, jobs where you know someone (or know someone at the recruiter) come
// first - a warm introduction beats a cold application at your level (the owner, 16 Nov 2026). A good match where you know
// someone never jumps above an excellent one.
const LEVEL = {[LVL.excellent]: 0, [LVL.good]: 1, [LVL.potential]: 2, [LVL.review]: 3, [LVL.low]: 4};
const knows = j => (j.people && j.people.length) || (j.people_via && j.people_via.people && j.people_via.people.length) ? 1 : 0;
// CV7 (30 Nov 2026): a match whose title is only near a role you asked for (same title word, another field) comes after every clear match,
// whatever its level; the same order as jf.matching.list_order. Never hidden.
const nearLast = j => (LEVEL[j.category] ?? 5) <= LEVEL[LVL.potential] ? (j.near_role ? 1 : 0) : 2;
function sorted(list) {
  const by = {
    score: (a, b) => Number(!!a.older_posting) - Number(!!b.older_posting) || nearLast(a) - nearLast(b) || (LEVEL[a.category] ?? 5) - (LEVEL[b.category] ?? 5) || knows(b) - knows(a) || (a.sector_preference ?? 1) - (b.sector_preference ?? 1) || b.score - a.score,
    date: (a, b) => (b.published || '').localeCompare(a.published || '') || b.score - a.score,
    employer: (a, b) => a.employer.localeCompare(b.employer) || b.score - a.score,
    location: (a, b) => a.area.localeCompare(b.area) || b.score - a.score
  }[st.sort];
  return [...list].sort(by);
}
const niceDate = d => { if (!d) return ''; const x = new Date(d + 'T00:00:00'); return isNaN(x) ? d : x.toLocaleDateString(I18N.language || 'en-GB', {day:'numeric', month:'short', year:'numeric'}); };

// The advert itself, on the card: Job Finder already holds the full text for almost every job, so there is no need
// to open LinkedIn just to read it. Short lines without a full stop are shown as headings.
const reading = new Set();
const advertReads = new Map();
const advertLength = j => j.advert_length ?? (j.advert || '').length;
const advertPreview = j => j.advert_preview ?? j.advert ?? '';
const canReadAdvert = j => advertLength(j) >= 400 && (!!j.advert || !!window.JF_CTL);
function fetchAdvert(j) {
  if (j.advert) return Promise.resolve(j.advert);
  const prior = advertReads.get(j.key);
  if (prior?.pending || prior?.text) return prior.promise;
  const state = {pending: true, text: ''};
  state.promise = window.JF_CTL.post('/api/job/advert', {key: j.key}).then(r => {
    state.text = r?.ok && typeof r.advert === 'string' ? r.advert : '';
    return state.text;
  }).catch(err => { jfWarn('reading the saved advert', err); return ''; }).finally(() => { state.pending = false; });
  advertReads.set(j.key, state);
  return state.promise;
}
function readAdvert(j) {
  fetchAdvert(j).finally(() => { if (reading.has(j.key)) render(); });
  render();
}
function toggleAdvert(j) {
  if (!j || !canReadAdvert(j)) return;
  if (reading.delete(j.key)) { render(); return; }
  reading.add(j.key);
  opened(j.key);
  readAdvert(j);
}
function siteOf(j) {
  if (/^https?:\/\/(?:[^./:?#]+\.)*linkedin\.com(?=[:/?#]|$)/i.test(j.url || '')) return 'LinkedIn';
  const source = (j.sources || []).find(s => s.url && s.url === j.url)?.source || j.source || 'the site';
  if (/^Added by you \(/.test(source)) return source.slice(14, -1);
  return source.split(' + ')[0].split(' (')[0];
}
function advertHtml(j) {
  const state = advertReads.get(j.key);
  const text = j.advert || state?.text;
  if (!text && state?.pending) return `<div class="advert" role="status">${esc(tr('job.copy.loading'))}</div>`;
  if (!text) return `<div class="advert"><p class="when" role="alert">${esc(tr('load.failed'))}</p><button class="btn small" data-read-again="1">${esc(tr('load.try_again'))}</button></div>`;
  const lines = text.split('\n').map(l => l.trim()).filter(Boolean);
  const body = lines.map(l => {
    const bullet = /^[•\-\*·▪●]\s*/.test(l);
    const text = esc(l.replace(/^[•\-\*·▪●]\s*/, ''));
    if (bullet) return `<li>${text}</li>`;
    if (l.length <= 70 && !/[.!?,;]$/.test(l) && lines.length > 3) return `<h5>${text}</h5>`;
    return `<p>${text}</p>`;
  }).join('').replace(/(<li>.*?<\/li>)+/g, m => `<ul>${m}</ul>`);
  return `<div class="advert"><div class="adhead"><b>${tr('dash.advert.head')}</b> <span class="when">${tr('dash.advert.as_published', {s: esc(siteOf(j))})}${j.published ? ', ' + esc(niceDate(j.published)) : ''}</span>
    <a href="${esc(j.url)}" target="_blank" rel="noopener">${tr('dash.advert.original')}</a></div>${body}</div>`;
}
// 'You know 2 people' beside the employer's name: a warm introduction is the strongest lead a card can carry
function knowHtml(j) {
  const own = j.people || [], via = j.people_via ? j.people_via.people : [];
  if (!own.length && !via.length) return D.network && D.network.skipped && !D.network.total ? `<button class="btn small ghost know hint" data-bcgo="contacts">${tr('dash.know.add')}</button>` : '';
  const tip = esc(own.concat(via).map(p => p.name + ' - ' + p.position + ', ' + p.company).join('\n'));
  const txt = own.length ? (own.length === 1 ? tr('dash.know.own_one') : tr('dash.know.own_many', {n: own.length})) : tr('dash.know.via', {n: via.length, f: esc(j.people_via.firm)});
  return `<span class="know" title="${tip}">${ICON.people}${txt}</span>`;
}
// ---- The job card (audit 13 H3): card(j) is one template string, the most-seen thing in the product; its words and rules are in the helpers above it
const catWord = c => ({[LVL.excellent]: tr('dash.cat.excellent'), [LVL.good]: tr('dash.cat.good'), [LVL.potential]: tr('dash.cat.potential'), [LVL.review]: tr('dash.cat.review'), [LVL.low]: tr('dash.cat.low')})[c] || (c === 'Added by you' ? tr('stat.grp.added') : tr('dash.lvl.other'));   // R132-1: a stored word that is not a level is never shown raw (English in a Swedish profile)
// AZ-AUDIT 1.13: the international-scope chip only for a place where the person asked that the role covers several countries (needs_intl), and only when not confirmed
// 8a118807 note: why a card shows no duties or requirements: an added job not yet assessed; little or none of the advert's text read (title only, short extract); else an advert that does not head them
const fromAdvertLine = j => j.added && (j.basis === 'Not yet assessed' || j.basis === 'Outside your search area') ? tr('dash.card.not_assessed') : (j.basis === 'Insufficient information' || j.basis === 'Rule-based, short extract only') ? tr('dash.card.little_text') : tr('dash.card.no_separate');
const scopeChip = (j, markets) => j.intl === 'Confirmed' || j.added || !((markets || {})[j.market] || {}).needs_intl ? null : ['warn', tr('dash.card.intl_unclear')];
function card(j) {
  const m = marks[j.key] || {}, q = j.category[0];
  const judging = JUDGE_TABS.has(st.tab);
  const decideActions = judging && !j.bare && !m.applied && !m.rejected;
  // fewer chips (declutter, 16 Nov 2026): the score ring's colour already says Excellent / Good / Potential, the
  // international scope is shown only where the person asked for it and it is NOT confirmed, and how it was assessed is in Full assessment > Details
  const intl = scopeChip(j, D.markets);
  const chips = [];
  if (j.category === LVL.review || j.category === LVL.low)
    chips.push(`<span class="chip ${q === 'M' ? 'warn' : ''}">${j.category === LVL.review ? (j.basis === 'Insufficient information' ? tr('dash.card.no_full_advert', {add: tr('vocab.add_a_job')}) : tr('dash.card.needs_review')) : tr('dash.cat.low')}</span>`);
  if (j.new && !m.applied) chips.push(`<span class="chip new">${tr('dash.card.new')}</span>`);
  if (j.country_only) chips.push(`<span class="chip warn" title="${esc(j.location)}">${tr('dash.card.country_only')}</span>`);      // MATCH-TRUST: the town is unknown, the job keeps its group
  if (intl) chips.push(`<span class="chip ${intl[0]}">${intl[1]}</span>`);
  if (j.preferred) chips.push(`<span class="chip good">${tr('dash.card.preferred')}</span>`);
  if (myWord(j) && !m.saved && !m.applied) chips.push(`<span class="chip bad">${tr('dash.card.exclude_word', {w: esc(myWord(j))})}</span>`);
  if (j.learned < 0) { const nl = D.jobs.filter(x => likeRejected(j.key, x)).length;      // the jobs behind the note open as a list
    chips.push(nl ? `<button class="chip warn chipbtn" data-drill="${esc(JSON.stringify({title: tr('dash.card.drill_like', {title: j.title}), like: j.key}))}" title="${tr('dash.card.lowered_click', {pts: -j.learned, jobs: jobsN(nl)})}">${tr('dash.card.similar_to', {jobs: jobsN(nl), pts: j.learned})}</button>`
      : `<span class="chip warn" title="${tr('dash.card.lowered_see', {pts: -j.learned})}">${tr('dash.card.like_rejected', {pts: j.learned})}</span>`); }
  if (j.earlier && j.earlier.status) { const e = j.earlier, f = {emp: esc(e.employer || tr('dash.card.employer_not_stated')), d: e.day ? niceDate(e.day) : ''};      // AZ-6.F2: a repost of a job you decided on
    chips.push(`<span class="chip warn" title="${tr('dash.card.earlier_tip')}">${e.status === 'applied' ? tr('dash.card.earlier_applied', f) : e.status === 'rejected' ? tr('dash.card.earlier_rejected', f) : tr('dash.card.earlier_saved', f)}</span>`); }
  if (j.maybe_same) chips.push(`<span class="chip warn" title="${tr('dash.card.maybe_same_tip')}">${tr('dash.card.maybe_same', {t: esc(j.maybe_same)})}</span>`);
  if (j.learned > 0) chips.push(`<span class="chip good" title="${tr('dash.card.raised', {pts: j.learned})}">${tr('dash.card.like_kept', {pts: j.learned})}</span>`);
  // a job you added: waiting for the next search, or (if a search has run since and did not list it under this name)
  // said plainly, so the card never claims to be waiting for ever
  const lastRun = Date.parse(((D.search_log || []).slice(-1)[0] || {}).when || '') || 0;
  if (j.added) { const ac = addedChip(j, m, lastRun);      // R136-4: one truth: a card scored at once does not also say it waits for the next search
    chips.push(ac === 'not_found' ? `<span class="chip warn" title="${tr('dash.card.added_not_found_tip')}">${tr('dash.card.added_not_found')}</span>`
      : ac === 'scored' ? `<span class="chip good" title="${tr('dash.card.added_scored_tip')}">${tr('dash.card.added_scored')}</span>`
      : `<span class="chip new" title="${tr('dash.card.added_next_tip')}">${tr('dash.card.added_next')}</span>`); }
  else if (j.carried) chips.push(`<span class="chip warn" title="${tr('dash.card.closed_tip')}">${tr('dash.card.may_closed')}${m.t ? tr('dash.card.last_seen', {d: esc(niceDate((m.info && m.info.last_seen ? String(m.info.last_seen).slice(0, 10) : localDay(new Date(m.t)))))}) : ''}</span>`);
  if (sinceVisit.has(j.key) && !m.applied) chips.push(`<span class="chip new" title="${tr('dash.card.since_visit_tip')}">${tr('dash.card.since_visit')}</span>`);
  if (m.applied && stageOf(m) !== ST.applied) chips.push(`<span class="chip good">${esc(stageWord(stageOf(m)))}</span>`);
  if (m.follow_up && (m.applied || m.saved) && !(m.applied && CLOSED_STAGE.test(stageOf(m)))) chips.push(`<span class="chip ${followDue(m) ? 'bad' : ''}">${tr('dash.card.follow_up_chip', {d: esc(niceDate(m.follow_up))})}</span>`);
  if (m.applied) chips.push(`<span class="chip good">${tr('dash.card.applied_chip', {d: esc(niceDate(m.applied_at))})}</span>`);
  const me = mailFor(j.key)[0];
  if (me) chips.push(`<span class="chip ${me.kind === 'rejected' ? 'bad' : 'good'}" title="${esc(me.from + ': ' + me.subject)}">${tr('dash.card.email_chip', {d: esc(niceDate(me.date)), k: MAIL_KIND[me.kind] || me.kind})}</span>`);
  if (m.saved && !m.applied) chips.push(`<span class="chip new">${tr('vocab.saved')}</span>`);
  { const mc = fpMeetsChip(j); if (mc) chips.push(mc); }       // S74 E1: the Meets line replaces the old Tailor must-haves chip
  if (m.tailored) chips.push(`<a class="chip good" data-cv-made href="#/experience/made?job=${encodeURIComponent(j.key)}" title="${esc(tr('dash.card.tailored_open'))}">${tr('dash.card.cv_made', {d: esc(niceDate(m.tailored.at))})}</a>`);      // S31: the chip is the door to Made for jobs, naming no folder
  { const ld = (D.letters || {})[j.key] || (D.letters || {})[((j.title || '').trim() + '|' + (j.employer || '').trim()).toLowerCase()];
    if (ld) chips.push(`<a class="chip good" href="/setup?letter=1&title=${encodeURIComponent(j.title || '')}&employer=${encodeURIComponent(j.employer || '')}&key=${encodeURIComponent(j.key || '')}" target="_blank" rel="noopener" title="${esc(tr('dash.card.letter_made_tip'))}">${tr('dash.card.letter_made', {d: esc(niceDate(ld))})}</a>`); }      // J-M7: like CV made, the card says a letter exists and opens it
  if (m.opened_at && !m.applied) chips.push(`<span class="chip" title="${tr('dash.card.opened_tip', {n: m.opens || 1})}">${tr('dash.card.opened', {d: esc(niceDate(localDay(new Date(m.opened_at))))})}</span>`);
  if (m.rejected) chips.push(`<span class="chip bad">${tr('dash.card.rejected_by_you')}</span>`);
  if (empHidden(j)) chips.push(`<span class="chip bad">${tr('dash.card.employer_hidden')}</span>`);
  const age = j.published ? Math.floor((new Date(today) - new Date(j.published)) / 864e5) : 0;
  if (!j.published && (j.last_published || j.source_listed)) chips.push(`<span class="chip warn">${tr('dash.card.original_date_unknown')}</span>`);
  if (age > 60) chips.push(`<span class="chip warn" title="${tr('dash.card.old_tip', {d: esc(niceDate(j.published))})}">${tr('dash.card.old', {n: Math.round(age / 30)})}</span>`);
  if (m.reviewed && !m.saved && !m.rejected) chips.push(`<span class="chip">${tr('vocab.not_now')}</span>`);
  // Once a rejection is recorded, the Rejected list can still edit its reason.
  const why = m.rejected && (st.tab === 'rejected' || !stay.has(j.key)) ? `<div class="whyrow"><b>${tr('vocab.why')}</b>` + QUICK_REASONS.concat(m.reason === 'place' ? ['place'] : []).map(k =>
    `<button class="btn small${m.reason === k ? ' on' : ''}" data-why="${k}" data-key="${esc(j.key)}">${REASON_LABEL[k]}</button>`).join('') + '</div>' : '';
  const li = (a, n) => a.slice(0, n).map(x => `<li>${esc(reasonSay(x))}</li>`).join('');
  const isOpen = open.has(j.key);
  const shownFit = isOpen ? j.fit.length : 4, shownCon = isOpen ? j.concerns.length : 3;
  const hidden = Math.max(0, j.fit.length - 4) + Math.max(0, j.concerns.length - 3);
  const src = j.sources.length ? j.sources : [{source: j.source, url: j.url}];
  const srcLinks = src.map(s => s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.source)}</a>` : esc(s.source)).join(', ');
  const ai = j.ai ? esc(j.ai).replace(/ (For:)/, '<br><b>' + tr('dash.card.for') + '</b>').replace(/ (Against:)/, '<br><b>' + tr('dash.card.against') + '</b>') : '';
  const moved = stay.has(j.key) && tabOf(j) !== stay.get(j.key);
  // applied or saved: where it stands, a follow-up date and your own note (kept in marks.json, in the CSV report)
  const track = (m.applied || m.saved) ? `<div class="track">
   ${m.applied ? `<label title="${AFN ? tr('dash.card.applied_on_tip_af', {af: esc(AFN)}) : tr('dash.card.applied_on_tip')}">${tr('dash.card.applied_on')} <input type="date" data-track="applied_at" value="${esc(m.applied_at || '')}"></label>` : ''}
   ${m.applied ? `<label>${tr('dash.card.stage')} <select data-track="stage">${STAGES.map(s => `<option value="${esc(s)}"${stageOf(m) === s ? ' selected' : ''}>${esc(stageWord(s))}</option>`).join('')}</select></label>` : ''}
   <label>${tr('dash.card.follow_up_on')} <input type="date" data-track="follow_up" value="${esc(m.follow_up || '')}"></label>${followDue(m) && !fuAsk.has(j.key) ? fuBtns(j.key) : ''}
   <label class="note">${tr('dash.card.note')} <input type="text" data-track="note" maxlength="500" placeholder="${tr('dash.card.note_ph')}" value="${esc(m.note || '')}"></label>${fuAsk.has(j.key) && !m.applied ? fuAskHtml(j.key) : ''}</div>` : '';
  const head = `<div class="head"><input type="checkbox" class="pick" title="${tr('dash.card.select_bulk')}"${picked.has(j.key) ? ' checked' : ''}><div class="scwrap"><div class="score" title="${esc(tr('dash.card.score_tip', {cat: catWord(j.category), n: j.score}))}">${j.score}</div><div class="scword">${esc(catWord(j.category))}</div></div>
   <div class="hinfo">
    <h3>${j.url ? `<a href="${esc(j.url)}" target="_blank" rel="noopener">${esc(jobTitle(j))}</a>` : esc(jobTitle(j))}</h3>
    <div class="emp"><span class="ename">${esc(j.employer || tr('dash.card.employer_not_stated'))}</span>${knowHtml(j)}</div>
    <div class="meta">${esc(j.location || j.area)}${j.published ? ' · ' + tr('dash.card.published', {d: esc(niceDate(j.published))}) : ''} ${!j.url && /added by you/i.test(j.source || '') ? '' : ' · ' + tr('dash.card.via', {s: esc(j.source.split(' + ')[0].split(' (')[0])})}${j.sources.length > 1 ? ' ' + tr('dash.card.more_sources', {n: j.sources.length - 1}) : ''}</div>
    <div class="chips">${chips.join('')}</div>${decideActions ? '' : cvRow(j)}${why}
   </div></div>`;
  const notNowBtn = c => m.applied ? '' : `<button class="btn${c}${m.reviewed ? ' on' : ''}" data-act="reviewed" title="${tr('dash.card.not_now_tip')}">${ICON.done}${tr('vocab.not_now')}</button>`;
  const appliedBtn = c => `<button class="btn ok${c}${m.applied ? ' on' : ''}" data-act="applied" title="${tr('dash.card.applied_tip')}">${ICON.done}${m.applied ? tr('dash.card.applied') : tr('vocab.i_applied')}</button>`;
  const cls = `card q-${q}${isOpen ? ' open' : ''}${moved ? ' moved' : ''}${picked.has(j.key) ? ' picked' : ''}`;
  const fullBtn = `<button class="btn ghost fullbtn" data-act="toggle" title="${tr('dash.card.full_tip')}">${isOpen ? tr('dash.card.hide_full') : hidden ? (hidden === 1 ? tr('dash.card.full_one', {n: hidden}) : tr('dash.card.full_many', {n: hidden})) : tr('dash.card.full')}${ICON.more}</button>`;
  const openAdvert = j.url ? `<a class="btn" href="${esc(j.url)}" target="_blank" rel="noopener">${ICON.open}${tr('dash.card.open_on', {s: esc(siteOf(j))})}</a>` : '';
  const hasText = canReadAdvert(j);
  const readBtn = hasText ? `<button class="btn primary" data-read="1" title="${tr('dash.card.read_tip')}">${ICON.book}${reading.has(j.key) ? tr('dash.card.hide_advert') : tr('dash.card.read_advert')}</button>`
    : j.url ? `<a class="btn primary" href="${esc(j.url)}" target="_blank" rel="noopener">${ICON.open}${tr('dash.card.open_advert')}</a>`
    : j.added || /added by you/i.test(j.source || '') ? `<span class="when" title="${tr('dash.card.no_link_tip')}">${tr('dash.card.no_link')}</span>`
    : `<span class="when" title="${tr('dash.card.no_advert_tip')}">${tr('dash.card.no_advert')}</span>`;
  const saveBtn = `<button class="btn${m.saved && !m.applied ? ' on' : ''}" data-act="saved" title="${tr('dash.card.save_tip')}">${m.saved ? ICON.saved + tr('vocab.saved') : ICON.save + tr('vocab.save')}</button>`;
  const rejectBtn = `<button class="btn danger${m.rejected ? ' on' : ''}" data-act="rejected" title="${tr('dash.card.reject_tip')}">${ICON.reject}${m.rejected ? tr('dash.card.rejected') : tr('vocab.reject')}</button>`;
  const decide = decideActions ? `<div class="actions decide-actions" role="group" aria-label="${esc(tr('vocab.decide'))}">${readBtn}${saveBtn}${rejectBtn}</div>${cvRow(j)}` : '';
  // a job you rejected is folded to its head, the Why? buttons and Restore; Full assessment opens all of it again
  if (m.rejected && !isOpen) return `<article class="${cls} folded" data-key="${esc(j.key)}">${head}
  <div class="actions fold"><button class="btn" data-act="rejected" title="${tr('dash.card.restore_tip')}">${ICON.undo}${tr('dash.card.restore')}</button>
   ${openAdvert}
   <span class="grow"></span>${fullBtn}</div>
  ${draftBox(j.key + '|note')}</article>`;
  const people = (j.people || []).concat(j.people_via ? j.people_via.people : []);
  // the apply tools: out in the open on Saved (workflow stage 3), in More actions elsewhere. Write a cover letter opens the letter card (setup page).
  const saving = st.tab === 'saved';
  // U-15: the requirements the advert already gave go to the letter page, one per line (at most 8 lines, 800 characters)
  const coverBtn = window.JF_CTL && j.full && !j.bare ? `<a class="btn small" href="/setup?letter=1&title=${encodeURIComponent(j.title || "")}&employer=${encodeURIComponent(j.employer || "")}&key=${encodeURIComponent(j.key || "")}&req=${encodeURIComponent(reqLines(j.requirements) || ([j.requirements_lines, j.responsibilities_lines].find(l => l && l.length) || []).join('\n').slice(0, 800))}" target="_blank" rel="noopener" title="${tr('dash.card.cover_tip')}">${tr('dash.card.cover')}</a>`
      : '';      // the Make a CV for this job button is on the CV row (cvRow, tl.make), once: it was drawn a second time here (Swedish walk, R121)
  const noteBtn = people.length ? `<button class="btn small" data-note="0" title="${tr('dash.card.note_tip')}">${tr('dash.card.note_to', {n: esc(firstName(people[0].name))})}</button>` : '';
  const copyBtn = `<button class="btn small" data-act="copy" title="${tr('dash.card.copy_tip')}">${tr('dash.card.copy')}</button>`;
  const applyBtn = c => j.apply_url ? `<a class="btn${c}" href="${esc(j.apply_url)}" target="_blank" rel="noopener" title="${tr('dash.card.apply_tip')}">${tr('dash.card.apply_page')}</a>` : '';
  const sec = (title, body) => `<section class="dsec"><h5>${title}</h5>${body}</section>`;
  // on 2 Apply (version 3, audit M1): a saved job that an e-mail says you applied for, or that may have closed, says so,
  // so the to-do list can reach 0
  const sentMail = saving && !m.applied ? mailFor(j.key).find(x => x.kind === 'applied' && mailSuggestion(x)) : null;
  const sentOpt = sentMail && mailOptions(sentMail)[0];
  const applyHint = !saving || m.applied ? ''
    : sentOpt ? `<p class="applyhint">${tr('dash.card.mail_says', {d: esc(niceDate(sentMail.date))})} <button class="btn small ok" data-mailact="${esc(sentMail.id)}" data-key="${esc(sentOpt.key)}" data-via="${esc(sentOpt.via)}" title="${esc(sentOpt.label)}">${ICON.done}${tr('dash.card.mark_applied')}</button></p>`
    : j.carried && !j.added ? `<p class="applyhint">${tr('dash.card.carried_hint')}</p>` : '';
  return `<article class="${cls}" data-key="${esc(j.key)}">${head}${decide}${applyHint}
  ${j.summary || j.review_reason ? `<p class="sum${j.basis === 'Insufficient information' ? ' thin' : ''}">${esc(sumSay(j.summary))}${j.review_reason && j.basis !== 'Insufficient information' ? ` <span class="rev">${j.category === LVL.review ? tr('dash.card.needs_review_why', {r: esc(reviewSay(j.review_reason))}) : tr('dash.card.check_why', {r: esc(reviewSay(j.review_reason))})}</span>` : ''}</p>` : ''}
  <div class="cols">
   <div class="fit"><h4 data-fppanel="1" class="fpopen" tabindex="0" role="button">${tr('dash.card.why_fits')}</h4>${j.fit.length ? '<ul>' + li(j.fit, shownFit) + '</ul>' : '<div class="none">' + (j.added && j.basis === 'Not yet assessed' ? tr('dash.card.not_assessed_yet') : j.added && j.basis === 'Outside your search area' ? tr('dash.card.not_assessed_outside') : tr('dash.card.nothing_confirmed')) + '</div>'}</div>
   <div class="con"><h4>${tr('dash.card.check_before')}</h4>${j.concerns.length ? '<ul>' + li(j.concerns, shownCon) + '</ul>' : '<div class="none">' + tr('dash.card.no_concerns') + '</div>'}</div>
  </div>
  ${jpKeyOf() ? '' : fitPanelHtml(j)}${fp.get(j.key) && fp.get(j.key).open ? anHtml(j) : ''}
  <div class="actions">
   ${decideActions ? '' : readBtn}${hasText ? openAdvert : ''}
   ${siteBtn(j)}
   ${j.bare ? '' : saving ? `${applyBtn('')}${appliedBtn('')}<button class="btn" data-act="saved" title="${tr('dash.card.take_off_tip')}">${m.saved ? tr('dash.card.remove_saved') : ICON.save + tr('dash.card.save_again')}</button>`
   : `${decideActions ? '' : saveBtn}${judging ? notNowBtn('') : ''}${appliedBtn('')}${decideActions ? '' : rejectBtn}`}
   ${saving ? '' : coverBtn}
   <span class="grow"></span>
   ${fullBtn}
  </div>
  ${saving ? `<div class="actions sub tools"><span class="dlabel">${tr('dash.card.apply_tools')}</span>${coverBtn}${noteBtn}${copyBtn}${advertBtn(j)}</div>${window.JF_CTL && !j.full ? `<p class="when nofull">${esc(tr('dash.card.no_full_advert', {add: tr('vocab.add_a_job')}))}</p>` : ''}${advertLine(advertSeen.get(j.key))}${research(j)}` : ''}
  ${reading.has(j.key) ? advertHtml(j) : ''}
  ${track}
  ${draftBox(j.key + '|note')}
  <div class="more"><div class="dcols"><div class="dcol">
   ${people.length ? sec(tr('dash.card.people'), people.map((p, i) => `<div class="pk"><div>${p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener"><b>${esc(p.name)}</b></a>` : `<b>${esc(p.name)}</b>`} · <span class="pos">${esc(p.position)}, ${esc(p.company)}</span>${p.connected ? '<div class="when">' + tr('dash.card.connected', {d: esc(p.connected)}) + '</div>' : ''}</div>
      <button class="btn small" data-note="${i}">${tr('dash.card.draft_note')}</button></div>`).join('')) : ''}
   ${ai ? sec(tr('dash.card.ai_read'), '<p>' + ai + '</p>') : ''}
   ${j.responsibilities ? sec(tr('dash.card.responsibilities'), advertLines(j.responsibilities_lines, j.responsibilities)) : ''}
   ${j.requirements ? sec(tr('dash.card.requirements'), advertLines(j.requirements_lines, j.requirements)) : ''}
   ${j.added && advertLength(j) ? sec(tr('dash.card.pasted'), '<p>' + esc(advertPreview(j).slice(0, 1500) + (advertLength(j) > 1500 ? ' ...' : '')) + '</p>') : ''}
   ${!people.length && !ai && !j.responsibilities && !j.requirements && !(j.added && advertLength(j)) ? sec(tr('dash.card.from_advert'), '<p class="when">' + fromAdvertLine(j) + '</p>') : ''}
  </div><div class="dcol">
   ${calcHtml(j)}
   ${sec(tr('dash.card.details'), `<table class="dtable">${[j.role_type, j.seniority].some(x => x && x !== '·') ? `<tr><td>${tr('dash.card.role_type')}</td><td>${esc([calcSay(j.role_type), calcSay(j.seniority)].filter(x => x && x !== '·').join(' · '))}</td></tr>` : ''}
    ${j.industry ? `<tr><td>${tr('dash.card.industry')}</td><td>${esc(j.industry)}</td></tr>` : ''}
    ${j.intl !== 'Unclear' && calcSay(j.intl) ? `<tr><td>${tr('dash.card.intl_scope')}</td><td>${esc(calcSay(j.intl))}</td></tr>` : ''}
    <tr><td>${tr('dash.card.how_assessed')}</td><td>${esc(basisLine(j))}</td></tr>
    ${j.employment_type ? '<tr><td>' + tr('dash.card.employment_type') + '</td><td>' + esc(j.employment_type) + '</td></tr>' : ''}
    <tr><td>${tr('dash.card.location_label')}</td><td>${esc(j.area)}</td></tr>
    <tr><td>${tr('dash.card.listed_on')}</td><td>${srcLinks}</td></tr>
    ${j.alert_keyword ? '<tr><td>' + tr('dash.card.linkedin_alert') + '</td><td>' + esc(j.alert_keyword) + '</td></tr>' : ''}
    <tr><td>${tr('dash.card.found_by')}</td><td>${esc(j.found_by.slice(0, 6).join('; '))}${j.found_by.length > 6 ? ' …' : ''}</td></tr>
    <tr><td>${tr('dash.card.first_seen')}</td><td>${esc(niceDate(j.first_seen))}${j.fresh ? tr('dash.card.this_search') : ''}</td></tr></table>`)}
  </div></div></div>
  <div class="more more2">
   <div class="actions sub"><span class="dlabel">${tr('dash.card.more_actions')}</span>
    ${saving ? '' : applyBtn(' small')}
    ${j.linkedin_url ? `<a class="btn small" href="${esc(j.linkedin_url)}" target="_blank" rel="noopener">LinkedIn</a>` : ''}
    ${saving ? notNowBtn(' small') + `<button class="btn small danger" data-act="rejected" title="${tr('dash.card.reject_saved_tip')}">${ICON.reject}${tr('vocab.reject')}</button>`
      : (judging ? '' : notNowBtn(' small')) + copyBtn + noteBtn}
    ${j.employer && !j.employer.startsWith('Confidential client') ? `<button class="btn small danger" data-hide-emp="${esc(j.employer)}" title="${tr('dash.card.hide_emp_tip')}">${isHiddenEmp(j.employer) ? tr('dash.card.show_emp', {e: esc(j.employer)}) : tr('dash.card.never_show_emp', {e: esc(j.employer)})}</button>` : ''}
   </div>
   ${saving ? '' : research(j)}
  </div></article>`;
}
// ---- end The job card

// Links that open in your own browser. Nothing is fetched by Job Finder.
// the employer's own website, read from its LinkedIn company page at the search (jf/companies.py); a small button
// beside Open on LinkedIn on the card. '(check)' when the address does not look like the employer's name.
function siteBtn(j) {
  if (!j.company_site) return '';
  let host = j.company_site;
  try { host = new URL(j.company_site).hostname.replace(/^www\./, ''); } catch (e) {}
  return `<a class="btn" href="${esc(j.company_site)}" target="_blank" rel="noopener" title="${esc(j.company_site_check
    ? tr('dash.site.tip_check', {h: host})
    : tr('dash.site.tip', {h: host}))}">${ICON.open}${tr('dash.site.label')}${j.company_site_check ? tr('dash.site.check') : ''}</a>`;
}
function research(j) {
  const e = (j.employer || '').trim();
  if (!e || e.startsWith('Confidential client')) return '';   // nothing to research: the recruiter does not name the employer
  const q = encodeURIComponent, link = (u, t, tip) => `<a class="btn small rlink" href="${u}" target="_blank" rel="noopener" title="${esc(tip)}">${t}</a>`;
  const li = j.company_page ? link(j.company_page, tr('dash.research.li'), tr('dash.research.li_tip'))
    : link('https://www.linkedin.com/search/results/companies/?keywords=' + q(e), tr('dash.research.li'), tr('dash.research.li_search_tip'));
  const ci = (D.markets[j.market] || {}).company_info;
  const info = ci ? link(ci.url_template.replace('{q}', q(e)), tr('dash.research.company'), ({se: () => tr('dash.research.company_tip_se'), gb: () => tr('dash.research.company_tip_gb'), de: () => tr('dash.research.company_tip_de')}[j.market] || (() => ci.tip))()) : '';
  return `<div class="research"><span>${tr('dash.research.label', {e: esc(e.length > 28 ? e.slice(0, 27) + '…' : e)})}</span>
   ${link('https://www.google.com/search?tbm=nws&q=' + q('"' + e + '"'), tr('dash.research.news'), tr('dash.research.news_tip'))}
   ${j.company_site ? link(j.company_site, tr('dash.site.label'), tr('dash.site.tip_short')) : ''}
   ${li}
   ${link('https://www.linkedin.com/search/results/people/?keywords=' + q(e + (j.title ? ' ' + j.title : '')), tr('dash.research.people'), tr('dash.research.people_tip'))}
   ${info}</div>`;
}

// ---- 'My job search': what you did, and what the searches found. Everything comes from your marks (this browser and
// marks.json) and state\search_log.json; nothing is sent anywhere.
function activity() {
  const rows = [];
  for (const [key, m] of Object.entries(marks)) {
    const j = D.jobs.find(x => x.key === key) || m.job || m.info;
    if (!j || !(m.applied || m.saved || m.rejected || m.reviewed || m.opened_at)) continue;
    const d = t => t ? localDay(new Date(t)) : '';
    rows.push({key, title: j.title || '', employer: j.employer || '', city: j.market || j.area || '', area: j.area || '',
      score: j.score || '', category: j.category || '', url: j.url || '', location: j.location || j.area || j.market || '',
      source: String(j.source || '').split(' + ')[0].replace(/ \(.*\)$/, ''),
      status: m.applied ? ST.applied : m.saved ? 'Saved' : m.rejected ? 'Rejected by you' : m.reviewed ? 'Reviewed' : 'Opened',
      applied: m.applied_at || '', opened: d(m.opened_at), opens: m.opens || 0, changed: d(m.t),
      stage: m.applied ? stageOf(m) : '', stage_source: m.applied && m.stage ? (m.stage_at ? 'you' : 'old marks') : '', stage_day: m.stage_at ? d(m.stage_at) : '', follow_up: m.follow_up || '', note: m.note || '', reason: m.reason ? REASON_LABEL[m.reason] || m.reason : ''});
  }
  return rows.sort((a, b) => (b.applied || b.changed).localeCompare(a.applied || a.changed));
}
// ---- Report for Arbetsförmedlingen (aktivitetsrapport): the jobs you applied for in a week, a month or between two
// dates you choose. The date is the one recorded when you pressed 'I applied' (change it on the card if needed).
const ymd = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const rep = {kind: 'thismonth', from: '', to: ''};
function repRange() {
  const now = new Date(), d0 = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const monday = x => { const y = new Date(x); y.setDate(y.getDate() - (y.getDay() + 6) % 7); return y; };
  const plus = (x, n) => { const y = new Date(x); y.setDate(y.getDate() + n); return y; };
  if (rep.kind === 'thisweek') { const m = monday(d0); return [ymd(m), ymd(plus(m, 6)), 'This week']; }
  if (rep.kind === 'lastweek') { const m = plus(monday(d0), -7); return [ymd(m), ymd(plus(m, 6)), 'Last week']; }
  if (rep.kind === 'lastmonth') { const a = new Date(now.getFullYear(), now.getMonth() - 1, 1), b = new Date(now.getFullYear(), now.getMonth(), 0); return [ymd(a), ymd(b), a.toLocaleDateString(I18N.language || 'en-GB', {month: 'long', year: 'numeric'})]; }
  if (rep.kind === 'custom' && rep.from && rep.to) return [rep.from <= rep.to ? rep.from : rep.to, rep.from <= rep.to ? rep.to : rep.from, 'Your dates'];
  const a = new Date(now.getFullYear(), now.getMonth(), 1), b = new Date(now.getFullYear(), now.getMonth() + 1, 0);
  return [ymd(a), ymd(b), a.toLocaleDateString(I18N.language || 'en-GB', {month: 'long', year: 'numeric'})];
}
const adSite = s => /LinkedIn/i.test(s) ? 'LinkedIn' : SE_SRC('JobTech|Swedish job boards').test(s) ? 'Platsbanken' + (AFN ? ' (' + AFN + ')' : '')
  : /^Recruiter: /.test(s) ? 'Via the recruiter ' + s.slice(11) : /Added by you|imported/i.test(s) ? 'Found by you'
  : /^E-mail from/.test(s) ? 'Not recorded (added from your e-mail)' : s || '';
function repRows() {
  const [from, to] = repRange();
  return activity().filter(r => r.applied && r.applied >= from && r.applied <= to).sort((a, b) => a.applied.localeCompare(b.applied));
}
const REP_COLS = [['Date applied', 'Datum', r => r.applied], ['Job title', 'Tjänst', r => r.title], ['Employer', 'Arbetsgivare', r => r.employer],
  ['Place', 'Ort', r => r.location], ['Where it was advertised', 'Annons', r => adSite(r.source)], ['Link', 'Länk', r => r.url], ['Stage', 'Status', r => r.stage]];
function reportHtml() {
  const [from, to, label] = repRange(), rows = repRows();
  const btn = (k, t) => `<button class="btn${rep.kind === k ? ' primary' : ''}" data-rep="${k}">${t}</button>`;
  if (!AFN) return '';          // only a market whose country pack has an employment-service report
  return `<section class="afrep" id="mj-report"><div class="shead"><h3>${ICON.doc}Report for ${esc(AFN)}</h3>
   ${rows.length ? `<div class="mbtns"><button class="btn primary" id="rep-copy">Copy for the form</button><button class="btn" id="rep-csv">Download for Excel</button>
    <button class="btn" id="rep-print">Print or save as PDF</button></div>` : ''}</div>
   <p class="when">The jobs you applied for in the period, with what the activity report asks for. Copy it into the form, download it for Excel, or print it.
    Check the columns against the form on ${esc(AFSITE)}.</p>
   <div class="repbar">${btn('thisweek', 'This week')}${btn('lastweek', 'Last week')}${btn('thismonth', 'This month')}${btn('lastmonth', 'Last month')}
    <span class="repdates">From <input type="date" data-repdate="from" value="${esc(rep.kind === 'custom' ? rep.from : from)}"> to <input type="date" data-repdate="to" value="${esc(rep.kind === 'custom' ? rep.to : to)}"></span></div>
   <p class="replabel"><b>${label}: ${rows.length} application${rows.length === 1 ? '' : 's'}</b> <span class="when">(${esc(niceDate(from))} to ${esc(niceDate(to))})</span></p>
   ${(n => n ? `<p class="problem">${n} job e-mail${n === 1 ? '' : 's'} saying an application was sent in this period ${n === 1 ? 'is' : 'are'} not yet confirmed, so ${n === 1 ? 'it is' : 'they are'} not in this report. <a data-jump="mj-mail">Confirm them</a> under Job e-mails to confirm.</p>` : '')(
     mailEvents().filter(e => e.kind === 'applied' && e.date >= from && e.date <= to && mailSuggestion(e)).length)}
   ${rows.length ? `<table class="act"><tr>${REP_COLS.map(c => `<th>${c[0]} <span class="when">${c[1]}</span></th>`).join('')}</tr>
     ${rows.map(r => `<tr>${REP_COLS.map(c => c[1] === 'Länk' ? `<td>${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener">advert</a>` : ''}</td>`
        : `<td>${esc(c[1] === 'Datum' ? niceDate(c[2](r)) : c[2](r))}</td>`).join('')}</tr>`).join('')}</table>`
     : '<p class="when">No applications recorded in this period. Press <b>I applied</b> on a job when you apply; the date can be changed on the card.</p>'}</section>`;
}
function repText() {
  return [REP_COLS.map(c => c[1]).join('\t')].concat(repRows().map(r => REP_COLS.map(c => String(c[2](r) || '').replace(/\s+/g, ' ')).join('\t'))).join('\n');
}
// Adverts are hostile input (OWASP CSV Injection; review 0540 F1): a cell is quoted, and a text a spreadsheet would run as a formula (it starts
// with = + - @, a tab or a carriage return) gets a leading apostrophe, the rule of jf/core/csv_safe.py. Numbers stay numbers.
function csvCell(s) {
  if (typeof s === 'number') return String(s);
  let t = String(s == null ? '' : s);
  if (/^[=+\-@\t\r]/.test(t)) t = "'" + t;
  return '"' + t.replace(/"/g, '""') + '"';
}
function repCsv() {
  const q = csvCell, [from, to] = repRange();
  const lines = ['sep=,', REP_COLS.map(c => q(c[1] + ' (' + c[0] + ')')).join(',')].concat(repRows().map(r => REP_COLS.map(c => q(c[2](r))).join(',')));
  const el = document.createElement('a');
  el.href = URL.createObjectURL(new Blob(['﻿' + lines.join('\r\n')], {type: 'text/csv'}));
  el.download = `${AFSITE.split('.')[0]}-${from}-to-${to}.csv`;
  document.body.appendChild(el); el.click(); el.remove();
  setTimeout(() => URL.revokeObjectURL(el.href), 2000);
  toast(`Saved ${el.download} to your Downloads folder`, null);
}
// ---- Job e-mails of the last month (read at each search, read-only): confirmations, rejections, interviews. Each one
// is linked to its job where Job Finder can tell, with a suggestion you confirm with a click. Nothing changes by itself.
const MAIL_KIND = {get applied() { return tr('dash.mail.k_applied'); }, get rejected() { return tr('dash.mail.k_rejected'); }, get interview() { return tr('dash.mail.k_interview'); }, get unsure() { return tr('dash.mail.k_unsure'); }};   // 'unsure': the reader is not sure, so no suggestion is made
// R38-5: the line under Applications points at 3 Follow up; it mentions job e-mails only when e-mail is connected (else 'confirm' sends the user to an empty panel)
const appsPointer = (mailOn, afn, f = {name: afn, tab: `<a data-tab="mine">${tr('dash.mail.tab')}</a>`}) => mailOn ? (afn ? tr('dash.mail.ptr_mail_report', f) : tr('dash.mail.ptr_mail', f)) : afn ? tr('dash.mail.ptr_report', f) : tr('dash.mail.ptr_none', f);
const mailEvents = () => (D.mail || []).filter(e => !(marks['mail:' + e.id] || {}).ignored);
const mailFor = key => mailEvents().filter(e => e.job_key === key);
function snapshotJob(key, title, employer, source) {      // a job that only exists in your e-mail, so it can be on your lists
  return {key, legacy: '', title, employer, location: '', area: '', market: '', published: '', first_seen: today, score: 0,
    category: LVL.review, review_reason: '', intl: 'Unclear', basis: 'Insufficient information', role_type: '', seniority: '',
    employment_type: '', industry: '', source, sources: [], url: '', apply_url: '', linkedin_url: '', alert_keyword: '', fit: [],
    concerns: [], ai: '', summary: tr('dash.mail.snap_summary'), responsibilities: '', requirements: '',
    found_by: [], new: false, fresh: false, preferred: false, full: false, learned: 0, maybe_same: '', calc: null, advert: '', people: [], people_via: null};
}
// Add a job (Run bar, workflow stage 3): the job becomes a saved card at once, under the key the next search will give
// it (worked out by Job Finder), so the search's own card takes its place. Until then: 'Added by you - assessed at the
// next search'. Returns true when the card is there.
const lettersRefresh = () => { if (window.JF_CTL) window.JF_CTL.post('/api/setup/letter/made', {}).then(r => { if (r && r.ok && JSON.stringify(r.days) !== JSON.stringify(D.letters || {})) { D.letters = r.days; render(); } }).catch(e => jfWarn('reading which letters were made', e)); };     // J-M7: the Letter made chip is read live: the letter is written on its own page
window.addEventListener('focus', lettersRefresh);
setTimeout(lettersRefresh, 600);
window.JF_ADDED = c => {
  if (!c || !c.key) return false;
  const have = D.jobs.find(x => x.key === c.key);
  const j = have || Object.assign(snapshotJob(c.key, c.title, c.employer, c.source), {location: c.location || '', area: c.area || '',
    market: c.market || '', url: c.url || '', advert: c.advert || '', full: (c.advert || '').length >= 400, added: true, carried: true,
    category: 'Added by you', basis: c.outside ? 'Outside your search area' : 'Not yet assessed',
    summary: c.outside ? tr('dash.mail.add_outside', {place: c.outside}) : tr('dash.mail.add_plain')});
  if (!have && c.category && c.score !== undefined && !c.outside) Object.assign(j, {score: c.score, category: c.category, basis: c.basis || 'Rule-based', fit: c.fit || [], concerns: c.concerns || [],
    summary: tr('dash.mail.add_scored')});      // scored at once when text was pasted
  if (!have) D.jobs.push(j);
  const m = marks[c.key] || (marks[c.key] = {});
  m.saved = true; delete m.rejected; m.t = Date.now(); if (!have) m.added_at = m.t;
  m.job = Object.assign({}, j, {carried: false});
  m.info = {title: j.title, employer: j.employer, area: j.area, market: j.market, url: j.url, score: j.score, category: j.category, industry: j.industry};
  save(); updateBackup();
  st.tab = 'saved'; stay.clear(); render();
  return true;
};
// R-W2-4 (WALKER2, 1 Dec 2026): an application whose mark kept no job at all (one made from an e-mail that named no job) is still an application: Your applications, the stage chips,
// the stage selects and Statistics all count it. It is carried here as a job with no title so each of them lists it; D.jobs is never saved, so nothing is written to the marks.
const jobTitle = j => j.title || (j.bare ? tr('dash.card.title_not_stated') : '');      // what a card or row shows for a job's title
function carryBareApplied() {
  for (const [key, m] of Object.entries(marks)) {
    if (m.applied && !m.job && !m.info && !D.jobs.some(x => x.key === key)) D.jobs.push(Object.assign(snapshotJob(key, '', '', ''), {carried: true, new: false, bare: true}));      // title stays '' (shown as 'Job not stated' by jobTitle); bare: no mark button may write this stand-in into the marks
  }
}
// F2/F5 family (stats truth audit, 30 Nov 2026): an application or saved job whose job left the search and whose mark kept only the short info (title, employer, place) is still an
// application, and Statistics counts it (activity() reads m.info); it is carried here as a job too, so every number that counts it can open it.
function infoJobs() {          // the applications and saved jobs that only keep the short info of their mark: not in D.jobs (other screens are unchanged), but a Statistics list can open them
  const out = [];
  for (const [key, m] of Object.entries(marks)) {
    const src = m.job || m.info;          // activity() reads the same two, so a row it counts is a row this opens (the mark's own key, whatever key the snapshot carries)
    if ((m.saved || m.applied) && src && !D.jobs.some(x => x.key === key)) {
      out.push(Object.assign(snapshotJob(key, src.title || '',src.employer || '', src.source || ''), {area: src.area || '', market: src.market || '', url: src.url || '', location: src.location || '',
        score: src.score || 0, category: src.category || LVL.review, industry: src.industry || '', carried: true, new: false}));
    }
  }
  for (const r of activity()) {          // whatever else Statistics counts as an application or saved job (an application typed in by hand, one made from an e-mail) has a row here too, so each number can open what it counts
    if ((r.status === ST.applied || r.status === 'Saved') && !D.jobs.some(x => x.key === r.key) && !out.some(x => x.key === r.key)) {
      out.push(Object.assign(snapshotJob(r.key, r.title, r.employer, r.source), {area: r.area, market: r.city, url: r.url, location: r.location, score: r.score || 0,
        category: r.category || LVL.review, carried: true, new: false}));
    }
  }
  return out;
}
// ---- turning e-mails into applications. Each application e-mail is one application: the job's own card when the
// e-mail is linked to one, otherwise 'mail:<id>'. A rejection or invitation is attached to an application at the same
// employer; when there are several, you choose which ('It was: Sales Director' / 'It was: Chief of Staff').
const sameEmp = (a, b) => { const x = String(a || '').toLowerCase().trim(), y = String(b || '').toLowerCase().trim(); return !!x && !!y && (x === y || x.startsWith(y + ' ') || y.startsWith(x + ' ')); };
const titleWords = s => new Set(String(s || '').toLowerCase().match(/[a-z0-9åäö]{3,}/g) || []);
const STAGE_OF = {rejected: ST.rejected, interview: ST.interview};
const confirmedMailTarget = id => {
  for (const [key, m] of Object.entries(marks)) {
    const j = m && m._mail_confirmations && m._mail_confirmations[id];
    if (j) return j.job_key || key;             // the scan's guess may change; a reviewed target does not
  }
  return '';
};
const appKey = ev => confirmedMailTarget(ev.id) || ev.job_key || 'mail:' + ev.id;
const reqLines = t => String(t || '').split(/[\n;\u2022]+|\.\s/).map(x => x.trim()).filter(x => x.length > 3).slice(0, 8).join('\n').slice(0, 800);
const jobOfKey = k => D.jobs.find(x => x.key === k) || (marks[k] || {}).job || (marks[k] || {}).info || null;
function titleOfKey(k, ev) {
  const j = jobOfKey(k);
  return (j && j.title) || (ev && (ev.title || ev.job_title)) || tr('dash.mail.no_title');      // I-3: a job no longer listed keeps the title its e-mail names
}
function appsFor(e) {                     // the applications a rejection or invitation could belong to: [key, its e-mail]
  const found = new Map();
  for (const x of mailEvents()) {
    if (x.kind === 'applied' && !x.same_as && x.date <= e.date && sameEmp(x.employer, e.employer)) found.set(appKey(x), x);
  }
  for (const [k, m] of Object.entries(marks)) {          // applications you marked yourself at that employer, made before it
    const j = m && m.applied && !found.has(k) && (m.applied_at || '') <= e.date && jobOfKey(k);
    if (j && sameEmp(j.employer, e.employer)) found.set(k, null);
  }
  let list = [...found.entries()];
  if (e.title) {        // the e-mail names the job: only an application with that title ('Head of Sales' is not 'Head of Customer Success')
    const t = titleWords(e.title);
    list = list.filter(([k, x]) => { const u = titleWords(titleOfKey(k, x)), both = [...t].filter(w => u.has(w)).length; return both / Math.max(1, Math.min(t.size, u.size)) >= 0.75; });
  }
  return list;
}
function mailOpt(kind, key, via, p) {      // one button: its short words, its longer tooltip (label) and its tone; the stage names stay what the code compares, only the words shown come from the catalogue
  p = p || {};
  const rej = p.stage === ST.rejected;
  const o = {
    applied: [tr('dash.mail.o_mark_applied'), tr('dash.mail.o_mark_applied_tip', {date: niceDate(p.date)}), ' ok'],
    retry: [tr('dash.mail.retry_pending'), tr('dash.mail.retry_pending_tip'), ' ok'],
    add: [tr('dash.mail.o_add'), tr('dash.mail.o_add_tip'), ' ok'],
    addst: [tr('dash.mail.o_add'), tr('dash.mail.o_add_stage_tip', {stage: stageWord(p.stage)}), ' ok'],
    stage: [rej ? tr('dash.mail.o_mark_rejected') : tr('dash.mail.o_mark_interview'), tr('dash.mail.o_stage_tip', {stage: stageWord(p.stage)}), rej ? ' danger' : ''],
    which: [tr('dash.mail.o_which', {title: p.title}), tr('dash.mail.o_which', {title: p.title}), '']
  }[kind];
  return {short: o[0], label: o[1], tone: o[2], key, via};
}
function mailOptions(e) {                 // -> the buttons for this e-mail: [] when there is nothing left to do
  // Once the mark is saved, the journal is the authoritative target for finishing a partial write.
  // It must come before the ordinary "already applied/interviewed" checks below, which would hide the only retry.
  for (const [markKey, mark] of Object.entries(marks)) {
    const journal = mark && mark._mail_confirmations && mark._mail_confirmations[e.id];
    if (!journal || journal.undone || Object.prototype.hasOwnProperty.call(journal, 'after_app')) continue;
    const key = journal.job_key || markKey;
    if (e.kind === 'applied') return [mailOpt('retry', key, e.id, {date: e.date})];
    const stage = STAGE_OF[e.kind];
    if (stage) return [mailOpt('retry', key, e.id, {stage})];
    break;
  }
  if (e.same_as || e.kind === 'unsure') return [];
  if (e.kind === 'applied') {
    const key = appKey(e), m = marks[key] || {}, journal = m._mail_confirmations && m._mail_confirmations[e.id];
    const needsRetry = !!(journal && !journal.undone && !Object.prototype.hasOwnProperty.call(journal, 'after_app'));
    return m.applied && !needsRetry ? [] : [mailOpt(e.job_key ? 'applied' : 'add', key, e.id, {date: e.date})];
  }
  const stage = STAGE_OF[e.kind];
  if (e.job_key) { const m = marks[e.job_key] || {}; return m.applied && stageOf(m) === stage ? [] : [mailOpt('stage', e.job_key, '', {stage})]; }
  const apps = appsFor(e);
  if (!apps.length) return (marks['mail:' + e.id] || {}).applied ? [] : [mailOpt('addst', 'mail:' + e.id, e.id, {stage})];
  if (apps.some(([k]) => stageOf(marks[k]) === stage)) return [];
  if (apps.length === 1) return [mailOpt('stage', apps[0][0], apps[0][1] ? apps[0][1].id : '', {stage})];
  return apps.map(([k, x]) => mailOpt('which', k, x ? x.id : '', {title: titleOfKey(k, x)}));
}
const mailSuggestion = e => mailOptions(e).length > 0;
// R41-1: an e-mail the reader is unsure about ('Check this e-mail') is waiting for you too: it is in the open list and in the Follow up count until you add it or say Not a job
const mailUnsure = e => e.kind === 'unsure' && !e.same_as && !(marks['mail:' + e.id] || {}).applied;
const mailTodoItem = e => mailSuggestion(e) || mailUnsure(e);
// R41-2: the mailbox the e-mails were read from, by its real provider; only Gmail has a link to a message
const mailWhere = () => ({gmail: tr('dash.mail.w_gmail'), microsoft: tr('dash.mail.w_outlook')})[D.mail_provider || 'gmail'] || tr('dash.mail.w_other');
const mailIsGmail = () => (D.mail_provider || 'gmail') === 'gmail';
// clear enough to do in one go: one obvious action, and the employer and job are known (a linked job, a title in the
// e-mail, or the one application it belongs to). The rest wait for you to fill in or choose.
const mailClear = e => {
  const o = mailOptions(e);
  if (o.length !== 1 || !e.employer) return false;
  const key = o[0].key, src = (D.mail || []).find(x => x.id === o[0].via);
  if ((marks[key] || {}).applied || D.jobs.some(j => j.key === key && !key.startsWith('mail:'))) return true;   // the application exists
  // it would be created now: only from an application e-mail (its date is the date you applied) that names the job
  return !!src && src.kind === 'applied' && !!src.title;
};
function mailAct(id, key, via) {          // make sure the application exists, then give it the stage this e-mail brings
  const e = (D.mail || []).find(x => x.id === id);
  if (!e || !key) return;
  const src = (D.mail || []).find(x => x.id === via) || null;
  const m = marks[key] || (marks[key] = {});
  if (!m.applied) {
    m.applied = true; delete m.rejected;
    // AZ-6.F39 (seen before: PA-26): only an application e-mail dates the application. A rejection or interview e-mail's date is the reply's day,
    // so with no application e-mail the day stays unknown (the tracker marks it date_inferred; the card's Applied on box is left for you), never the reply's day.
    const sent = [src, e].find(x => x && x.kind === 'applied' && x.date);
    if (sent) m.applied_at = sent.date; else delete m.applied_at;
    if (key.startsWith('mail:') && !m.job) {
      // never the subject as a title, never the sender's name as an employer: what you typed, or what the e-mail said
      const from = src || e;
      const title = ((document.querySelector(`[data-mailtitle="${from.id}"]`) || {}).value || from.title || '').trim();
      const employer = ((document.querySelector(`[data-mailemp="${from.id}"]`) || {}).value || from.employer || '').trim();
      m.job = snapshotJob(key, title, employer, tr('dash.mail.src_from', {from: from.from}));
      if (!D.jobs.some(j => j.key === key)) D.jobs.push(carriedJob(m.job, {carried: true}));
    }
  }
  if (e.kind !== 'applied' && STAGE_OF[e.kind]) m.stage = STAGE_OF[e.kind]; else if (!m.stage) m.stage = ST.applied;
  m.t = Date.now();
}
async function mailConfirmOne(id, key, via) {
  const before = JSON.parse(JSON.stringify(marks[key] || {}));
  const synced = await syncMarksNow();
  if (!synced || !synced.ok) throw new Error('marks not saved');
  mailAct(id, key, via);
  const r = await window.JF_CTL.post('/api/setup/tracker/mail_confirm', {event_id: id, job_key: key, mark: marks[key], before_mark: before});
  if (!r || !r.ok) {
    if (r && r.partial && r.mark) {
      marks[r.job_key || key] = r.mark; save(); updateBackup();
      const err = new Error(r.message || 'confirmation needs retry'); err.code = r.code; throw err;
    }
    marks[key] = before; save(); throw new Error((r && r.message) || 'confirmation not saved');
  }
  const target = r.job_key || key;
  if (target !== key) {
    marks[key] = before;
    if (!Object.keys(marks[key]).length) delete marks[key];
  }
  marks[target] = r.mark; save(); updateBackup();
  return {event_id: id, job_key: target, duplicate: !!r.duplicate, recovered: !!r.recovered};
}
async function mailUndoMany(items) {
  let undone = 0;
  try {
    for (const item of items.slice().reverse()) {
      const r = await window.JF_CTL.post('/api/setup/tracker/mail_undo', item);
      if (!r || !r.ok) { const err = new Error((r && r.message) || 'confirmation undo not saved'); err.code = r && r.code; throw err; }
      marks[r.job_key || item.job_key] = r.mark;
      undone++;
    }
  } catch (err) {
    if (undone) { err.partial = true; save(); updateBackup(); render(); }
    throw err;
  }
  save(); updateBackup(); render(); toast(tr('dash.mail.undo_done'), null);
}
const mailUndoMessages = {
  conflict: () => tr('dash.mail.undo_conflict'),
  partial: () => tr('dash.mail.undo_partial'),
  failed: () => tr('dash.mail.undo_failed')
};
const mailUndoFailure = (where, err) => {
  jfWarn(where, err);
  const copy = err && err.partial ? mailUndoMessages.partial() : err && err.code === 'undo_conflict' ? mailUndoMessages.conflict() : mailUndoMessages.failed();
  toast(copy, null);
};
function mailReadProblem() {       // AZ silent A1: the last mail reading failed; said with the cause and the way to fix it, never hidden behind old mail
  const r = D.mail_on && D.mail_read;
  if (!r || r.ok !== false) return '';
  const when = new Date(r.at).toLocaleString(I18N.language || 'en-GB', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'});
  return `<p class="problem" role="alert">${esc(tr('dash.mail.read_failed', {when: when, cause: r.error || ''}))} <button class="btn small" data-tab="profile" data-openstab="connections" data-jumpto="pp-conn">${tr('dash.mail.read_failed_fix')}</button></p>`;
}
function mailHtml(only) {         // `only` = {kind, since, title}: the e-mails behind a number on Statistics, every one, whatever their state
  const ev = mailEvents().filter(e => !only || (e.kind === only.kind && (!only.since || (e.date || '') >= only.since)));
  if (!(D.mail || []).length) return `<section class="mpanel" id="mj-mail"><div class="shead"><h3>${ICON.mail}${tr('dash.mail.title')}</h3></div>${mailReadProblem() || `<p class="when">${D.mail_on ? tr('dash.mail.none_yet', {where: mailWhere()}) : tr('dash.mail.not_connected')}</p>`}</section>`;
  const todo = only ? [] : ev.filter(mailTodoItem), easy = todo.filter(mailClear);
  const goto = (k, t) => `<a data-goto="${esc(k)}">${esc(t)}</a>`;
  const inputs = e => `<input class="mailin" data-mailtitle="${esc(e.id)}" placeholder="${esc(tr('dash.mail.ph_title'))}" value="${esc(e.title || '')}"> <input class="mailin" data-mailemp="${esc(e.id)}" placeholder="${esc(tr('dash.mail.ph_employer'))}" value="${esc(e.employer || '')}">`;
  const row = e => {
    const opts = mailOptions(e).concat(mailUnsure(e) ? [mailOpt('add', 'mail:' + e.id, e.id)] : []);
    let job, known = true;
    const title = (k, x) => `<b>${goto(k, titleOfKey(k, x))}</b>`;
    if (e.same_as) { job = `<span class="when">${tr('dash.mail.same_as')}</span>`; known = false; }
    else if (e.job_key) job = title(e.job_key, e) + (e.confidence === 'medium' ? ` <span class="when">${tr('dash.mail.probably')}</span>` : '');
    else if (e.kind === 'applied' || e.kind === 'unsure') { if ((marks['mail:' + e.id] || {}).applied) job = title('mail:' + e.id, e); else { job = inputs(e); known = false; } }
    else {
      const apps = appsFor(e);
      if (apps.length === 1) job = jobOfKey(apps[0][0]) ? title(apps[0][0], apps[0][1]) : `<b>${esc(titleOfKey(apps[0][0], apps[0][1]))}</b>`;
      else if (apps.length > 1) { job = `<span class="when">${tr('dash.mail.which', {n: apps.length, employer: esc(e.employer)})}</span>`; known = false; }
      else if ((marks['mail:' + e.id] || {}).applied) job = title('mail:' + e.id, e);
      else { job = inputs(e); known = false; }
    }
    if (known && e.employer) job += `<div class="when">${esc(e.employer)}</div>`;
    // one line per e-mail in fixed columns: date, what it is, the job, who sent it, short buttons on the right (the
    // full wording is the button's tooltip)
    const btns = opts.map(o => `<button class="btn small${o.tone}" data-mailact="${esc(e.id)}" data-key="${esc(o.key)}" data-via="${esc(o.via)}" title="${esc(o.label)}">${esc(o.short)}</button>`).join('');
    return `<div class="mrow"><span class="mdate">${esc(niceDate(e.date))}</span><span class="kind k-${esc(e.kind)}">${MAIL_KIND[e.kind] || esc(e.kind)}</span>
      <div class="mjob">${job}</div><div class="mfrom"><b>${esc(e.from)}</b><div>${e.msgid && mailIsGmail()
        ? `<a href="https://mail.google.com/mail/#search/rfc822msgid%3A${encodeURIComponent(e.msgid)}" target="_blank" rel="noopener" title="${esc(tr('dash.mail.open_gmail'))}">${esc(e.subject)}</a>`
        : esc(e.subject)}</div></div>
      <div class="mailacts">${btns || `<span class="when">${tr('dash.mail.done')}</span>`}<button class="btn ghost small" data-mailignore="${esc(e.id)}" title="${esc(tr('dash.mail.not_job_tip'))}">${tr('dash.mail.not_job')}</button></div></div>`;
  };
  // the ones waiting for you first; the e-mails already dealt with folded underneath (workflow stage 3)
  const dealt = ev.filter(e => !mailTodoItem(e));
  if (only) return `<section class="mpanel" id="mj-mail"><div class="shead"><h3>${ICON.mail}${esc(only.title)} (${ev.length})</h3>
    <div class="mbtns"><button class="btn" data-back="1">&larr; ${tr('dash.mail.back')}</button></div></div>
   <p class="when">${tr('dash.mail.only_intro', {where: mailWhere(), period: only.since ? tr('dash.mail.in_period') : ''})}</p>
   ${ev.length ? `<div class="mrows">${ev.slice(0, 120).map(row).join('')}</div>` : `<p class="when">${tr('dash.mail.none')}</p>`}</section>`;
  return `<section class="mpanel" id="mj-mail"><div class="shead"><h3>${ICON.mail}${tr('dash.mail.todo_h', {n: todo.length})}</h3>
    ${easy.length ? `<button class="btn primary" id="mail-all" title="${esc(tr('dash.mail.all_tip'))}">${tr('dash.mail.all_btn', {n: easy.length})}</button>` : ''}</div>
   ${mailReadProblem()}<p class="when" title="${esc(tr('dash.mail.from_tip', {where: mailWhere()}))}">${tr('dash.mail.from_line', {where: mailWhere()})}
    ${todo.length ? (todo.length > easy.length ? tr('dash.mail.need_input', {n: todo.length - easy.length}) : '') : tr('dash.mail.up_to_date')}</p>
   ${todo.length ? `<div class="mrows">${todo.slice(0, 120).map(row).join('')}</div>` : ''}
   ${dealt.length ? `<details class="mdone"><summary>${tr('dash.mail.dealt', {n: dealt.length})}</summary><div class="mrows">${dealt.slice(0, 120).map(row).join('')}</div></details>` : ''}</section>`;
}
const weekOf = s => { const d = new Date(s + 'T00:00:00'); const day = (d.getDay() + 6) % 7; d.setDate(d.getDate() - day); return localDay(d); };
const showJobs = n => n === 1 ? tr('stat.show_job') : tr('stat.show_jobs', {n});
function bars(pairs, none) {      // a pair may carry a third item: what a click on its bar opens (see openDrill)
  const max = Math.max(1, ...pairs.map(p => p[1]));
  return pairs.length ? '<div class="bars">' + pairs.map(([k, n, spec]) => spec && n
      ? `<button class="bar act" data-drill="${esc(JSON.stringify(spec))}" title="${showJobs(n)}"><span>${esc(k)}</span><i style="width:${Math.max(2, 100 * n / max)}%"></i><b>${n}</b></button>`
      : `<div class="bar"><span>${esc(k)}</span><i style="width:${Math.max(2, 100 * n / max)}%"></i><b>${n}</b></div>`).join('') + '</div>'
    : `<p class="when">${none}</p>`;
}
let showFinished = false;   // My job search: the finished applications are folded until you ask
// 3 Follow up: an application as one compact row (the owner, 16 Nov 2026); the job's name opens the whole card under it
const appOpen = new Set();
const cvAsk = new Set();          // AZ-6.F20: the Apply rows whose "Which CV did you send?" choice is open
// AZ-6.F20, F25: what the row says about the CV: your answer, an older guess marked "not confirmed", or "not recorded", with the question
function cvSentHtml(key, m) {
  const cv = m.cv_sent, ask = ` <a class="cvask" data-cvask="${esc(key)}">${tr('dash.ap.cv_ask')}</a>`;
  const name = s => s === MAIN_CV ? tr('set.cvs.main_cv') : s;
  if (cv && typeof cv === 'object' && cv.confirmed === true) return cv.unknown ? tr('dash.ap.cv_unknown') + ask : tr('dash.ap.cv_sent', {what: esc(name(cv.label || ''))});
  const guess = typeof cv === 'string' ? cv : cv && cv.label;
  return (guess ? tr('dash.ap.cv_unconfirmed', {what: esc(name(guess))}) : tr('dash.ap.cv_none')) + ask;
}
function cvChoices(key, m) {
  const t = m.tailored && m.tailored.name ? [{file: 'cv-tailored/' + m.tailored.name, label: m.tailored.name}] : [];
  const all = t.concat((D.cvs || []).map(v => ({file: v.file, label: v.main ? tr('set.cvs.main_cv') : v.label}))).filter((c, i, a) => a.findIndex(x => x.file === c.file) === i);
  return `<div class="cvpick" role="group" aria-label="${esc(tr('dash.ap.cv_ask'))}"><span class="when">${tr('dash.ap.cv_ask')}</span> `
    + all.map(c => `<button type="button" class="btn small" data-cvsentpick="${esc(key)}" data-file="${esc(c.file)}">${esc(c.label)}</button>`).join(' ')
    + ` <button type="button" class="btn small" data-cvsentpick="${esc(key)}" data-unknown="1">${tr('dash.ap.cv_not_sure')}</button>`
    + ` <a data-cvask="${esc(key)}">${tr('dash.ap.cv_cancel')}</a></div>`;
}
async function cvSentPick(el) {
  const key = el.dataset.cvsentpick, body = el.dataset.unknown ? {job_key: key, unknown: true} : {job_key: key, file: el.dataset.file};
  if (!window.JF_CTL) return;
  const r = await window.JF_CTL.post('/api/setup/tracker/cv_sent', body);
  if (!r || !r.ok) { toast((r && r.error) || tr('dash.ap.cv_failed'), null); return; }
  const m = marks[key] || (marks[key] = {});
  m.cv_sent = r.cv_sent; cvAsk.delete(key); render();
  toast(r.cv_sent.unknown ? tr('dash.ap.cv_saved_unknown') : tr('dash.ap.cv_saved', {what: r.cv_sent.label || ''}), null);
}
// Done on a follow-up asks for the next date right there (the owner, 16 Nov 2026): in 7 days, a date, or no further one
const fuAsk = new Set();
// a follow-up is never mandatory (the owner: "you should be able to dismiss it"): Dismiss clears the date, nothing asked
const fuBtns = k => `<button class="btn small ok" data-fudone="${esc(k)}" title="${esc(tr('dash.fu.done_tip'))}">${ICON.done}${tr('dash.fu.done')}</button>`
  + `<button class="btn ghost small" data-fudismiss="${esc(k)}" title="${esc(tr('dash.fu.dismiss_tip'))}">${tr('dash.fu.dismiss')}</button>`;
const addDays = (s, n) => { const d = new Date(s + 'T12:00:00'); d.setDate(d.getDate() + n); return ymd(d); };
const fuAskHtml = k => `<div class="fuask"><b>${tr('dash.fu.ask')}</b>
   <button class="btn small ok" data-funext="${esc(k)}" data-days="7">${tr('dash.fu.in7', {date: esc(niceDate(addDays(today, 7)))})}</button>
   <label>${tr('dash.fu.or_on')} <input type="date" data-fupick="${esc(k)}" min="${today}" title="${esc(tr('dash.fu.pick_tip'))}"></label>
   <button class="btn small" data-funext="${esc(k)}" data-days="0" title="${esc(tr('dash.fu.none_tip'))}">${tr('dash.fu.none')}</button>
   <button class="btn ghost small" data-fucancel="${esc(k)}">${tr('dash.fu.cancel')}</button></div>`;
// next: a date for the next follow-up, '' for none after this one (both record it as followed up today), or null to
// dismiss it (no follow-up needed; nothing recorded as followed up)
function followNext(k, next) {
  const m = marks[k] || (marks[k] = {}), before = JSON.stringify(marks[k]), title = (jobOfKey(k) || {}).title || '';
  refreshToday();
  if (next !== null) m.followed_up = today;
  m.follow_up = next || ''; m.t = decisionTime(m); fuAsk.delete(k); save(); updateBackup(); render();
  reloadTrackerAfterMark();
  toast(next === null ? tr('dash.fu.t_dismissed', {title}) : next ? tr('dash.fu.t_next', {title, date: niceDate(next)}) : tr('dash.fu.t_last', {title}),
    () => { marks[k] = undone(JSON.parse(before), marks[k]); save(); updateBackup(); render(); reloadTrackerAfterMark(); });
}
function reloadTrackerAfterMark() {
  if (typeof fbReload === 'function' && window.JF_CTL) {
    syncMarksNow().then(saved => { if (saved && saved.ok) fbReload(); });
  }
}
// the order of the ledger: follow-ups due first (oldest first), then the next follow-up dates, then the rest, newest
// application first
function ledgerSort(list) {
  function rank(m) { return followDue(m) ? 0 : m.follow_up ? 1 : 2; }
  return [...list].sort(function (x, y) {
    const a = marks[x.key] || {}, b = marks[y.key] || {}, ra = rank(a), rb = rank(b);
    return ra - rb || (ra === 2 ? (b.applied_at || '').localeCompare(a.applied_at || '') : a.follow_up.localeCompare(b.follow_up));
  });
}
// U-39: the row's own buttons. Done and Dismiss show while a follow-up date is set (not only when it is due); Withdraw closes an open
// application as ST.declined, Reopen puts a finished one back to Applied, Remove takes the application back (each has one Undo)
const AP_TIP = {get reopen() { return tr('dash.ap.reopen_tip'); }, get withdraw() { return tr('dash.ap.withdraw_tip'); }, get remove() { return tr('dash.ap.remove_tip'); }};
const appBtns = (k, m) => (CLOSED_STAGE.test(stageOf(m))
  ? `<button class="btn ghost small" data-apstage="${esc(k)}" data-to="${ST.applied}" title="${esc(AP_TIP.reopen)}">${tr('dash.ap.reopen')}</button>`
  : `<button class="btn ghost small" data-apstage="${esc(k)}" data-to="${ST.withdrawn}" title="${esc(AP_TIP.withdraw)}">${tr('dash.ap.withdraw')}</button>`)
  + `<button class="btn ghost small" data-apremove="${esc(k)}" title="${esc(AP_TIP.remove)}">${tr('dash.ap.remove')}</button>`;
function apStage(k, to) {
  const m = marks[k] || (marks[k] = {}), before = JSON.stringify(marks[k]), title = (jobOfKey(k) || {}).title || '';
  m.stage = to; m.t = Date.now(); save(); updateBackup(); render();
  toast(to === ST.applied ? tr('dash.ap.t_reopened', {title}) : tr('dash.ap.t_withdrawn', {title}), () => { marks[k] = undone(JSON.parse(before)); save(); updateBackup(); render(); });
}
function followStatusHtml() {            // the count and the next step at the head of Follow up (S13/S68 drawing)
  if (!window.JF_CTL || !FB.copy) return '';
  const live = appCounts(Object.keys(marks)).live.map(k => [k, marks[k]]);
  const week = addDays(today, 7), at10 = c => String(c.next_interview.at).slice(0, 10), soon = FB.board ? FB.board.columns.flatMap(c => c.items).filter(function (c) { return c.next_interview && at10(c).localeCompare(today) !== -1 && week.localeCompare(at10(c)) !== -1; }).length : 0;
  const dated = live.filter(([, m]) => m.follow_up && !followDue(m)).sort((a, b) => a[1].follow_up.localeCompare(b[1].follow_up))[0];
  const j = dated ? (jobOfKey(dated[0]) || {}) : {};
  return fbStatusHtml({due: live.filter(([, m]) => followDue(m)).length, interviews: soon, tasks: FB.tasks ? FB.tasks.count.due : 0, mail: mailEvents().filter(mailTodoItem).length,
    next: dated ? {date: dated[1].follow_up, title: j.title || '', employer: j.employer || ''} : null, any: live.length > 0});
}
function appRow(j) {
  const m = marks[j.key] || {}, due = followDue(m), open = appOpen.has(j.key);
  return `<div class="approw${open ? ' open' : ''}${due ? ' due' : ''}" data-key="${esc(j.key)}"><div class="aphead">
   <div class="mjob"><b><a data-appopen="${esc(j.key)}" title="${open ? esc(tr('dash.ap.hide_job')) : esc(tr('dash.ap.show_job'))}">${esc(jobTitle(j))}</a></b>
    <div class="when">${esc(j.employer || tr('dash.card.employer_not_stated'))}${j.url ? ` · <a href="${esc(j.url)}" target="_blank" rel="noopener">${tr('dash.ap.advert')}</a>` : ''}${m.applied ? ` · ${cvSentHtml(j.key, m)}` : ''}</div></div>
   <span><select class="stage ${stageCls(stageOf(m))}" data-track="stage" aria-label="${esc(tr('dash.card.stage'))}" title="${esc(tr('dash.ap.stage_tip'))}">${STAGES.map(s => `<option value="${esc(s)}"${stageOf(m) === s ? ' selected' : ''}>${esc(stageWord(s))}</option>`).join('')}</select></span>
   ${fbRowDates(m, due)}
   <input type="text" data-track="note" maxlength="500" placeholder="${esc(tr('dash.ap.note_ph'))}" value="${esc(m.note || '')}" aria-label="${esc(tr('dash.card.note'))}" title="${esc(m.note || tr('dash.ap.note_tip'))}">
   <span class="apdone">${fbRowActions(j.key, m, fuAsk.has(j.key))}</span>
  </div>${fuAsk.has(j.key) ? fuAskHtml(j.key) : ''}${cvAsk.has(j.key) ? cvChoices(j.key, m) : ''}${open ? card(j) : ''}</div>`;
}
const stageCls = s => /Interview/i.test(s || '') ? 's-interview' : s === ST.offer ? 's-offer' : CLOSED_STAGE.test(s || '') ? 's-closed' : 's-applied';
// the header row of the ledger: the column names once, not on every row
const apLabels = () => `<div class="aplabels"><span>${tr('dash.ap.l_job')}</span><span>${tr('dash.card.stage')}</span><span>${tr('dash.ap.l_applied')}</span><span>${tr('dash.ap.l_follow')}</span><span>${tr('dash.card.note')}</span><span></span></div>`;
// ---- Statistics (the owner, 18 Nov 2026): what is worth knowing, with two rows of always-visible buttons (city, period) that
// every number below follows. 'Relevant' = Excellent, Good or Potential, which is already your category.
const CITY_ALL = 'Both', ST_APPLIED = ST.applied, ST_INT = ST.interview, ST_INT2 = ST.interview2, ST_OFFER = ST.offer;   // ids the data uses, not words shown
const SF_KEY = 'jobfinder-stats-filter';
let statsF = (() => {
  try { const x = JSON.parse(localStorage.getItem(SF_KEY) || 'null'); if (x && typeof x === 'object') return {loc: String(x.loc || CITY_ALL), days: [7, 30, 0].includes(x.days) ? x.days : 0}; } catch (e) { jfWarn('reading the Statistics buttons from browser storage', e); }
  return {loc: CITY_ALL, days: 0};      // U-3: all open jobs by default, so these numbers are the ones the Decide list counts
})();
const isRelevant = j => 'EGP'.includes(j.category[0]);
const jobDay = j => String(j.published || '').slice(0, 10);  // A first-seen date is not a publication date.
const inDateWindow = (day, since, until) => (!since && !until) || (!!day && (!since || day >= since) && (!until || until >= day));
const daysAgoStr = n => addDays(ymd(new Date(Date.now())), -n);      // calendar days, not 24-hour steps: a clock change must not move a day
const srcGroup = s => /^Recruiter/.test(s) ? 'recruiters' : /Apify|paid/i.test(s) ? 'paid' : /Added by you/.test(s) ? 'added'
  : /^LinkedIn|job boards?|Arbeitnow|exec-appointments|RSS/i.test(s) ? 'boards' : 'employers';   // S20 defect 1: no country in the group names; the ids are not shown
const srcGroupName = g => ({recruiters: tr('stat.grp.recruiters'), paid: tr('stat.grp.paid'), added: tr('stat.grp.added'), boards: tr('stat.grp.boards'), employers: tr('stat.grp.employers')})[g] || g;
// S20: the words for an application's stage come from the tracker (POST /api/tracker/stage_words), not a list in the page; until they
// arrive (or if the route fails) the stage's own label is shown
const stw = {words: null, loading: false};
function stageWord(s) {          // S14-04: the stored value stays as it is; what is shown is the catalogue row of the stage, in the language of the screen
  if (STAGE_ROW[s]) return STAGE_ROW[s]();
  if (stw.words === null && window.JF_CTL && !stw.loading) {
    stw.loading = true;
    window.JF_CTL.post('/api/setup/tracker/stage_words', {stages: STAGES, lang: I18N.language}).then(r => { if (!r || !r.ok) throw new Error('no stage words'); stw.words = r.words; })
      .catch(err => { jfWarn('reading the words for your application stages', err); stw.words = {}; })
      .finally(() => { stw.loading = false; render(); });
  }
  return (stw.words || {})[s] || s;
}
// S20 E11: Your results by CV and angle, from POST /api/tracker/outcome_results (the route holds the numbers and the words; shown from 20 applications)
const oc = {r: null, loading: false, failed: false};
function ocLoad() {
  if (oc.loading) return; oc.loading = true;
  window.JF_CTL.post('/api/setup/tracker/outcome_results', {lang: I18N.language}).then(r => { if (!r || !r.ok) throw new Error('no outcome results'); oc.r = r; r.words.col = {cv: r.words['col.cv'], angle: r.words['col.angle'], applied: r.words['col.applied'], heard: r.words['col.heard'], interview: r.words['col.interview'], offer: r.words['col.offer'], nothing: r.words['col.nothing']}; })
    .catch(err => { jfWarn('reading your results by CV and angle', err); oc.failed = true; })
    .finally(() => { oc.loading = false; render(); });
}
function outcomesHtml() {
  if (!window.JF_CTL || oc.failed) return '';
  if (oc.r === null) { ocLoad(); return ''; }
  const w = oc.r.words, res = oc.r.results, head = `<h4 class="msub">${esc(w.title)}</h4>`;
  if (!res.shown) return head + `<p class="when">${esc(w.wait)}</p>`;
  // F2 (open item): the table is worked out from the tracker; a number counts only the applications this page can open (the ones in activity()), so each number equals its list
  const openKeys = new Set(activity().map(a => a.key)), only = ids => (ids || []).filter(k => openKeys.has(k));
  res.rows = res.rows.map(r => Object.assign({}, r, {ids: Object.fromEntries(Object.entries(r.ids || {}).map(([k, v]) => [k, only(v)])),
    applied: only(r.ids && r.ids.applied).length, heard: only(r.ids && r.ids.heard).length}));
  const go = (ids, what) => ids.length ? `<button class="cellact" data-drill="${esc(JSON.stringify({title: what, keys: ids}))}">${ids.length}</button>` : '0';
  const of = r => r.heard ? `<button class="cellact" data-drill="${esc(JSON.stringify({title: w.title, keys: r.ids.heard}))}">${esc(w.of.replace('{k}', r.heard).replace('{a}', r.applied))}</button>` : '0';
  return head + `<table class="act"><tr><th>${esc(w.col.cv)}</th><th>${esc(w.col.angle)}</th><th>${esc(w.col.applied)}</th><th>${esc(w.col.heard)}</th><th>${esc(w.col.interview)}</th><th>${esc(w.col.offer)}</th><th>${esc(w.col.nothing)}</th></tr>${res.rows.map(r =>
    `<tr><td>${esc(r.recorded ? r.cv || '' : w.not_recorded)}</td><td>${esc(r.angle || '')}</td><td>${go(r.ids.applied, w.col.applied)}</td><td>${of(r)}</td><td>${go(r.ids.interview, w.col.interview)}</td><td>${go(r.ids.offer, w.col.offer)}</td><td>${go(r.ids.nothing_yet, w.col.nothing)}</td></tr>`).join('')}</table><p class="when">${esc(w.small)}</p>` + adviceHtml();
}
// S79 What to fix: up to three plain lines under the table, from POST /api/tracker/advice (the route holds the numbers and every word; no AI, nothing leaves this PC)
const adv = {r: null, loading: false, failed: false};
function advLoad() {
  if (adv.loading) return; adv.loading = true;
  window.JF_CTL.post('/api/setup/tracker/advice', {lang: I18N.language}).then(r => { if (!r || !r.ok) throw new Error('no advice'); adv.r = r.advice; })
    .catch(err => { jfWarn('reading what your numbers show', err); adv.failed = true; })
    .finally(() => { adv.loading = false; render(); });
}
function adviceHtml() {
  if (!window.JF_CTL || adv.failed) return '';
  if (adv.r === null) { advLoad(); return ''; }
  const a = adv.r;
  if (!a.shown) return '';
  const w = a.words || {};
  const line = (l, i) => `<li>${esc(l.text)} <button class="linkbtn" data-advsee="${i}" aria-label="${esc(w.see + ': ' + l.text)}">${esc(w.see)}</button>
    <button class="linkbtn" data-advhide="${esc(l.kind)}">${esc(w.hide)}</button></li>`;
  return `<section class="advice" aria-label="${esc(a.head)}"><p class="when">${esc(a.head)}</p>
    ${a.lines.length ? `<ul>${a.lines.map(line).join('')}</ul>` : `<p class="when">${esc(a.none)}</p>`}
    ${a.hidden.length ? `<p><button class="linkbtn" data-advshow="1">${esc(w.show_hidden)}</button></p>` : ''}</section>`;
}
async function advPost(route, body, undoText) {
  try {
    const r = await window.JF_CTL.post('/api/setup/tracker/' + route, body);
    if (!r || !r.ok) throw new Error('advice change refused');
    adv.r = null; render();
    toast(String(undoText || '').replace(/\s*Undo\s*$/, ''),() => window.JF_CTL.post('/api/setup/tracker/advice_restore', {hidden: r.before}).then(() => { adv.r = null; render(); }).catch(err => jfWarn('putting the advice lines back', err)));
  } catch (err) { jfWarn('changing the advice lines', err); }
}
document.addEventListener('click', e => {
  const see = e.target.closest('[data-advsee]');
  if (see && adv.r) { const l = adv.r.lines[+see.dataset.advsee]; if (l) openDrill({title: l.text, keys: l.ids}); return; }
  const hd = e.target.closest('[data-advhide]');
  if (hd) { advPost('advice_hide', {kind: hd.dataset.advhide}, ((adv.r || {}).words || {}).hidden_undo || ''); return; }
  if (e.target.closest('[data-advshow]')) advPost('advice_show_all', {}, ((adv.r || {}).words || {}).shown_undo || '');
});
// S20 E13: reply speed, from POST /api/tracker/speed (the route holds the numbers and the words; from 3 replies)
const spd = {r: null, loading: false, failed: false};
function spdLoad() {
  if (spd.loading) return; spd.loading = true;
  window.JF_CTL.post('/api/setup/tracker/speed', {lang: I18N.language}).then(r => { if (!r || !r.ok) throw new Error('no reply speed'); spd.r = r; })
    .catch(err => { jfWarn('reading how fast employers reply', err); spd.failed = true; })
    .finally(() => { spd.loading = false; render(); });
}
function speedHtml() {
  if (!window.JF_CTL || spd.failed) return '';
  if (spd.r === null) { spdLoad(); return ''; }
  const w = spd.r.words, s = spd.r.speed, head = `<h4 class="msub">${esc(w.title)}</h4>`;
  if (!s.shown) return head + `<p class="when">${esc(w.unknown)}</p>`;
  const days = n => esc((n === 1 ? w.day : w.days).replace('{n}', n));
  const link = (n, ids) => `<button class="linkbtn" data-drill="${esc(JSON.stringify({title: w.title, keys: ids}))}">${days(n)}</button>`;
  return head + `<p class="when">${esc(w.typically)} ${days(s.typical)} &middot; ${esc(w.fastest)} ${link(s.fastest, s.ids.fastest)} &middot; ${esc(w.slowest)} ${link(s.slowest, s.ids.slowest)}</p>`;
}
// S20 E14: applications sent and replies per week, from POST /api/tracker/weekly (numbers and words are the route's); the last 8 weeks, or every week for All time
const wk = {r: null, loading: false, failed: false};
function wkLoad() {
  if (wk.loading) return; wk.loading = true;
  window.JF_CTL.post('/api/setup/tracker/weekly', {today: ymd(new Date()), lang: I18N.language}).then(r => { if (!r || !r.ok) throw new Error('no weekly numbers'); wk.r = r; })
    .catch(err => { jfWarn('reading your applications per week', err); wk.failed = true; })
    .finally(() => { wk.loading = false; render(); });
}
function weeklyHtml(allApps, appsP, since) {
  if (!window.JF_CTL || wk.failed) return '';
  if (wk.r === null) { wkLoad(); return ''; }
  const w = wk.r.words, rows = wk.r.weekly.rows, head = `<h4 class="msub">${esc(w.title)}</h4>`;
  if (!rows.length) return head + `<p class="when">${esc(w.empty)}</p>`;
  // F2/F14: the bars come from the tracker, the tiles and every list from the page's own applications (activity()); a bar counts only the applications the page can open, and
  // only those made in the period picked, so the bars add up to the Applied tile and each bar opens exactly its number
  const open = new Set((allApps || []).map(r => r.key)), inP = new Set((appsP || []).map(r => r.key));
  const shown = (since ? rows.filter(r => addDays(r.week, 6) >= since) : rows).map(r => Object.assign({}, r, {
    ids: {sent: r.ids.sent.filter(k => inP.has(k)), replies: r.ids.replies.filter(k => open.has(k))}}));
  shown.forEach(r => { r.sent = r.ids.sent.length; r.replies = r.ids.replies.length; });
  const pair = (word, k, r, n) => [word + ' ' + niceDate(r.week), n, n ? {title: word + ': ' + niceDate(r.week), keys: r.ids[k], since: ''} : null];
  const undated = (wk.r.weekly.undated_replies || []).filter(k => open.has(k));      // heard back, but the day is not known (read from the old marks): its own bar, so the bars add up to Heard back and no week is credited with them
  const replyPairs = shown.map(r => pair(w.replies, 'replies', r, r.replies)).concat(undated.length ? [[tr('stat.week.replies_undated'), undated.length, {title: tr('stat.week.replies_undated'), keys: undated, since: ''}]] : []);
  return head + bars(shown.map(r => pair(w.sent, 'sent', r, r.sent)), tr('stat.no_apps')) + bars(replyPairs, tr('stat.no_replies'));
}
// ---- Statistics > Search health (SEARCH-HEALTH-01): each saved search's useful share (suitable adverts out of those it fetched), its cost per suitable advert when a paid run's cost is known,
// and a plain flag with a suggestion for a search that mostly brings what you do not want. The rows and the words come from D.search_health (jf/search_health.py, written with the page); the page only draws them.
// The one button changes a search by the page's existing switch ([data-srch], /api/search/toggle) with its Undo, and shApply() keeps this list in step with it; nothing else is saved.
const shs = {now: new Map()};          // search id -> switched on (true) or off (false) since the page was drawn; the page's data is from the last search, and the Undo sets it back
const shMoney = x => '$' + x.toFixed(x > 0 && x < 0.01 ? 3 : 2);
function shApply(id, on) { shs.now.set(id, !!on); render(); }
function shRows() {           // the rows as they stand now: a search switched off here is off and is no longer flagged
  return (D.search_health || []).map(r => shs.now.has(r.id) ? Object.assign({}, r, {enabled: shs.now.get(r.id), flag: r.flag && shs.now.get(r.id)}) : r);
}
function shRowHtml(r) {
  const off = !r.enabled, flag = r.flag;
  const form = r.form === 'focused' ? tr('sh.form.focused') : r.form === 'broad' ? tr('sh.form.broad') : '';
  const share = !r.fetched ? tr('sh.none') : !r.judged ? tr('sh.few', {suit: r.suitable, n: r.fetched}) : tr('sh.share', {pct: r.percent, suit: r.suitable, n: r.fetched});
  const cost = r.cost_usd == null || !r.fetched ? '' : r.cost_per_suitable != null ? tr('sh.cost', {cost: shMoney(r.cost_usd), each: shMoney(r.cost_per_suitable)}) : tr('sh.cost_nothing', {cost: shMoney(r.cost_usd)});
  const words = (r.reword || {}).words || [];
  const advice = !flag ? '' : `<p class="when" role="status"><span class="chip warn">${esc(tr('sh.flag.chip'))}</span> ${esc(tr('sh.flag.say', {pct: r.percent}))}</p>
    <p class="when">${words.length ? `${esc(tr('sh.words.head'))} <b>${esc(words.join(', '))}</b>. ${esc(tr('sh.words.how'))} <button class="btn small" data-copy="${esc(words.join(', '))}">${esc(tr('sh.words.copy.btn'))}</button>` : esc(tr('sh.words.none'))}
    <button class="btn small" data-srch="${esc(r.id)}" data-on="1" title="${esc(tr('lis.sw_tip_off'))}">${esc(tr('lis.sw_it_off'))}</button></p>`;
  return `<li class="shrow${flag ? ' flagged' : ''}" data-shid="${esc(r.id)}"><b>${esc(r.name)}</b>${form ? ` <span class="when">(${esc(form)})</span>` : ''}${off ? ` <span class="chip">${esc(tr('sh.off.chip'))}</span>` : ''}
    <br><span class="when">${esc(share)}${cost ? ' &middot; ' + esc(cost) : ''}</span>${advice}</li>`;
}
function searchHealthHtml() {
  const rows = shRows().filter(r => r.enabled || r.fetched);
  if (!rows.length) return '';
  return `<h4 class="msub">${esc(tr('sh.title'))}</h4><p class="when">${esc(tr('sh.intro'))}</p>
   <ul class="reasons shlist" id="searchhealth">${rows.filter(r => r.flag).concat(rows.filter(r => !r.flag)).map(shRowHtml).join('')}</ul>`;
}
// ---- end Search health (SEARCH-HEALTH-01)
function statsPage() {
  const markets = [...new Set(D.jobs.map(j => j.market).filter(Boolean))].sort();
  if (statsF.loc !== CITY_ALL && !markets.includes(statsF.loc)) statsF.loc = CITY_ALL;
  const chip = (k, v, t) => `<button class="fchip${(k === 'loc' ? statsF.loc === v : statsF.days === +v) ? ' on' : ''}" data-sf="${k}:${v}">${t}</button>`;
  const sinceMonday = (new Date().getDay() + 6) % 7;             // days since this Monday (the week starts on Monday, local date)
  const since = statsF.days === 7 ? daysAgoStr(sinceMonday) : statsF.days ? daysAgoStr(27) : '';   // This week / Last 4 weeks (28 days) / All time
  const inCity = j => statsF.loc === CITY_ALL || j.market === statsF.loc;
  const until = since ? ymd(new Date()) : '';
  const inWindow = j => inDateWindow(jobDay(j), since, until);
  const rel = D.jobs.filter(j => isRelevant(j) && inCity(j));            // every relevant open job in the city
  const view = rel.filter(inWindow);                                      // ... published in the period
  const good = view.filter(j => 'EG'.includes(j.category[0]));
  const mk = j => marks[j.key] || {};
  const undecidedN = view.filter(j => { const m = mk(j); return !(m.saved || m.applied || m.rejected || m.reviewed); }).length;
  // the seven stage tiles (S20.19): each count with the number it is out of; Applied and after count the applications made in the period
  const noSearch = !(D.search_log || []).some(r => !r.trial) && !view.length;      // G15: jobs added by hand are counted: 'not known yet' only when there is no search and no job at all
  const goneRej = statsF.loc === CITY_ALL ? Object.keys(marks).filter(k => (marks[k] || {}).rejected && !/^mail:/.test(k) && !D.jobs.some(j => j.key === k)).length : 0;      // F5: rejected by you, the job itself no longer on any list: counted apart and said, never mixed into a number that opens a list
  const mcs = markCounts(D.jobs.filter(inCity)), cityN = D.jobs.filter(inCity).length;      // N7-02: Saved and Decided count jobs of any kind, as Apply and Decide do
  const prevSince = statsF.days === 7 ? daysAgoStr(sinceMonday + 7) : statsF.days ? daysAgoStr(55) : '';
  const prevN = statsF.days ? rel.filter(j => { const d = jobDay(j); return d && d >= prevSince && !(d >= since); }).length : null;
  const sinceWord = statsF.days === 7 ? tr('stat.prev_week') : tr('stat.prev_4w');
  const delta = prevN === null ? '' : view.length === prevN ? tr('stat.delta_same', {period: sinceWord}) : tr('stat.delta_change', {n: (view.length > prevN ? '+' : '-') + Math.abs(view.length - prevN), period: sinceWord});
  const openedUndecidedN = D.jobs.filter(j => inCity(j) && mk(j).opened_at && !(mk(j).saved || mk(j).applied || mk(j).rejected || mk(j).reviewed)).length;
  // each tile is a button: it opens the jobs (Decide, in the city you picked) or the applications behind the number
  const spec = o => { const result = Object.assign({loc: statsF.loc, since}, o); if (result.since && !Object.hasOwn(o, 'until')) result.until = until; return result; };      // what a click opens: the jobs, in this city and period
  const tile = (n, l, tip, goTo, base) => { const att = !goTo ? '' : typeof goTo === 'object' ? ` data-drill="${esc(JSON.stringify(goTo))}"` : ` data-go="${goTo}"`;
    const of = base && base[1] ? `<small class="when">${tr('stat.of', {a: base[0], b: base[1]})}</small><progress max="${base[1]}" value="${base[0]}" aria-hidden="true"></progress>` : '';
    return `<${goTo ? 'button' : 'div'} class="mtile${goTo ? ' act' : ''}"${att}${tip ? ` title="${esc(tip)}"` : ''}><b>${n}</b><span>${l}</span>${of}${goTo ? `<em class="showit">${tr('stat.show_them')} &rarr;</em>` : ''}</${goTo ? 'button' : 'div'}>`; };
  const when = statsF.days === 7 ? tr('stat.when_week') : statsF.days ? tr('stat.when_4w') : tr('stat.when_all');
  const whenA = statsF.days === 7 ? tr('stat.apps_when_week') : statsF.days ? tr('stat.apps_when_4w') : tr('stat.apps_when_all');      // N7-13: applications are not 'published'; they are made in the period
  // jobs per day (7 days) or per week (30 days, all time), by the day the advert was published: a job that has closed since
  // is no longer in the list, so the older the day, the more it is undercounted
  const perDay = {};
  view.forEach(j => { const d = jobDay(j); if (d) { const k = statsF.days === 7 ? d : weekOf(d); perDay[k] = (perDay[k] || 0) + 1; } });
  const dayRows0 = statsF.days === 7
    ? Array.from({length: sinceMonday + 1}, (_, i) => { const d = daysAgoStr(sinceMonday - i); const label = new Date(d + 'T00:00:00').toLocaleDateString(I18N.language, {weekday: 'short', day: 'numeric', month: 'short'});
        return [label, perDay[d] || 0, spec({title: tr('stat.t.published_day', {label}), rel: 1, since: d, until: d})]; })
    : Object.entries(perDay).sort().map(([w, n]) => [tr('stat.day.wc', {date: niceDate(w)}), n, spec({title: tr('stat.t.published_week', {date: niceDate(w)}), rel: 1, since: since && w < since ? since : w, until: until && until < addDays(w, 6) ? until : addDays(w, 6)})]);
  const undated = view.filter(j => !jobDay(j)).length;      // U-32: the bars add up to the tile, so jobs with no publish date get their own bar
  const dayRows = undated ? dayRows0.concat([[tr('stat.day.none'), undated, spec({title: tr('stat.t.published_none'), rel: 1, nodate: 1})]]) : dayRows0;
  // your pipeline over the relevant jobs in view
  const opened = view.filter(j => mk(j).opened_at).length, saved = view.filter(j => mk(j).saved).length, applied = view.filter(j => mk(j).applied).length;
  const allApps = activity().filter(r => r.status === ST_APPLIED && (statsF.loc === CITY_ALL || r.city === statsF.loc));
  const appsP = allApps.filter(r => !since || (r.applied && String(r.applied).slice(0, 10) >= since));
  const heardApps = appsP.filter(r => HEARD_RE.test(r.stage || '')), intApps = appsP.filter(r => INTERVIEWED_RE.test(r.stage || '')), offerApps = appsP.filter(r => r.stage === ST_OFFER);
  const heardN = heardApps.length, intN = intApps.length, offerN = offerApps.length;
  const stage = s => allApps.filter(r => (r.stage || ST_APPLIED) === s).length;
  const moved = stage(ST_INT) + stage(ST_INT2) + stage(ST_OFFER);
  const mailIn = (D.mail || []).filter(x => !since || (x.date || '') >= since);
  const mailN = k => mailIn.filter(x => x.kind === k).length;
  const mailBtn = (k, word, title) => mailN(k) ? `<button class="linkbtn" data-drill="${esc(JSON.stringify({title, mail: k, since}))}" title="${tr('stat.show_mails')}">${mailN(k)} ${word}</button>` : `0 ${word}`;
  const pipe = [[tr('stat.pipe.relevant'), view.length, spec({title: tr('stat.t.relevant'), rel: 1})], [tr('stat.pipe.opened'), opened, spec({title: tr('stat.t.opened'), rel: 1, mark: 'opened'})],
    [tr('stat.pipe.saved'), saved, spec({title: tr('stat.t.saved'), rel: 1, mark: 'saved'})], [tr('stat.pipe.applied'), appsP.length, spec({title: tr('stat.t.apps_made', {when: whenA}), keys: appsP.map(r => r.key), since: ''})]];      // F8: one Applied number (the tile's, U-24); the label and the heading say it counts all your applications, not only those among the relevant jobs
  // where the jobs come from (a job found by two sources counts for both; 'only here' = no other group found it)
  const groups = {};
  view.forEach(j => {
    const names = (j.sources && j.sources.length ? j.sources.map(s => s.source) : [j.source]).map(srcGroup), set = [...new Set(names)];
    set.forEach(g => { const x = groups[g] || (groups[g] = {n: 0, good: 0, only: 0}); x.n++; if ('EG'.includes(j.category[0])) x.good++; if (set.length === 1) x.only++; });
  });
  const srcRows = Object.entries(groups).sort((x, y) => y[1].n - x[1].n);
  const cell = (n, sp) => n ? `<button class="cellact" data-drill="${esc(JSON.stringify(sp))}" title="${showJobs(n)}">${n}</button>` : '0';
  const paidOnly = view.filter(j => (j.sources || []).length && j.sources.every(s => /LinkedIn search \(Apify\)/.test(s.source))).length;
  const spend = (D.apify_runs || []).reduce((s, r) => s + (r.cost_usd || 0), 0);
  // what the last real search read and kept (the funnel); the first stages are for both cities
  const real = (D.search_log || []).filter(r => !r.trial), last = real[real.length - 1];
  const keptCity = D.jobs.filter(j => !j.carried && inCity(j)).length;      // F3: the last search kept these; application records carried from your marks are not part of it
  const funnel = last ? [[tr('stat.funnel.read'), last.read, tr('stat.funnel.all_cities'), null], [tr('stat.funnel.unique'), last.unique, tr('stat.funnel.all_cities'), null],
    [tr('stat.funnel.kept'), keptCity, '', {title: tr('stat.t.kept'), loc: statsF.loc, search: 1}], [tr('stat.funnel.relevant'), rel.length, '', {title: tr('stat.t.relevant_open'), loc: statsF.loc, rel: 1}]] : [];
  const fmax = Math.max(1, ...funnel.map(f => f[1]));
  const reasons = (D.rejected_reasons || []).filter(r => r[1] > 0);
  return `<section class="mpanel" id="mj-stats-top"><div class="shead"><h3>${ICON.chart}${esc(tr('stat.activity_title'))}</h3>
   <div class="mbtns"><button class="btn" data-mkreport="1" id="mkreport">${tr('stat.make_report')}</button><button class="btn" id="csv">${tr('stat.csv')}</button><button class="btn" id="print">${tr('stat.print')}</button></div></div>
  <div class="sfbar"><span class="fgroup"><span class="dlabel">${tr('stat.place')}</span>${chip('loc', CITY_ALL, tr('stat.all_places'))}${markets.map(m => chip('loc', m, esc(m))).join('')}</span>
   <span class="fgroup"><span class="dlabel">${tr('stat.period')}</span>${chip('days', 7, tr('stat.this_week'))}${chip('days', 30, tr('stat.last4'))}${chip('days', 0, tr('stat.all_time'))}</span></div>
  ${since ? `<p class="when" id="stat-now-note">${tr('stat.now_note')}${statsF.days === 7 && sinceMonday === 0 ? ' ' + tr('stat.week_one_day') : ''}</p>` : ''}
  <div class="mtiles m7">${tile(noSearch ? tr('stat.not_known') : view.length, tr('stat.tile.found') + `<small class="when">${esc(since ? tr('stat.found.what_period', {from: niceDate(since), to: niceDate(until)}) : tr('stat.found.what'))}</small>`, tr('stat.tip.found', {when, delta: delta ? ' ' + delta + '.' : ''}), view.length && !noSearch ? spec({title: tr('stat.t.relevant'), rel: 1}) : null, null)}
   ${tile(mcs.decided.length, tr('stat.tile.decided') + `<small class="when">${esc(tr('stat.decided.parts', mcs.parts))}${goneRej ? esc('; ' + tr('stat.decided.gone', {n: goneRej})) : ''}</small>`, tr('stat.tip.decided'), mcs.decided.length ? spec({title: tr('stat.t.decided'), keys: mcs.decided, since: ''}) : null, [mcs.decided.length, cityN])}
   ${tile(mcs.saved.length, tr('stat.tile.saved'), tr('stat.tip.saved'), mcs.saved.length ? spec({title: tr('stat.t.saved_now'), keys: mcs.saved, since: ''}) : null, [mcs.saved.length, cityN])}
   ${tile(appsP.length, tr('stat.tile.applied'), tr('stat.tip.applied', {when: whenA}), appsP.length ? spec({title: tr('stat.t.apps_made', {when: whenA}), keys: appsP.map(r => r.key), since: ''}) : null, null)}
   ${tile(heardN, tr('stat.tile.heard'), tr('stat.tip.heard'), heardN ? spec({title: tr('stat.t.apps_heard', {when: whenA}), keys: heardApps.map(r => r.key), since: ''}) : null, [heardN, appsP.length])}
   ${tile(intN, tr('stat.tile.interviews') + (intApps.some(r => r.stage_source === 'old marks') ? `<small class="when">${esc(tr('stat.interviews.old', {n: intApps.filter(r => r.stage_source === 'old marks').length}))}</small>` : ''), tr('stat.tip.opens_apps'), intN ? spec({title: tr('stat.t.apps_interviews', {when: whenA}), keys: intApps.map(r => r.key), since: ''}) : null, [intN, appsP.length])}
   ${tile(offerN, tr('stat.tile.offers'), tr('stat.tip.opens_apps'), offerN ? spec({title: tr('stat.t.apps_offers', {when: whenA}), keys: offerApps.map(r => r.key), since: ''}) : null, [offerN, appsP.length])}
  </div>
  <p class="when">${delta ? esc(delta) + ' &middot; ' : ''}${openedUndecidedN ? `<button class="linkbtn" data-drill="${esc(JSON.stringify(spec({title: tr('stat.t.opened_undecided'), mark: 'openedundecided', since: ''})))}">${tr('stat.opened_undecided', {n: openedUndecidedN})}</button> &middot; ` : ''}</p>
  <p class="when" id="statdecide">${(() => { const dc = decideCounts(D.jobs); const jobsW = dc.todo === 1 ? tr('stat.job_1') : tr('stat.job_n', {n: dc.todo}), goodW = dc.good === 1 ? tr('stat.good_1') : tr('stat.good_n', {n: dc.good}), moreW = dc.potential === 1 ? tr('stat.more_1') : tr('stat.more_n', {n: dc.potential}); return tr('stat.decide.line', {jobs: jobsW, good: goodW, review: dc.review, more: moreW}); })()}</p>
  <p class="when">${noSearch ? tr('stat.note.relevant_none') : tr('stat.note.relevant', {n: view.length, when, place: statsF.loc === CITY_ALL ? '' : ', ' + esc(statsF.loc)})} ${tr('stat.note.count')} ${statsF.days && rel.some(j => !jobDay(j)) ? tr('stat.note.unknown_publish') : ''}</p>
    <p class="when">${tr('stat.apps_overall', {list: STAGES.map(s => [s, stage(s)]).filter(x => x[1]).map(x => `<button class="linkbtn" data-drill="${esc(JSON.stringify(spec({title: tr('stat.t.apps_stage', {stage: stageWord(x[0]).toLowerCase()}), stage: x[0], since: ''})))}" title="${x[1] === 1 ? tr('stat.show_app') : tr('stat.show_apps', {n: x[1]})}">${tr('stat.apps_stage_n', {stage: esc(stageWord(x[0])), n: x[1]})}</button>`).join(' &middot; ') || tr('stat.none_yet')})}
    ${mailIn.length ? tr('stat.mail.line', {period: since ? tr('stat.mail.in_period') : '', sent: mailBtn('applied', tr('stat.mail.sent'), tr('stat.t.mail_sent')), rej: mailBtn('rejected', mailN('rejected') === 1 ? tr('stat.mail.rej_1') : tr('stat.mail.rej_n'), tr('stat.t.mail_rej')), inv: mailBtn('interview', mailN('interview') === 1 ? tr('stat.mail.inv_1') : tr('stat.mail.inv_n'), tr('stat.t.mail_inv'))}) : ''}</p>
  ${speedHtml()}
  <h4 class="msub">${tr('stat.src.title')}</h4>
  ${srcRows.length ? `<table class="act"><tr><th>${tr('stat.src.source')}</th><th>${tr('stat.src.relevant')}</th><th>${tr('stat.src.good')}</th><th title="${tr('stat.src.only_tip')}">${tr('stat.src.only')}</th></tr>${srcRows.map(([g, x]) =>
    `<tr><td>${esc(srcGroupName(g))}</td><td>${cell(x.n, spec({title: tr('stat.t.from_group', {g: srcGroupName(g)}), rel: 1, grp: g}))}</td><td>${cell(x.good, spec({title: tr('stat.t.good_from_group', {g: srcGroupName(g)}), good: 1, grp: g}))}</td><td>${cell(x.only, spec({title: tr('stat.t.only_group', {g: srcGroupName(g)}), rel: 1, grp: g, only: 1}))}</td></tr>`).join('')}</table>
   <p class="when">${tr('stat.src.click')}</p>` : `<p class="when">${tr('stat.src.nothing')}</p>`}
  ${searchHealthHtml()}
  <details class="padv" id="mj-more" data-plist="__more"${profOpen.has('__more') ? ' open' : ''}><summary><b>${esc(wk.r ? wk.r.words.more : '…')}</b></summary>
  ${weeklyHtml(allApps, appsP, since)}
  <div class="mcols"><div><h4 class="msub">${statsF.days === 7 ? tr('stat.perday') : tr('stat.perweek')}</h4>${bars(dayRows, tr('stat.no_jobs'))}
    <p class="when">${tr('stat.perday_note')}</p></div>
   <div><h4 class="msub">${tr('stat.pipeline')}</h4>${bars(pipe, tr('stat.no_jobs'))}</div></div>
  ${paidSeen() ? `<p class="when">${tr('stat.paid.line', {cost: '$' + spend.toFixed(2), only: paidOnly ? tr('stat.paid.only', {link: `<button class="linkbtn" data-drill="${esc(JSON.stringify(spec({title: tr('stat.t.paid_only'), rel: 1, paid: 1})))}" title="${tr('stat.show_these')}">${tr('stat.paid.of_here', {n: paidOnly})}</button>`, each: '$' + (spend / paidOnly).toFixed(2)}) : ''})}</p>` : ''}
  <div class="mcols"><div><h4 class="msub">${tr('stat.funnel.title')}</h4>${funnel.length ? '<div class="bars">' + funnel.map(([k, n, note, sp]) => {
    const inner = `<span>${esc(k)}${note ? ` <em class="when">(${note})</em>` : ''}</span><i style="width:${Math.max(2, 100 * n / fmax)}%"></i><b>${n.toLocaleString(I18N.language)}</b>`;
    return sp ? `<button class="bar act" data-drill="${esc(JSON.stringify(sp))}" title="${tr('stat.show_these')}">${inner}</button>` : `<div class="bar">${inner}</div>`; }).join('') + '</div>' : `<p class="when">${tr('stat.funnel.none')}</p>`}</div>
   <div><h4 class="msub">${tr('stat.reasons.title')}</h4>${reasons.length ? '<ul class="reasons">' + reasons.map(r => `<li><b>${r[1].toLocaleString(I18N.language)}</b> ${esc(r[0])}</li>`).join('') + '</ul><p class="when">' + tr('stat.reasons.total', {n: Math.max(D.total_rejected || 0, reasons.reduce((s, r) => s + r[1], 0)).toLocaleString(I18N.language)}) + ` <button class="linkbtn" data-find-focus="1">${tr('stat.reasons.look')}</button></p>` : `<p class="when">${tr('stat.reasons.none')}</p>`}</div></div>
  ${outcomesHtml()}
  </details>
  ${(n => n ? `<p class="when"><button class="linkbtn" data-drill="${esc(JSON.stringify({title: tr('stat.t.no_reason'), mark: 'noreason', loc: CITY_ALL}))}">${n === 1 ? tr('stat.noreason.btn_1') : tr('stat.noreason.btn_n', {n})}</button> ${n === 1 ? tr('stat.noreason.rest_1') : tr('stat.noreason.rest_n')}</p>` : '')(D.jobs.filter(j => { const m = marks[j.key] || {}; return m.rejected && !m.reason; }).length)}
  </section>`;
}
function mine(parts) {    // parts: {needs, apps, fin} for My job search; null: only Tool statistics (the Statistics page)
  const a = activity();
  const runs = (D.search_log || []).filter(r => !r.trial);
  const tile = (n, l) => `<div class="mtile"><b>${n}</b><span>${String(n) === '1' ? l.replace('searches', 'search').replace('adverts', 'advert').replace('matches', 'match') : l}</span></div>`;
  const byCity = c => a.filter(r => r.city === c);
  const cities = [...new Set(a.map(r => r.city).filter(Boolean))];
  const weeks = {}; a.filter(r => r.applied).forEach(r => { const w = weekOf(r.applied); weeks[w] = (weeks[w] || 0) + 1; });
  const table = (list, cols) => list.length ? `<table class="act"><tr>${cols.map(c => `<th>${c[0]}</th>`).join('')}</tr>${list.map(r =>
    `<tr>${cols.map(c => `<td>${c[1](r)}</td>`).join('')}</tr>`).join('')}</table>` : `<p class="when">${tr('mine.none_yet')}</p>`;
  const link = r => r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.title)}</a>` : esc(r.title);
  const jump = (id, t) => `<button class="btn small" data-jump="${id}">${t}</button>`;
  if (parts === null) return `<section class="mine">${statsPage()}</section>`;
  // 3 Follow up: your applications (the same list as Applications, follow-ups due on top), job e-mails to confirm,
  // Finished, the report last (the owner, 16 Nov 2026: no separate Follow-ups due block repeating the rows)
  return `<section class="mine">
  ${parts.apps}
  ${mailHtml()}
  ${parts.fin}
  ${reportsLink()}
  ${reportHtml()}
</section>`;
}
// ---- 'What I'm looking for': edit the lists, Preview (what changes among the titles already found), then Save
// E9-07: a screen that reads its data when it is first opened says when the read failed and offers Try again, once per press:
// it used to say "Loading ..." for ever, and ask again at every redraw. `apply` stores the answer and throws when it is no answer.
const loads = {};
function loadScreen(key, route, apply, loadingText) {
  const st = loads[key] || (loads[key] = {busy: false, failed: false});
  if (st.failed) return `<p class="when" role="alert">${esc(tr('load.failed'))} <button class="btn small" data-loadretry="${esc(key)}">${esc(tr('load.try_again'))}</button></p>`;
  if (!st.busy) {
    st.busy = true;
    window.JF_CTL.post(route).then(r => apply(r)).catch(() => { st.failed = true; }).finally(() => { st.busy = false; render(); });
  }
  return `<p class="when" role="status">${esc(loadingText)}</p>`;
}
let prof = null, profX = null, profEdited = false;
let scoreS = null, scoreEdited = false, scorePreviewed = false, scoreOut = '';
// 'Scoring': every number that decides a job's score, with its own Preview (re-scores the last search) and Save
function scoringHtml() {
  if (!scoreS) return loadScreen('scoring', '/api/scoring', r => { if (!r || r.error) throw new Error('scoring'); scoreS = r; }, tr('set.data.loading'));
  const num = (path, v, step, title) => `<input type="number" class="snum" data-sc="${path}" value="${v}" step="${step || 1}" min="0"${title ? ` title="${esc(title)}"` : ''}>`;
  const box = (label, input, note) => `<label class="sbox"><span>${label}</span><span class="sval">${input}<em>${esc(tr('set.data.points'))}</em>${note ? `<small>${note}</small>` : ''}</span></label>`;
  return `<h3>${esc(tr('set.data.sc_title'))}</h3>

  <div class="pbtns"><button class="btn" id="s-preview"${scoreEdited ? '' : ' disabled'}>${esc(tr('set.data.sc_preview'))}</button>
   <button class="btn primary" id="s-save"${scorePreviewed ? '' : ' disabled'}>${esc(tr('set.data.sc_save'))}</button>
   <button class="btn ghost" id="s-undo"${scoreEdited ? '' : ' disabled'}>${esc(tr('set.data.sc_discard'))}</button>
   <span class="when">${esc(scoreEdited ? (scorePreviewed ? tr('set.data.sc_previewed') : tr('set.data.sc_changed')) : tr('set.data.sc_none'))}</span></div>
  <div id="s-out">${scoreOut}</div>
  <h4 class="msub">${esc(tr('set.data.sc_parts'))}</h4>
  <div class="sgrid s4">${scoreS.weights.map((w, i) => box(`${i + 1}. ${esc(w.label)}`, num('weights.' + i, w.points), tr('set.data.default', {n: w.default}))).join('')}</div>
  <h4 class="msub">${esc(tr('set.data.sc_industries'))}</h4>
  <div class="sgrid s3">${scoreS.industries.map((g, i) => box(esc(g.name) + (g.core ? ` <b>${esc(tr('set.data.sc_core'))}</b>` : ''), num('industries.' + i, g.points))).join('')}</div>
  <div class="srule"><b>${esc(tr('set.data.sc_out_head'))}</b> ${esc(tr('set.data.sc_out_above'))} ${num('outside.pivot', scoreS.outside.pivot)} ${esc(tr('set.data.sc_out_at'))} ${num('outside.factor', scoreS.outside.factor, 0.05, tr('set.data.sc_full'))}, ${esc(tr('set.data.sc_out_most'))} ${num('outside.cap', scoreS.outside.cap)}.</div>
  <div class="slevels"><b>${esc(tr('set.data.sc_levels'))}</b>
   <label class="chip good">${esc(tr('set.data.lvl_excellent'))} ${num('bands.excellent', scoreS.bands.excellent)}</label><label class="chip good">${esc(tr('set.data.lvl_good'))} ${num('bands.good', scoreS.bands.good)}</label>
   <label class="chip warn">${esc(tr('set.data.lvl_potential'))} ${num('bands.potential', scoreS.bands.potential)}</label><label class="chip">${esc(tr('set.data.lvl_low'))} ${num('bands.borderline_floor', scoreS.bands.borderline_floor)}</label></div>`;
}
function scoreSet(path, value) {
  const [part, key] = path.split('.');
  if (part === 'weights' || part === 'industries') scoreS[part][+key].points = value; else scoreS[part][key] = value;
  scoreEdited = true; scorePreviewed = false;
  const out = document.getElementById('s-out'); scoreOut = ''; if (out) out.innerHTML = '';
  for (const id of ['s-preview', 's-undo']) { const b = document.getElementById(id); if (b) b.disabled = false; }
  const sv = document.getElementById('s-save'); if (sv) sv.disabled = true;
}
function scorePreviewHtml(r) {
  if (r.error) return `<p class="problem">${esc(r.error)}</p>`;
  const lv = Object.keys(r.before), lvName = [tr('set.data.lvl_excellent'), tr('set.data.lvl_good'), tr('set.data.lvl_potential'), tr('set.data.lvl_review'), tr('set.data.lvl_not')];
  return `<div class="preview"><p>${tr('set.data.sc_rescored', {checked: r.checked, moved: `<b>${r.moved}</b>`, levels: `<b>${r.level_changes}</b>`})}</p>
   <table class="act"><tr><th></th>${lv.map((l, i) => `<th>${esc(lvName[i] || l)}</th>`).join('')}</tr>
    <tr><td title="${esc(tr('set.data.sc_now_tip'))}">${esc(tr('set.data.sc_now'))}</td>${lv.map(l => `<td>${r.before[l]}</td>`).join('')}</tr><tr><td>${esc(tr('set.data.sc_with'))}</td>${lv.map(l => `<td><b>${r.after[l]}</b></td>`).join('')}</tr></table>
   <ul>${r.examples.map(x => `<li>${esc(x.job)}: ${x.from} &rarr; <b style="color:var(--${x.to > x.from ? 'green' : 'red'})">${x.to}</b>${x.from_level !== x.to_level ? ` (${esc(x.from_level)} &rarr; ${esc(x.to_level)})` : ''}</li>`).join('') || `<li>${esc(tr('set.data.sc_nothing'))}</li>`}</ul>
   <p class="when">${esc(tr('set.data.sc_note'))}</p></div>`;
}
// LinkedIn Search Automation (drawn by Python into the technical sections): kept whole, folded under the paid switch on
// What I'm looking for (workflow stage 4), so "is it worth keeping on?" is answered next to the switch
// It is moved the first time this page is drawn when served (the Run bar's script, which sets JF_CTL, loads after this
// one); opened as a plain file the page cannot be edited, so the panel stays under Statistics there.
let LI_PANEL = null;
const liPanel = () => { if (LI_PANEL === null) { const el = document.querySelector('#techbox #li-search'); LI_PANEL = el ? el.outerHTML : ''; if (el) el.remove(); } return LI_PANEL; };
// Settings is ONE page in TABS, one per group (18 Nov 2026; DESIGN-LANGUAGE rule 3). Basic shows the everyday tabs; Advanced adds the rest.
// N-D: two halves: 'search' (what is searched for, for whom) and 'program' (the tool itself: look, reminders, connections, data)
const SETTINGS_TABS = [{id: 'looking', group: 'search', label: () => tr('set.tab.looking')}, {id: 'searches', group: 'search', label: () => tr('set.ns.title')}, {id: 'places', group: 'search', label: () => tr('set.tab.places')}, {id: 'sources', group: 'search', label: () => tr('set.tab.sources')}, {id: 'leave-out', group: 'search', label: () => tr('set.tab.leave_out')}, {id: 'cvs', group: 'search', label: () => tr('set.tab.cvs')},
  {id: 'scoring', group: 'search', label: () => tr('set.tab.scoring'), advanced: true}, {id: 'look', group: 'program', label: () => tr('set.tab.look')}, {id: 'reminders', group: 'program', label: () => tr('set.tab.reminders')}, {id: 'connections', group: 'program', label: () => tr('set.tab.connections')}, {id: 'data', group: 'program', label: () => tr('set.tab.data')}];
// N-D: Language, Appearance and the hints, inside Settings (the same switches as the Job Finder menu, through the same handlers)
function lookHtml() {
  const tipsOff = !!(marks['pref:tips'] || {}).off, th = curTheme();
  const seg = (items, label) => `<div class="slevel" role="group" aria-label="${esc(label)}">${items.join('')}</div>`;
  return `<section class="mpanel"><h3>${tr('lang.ui.label')}</h3>${seg(((I18N || {}).choices || []).map(c => `<button class="btn small${c.code === I18N.language ? ' on' : ''}" data-lang-set="${esc(c.code)}" lang="${esc(String(c.code).slice(0, 2))}" aria-pressed="${c.code === I18N.language}">${esc(c.name)}</button>`), tr('lang.ui.label'))}</section>
    <section class="mpanel"><h3>${tr('menu.appearance')}</h3>${seg([['dark', tr('menu.dark')], ['light', tr('menu.light')]].map(([k, n]) => `<button class="btn small${th === k ? ' on' : ''}" data-look-theme="${k}" aria-pressed="${th === k}">${esc(n)}</button>`), tr('menu.appearance'))}</section>
    <section class="mpanel"><h3>${tr('set.look.hints_h')}</h3>${seg([[false, tr('set.look.hints_on')], [true, tr('set.look.hints_off')]].map(([off, n]) => `<button class="btn small${tipsOff === off ? ' on' : ''}" data-tips-set="${off ? 'off' : 'on'}" aria-pressed="${tipsOff === off}">${esc(n)}</button>`), tr('set.look.hints_h'))}</section>`;
}
let stab = 'looking', slevel = 'basic';
try { stab = localStorage.getItem('jf-stab') || stab; slevel = localStorage.getItem('jf-slevel') || slevel; } catch (e) { jfWarn('remembering the Settings tab', e); }
// N-A: every Settings tab has its own address (#/settings/places ...); #/settings alone is the first tab
function stabFromHash(h) {
  const parts = String(h || '').split('?'), m = /^#\/settings(?:\/([a-z-]+))?$/.exec(parts[0]); if (!m) return '';
  // the old addresses of the cards that moved to Search sources: the paid card, and a key link from the guide (Connections, ?source=...)
  if (m[1] === 'paid' || (m[1] === 'connections' && /(^|&)(source|focus)=/.test(parts[1] || '') && !/(^|&)focus=(mail|ai)\b/.test(parts[1] || ''))) return 'sources';
  return SETTINGS_TABS.some(t => t.id === m[1]) ? m[1] : SETTINGS_TABS[0].id;
}
function stabSet(id) {
  if (id === 'searches' && stab !== 'searches' && !nsView.pending && !nsView.draft) {
    nsView.data = null;
    nsView.error = '';
  }
  if (id === 'sources' && stab !== 'sources') { cov.r = null; cov.failed = false; }
  stab = id;
  if (id === 'scoring' && slevel !== 'advanced') slevel = 'advanced';
  if (id === 'looking' && !lk.dirty && !lk.failed) lk.a = null;
  settingsKeep();
}
const settingsKeep = () => { try { localStorage.setItem('jf-stab', stab); localStorage.setItem('jf-slevel', slevel); } catch (e) { jfWarn('remembering the Settings tab', e); } };
const resumeSetup = () => window.JF_SETUP_PAUSED ? `<a class="btn small nextgo" href="/setup?resume=1">${esc(tr('setup.resume'))}</a>` : '';
function nextStepsHtml() {
  const roles = ((prof || []).find(l => l.key === 'target_roles') || {items: []}).items.length;
  const steps = [[roles, tr('set.next.looking'), 'looking'], [plRows === null || plRows === undefined ? 1 : plRows.length, tr('set.next.places'), 'places'], [(D.cvs || []).length, tr('set.next.cv'), 'cvs'],
    [(D.search_log || []).some(r => !r.trial), tr('set.next.search'), ''], [(window.JF_CONN || {}).gmail, tr('set.next.mail'), 'connections']].filter(s => !s[0]);
  if (!steps.length) return '';
  return `<details id="s-next" data-plist="__next"${profOpen.has('__next') ? ' open' : ''}><summary>${esc(tr('set.next.title'))}</summary><ol>${steps.map(s => `<li>${s[2] ? `<a data-stab="${s[2]}" href="#/settings/${s[2]}">${s[1]}</a>` : s[1]}</li>`).join('')}</ol></details>`;
}
function profileHtml() {
  if (!window.JF_CTL) {
    return `<section class="mine"><p class="when"><b>${tr('set.offline')}</b></p>${(D.profile || []).map(l => `<h3>${esc(plLabel(l))}</h3><div class="words">${l.items.map(w => `<span class="chip">${esc(w)}</span>`).join(' ')}</div>`).join('')}</section>`;
  }
  if (!prof) return loadScreen('profile', '/api/profile', r => { if (!r || !r.lists) throw new Error('profile'); prof = r.lists; profX = {intl: r.intl, industries: r.industries}; }, tr('set.loading'));
  const tabs = SETTINGS_TABS.filter(t => (slevel === 'advanced' || !t.advanced) && !(t.id === 'scoring' && D.own_roles));      // G3: the Scoring page belongs to a profile that scores by title words
  if (!tabs.some(t => t.id === stab)) stab = 'looking';
  const lists = (adv, area) => prof.filter(l => (l.everyday === false) === adv && l.key.startsWith('area:') === area).map(plist).join('');
  const panel = {
    searches: () => namedSearchesHtml(),
    looking: () => `<section class="mpanel">${lookingHtml()}</section>
      <section class="mpanel"><h3>${tr('set.titles_places')}</h3>${lists(false, false)}</section>
      ${slevel === 'advanced' ? `<section class="mpanel"><details class="padv" data-plist="__adv"${profOpen.has('__adv') ? ' open' : ''}><summary><b>${tr('set.adv_title')}</b></summary>${lists(true, false)}</details></section>` : ''}`,
    places: () => `<section class="mpanel"><h3>${tr('set.places.intl_h')}</h3>
      ${Object.entries(profX.intl).map(([m, on]) => `<label class="pswitch"><input type="checkbox" data-pintl="${esc(m)}"${on ? ' checked' : ''}> ${esc(tr('set.places.intl_label', {market: m}))}</label>`).join('')}</section>
      <section class="mpanel" id="mj-places">${placesHtml()}</section><section class="mpanel">${lists(false, true)}</section>`,
    sources: () => sourcesHtml(),
    'leave-out': () => `<section class="mpanel">${wordsHtml()}</section><section class="mpanel">${employersHtml()}</section><section class="mpanel" id="mj-learned">${learnedHtml()}</section>`,
    cvs: () => `<section class="mpanel" id="mj-cvs">${cvsHtml()}</section><section class="mpanel" id="mj-bank">${bankHtml()}</section>${sendCheckHtml()}`,
    scoring: () => `<section class="mpanel spanel">${scoringHtml()}</section>`,
    look: lookHtml,
    reminders: () => `<section class="mpanel"><h3>${esc(AFN ? tr('set.rem.report_title', {name: AFN}) : tr('set.rem.report_title_none'))}</h3>
      <p class="when">${esc(tr('set.rem.report_to'))} <input type="text" class="repto" data-reportto="1" maxlength="60" placeholder="${esc(tr('set.rem.report_example'))}" value="${esc(AFN)}" aria-label="${esc(tr('set.rem.report_who'))}">
      ${AFN_PACK && AFN !== AFN_PACK ? `<button class="btn small" data-reportuse="1">${esc(tr('set.rem.report_use', {name: AFN_PACK}))}</button>` : ''} ${esc(tr('set.rem.report_day'))} <input type="number" class="repday" data-repday="1" min="1" max="28" value="${reportDay()}" aria-label="${esc(tr('set.rem.report_day_aria'))}"></p></section>
      ${scheduleHtml()}`,
    connections: () => `<div id="pp-conn">${connHtml('gmail')}</div>${cloudAiHtml()}${pasteCardHtml()}`,
    data: () => autoBackupHtml() + restoreHtml() + foldersHtml() + trashHtml() + yourDataHtml() + creditsHtml()};       // W22: Your data (S60): Back up now and the automatic backup, then Restore from a backup
  return `<section class="mine prof">
  <div class="phead"><div><h3>${tr('set.title')}</h3>
   <div class="slevel" role="group" aria-label="${tr('set.level.label')}"><button class="btn small${slevel === 'basic' ? ' on' : ''}" id="s-level" data-slevel="basic">${tr('set.level.basic')}</button><button class="btn small${slevel === 'advanced' ? ' on' : ''}" data-slevel="advanced">${tr('set.level.advanced')}</button></div></div>
    ${resumeSetup()}
  </div>
  <div class="stabs" role="tablist">${[['search', tr('set.group.search')], ['program', tr('set.group.program')]].map(([g, gn]) => `<span class="sgroup" role="group" aria-label="${esc(gn)}"><b class="sgh">${esc(gn)}</b>${tabs.filter(t => t.group === g).map(t => `<button class="btn${t.id === stab ? ' on primary' : ''}" role="tab" aria-selected="${t.id === stab}" data-stab="${t.id}">${esc(t.label())}</button>`).join('')}</span>`).join('')}</div>
  ${panel[stab]()}
  ${nextStepsHtml()}
  </section>`;
}
const nsView = {data: null, draft: null, pending: false, running: false, error: ''};
function namedSearchAction(action, fields = {}) {
  if (nsView.pending) return;
  nsView.pending = true;
  nsView.error = '';
  if (action !== 'list' && stab === 'searches') render();
  return window.JF_CTL.post('/api/search/profiles', {action, ...fields}).then(r => {
    if (!r.ok) {
      const errors = {
        invalid: tr('set.ns.err.invalid'), unreadable: tr('set.ns.err.unreadable'),
        no_such_search: tr('set.ns.err.no_such_search'), name_missing: tr('set.ns.err.name_missing'),
        name_taken: tr('set.ns.err.name_taken'), too_many: tr('set.ns.err.too_many'),
        roles_missing: tr('set.ns.err.roles_missing'), places_missing: tr('set.ns.err.places_missing'),
        unknown_place: tr('set.ns.err.unknown_place')
      };
      nsView.error = errors[r.code] || tr('set.ns.err.failed');
      return;
    }
    nsView.data = r;
    nsView.draft = null;
  }).catch(err => { jfWarn('saving a named search', err); nsView.error = tr('set.ns.err.failed'); })
    .finally(() => { nsView.pending = false; if (stab === 'searches') render(); });
}
function namedSearchesHtml() {
  const {data, draft, pending, error} = nsView;
  if (!data && !error) namedSearchAction('list');
  const issue = error || (data && data.readonly ? tr('set.ns.err.unreadable') : '');
  const title = `<h3>${esc(tr('set.ns.title'))}</h3>`;
  const warning = issue ? `<p class="problem" role="alert">${esc(issue)}</p>` : '';
  if (!data) return `<section class="mpanel">${title}${warning}${error ? `<button class="btn" data-ns-act="list">${esc(tr('set.ns.retry'))}</button>` : `<p class="when">${esc(tr('set.loading'))}</p>`}</section>`;
  const active = data.searches.find(s => s.id === data.active), edit = draft || active;
  const label = (text, control) => `<label>${esc(text)} ${control}</label>`;
  const controls = label(tr('set.ns.choose'), `<select data-ns-select${pending || data.readonly ? ' disabled' : ''}>${data.searches.map(s => `<option value="${esc(s.id)}"${s.id === data.active ? ' selected' : ''}>${esc(s.name)}</option>`).join('')}</select>`);
  const lines = (name, text, value) => label(text, `<textarea rows="3" name="${name}" maxlength="1200">${esc(value.join('\n'))}</textarea>`);
  const form = edit.main ? `<p class="when">${esc(tr('set.ns.main'))} <a data-stab="looking" href="#/settings/looking">${esc(tr('set.tab.looking'))}</a> · <a data-stab="places" href="#/settings/places">${esc(tr('set.tab.places'))}</a> · <a data-stab="leave-out" href="#/settings/leave-out">${esc(tr('set.tab.leave_out'))}</a></p>`
    : `<form id="named-search-form" class="lkform"><fieldset${pending || data.readonly ? ' disabled' : ''}>
        ${label(tr('set.ns.name'), `<input name="name" maxlength="60" required value="${esc(edit.name)}">`)}
        ${lines('roles', tr('set.ns.roles'), edit.roles)}${lines('exclude', tr('set.ns.exclude'), edit.exclude)}
        <fieldset><legend>${esc(tr('set.ns.cities'))}</legend>${data.cities.map(city => `<label class="pswitch"><input type="checkbox" name="cities" value="${esc(city)}"${edit.cities.includes(city) ? ' checked' : ''}> ${esc(city)}</label>`).join('')}
        ${data.cities.length ? '' : `<a data-stab="places" href="#/settings/places">${esc(tr('set.tab.places'))}</a>`}
        ${label(tr('set.ns.remote'), `<input type="checkbox" name="remote"${edit.remote ? ' checked' : ''}>`)}</fieldset>
        ${edit.missing.length ? `<p class="problem">${esc(tr('set.ns.missing', {places: edit.missing.join(', ')}))}</p>` : ''}
        <button class="btn primary" type="submit">${esc(tr('set.ns.save'))}</button>
        <button class="btn ghost" type="button" data-ns-act="cancel"${draft ? '' : ' hidden'}>${esc(tr('set.ns.cancel'))}</button>
    </fieldset></form>`;
  return `<section class="mpanel" id="named-searches">${title}${warning}${controls}
    <button class="btn small" data-ns-act="new"${pending || data.readonly ? ' disabled' : ''}>${esc(tr('set.ns.new'))}</button>
    ${form}<button class="btn" data-ns-act="run"${draft || pending || nsView.running || data.readonly || active.missing.length ? ' disabled' : ''}>${esc(tr('set.ns.run', {name: active.name}))}</button></section>`;
}
function namedForm(form) {
  const f = new FormData(form), lines = key => String(f.get(key) || '').split('\n').map(s => s.trim()).filter(Boolean);
  return {id: nsView.draft ? nsView.draft.id : nsView.data.active, name: f.get('name'), roles: lines('roles'), exclude: lines('exclude'),
          cities: f.getAll('cities'), remote: f.has('remote'), missing: []};
}
document.addEventListener('change', e => {
  if (e.target.matches('[data-ns-select]')) namedSearchAction('select', {id: e.target.value});
});
document.addEventListener('input', e => {
  const f = e.target.closest('#named-search-form');
  if (f) {
    nsView.draft = namedForm(f);
    f.querySelector('[data-ns-act="cancel"]').hidden = false;
    const run = document.querySelector('[data-ns-act="run"]');
    if (run) run.disabled = true;
  }
});
document.addEventListener('submit', e => {
  if (e.target.id !== 'named-search-form') return;
  e.preventDefault();
  namedSearchAction('save', namedForm(e.target));
});
document.addEventListener('click', e => {
  const button = e.target.closest('[data-ns-act]');
  if (!button) return;
  const action = button.dataset.nsAct;
  if (action === 'list') { namedSearchAction('list'); return; }
  if (action === 'run') {
    if (nsView.running) return;
    nsView.running = true;
    button.disabled = true;
    window.JF_CTL.post('/api/run', {action: 'search', search_id: nsView.data.active}).then(r => {
      nsView.error = r.error || r.refused || '';
    }).catch(err => { jfWarn('running a named search', err); nsView.error = tr('set.ns.err.failed'); })
      .finally(() => { nsView.running = false; if (stab === 'searches') render(); });
    return;
  }
  nsView.draft = action === 'new' ? {id: '', name: '', roles: [], exclude: [], cities: [], remote: false, missing: []} : null;
  render();
  if (action === 'new') document.querySelector('#named-search-form [name="name"]').focus();
});
// Decide: one change for the next free run, based on a saved search.
const adj = {open: false, data: null, id: '', field: 'roles', value: null, busy: false, issue: '', status: ''};
const lastDiscoverRun = () => (D.search_log || []).filter(r => !r.trial).at(-1);
function adjustmentLoad() {
  if (adj.busy) return;
  Object.assign(adj, {busy: true, data: null, value: null, issue: '', status: ''});
  render();
  window.JF_CTL.post('/api/search/profiles', {action: 'list'}).then(r => {
    if (!r.ok || r.readonly) { adj.issue = tr('set.ns.err.unreadable'); return; }
    adj.data = r;
    const origin = lastDiscoverRun()?.named_search_id;
    adj.id = r.searches.some(s => s.id === origin) ? origin : r.active;
  }).catch(error => { jfWarn('loading the saved searches for Decide', error); adj.issue = tr('set.ns.err.failed'); })
    .finally(() => { adj.busy = false; if (st.tab === 'new') render(); });
}
function adjustmentHtml() {
  if (!window.JF_CTL || (!lastDiscoverRun() && !D.jobs.length)) return '';
  const issue = adj.issue ? `<p class="problem" role="alert">${esc(adj.issue)}</p>` : '';
  const last = lastDiscoverRun()?.adjusted_search ? `<span class="when"> · ${esc(tr('dash.adjust.last'))}</span>` : '';
  let body = '';
  if (adj.open) {
    const row = adj.data?.searches.find(s => s.id === adj.id);
    body = row ? adjustmentForm(row)
      : issue ? `<button type="button" class="btn small" data-adjust-retry>${esc(tr('set.ns.retry'))}</button>`
      : `<p class="when" role="status">${esc(tr('set.loading'))}</p>`;
  }
  return `<details class="mpanel diag" id="decide-adjust"${adj.open ? ' open' : ''}><summary>${esc(tr('dash.adjust.open'))}${last}</summary>${issue}${body}</details>`;
}
function adjustmentForm(row) {
  const values = adj.value ?? row[adj.field];
  const options = {roles: tr('dash.adjust.roles'), cities: tr('dash.adjust.cities'), remote: tr('dash.adjust.remote'), exclude: tr('dash.adjust.exclude')};
  const fields = adj.field === 'remote'
    ? `<label><input type="checkbox" name="remote"${values ? ' checked' : ''}> ${esc(tr('set.ns.remote'))}</label>`
    : adj.field === 'cities'
      ? `<fieldset><legend>${esc(tr('set.ns.cities'))}</legend>${adj.data.cities.map(city => `<label class="pswitch"><input type="checkbox" name="cities" value="${esc(city)}"${values.includes(city) ? ' checked' : ''}> ${esc(city)}</label>`).join('')}</fieldset>`
      : `<label>${esc(adj.field === 'roles' ? tr('set.ns.roles') : tr('set.ns.exclude'))}<textarea name="words" rows="3" maxlength="1200">${esc(values.join('\n'))}</textarea></label>`;
  return `<form id="decide-adjust-form" class="lkform"><fieldset${adj.busy ? ' disabled' : ''}>
    <p class="when">${esc(tr('dash.adjust.note'))}</p>
    <p><label>${esc(tr('dash.adjust.search'))} <select name="search">${adj.data.searches.map(s => `<option value="${esc(s.id)}"${s.id === adj.id ? ' selected' : ''}>${esc(s.name)}</option>`).join('')}</select></label>
    <label>${esc(tr('dash.adjust.criterion'))} <select name="criterion">${Object.entries(options).map(([field, text]) => `<option value="${field}"${field === adj.field ? ' selected' : ''}>${esc(text)}</option>`).join('')}</select></label></p>
    ${fields}
    <button class="btn primary" type="submit">${esc(tr('dash.adjust.run'))}</button>
    ${adj.status ? `<p class="when" role="status">${esc(adj.status)}</p>` : ''}
  </fieldset></form>`;
}
function adjustmentValue(form) {
  const values = new FormData(form);
  if (adj.field === 'remote') return values.has('remote');
  if (adj.field === 'cities') return values.getAll('cities');
  return String(values.get('words') || '').split('\n').map(s => s.trim()).filter(Boolean);
}
document.addEventListener('toggle', e => {
  const panel = e.target;
  if (panel.id !== 'decide-adjust' || !panel.isConnected || panel.open === adj.open) return;
  adj.open = panel.open;
  if (adj.open) adjustmentLoad();
}, true);
document.addEventListener('input', e => {
  const form = e.target.closest('#decide-adjust-form');
  if (form && ['words', 'cities', 'remote'].includes(e.target.name)) adj.value = adjustmentValue(form);
});
document.addEventListener('change', e => {
  const form = e.target.closest('#decide-adjust-form');
  if (!form) return;
  if (e.target.name === 'search') adj.id = e.target.value;
  else if (e.target.name === 'criterion') adj.field = e.target.value;
  else return;
  Object.assign(adj, {value: null, issue: '', status: ''});
  render();
});
document.addEventListener('click', e => {
  if (e.target.closest('[data-adjust-retry]')) adjustmentLoad();
});
document.addEventListener('submit', e => {
  if (e.target.id !== 'decide-adjust-form') return;
  e.preventDefault();
  if (adj.busy) return;
  const value = adjustmentValue(e.target), row = adj.data.searches.find(s => s.id === adj.id);
  Object.assign(adj, {busy: true, value, issue: '', status: ''});
  render();
  window.JF_CTL.post('/api/run', {action: 'search', search_id: row.id, adjustment: {field: adj.field, value}}).then(r => {
    adj.issue = r.error || r.refused || '';
    if (!adj.issue) adj.status = tr('dash.adjust.running', {name: row.name});
  }).catch(error => { jfWarn('starting the adjusted free search', error); adj.issue = tr('dash.adjust.failed'); })
    .finally(() => { adj.busy = false; if (st.tab === 'new') render(); });
});
// ---- Settings > What I'm looking for (jf/looking_for.py): direction, six answers in plain words, a draft from the CV (local AI only), a preview, Save.
const lk = {a: null, fields: [], dirs: [], levels: [], msg: '', prev: null, previewed: false, loading: false, failed: false, dirty: false, dirLevel: {}};
const lkList = v => Array.isArray(v) ? v.join(', ') : (v || '');
// the labels the server sends are English; the catalogue has them by id, so a person who chose Swedish sees Swedish (the server's words stay as the fallback for an id it adds later)
const lkDirTxt = k => ({stay: tr('set.lk.dir.stay'), sideways: tr('set.lk.dir.sideways'), change: tr('set.lk.dir.change'), starting: tr('set.lk.dir.starting')})[k];
const lkLevelTxt = id => ({junior: tr('set.lk.level.junior'), mid: tr('set.lk.level.mid'), senior: tr('set.lk.level.senior'), leader: tr('set.lk.level.leader'), head: tr('set.lk.level.head'), upper: tr('set.lk.level.upper'), top: tr('set.lk.level.top')})[id];
const lkHides = id => { const n = (lk.hides || {})[id]; return typeof n === 'number' ? ` <small class="when">${esc(tr('set.lk.hides', {n}))}</small>` : ''; };     // "hides N" from the last search; no search yet, no number
const lkFieldTxt = (key, part) => ({
  roles: {label: tr('set.lk.f.roles.label'), help: tr('set.lk.f.roles.help'), example: tr('set.lk.f.roles.example')},
  seniority: {label: tr('set.lk.f.seniority.label'), help: tr('set.lk.f.seniority.help')},
  places: {label: tr('set.lk.f.places.label'), help: tr('set.lk.f.places.help'), example: tr('set.lk.f.places.example')},
  industries: {label: tr('set.lk.f.industries.label'), help: tr('set.lk.f.industries.help'), example: tr('set.lk.f.industries.example')},
  deal_breakers: {label: tr('set.lk.f.deal_breakers.label'), help: tr('set.lk.f.deal_breakers.help'), example: tr('set.lk.f.deal_breakers.example')},
  salary: {label: tr('set.lk.f.salary.label'), help: tr('set.lk.f.salary.help'), example: tr('set.lk.f.salary.example')}})[key]?.[part];
function lkLoad() {
  if (lk.loading) return; lk.loading = true;
  window.JF_CTL.post('/api/looking/get', {}).then(r => { if (!r.answers || !r.fields) throw new Error(r.error || 'no answers'); lk.a = r.answers; lk.dirLevel = {}; lk.savedDir = '{}'; lk.saved = JSON.stringify(r.answers); lk.fields = r.fields; lk.dirs = r.directions || []; lk.levels = r.levels || []; lk.hides = r.hides || {}; lk.leftOut = r.left_out || null; })
    .catch(err => { jfWarn('reading what you are looking for', err); lk.failed = true; })
    .finally(() => { lk.loading = false; render(); lkPreview(); lkSug(); });
}
function lookingHtml() {
  if (lk.failed) return `<h3>${tr('set.tab.looking')}</h3><p class="when">${tr('set.lk.failed')}</p><button class="btn" data-lkretry="1">${tr('set.lk.retry')}</button>`;
  if (lk.a === null) { lkLoad(); return `<h3>${tr('set.tab.looking')}</h3><p class="when">${tr('set.reading')}</p>`; }
  const sf = lk.fields.find(f => f.key === 'seniority') || {}, p = lk.prev, lo = lk.leftOut || {words: 0, employers: 0};
  const fld = f => `<label class="lkf"><b>${esc(lkFieldTxt(f.key, 'label') || f.label)}</b> <small class="when">${esc(lkFieldTxt(f.key, 'help') || f.help)}</small>
     <input data-lk="${f.key}" value="${esc(lkList(lk.a[f.key]))}" placeholder="${esc(tr('set.lk.eg', {example: lkFieldTxt(f.key, 'example') || f.example}))}" maxlength="400"></label>`;
  const effect = {stay: tr('setup.looking.effect.stay'), sideways: tr('setup.looking.effect.sideways'), change: tr('setup.looking.effect.change'), starting: tr('setup.looking.effect.starting')};
  const hint = {stay: tr('setup.looking.dir.stay.hint'), sideways: tr('setup.looking.dir.sideways.hint'), change: tr('setup.looking.dir.change.hint'), starting: tr('setup.looking.dir.starting.hint')};
  const more = lk.more ? ' open' : '', adv = lk.adv ? ' open' : '';
  return `<h3>${tr('set.tab.looking')}</h3><div class="lkgrid"><div class="lkform">
   <div class="lkdir" role="group" aria-label="${tr('set.lk.direction')}">${lk.dirs.map(([k, l]) => `<button class="btn dircard${lk.a.direction === k ? ' on primary' : ''}" data-lkdir="${k}" aria-pressed="${lk.a.direction === k}"><b>${esc(lkDirTxt(k) || l)}</b><span class="when">${esc(hint[k] || '')}</span></button>`).join('')}</div>
   ${effect[lk.a.direction] ? `<p class="when" role="status">${esc(effect[lk.a.direction])}</p>` : ''}
   <div class="lkf"><b>${esc(lkFieldTxt('roles', 'label'))}</b> <small class="when">${esc(lkFieldTxt('roles', 'help'))}</small>
     <div class="words">${(lk.rolesAll ? (lk.a.roles || []) : (lk.a.roles || []).slice(0, 12)).map(w => chipHtml(w, 'roles')).join(' ')}${(lk.a.roles || []).length > 12 ? ` <a href="#" data-lkrolesall="1">${esc(lk.rolesAll ? tr('set.lk.roles_fewer') : tr('set.lk.roles_more', {n: lk.a.roles.length - 12}))}</a>` : ''}</div>
     <input data-lkadd="roles" value="" placeholder="${esc(tr('set.lk.eg', {example: lkFieldTxt('roles', 'example')}))}" maxlength="80"></div>
   ${lkAiSugHtml()}${lkSugHtml()}
   <div class="pbtns"><button class="btn" data-lkdraft="1" title="${tr('set.lk.draft_why')}">${tr('set.lk.draft')}</button></div>
   <div class="lkf"><b>${esc(lkFieldTxt('seniority', 'label') || sf.label)}</b> <small class="when">${esc(lkFieldTxt('seniority', 'help') || sf.help)}</small>
    <div class="lklevel" role="group" aria-label="${esc(lkFieldTxt('seniority', 'label') || sf.label)}">${lkLevelsShown().map(l => `<button class="btn${lk.a.level === l.id ? ' on primary' : ''}" data-lklevel="${esc(l.id)}" aria-pressed="${lk.a.level === l.id}">${esc(lkLevelTxt(l.id) || l.label)}${lkHides(l.id)}</button>`).join('')}${lkLevelsShown().length < lk.levels.length ? `<button class="btn ghost" data-lkmorelev="1">${esc(tr('set.lk.more_levels'))}</button>` : ''}</div></div>
   <p class="lkleave">${esc(tr('set.lk.leaveout', {words: tr('set.lk.lo_words', {n: lo.words}), employers: tr('set.lk.lo_emp', {n: lo.employers})}))}${typeof lo.hides === 'number' ? ' (' + esc(tr('set.lk.hides', {n: lo.hides})) + ')' : ''} · <a href="#" data-stab="leave-out">${esc(tr('set.lk.leaveout_edit'))} &rsaquo;</a></p>
   <details data-lkmore${more}><summary><b>${esc(tr('set.lk.more'))}</b> <small class="when">${esc(tr('set.lk.more_use'))}</small></summary>${lk.fields.filter(f => f.key === 'salary').map(fld).join('')}
    <div class="lkf"><b>${esc(lkFieldTxt('industries', 'label'))}</b> <small class="when">${esc(lkFieldTxt('industries', 'help'))}</small>
     <div class="words">${(lk.a.industries || []).length ? (lk.a.industries || []).map(w => chipHtml(w, 'industries')).join(' ') : `<span class="when">${esc(tr('set.lk.industries_none'))}</span>`}</div>
     <input data-lkadd="industries" value="" placeholder="${esc(tr('set.lk.eg', {example: lkFieldTxt('industries', 'example')}))}" maxlength="80"></div>
    <div class="lkf"><b>${esc(lkFieldTxt('places', 'label'))}</b> <small class="when">${esc(lkFieldTxt('places', 'help'))}</small>
     <div class="words">${(lk.a.places || []).map(w => `<span class="chip">${esc(w)}</span>`).join(' ')} <a href="#" class="btn small" data-stab="places">${esc(tr('set.lk.places_edit'))}</a></div></div></details>
   ${D.own_roles ? '' : `<details data-lkadv${adv}><summary><b>${esc(tr('set.lk.adv'))}</b> <small class="when">${esc(tr('set.lk.adv_use'))}</small></summary>${lkScoringLink(D.own_roles)}</details>`}
   ${lk.msg ? `<p class="when" role="status">${esc(lk.msg)}</p>` : ''}
  </div><aside class="lkprev" aria-live="polite">${p ? (p.match.length ? `<p><b>${esc(tr('set.lk.prev_head', {match: p.would_match, checked: p.checked}))}</b></p>
     <p class="when">${esc(tr('set.lk.prev_top'))}</p><ol>${p.match.slice(0, 5).map(x => `<li>${esc(x)}</li>`).join('')}</ol>` : `<p><b>${esc(tr('set.lk.prev_zero', {checked: p.checked}))}</b></p>`) : `<p class="when">${esc(tr('set.lk.prev_none'))}</p>`}${window.JF_CTL ? `<p><button class="btn" data-runfree="1">${esc(tr('vocab.run_free_search'))}</button></p>` : ''}</aside></div>`;
}
// S4 E8: Roles you could move to, as cards (every direction but Stay); an Add / Added press adds or takes out the role, saved at once with Undo
function lkSug() {
  if (!lk.a || !window.JF_CTL) return Promise.resolve();
  lk.sugBusy = true; render();      // the first read takes about six seconds: the block says it is looking (WALKER2 low)
  return window.JF_CTL.post('/api/looking/suggest', {}).then(r => { lk.sug = (r && r.suggestions) || []; }).catch(err => jfWarn('reading the roles you could move to', err)).finally(() => { lk.sugBusy = false; render(); });
}
function lkAiSugHtml() {       // FABLE-CV F4: roles the local AI proposed that the CV does not hold word for word, each with the CV line it rests on; added only on a press
  if (!lk.a || !(lk.aisug || []).length) return '';
  const has = r => (lk.a.roles || []).some(w => w.toLowerCase() === r.toLowerCase());
  return `<div class="lksug" id="lkaisug"><h4>${esc(tr('set.lk.ai_sug_title'))}</h4>${lk.aisug.map(x => `<div class="card"><b>${esc(x.role)}</b>
    <p class="when">${esc(tr('set.lk.ai_sug_line', {line: x.line}))}</p>
    <button class="btn" data-lksug="${esc(x.role)}" aria-pressed="${has(x.role)}">${esc(has(x.role) ? tr('setup.looking.sug.added') : tr('setup.looking.sug.add'))}</button></div>`).join('')}</div>`;
}
function lkSugHtml() {
  if (lk.sugBusy && !lk.sug && lk.a && lk.a.direction && lk.a.direction !== 'stay') return `<p class="when" role="status">${esc(tr('set.lk.sug_busy'))}</p>`;
  if (!lk.a || lk.a.direction === 'stay' || !lk.a.direction || !lk.sug) return '';
  if (!lk.sug.length) return `<p class="when">${esc(tr('setup.looking.sug.none'))}</p>`;
  const has = r => (lk.a.roles || []).some(w => w.toLowerCase() === r.toLowerCase());
  return `<div class="lksug"><h4>${esc(tr('setup.looking.sug.title'))}</h4><p class="when">${esc(tr('setup.looking.sug.why'))}</p>${lk.sug.map(x => `<div class="card"><b>${esc(x.role)}</b>
    <p class="when">${esc(tr('setup.looking.sug.because', {n: x.n || (x.skills || []).length, skills: (x.shown || []).join(', ') + (x.more > 0 ? ' ' + tr('setup.looking.sug.more', {m: x.more}) : '')}))}</p>
    <button class="btn" data-lksug="${esc(x.role)}" aria-pressed="${has(x.role)}">${esc(has(x.role) ? tr('setup.looking.sug.added') : tr('setup.looking.sug.add'))}</button></div>`).join('')}</div>`;
}
function lkPreview() {
  if (!lk.a || !window.JF_CTL) return Promise.resolve();
  return window.JF_CTL.post('/api/looking/preview', {answers: lk.a}).then(r => { lk.prev = r && r.checked ? r : null; render(); }).catch(err => jfWarn('previewing what would match', err));
}
try { lk.more = localStorage.getItem('jf-lkmore') === '1'; lk.adv = localStorage.getItem('jf-lkadv') === '1'; } catch (e) { jfWarn('remembering the details', e); }
document.addEventListener('toggle', e => { const d = e.target; if (!d || !d.hasAttribute) return; const k = d.hasAttribute('data-lkmore') ? 'more' : d.hasAttribute('data-lkadv') ? 'adv' : ''; if (!k) return; lk[k] = d.open;
  try { localStorage.setItem('jf-lk' + k, d.open ? '1' : '0'); } catch (err) { jfWarn('remembering the details', err); } }, true);
// R61-7 / P1.2: Roles you want is a chip field; an add or a remove is saved at once and Undo puts the earlier list back
let lkSaveChain = Promise.resolve();      // ON-03: saves go one after the other; two typed roles posted at once could land out of order and the older list won
function lkSaveNow() { const run = () => lkSaveOne(); lkSaveChain = lkSaveChain.then(run, run); return lkSaveChain; }
function lkSaveOne() {
  const before = lk.saved, now = JSON.stringify(lk.a), beforeDir = lk.savedDir || '{}', nowDir = JSON.stringify(lk.dirLevel);      // MAIN3: Undo puts back what Just starting out replaced too
  return window.JF_CTL.post('/api/looking/save', {answers: lk.a}).then(r => {
    lk.previewed = false; lk.dirty = !r.ok; prof = null;
    if (r.ok) { lkPreview(); lkSug(); lk.saved = now; lk.savedDir = nowDir; toast(tr('set.lk.saved'), () => { lk.a = JSON.parse(before); lk.saved = before; lk.dirLevel = JSON.parse(beforeDir); lk.savedDir = beforeDir; lkSaveChain = lkSaveChain.then(() => window.JF_CTL.post('/api/looking/save', {answers: lk.a})).then(() => { prof = null; render(); }, () => { prof = null; render(); }); }); }
    else lk.msg = r.error || tr('set.lk.not_saved');
    render(); lkFocusRole();
  }).catch(err => { jfWarn('saving what you are looking for', err); lk.msg = tr('set.lk.no_answer'); render(); });
}
const chipHtml = (w, field) => `<span class="chip">${esc(w)} <a data-lkdel="${esc(w)}" data-lkfield="${field}" role="button" tabindex="0" title="${esc(tr('set.remove'))} ${esc(w)}" aria-label="${esc(tr('set.remove'))} ${esc(w)}">&times;</a></span>`;
function lkAddTo(field, v) {
  v = String(v || '').replace(/\s+/g, ' ').trim(); if (!v || !lk.a || !window.JF_CTL) return;
  lk.a[field] = lk.a[field] || [];
  if (lk.a[field].some(w => w.toLowerCase() === v.toLowerCase())) return;
  if (field === 'roles') lk.refocus = true;
  lk.a[field].push(v); lkSaveNow();
}
// G13: four levels at first (starting out, experienced, senior, leading people); the leading ones open under More levels, or at once when one of them is chosen
// R73-9: Just starting out sets the first level step; MAIN3: leaving it takes that level away again, so a level the person never chose is not stored
// as theirs (the owner's profile kept 'junior' under 'Stay in my field' and every senior advert was judged above their level). `st` remembers, for this
// visit, the level Just starting out replaced; leaving it gives that level back, but only while the level is still the one it set (a level press clears st).
function lkSetDirection(a, dir, st) {
  const was = a.direction;
  a.direction = dir;
  if (dir === 'starting' && was !== 'starting') { st.before = a.level || ''; a.level = 'junior'; }
  else if (dir !== 'starting' && 'before' in st) { if (a.level === 'junior') a.level = st.before; delete st.before; }
}
// U-17: a level chip; a second press clears it. The person's own press ends what Just starting out remembered (their level is theirs).
function lkPressLevel(a, id, st) {
  a.level = a.level === id ? '' : id;
  delete st.before;
}
const lkLevelsShown = () => { const i = lk.levels.findIndex(l => l.id === (lk.a || {}).level); return lk.moreLevels || i >= 4 ? lk.levels : lk.levels.slice(0, 4); };
function lkFocusRole() { if (!lk.refocus) return; lk.refocus = false; const i = document.querySelector('[data-lkadd="roles"]'); if (i) i.focus(); }      // R73-7: the redraw would drop focus to the page, so the role box takes it back
function lkAddRole(v) {
  v = String(v || '').replace(/\s+/g, ' ').trim(); if (!v || !lk.a || !window.JF_CTL) return;
  lk.a.roles = lk.a.roles || [];
  if (lk.a.roles.some(w => w.toLowerCase() === v.toLowerCase())) return;
  lk.a.roles.push(v); lk.refocus = true; lkSaveNow();
}
document.addEventListener('keydown', e => {
  const i = e.target; if (!(i && i.dataset && i.dataset.lkadd)) return;
  if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); if (i.dataset.lkadd === 'roles') lkAddRole(i.value); else lkAddTo(i.dataset.lkadd, i.value); }
});
document.addEventListener('change', e => { const i = e.target; if (i && i.dataset && i.dataset.lkadd && i.value.trim()) { if (i.dataset.lkadd === 'roles') lkAddRole(i.value); else lkAddTo(i.dataset.lkadd, i.value); } });
document.addEventListener('change', e => { const f = e.target.dataset && e.target.dataset.lk; if (f && lk.a && window.JF_CTL) lkSaveNow(); });
document.addEventListener('input', e => {
  const f = e.target.dataset && e.target.dataset.lk; if (!f || !lk.a) return;
  lk.a[f] = ['roles', 'places', 'industries', 'deal_breakers'].includes(f) ? e.target.value.split(',').map(s => s.trim()).filter(Boolean) : e.target.value;
  lk.previewed = false; lk.dirty = true;
});
document.addEventListener('click', e => {
  const del = e.target.closest('[data-lkdel]'); if (del && lk.a && window.JF_CTL) { const fl = del.dataset.lkfield || 'roles'; lk.a[fl] = (lk.a[fl] || []).filter(w => w !== del.dataset.lkdel); lkSaveNow(); return; }
  const mlv = e.target.closest('[data-lkmorelev]'); if (mlv) { e.preventDefault(); lk.moreLevels = true; render(); return; }
  const all = e.target.closest('[data-lkrolesall]'); if (all) { e.preventDefault(); lk.rolesAll = !lk.rolesAll; render(); return; }
  const t = e.target.closest('[data-stab],[data-slevel],[data-lkdir],[data-lklevel],[data-lkdraft],[data-lkretry],[data-lksug],[data-reportuse]'); if (!t) return;
  const d = t.dataset, ctl = window.JF_CTL;
  if (d.reportuse) { const before = JSON.stringify(marks); marks['pref:report'] = Object.assign({}, marks['pref:report'] || {}, {to: AFN_PACK, t: Date.now()}); save(); updateBackup(); render(); toast(tr('set.rem.report_for_toast', {name: AFN_PACK}), () => undoMarks(before)); return; }
  if (d.stab) {
    e.preventDefault();
    const changed = d.stab !== stab;
    if (changed) navPush();
    stabSet(d.stab); navSeq++; render();
    if (changed) window.scrollTo(0, 0);
    return;
  }
  if (d.lkretry) { lk.failed = false; lk.a = null; render(); return; }
  if (d.slevel) { slevel = d.slevel; settingsKeep(); render(); return; }
  if (!ctl || !lk.a) return;
  if (d.lklevel) { lkPressLevel(lk.a, d.lklevel, lk.dirLevel); lkSaveNow(); return; }      // U-17: the wizard's four chips; a second press clears it
  if (d.lkdir) { lkSetDirection(lk.a, d.lkdir, lk.dirLevel); lkSaveNow(); return; }      // R73-9: Just starting out is the first level step too
  if (d.lksug) { const r = d.lksug, has = (lk.a.roles || []).some(w => w.toLowerCase() === r.toLowerCase());
    if (has) { lk.a.roles = lk.a.roles.filter(w => w.toLowerCase() !== r.toLowerCase()); lkSaveNow(); } else lkAddRole(r); return; }
  if (d.lkdraft) {
    lk.msg = tr('set.lk.reading_cv'); render();
    ctl.post('/api/looking/draft', {}).then(r => {
      if (r.ok) { for (const k of ['roles', 'seniority', 'industries']) if ((r.answers[k] || []).length) lk.a[k] = r.answers[k];
        if ((r.answers.deal_breakers || []).length) lk.a.deal_breakers = r.answers.deal_breakers;
        lk.aisug = r.suggested || [];
        lk.msg = tr('set.lk.drafted') + ((r.dropped || []).length ? tr('set.lk.dropped', {list: r.dropped.join(', ')}) : '')
          + (r.read && r.read.partial ? tr('set.lk.read_part', {read: r.read.read, total: r.read.total}) : ''); lk.previewed = false; lk.dirty = true; }
      else lk.msg = (r.reason || r.error || tr('set.lk.draft_failed')) + (r.read && r.read.partial ? tr('set.lk.read_part', {read: r.read.read, total: r.read.total}) : '');
      if (r.ok) lkSaveNow(); else render();         // the draft is saved at once, with Undo
    }).catch(err => { jfWarn('drafting from your CV', err); lk.msg = tr('set.lk.no_answer'); render(); });
    return;
  }
});
// Settings > Reminders: the scheduled free searches, switched here (they were two starters in tools\ until 17 Nov 2026).
// The on/off and times are the in-app timer (window.JF_TIMER, D-34: only while Job Finder is open). window.JF_SCHEDULE only says whether this install still has the entry an earlier version made (own_task), for the Remove it line.
let schedBusy = false, schedMsg = '', schedLog = null;   // schedLog: the log's text while 'Read the log' is open
// logging fix 5: the newest scheduled run (window.JF_SCHEDLAST from /api/status: {at, result, ok}, null = none yet)
const whenShort = d => d.toLocaleString(I18N.language || 'en-GB', {weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'});
function schedLastHtml() {
  const L = window.JF_SCHEDLAST;
  if (L === undefined) return `<p class="when">${esc(tr('set.rem.last_looking'))}</p>`;
  if (!L) return `<p class="when">${esc(tr('set.rem.last_none'))}</p>`;
  const d = new Date(L.at.replace(' ', 'T'));
  const at = isNaN(d) ? L.at : whenShort(d);
  const line = tr('set.rem.last_run', {at: '', result: ''}).split(/(|)/).map(x => x === '' ? `<b>${esc(at)}</b>` : x === '' ? `<b class="${L.ok === false ? 'bad' : L.ok ? 'ok' : ''}">${esc(L.result)}</b>` : esc(x)).join('');
  return `<p class="when">${line}
    <button class="btn ghost" data-schedlog>${schedLog === null ? esc(tr('set.rem.log_read')) : esc(tr('set.rem.log_hide'))}</button></p>
   ${schedLog === null ? '' : `<pre class="connout" id="schedlog" style="max-height:360px;overflow:auto">${esc(schedLog || tr('set.rem.log_empty'))}</pre>`}`;
}
// Settings > Reminders: the automatic backup (the owner, 17 Nov 2026: default every 24 hours; jf/backup.py auto). The
// hours are kept in marks.json ('pref:backup'), like the report's day; window.JF_AUTOBACKUP comes from /api/status.
const backupHours = () => { const h = +((marks['pref:backup'] || {}).hours); return h >= 0 && h <= 720 ? h : 24; };
function autoBackupHtml() {
  const a = window.JF_AUTOBACKUP || {}, h = backupHours(), L = a.last;
  const at = L ? whenShort(new Date(L.at)) : '';
  const every = tr('set.rem.bk_every', {input: ''}).split('').map(esc).join(`<input type="number" class="repday" data-bkhours="1" min="0" max="720" value="${h}" aria-label="${esc(tr('set.rem.bk_hours_aria'))}">`);
  const lastLine = tr('set.rem.bk_last', {at: '', mb: String(L ? L.mb : '')}).split('').map(esc).join(`<b>${esc(at)}</b>`);
  // AZ silent C2: no backup yet is said, and a failed last try is shown with its reason until a backup is made after it
  const A = a.attempt, failed = A && !A.ok && (!L || String(A.at) >= String(L.at));
  const failLine = failed ? `<p class="when problem" role="alert" data-bkfailed>${esc(tr('set.rem.bk_failed', {at: whenShort(new Date(A.at)), why: A.text || ''}))}</p>` : '';
  return `<section class="mpanel" id="autobk"><h3>${esc(tr('set.rem.bk_title'))}</h3>
   <p class="when">${every}</p>
   ${h ? failLine : ''}
   <p class="when">${h ? (L ? lastLine : `<b>${esc(tr('set.rem.bk_none'))}</b>`) : `<b>${esc(tr('set.rem.bk_off'))}</b>`} <button class="btn ghost" data-bknow>${esc(tr('set.rem.bk_now'))}</button> <a class="btn ghost" href="/download-profile" download>${esc(tr('set.data.yd_export'))}</a></p>
   <p class="when">${esc(tr('set.rem.marks_note'))} <button class="btn ghost" data-marks="save">${esc(tr('menu.save_marks'))}</button> <button class="btn ghost" data-marks="load">${esc(tr('menu.load_marks'))}</button></p>
   ${a.note ? `<p class="when">${esc(a.note)}</p>` : ''}</section>`;
}
// ---- Cloud AI (S34): the optional cloud AI key wizard, in Settings > Connections, from POST /api/setup/ai_wizard/*. Stages: service, consent (before the key), key, what to send, done.
// Every word and every failure sentence is the route's (packs/ai_wizard_copy.json); No at any point changes nothing and everything works without a cloud AI. The key is
// typed into one password box, sent only to the free test and to save, and never drawn or kept in the page.
const aiw = {r: null, s: null, loading: false, failed: false, stage: '', svc: null, tested: null, err: null, busy: false, model: '', secret: '', sendCv: 'ask', log: null, logOpen: false};
const aiwPost = (route, body) => window.JF_CTL.post('/api/setup/ai_wizard/' + route, body || {});
const aiwFmt = (t, o) => String(t || '').replace(/\{(\w+)\}/g, (_, n) => (o && o[n] != null ? o[n] : ''));
// The server keeps its English copy (the fallback); each word C.<name> is read from the catalogue key set.ai.<name> first (lists: set.ai.<name>.<n>, failure sentences: set.ai.err.<code>.<part>).
const aiwWord = (key, fb) => { const t = (typeof I18N === 'undefined' ? {} : I18N.catalogue || {})['set.ai.' + key]; return t == null ? fb : t; };
const AIW_LOG_WHAT = ['letter', 'tailor', 'keytest'];       // the order of log_what in packs/ai_wizard_copy.json
function aiwLocal(r) {
  const copy = {}, errors = {};
  Object.keys(r.copy || {}).forEach(k => { const v = r.copy[k];
    copy[k] = Array.isArray(v) ? v.map((t, i) => aiwWord(k + '.' + i, t))
      : k === 'log_what' ? Object.fromEntries(Object.entries(v || {}).map(([a, t], i) => [a, aiwWord('log_what.' + AIW_LOG_WHAT[i], t)]))
      : aiwWord(k, v); });
  Object.keys(r.errors || {}).forEach(c => { const e = r.errors[c]; errors[c] = Object.assign({}, e, {what: aiwWord('err.' + c + '.what', e.what), why: aiwWord('err.' + c + '.why', e.why), action_label: aiwWord('err.' + c + '.action_label', e.action_label)}); });
  return Object.assign({}, r, {copy, errors});
}
function aiwLoad() {
  if (aiw.loading) return; aiw.loading = true;
  Promise.all([aiwPost('services'), aiwPost('state')]).then(([r, s]) => { if (!r || !r.ok || !s || !s.ok) throw new Error('no cloud ai state'); aiw.r = aiwLocal(r); aiw.s = s; })
    .catch(err => { jfWarn('reading the cloud AI state', err); aiw.failed = true; }).finally(() => { aiw.loading = false; render(); });
}
const aiwClose = () => { aiw.form = null; aiw.stage = ''; aiw.svc = null; aiw.tested = null; aiw.err = null; aiw.busy = false; aiw.model = ''; aiw.r = null; aiw.s = null; render(); };
function aiwErrHtml() {
  const e = aiw.err; if (!e) return '';
  const w = (aiw.r.errors || {})[e.code] || {what: e.message || '', why: '', action_label: '', action: ''};
  const fill = {service: aiw.svc ? aiw.svc.label : '', minutes: e.minutes_text, model: e.model, address: e.address};
  const link = u => `<a class="btn small" href="${esc(u)}" target="_blank" rel="noopener">${esc(aiwFmt(w.action_label, fill))}</a>`;
  const act = w.action === 'key_url' && aiw.svc && aiw.svc.key_url ? link(aiw.svc.key_url)
    : w.action === 'billing_url' && aiw.svc && aiw.svc.billing_url ? link(aiw.svc.billing_url)
    : w.action_label ? `<button class="btn small" data-aiwretry="1">${esc(aiwFmt(w.action_label, fill))}</button>` : '';
  return `<div class="msg" role="alert"><p class="problem">${esc(aiwFmt(w.what, fill))} ${esc(aiwFmt(w.why, fill))}</p>${act}</div>`;
}
function aiwStageHtml(C) {
  const v = aiw.svc, f = {service: v ? v.label : '', cost_hint: v ? v.cost_hint : '', model: aiw.model || (v && v.default_model) || '', prefix: v ? v.key_prefix : ''};
  const strip = `<p class="when">${esc(C.privacy)}</p>`;
  if (aiw.stage === 'service') return `${strip}<h4>${esc(C.service_q)}</h4><p class="when">${esc(C.service_why)}</p><ul class="aiwcards">${aiw.r.services.map(x =>
      `<li><button class="btn" data-aiwsvc="${esc(x.id)}"${x.available ? '' : ' disabled'}><b>${esc(x.label)}</b> ${esc(x.available ? (C[x.pay] || '') : C.closed)}</button> <span class="when">${esc(x.about)}</span></li>`).join('')}
    <li><button class="btn" data-aiwsvc="custom">${esc(C.service_other)}</button></li><li><button class="btn ghost" data-aiwno="1">${esc(C.service_none)}</button></li></ul>`;
  if (aiw.stage === 'consent' && v && v.local) return `${strip}<h4>${esc(C.ok_q)}</h4><ul><li>${esc(C.ok_local)}</li></ul>
    <p><button class="btn primary" data-aiwyes="1">${esc(C.ok_yes)}</button> <button class="btn ghost" data-aiwno="1">${esc(C.ok_no)}</button></p>`;
  if (aiw.stage === 'consent') return `${strip}<h4>${esc(C.ok_q)}</h4><ul><li>${esc(C.ok_leaves)}</li><li>${esc(C.ok_cv)}</li><li>${esc(aiwFmt(C.ok_cost, f))}</li></ul>
    ${v && v.prices_url ? `<p><a href="${esc(v.prices_url)}" target="_blank" rel="noopener">${esc(aiwFmt(C.ok_prices, f))}</a></p>` : ''}
    <p><button class="btn primary" data-aiwyes="1">${esc(C.ok_yes)}</button> <button class="btn ghost" data-aiwno="1">${esc(C.ok_no)}</button></p>`;
  if (aiw.stage === 'key') {
    const where = v && v.id === 'custom' ? `<h4>${esc(C.where_q)}</h4><label class="when">${esc(C.where_address)} <input type="text" data-aiwaddr="1" autocomplete="off" value="${esc((aiw.form || {}).address || '')}"></label>
      <label class="when">${esc(C.where_model)} <input type="text" data-aiwmodel="1" autocomplete="off" value="${esc((aiw.form || {}).model || '')}"></label>` : '';
    if (v && v.local) return `${strip}${where}<p class="when">${esc(C.paste_none)}</p>${aiw.busy ? `<p class="when">${esc(aiwFmt(C.paste_testing, f))}</p>` : ''}${aiwErrHtml()}
      ${aiw.tested ? `<p class="good">${esc(C.paste_works)}</p><button class="btn primary" data-aiwgoon="1"${aiw.busy ? ' disabled' : ''}>${esc(C.go_on)}</button>`
        : `<button class="btn primary" data-aiwtest="1"${aiw.busy ? ' disabled' : ''}>${esc(C.paste_test)}</button>`} <button class="btn ghost" data-aiwno="1">${esc(C.cancel)}</button>`;
    const open = v && v.key_url ? `<p><a class="btn" href="${esc(v.key_url)}" target="_blank" rel="noopener">${esc(aiwFmt(C.get_open, f))}</a></p>` : '';
    return `${strip}${where}<h4>${esc(aiwFmt(C.get_q, f))}</h4><p class="when">${esc(aiwFmt(C.get_why, f))}</p>${open}<ol>${(C.get_steps || []).map(t => `<li>${esc(t)}</li>`).join('')}</ol><p class="when">${esc(aiwFmt(C.get_credit, f))}</p>
      <h4>${esc(C.paste_q)}</h4><p class="when">${esc(C.paste_why)}</p><label class="when">${esc(C.paste_label)} <input type="password" data-aiwkey="1" autocomplete="off" spellcheck="false" maxlength="300" style="display:block;width:100%;max-width:32em;margin:.25em 0"></label>
      ${f.prefix ? `<p class="when">${esc(aiwFmt(C.paste_example, f))}</p>` : ''}${aiw.busy ? `<p class="when">${esc(aiwFmt(C.paste_testing, f))}</p>` : ''}${aiwErrHtml()}
      ${aiw.tested ? `<p class="good">${esc(C.paste_works)}</p><button class="btn primary" data-aiwgoon="1"${aiw.busy ? ' disabled' : ''}>${esc(C.go_on)}</button>`
        : `<button class="btn primary" data-aiwtest="1"${aiw.busy ? ' disabled' : ''}>${esc(C.paste_test)}</button>`} <button class="btn ghost" data-aiwno="1">${esc(C.cancel)}</button>`;
  }
  if (aiw.stage === 'send') return strip + aiwCvChoices(C, f.service);
  if (aiw.stage === 'done') return `<h4>${esc(C.result_q)}</h4><p>${esc(aiwFmt(C.result_line, f))}</p><p class="when">${esc(aiw.sendCv === 'never' ? aiwFmt(C.result_never, f) : C.result_ask)}</p>
    <button class="btn primary" data-aiwdone="1">${esc(C.done)}</button>`;
  return '';
}
function aiwCvChoices(C, service, selected) {
  const choice = (value, label, why) => `<li><button class="btn${value === (selected || 'ask') ? ' primary' : ''}" data-aiwsend="${value}" aria-pressed="${value === selected}"${aiw.busy ? ' disabled' : ''}><b>${esc(label)}</b></button> <span class="when">${esc(why)}</span></li>`;
  return `<h4>${esc(aiwFmt(C.send_q, {service}))}</h4><ul class="aiwcards">${choice('ask', C.send_ask, C.send_ask_why)}
    ${choice('never', C.send_never, aiwFmt(C.send_never_why, {service}))}</ul>${aiwErrHtml()}`;
}
function cloudAiHtml() {
  if (!window.JF_CTL || aiw.failed) return '';
  if (aiw.r === null || aiw.s === null) { if (aiw.stage === '') aiwLoad(); return ''; }
  const C = aiw.r.copy || {}, s = aiw.s;
  const head = aiw.stage ? '' : s.connected
    ? `<p class="when">${esc(aiwFmt(C.connected_line, {service: s.service, model: s.model}))}</p><p><button class="btn" data-aiwstart="1">${esc(C.replace)}</button>
       <button class="btn ghost danger" data-aiwoff="1">${esc(C.remove)}</button></p>`
    : `<p class="when">${esc(C.not_connected_line)}</p><p><button class="btn" data-aiwstart="1">${esc(C.connect)}</button></p>`;
  const sharing = !aiw.stage && s.connected && !s.local ? aiwCvChoices(C, s.service, s.send_cv || 'ask') : '';
  return `<section class="mpanel" id="cloudai"><h3>${tr('set.conn.cloud')}</h3>${head}${aiwStageHtml(C)}${sharing}${aiw.stage ? '' : aiwLogHtml(C)}</section>`;
}
// What left this PC (R48-3): one line per send to a cloud AI from state/outbound_log.jsonl through ai_wizard/outbound_log: what, to whom, size, when. Never a text or a key.
// R141-3: the log keeps its words in English (they are written when the send happens); the list says them in the profile's language: a few fixed lines and the four with a name in them
function aiwWhat(C, e) {
  const w = String(e.what || ''), fixed = (C.log_what || {})[w];
  if (fixed) return fixed;
  let m;
  if ((m = /^Search started \((.*)\)$/.exec(w))) {
    const by = {'the dashboard': aiwWord('log_by.dashboard', m[1]), 'the scheduled search': aiwWord('log_by.scheduled', m[1]), 'Job Finder': aiwWord('log_by.app', m[1])}[m[1]] || m[1];
    return aiwFmt(aiwWord('log_what.search', w), {by});
  }
  if ((m = /^Paid run: (.*)$/.exec(w))) return aiwFmt(aiwWord('log_what.paid', w), {name: m[1]});
  if ((m = /^Key test: (.*)$/.exec(w))) return aiwFmt(aiwWord('log_what.keytest_one', w), {name: m[1]});
  if (/^Mail sign-in/.test(w)) return aiwWord('log_what.mail', w);
  return w;
}
function aiwTo(e) { return (e.to === 'the job sites you switched on' ? aiwWord('log_to.sites', e.to) : e.to) || ''; }
function aiwLogHtml(C) {
  if (!C.log_title) return '';
  const rows = aiw.log || [];
  const what = e => aiwWhat(C, e);
  const size = e => aiwFmt(C.log_size, {words: e.words}) + (e.cv_text ? ', ' + C.log_cv_yes : ', ' + C.log_cv_no) + (e.ok ? '' : ', ' + C.log_failed);
  const list = !aiw.logOpen ? '' : aiw.log === null ? '' : !rows.length ? `<p class="when">${esc(C.log_empty)}</p>`
    : `<table class="act" id="aiwlog"><thead><tr><th>${esc(C.log_col_when)}</th><th>${esc(C.log_col_what)}</th><th>${esc(C.log_col_to)}</th><th>${esc(C.log_col_size)}</th></tr></thead><tbody>${rows.map(e =>
        `<tr><td>${esc(e.when || '')}</td><td>${esc(what(e))}</td><td>${esc(aiwTo(e))}</td><td>${esc(size(e))}</td></tr>`).join('')}</tbody></table>`;
  return `<h4>${esc(C.log_title)}</h4><p class="when">${esc(C.log_note)}</p><p><button class="btn ghost" data-aiwlog="1">${esc(aiw.logOpen ? C.log_close : C.log_open)}</button></p>${list}`;
}
function aiwTest(save) {
  const k = document.querySelector('[data-aiwkey]'), a = document.querySelector('[data-aiwaddr]'), m = document.querySelector('[data-aiwmodel]');
  const isLocal = !!(aiw.svc && aiw.svc.local);               // a service on this PC has no key box (R45-5)
  if ((!k && !isLocal) || aiw.busy) return;
  // after a good test the page is drawn again with empty boxes: what was typed is kept in memory (never drawn back) so Go on sends it (R45-3)
  const kept = aiw.form || {};
  const key = (k ? k.value : '') || kept.key || '', address = a ? (a.value || kept.address || '') : '', model = m ? (m.value || kept.model || '') : '';
  if (!key && !isLocal) { aiw.err = {code: '', message: (aiw.r.copy || {}).paste_disabled || ''}; render(); return; }       // nothing typed: say so, call nothing (R45-4)
  aiw.form = {key, address, model};
  const body = {service: aiw.svc.id, key}; if (a) body.address = address; if (m) body.model = model;
  aiw.busy = true; aiw.err = null; aiw.tested = null; render();      // a pass line belongs to the test that gave it (R48-2): a new press starts clean
  aiwPost(save ? 'save' : 'test', body).then(r => {
    if (!r) throw new Error('no answer');
    if (r.ok) { if (save) { aiw.form = null; aiw.stage = 'send'; aiw.secret = r.secret; aiw.model = r.model; aiw.svc = Object.assign({}, aiw.svc, {label: r.service || aiw.svc.label}); } else { aiw.tested = true; aiw.model = r.model || aiw.model; } }
    else { aiw.tested = null; aiw.err = {code: r.code || '', message: r.message || '', minutes: r.minutes, minutes_text: r.minutes_text, model: r.model, address: a ? a.value : ''}; }
  }).catch(err => { jfWarn('testing a cloud AI key', err); aiw.tested = null; aiw.err = {code: 'offline'}; }).finally(() => { aiw.busy = false; render(); });
}
document.addEventListener('input', e => {      // R48-1: the pass line is for the key that was tested; typing another one takes the line and Go on away (the typed text is put back)
  const t = e.target;
  if (!(aiw.tested || aiw.err) || !t || !t.dataset || (t.dataset.aiwkey === undefined && t.dataset.aiwaddr === undefined && t.dataset.aiwmodel === undefined)) return;      // also the failure line (R53-3)
  const typed = t.value, which = t.dataset.aiwkey !== undefined ? '[data-aiwkey]' : t.dataset.aiwaddr !== undefined ? '[data-aiwaddr]' : '[data-aiwmodel]';
  aiw.tested = null; aiw.form = null; aiw.err = null; render();
  const n = document.querySelector(which); if (n) { n.value = typed; if (n.focus) n.focus(); }
});
// one card for the Claude key (R71-7): a key stored by the older separate card is still read here; after a change the status is read again (R48-3)
function aiwConnRefresh() {
  const p = window.JF_CTL && window.JF_CTL.status ? window.JF_CTL.status() : null;
  (p || Promise.resolve(null)).then(s => { if (s && s.conn) { window.JF_CONN = s.conn; } }).catch(err => jfWarn('reading what is connected', err)).then(() => render());
}
document.addEventListener('click', e => {
  if (!window.JF_CTL || !aiw.r) return;
  const d = x => e.target.closest(x);
  if (d('[data-aiwstart]')) { aiw.stage = 'service'; aiw.err = null; aiw.tested = null; render(); return; }
  if (d('[data-aiwno]')) { aiwClose(); return; }
  const sv = d('[data-aiwsvc]');
  if (sv) { aiw.svc = sv.dataset.aiwsvc === 'custom' ? {id: 'custom', label: (aiw.r.copy || {}).custom_name || '', key_url: '', prices_url: '', billing_url: '', cost_hint: '', key_prefix: '', default_model: ''} : aiw.r.services.find(x => x.id === sv.dataset.aiwsvc); aiw.stage = 'consent'; render(); return; }
  if (d('[data-aiwyes]')) { aiw.stage = 'key'; render(); return; }
  if (d('[data-aiwretry]')) { aiw.err = null; render(); return; }
  if (d('[data-aiwtest]')) { aiwTest(false); return; }
  if (d('[data-aiwgoon]')) { aiwTest(true); return; }
  const sc = d('[data-aiwsend]');
  if (sc) {
    if (aiw.busy) return;
    const connecting = aiw.stage === 'send';
    aiw.busy = true; aiw.err = null; render();
    aiwPost('send_cv', {value: sc.dataset.aiwsend}).then(r => {
      if (!r || !r.ok) { aiw.err = {code: (r && r.code) || 'offline'}; return; }
      aiw.sendCv = r.send_cv;
      if (aiw.s) aiw.s.send_cv = r.send_cv;
      if (connecting) {
        aiw.stage = 'done'; const C = aiw.r.copy || {}, sec = aiw.secret;
        toast(aiwFmt(C.done_message, {service: aiw.svc.label}), () => aiwPost('undo', {secret: sec}).then(() => { aiwClose(); aiwConnRefresh(); })); aiwConnRefresh();
      }
    }).catch(err => { jfWarn('saving the cloud AI send choice', err); aiw.err = {code: 'offline'}; })
      .finally(() => { aiw.busy = false; render(); });
    return;
  }
  if (d('[data-aiwlog]')) { aiw.logOpen = !aiw.logOpen;
    if (aiw.logOpen) aiwPost('outbound_log', {limit: 100}).then(r => { aiw.log = (r && r.ok && r.entries) || []; render(); }).catch(err => { jfWarn('reading what left this PC', err); aiw.log = []; render(); });
    render(); return; }
  if (d('[data-aiwdone]')) { aiwClose(); return; }
  if (d('[data-aiwoff]')) { const C = aiw.r.copy || {}, svc = aiw.s.service;
    if (!confirm(aiwFmt(C.remove_confirm, {service: svc}))) return;      // the same question Gmail asks before it removes a key (R48-4)
    aiwPost('disconnect').then(r => { if (r && r.ok) toast(aiwFmt(C.disconnected, {service: svc}), null); aiwClose(); aiwConnRefresh(); }).catch(err => jfWarn('removing the cloud AI key', err)); }
});
// ---- end Cloud AI
// ---- Job-site keys (S36, S65): the free job-source keys, from POST /api/setup/connections/sources. Test and save stores a key only after a passing test (the route's rule);
// Disconnect keeps it for the route's undo seconds. Source names, field names and every sentence are the route's; the page never sees a stored key.
const sk = {r: null, loading: false, failed: false, busy: '', msg: {}, vals: {}};
const skPost = (route, body) => window.JF_CTL.post('/api/setup/connections/' + route, body);
function skLoad() {
  if (sk.loading) return; sk.loading = true;
  skPost('sources', {}).then(r => { if (!r || !r.ok) throw new Error('no sources'); sk.r = r; if (r.notice) toast(r.notice); })
    .catch(err => { jfWarn('reading the job-site keys', err); sk.failed = true; }).finally(() => { sk.loading = false; render(); });
}
function sourceKeysHtml(only) {
  if (!window.JF_CTL || sk.failed) return '';
  if (sk.r === null) { skLoad(); return ''; }
  if (!sk.r.sources.length) return '';
  const one = x => `<div class="conn" data-skrow="${esc(x.id)}">${only ? '' : `<b>${esc(x.label)}</b> <span class="when">${x.connected ? `<b class="ok">${tr('set.conn.connected')}</b>` : tr('set.conn.no_key')}</span>`}
    ${x.get_key_url && !x.connected ? ` <a href="${esc(x.get_key_url)}" target="_blank" rel="noopener">${tr('set.conn.get_key')}</a>` : ''}
    <div class="words-add">${x.fields.map(f => `<input type="password" data-skfield="${esc(x.id)}|${esc(f.id)}" autocomplete="off" spellcheck="false" maxlength="200" aria-label="${esc(f.label)}" placeholder="${esc(f.label)}">`).join('')}
    <button class="btn${x.connected ? '' : ' primary'}" data-sksave="${esc(x.id)}"${sk.busy === x.id ? ' disabled' : ''}>${x.connected ? tr('set.conn.test_replace') : tr('set.conn.test_save')}</button>
    ${x.connected ? `<button class="btn ghost danger" data-skoff="${esc(x.id)}"${sk.busy === x.id ? ' disabled' : ''}>${tr('set.conn.disconnect')}</button>` : ''}</div>
    ${sk.msg[x.id] ? `<p class="${sk.msg[x.id].ok ? 'when' : 'problem'}">${esc(sk.msg[x.id].text)}</p>` : ''}</div>`;
  if (only) return sk.r.sources.filter(x => x.id === only).map(one).join('');
  return `<section class="mpanel" id="sitekeys"><h3>${tr('set.conn.sitekeys')}</h3>${sk.r.sources.map(one).join('')}</section>`;
}
function skDo(id, route, body) {
  sk.busy = id; sk.msg[id] = null; render();
  skPost(route, body).then(r => {
    if (!r) throw new Error('no answer');
    sk.msg[id] = {ok: !!r.ok, text: r.message || ''};
    if (r.ok && r.undo) toast(r.message || tr('set.conn.done'), () => skPost('undo', {undo: r.undo}).then(() => { sk.r = null; cov.r = null; render(); }));
    if (r.ok) { sk.r = null; cov.r = null; }      // the lists above the key boxes (what covers your places, the rows) are read again at once, so none says 'Needs a free key' beside 'Connected'
  }).catch(err => { jfWarn('changing a job-site key', err); sk.msg[id] = {ok: false, text: ''}; }).finally(() => { sk.busy = ''; render(); });
}
document.addEventListener('click', e => {
  if (!window.JF_CTL) return;
  const sv = e.target.closest('[data-sksave]'), off = e.target.closest('[data-skoff]');
  if (sv) { const id = sv.dataset.sksave, values = {};
    document.querySelectorAll('[data-skfield^="' + id + '|"]').forEach(i => { values[i.dataset.skfield.split('|')[1]] = i.value; });
    skDo(id, 'source_save', {source: id, values}); return; }
  if (off) skDo(off.dataset.skoff, 'disconnect', {kind: 'source', id: off.dataset.skoff});
});
// ---- end Job-site keys
// ---- Credits (ESCO / O*NET licences): the lines the data packs ask us to show, from POST /api/setup/credits; drawn only when there are some. Words are the route's.
const crd = {r: null, loading: false, failed: false};
function creditsHtml() {
  if (!window.JF_CTL || crd.failed) return '';
  if (crd.r === null) {
    if (!crd.loading) { crd.loading = true; window.JF_CTL.post('/api/setup/credits', {}).then(r => { if (!r || !r.ok) throw new Error('no credits'); crd.r = r; })
      .catch(err => { jfWarn('reading the data credits', err); crd.failed = true; }).finally(() => { crd.loading = false; render(); }); }
    return '';
  }
  return crd.r.lines.length ? `<section class="mpanel" id="credits"><h3>${esc(tr('set.data.credits'))}</h3><p class="when">${esc(crd.r.title)}</p>${crd.r.lines.map(l => `<p class="when">${esc(l)}</p>`).join('')}</section>` : '';
}
// ---- end Credits
// ---- Check before sending (BM.2, P5.5; R13-2): pick a CV you made, Job Finder checks every line against your CV and your confirmed answers, and (with the PDF) reads what an
// applicant system reads. Files from export/files, results from export/check and export/readback; every word is the wizard's own (packs/wizard_copy.json send.check, via /api/setup/copy).
// Reached from Settings > CVs and from the 'Your CV is ready' screen. Nothing is sent anywhere.
const snd = {s: null, files: null, loading: false, failed: false, docx: '', pdf: '', res: null, back: null, busy: false, msg: ''};
const sndPost = (route, body) => window.JF_CTL.post('/api/setup/' + route, body || {});
function sndLoad() {
  if (snd.loading) return; snd.loading = true;
  Promise.all([sndPost('copy'), sndPost('export/files')]).then(([c, f]) => {
    if (!c || !c.ok || !f || !f.ok) throw new Error('no copy or files'); snd.s = c.copy.send.check; snd.files = f;
    if (!snd.docx || !f.docx.some(x => x.path === snd.docx)) snd.docx = (f.docx[0] || {}).path || '';
    const want = snd.want && f.docx.find(x => x.name === snd.want); snd.want = null; if (want) { snd.docx = want.path; snd.auto = true; }
  }).catch(err => { jfWarn('reading the CVs you can check', err); snd.failed = true; }).finally(() => { snd.loading = false; render(); if (snd.auto) { snd.auto = false; sendCheckRun(); } });
}
function sendCheckHtml() {
  if (!window.JF_CTL || snd.failed) return '';
  if (snd.s === null) { sndLoad(); return ''; }
  const s = snd.s, f = snd.files, r = snd.res, opt = (xs, cur) => xs.map(x => `<option value="${esc(x.path)}"${x.path === cur ? ' selected' : ''}>${esc(x.name)}</option>`).join('');
  const li = xs => `<ul>${xs.map(t => `<li>${esc(t)}</li>`).join('')}</ul>`, yn = v => v === null || v === undefined ? s.unknown : v ? s.yes : s.no;
  const out = !r ? '' : `<div class="${r.blocked ? 'problem' : 'when'}" role="status"><p>${esc(r.message.what)}</p>${r.message.why ? `<p class="when">${esc(r.message.why)}</p>` : ''}</div>
    ${(r.problems || []).length ? li(r.problems.map(p => p.text)) : ''}${(r.title_warnings || []).length ? `<h4>${esc(s.titles)}</h4>${li(r.title_warnings.map(w => w.text))}` : ''}
    <p class="when">${esc(s.from_you.replace('{n}', r.from_you))}. ${esc(s.facts.replace('{n}', r.facts))}.</p>${(r.list || []).length ? `<h4>${esc(s.list)}</h4>${li(r.list.flatMap(x => (x.parts || [x]).map(p => p.label + ': ' + p.text)))}` : ''}
    ${snd.back ? `<h4>${esc(s.readback)}</h4><p>${esc(snd.back.summary || '')}</p>${li([s.name + ': ' + yn(snd.back.name), s.phone + ': ' + yn(snd.back.phone), s.email + ': ' + yn(snd.back.email), s.order + ': ' + yn(snd.back.order_kept), s.headings + ': ' + (snd.back.headings || []).join(', ')])}${(snd.back.problems || []).length ? li(snd.back.problems.map(p => p.text || p.detail || '')) : ''}` : (snd.pdf ? '' : `<p class="when">${esc(s.no_pdf)}</p>`)}`;
  return `<section class="mpanel" id="sendcheck"><h3>${esc(tr('set.cvs.check_title'))}</h3><p class="when">${esc(s.intro)}</p>
   ${f.docx.length ? `<p class="scrow"><label for="sc-docx">${esc(s.docx_label)}</label> <select id="sc-docx" data-scdocx="1">${opt(f.docx, snd.docx)}</select>
     <label for="sc-pdf">${esc(s.pdf_label)}</label> <select id="sc-pdf" data-scpdf="1"><option value="">-</option>${opt(f.pdf, snd.pdf)}</select>
     <button class="btn primary" data-scrun="1"${snd.busy ? ' disabled' : ''}>${esc(snd.busy ? s.working : s.run)}</button></p>` : `<p class="when">${esc(s.none)}</p>`}
   ${snd.msg ? `<p class="problem" role="alert">${esc(snd.msg)}</p>` : ''}${out}</section>`;
}
const sndText = m => typeof m === 'string' ? m : m && m.what ? m.what + (m.why ? ' ' + m.why : '') : '';
function sendCheckRun() {
  if (snd.busy || !snd.docx) return; snd.busy = true; snd.msg = ''; snd.res = null; snd.back = null; render();
  sndPost('export/check', {docx: snd.docx}).then(r => {
    if (!r || !r.ok) { snd.msg = sndText(r && r.message) || 'Job Finder could not check that file.'; return null; }
    snd.res = r; return snd.pdf ? sndPost('export/readback', {docx: snd.docx, pdf: snd.pdf}) : null;
  }).then(b => { if (b && (b.ok || b.summary !== undefined)) snd.back = b; if (b && !b.ok) snd.msg = sndText(b.message); })      // R43-1: a read-back that found a problem is shown, with its sentence (the route's message is {what, why, action_label})
    .catch(err => { jfWarn('checking a CV before sending', err); snd.msg = 'Job Finder could not check that file.'; }).finally(() => { snd.busy = false; render(); });
}
document.addEventListener('change', e => { if (e.target.dataset && e.target.dataset.scdocx) snd.docx = e.target.value; if (e.target.dataset && e.target.dataset.scpdf) snd.pdf = e.target.value; });
document.addEventListener('click', e => { if (window.JF_CTL && e.target.closest('[data-scrun]')) sendCheckRun(); });
// ---- Check the files (S69, BM.2 / P5.5) and See what it reads (S70, BM.3): the screen #/apply/<key>/files. Every file made for one job (the CV, its PDF, each saved letter) is read
// against your own CV and confirmed answers; a line in no source is red and turns Download and Copy off; a changed job title is amber and never blocks. Cards come from
// POST /api/setup/export/job, rows from export/check, bytes from export/handover (the one door, which runs the check again); every word is packs/wizard_copy.json send.files.
// Nothing is sent anywhere. ?panel=readback opens what an employer system reads of the PDF (export/readback).
const fc = {key: '', s: null, loading: false, failed: false, cards: null, nosource: false, res: {}, busy: {}, err: {}, back: null, backBusy: false, backFile: '', backHidden: false, backReq: 0};
const msgText = m => (m && typeof m === 'object' ? [m.what, m.why].filter(Boolean).join(' ') : String(m || ''));      // a refusal's message is text; a check's message is {what, why, action_label}
const fcPost = (route, body) => window.JF_CTL.post('/api/setup/' + route, body || {});
const fcKeyOf = h => { const m = /^#\/apply\/([^/?]+)\/files/.exec(h || location.hash); return m ? decodeURIComponent(m[1]) : ''; };
const fcFmt = (t, o) => String(t || '').replace(/\{(\w+)\}/g, (_, n) => (o && o[n] != null ? o[n] : ''));
const fcTime = iso => { if (!iso) return ''; try { return new Date(iso).toLocaleTimeString('en-GB', {hour: '2-digit', minute: '2-digit', hour12: false}); } catch (e) { return ''; } };
const fcJob = () => (D.jobs || []).find(j => j.key === fc.key) || {};
function fcLoad() {
  if (fc.loading || !window.JF_CTL) return; fc.loading = true;
  const k = fc.key, cv = ((marks[k] || {}).tailored || {}).name || '';
  Promise.all([fcPost('copy'), fcPost('export/job', {key: k, cv, title: fcJob().title || '', employer: fcJob().employer || ''})]).then(([c, r]) => {
    if (!c || !c.ok || !r || !r.ok) throw new Error('no copy or files'); fc.s = c.copy.send.files; fc.cards = r.cards; fc.nosource = !!r.nosource;
    fc.cards.filter(x => x.kind !== 'pdf').forEach(x => fcRun(x.file));
  }).catch(err => { jfWarn('reading the files made for a job', err); fc.failed = true; }).finally(() => { fc.loading = false; render(); });
}
function fcRun(file) {
  fc.busy[file] = true; delete fc.err[file]; render();
  return fcPost('export/check', {key: fc.key, file}).then(r => { if (r && r.ok) fc.res[file] = r; else { delete fc.res[file]; fc.err[file] = r || {code: 'unreadable', message: ''}; } })
    .catch(err => { jfWarn('checking a file made for a job', err); fc.err[file] = {code: 'unreadable', message: ''}; })
    .finally(() => { delete fc.busy[file]; render(); });
}
function fcOpen(key, fromTailor = false) {
  navOpenHash('#/apply/' + encodeURIComponent(key) + '/files');
  if (fromTailor) {
    nav.stack.at(-1).tailor = {session: {...tl}, scroll: tailorEl().scrollTop};
    tailorClose();
  }
  st.tab = 'saved'; fc.key = ''; render(); window.scrollTo(0, 0);
}
function fcChip(s, c) { const k = {ok: 'good', fix: 'bad', read: 'warn', none: '', stale: 'warn'}[c] || '', ic = {ok: '✓', fix: '!', read: '!', none: '-', stale: '!'}[c] || ''; return `<span class="chip ${k}"><i aria-hidden="true">${ic}</i> ${esc(s['chip_' + c] || '')}</span>`; }
function fcRows(s, r) {
  const red = r.rows.filter(x => x.state === 'red'), fine = r.rows.filter(x => x.state === 'fine');
  const act = x => `<span class="fcacts"><button class="btn small" data-fcedit="1">${esc(s.edit)}</button> <button class="btn small" data-fctrue="${esc(x.text)}" data-fcfile="${esc(r.file)}">${esc(s.true)}</button></span>`;
  const facts = x => x.facts.length ? x.facts.map(f => esc(f.span)).join('; ') : '';
  const parts = x => x.parts ? `<ul class="when">${x.parts.map(p => `<li><b>${esc(p.label)}</b> <q>${esc(p.text)}</q></li>`).join('')}</ul>` : '';
  const rowHtml = x => `<tr class="fcrow ${x.state}"><td><q>${esc(x.text)}</q></td><td><span class="chip ${x.state === 'red' ? 'bad' : 'good'}">${esc(x.state === 'red' ? s.src_none : x.label)}</span>${parts(x)}${x.state === 'red' ? `<div class="when">${esc(x.detail || s.row_none)}</div>` : ''}</td><td>${esc(facts(x))}</td><td>${x.state === 'red' ? act(x) : ''}</td></tr>`;
  const titles = r.titles.map(t => `<tr class="fcrow amb"><td colspan="3">${esc(fcFmt(s.title_diff, {cv: '"' + t.cv_title + '"', file: '"' + t.file_title + '"'}))}</td><td>${t.kept ? `<span class="chip good">${esc(s.title_kept)}</span>` : `<button class="btn small" data-fckeep="${esc(t.file_title)}" data-fcfile="${esc(r.file)}">${esc(s.title_keep)}</button>`}</td></tr>`).join('');
  const head = `<thead><tr><th>${esc(s.col_line)}</th><th>${esc(s.col_from)}</th><th>${esc(s.col_facts)}</th><th></th></tr></thead>`;
  return `${red.length || titles ? `<table class="fctable">${head}<tbody>${red.map(rowHtml).join('')}${titles}</tbody></table>` : ''}
    ${fine.length ? `<details><summary>${esc(fcFmt(fine.length === 1 ? s.fine_one : s.fine, {n: fine.length}))}</summary><p class="when">${esc(s.fine_why)}</p><table class="fctable">${head}<tbody>${fine.map(rowHtml).join('')}</tbody></table></details>` : ''}`;
}
function fcCard(s, c) {
  const r = fc.res[c.file], e = fc.err[c.file], busy = fc.busy[c.file], label = s['kind_' + c.kind];
  const again = `<button class="btn small" data-fcagain="${esc(c.file)}"${busy ? ' disabled' : ''}>${esc(s.again)}</button>`;
  if (c.kind === 'pdf') {
    const word = fc.cards.find(x => x.kind === 'cv'), wr = word && fc.res[word.file], bad = c.valid === false, stale = !bad && c.stale;
    const readingThis = fc.backFile.replace(/\.docx$/i, '.pdf') === c.file;
    const readChip = readingThis && fc.backBusy ? 'none' : readingThis && fcReadbackIssue() ? 'read' : '';
    const chip = bad ? 'fix' : stale ? 'stale' : readChip || wr?.chip || c.chip;
    const make = word ? `<button class="btn small" data-fcmake="${esc(word.file)}"${fc.makeBusy ? ' disabled' : ''}>${esc(s.pdf_make)}</button>` : '';
    return `<section class="mpanel fccard" data-fcfile="${esc(c.file)}"><div class="shead"><h3>${esc(label)}</h3>${fcChip(s, chip)}${bad || stale ? make : ''}</div>
      <p class="${bad ? 'problem' : 'when'}"${bad ? ' role="alert"' : ''}>${bad ? esc(s.pdf_not) : stale ? esc(s.pdf_stale) : esc(fcFmt(s.pdf_made_from, {time: fcTime(wr ? wr.checked_at : c.checked_at)}))} ${bad ? '' : `<a href="#/apply/${encodeURIComponent(fc.key)}/files?panel=readback" data-fcreads="${esc(c.file)}">${esc(s.see_reads)}</a>`}</p></section>`;
  }
  if (e) return `<section class="mpanel fccard"><div class="shead"><h3>${esc(label)}</h3></div><p class="problem" role="alert">${esc(e.message)}</p>${e.why ? `<p class="when">${esc(e.why)}</p>` : ''}
    <button class="btn small" data-fcagain="${esc(c.file)}">${esc(e.code === 'nosource' ? s.choose_cv : s.retry)}</button></section>`;
  if (!r) return `<section class="mpanel fccard"><div class="shead"><h3>${esc(label)}</h3></div><p class="when" role="status">${esc(fcFmt(s.working, {file: c.name}))}</p></section>`;
  return `<section class="mpanel fccard" data-fcfile="${esc(c.file)}"><div class="shead"><h3>${esc(label)}</h3>${fcChip(s, r.chip)}<span class="when">${esc(fcFmt(s.checked, {time: fcTime(r.checked_at)}))}</span>${again}</div>${fcRows(s, r)}</section>`;
}
function fcNoPdf(s, word) {
  return `<section class="mpanel fccard"><div class="shead"><h3>${esc(s.kind_pdf)}</h3>${fcChip(s, 'none')}<button class="btn small" data-fcmake="${esc(word.file)}"${fc.makeBusy ? ' disabled' : ''}>${esc(s.pdf_make_first)}</button></div><p class="when">${esc(s.pdf_none)} ${esc(s.pdf_none_hint)}</p></section>`;
}
// R57-5: once the PDF has been read back and some of it was not read, the header must not say "Nothing to fix"
const fcReadBad = () => Array.isArray(fc.back?.rows) ? fc.back.rows.filter(x => x.state !== 'ok').length : 0;
const fcReadbackIssue = () => !fc.backBusy && fc.back && (fcReadBad() || !fc.back.ok);
const fcReadbackError = s => fc.back?.code === 'no_pdf' ? s.rb_no_pdf : fc.back?.code === 'not_pdf' ? s.rb_not_pdf : msgText(fc.back?.message) || s.rb_unreadable;
function fcReadback(s) {
  if (!fc.backFile || fc.backHidden) return '';
  const b = fc.back, yn = v => v === null || v === undefined ? '-' : v ? s.rb_yes : s.rb_no;
  const make = (label) => { const w = fc.cards && fc.cards.find(x => x.kind === 'cv'); return w ? `<button class="btn small" data-fcmake="${esc(w.file)}"${fc.makeBusy ? ' disabled' : ''}>${esc(label)}</button>` : ''; };
  const bad = fc.back && !fc.back.ok && fc.back.name === undefined;
  const lab = {name: s.rb_name, phone: s.rb_phone, email: s.rb_email, order: s.rb_order, headings: s.rb_headings, layout: s.rb_layout, keywords: s.rb_keywords};
  const row = x => { const ok = x.state === 'ok', extra = x.id === 'headings' && x.n ? ` ${esc(fcFmt(s.rb_headings_n, {n: x.n}))}` : x.id === 'keywords' ? `${(x.found || []).length ? ` ${esc(fcFmt(s.rb_found, {list: x.found.join(', ')}))}` : ''}${(x.missing || []).length ? ` ${esc(fcFmt(s.rb_missing, {list: x.missing.join(', ')}))}` : ''}` : '';
    return `<li class="${ok ? 'rbok' : 'rbbad'}"><span class="chip ${ok ? 'good' : 'bad'}"><i aria-hidden="true">${ok ? '✓' : '!'}</i> ${esc(ok ? s.rb_ok : s.rb_bad)}</span> <b>${esc(lab[x.id] || x.id)}</b>${extra}${ok ? '' : `<div class="when">${esc(s[x.reason] || s.rb_bad)}</div><div>${esc(s[x.fix] || '')}</div>`}</li>`; };
  const anyBad = fcReadBad();
  const body = fc.backBusy ? `<p class="when" role="status">${esc(fcFmt(s.working, {file: fc.backFile.split('/').pop()}))}</p>` : !b ? ''
    : bad ? (b.code === 'not_pdf' ? `<p class="problem" role="alert">${esc(s.rb_not_pdf)}</p>${make(s.pdf_make)}` : b.code === 'no_pdf' ? `<p class="problem" role="alert">${esc(s.rb_no_pdf)}</p><p class="when">${esc(s.pdf_none_hint)}</p>${make(s.pdf_make_first)}` : `<p class="problem" role="alert">${esc(fcReadbackError(s))}</p>`)
    : `${anyBad ? `<p class="problem" role="alert">${esc(s.rb_partial)}</p>` : `<p>${esc(b.summary || msgText(b.message))}</p>`}${Array.isArray(b.rows) ? `<ul class="rbrows">${b.rows.map(row).join('')}</ul>${anyBad ? `<p class="when">${esc(s.rb_fixed)} ${make(s.pdf_make)}</p>` : ''}`
      : `<ul><li>${esc(s.rb_name)}: ${esc(yn(b.name))}</li><li>${esc(s.rb_phone)}: ${esc(yn(b.phone))}</li><li>${esc(s.rb_email)}: ${esc(yn(b.email))}</li>
      <li>${esc(s.rb_order)}: ${esc(yn(b.order_kept))}</li><li>${esc(s.rb_headings)}: ${esc((b.headings || []).join(', '))}</li></ul>`}${b.read_text ? `<details><summary>${esc(s.rb_show)}</summary><h4>${esc(s.rb_text)}</h4><pre class="fcread" tabindex="0">${esc(b.read_text)}</pre></details>` : ''}`;
  return `<section class="mpanel" id="fc-readback" role="region" aria-label="${esc(s.rb_title)}"><div class="shead"><h3>${esc(s.rb_title)}</h3><button class="btn small" data-fcreadagain="1">${esc(s.rb_again)}</button> <button class="btn small ghost" data-fcreadclose="1">${esc(s.rb_close)}</button></div>${body}</section>`;
}
function filesHtml() {
  const key = fcKeyOf();
  if (key !== fc.key) { Object.assign(fc, {key, cards: null, res: {}, busy: {}, err: {}, back: null, backFile: '', backBusy: false, backHidden: false, backReq: fc.backReq + 1, failed: false, nosource: false}); }
  if (!window.JF_CTL) return `<section class="mpanel"><p class="when">Job Finder must be running to check the files.</p></section>`;
  if (fc.failed) return `<section class="mpanel"><p class="problem" role="alert">${esc(fc.s ? fc.s.retry : 'Try again')}</p></section>`;
  if (fc.s === null || fc.cards === null) { fcLoad(); return ''; }
  const s = fc.s, j = fcJob(), checked = fc.cards.filter(c => c.kind !== 'pdf'), done = checked.every(c => fc.res[c.file] || fc.err[c.file]);
  const reds = checked.reduce((n, c) => n + ((fc.res[c.file] || {}).red || 0), 0), ambers = checked.reduce((n, c) => n + (((fc.res[c.file] || {}).titles || []).filter(t => !t.kept).length), 0);
  const errs = checked.filter(c => fc.err[c.file]).length, blocked = reds > 0 || errs > 0;
  const missing = fcReadBad();
  const sum = !fc.cards.length ? '' : !done ? esc(fcFmt(s.working, {file: (checked.find(c => !fc.res[c.file] && !fc.err[c.file]) || {}).name || ''})) : reds || errs || ambers ? esc(fcFmt(s.summary_fix, {b: reds + errs, w: ambers})) : fc.backBusy ? esc(fcFmt(s.working, {file: fc.backFile.split('/').pop()})) : missing ? esc(fcFmt(missing === 1 ? s.summary_read_one : s.summary_read, {n: missing})) : fcReadbackIssue() ? esc(fcReadbackError(s)) : esc(fcFmt(fc.cards.length === 1 ? s.summary_ok_one : s.summary_ok, {n: fc.cards.length}));
  const top = reds && done ? `<div class="fcblock" role="alert"><p><b>${esc(fcFmt(reds === 1 ? s.blocked_top_one : s.blocked_top, {n: reds}))}</b></p><button class="btn primary" data-fcfirst="1">${esc(s.first)}</button></div>` : '';
  const dl = (file, label) => `<button class="btn" data-fcdl="${esc(file)}"${blocked || !done ? ' disabled' : ''}>${esc(label)}</button>`;
  const word = fc.cards.find(c => c.kind === 'cv'), pdf = fc.cards.find(c => c.kind === 'pdf'), letter = fc.cards.find(c => c.kind === 'letter');
  const foot = !fc.cards.length ? '' : `<div class="fcfoot">${word ? dl(word.file, s.dl_word) : ''}${pdf ? dl(pdf.file, s.dl_pdf) : ''}${letter ? `<button class="btn" data-fccopy="${esc(letter.file)}"${blocked || !done ? ' disabled' : ''}>${esc(s.copy_letter)}</button>` : ''}
    ${blocked && done ? `${reds ? `<span class="when">${esc(fcFmt(reds === 1 ? s.download_blocked_one : s.download_blocked, {b: reds}))}</span>` : `<button class="btn primary" data-fcagain="${esc(checked.find(c => fc.err[c.file]).file)}">${esc(s.retry)}</button>`}` : done ? `<button class="btn primary" data-fcapply="1">${esc(s.apply)}</button>` : ''}</div>`;
  const body = !fc.cards.length ? `<div class="empty"><b>${esc(s.empty)}</b><button class="btn small primary" data-fcapply="1">${esc(s.make)}</button></div>` : fc.cards.map(c => fcCard(s, c)).join('') + (word && !pdf ? fcNoPdf(s, word) : '') + foot;
  return `<div class="fcscreen"><a href="#/apply" data-fcback="1">${esc(nav.stack.at(-1)?.tailor ? s.back_tailor : s.back)}</a><h2 tabindex="-1" id="fc-h">${esc(s.title)}</h2><p class="when">${esc(fcFmt(s.subtitle, {title: j.title || '', employer: j.employer || ''}))}</p>
    <div role="status" aria-live="polite" class="fcsum">${sum}</div>${top}${body}${fcReadback(s)}
    <p class="when">${esc(s.note)}</p><p class="when">${esc(s.limit)}</p><details><summary>${esc(s.details)}</summary><p class="when">${esc(s.details_body)}</p></details></div>`;
}
function fcReads(file) {
  const req = ++fc.backReq;
  Object.assign(fc, {backFile: file, backBusy: true, backHidden: false, back: null});
  render();
  fcPost('export/readback', {key: fc.key, file}).then(r => { if (fc.backReq === req) fc.back = r; })
    .catch(err => { jfWarn('reading back a PDF', err); if (fc.backReq === req) fc.back = {ok: false}; })
    .finally(() => { if (fc.backReq === req) { fc.backBusy = false; render(); } });
}
function fcSave(name, b64, mime) { const a = document.createElement('a'); a.href = 'data:' + mime + ';base64,' + b64; a.download = name; document.body.appendChild(a); a.click(); a.remove(); }
document.addEventListener('keydown', e => { if (e.key === 'Escape' && fc.backFile && !fc.backHidden && fcKeyOf()) { fc.backHidden = true; render(); } });
document.addEventListener('click', e => {
  if (!window.JF_CTL) return;
  const g = sel => e.target.closest(sel);
  const open = g('[data-fcopen]'), back = g('[data-fcback]'), app = g('[data-fcapply]'), again = g('[data-fcagain]'), keep = g('[data-fckeep]'), tru = g('[data-fctrue]'), dl = g('[data-fcdl]'), cp = g('[data-fccopy]'), first = g('[data-fcfirst]'), reads = g('[data-fcreads]');
  if (open) { e.preventDefault(); fcOpen(open.dataset.fcopen); return; }
  if (back && nav.stack.at(-1)?.tailor) { e.preventDefault(); goBack(); return; }
  if (back || app) { e.preventDefault(); navPush(); st.tab = 'saved'; location.hash = '#/apply'; render(); window.scrollTo(0, 0); return; }
  if (again) { fcRun(again.dataset.fcagain); return; }
  if (keep) { fcPost('export/keep_title', {key: fc.key, file: keep.dataset.fcfile, title: keep.dataset.fckeep}).then(r => { if (r && r.ok) fc.res[keep.dataset.fcfile] = r; }).catch(err => jfWarn('keeping a title', err)).finally(render); return; }
  if (tru) { fcPost('export/true', {key: fc.key, file: tru.dataset.fcfile, text: tru.dataset.fctrue}).then(r => { if (r && r.ok) fc.res[tru.dataset.fcfile] = r; else if (r) fc.err[tru.dataset.fcfile] = r; }).catch(err => jfWarn('adding a line to your entries', err)).finally(render); return; }
  if (dl) { fcPost('export/handover', {key: fc.key, file: dl.dataset.fcdl}).then(r => { if (r && r.ok) fcSave(r.name, r.b64, /\.pdf$/i.test(r.name) ? 'application/pdf' : 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'); else { fc.cards.forEach(c => { if (c.kind !== 'pdf') fcRun(c.file); }); toast((r && r.message) || '', null); } }).catch(err => jfWarn('handing over a file', err)); return; }
  if (cp) { fcPost('export/handover', {key: fc.key, file: cp.dataset.fccopy}).then(r => { const t = (fc.res[cp.dataset.fccopy] || {}).text || '';
      if (r && r.ok && t) return navigator.clipboard.writeText(t).then(() => toast(fcFmt(fc.s.copied, {file: r.name}), null)); toast((r && r.message) || '', null); }).catch(err => jfWarn('copying a letter', err)); return; }
  if (first) { const row = document.querySelector('.fcrow.red [data-fcedit]'); if (row) row.focus(); return; }
  const mk = g('[data-fcmake]');
  if (mk) { if (fc.makeBusy) return; fc.makeBusy = true; render();
    fcPost('export/make_pdf', {key: fc.key, file: mk.dataset.fcmake}).then(r => { if (r?.ok) Object.assign(fc, {back: null, backFile: '', backBusy: false, backHidden: false, backReq: fc.backReq + 1});
      else if (r?.ok === false) toast(msgText(r.message) || fc.s.pdf_not, null); })
      .catch(err => jfWarn('making the PDF again', err)).finally(() => { fc.makeBusy = false; fc.cards = null; fc.res = {}; fc.err = {}; fc.busy = {}; render(); }); return; }
  if (reads) { e.preventDefault(); fcReads(reads.dataset.fcreads.replace(/\.pdf$/i, '.docx')); return; }
  if (g('[data-fcreadagain]')) { fcReads(fc.backFile); return; }
  if (g('[data-fcreadclose]')) { fc.backHidden = true; render(); return; }
  if (g('[data-fcedit]')) { navPush(); st.tab = 'saved'; location.hash = '#/apply'; render(); }
});
// ---- Make it better (S7, P2.5): the first-day card at the top of Decide, from POST /api/setup/better/card. Rows, costs, button words and the Undo come from the
// route (jf/better_card.py); the page only draws them and opens the place each row belongs to (a Settings tab, or Recruiters). Not now hides one row, Not for me puts the card away.
const bc = {r: null, loading: false, failed: false};
const BC_GO = {mail: ['profile', 'connections'], employers: ['recruiters'], linkedin: ['experience', '', 'import'], schedule: ['profile', 'reminders'], key: ['profile', 'connections'],
  paid: ['profile', 'scoring'], fill: ['profile', 'looking'], contacts: ['profile', 'data']};
document.addEventListener('jf-language', () => { bc.r = null; bc.failed = false; });      // the card's words come from the route: read again in the new language
const bcPost = (route, body) => window.JF_CTL.post('/api/setup/better/' + route, body || {});
function bcLoad() {
  if (bc.loading) return; bc.loading = true;
  bcPost('card').then(r => { if (!r || !r.ok) throw new Error('no card'); bc.r = r; })
    .catch(err => { jfWarn('reading the Make it better card', err); bc.failed = true; })
    .finally(() => { bc.loading = false; render(); });
}
function betterHtml() {
  if (!window.JF_CTL || bc.failed) return '';
  if (bc.r === null) { bcLoad(); return ''; }
  if (!bc.r.show) return '';
  const C = bc.r.copy || {}, row = x => `<li><b>${esc(x.title)}</b> <span class="when">${esc(x.chip)}</span>${x.failure ? ` <span class="problem">${esc(x.failure)}</span>` : ''}
    <button class="btn small" data-bcgo="${esc(x.row)}" data-bcid="${esc(x.id)}">${esc(x.button)}</button> <button class="btn small ghost" data-bchide="${esc(x.row)}">${esc(C.not_now || '')}</button>
    <details><summary>${esc(C.details || '')}</summary><p class="when">${esc(x.details)}</p></details>${x.row === 'linkedin' ? `<div class="when">${xInfo()}</div>` : ''}</li>`;
  return `<section class="mpanel" id="better"><div class="shead"><h3>${tr('flt.make_better')}</h3><button class="btn small ghost" data-bcaway="1">${esc(C.not_for_me || '')}</button></div>
   <p class="when">${esc(C.line || '')}</p><ul>${bc.r.rows.map(row).join('')}</ul></section>`;
}
function bcDo(route, body) {
  bcPost(route, body).then(r => {
    if (r && r.ok && r.undo) toast(String(r.message || 'Done').replace(/\s*(Undo|Ångra)\s*$/, ''), () => bcPost(String(r.undo.route || '').replace(/^better\//, ''), r.undo).then(() => { bc.r = null; render(); }));      // the route name carries 'better/' already; bcPost adds the prefix (R39-3)
    bc.r = null; render();
  }).catch(err => jfWarn('changing the Make it better card', err));
}
document.addEventListener('click', e => {
  if (!window.JF_CTL) return;
  const bcGo = e.target.closest('[data-bcgo]'), hide = e.target.closest('[data-bchide]'), away = e.target.closest('[data-bcaway]');
  if (bcGo) { const t = BC_GO[bcGo.dataset.bcgo]; if (!t) return; navPush(); st.tab = t[0]; if (t[2]) { XS.view = t[2]; XS.msg = ''; XS.undo = null; } if (t[1]) { stab = t[1]; if (t[1] === 'scoring') slevel = 'advanced'; settingsKeep(); } render(); window.scrollTo(0, 0); return; }
  if (hide) { bcDo('hide_row', {row: hide.dataset.bchide}); return; }
  if (away) { bcDo('put_away', {on: true}); }
});
// ---- Why it fits, requirement by requirement (BM.7, S74): the panel under a card's Why it fits, from POST /api/job/get. Opens when the heading is pressed. Every word comes
// from the route's `copy` (jf/job_api.py COPY); the page only draws it. Add it posts /api/job/evidence/add and draws the answer, so the counts rise at once.
const fp = new Map();        // job key -> {open, loading, r, failed, adding, busy, msg}
const fpPost = (route, body) => window.JF_CTL.post('/api/job/' + route, body);
const fpFmt = (t, o) => String(t || '').replace(/\{(\w+)\}/g, (_, n) => (o && o[n] != null ? o[n] : ''));
function fpLoad(k) {
  const s = fp.get(k); if (!s || s.loading) return; s.loading = true;
  fpPost('get', {key: k}).then(r => { s.r = r; s.failed = !r; })
    .catch(err => { jfWarn('reading the requirements of a job', err); s.failed = true; })
    .finally(() => { s.loading = false; render(); });
}
function fpEnsure(k) {          // the face's Meets line for the selected card: one read, kept; nothing is written
  if (!window.JF_CTL || fp.has(k)) return;
  fp.set(k, {open: false, loading: false, r: null, failed: false, adding: '', busy: false, msg: ''}); fpLoad(k);
}
function fpMeetsChip(j) {
  const s = fp.get(j.key), r = s && s.r;
  if (r && (r.code === 'none_found' || r.code === 'no_advert')) {      // nothing to count: say so on the card, never leave the line out
    const W = r.copy || {}, t = r.code === 'no_advert' ? W.chip_short : W.chip_none;
    return t ? `<span class="chip"${r.message ? ` title="${esc(r.message)}"` : ''}>${esc(t)}</span>` : '';
  }
  if (!r || !r.ok || !r.breakdown) return '';
  const f = r.breakdown.face, C = r.copy || {};
  const tip = f.tip ? ` title="${esc(fpFmt(C.face_tip, f.tip))}"` : '';
  return `<a class="chip ${f.lacks ? 'warn' : 'good'}" href="#/job/${encodeURIComponent(j.key)}" data-jpopen="${esc(j.key)}"${tip}>${esc(fpFmt(C.meets, {n: f.meets, total: f.total, lacks: f.lacks, unclear: f.unclear}))}</a>`;
}
function fpToggle(k) {
  const s = fp.get(k) || {open: false, loading: false, r: null, failed: false, adding: '', busy: false, msg: ''};
  fp.set(k, s); s.open = !s.open;
  if (s.open) fpLoad(k);
  render();
}
function fpRow(C, x, s) {
  const src = {cv: C.src_cv, you: C.src_you, none: C.src_none, unclear: C.src_unclear}[x.source] || '';
  const line = x.line ? ` <span class="when" title="${esc(x.line_full)}">&ldquo;${esc(x.line)}&rdquo;</span>` : '';
  const add = x.can_add ? ` <button class="btn small" data-fpadd="${esc(x.id)}">${esc(C.add_it)}</button>` : '';
  const form = s.adding === x.id ? `<div class="fpform"><label class="when">${esc(C.add_label)}<textarea data-fptext="1" rows="2"></textarea></label>
    <select data-fpstrength="1">${['did', 'led', 'part', 'similar'].map(v => `<option value="${v}">${esc(C['strength_' + v])}</option>`).join('')}</select>
    <button class="btn small ok" data-fpsave="${esc(x.id)}"${s.busy ? ' disabled' : ''}>${esc(C.save)}</button> <button class="btn small ghost" data-fpcancel="1">${esc(C.cancel)}</button>
    ${s.msg ? `<span class="problem">${esc(s.msg)}</span>` : ''}</div>` : '';
  return `<li class="fprow ${esc(x.source)}">${x.must ? `<span class="when">${esc(C.must)}</span> ` : ''}<span${x.short_form ? ` class="short" title="${esc(C.short_form_tip)}"` : ''}>${esc(x.shown)}</span>
    <b class="fpsrc"${x.source === 'you' && x.strength && C['strength_' + x.strength] ? ` title="${esc(C['strength_' + x.strength])}"` : ''}>${esc(x.source === 'unclear' ? C.unclear_row : src)}</b>${x.unconfirmed ? ` <a class="when" href="#/experience">${esc(tr('evidence.unconfirmed'))}</a>` : ''}${x.similar ? ` <span class="when">${esc(C.similar)}</span>` : ''}${line}${add}${form}</li>`;
}
function fitPanelHtml(j) {
  const s = fp.get(j.key); if (!s || !s.open || !window.JF_CTL) return '';
  const r = s.r; if (!r) return s.failed ? `<div class="fitpanel"><p class="problem">${esc(s.msg || '')}</p></div>` : '';
  const C = r.copy || {};
  if (!r.ok) return `<div class="fitpanel"><p class="problem">${esc(r.message || '')}</p></div>`;
  if (!r.breakdown) return `<div class="fitpanel"><p class="when">${esc(r.message || C.none_found || '')}</p></div>`;
  const b = r.breakdown, st2 = b.strip;
  const head = r.head && r.head.cv ? fpFmt(C.counted, {cv: r.head.cv}) : C.nocv;
  const chip = (w, n) => `<span class="chip">${esc(w)} ${n}</span>`;
  const groups = b.groups.map(g => `<div class="fpgroup"><b>${esc(C['group_' + g.kind])}</b> <span class="when">${esc(fpFmt(C.group_meets, {n: g.meets, total: g.total}))}</span>
    <ul>${g.rows.map(x => fpRow(C, x, s)).join('')}</ul></div>`).join('');
  return `<div class="fitpanel" role="region" aria-label="${esc(C.title)}"><p class="when">${esc(head)} ${esc(C.estimate)}${r.read_by === 'rules' ? ' ' + esc(C.rules_only) : ''}</p>
   <p class="fpstrip">${chip(C.src_cv, st2.cv)} ${chip(C.src_you, st2.you)} ${chip(C.src_none, st2.none)} ${chip(C.src_unclear, st2.unclear)}${st2.similar ? ' <span class="when">' + esc(fpFmt(C.similar_line, {k: st2.similar})) + '</span>' : ''}</p>
   ${groups}${b.more ? `<p class="when">${esc(fpFmt(C.more, {n: b.more}))}</p>` : ''}${b.not_counted ? `<p class="when">${esc(fpFmt(C.notcounted, {n: b.not_counted}))}</p>` : ''}
   ${r.notice ? `<p class="problem">${esc(r.notice.message)}</p>` : ''}</div>`;
}
function fpSave(k, rid) {
  const s = fp.get(k), box = document.querySelector('[data-fptext]'), sel = document.querySelector('[data-fpstrength]');
  if (!s || !box || s.busy) return;
  s.busy = true; s.msg = '';
  fpPost('evidence/add', {key: k, requirement: rid, statement: box.value, strength: sel ? sel.value : '', op_id: 'fp' + Date.now()}).then(r => {
    if (r && r.ok) { s.r = r; s.adding = ''; } else s.msg = (r && r.message) || '';
  }).catch(err => { jfWarn('adding what you have done to a requirement', err); s.msg = ''; }).finally(() => { s.busy = false; render(); });
}
document.addEventListener('click', e => {
  if (!window.JF_CTL) return;
  const card = e.target.closest('.card'), key = card && card.dataset.key;
  const open = e.target.closest('[data-fppanel]'), add = e.target.closest('[data-fpadd]'), save = e.target.closest('[data-fpsave]'), no = e.target.closest('[data-fpcancel]');
  if (open && key) { fpToggle(key); return; }
  const s = key && fp.get(key); if (!s) return;
  if (add) { s.adding = add.dataset.fpadd; s.msg = ''; render(); return; }
  if (no) { s.adding = ''; s.msg = ''; render(); return; }
  if (save) fpSave(key, save.dataset.fpsave);
});
// ---- end Why it fits (BM.7)
// ---- Your angle for this job (P5.4, WIRE.2): the angle and its one bridge line, under the requirements. Every word comes from the route's `copy` (the catalogue, job.angle.*).
// Choosing, creating and saving post /api/job/angle/<route>; nothing here changes a score.
const an = new Map();        // job key -> {r, loading, new, busy, msg}
const anPost = (route, body) => window.JF_CTL.post('/api/job/angle/' + route, body);
function anLoad(k) {
  const s = an.get(k) || {r: null, loading: false, new: false, busy: false, msg: ''}; an.set(k, s);
  if (s.loading) return; s.loading = true;
  anPost('get', {key: k}).then(r => { s.r = r; }).catch(err => jfWarn('reading the angle of a job', err))
    .finally(() => { s.loading = false; render(); });
}
function anDo(k, route, body) {
  const s = an.get(k); if (!s || s.busy) return; s.busy = true; s.msg = '';
  anPost(route, Object.assign({key: k}, body)).then(r => {
    if (r && r.ok) { s.r = r; s.new = false; s.msg = route === 'bridge' ? (r.copy.angle_bridge_saved || '') : ''; } else s.msg = (r && r.message) || '';
  }).catch(err => { jfWarn('saving the angle of a job', err); s.msg = ''; }).finally(() => { s.busy = false; render(); });
}
function anHtml(j) {
  const s = an.get(j.key), r = s && s.r; if (!r || !r.ok) return '';
  const C = r.copy || {};
  const opts = `<option value="">${esc(C.angle_none)}</option>` + r.angles.map(a => `<option value="${esc(a.id)}"${a.id === r.chosen ? ' selected' : ''}>${esc(a.name)}</option>`).join('');
  const pick = r.angles.length ? `<label class="when">${esc(C.angle_pick)} <select data-anpick="1">${opts}</select></label> ` : '';
  const make = s.new || !r.angles.length
    ? `<label class="when">${esc(C.angle_name_label)} <input data-anname="1" maxlength="40"></label> <button class="btn small ok" data-ancreate="1"${s.busy ? ' disabled' : ''}>${esc(C.angle_create)}</button>${r.angles.length ? ` <button class="btn small ghost" data-annewno="1">${esc(C.angle_cancel)}</button>` : ''}`
    : `<button class="btn small" data-annew="1">${esc(C.angle_new)}</button>`;
  const bridge = r.chosen ? `<div class="anbridge"><label class="when">${esc(C.angle_bridge_label)}<textarea data-anbridge="1" rows="2" style="display:block;width:100%;max-width:40em" placeholder="${esc(C.angle_bridge_example)}">${esc(r.bridge.text)}</textarea></label>
    <p class="when">${esc(C.angle_bridge_help)} <b>${esc(C.angle_bridge_from_you)}</b></p>
    <button class="btn small ok" data-ansave="${esc(r.chosen)}"${s.busy ? ' disabled' : ''}>${esc(C.angle_bridge_save)}</button>
    ${r.bridge.usable ? '' : `<span class="when">${esc(C.angle_bridge_missing)}</span>`}</div>` : '';
  return `<div class="fitpanel anpanel" role="region" aria-label="${esc(C.angle_title)}"><p><b>${esc(C.angle_title)}</b> <span class="when">${esc(C.angle_help)}</span></p>
   <p>${pick}${make}</p>${bridge}${s.msg ? `<p class="${r.bridge.usable && s.msg === C.angle_bridge_saved ? 'when' : 'problem'}">${esc(s.msg)}</p>` : ''}</div>`;
}
document.addEventListener('click', e => {      // the angle block (P5.4)
  if (!window.JF_CTL) return;
  const card = e.target.closest('.card'), key = card && card.dataset.key; if (!key) return;
  if (e.target.closest('[data-fppanel]')) { if (fp.get(key) && fp.get(key).open) anLoad(key); return; }
  const s = an.get(key); if (!s) return;
  if (e.target.closest('[data-annew]')) { s.new = true; s.msg = ''; render(); return; }
  if (e.target.closest('[data-annewno]')) { s.new = false; s.msg = ''; render(); return; }
  if (e.target.closest('[data-ancreate]')) { const box = card.querySelector('[data-anname]'); anDo(key, 'create', {name: box ? box.value : ''}); return; }
  const sv = e.target.closest('[data-ansave]');
  if (sv) { const box = card.querySelector('[data-anbridge]'); anDo(key, 'bridge', {angle: sv.dataset.ansave, text: box ? box.value : ''}); }
});
document.addEventListener('change', e => {
  if (!window.JF_CTL) return;
  const sel = e.target.closest('[data-anpick]'); if (!sel) return;
  const card = sel.closest('.card'), key = card && card.dataset.key; if (key && an.get(key)) anDo(key, 'choose', {angle: sel.value});
});
// ---- Official job feeds (P4.2, WIRE.4, S75): per country of the places, each feed's state in words, a switch only for a feed that is ready, and Undo.
// Every sentence comes from POST /api/setup/feeds/coverage and /feeds/toggle; the switch writes official_feeds.<key>.enabled and nothing else.
const fd = {r: null, loading: false, failed: false, busy: false};
function fdLoad() {
  if (fd.loading) return; fd.loading = true;
  window.JF_CTL.post('/api/setup/feeds/coverage', {}).then(r => { if (!r || !r.ok) throw new Error('no feeds'); fd.r = r; })
    .catch(err => { jfWarn('reading the official job feeds', err); fd.failed = true; })
    .finally(() => { fd.loading = false; render(); });
}
function feedsHtml(embedded = false) {
  if (!window.JF_CTL || fd.failed) return '';
  if (fd.r === null) { fdLoad(); return ''; }
  const r = fd.r, line = f => `<li><b>${esc(f.label)}</b> <span class="when">${esc(f.state_text)}${f.terms_text ? ' ' + esc(f.terms_text) + '.' : ''}</span>
    ${f.can_switch ? `<label class="pswitch"><input type="checkbox" data-feedtoggle="${esc(f.key)}"${f.enabled ? ' checked' : ''}${fd.busy ? ' disabled' : ''}> ${esc(tr('feeds.switch', {source: f.label}))}</label>` : ''}
    ${(f.why || []).length ? `<p class="when">${esc(r.reasons_label)}</p><ul>${f.why.map(x => `<li class="when">${esc(x)}</li>`).join('')}</ul>` : ''}</li>`;      // the reasons are shown, not folded away: a label with nothing after it reads as empty
  const country = c => `<h4>${esc(c.name || (c.code || '').toUpperCase())}</h4>${c.none ? `<p class="when">${esc(c.none_text)}</p>` : `<ul>${c.feeds.map(line).join('')}</ul>`}`;
  return `<section class="mpanel" id="feeds">${embedded ? '' : `<h3>${esc(r.heading)}</h3>`}<p class="when">${esc(r.why)}</p>${(r.countries || []).map(country).join('')}</section>`;
}
document.addEventListener('change', e => {
  const sw = e.target.closest ? e.target.closest('[data-feedtoggle]') : null;
  if (!sw || !window.JF_CTL || fd.busy) return;
  const key = sw.dataset.feedtoggle, want = sw.checked; fd.busy = true;
  window.JF_CTL.post('/api/setup/feeds/toggle', {key, enabled: want}).then(r => {
    if (!r || !r.ok) { jfWarn('switching an official job feed', new Error((r && r.code) || 'refused')); toast((r && r.message) || '', null); return; }
    toast(String(r.message).replace(/\s*(Undo|Ångra)\s*$/, ''), () => window.JF_CTL.post('/api/setup/feeds/toggle', {key, enabled: r.previous}).then(() => { fd.r = null; cov.r = null; render(); }).catch(err => jfWarn('putting an official job feed back', err)));
  }).catch(err => jfWarn('switching an official job feed', err)).finally(() => { fd.busy = false; fd.r = null; cov.r = null; render(); });
});
// ---- end Official job feeds
// ---- The few-results notice (P1.1, design SEARCH-SOURCES-AND-FEW-RESULTS section 4): a search that kept 1 to 4 jobs says what it kept, read and searched, and offers at most two true ways forward.
// `last` is the search record (read, kept, by_market); x.leftOut is the number of rows the 'left out' list really holds (the list opened by the link), so the link never promises more rows than it has; x = {places, countries, signup [{key, label}], roles, closed, silent [names], notSearched}. Every number is the record's: left out = read - kept.
// Job Finder's own paid search is 'Coming soon', so no paid set-up is ever offered here.
function fewResultsHtml(last, x) {
  const kept = last ? +last.kept : 0, read = last ? +last.read : 0;
  if (!(kept >= 1 && kept <= 4) || x.closed || !(read >= kept)) return '';
  const places = (x.places || []).join(', '), left = +x.leftOut || 0, go = (tab, label) => `<a class="btn small" data-tab="profile" data-openstab="${tab}" href="#/settings/${tab}">${esc(label)}</a>`;
  const ways = [];
  if ((x.signup || []).length) ways.push(go('sources', tr('dash.few.add_site', {site: x.signup[0].label})));
  if ((x.places || []).length === 1) ways.push(go('places', tr('dash.few.add_place')));
  if (x.roles === 1) ways.push(go('looking', tr('dash.few.add_role')));
  if (x.stay) ways.push(go('looking', tr('dash.few.widen')));
  if (x.paidPublished && x.notSearched) ways.push(go('sources', tr('dash.few.setup_paid', {sources: x.notSearched})));      // only once Job Finder's own paid search is published (it is Coming soon)
  const second = [tr('dash.few.covered', {countries: (x.countries || []).join(', ') || places}), x.notSearched ? tr('dash.few.not_searched', {sources: x.notSearched}) : '']
    .concat((x.silent || []).map(n => tr('dash.few.silent', {source: n}))).filter(Boolean).join(' ');
  return `<div class="fewnote" id="few-results" role="status"><p><b>${esc(kept === 1 ? tr('dash.few.fact_one', {r: read, places}) : tr('dash.few.fact', {n: kept, r: read, places}))}</b> ${esc(second)}</p>
    <p class="fewways">${ways.slice(0, 2).join(' ')} ${left > 0 ? `<a data-tech="whynot" href="#/decide">${esc(tr('dash.few.left_out', {m: left}))}</a> · ` : ''}<a data-tab="profile" data-openstab="sources" href="#/settings/sources">${esc(tr('dash.few.sources'))}</a>
    <button class="btn small ghost" data-fewclose="${esc(String(last.when || ''))}" aria-label="${esc(tr('dash.few.close'))}">${esc(tr('dash.few.close'))}</button></p></div>`;
}
let fewClosedWhen = '';
function fewResultsNotice() {
  const runs = (D.search_log || []).filter(r => !r.trial), last = runs[runs.length - 1];
  if (!last || cov.failed) return '';
  if (window.JF_CTL && cov.r === null) covLoad();
  const names = cov.r ? (cov.r.countries || []).map(c => countryName(c.name) || (c.code || '').toUpperCase()).filter(Boolean) : [];
  const signup = cov.r ? [].concat(...(cov.r.countries || []).map(c => c.sources.filter(y => y.state === 'needs_key').map(y => ({key: y.key, label: y.label})))) : [];
  const roles = ((D.profile || []).find(l => l.key === 'target_roles') || {items: []}).items.length;
  const labelOf = {}; Object.values(cov.r ? cov.r.rows || {} : {}).forEach(g => g.forEach(y => { labelOf[y.key] = y.label; }));
  const silent = (Array.isArray(last.silent) ? last.silent : []).map(k => labelOf[k]).filter(Boolean);
  if (window.JF_CTL && pds.v === null) pdLoad();
  const notSearched = pds.v && !(pds.v.sites || []).length ? PAID_NAMES.join(', ') : '';      // the extra sources nobody asked Job Finder to search
  return fewResultsHtml(last, {places: Object.keys(last.by_market || {}), countries: names, signup, roles, closed: fewClosedWhen === String(last.when || ''), silent, notSearched, stay: !!D.looking_stay, paidPublished: false, leftOut: D.engine_rejected});
}
document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('[data-fewclose]'); if (b) { fewClosedWhen = b.dataset.fewclose; render(); } });
function sourceHistoryHtml(x) {
  const words = {last: () => tr('set.src.state.last', {n: x.n}), silent: () => tr('set.src.state.silent'),
    partial: () => tr('set.src.state.partial', {n: x.n}), incomplete_ads: () => tr('set.src.state.incomplete_ads', {n: x.n}),
    unfinished: () => x.n === 1 ? tr('set.src.state.unfinished_one') : tr('set.src.state.unfinished', {n: x.n ?? 0}),
    failed: () => tr('set.src.state.failed'), stopped: () => tr('set.src.state.stopped'),
    pending: () => tr('set.src.state.pending'), recorded: () => tr('set.src.state.recorded'), old: () => tr('set.src.state.old')};
  const date = x.when && new Date(x.when);
  const when = date && !Number.isNaN(date.getTime()) ? ` · <time datetime="${esc(x.when)}">${esc(date.toLocaleDateString(I18N.language || 'en-GB'))}</time>` : '';
  return `<span class="when" data-srcstate="${esc(x.state)}">${esc((words[x.state] || (() => tr('set.src.state.never')))())}${when}</span>`;
}
function sourceRowHtml(x, controls = '') {
  const names = x.countries || [], included = x.included_countries || [], id = 'source:' + x.key;
  const availability = {included: () => included.length && included.length < names.length ? tr('set.src.included_in', {countries: included.join(', ')}) : tr('sources.coverage.searched'),
    needs_key: () => tr('set.src.state.signup'), empty: () => tr('sources.coverage.empty'), off: () => x.key === 'official_feeds' ? tr('sources.coverage.feed_off') : tr('set.src.off'),
    unavailable: () => x.key === 'official_feeds' ? tr('sources.coverage.feed_unavailable') : tr('set.src.off'), outside: () => tr('set.src.other_why')};
  return `<li data-srcrow="${esc(x.key)}"><b>${esc(x.label)}</b>${names.length ? ` <span class="when">${esc(names.join(', '))}</span>` : ''}
    <div><span class="when" data-srcavailability="${esc(x.eligibility)}">${esc((availability[x.eligibility] || availability.unavailable)())}</span> · ${sourceHistoryHtml(x)}</div>
    ${controls ? `<details data-plist="${esc(id)}"${profOpen.has(id) ? ' open' : ''}><summary aria-label="${esc(tr('set.src.configure', {source: x.label}))}">${esc(tr('set.src.manage'))}</summary>${controls}</details>` : ''}</li>`;
}
function sourceGroupRowsHtml(rows, controls = () => '') {
  return (rows || []).length ? `<ul class="srcrows">${rows.map(x => sourceRowHtml(x, controls(x))).join('')}</ul>` : '';
}
function otherSourcesHtml(rows) {
  return (rows || []).length ? `<details class="srcother" id="src-other" data-plist="__srcother"${profOpen.has('__srcother') ? ' open' : ''}>
    <summary>${esc(tr('set.src.group.other', {n: rows.length}))}</summary>${sourceGroupRowsHtml(rows, x => x.needs_key ? sourceKeysHtml(x.key) : '')}</details>` : '';
}
// ---- Settings > Search sources (P1.1, audit 08 S8-08): the one place where a source is switched on, given a key or given a limit. Groups are the design's; every card is the one that used to sit in
// Places (where Job Finder looks, official feeds, company websites) or Connections (job-site keys, LinkedIn features, the paid choice and its key). Paid searching is one rule (jf/paid_rule.py): on when a site is chosen.
function sourcesHtml() {
  if (window.JF_CTL && cov.r === null && !cov.failed) covLoad();
  const rows = cov.r?.rows || {}, names = cov.r ? (cov.r.countries || []).map(c => countryName(c.name) || (c.code || '').toUpperCase()).filter(Boolean) : null;
  const lead = names === null ? '' : names.length ? `<p class="when">${esc(tr('set.src.lead', {countries: names.join(', ')}))}</p>` : `<p class="when">${esc(tr('set.src.no_place'))} <a data-stab="places" href="#">${esc(tr('set.tab.places'))}</a></p>`;
  const group = (id, title, body) => body ? `<section class="mpanel" id="src-${id}"><h3>${esc(title)}</h3>${body}</section>` : '';
  const paid = svcCardHtml() + paidCardHtml(rows.paid) + `<div id="pp-conn">${connHtml('apify')}</div>`;
  const free = sourceGroupRowsHtml(rows.free, x => {
    if (x.key === 'official_feeds') return feedsHtml(true);
    if (x.key !== 'workable_search') return '';
    const on = x.eligibility === 'included';
    return `<button class="btn small" data-source-key="${esc(x.key)}" data-on="${on ? '1' : '0'}">${esc(tr(on ? 'diag.switch_off' : 'diag.switch_on'))}</button>`;
  });
  const signup = sourceGroupRowsHtml(rows.signup, x => sourceKeysHtml(x.key));
  const more = sourceGroupRowsHtml(rows.more, x => x.key === 'linkedin' ? linkedinSwitchHtml(true) : companiesHtml(true));
  return `<h3>${esc(tr('set.tab.sources'))}</h3>${lead}<p class="when">${esc(tr('set.src.free_included'))}</p>
    ${group('paid', tr('set.src.group.paid'), paid)}${group('free', tr('set.src.group.free'), free)}${group('signup', tr('set.src.group.signup'), signup)}
    ${group('more', tr('set.src.group.more'), more)}${otherSourcesHtml(rows.other)}${coverageHtml()}`;
}
// ---- Where Job Finder looks (BM.8, S75): which sources cover the places in the profile, from POST /api/setup/sources/coverage. Every word (the heading,
// each source's state, the 'no national source' sentence) is the route's; a source that needs a free key links to Connections.
const cov = {r: null, loading: false, failed: false};
function covLoad() {
  if (cov.loading) return; cov.loading = true;
  window.JF_CTL.post('/api/setup/sources/coverage', {}).then(r => { if (!r || !r.ok) throw new Error('no coverage'); cov.r = r; })
    .catch(err => { jfWarn('reading which sources cover your places', err); cov.failed = true; })
    .finally(() => { cov.loading = false; render(); });
}
function coverageHtml() {
  if (!window.JF_CTL) return '';
  const notes = (cov.r?.countries || []).map(c => c.message || c.expect).filter(Boolean);
  const recipes = liPanel().replace("<details class='diag' id='li-search'", `<details class='diag' id='li-search' data-plist="__li"${profOpen.has('__li') ? ' open' : ''}`);
  return `<details class="mpanel" id="coverage" data-plist="__coverage"${profOpen.has('__coverage') ? ' open' : ''}><summary>${esc(tr('set.src.help'))}</summary>
    ${notes.map(note => `<p class="when">${esc(note)}</p>`).join('')}${recipes}</details>`;
}
// ---- Restore from a backup (W13, S23): list the backups, 'Look inside' says what restoring would do (writes nothing), then Restore
// (Add what is missing, or Replace everything after a safety copy). Every sentence about a backup comes from the route (jf/backup.py).
const rs = {list: null, loading: false, path: '', plan: null, mode: 'add', msg: '', busy: false, done: null};
const rsPost = (route, body) => window.JF_CTL.post('/api/backup/restore/' + route, body || {});
// R118-1/2: a restore changes the files the page watches, which used to reload the page at once and lose the Undo button (sync: this page has seen them); the dashboard is then drawn again from the restored data, and the put-back stays offered below
function rsRedraw() { const c = window.JF_CTL; if (c.seen) c.seen(); c.post('/api/run', {action: 'redraw'}).catch(err => jfWarn('redrawing after a restore', err)); }
function rsLoad() {
  if (rs.loading) return; rs.loading = true;
  rsPost('pick').then(r => { rs.list = (r && r.backups) || []; })
    .catch(err => { jfWarn('listing the backups', err); rs.list = []; rs.msg = tr('set.data.rs_err_find'); })
    .finally(() => { rs.loading = false; render(); });
}
function restoreHtml() {
  if (!window.JF_CTL) return '';
  if (rs.list === null) { rsLoad(); return `<section class="mpanel" id="restore"><h3>${esc(tr('set.data.rs_title'))}</h3><p class="when">${esc(tr('set.data.rs_looking'))}</p></section>`; }
  const pl = rs.plan, row = b => `<tr><td>${esc(b.name)}</td><td>${esc(b.when.replace('T', ' '))}</td><td>${esc(String(b.mb))} MB</td><td><button class="btn small" data-rscheck="${esc(b.path)}"${rs.busy ? ' disabled' : ''}>${esc(tr('set.data.rs_look'))}</button></td></tr>`;
  return `<section class="mpanel" id="restore"><h3>${esc(tr('set.data.rs_title'))}</h3>
   ${rs.list.length ? `<table class="act"><tr><th>${esc(tr('set.data.rs_col_backup'))}</th><th>${esc(tr('set.data.rs_col_made'))}</th><th>${esc(tr('set.data.rs_col_size'))}</th><th></th></tr>${rs.list.map(row).join('')}</table>` : `<p class="when">${esc(tr('set.data.rs_none'))}</p>`}
   <p><button class="btn" type="button" data-rschoose${rs.busy ? ' disabled' : ''}>${esc(tr('set.data.rs_choose'))}</button></p>
   <p class="when"><label for="rs-path">${esc(tr('set.data.rs_other'))}</label> <input type="text" id="rs-path" class="repto" maxlength="400" value="${esc(rs.path)}"${rs.busy ? ' disabled' : ''}> <button class="btn small" data-rscheck=""${rs.busy ? ' disabled' : ''}>${esc(tr('set.data.rs_look'))}</button></p>
   ${rs.msg ? `<p class="problem" role="alert">${esc(rs.msg)}</p>` : ''}
   ${rs.done || typeof yd === 'undefined' ? '' : (((yd.sum || {}).restore_put_back) || []).map(o => `<p class="when">${esc(tr('set.data.rs_putback', {made: String(o.made || '').slice(0, 10), days: o.days_left}))} <button class="btn small" data-rsundo="${esc(o.before_dir)}"${rs.busy ? ' disabled' : ''}>${esc(tr('set.data.rs_undo'))}</button></p>`).join('')}
   ${pl && pl.ok ? `<div id="rs-preview" tabindex="-1"><p class="when" role="status">${pl.name ? `<strong>${esc(pl.name)}</strong> · ` : ''}${esc(pl.text)}${pl.unverified ? ' ' + esc(tr('set.data.rs_older')) : ''}</p>
     <label class="pswitch"><input type="radio" name="rs-mode" data-rsmode="add"${rs.mode === 'add' ? ' checked' : ''}> ${esc(tr('set.data.rs_add'))}</label>
     ${(pl.modes || []).includes('replace') ? `<label class="pswitch"><input type="radio" name="rs-mode" data-rsmode="replace"${rs.mode === 'replace' ? ' checked' : ''}> ${esc(tr('set.data.rs_replace'))}</label>` : ''}
     <button class="btn primary" data-rsrun="1"${rs.busy ? ' disabled' : ''}>${esc(tr('set.data.rs_restore'))}</button></div>` : ''}
   ${rs.done ? `<p class="when" role="status">${esc(rs.done.text)}${rs.done.before_dir ? ` <button class="btn small" data-rsundo="${esc(rs.done.before_dir)}"${rs.busy ? ' disabled' : ''}>${esc(tr('set.data.rs_undo'))}</button>` : ''}</p>${(rs.done.reenter || []).length ? `<p class="when">${esc(tr('set.data.rs_reenter', {list: rs.done.reenter.map(n => String(n.name || n).replace(/^JobFinder /, '')).join(', ')}))}</p>` : ''}` : ''}</section>`;
}
function rsPreview(route, body) {
  let cancelled = false;
  rs.busy = true; rs.msg = ''; render();
  rsPost(route, body).then(r => {
    if (r && r.cancelled) { cancelled = true; return; }
    rs.plan = r && r.ok ? r : null;
    rs.done = null; rs.mode = 'add';
    if (r && r.ok) {
      if (route === 'choose') rs.path = '';
    } else rs.msg = (r && r.text) || tr('set.data.rs_err_read');
  }).catch(err => {
    jfWarn('looking inside a backup', err);
    rs.plan = null; rs.msg = tr('set.data.rs_err_read');
  }).finally(() => {
    rs.busy = false; render();
    if (cancelled) document.querySelector('[data-rschoose]')?.focus({preventScroll: true});
    else if (rs.plan) {
      const preview = document.getElementById('rs-preview');
      preview?.focus({preventScroll: true});
      preview?.scrollIntoView({block: 'nearest'});
    }
  });
}
document.addEventListener('input', e => {
  if (e.target.id !== 'rs-path') return;
  rs.path = e.target.value;
  rs.plan = null;
  document.getElementById('rs-preview')?.remove();
});
document.addEventListener('change', e => { const m = e.target.closest ? e.target.closest('[data-rsmode]') : null; if (m) { rs.mode = m.dataset.rsmode; } });
document.addEventListener('click', e => {
  if (!window.JF_CTL) return;
  const c = e.target.closest('[data-rscheck]'), go = e.target.closest('[data-rsrun]');
  const un = e.target.closest('[data-rsundo]');
  if (un && !rs.busy) {      // D10-02: the way back from a restore, for the 30 days the engine keeps what was there before
    rs.busy = true; rs.msg = '';
    rsPost('undo', {before_dir: un.dataset.rsundo}).then(r => { if (r && r.ok) { rs.done = {text: tr('set.data.rs_undone')}; sk.msg = {}; sk.r = null; yd.sum = null; rsRedraw(); } else rs.msg = (r && r.text) || tr('set.data.rs_err_run'); })
      .catch(err => { jfWarn('putting back what was there before a restore', err); rs.msg = tr('set.data.rs_err_run'); }).finally(() => { rs.busy = false; render(); });
    return;
  }
  const choose = e.target.closest('[data-rschoose]');
  if (choose && !rs.busy) { rsPreview('choose'); return; }
  if (c && !rs.busy) {
    rs.path = c.dataset.rscheck || rs.path;
    rsPreview('check', {path: rs.path});
    return;
  }
  if (go && rs.plan && rs.plan.receipt && !rs.busy) {
    rs.busy = true; rs.msg = ''; render();
    rsPost('run', {receipt: rs.plan.receipt, mode: rs.mode}).then(r => {
      if (r && r.ok) { rs.done = r; rs.plan = null; sk.msg = {}; sk.r = null; yd.sum = null; if (!r.nothing_to_add) rsRedraw(); }
      else { if (!(r && r.busy)) rs.plan = null; rs.msg = (r && r.text) || tr('set.data.rs_err_run'); }
    }).catch(err => { jfWarn('restoring a backup', err); rs.plan = null; rs.msg = tr('set.data.rs_err_run'); })
      .finally(() => { rs.busy = false; render(); });
  }
});
// ---- LinkedIn features switch (S63 E5, WIRE.13): Settings > Connections. Off unless switched on; Off is at once with Undo (it also turns paid runs off, so Undo puts both back). Reads and writes
// POST /api/setup/linkedin/<get|on|off>; every word is the catalogue's (set.conn.li.*). Paid runs are still turned on by the Apify token card below, never by this switch.
const lis = {v: null, loading: false, busy: false, msg: '', undo: null};
const liPost = (route, body) => window.JF_CTL.post('/api/setup/linkedin/' + route, body || {});
function liLoad() {
  if (lis.loading) return; lis.loading = true;
  liPost('get').then(r => { if (r && r.ok) lis.v = r; }).catch(err => jfWarn('reading the LinkedIn features switch', err)).finally(() => { lis.loading = false; if (lis.v) render(); });
}
function liDo(route, body, done) {
  if (lis.busy) return; lis.busy = true; lis.msg = '';
  liPost(route, body).then(r => { if (r && r.ok) { lis.v = Object.assign({}, lis.v, r.on != null ? {on: r.on, paid: r.paid} : {on: false, paid: false}); cov.r = null; done(r); } })
    .catch(err => jfWarn('changing the LinkedIn features switch', err)).finally(() => { lis.busy = false; render(); });
}
function linkedinSwitchHtml(embedded = false) {
  if (!window.JF_CTL) return '';
  if (lis.v === null) { liLoad(); return ''; }
  const on = lis.v.on;
  return `<section class="mpanel" id="lifeat">${embedded ? '' : `<h3>${esc(tr('set.conn.li.title'))}</h3>`}<p class="when">${esc(tr('set.conn.li.why'))}</p>
   <p class="when" role="status">${esc(on ? tr('set.conn.li.on') : tr('set.conn.li.off'))}
    <button class="btn small${on ? ' ghost' : ' primary'}" data-lisw="${on ? 'off' : 'on'}"${lis.busy ? ' disabled' : ''}>${esc(on ? tr('set.conn.li.switch_off') : tr('set.conn.li.switch_on'))}</button>
    ${lis.undo ? `<button class="btn small" data-liundo="1"${lis.busy ? ' disabled' : ''}>${esc(tr('set.conn.li.undo'))}</button>` : ''}</p>
   ${lis.msg ? `<p class="when" role="status">${esc(lis.msg)}</p>` : ''}</section>`;
}
document.addEventListener('click', e => {
  if (!window.JF_CTL || !e.target.closest) return;
  const sw = e.target.closest('[data-lisw]'), un = e.target.closest('[data-liundo]');
  if (sw && sw.dataset.lisw === 'on') { liDo('on', {}, () => { lis.undo = null; lis.msg = ''; }); return; }
  if (sw) { liDo('off', {}, r => { lis.undo = r.was || {on: true, paid: false}; lis.msg = ''; }); return; }
  if (un && lis.undo) { const was = lis.undo; lis.undo = null; liDo('on', {paid_runs: !!was.paid}, () => { lis.msg = tr('set.conn.li.undone'); }); }
});
// ---- end LinkedIn features switch (S63 E5)
// ---- Paid searches card (S8-02): sites and the most one click may cost; written to config.json `paid` by POST /api/setup/paid/save
const pds = {v: null, loading: false, busy: false, msg: '', sites: null, cap: ''};
function pdLoad() {
  if (pds.loading) return; pds.loading = true;
  window.JF_CTL.post('/api/setup/paid/get', {}).then(r => { if (r && r.ok) pds.v = r; }).catch(err => jfWarn('reading the paid set-up', err)).finally(() => { pds.loading = false; if (pds.v) render(); });
}
// the Apify key was saved, replaced or removed: the paid card is read again, so it stops saying 'Save your Apify key first' (AZ-S-G4)
function paidCardAfterKey(kind) { if (kind === 'apify') { pds.v = null; pds.sites = null; } }
const PAID_NAMES = ['Indeed', 'Glassdoor'];          // the paid sites, by their public names (one list for the card and the notice)
function paidCardHtml(paidRows = []) {
  if (!window.JF_CTL) return '';
  if (pds.v === null) { pdLoad(); return ''; }
  const v = pds.v, sites = pds.sites || v.sites, cap = pds.cap !== '' ? pds.cap : String(v.cap);
  const names = {indeed: 'Indeed', glassdoor: 'Glassdoor'};
  const ready = v.token && v.terms;
  const board = (key, name) => {
    const row = paidRows.find(r => r.board === key) || {key: key + '_search', state: 'never'};
    const chosen = sites.includes(key), canChoose = ready;
    return `<li data-srcrow="${esc(row.key)}"><label class="pswitch"><input type="checkbox" data-pdsite="${esc(key)}"${chosen ? ' checked' : ''}${canChoose ? '' : ' disabled'}><b>${esc(name)}</b></label>
     ${(row.countries || []).length ? `<span class="when">${esc(row.countries.join(', '))}</span>` : ''} <div>${sourceHistoryHtml(row)}</div></li>`;
  };
  return `<section class="mpanel" id="paidcard"><h3>${esc(tr('set.paid.title'))}</h3><p class="when">${esc(tr('set.paid.why'))}</p><p class="when">${esc(tr('paid.run.board_paused'))}</p>
   ${ready ? '' : v.token ? `<p class="when" role="status">${esc(tr('set.paid.need_terms'))}</p><p><label><input type="checkbox" data-pdterms="1"> ${esc(tr('set.paid.terms_label'))}</label> <button class="btn small" data-pdtermsgo="1">${esc(tr('set.paid.terms_go'))}</button></p>` : `<p class="when" role="status">${esc(tr('set.paid.need_token'))}</p>`}
   ${ready && !v.done ? `<p class="when" role="status">${esc(tr('set.paid.todo'))}</p>` : ''}
   <ul class="srcrows">${v.available_sites.map(k => board(k, names[k])).join('')}</ul>
   <p><label>${esc(tr('set.paid.cap'))} <input type="text" inputmode="decimal" size="5" data-pdcap="1" value="${esc(cap)}"${ready ? '' : ' disabled'}></label>
    <button class="btn small primary" data-pdsave="1"${ready && !pds.busy ? '' : ' disabled'}>${esc(tr('set.paid.save'))}</button></p>
   ${pds.msg ? `<p class="when" role="status">${esc(pds.msg)}</p>` : ''}</section>`;
}
document.addEventListener('change', e => {
  const c = e.target && e.target.closest && e.target.closest('[data-pdsite]'), t = e.target && e.target.closest && e.target.closest('[data-pdcap]');
  if (c && pds.v) { const set = new Set(pds.sites || pds.v.sites); if (c.checked) set.add(c.dataset.pdsite); else set.delete(c.dataset.pdsite); pds.sites = Array.from(set); }
  if (t) pds.cap = t.value;
});
document.addEventListener('click', e => {      // the one tick for a key saved on Connections (AZ-S-G4): the same record the setup's own card makes
  const g = e.target && e.target.closest && e.target.closest('[data-pdtermsgo]'), box = document.querySelector('[data-pdterms]');
  if (!g || !box || !box.checked || pds.busy) return;
  pds.busy = true;
  window.JF_CTL.post('/api/setup/paid/terms', {accept: true}).then(r => { if (r && r.ok) pds.v = null; else pds.msg = tr('set.paid.terms_failed'); }).catch(err => jfWarn('confirming the paid set-up', err)).finally(() => { pds.busy = false; render(); });
});
document.addEventListener('click', e => {
  const b = e.target && e.target.closest && e.target.closest('[data-pdsave]');
  if (!b || !pds.v || pds.busy) return;
  const sites = pds.sites || pds.v.sites, cap = Number(String(pds.cap !== '' ? pds.cap : pds.v.cap).replace(',', '.'));
  if (!sites.length) { pds.msg = tr('set.paid.none'); render(); return; }
  if (!(Number.isFinite(+cap) && Math.max(+cap, 0.05) === +cap && Math.min(+cap, 5) === +cap)) { pds.msg = tr('set.paid.bad_cap'); render(); return; }
  pds.busy = true; pds.msg = '';
  window.JF_CTL.post('/api/setup/paid/save', {sites, cap}).then(r => { if (r && r.ok) { pds.msg = tr('set.paid.saved'); pds.v = null; pds.sites = null; pds.cap = '';
      window.dispatchEvent(new CustomEvent('jf-paid-fixed', {detail: 'limit'})); } else pds.msg = tr('set.paid.bad_cap'); })
    .catch(err => jfWarn('saving the paid set-up', err)).finally(() => { pds.busy = false; render(); });
});
// ---- end Paid searches card
// ---- Trash (S27, W22): what you deleted waits 30 days. Settings > Your data. The rows, the 30-day count and the put-back logic are the routes' (POST /api/setup/data/trash/*, jf/data/trash.py);
// every word is the catalogue's (trash.*). Delete for good and Empty Trash ask first, in place; only Put back has an Undo.
let navSeq = 0;       // R61-29: counts page changes (a tab, a Settings tab, a drill) so a list read on an earlier visit is read again
const trs = {v: null, loading: false, failed: false, busy: false, filter: '', sel: new Set(), msg: '', undo: null, one: '', empty: false, dup: null};
const trPost = (route, body) => window.JF_CTL.post('/api/setup/data/trash/' + route, body || {});
function undoRemoved(id, refresh) {
  return trPost('put_back', {ids: [id]}).then(r => {
    if (!r.ok) { toast(tr('trash.fail.act'), null); return; }
    trs.v = null;
    refresh();
  }).catch(err => { jfWarn('putting a deleted record back', err); toast(tr('trash.fail.act'), null); });
}
const TRK = {cv: () => tr('trash.kind.cv'), application: () => tr('trash.kind.application'), answer: () => tr('trash.kind.answer'), statement: () => tr('trash.kind.statement'),
  contact: () => tr('trash.kind.contact'), employer: () => tr('trash.kind.employer'), recruiter: () => tr('trash.kind.recruiter'), place: () => tr('trash.kind.place'), report: () => tr('trash.kind.report'), angle: () => tr('trash.kind.angle')};
const TRO = {cv: () => tr('trash.one.cv'), application: () => tr('trash.one.application'), answer: () => tr('trash.one.answer'), statement: () => tr('trash.one.statement'),
  contact: () => tr('trash.one.contact'), employer: () => tr('trash.one.employer'), recruiter: () => tr('trash.one.recruiter'), place: () => tr('trash.one.place'), report: () => tr('trash.one.report'), angle: () => tr('trash.one.angle')};
function trLoad() {
  if (trs.loading) return; trs.loading = true; trs.seq = navSeq;
  trPost('view').then(r => { if (!r || !r.ok) throw new Error('no trash'); trs.v = r; trs.failed = false; trs.sel = new Set([...trs.sel].filter(id => r.groups.some(g => g.items.some(x => x.id === id)))); })
    .catch(err => { jfWarn('reading the Trash', err); trs.failed = true; }).finally(() => { trs.loading = false; render(); });
}
const trn = (n, one, many) => n === 1 ? one : many;       // R61-29: '1 item', not '1 items'
const trLabel = x => (x && String(x.label || '').trim()) || tr('trash.unnamed');       // an item with no name still says what it is
const trFrom = x => (TRK[x.kind] ? TRK[x.kind]() : x.from);
function trRows() { return trs.v ? [].concat(...trs.v.groups.map(g => g.items)) : []; }
function trAct(route, body, done) {
  if (trs.busy) return; trs.busy = true; trs.msg = ''; trs.dup = null;
  trPost(route, body).then(r => done(r || {})).catch(err => { jfWarn('changing the Trash', err); trs.msg = tr('trash.fail.act'); })
    .finally(() => { trs.busy = false; trs.v = null; trs.loading = false; render(); });
}
function trPutBack(ids, copy) {
  const rows = trRows(), byId = id => rows.find(x => x.id === id) || {};
  trAct('put_back', {ids, allow_copy: !!copy}, r => {
    const failed = r.failed || [], dup = failed.find(f => f.reason === 'duplicate');
    if (dup) trs.dup = {id: dup.id, label: trLabel(byId(dup.id)), home: trFrom(byId(dup.id))};
    const bad = failed.filter(f => f.reason !== 'duplicate'), ok = (r.put_back || []).length;
    trs.undo = ok ? r.undo : null;
    if (ids.length === 1 && ok) trs.msg = tr('trash.undo.put_back', {label: byId(ids[0]).label, home: trFrom(byId(ids[0]))});
    else if (ok && !failed.length) trs.msg = trn(ok, tr('trash.bulk.done_one'), tr('trash.bulk.done', {n: ok}));
    else if (ok) trs.msg = tr('trash.bulk.partial', {k: ok, m: failed.length});
    else if (bad.length) trs.msg = bad[0].reason === 'home_gone' ? tr('trash.edge.home_gone', {home: trFrom(byId(bad[0].id))})
      : bad[0].reason === 'record_conflict' ? tr('trash.edge.record_conflict') : tr('trash.gone');
    trs.sel = new Set();
  });
}
function trashHtml() {
  if (!window.JF_CTL) return '';
  const head = `<h3>${esc(tr('trash.title'))}</h3>`;
  if (trs.failed) return `<section class="mpanel" id="trash">${head}<p class="problem" role="alert">${esc(tr('trash.fail.read'))} <button class="btn small" data-trretry="1">${esc(tr('trash.fail.retry'))}</button></p></section>`;
  if (trs.v === null) { trLoad(); return `<section class="mpanel" id="trash">${head}</section>`; }
  if (trs.seq !== navSeq && !trs.busy) { trs.seq = navSeq; trs.v = null; trs.loading = false; return trashHtml(); }       // R61-29: shown again on a new visit: read it again, so what was deleted elsewhere is listed
  const v = trs.v, rows = trRows(), n = v.count;
  const msg = trs.msg ? `<p class="when" role="status">${esc(trs.msg)}${trs.undo ? ` <button class="btn small" data-trundo="1"${trs.busy ? ' disabled' : ''}>${esc(tr('trash.undo'))}</button>` : ''}</p>` : '';
  const dup = trs.dup ? `<p class="when" role="alert">${esc(tr('trash.edge.duplicate', {label: trs.dup.label, home: trs.dup.home}))} <button class="btn small" data-trcopy="${esc(trs.dup.id)}">${esc(tr('trash.edge.copy'))}</button> <button class="btn small ghost" data-trleave="1">${esc(tr('trash.edge.leave'))}</button></p>` : '';
  if (!n) return `<section class="mpanel" id="trash">${head}<p class="when">${esc(tr('trash.keep'))}</p>${msg}<p class="when">${esc(tr('trash.empty_state'))}</p></section>`;
  const kinds = v.groups.map(g => g.kind), showFilter = n >= 20 && kinds.length > 1;
  const chips = showFilter ? `<p>${[''].concat(kinds).map(k => `<button class="btn small${trs.filter === k ? ' on' : ''}" data-trfilter="${esc(k)}">${esc(k ? (TRK[k] ? TRK[k]() : k) : tr('trash.kind.all'))}${k ? ' ' + v.groups.find(g => g.kind === k).count : ' ' + n}</button>`).join(' ')}</p>` : '';
  const row = x => `<li class="trrow"><label><input type="checkbox" data-trsel="${esc(x.id)}"${trs.sel.has(x.id) ? ' checked' : ''}> ${esc((x.label ? tr('trash.row', {kind: TRO[x.kind] ? TRO[x.kind]() : x.kind, label: x.label}) : tr('trash.row.nolabel', {kind: TRO[x.kind] ? TRO[x.kind]() : x.kind})))}</label>
    <span class="when">${esc(tr('trash.row.from', {home: trFrom(x)}))} · ${esc(tr('trash.row.deleted', {when: String(x.deleted_at || '').replace('T', ' ').slice(0, 16)}))} · <b class="${x.last_day ? 'problem' : ''}">${esc(x.last_day ? tr('trash.row.last_day') : tr('trash.row.left', {n: x.days_left}))}</b></span>
    <button class="btn small ok" data-trput="${esc(x.id)}"${trs.busy ? ' disabled' : ''}>${esc(tr('trash.put_back'))}</button>
    ${trs.one === x.id ? `<span class="when">${esc(tr('trash.delete_one.confirm'))}</span> <button class="btn small danger" data-trdel="${esc(x.id)}"${trs.busy ? ' disabled' : ''}>${esc(tr('trash.delete_one'))}</button> <button class="btn small ghost" data-trkeep="1">${esc(tr('trash.delete_one.keep'))}</button>`
      : `<button class="btn small ghost" data-trask="${esc(x.id)}">${esc(tr('trash.delete_one'))}</button>`}</li>`;
  const groups = v.groups.filter(g => !trs.filter || g.kind === trs.filter).map(g => `<h4>${esc(tr('trash.group', {kind: TRK[g.kind] ? TRK[g.kind]() : g.title, n: g.count}))}</h4><ul class="trlist">${g.items.map(row).join('')}</ul>`).join('');
  const bulk = trs.sel.size ? `<p class="when">${esc(tr('trash.bulk.count', {n: trs.sel.size}))} <button class="btn small ok" data-trbulk="1"${trs.busy ? ' disabled' : ''}>${esc(tr('trash.bulk.put_back', {n: trs.sel.size}))}</button> <button class="btn small ghost" data-trclear="1">${esc(tr('trash.bulk.clear'))}</button></p>` : '';
  const top = rows.map(x => x.label).filter(Boolean).slice(0, 3).join(', ');
  const dialog = trs.empty ? `<div class="trdialog" role="alertdialog" aria-modal="true" aria-label="${esc(tr('trash.dialog.title'))}"><p><b>${esc(tr('trash.dialog.title'))}</b></p><p class="when">${esc((top ? trn(n, tr('trash.dialog.body_one', {labels: top}), tr('trash.dialog.body', {n, labels: top})) : trn(n, tr('trash.dialog.body_one_nolabel'), tr('trash.dialog.body_nolabel', {n}))))}</p>
    <button class="btn small ghost" data-trnever="1" autofocus>${esc(tr('trash.dialog.keep'))}</button> <button class="btn small danger" data-trempty="1"${trs.busy ? ' disabled' : ''}>${esc(trn(n, tr('trash.dialog.confirm_one'), tr('trash.dialog.confirm', {n})))}</button></div>` : '';
  return `<section class="mpanel" id="trash">${head}<p class="when">${esc(trn(n, tr('trash.count_one'), tr('trash.count', {n})))} · ${esc(tr('trash.keep'))}</p>${msg}${dup}${chips}${bulk}
   ${trs.filter && !(v.groups.some(g => g.kind === trs.filter)) ? `<p class="when">${esc(tr('trash.filter_empty'))} <button class="btn small" data-trfilter="">${esc(tr('trash.filter_all'))}</button></p>` : groups}
   <p><button class="btn small danger" data-trdlg="1"${trs.busy || trs.empty ? ' disabled' : ''}>${esc(trn(n, tr('trash.empty_one'), tr('trash.empty', {n})))}</button></p>${dialog}</section>`;
}
document.addEventListener('click', e => {
  if (!window.JF_CTL || !e.target.closest || !e.target.closest('#trash')) return;
  const g = a => e.target.closest('[' + a + ']');
  if (g('data-trretry')) { trs.failed = false; trs.v = null; render(); return; }
  if (g('data-trput')) { trPutBack([g('data-trput').dataset.trput]); return; }
  if (g('data-trbulk')) { trPutBack([...trs.sel]); return; }
  if (g('data-trcopy')) { trPutBack([g('data-trcopy').dataset.trcopy], true); return; }
  if (g('data-trleave')) { trs.dup = null; render(); return; }
  if (g('data-trclear')) { trs.sel = new Set(); render(); return; }
  if (g('data-trfilter')) { trs.filter = g('data-trfilter').dataset.trfilter; render(); return; }
  if (g('data-trask')) { trs.one = g('data-trask').dataset.trask; render(); return; }
  if (g('data-trkeep')) { trs.one = ''; render(); return; }
  if (g('data-trdlg')) { trs.empty = true; render(); return; }
  if (g('data-trnever')) { trs.empty = false; render(); return; }
  if (g('data-trundo') && trs.undo) { const u = trs.undo; trs.undo = null; trAct('undo', {undo: u}, r => { trs.msg = r.ok ? '' : tr('trash.fail.act'); }); return; }
  if (g('data-trdel')) {
    const id = g('data-trdel').dataset.trdel, x = trRows().find(r => r.id === id) || {}; trs.one = '';
    trAct('delete_one', {id, confirmed: true}, r => { trs.msg = r.ok ? tr('trash.deleted_one', {label: trLabel(x)}) : tr('trash.gone'); trs.undo = null; }); return;
  }
  if (g('data-trempty')) { const n = trs.v ? trs.v.count : 0; trs.empty = false; trAct('empty', {confirmed: true}, r => { trs.msg = r.ok ? (d => trn(d, tr('trash.emptied_one'), tr('trash.emptied', {n: d})))(r.deleted != null ? r.deleted : n) : tr('trash.fail.act'); trs.undo = null; }); }
});
document.addEventListener('change', e => {
  const c = e.target.closest ? e.target.closest('[data-trsel]') : null; if (!c) return;
  if (c.checked) trs.sel.add(c.dataset.trsel); else trs.sel.delete(c.dataset.trsel);
  render();
});
document.addEventListener('keydown', e => { if (e.keyCode === 27 && trs.empty && window.JF_CTL) { trs.empty = false; render(); } });
// ---- end Trash (S27)
// ---- Where your marks and contacts live (review 24, WIRE.11): the two folder settings of this profile, from POST /api/setup/folders/get and folders/save. Saves as you
// type-and-leave the box (no Save button), with Undo; a place the route refuses keeps the old value and says why in plain words (the sentence is the catalogue's, by code).
const fo = {loaded: false, loading: false, failed: false, marks: '', contacts: '', notice: '', msg: '', busy: false, bad: null};      // bad: the box the route refused, {key, value}: its text stays and the sentence sits under it (R73-4)
const foPost = (route, body) => window.JF_CTL.post('/api/setup/folders/' + route, body || {});
function foTake(r) { fo.marks = r.marks_folder || ''; fo.contacts = r.contacts_path || ''; fo.notice = r.notice || ''; }
function foLoad() {
  if (fo.loading) return; fo.loading = true;
  foPost('get').then(r => { if (!r || !r.ok) throw new Error('no folders'); foTake(r); fo.loaded = true; })
    .catch(err => { jfWarn('reading the folder settings', err); fo.failed = true; }).finally(() => { fo.loading = false; render(); });
}
function foHtml(key, label, help, value) {
  const bad = fo.bad && fo.bad.key === key && fo.msg;
  return `<p class="when"><label for="fo-${key}">${esc(label)}</label><br><input type="text" id="fo-${key}" class="repto" data-fokey="${key}" maxlength="400" value="${esc(bad ? fo.bad.value : value)}" placeholder="${esc(tr('set.data.fo_none'))}"${bad ? ` aria-invalid="true" aria-describedby="fo-msg-${key}"` : ''}${fo.busy ? ' disabled' : ''}></p>
   ${bad ? `<p class="problem" id="fo-msg-${key}" role="alert">${esc(fo.msg)}</p>` : ''}<p class="when">${esc(help)}</p>`;
}
function foldersHtml() {
  if (!window.JF_CTL) return '';
  if (!fo.loaded && !fo.failed) { foLoad(); return `<section class="mpanel" id="folders"><h3>${esc(tr('set.data.fo_title'))}</h3><p class="when">${esc(tr('set.data.rs_looking'))}</p></section>`; }
  if (fo.failed) return `<section class="mpanel" id="folders"><h3>${esc(tr('set.data.fo_title'))}</h3><p class="problem" role="alert">${esc(tr('set.data.fo_err_read'))}</p></section>`;
  return `<section class="mpanel" id="folders"><h3>${esc(tr('set.data.fo_title'))}</h3>
   ${foHtml('marks_folder', tr('set.data.fo_marks'), tr('set.data.fo_marks_help'), fo.marks)}
   ${foHtml('contacts_path', tr('set.data.fo_contacts'), tr('set.data.fo_contacts_help'), fo.contacts)}
   ${fo.notice ? `<p class="when" role="status">${esc(fo.notice)}</p>` : ''}
   ${fo.msg && !fo.bad ? `<p class="problem" role="alert">${esc(fo.msg)}</p>` : ''}</section>`;
}
function foSave(key, value, undo) {
  const before = key === 'marks_folder' ? fo.marks : fo.contacts;
  if (value === before || fo.busy) return;
  fo.busy = true; fo.msg = ''; fo.bad = null;
  foPost('save', {[key]: value}).then(r => {
    if (r && r.ok) { foTake(r); fo.bad = null; toast(undo ? tr('set.data.fo_undo_done') : value ? tr('set.data.fo_saved') : tr('set.data.fo_cleared'), undo ? null : () => foSave(key, before, true)); }
    else {
      const code = r && r.code;
      fo.bad = {key, value};
      fo.msg = code === 'downloads' ? tr('set.data.fo_err_downloads') : code === 'not_found' ? (key === 'marks_folder' ? tr('set.data.fo_err_not_found_folder') : tr('set.data.fo_err_not_found_file')) : tr('set.data.fo_err_save');
    }
  }).catch(err => { jfWarn('saving a folder setting', err); fo.msg = tr('set.data.fo_err_save'); }).finally(() => { fo.busy = false; render(); if (fo.bad) { const i = document.getElementById('fo-' + fo.bad.key); if (i) i.focus(); } });      // the refused text stays and keeps focus
}
document.addEventListener('change', e => { const f = e.target.closest ? e.target.closest('[data-fokey]') : null; if (f && window.JF_CTL) foSave(f.dataset.fokey, f.value.trim()); });
function scheduleHtml() {        // D-34: timed free searches run only while Job Finder is open; the words come from the status (packs/timer_copy.json)
  const s = window.JF_TIMER;
  if (!s) return '<section class="mpanel" id="sched"></section>' + (window.JF_CTL ? schedLastHtml() : '');
  return `<section class="mpanel" id="sched"><h3>${esc(tc('title'))}</h3>
   <p class="when">${esc(s.enabled ? tc('on_line', {times: s.times.join(', ')}) : tc('off_line'))}</p>
   <p><label class="when">${esc(tc('times_label'))} <input type="text" data-schedtimes="1" value="${esc(s.times.join(', '))}" maxlength="40"></label>
    <button class="btn${s.enabled ? ' ghost' : ' primary'}" data-sched="${s.enabled ? 'off' : 'on'}"${schedBusy ? ' disabled' : ''}>${esc(s.enabled ? tc('switch_off') : tc('switch_on'))}</button>
    <span class="when">${schedBusy ? '...' : esc(schedMsg)}</span></p>
   ${window.JF_SCHEDULE && window.JF_SCHEDULE.own_task ? `<p class="when" id="schedclean">${esc(tc('cleanup_line'))} <button class="btn ghost" data-schedclean="1"${schedBusy ? ' disabled' : ''}>${esc(tc('cleanup_button'))}</button></p>` : ''}
   ${window.JF_CTL ? schedLastHtml() : ''}</section>`;
}
// Settings > Connections (they were Connect Gmail.bat and Connect Apify.bat). A key typed here goes only to Job Finder
// on this PC (127.0.0.1, with the page's token), is tested, and is stored in Windows Credential Manager only if it works.
// It is never shown again, never sent back by Job Finder and never written to a file; the box is emptied at once.
const connMsg = {gmail: null, apify: null}, connBusy = {gmail: false, apify: false};
const connAddrPh = () => tr('set.conn.addr_ph');      // R40-1: the card asks for the address as well as the app password, so mail can be set up without editing config.json
function connHtml(only) {
  const c = window.JF_CONN || null;
  const row = (kind, title, on, about, ph, help) => `<section class="mpanel conn" id="conn-${kind}"><h3>${title}</h3>
   <p class="when">${c === null ? tr('set.conn.looking_up') : on && kind === 'gmail' && c.mail_read && c.mail_read.ok === false ? `<b class="bad">${esc(tr('set.conn.read_failed', {cause: c.mail_read.error || ''}))}</b>` : on ? `<b class="ok">${tr('set.conn.connected')}</b>.` : `<b class="bad">${tr('set.conn.not_connected')}</b>.`} ${about}</p>
   ${on ? `<p><button class="btn ghost" data-conn="${kind}" data-connact="test"${connBusy[kind] ? ' disabled' : ''}>${kind === 'apify' ? tr('set.conn.test_token') : tr('set.conn.test_key')}</button>
     ${kind === 'gmail' ? `<button class="btn ghost danger" data-conn="${kind}" data-connact="remove"${connBusy[kind] ? ' disabled' : ''}>${tr('set.conn.remove')}</button>` : ''}</p>` : ''}
   <details><summary class="when">${tr('set.conn.how')}</summary><p class="when">${help}</p></details>
   ${kind === 'gmail' && !on ? `<div class="words-add"><input type="email" data-connaddr="gmail" placeholder="${esc(connAddrPh())}" autocomplete="username" spellcheck="false" maxlength="200" aria-label="${esc(connAddrPh())}"></div>` : ''}
   <div class="words-add"><input type="password" data-connkey="${kind}" placeholder="${ph}" autocomplete="off" spellcheck="false" maxlength="200" aria-label="${ph}">
    <button class="btn${on ? '' : ' primary'}" data-conn="${kind}" data-connact="save"${connBusy[kind] ? ' disabled' : ''}>${on ? tr('set.conn.test_replace') : tr('set.conn.test_save')}</button></div>
   ${connBusy[kind] ? `<p class="when">${tr('set.conn.testing')}</p>` : connMsg[kind] ? (connMsg[kind].plain ? `<p class="problem" role="alert">${esc(connMsg[kind].text)}</p>` : `<pre class="connout ${connMsg[kind].ok ? 'ok' : 'bad'}">${esc(connMsg[kind].text)}</pre>`) : ''}</section>`;
  const link = (url, text) => `<a href="${url}" target="_blank" rel="noopener">${text}</a>`;
  const mu = (c && c.mail_unproven) || [], muNames = mu.map(k => tr('set.conn.mail.lang.' + k)).join(', ');
  return `<div class="mcols">${only === 'apify' ? '' : row('gmail', tr('set.conn.gmail.title'), c && c.gmail,
      mu.length ? `<span data-mailunproven>${esc(tr('set.conn.mail.about', {langs: muNames}))}</span>` : '',
      tr('set.conn.gmail.ph'),
      tr('set.conn.gmail.help', {link: link('https://myaccount.google.com/apppasswords', tr('set.conn.google'))}))}
   ${only === 'gmail' ? '' : row('apify', tr('set.conn.apify.title'), c && c.apify,
      tr('set.conn.apify.about'),
      tr('set.conn.apify.ph'),
      tr('set.conn.apify.help', {link: link('https://console.apify.com/settings/integrations', tr('set.conn.apify.console'))}))}</div>`;
}
document.addEventListener('click', e => {
  if (e.target.closest('[data-schedlog]') && window.JF_CTL) {      // read only: the end of state\scheduled_search.log
    if (schedLog !== null) { schedLog = null; render(); return; }
    window.JF_CTL.post('/api/schedlog').then(r => { schedLog = r.text || ''; render();
      const p = document.getElementById('schedlog'); if (p) p.scrollTop = p.scrollHeight; }).catch(() => {});
    return;
  }
  const sc = e.target.closest('[data-schedclean]');
  if (sc && window.JF_CTL) {      // remove this install's own Windows entry from an earlier version (never the owner's task: refused in jf/schedule.py)
    schedBusy = true; schedMsg = ''; render();
    window.JF_CTL.post('/api/schedule/cleanup', {}).then(r => { schedBusy = false; schedMsg = r.ok ? tc('cleanup_done') : (r.text || ''); if (r.schedule) window.JF_SCHEDULE = r.schedule; if (r.timer) window.JF_TIMER = r.timer; render(); })
      .catch(() => { schedBusy = false; schedMsg = tc('no_answer'); render(); });
    return;
  }
  const sb = e.target.closest('[data-sched]');
  if (sb && window.JF_CTL) {
    const on = sb.dataset.sched === 'on', box = document.querySelector('[data-schedtimes]');
    const times = box ? box.value.split(/[^0-9:]+/).filter(Boolean).map(x => x.length === 4 && x[1] === ':' ? '0' + x : x) : undefined;
    schedBusy = true; schedMsg = ''; render();
    window.JF_CTL.post('/api/schedule', {on: on, times}).then(r => { schedBusy = false; schedMsg = r.ok ? '' : (r.text || ''); if (r.timer) window.JF_TIMER = r.timer; render(); })
      .catch(() => { schedBusy = false; schedMsg = tc('no_answer'); render(); });
    return;
  }
  const cb = e.target.closest('[data-conn]');
  if (!cb || !window.JF_CTL) return;
  const kind = cb.dataset.conn, act = cb.dataset.connact, box = document.querySelector(`input[data-connkey="${kind}"]`);
  const key = act === 'save' && box ? box.value.trim() : '';
  const addrBox = kind === 'gmail' && act === 'save' ? document.querySelector('input[data-connaddr="gmail"]') : null, address = addrBox ? addrBox.value.trim() : '';
  if (box) box.value = '';                                         // the key leaves the page at once
  if (act === 'save' && !key) { connMsg[kind] = {ok: false, plain: true, text: kind === 'gmail' ? tr('set.conn.paste_gmail') : tr('set.conn.paste_apify')}; render(); return; }
  if (act === 'remove' && !confirm(tr('set.conn.confirm_gmail'))) return;
  connBusy[kind] = true; connMsg[kind] = null; render();
  window.JF_CTL.post('/api/connect/' + kind, {action: act, key: key, address: address}).then(r => {
    connBusy[kind] = false; connMsg[kind] = {ok: !!r.ok, text: r.text || r.error || ''};
    paidCardAfterKey(kind);          // a key saved, replaced or removed changes what the paid card says (AZ-S-G4)
    if (r.ok && kind === 'apify' && act === 'save') { svcAfterApifySave(); window.dispatchEvent(new CustomEvent('jf-paid-fixed', {detail: 'key'})); }
    if (r.ok && r.undo) toast(r.text, () => window.JF_CTL.post('/api/setup/connections/undo', {undo: r.undo}).then(() => (window.JF_CTL.status ? window.JF_CTL.status() : null)).then(s => { connMsg[kind] = null; if (s && s.conn) { window.JF_CONN = s.conn; window.JF_GMAIL_OFF = !s.conn.gmail; } render(); }), null, (r.undo_seconds || 10) * 1000);
    return window.JF_CTL.status ? window.JF_CTL.status().then(s => { if (s && s.conn) { window.JF_CONN = s.conn; window.JF_GMAIL_OFF = !s.conn.gmail; } }) : null;
  }).catch(() => { connBusy[kind] = false; connMsg[kind] = {ok: false, text: tr('set.lk.no_answer')}; }).then(() => render());
});
document.addEventListener('keydown', e => {      // Enter in a key box = Test and save
  if (e.key === 'Enter' && e.target.dataset && e.target.dataset.connkey) { e.preventDefault(); const b = document.querySelector(`[data-conn="${e.target.dataset.connkey}"][data-connact="save"]`); if (b) b.click(); }
}, true);
const plLabel = l => l.key.startsWith('area:') ? tr('set.pl.t.area', {name: l.name || l.key.slice(5), market: l.market || ''}) : (I18N.catalogue || {})['set.pl.t.' + l.key] ? tr('set.pl.t.' + l.key) : l.label;
const plist = l => `<details class="plist" data-plist="${esc(l.key)}"${profOpen.has(l.key) ? ' open' : ''}><summary><b>${esc(plLabel(l))}</b> <small class="when">(${l.items.length})</small></summary>
   <div class="words">${l.items.map(w => `<span class="chip">${esc(w)} <a data-pdel="${esc(l.key)}" data-w="${esc(w)}" title="${tr('set.remove')}">&times;</a></span>`).join(' ')}</div>
   <div class="words-add"><input data-padd="${esc(l.key)}" placeholder="${tr('set.pl.add_ph')}" maxlength="80"><button class="btn" data-paddbtn="${esc(l.key)}">${tr('set.add')}</button></div></details>`;
document.addEventListener('change', e => {      // R61-7: a word typed in an Add box and left with Tab is added too, not lost
  const i = e.target; if (i && i.dataset && i.dataset.padd && i.value.trim()) { const b = document.querySelector(`[data-paddbtn="${i.dataset.padd}"]`); if (b) b.click(); }
});
const profOpen = new Set();      // which word lists are open on the settings page (kept while you edit)
document.addEventListener('toggle', e => { const d = e.target; if (d.dataset && d.dataset.plist) { d.open ? profOpen.add(d.dataset.plist) : profOpen.delete(d.dataset.plist); } }, true);
const profSnap = () => JSON.stringify({lists: Object.fromEntries(prof.map(l => [l.key, l.items])), intl: profX.intl});
function profSave(snap) { const d = JSON.parse(snap); return window.JF_CTL.post('/api/profile/save', {lists: d.lists, intl: d.intl}); }
function profRestore(was) {      // Undo: put the lists back as they were and save them again
  const d = JSON.parse(was); prof.forEach(l => { if (d.lists[l.key]) l.items = d.lists[l.key].slice(); }); profX.intl = d.intl;
  profSave(was).then(() => { prof = null; render(); });
}
function profChanged(key, was) {      // V5-05: a change saves at once, with Undo (no Save button)
  profEdited = true; if (key) profOpen.add(key);
  if (key && (prof.find(l => l.key === key) || {}).everyday === false) profOpen.add('__adv');
  render();
  const inp = key && document.querySelector(`[data-padd="${key}"]`);     // stay in the box, so several words can be typed in a row
  if (inp) inp.focus();
  profSave(profSnap()).then(r => { if (r && r.error) toast(r.error, null); else toast(tr('set.lk.saved'), () => profRestore(was)); });
}
// ---- The job page (P5.2, S10 E23 + E15): #/job/<key> = the way back, the card, and Your evidence as its own open section. Rows, counts and Add it are the panel's own (fpRow); the
// words that are new here are in the catalogue (evidence.*, job.page.*).
const jp = {key: '', all: false};
const jpKeyOf = h => { const m = /^#\/job\/([^/?#]+)/.exec(h || location.hash); return m ? decodeURIComponent(m[1]) : ''; };
function jpOpen(key) {
  const hash = '#/job/' + encodeURIComponent(key);
  if (st.tab === 'saved' && location.hash === hash) return;
  navOpenHash(hash);
  st.tab = 'saved'; jp.key = key; jp.all = false; fpEnsure(key); render(); window.scrollTo(0, 0);
}
function jpLeave() { if (nav.stack.length) { goBack(); return; } st.tab = 'new'; jp.key = ''; location.hash = '#/decide'; render(); window.scrollTo(0, 0); }
function jpEvidenceHtml(j) {
  const s = fp.get(j.key), r = s && s.r, C = (r && r.copy) || {}, wrap = inner => `<section class="mpanel card evsec" id="evidence" data-key="${esc(j.key)}" aria-labelledby="ev-h">${inner}</section>`;
  if (!s || (!r && !s.failed)) return wrap(`<h3 id="ev-h" tabindex="-1">${esc(tr('evidence.title'))}</h3><p class="when" role="status">${esc(tr('evidence.loading'))}</p>`);
  if (!r || !r.ok) return wrap(`<h3 id="ev-h" tabindex="-1">${esc(tr('evidence.title'))}</h3><p class="problem">${esc((r && r.message) || '')}</p>`);
  if (!r.breakdown) return wrap(`<h3 id="ev-h" tabindex="-1">${esc(tr('evidence.title'))}</h3><p class="when">${esc(r.code === 'no_advert' ? tr('evidence.not_read') : tr('evidence.none_listed'))}</p>`);
  const b = r.breakdown, f = b.face, rows = b.groups.flatMap(g => g.rows).map((x, n) => [x, n]).sort((a, c) => (a[0].must === c[0].must ? a[1] - c[1] : a[0].must ? -1 : 1)).map(a => a[0]);
  const shown = jp.all ? rows : rows.slice(0, 3);
  let last = null, lis = '';
  for (const x of shown) { if (x.must !== last) { lis += `</ul><h4 class="when">${esc(x.must ? C.must : C.nice)}</h4><ul>`; last = x.must; } lis += fpRow(C, x, s); }
  const more = rows.length > shown.length ? `<p><button class="btn small" data-jpmore="1" aria-label="${esc(tr('evidence.more_label', {n: rows.length - shown.length}))}">${esc(tr('evidence.more', {n: rows.length - shown.length}))}</button></p>` : '';
  return wrap(`<h3 id="ev-h" tabindex="-1">${esc(tr('evidence.heading', {n: f.meets, total: f.total}))}</h3><p class="when">${esc(C.estimate || '')}</p>${lis ? lis.replace('</ul>', '') + '</ul>' : ''}${more}
    ${b.not_counted ? `<p class="when">${esc(fpFmt(C.notcounted, {n: b.not_counted}))}</p>` : ''}<p><a href="#/experience">${esc(tr('evidence.add_other'))}</a></p>`);
}
function jobPageHtml() {
  const key = jpKeyOf(), j = (D.jobs || []).find(x => x.key === key);
  const back = `<p><a href="#/decide" data-jpback="1">${esc(tr('job.page.back'))}</a></p>`;
  if (!j) return `<div class="jobpage">${back}<p class="when">${esc(tr('job.page.gone'))}</p></div>`;
  if (jp.key !== key) { jp.key = key; jp.all = false; }
  sel = key; fpEnsure(key);
  return `<div class="jobpage">${back}${card(j)}${jpEvidenceHtml(j)}</div>`;
}
document.addEventListener('click', e => {
  const o = e.target.closest('[data-jpopen]'); if (o) { e.preventDefault(); jpOpen(o.dataset.jpopen); return; }
  if (e.target.closest('[data-jpback]')) { e.preventDefault(); jpLeave(); return; }
  if (e.target.closest('[data-jpmore]')) { jp.all = true; render(); }
});
addEventListener('hashchange', () => { const k = jpKeyOf(); if (k && (st.tab !== 'saved' || jp.key !== k)) { jp.key = k; jp.all = false; st.tab = 'saved'; fpEnsure(k); render(); window.scrollTo(0, 0); } });
const SCH = {title: o => tr('set.rem.sch.title', o), on_line: o => tr('set.rem.sch.on_line', o), off_line: o => tr('set.rem.sch.off_line', o), times_label: o => tr('set.rem.sch.times_label', o), switch_on: o => tr('set.rem.sch.switch_on', o), switch_off: o => tr('set.rem.sch.switch_off', o), no_answer: o => tr('set.rem.sch.no_answer', o), cleanup_line: o => tr('set.rem.sch.cleanup_line', o), cleanup_button: o => tr('set.rem.sch.cleanup_button', o), cleanup_done: o => tr('set.rem.sch.cleanup_done', o)};
const tcFill = (s, o) => String(s).replace(/\{(\w+)\}/g, (_, n) => (o && o[n] != null ? o[n] : ''));
const tc = (k, o) => { const s = SCH[k] ? SCH[k](o) : ''; return s.startsWith('set.rem.sch.') ? tcFill(((window.JF_TIMER || {}).copy || {})[k] || '', o) : s; };   // the card's words are the language's (set.rem.sch.*); the status's own deck (packs/timer_copy.json) is the fallback and still words the question line
// ---- Recruiters tab: every firm with its links, in three groups. 'Checked today' (for the firms you look at yourself)
// is kept with your marks, so it travels with them (marks.json).
function recruitersHtml() {
  const R = D.recruiters || [];
  const a = (u, t, tip) => u ? `<a class="btn" href="${esc(u)}" target="_blank" rel="noopener"${tip ? ` title="${esc(tip)}"` : ''}>${t}</a>` : '';
  const ago = d => { if (!d) return tr('rec.never'); const n = Math.round((Date.now() - new Date(d + 'T12:00:00')) / 864e5); return n <= 0 ? tr('rec.today') : n === 1 ? tr('rec.yesterday') : tr('rec.days_ago', {n}); };
  const known = r => (r.known || []).length ? `<div class="rknown">${ICON.people}${esc(tr('rec.you_know'))} ${r.known.map(p => p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.name)}</a>` : esc(p.name)).join(', ')}</div>` : '';
  // one card per firm, all the same height (Stitch v3): the firm and its city, what it brought or when you last looked,
  // what it does, its longer note folded behind "Notes", the people you know, the main action, then the four links
  // a firm's counts open the jobs behind them (the same list as Statistics' numbers: openDrill)
  const firmBtn = (r, n, word, sp) => n ? `<button class="cellact" data-drill="${esc(JSON.stringify(Object.assign({firm: r.name}, sp)))}" title="${esc(n === 1 ? tr('rec.show_one') : tr('rec.show_many', {n}))}"><b>${n}</b> ${word}</button>` : `<b>${n}</b> ${word}`;
  const card = r => {
    const chk = (marks['rec:' + r.name] || {}).checked, today_ = chk && ago(chk) === 'today';
    const stale = chk && !today_ && (Date.now() - new Date(chk)) > 7 * 864e5;
    const stats = r.group === 'auto'
      ? `<div class="rstat">${r.error ? `<span style="color:var(--red)">${esc(tr('rec.read_failed', {error: r.error}))}</span>` :
          `${esc(tr('rec.listed', {n: r.listed ?? 0}))} · ${firmBtn(r, r.kept, tr('rec.kept'), {title: tr('rec.kept_from', {name: r.name})})} · ${firmBtn(r, r.matches, r.matches === 1 ? tr('rec.match_one') : tr('rec.match_many'), {title: tr('rec.relevant_from', {name: r.name}), rel: 1})}`}</div>`
      : r.group === 'manual' ? `<div class="rstat">${esc(tr('rec.checked_by'))} <b class="${stale ? 'old' : chk ? 'ok' : 'never'}">${ago(chk)}${today_ ? ' ✓' : ''}</b></div>` : '';
    const main = r.group === 'manual'
      ? `<button class="btn ${today_ ? 'on' : 'primary'} rmain" data-reccheck="${esc(r.name)}" title="${esc(tr('rec.mark_tip'))}">${esc(today_ ? tr('rec.checked_today') : tr('rec.mark_checked'))}</button>`
      : r.group === 'auto' && r.kept ? `<button class="btn rmain" data-recjobs="${esc(r.name)}" title="${esc(tr('rec.show_jobs_tip'))}">${esc(tr('rec.show_jobs', {n: r.kept}))}</button>` : '';
    return `<div class="rcard"><div class="rhead"><b>${esc(r.name)}</b> <span class="chip">${esc(r.market)}</span></div>
      ${stats}<div class="rspec">${esc(r.specialism)}</div>
      ${r.note ? `<details class="rnotes"><summary>${esc(tr('rec.notes'))}</summary><p>${esc(r.note)}</p></details>` : ''}${known(r)}
      <div class="rfoot"><input class="rmynote" data-recnote="${esc(r.name)}" maxlength="200" placeholder="${esc(tr('rec.note_ph'))}" value="${esc((marks['rec:' + r.name] || {}).note || '')}" title="${esc(tr('rec.note_tip'))}">${main}<div class="rlinks">${a(r.vacancies, esc(tr('rec.vacancies')), tr('rec.vac_tip'))}${a(r.website, esc(tr('rec.website')))}
       ${a(r.people, esc(tr('rec.people')), tr('rec.people_tip'))}
       <button class="btn" data-intro="${esc(r.name)}" title="${esc(tr('rec.intro_tip'))}">${esc((r.known || []).length ? tr('rec.intro_to', {name: firstName(r.known[0].name)}) : tr('rec.intro'))}</button></div></div>
      ${draftBox('rec:' + r.name)}</div>`;
  };
  // the firms you check yourself: the longest since you looked first (never checked at the very top) - your weekly round
  const lastCheck = r => (marks['rec:' + r.name] || {}).checked || '';
  const byCheck = (x, y) => lastCheck(x).localeCompare(lastCheck(y)) || x.market.localeCompare(y.market) || x.name.localeCompare(y.name);
  const byMatches = (x, y) => (y.matches || 0) - (x.matches || 0) || x.market.localeCompare(y.market) || x.name.localeCompare(y.name);
  // inside each group, one heading per city: London, then Stockholm (the owner, 16 Nov 2026), then any other place
  const cities = xs => [...new Set(xs.map(r => r.market).sort())].filter(c => xs.some(r => r.market === c));
  const grp = (g, icon, title, text) => { const xs = R.filter(r => r.group === g).sort(g === 'manual' ? byCheck : byMatches);
    return xs.length ? `<section class="rgroup"><div class="shead"><h3>${icon}${title} (${xs.length})</h3></div><p class="when">${text}</p>
    ${cities(xs).map(c => { const ys = xs.filter(r => r.market === c);
      return `<h4 class="grp rcity">${esc(c)} · ${ys.length}</h4><div class="rgrid">${ys.map(card).join('')}</div>`; }).join('')}</section>` : ''; };
  return `<section class="mine recs">
   ${employersWatchHtml()}
   ${grp('manual', ICON.people, esc(tr('rec.g_manual')), esc(tr('rec.g_manual_t')))}
   ${grp('auto', ICON.done, esc(tr('rec.g_auto')), esc(tr('rec.g_auto_t')))}
   ${grp('contact', ICON.search, esc(tr('rec.g_contact')), esc(tr('rec.g_contact_t')))}
   ${addFirmHtml()}
   ${rcHtml()}</section>`;
}
// ---- Add a firm (W62, S16 E4; jf/recruiters_api.py): paste a firm's vacancy page, see what Job Finder can do with it, then say yes. Nothing is saved before that.
const rf = {open: false, text: '', busy: false, res: null, msg: '', name: '', place: ''};
const rfPost = (route, body) => window.JF_CTL.post('/api/recruiters/' + route, body || {});
const rfReset = () => Object.assign(rf, {open: false, text: '', res: null, msg: '', name: '', place: ''});
function addFirmHtml() {
  if (!window.JF_CTL) return '<p class="when">' + esc(tr('rec.af.no_ctl')) + '</p>';
  if (!rf.open) return '<p><button class="btn' + ((D.recruiters || []).length ? '' : ' primary') + '" id="rf-open">' + esc(tr('rec.af.open')) + '</button></p>';
  const r = rf.res;
  return `<section class="mpanel" id="rf-card"><div class="shead"><h3>${ICON.people}${esc(tr('rec.af.open'))}</h3></div>
   <p class="when">${esc(tr('rec.af.hint'))}</p>
   <p><label for="rf-text">${esc(tr('rec.af.open'))}</label> <input type="text" id="rf-text" class="repto" style="display:block;width:100%;max-width:36em;margin:.25em 0 .5em" maxlength="300" value="${esc(rf.text)}">
    ${r ? '' : '<button class="btn primary" id="rf-check"' + (rf.busy ? ' disabled' : '') + '>' + esc(tr('rec.af.check')) + '</button>'} <button class="btn" id="rf-close">${esc(tr('rec.af.cancel'))}</button></p>
   ${rf.busy && !r ? '<p class="when" role="status">' + esc(tr('rec.af.checking')) + '</p>' : rf.msg ? `<p class="problem" role="alert">${esc(rf.msg)}</p>` : ''}
   ${r ? `<p class="when" role="status">${esc(r.line)}</p>${(r.titles || []).length ? `<ul class="when">${r.titles.map(t => `<li>${esc(t)}</li>`).join('')}</ul>` : ''}
     <p><label for="rf-name">${esc(tr('rec.af.name'))}</label> <input type="text" id="rf-name" class="repto" maxlength="80" value="${esc(rf.name)}">
     <label for="rf-place">${esc(tr('rec.af.place'))}</label> <input type="text" id="rf-place" class="repto" maxlength="60" value="${esc(rf.place)}"></p>
     <button class="btn primary" id="rf-add"${rf.busy ? ' disabled' : ''}>${esc(tr('rec.af.add'))}</button> <button class="btn" id="rf-another">${esc(tr('rec.af.another'))}</button>` : ''}</section>`;
}
document.addEventListener('input', e => { if (e.target.id === 'rf-text') rf.text = e.target.value; else if (e.target.id === 'rf-name') rf.name = e.target.value; else if (e.target.id === 'rf-place') rf.place = e.target.value; });
document.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.id === 'rf-text') { e.preventDefault(); document.getElementById('rf-check')?.click(); } });
document.addEventListener('click', e => {
  if (!window.JF_CTL) return;
  const g = sel => e.target.closest(sel);
  if (g('#rf-open')) { rf.open = true; render(); setTimeout(() => document.getElementById('rf-text')?.focus(), 0); return; }
  if (g('#rf-close')) { rfReset(); render(); return; }
  if (g('#rf-another')) { Object.assign(rf, {res: null, msg: '', name: '', place: ''}); render(); return; }
  if (g('#rf-check')) {
    if (rf.busy) return; rf.busy = true; rf.msg = ''; render();
    rfPost('check', {text: rf.text}).then(r => { if (!r || !r.ok) rf.msg = (r && r.message) || tr('rec.af.check_fail'); else { rf.res = r; rf.name = r.name || ''; } })
      .catch(err => { jfWarn('checking a firm page', err); rf.msg = tr('rec.af.check_fail'); }).finally(() => { rf.busy = false; render(); });
    return;
  }
  if (g('#rf-add') && rf.res) {
    if (rf.busy) return; rf.busy = true; render();
    rfPost('add', {text: rf.text, name: rf.name, place: rf.place}).then(r => {
      if (!r || !r.ok) { rf.msg = (r && r.message) || tr('rec.af.add_fail'); return; }
      const u = r.undo, f = r.firm.name, where = r.group === 'auto' ? tr('rec.af.where_auto') : tr('rec.af.where_weekly');
      rfReset();
      toast(tr('rec.af.added', {name: f, where: where}), () => rfPost(u.route, u).then(() => window.JF_CTL.post('/api/run', {action: 'redraw'})).catch(err => jfWarn('undoing the added firm', err)));
      window.JF_CTL.post('/api/run', {action: 'redraw'}).catch(err => jfWarn('redrawing after a firm was added', err));      // the page reloads with the firm when this ends
    }).catch(err => { jfWarn('adding a firm', err); rf.msg = tr('rec.af.add_fail'); }).finally(() => { rf.busy = false; render(); });
    return;
  }
});
// ---- Recruiters you know (RECRUITER-01 R2): the recruiters among your own LinkedIn contacts, picked by words you can see and change, each with a date to follow up on.
// The counts and the list come from one function (jf/tracker/recruiter_pick.summary); everything stays on this PC; nothing is sent to anyone.
const rcs = {s: null, loading: false, again: false, failed: false, dates: {}, q: '', found: [], showOut: false, busy: false, seq: 0, timer: 0};
const rcPost = (route, body) => window.JF_CTL.post('/api/setup/tracker/' + route, Object.assign({today: ymd(new Date())}, body || {}));
const rcWeek = () => ymd(new Date(Date.now() + 7 * 864e5));
function rcLoad(force) {
  if (!window.JF_CTL || (rcs.s && !force)) return;
  if (rcs.loading) { if (force) rcs.again = true; return; }
  rcs.loading = true;
  rcPost('recruiter_people').then(r => { if (!r || !r.ok) throw new Error('no list'); rcs.s = r; rcs.failed = false; })
    .catch(err => { jfWarn('reading your recruiter contacts', err); rcs.failed = true; })
    .finally(() => { rcs.loading = false; if (rcs.again) { rcs.again = false; rcLoad(true); return; } if (st.tab === 'recruiters') render(); });
}
function rcHtml() {
  if (!window.JF_CTL) return `<section class="mpanel">${networkHtml()}</section>`;
  if (!rcs.s) { if (!rcs.failed) rcLoad(); return `<section class="mpanel"><h3>${ICON.people}${esc(tr('rec.rp.title'))}</h3><p class="when" role="status">${esc(rcs.failed ? tr('rec.rp.fail') : tr('rec.rp.loading'))}</p></section>`; }
  const s = rcs.s, c = s.counts;
  if (!s.file) return `<section class="mpanel">${networkHtml()}</section>`;
  const link = p => p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.name)}</a>` : esc(p.name);
  const row = p => {
    const d = rcs.dates[p.key] || p.follow || rcWeek();
    return `<tr><td>${link(p)}</td><td class="when">${esc(p.position)}</td><td>${esc(p.company)}</td>
     <td>${p.follow ? `<span class="chip good">${esc(tr('rec.rp.due', {date: p.follow}))}</span> ` : ''}<input type="date" value="${esc(d)}" data-rpdate="${esc(p.key)}" aria-label="${esc(tr('rec.rp.follow_on'))}">
       <button class="btn small" data-rp="follow" data-rpkey="${esc(p.key)}">${esc(p.follow ? tr('rec.rp.change') : tr('rec.rp.remind'))}</button></td>
     <td><button class="btn small ghost" data-rp="not" data-rpkey="${esc(p.key)}">${esc(tr('rec.rp.not'))}</button></td></tr>`;
  };
  const langs = s.languages.map(l => `<p class="when"><b>${esc(l.name)}</b>${l.verified ? '' : ` <span class="chip">${esc(tr('rec.rp.to_check'))}</span>`}: ${esc(l.words.join(', '))}</p>`).join('');
  const own = s.own_words.map(w => `<span class="chip">${esc(w)} <a data-rp="wordrm" data-rpword="${esc(w)}" title="${esc(tr('rec.rp.word_remove'))}">&times;</a></span>`).join(' ');
  return `<section class="mpanel" id="rp-card"><div class="shead"><h3>${ICON.people}${esc(tr('rec.rp.title'))}</h3></div>
   <p role="status"><b>${esc(tr('rec.rp.line', {r: c.recruiters, n: c.total, f: c.firms}))}</b> <span class="when">${esc(tr('rec.rp.from', {file: s.file}))}</span></p>
   <p class="when">${esc(tr('rec.rp.rule'))} ${esc(tr('rec.rp.rule2'))}</p>
   <details><summary class="when">${esc(tr('rec.rp.words'))}</summary>${langs}
     <p class="when">${esc(tr('rec.rp.own'))} ${own}</p>
     <p><label for="rp-word">${esc(tr('rec.rp.word_ph'))}</label> <input type="text" id="rp-word" maxlength="40"> <button class="btn small" data-rp="wordadd">${esc(tr('rec.rp.word_add'))}</button></p></details>
   ${s.recruiters.length ? `<table class="act"><tr><th>${esc(tr('rec.rp.col_name'))}</th><th>${esc(tr('rec.rp.col_position'))}</th><th>${esc(tr('rec.rp.col_firm'))}</th><th>${esc(tr('rec.rp.col_follow'))}</th><th></th></tr>${s.recruiters.map(row).join('')}</table>
     ${s.more ? `<p class="when">${esc(tr('rec.rp.more', {n: s.more}))}</p>` : ''}` : `<p class="when">${esc(tr('rec.rp.none'))}</p>`}
   <p><label for="rp-q">${esc(tr('rec.rp.find'))}</label> <input type="text" id="rp-q" maxlength="60" value="${esc(rcs.q)}" placeholder="${esc(tr('rec.rp.find_ph'))}"></p>
   ${rcs.found.length ? `<ul>${rcs.found.map(p => `<li>${esc(p.name)} <span class="when">${esc(p.position)} · ${esc(p.company)}</span> <button class="btn small" data-rp="is" data-rpkey="${esc(p.key)}">${esc(tr('rec.rp.is'))}</button></li>`).join('')}</ul>` : ''}
   ${s.not_recruiters.length ? `<details${rcs.showOut ? ' open' : ''} id="rp-out"><summary class="when">${esc(tr('rec.rp.out', {n: c.said_no}))}</summary><ul>${s.not_recruiters.map(p =>
     `<li>${esc(p.name)} <span class="when">${esc(p.position)}</span> <button class="btn small" data-rp="back" data-rpkey="${esc(p.key)}">${esc(tr('rec.rp.putback'))}</button></li>`).join('')}</ul>${c.said_no > s.not_recruiters.length ? `<p class="when">${esc(tr('rec.rp.more', {n: c.said_no - s.not_recruiters.length}))}</p>` : ''}</details>` : ''}</section>`;
}
document.addEventListener('input', e => {
  if (e.target.dataset && e.target.dataset.rpdate) rcs.dates[e.target.dataset.rpdate] = e.target.value;
  else if (e.target.id === 'rp-q') {
    rcs.q = e.target.value;
    if (rcs.q.trim().length < 2) { clearTimeout(rcs.timer); rcs.seq++; rcs.found = []; render(); const q = document.getElementById('rp-q'); if (q) { q.focus(); q.setSelectionRange(q.value.length, q.value.length); } return; }
    clearTimeout(rcs.timer); const my = ++rcs.seq;
    rcs.timer = setTimeout(() => rcPost('recruiter_search', {q: rcs.q}).then(r => { if (my !== rcs.seq) return; rcs.found = (r && r.people) || []; render(); const q = document.getElementById('rp-q'); if (q) { q.focus(); q.setSelectionRange(q.value.length, q.value.length); } })
      .catch(err => jfWarn('searching your contacts', err)), 300);
  }
});
document.addEventListener('toggle', e => { if (e.target.id === 'rp-out') rcs.showOut = e.target.open; }, true);
document.addEventListener('click', e => {
  const b = e.target.closest('[data-rp]'); if (!b || !window.JF_CTL || rcs.busy) return;
  const act = b.dataset.rp, key = b.dataset.rpkey, who = () => ((rcs.s.recruiters.concat(rcs.s.not_recruiters, rcs.found)).find(p => p.key === key) || {}).name || '';
  const done = () => { clearTimeout(rcs.timer); rcs.seq++; rcs.found = []; rcs.q = ''; if (typeof fbLoad === 'function') fbLoad(true); rcLoad(true); };
  const fail = err => { jfWarn('recruiter contacts', err); toast(tr('rec.rp.fail'), null); };
  const run = p => { rcs.busy = true; return p.catch(fail).finally(() => { rcs.busy = false; }); };
  if (act === 'follow') {
    const name = who(), date = rcs.dates[key] || (rcs.s.recruiters.find(p => p.key === key) || {}).follow || rcWeek();
    run(rcPost('recruiter_follow', {key, follow_up_on: date, text: tr('rec.rp.text', {who: name})}).then(r => {
      if (!r || !r.ok) { toast((r && r.message) || tr('rec.rp.fail'), null); return; }
      const u = r.undo; delete rcs.dates[key];
      toast(tr('rec.rp.saved', {who: name, date}), () => rcPost('recruiter_undo', {undo: u}).then(done).catch(fail)); done();
    }));
  } else if (act === 'not' || act === 'is' || act === 'back') {
    const choice = act === 'not' ? 'no' : act === 'is' ? 'yes' : '', name = who();
    run(rcPost('recruiter_choice', {key, choice}).then(r => {
      if (!r || !r.ok) { toast((r && r.message) || tr('rec.rp.fail'), null); return; }
      const was = r.was; toast(choice === 'no' ? tr('rec.rp.out_msg', {who: name}) : tr('rec.rp.in_msg', {who: name}), () => rcPost('recruiter_choice', {key, choice: was}).then(done).catch(fail)); done();
    }));
  } else if (act === 'wordadd') {
    const box = document.getElementById('rp-word'), word = box ? box.value.trim() : ''; if (!word) return;
    run(rcPost('recruiter_word', {word}).then(r => {
      if (!r || !r.ok) { toast((r && r.message) || tr('rec.rp.fail'), null); return; }
      if (r.added) toast(tr('rec.rp.word_msg', {word: r.word}), () => rcPost('recruiter_word', {word: r.word, remove: true}).then(done).catch(fail)); done();
    }));
  } else if (act === 'wordrm') {
    const word = b.dataset.rpword;
    run(rcPost('recruiter_word', {word, remove: true}).then(() => { toast(tr('rec.rp.word_gone', {word}), () => rcPost('recruiter_word', {word}).then(done).catch(fail)); done(); }));
  }
});
// ---- Employers to watch (S25; jf/employers_api.py): paste a careers page, see what Job Finder can read there, watch it. Every word that is a
// verdict about a page (the reason, the plain refusal) comes from the route; the page only lays it out. First section of Employers and recruiters.
const emp = {s: null, loading: false, failed: false, text: '', found: null, msg: '', busy: false, ticked: new Set()};
const empPost = (route, body) => window.JF_CTL.post('/api/employers/' + route, body || {});
function empLoad() {
  if (emp.loading) return; emp.loading = true;
  empPost('state').then(r => { if (!r || !r.ok) throw new Error((r && r.message) || 'no list'); emp.s = r; emp.failed = false; })
    .catch(err => { jfWarn('reading the employers you watch', err); emp.failed = true; })
    .finally(() => { emp.loading = false; if (st.tab === 'recruiters') render(); });
}
// one action: call the route, say what it answered, offer its Undo, read the list again
function empAct(route, body, say) {
  if (emp.busy) return; emp.busy = true;
  empPost(route, body).then(r => {
    if (!r || r.ok === false) { emp.msg = (r && r.message) || tr('emp.cannot'); return; }
    emp.msg = ''; const u = r.undo;
    toast(say ? say(r) : tr('emp.done'), u ? () => empPost(u.route, u).then(() => { emp.s = null; render(); }).catch(err => jfWarn('undoing an employers change', err)) : null);
    emp.s = null; emp.found = null; emp.text = ''; emp.ticked.clear();
  }).catch(err => { jfWarn('changing the employers you watch', err); emp.msg = tr('emp.cannot'); })
    .finally(() => { emp.busy = false; render(); });
}
const empShow = n => String(n || '').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/([A-Z]{2,})([A-Z][a-z])/g, '$1 $2');       // R61-17: VusionGroupSA is shown as Vusion Group SA (display only; the stored name is not changed)
function employersWatchHtml() {
  if (!window.JF_CTL) return '';
  if (emp.s === null) { empLoad(); return `<section class="mpanel" id="emp-card"><h3>${tr('emp.title')}</h3><p class="when">${emp.failed ? tr('emp.read_failed') : tr('emp.reading')}</p>${emp.failed ? `<button class="btn" data-empretry="1">${tr('emp.try_again')}</button>` : ''}</section>`; }
  const S = emp.s, f = emp.found, hm = iso => iso ? new Date(iso).toLocaleString(I18N.language || 'en-GB', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'}) : '';
  const status = e => e.cooldown_until ? tr('emp.st_wait', {when: hm(e.cooldown_until)}) : e.found ? tr('emp.st_found') : e.active === false ? tr('emp.st_paused') : tr('emp.st_watching');
  const row = e => `<tr><td><b>${esc(empShow(e.name))}</b></td><td>${esc(e.platform === 'page' ? tr('emp.platform_page') : e.platform ? e.platform.charAt(0).toUpperCase() + e.platform.slice(1) : '')}</td><td>${e.checked_at ? esc(tr('emp.last_checked', {when: hm(e.checked_at)})) : tr('emp.not_checked')}</td><td>${esc(status(e))}</td>
    <td class="mbtns"><button class="btn small" data-emppause="${esc(e.id)}" data-active="${e.active === false ? '' : '1'}"${e.found ? ' data-found="1"' : ''}>${e.found ? tr('emp.watch_it') : e.active === false ? tr('emp.resume') : tr('emp.pause')}</button>
     <button class="btn small" data-empstop="${esc(e.id)}" data-name="${esc(e.name)}">${esc(e.found ? tr('rec.emp.forget') : tr('emp.stop'))}</button>${e.careers_url ? ` <a class="btn small" href="${esc(e.careers_url)}" target="_blank" rel="noopener">${tr('emp.open_page')}</a>` : ''}</td></tr>`;
  const found = !f ? '' : f.kind === 'platform' || f.kind === 'page'
      ? `<p class="when" role="status">${esc(f.name || '')} ${f.kind === 'platform' ? esc(tr('emp.looks_like', {platform: f.platform})) + ' ' : ''}${f.n ? tr('emp.open_now', {n: f.n}) : f.kind === 'platform' ? tr('emp.none_platform') : tr('emp.none_trial')}${(f.titles || []).length ? ': ' + f.titles.map(t => esc(t.title || t)).join(', ') : ''}.</p>
         <button class="btn primary" data-empwatch="1">${tr('emp.watch_it')}</button> <button class="btn" data-empnot="1">${tr('emp.not_this')}</button>`
    : f.kind === 'page_only' ? `<p class="when" role="status">${tr('emp.page_only', {reason: esc(f.reason || '')})}</p>
         <button class="btn primary" data-empwatch="1">${tr('emp.add_weekly')}</button> <button class="btn" data-empnot="1">${tr('emp.not_this')}</button>`
    : `<p class="when" role="status">${esc(f.kind === 'already' ? tr('emp.already', {name: f.name || tr('emp.this_employer')}) : f.kind === 'board' ? tr('emp.board')
        : f.kind === 'no_site' ? tr('emp.no_site', {site: f.site || tr('emp.that_site')}) : f.kind === 'name_only' ? tr('emp.name_only')
        : tr('emp.no_answer') + (f.why ? ' ' + f.why : ''))}</p><button class="btn" data-empnot="1">${tr('emp.paste_another')}</button>`;
  const sug = (S.suggestions || {}).shown || [];
  return `<section class="mpanel" id="emp-card"><div class="shead"><h3>${ICON.people}${tr('emp.title')}</h3></div>
   <p class="when">${tr('emp.intro')}</p>
   <p><label for="emp-text">${tr('emp.paste_label')}</label> <input type="text" id="emp-text" class="repto" style="display:block;width:100%;max-width:36em;margin:.25em 0 .5em" maxlength="300" value="${esc(emp.text)}">
    ${f ? '' : '<button class="btn primary" id="emp-detect"' + (emp.busy ? ' disabled' : '') + '>' + tr('emp.add') + '</button>'}</p>
   ${emp.busy && emp.looking ? `<p class="when" role="status">${tr('emp.looking')}</p>` : emp.msg ? `<p class="problem" role="alert">${esc(emp.msg)}</p>` : ''}${found}
   ${(S.watched || []).length ? `<p class="when" id="emp-total">${(() => { const c = {n: S.watched.length, w: S.watched.filter(e => e.active !== false).length, p: S.watched.filter(e => e.active === false && !e.found).length}; return S.watched.length === 1 ? tr('emp.total_one', c) : tr('emp.total', c); })()}${S.watched.some(e => e.found) ? tr('emp.total_found', {n: S.watched.filter(e => e.found).length}) : ''}.</p><table class="act"><tr><th>${tr('emp.col_employer')}</th><th>${tr('emp.col_platform')}</th><th>${tr('emp.col_checked')}</th><th>${tr('emp.col_status')}</th><th></th></tr>${S.watched.map(row).join('')}</table>`
     : `<p class="when">${tr('emp.empty')}</p>`}
   ${sug.length ? `<h4>${tr('emp.sug_title')}</h4><p class="when">${tr('emp.sug_help')}</p>
     ${sug.map(s => `<label class="pswitch"><input type="checkbox" data-emptick="${esc(s.id)}"${emp.ticked.has(s.id) ? ' checked' : ''}> ${esc(s.name)} <span class="when">${esc(s.why || '')}</span></label>`).join('')}
     ${S.suggestions.more ? `<p class="when">${tr('emp.more', {n: S.suggestions.more})}</p>` : ''}<button class="btn" data-emptickgo="1"${emp.ticked.size ? '' : ' disabled'}>${tr('emp.watch_ticked')}</button>${emp.ticked.size ? '' : `<span class="when why-off">${esc(tr('emp.tick_first'))}</span>`}` : ''}
   ${(S.weekly || []).length ? `<h4>${tr('emp.weekly_title')}</h4><p class="when">${tr('emp.weekly_help')}</p>
     <table class="act">${S.weekly.map(e => `<tr><td><b>${esc(e.name)}</b></td><td>${e.checked_at ? esc(tr('emp.checked_you', {when: hm(e.checked_at)})) : tr('emp.not_checked')}</td>
      <td class="mbtns">${e.careers_url ? `<a class="btn small" href="${esc(e.careers_url)}" target="_blank" rel="noopener">${tr('emp.open_page')}</a> ` : ''}<button class="btn small" data-empmark="${esc(e.id)}" data-name="${esc(e.name)}">${tr('emp.mark_today')}</button></td></tr>`).join('')}</table>` : ''}</section>`;
}
document.addEventListener('input', e => { if (e.target.id === 'emp-text') emp.text = e.target.value; });
document.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.id === 'emp-text') { e.preventDefault(); document.getElementById('emp-detect')?.click(); } });
document.addEventListener('change', e => { const t = e.target.closest ? e.target.closest('[data-emptick]') : null; if (t) { if (t.checked) emp.ticked.add(t.dataset.emptick); else emp.ticked.delete(t.dataset.emptick); render(); } });
document.addEventListener('click', e => {
  if (!window.JF_CTL) return;
  const g = sel => e.target.closest(sel);
  if (g('[data-empretry]')) { emp.failed = false; emp.s = null; render(); return; }
  if (g('#emp-detect')) {
    if (!emp.text.trim() || emp.busy) return; emp.busy = true; emp.looking = true; emp.msg = ''; render();
    empPost('detect', {text: emp.text}).then(r => { emp.msg = ''; if (!r || !r.ok) emp.msg = (r && r.message) || tr('emp.no_answer'); else emp.found = r.result; })
      .catch(err => { jfWarn('looking at an employer page', err); emp.msg = tr('emp.no_answer'); }).finally(() => { emp.busy = false; emp.looking = false; render(); });
    return;
  }
  if (g('[data-empnot]')) { emp.found = null; emp.text = ''; render(); return; }
  if (g('[data-empwatch]') && emp.found) { const n = emp.found.name; empAct('watch', {result: emp.found}, () => tr('emp.t_watching', {name: n})); return; }
  const pz = g('[data-emppause]');
  if (pz) { const on = pz.dataset.active === '1'; empAct(on ? 'pause' : 'resume', {id: pz.dataset.emppause}, r => (pz.dataset.found ? tr('emp.t_watching', {name: (r.employer || {}).name || ''}) : on ? tr('emp.t_paused', {name: (r.employer || {}).name || ''}) : tr('emp.t_resumed', {name: (r.employer || {}).name || ''}))); return; }
  const sp = g('[data-empstop]');
  if (sp) { const n = sp.dataset.name; empAct('stop', {id: sp.dataset.empstop}, () => tr('emp.t_stopped', {name: n})); return; }
  const mk = g('[data-empmark]');
  if (mk) { const n = mk.dataset.name; empAct('mark_checked', {id: mk.dataset.empmark}, () => tr('emp.t_marked', {name: n})); return; }
  if (g('[data-emptickgo]') && emp.ticked.size) { const ids = [...emp.ticked]; empAct('tick', {ids}, r => tr('emp.t_ticked', {n: (r.added || []).length})); return; }
});
function networkHtml() {
  const N = D.network || {};
  if (!N.total) return `<h3>${tr('net.title')}</h3><p class="when">${tr('net.not_set_up')} ${tr('net.not_set_up2')}</p><div>${XS.data ? xInfo() : (xLoad(), '')}</div>`;
  const firms = N.recruiters || [];
  const link = p => p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.name)}</a>` : esc(p.name);
  return `<h3>${tr('net.title_n', {people: firms.reduce((s, f) => s + f.people.length, 0), firms: firms.length})}</h3>
   <p class="when">${tr('net.from', {file: esc(N.file), n: N.total.toLocaleString(I18N.language || 'en-GB')})} ${tr('net.from2')}</p>
   ${firms.length ? `<table class="act"><tr><th>${tr('net.col_firm')}</th><th>${tr('net.col_people')}</th></tr>${firms.slice(0, 60).map(f => `<tr><td>${esc(f.firm)}${f.in_directory ? ` <span class="chip good">${tr('net.in_list')}</span>` : ''}</td>
     <td>${f.people.slice(0, 6).map(p => `${link(p)} <span class="when">${esc(p.position)}</span>`).join('<br>')}${f.people.length > 6 ? `<br><span class="when">${tr('net.and_more', {n: f.people.length - 6})}</span>` : ''}</td></tr>`).join('')}</table>`
     : `<p class="when">${tr('net.none')}</p>`}`;
}
function wordsHtml() {
  const live = !!window.JF_CTL;
  const n = w => D.jobs.filter(j => wordRx(w).test(j.title || '')).length;
  return `<h3 id="words">${ICON.reject}${tr('set.w.title')}</h3>
  <p class="when">${tr('set.w.hint')}</p>
  ${live ? `<label for="w-new">${esc(tr('set.w.placeholder'))}</label><div class="words-add"><input id="w-new" maxlength="60"><button class="btn primary" id="w-add">${tr('set.add')}</button></div>`
         : `<p class="when">${tr('set.offline_change')}</p>`}
  <div class="words">${myWords.length ? myWords.map(w => `<span class="chip bad">${esc(w)} <small>${tr('set.w.now', {n: n(w)})}</small>${live ? ` <a data-unword="${esc(w)}" title="${tr('set.remove')}">&times;</a>` : ''}</span>`).join(' ') : `<span class="when">${tr('set.w.none')}</span>`}</div>`;
}
function saveWords(list) {
  return window.JF_CTL.words(list).then(r => { myWords = r.words || list; render(); });
}
const ruleState = {};                   // learned rules you switched off or on during this visit
function learnedHtml() {
  const L = D.learned || {}, rules = L.rules || [];
  const kinds = {title: tr('set.rule.kind_title'), employer: tr('set.rule.kind_employer'), industry: tr('set.rule.kind_industry'), 'title+': tr('set.rule.kind_keep'),
    junior: tr('set.rule.kind_junior'), pay: tr('set.rule.kind_pay')};
  // LEARN1: 'Too junior' lowers jobs below your level; 'Pay too low' changes no score (adverts carry no pay to compare) and proposes a pay floor
  const effect = r => r.kind === 'title+' ? tr('set.rule.up_to') : r.kind === 'employer' ? (r.explicit ? '-10' : '-6') : r.kind === 'industry' || r.kind === 'junior' ? '-4'
    : r.kind === 'pay' ? (r.suggest === 'pay_floor' ? tr('set.rule.pay_suggest') : tr('set.rule.pay_none')) : tr('set.rule.range');
  const isOff = r => (r.kind + '|' + r.value) in ruleState ? ruleState[r.kind + '|' + r.value] : !!r.off;   // your switch this visit wins
  const btn = r => window.JF_CTL ? `<a class="btn ghost" data-rule="${esc(r.value)}" data-kind="${esc(r.kind)}" data-off="${isOff(r) ? '0' : '1'}">${isOff(r) ? tr('set.rule.switch_on') : tr('set.rule.switch_off')}</a>` : '';
  return `<h3>${ICON.done}${tr('set.rule.title')}</h3>
  <p class="when">${tr('set.rule.from_counts', {rejected: L.rejected || 0, kept: L.kept || 0})}${(lastRunMs => (n => n ? ' ' + tr('set.rule.rejected_since', {n}) : '')(Object.values(marks).filter(m => m.rejected && (m.t || 0) > lastRunMs).length))(Date.parse(((D.search_log || []).filter(r => !r.trial).slice(-1)[0] || {}).when || '') || 0)}</p>
  ${rules.length ? `<table class="act rules"><tr><th>${tr('set.rule.th_rule')}</th><th>${tr('set.rule.th_from')}</th><th>${tr('set.rule.th_effect')}</th><th>${tr('set.rule.th_examples')}</th><th></th></tr>${rules.map(r =>
    `<tr><td class="${isOff(r) ? 'off' : ''}">${esc(kinds[r.kind] || r.kind)}${r.kind === 'junior' || r.kind === 'pay' ? '' : `: <b>${esc(r.value)}</b>`}${isOff(r) ? ' ' + tr('set.rule.off') : ''}</td><td>${r.rejected ? tr('set.rule.n_rejected', {n: r.rejected}) : tr('set.rule.n_kept', {n: r.kept})}</td>
     <td>${effect(r)}</td><td>${esc((r.examples || []).slice(0, 2).join('; '))}</td><td>${btn(r)}</td></tr>`).join('')}</table>`
    : `<p class="when">${tr('set.nothing_yet')}</p>`}`;
}
function activityCsv() {
  const q = csvCell;
  const cols = ['status', 'stage', 'applied', 'follow_up', 'note', 'reason', 'opened', 'opens', 'changed', 'title', 'employer', 'city', 'area', 'score', 'category', 'url'];
  const head = [tr('csv.status'), tr('csv.stage'), tr('csv.applied'), tr('csv.follow_up'), tr('csv.note'), tr('csv.reason'), tr('csv.opened'), tr('csv.opens'), tr('csv.changed'), tr('csv.title'), tr('csv.employer'), tr('csv.city'), tr('csv.area'), tr('csv.score'), tr('csv.category'), tr('csv.link')];
  const runs = (D.search_log || []).filter(r => !r.trial);
  const lines = [head.map(q).join(',')].concat(activity().map(r => cols.map(c => q(r[c])).join(',')));
  lines.push('', q(tr('csv.searches_run')) + ',' + runs.length, q(tr('csv.searches')) + ',' + q(tr('csv.when')) + ',' + q(tr('csv.adverts_read')) + ',' + q(tr('csv.matches')) + ',' + q(tr('csv.first_found')));
  runs.forEach((r, i) => lines.push([i + 1, q(r.when), r.read, r.matches, r.first_found].join(',')));
  const blob = new Blob(['﻿' + lines.join('\r\n')], {type: 'text/csv'});
  const el = document.createElement('a');
  el.href = URL.createObjectURL(blob); el.download = `job-search-report-${localDay(new Date())}.csv`;
  document.body.appendChild(el); el.click(); el.remove();
  setTimeout(() => URL.revokeObjectURL(el.href), 2000);
  toast(tr('csv.saved'), null);
}

// Needs review in two groups, the ones worth your time first. Title-only jobs have their own list (Title only), so the
// third group they used to make here can no longer occur (removed 16 Nov 2026).
const REVIEW_GROUPS = {get 0() { return tr('dash.review.group0'); }, get 1() { return tr('dash.review.group1'); }};
const reviewGroup = j => /only the country/.test(j.review_reason || '') ? 1 : 0;
// New matches by level (workflow stage 2, the owner: "Excellent and Good first; the rest behind Show N more"). Each heading
// has its count and 'Not now for all' / 'Reject all' (one Undo). Potential is folded while there is an Excellent or
// Good match to look at; within a group the chosen sort applies.
const LEVELS = [[LVL.excellent], [LVL.good], [LVL.potential]];
const showMore = new Set();          // levels opened with 'Show N more'
const levelKeys = lvl => D.jobs.filter(j => tabOf(j) === 'new' && passes(j) && (LEVELS.some(l => l[0] === lvl) ? j.category === lvl : !LEVELS.some(l => l[0] === j.category))).map(j => j.key);
function levelGroups(list, byEmployer) {
  const lvlWord = c => c === LVL.excellent ? tr('dash.lvl.excellent') : c === LVL.good ? tr('dash.lvl.good') : c === LVL.potential ? tr('dash.lvl.potential') : tr('dash.lvl.other');
  const groups = LEVELS.concat([['', '']]).map(([c]) => [c, lvlWord(c), list.filter(j => c ? j.category === c : !LEVELS.some(x => x[0] === j.category))]).filter(g => g[2].length);
  const fold = groups.some(g => g[0] && g[0] !== LVL.potential);
  return groups.map(([c, l, g]) => {
    const folded = c === LVL.potential && fold && !showMore.has(c);
    const undecided = g.filter(j => tabOf(j) === 'new').length;     // a card you just acted on stays, dimmed
    const btns = undecided ? `<button class="btn small" data-grp="reviewed" data-lvl="${esc(c)}" title="${tr('dash.lvl.not_now_all_tip', {n: undecided})}">${ICON.done}${tr('dash.lvl.not_now_all', {n: undecided})}</button>`
      + `<button class="btn small danger" data-grp="rejected" data-lvl="${esc(c)}" title="${tr('dash.lvl.reject_all_tip', {n: undecided})}">${ICON.reject}${tr('dash.lvl.reject_all', {n: undecided})}</button>` : '';
    const refold = c === LVL.potential && fold && showMore.has(c) ? `<a data-fold="${esc(c)}">${tr('dash.lvl.fold_again')}</a>` : '';
    return `<div class="lvlhead"><h4 class="grp">${l} · ${g.length}</h4><span class="lvlbtns">${refold}${btns}</span></div>`
      + (folded ? `<button class="btn ghost showmore" data-showmore="${esc(c)}">${tr('dash.lvl.show_more', {n: g.length, level: l.toLowerCase()})}</button>`
        : st.sort === 'employer' ? byEmployer(g, 'h5') : g.map(card).join(''));
  }).join('');
}
// ---- the five tabs (workflow stage 1; named as actions in version 3). Keys 1-5 open them in this order.
// The three daily steps are numbered; Recruiters is a weekly round, set apart; Settings sits on the right.
const mainTabs = () => [{id: 'new', label: tr('vocab.decide'), step: 1}, {id: 'saved', label: tr('vocab.apply_tab'), step: 2}, {id: 'mine', label: tr('vocab.follow_up_tab'), step: 3},
  {id: 'recruiters', label: tr('vocab.recruiters_weekly')}, {id: 'profile', label: tr('vocab.settings')}];
const isGood = j => /^(Excellent|Good)/.test(j.category || '');   // the matches step 1 asks you to decide on
// S20 defect 3: the paid-search cost is shown only when paid searches are or were on, that is when a paid run was ever recorded (never "$0.00" for a person who never paid)
const paidSeen = () => (D.apify_runs || []).length > 0;
const isPotential = j => tabOf(j) === 'new' && !isGood(j);       // U-27: the optional ones; the '+N optional' badge opens exactly these
// the ONE place the Decide numbers come from (walk W37, W39): the step-1 chip, the Next line and the sub-tabs all read this, so they cannot disagree.
// todo = what step 1 asks you to decide (Excellent and Good new jobs, and Needs review); potential matches are optional and are never in todo (S9.2).
const plural = (x, one, many) => `${x} ${x === 1 ? one : (many || one + 's')}`;
const jobsN = n => n === 1 ? tr('dash.n_job_one') : tr('dash.n_job_many', {n});
// N7-01/N7-02: the ONE place for the saved and decided numbers, with the job keys behind them. Statistics, Next and the Apply tab read this; 'saved' is what waits on Apply now, 'decided' is every job of any kind you saved, put aside, rejected or applied for
function markCounts(jobs) {
  const saved = [], decided = [], parts = {rejected: 0, aside: 0, saved: 0, applied: 0};
  for (const j of jobs) {
    const m = marks[j.key] || {};
    if (m.saved || m.applied || m.rejected || m.reviewed) { decided.push(j.key); parts[m.applied ? 'applied' : m.rejected ? 'rejected' : m.saved ? 'saved' : 'aside']++; }      // each decided job in exactly one part, in the order tabOf() uses, so the parts add up to 'decided'
    if (tabOf(j) === 'saved') saved.push(j.key);
  }
  return {saved, decided, parts};
}
// N7-01: the application numbers, one place: every application, those still live and those finished (rejected by the employer, declined, closed); the heading of Follow up, its status line and the chips read this
function appCounts(keys) {
  const all = keys.filter(k => (marks[k] || {}).applied), finished = all.filter(k => CLOSED_STAGE.test(stageOf(marks[k])));
  return {all, finished, live: all.filter(k => !finished.includes(k))};
}
function decideCounts(jobs) {
  let good = 0, fresh = 0, review = 0;
  for (const j of jobs) { const t = tabOf(j); if (t === 'new') { fresh++; if (isGood(j)) good++; } else if (t === 'review') review++; }
  return {good, review, fresh, potential: jobs.filter(isPotential).length, todo: good + review};
}
// the words of the first step on the Next line: the same number the chip shows, split into its two parts when there are two
const goodN = n => n === 1 ? tr('dash.n_good_one') : tr('dash.n_good_many', {n});
const decideWords = dc => dc.review ? tr('dash.decide.words_review', {jobs: jobsN(dc.todo), good: goodN(dc.good), n: dc.review}) : tr('dash.decide.words', {good: goodN(dc.good)});
const syncTipsSwitch = () => document.querySelectorAll('[data-tips-set]').forEach(b => b.setAttribute('aria-checked', String((b.dataset.tipsSet === 'off') === tipsOff())));
const tipsOff = () => (marks['pref:tips'] || {}).off === true;
// one line of guidance at the top of each step (version 3)
const GUIDE = {      // getters, so a language chosen later is read at once (R55-5)
  get new() { return tr('guide.new'); },
  get saved() { return tr('guide.saved'); },
  get mine() { return ''; },       // the status line (followStatusHtml) takes its place
  get apps() { return tr('guide.apps'); },
  get recruiters() { return tr('guide.recruiters'); }
};
// U-27: the list under the Decide chip holds the jobs to decide and the optional ones together, so it says how many of each (the two numbers add up to the list)
const newCountsLine = dc => ` <span class="when" id="newcounts">${dc.review ? tr('dash.decide.counts_review', {todo: dc.todo, good: dc.good, review: dc.review}) : tr('dash.decide.counts', {todo: dc.todo})} ${tr('dash.decide.pot', {n: dc.potential})}</span>`;      // N7-06: the step's number (the tab badge and the Next line), split into its two lists
// the line at the end of a step once its number is 0
function stepDone(id, numbers) {
  if (id === 'new') {      // N2: 'All good matches decided' only when you did decide some; and a Next that points at something (Apply, or Follow up with a number)
    if (D.search_down && !D.kept_from) return st.tab === 'new' ? '' : '<p class="when">' + (D.search_down_kind === 'sites' ? tr('dash.step.down_sites') : tr('dash.step.down')) + '.</p>';       // H1
    if (!D.jobs.length && !Object.keys(marks).length) return '';
    const decidedAny = Object.values(marks).some(m => m.saved || m.applied || m.rejected || m.reviewed), optional = D.jobs.some(j => tabOf(j) === 'new');
    const next = numbers.saved ? `<a data-tab="saved">${tr('dash.step.next_apply', {jobs: jobsN(numbers.saved)})}</a>` : numbers.mine ? `<a data-tab="mine">${tr('dash.step.next_follow', {n: numbers.mine})}</a>` : '';
    return `<p class="stepdone">✓ ${decidedAny ? tr('dash.step.decided') : tr('dash.step.none_to_decide')}${optional ? tr('dash.step.optional_above') : ''}.${next ? ' ' + tr('dash.step.next', {link: next}) : ''}</p>`;
  }
  // U-4: a tick means done, so it is drawn only when something was saved, applied or followed up before; an empty tab just says it is empty
  const everSaved = Object.values(marks).some(m => m.saved || m.applied), everApplied = Object.values(marks).some(m => m.applied);
  if (id === 'saved') return everSaved ? `<p class="stepdone">✓ ${tr('dash.step.all_applied', {link: '<a data-tab="mine">' + tr('dash.step.follow_link') + '</a>'})}</p>` : '<p class="when">' + tr('dash.step.nothing_saved') + '</p>';
  // J-M6: a tick means done: not while an interview is booked or a task is due (the head of the tab counts them too)
  const ivBooked = FB.board ? FB.board.columns.flatMap(c => c.items).filter(c => c.next_interview && String(c.next_interview.at).slice(0, 10).localeCompare(today) !== -1).length : 0, tasksDue = FB.tasks ? FB.tasks.count.due : 0;
  if (ivBooked || tasksDue) return '<p class="when">' + tr('dash.step.open_work', {interviews: ivBooked, tasks: tasksDue}) + '</p>';
  const scheduledN = Object.values(marks).filter(m => m.applied && m.follow_up && !CLOSED_STAGE.test(stageOf(m))).length;      // follow-ups set for a later day: not due, but not 'all followed up' either
  return everApplied ? (scheduledN ? '<p class="when">' + (scheduledN === 1 ? tr('dash.step.planned_one') : tr('dash.step.planned_many', {n: scheduledN})) + '</p>' : '<p class="stepdone">✓ ' + tr('dash.step.all_followed') + '</p>') : '<p class="when">' + tr('dash.step.nothing_follow') + '</p>';
}
// which of the five a list belongs to: Needs review and the other lists are part of New jobs, applied jobs of My job search
const mainTabOf = t => ({review: 'new', seen: 'new', titleonly: 'new', rejected: 'new', low: 'new', applied: 'mine', report: 'mine', drill: 'stats'})[t] || t;
const JUDGE_TABS = new Set(['new', 'review', 'seen', 'titleonly', 'rejected', 'low', 'drill']);   // where S, X and R act
// ---- Back (the owner, 18 Nov 2026: "we have a lot of back and forth navigation"). Every move to another tab, or from a number to the
// jobs behind it, first remembers where you were (the tab, the filters, the Statistics buttons and how far you had scrolled).
// The Back button at the left of the tab bar - and the browser's own Back button, Alt+Left or the mouse's back button, which use
// the same history - go back one step. Opened as a plain file (no history API) only the button works.
const nav = {stack: [], hist: true};
const TAB_NAME = {get new() { return tr('vocab.decide'); }, get review() { return tr('dash.tab.review'); }, get seen() { return tr('dash.tab.seen'); }, get titleonly() { return tr('dash.tab.titleonly'); }, get rejected() { return tr('dash.tab.rejected'); }, get low() { return tr('dash.tab.low'); },
  get saved() { return tr('dash.tab.apply'); }, get mine() { return tr('vocab.follow_up_tab'); }, get applied() { return tr('vocab.follow_up_tab'); }, get apps() { return tr('dash.tab.apps'); }, get recruiters() { return tr('vocab.recruiters'); }, get profile() { return tr('vocab.settings'); }, get stats() { return tr('vocab.statistics'); }, get health() { return tr('dash.tab.health'); }, get report() { return tr('dash.tab.reports'); }, get experience() { return tr('dash.tab.experience'); }, get drill() { return tr('dash.tab.the_list'); }};
let drill = null;       // {title, loc, grp, only, paid, rel, good, mark, since, until}: what the 'drill' list shows
function navSnap() { return {stab, st: Object.assign({}, st), f: Object.assign({}, statsF), drill: drill ? Object.assign({}, drill) : null, y: window.scrollY}; }
// N-B: Back is only for a page opened from another (a job page, the files check, an application, its preparation, a report, Made for jobs): the tabs and menu screens do not move a button in and out of the tab row
function onSubScreen() { return !!(st.tab === 'saved' && (jp.key || fc.key)) || ['application', 'prepare', 'report', 'made'].includes(st.tab); }
function backBtn() {
  const b = document.getElementById('backbtn'); if (!b) return;
  const top = nav.stack[nav.stack.length - 1];
  b.hidden = !top || st.tab === 'drill' || !onSubScreen();      // U-34: an opened list has its own Back in its heading: one Back control, not two; N-B: a top-level screen has no Back, only a page opened from one
  if (top) { const nm = top.drill && top.st.tab === 'drill' ? top.drill.title : TAB_NAME[top.st.tab] || tr('dash.tab.where'); b.title = tr('dash.back.tip', {where: nm}); b.querySelector('span').textContent = tr('dash.back.to', {where: nm.length > 28 ? nm.slice(0, 27) + '…' : nm}); }
}
// R57-6: a page's own Back link names the place the person came from (Apply, Statistics ...), not always Follow up; with nothing to go back to it keeps its own words.
function pgBackText(own) {
  const top = nav.stack[nav.stack.length - 1];
  return top && top.st && TAB_NAME[top.st.tab] ? tr('vocab.back_to', {screen: TAB_NAME[top.st.tab]}) : own;
}
document.addEventListener('click', e => {
  const a = e.target.closest ? e.target.closest('[data-pgback]') : null;
  if (!a || !nav.stack.length) return;          // nothing to go back to: the link's own data-tab takes over
  e.preventDefault(); e.stopPropagation(); goBack();
}, true);
// R117-3: save the actual card's screen before changing the address to Made.
document.addEventListener('click', e => {
  const a = e.target.closest ? e.target.closest('a[data-cv-made]') : null;
  if (!a || e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  if ((a.target && a.target !== '_self') || a.hasAttribute('download')) return;
  const hash = a.getAttribute('href');
  if (!hash || !hash.startsWith('#/experience/made?job=') || st.tab === 'made' || hash === location.hash) return;
  e.preventDefault(); navOpenHash(hash);
  mdParse(); MS.r = null; st.tab = 'made'; render(); window.scrollTo(0, 0);
}, true);
function navPush() {          // call BEFORE changing the tab or the drill
  navSeq++;
  nav.stack.push(navSnap());
  if (nav.stack.length > 60) nav.stack.shift();
  try { history.pushState({jf: nav.stack.length}, ''); } catch (e) { nav.hist = false; }
  navLen = history.length;
  backBtn();
}
// Use the entry just created by navPush. Setting location.hash alone inserts
// a second, unmarked entry which the Back handler cannot restore.
function navOpenHash(hash) {
  // A directly entered hash has no marker until a managed link leaves it.
  if (nav.hist && typeof history.state?.jf !== 'number') {
    try { history.replaceState({...history.state, jf: nav.stack.length}, ''); } catch (e) { nav.hist = false; }
  }
  navPush();
  if (nav.hist) {
    try { history.replaceState(history.state, '', hash); return; } catch (e) { nav.hist = false; }
  }
  location.hash = hash;
}
function navRestore(s) {
  for (const k of Object.keys(st)) delete st[k];
  if (s.stab) stab = s.stab;
  Object.assign(st, s.st); statsF = Object.assign({}, s.f); drill = s.drill;
  for (const [id, k] of [['f-area','area'],['f-quality','quality'],['f-intl','intl'],['f-age','age'],['f-basis','basis'],['f-source','source'],['f-role','role'],['f-sort','sort']]) {
    const el = document.getElementById(id); if (el) el.value = st[k] || (k === 'sort' ? 'score' : '');
  }
  const fq = document.getElementById('f-q'); if (fq) fq.value = st.q || '';
  if (s.tailor && !fcKeyOf()) fc.key = '';
  stay.clear(); render(); window.scrollTo(0, s.y || 0); backBtn();
  if (s.tailor) tailorReturn(s.tailor);
}
// U-34: an opened list has an address: #/stats/ and the list's spec (the plain object {title, firm, loc ...}) as JSON, URL-encoded
const drillHash = d => '#/stats/' + encodeURIComponent(JSON.stringify(d));
function drillFromHash(h) {
  if (!String(h).startsWith('#/stats/')) return null;
  try { const d = JSON.parse(decodeURIComponent(h.slice(8))); return d && typeof d === 'object' && !Array.isArray(d) && typeof d.title === 'string' ? d : null; } catch (e) { return null; }
}
function goBack() {
  if (!nav.stack.length) { if (st.tab === 'drill') { drill = null; st.tab = 'stats'; stay.clear(); render(); window.scrollTo(0, 0); } return; }   // opened from an address: Back goes to Statistics
  if (nav.hist && history.state && history.state.jf) history.back();       // popstate below restores it
  else navRestore(nav.stack.pop());
}
try { if (!history.state) history.replaceState({jf: 0}, ''); } catch (e) { jfWarn('marking the first history entry', e); }      // R114-2: the first entry carries step 0, so Back to it is told from a typed address
let navLen = history.length;      // N-A: a typed address makes a new history entry and also fires popstate (with no state): that is not a step Back, so it must not undo the stack
window.addEventListener('popstate', e => {
  const grew = history.length > navLen; navLen = history.length;
  if (grew || !e.state || typeof e.state.jf !== 'number') return;      // R114-2: an entry the page did not push (a typed address, however the browser counts its history) is not a step Back
  const target = (e.state && e.state.jf) || 0;
  if (target >= nav.stack.length) return;                                    // a step forward: nothing to restore
  let s = null; while (nav.stack.length > target) s = nav.stack.pop();
  if (s) navRestore(s);
});
// the jobs behind a number (Statistics): a list of every job that fits, whatever state it is in
const srcGroups = j => [...new Set((j.sources && j.sources.length ? j.sources.map(s => s.source) : [j.source]).map(srcGroup))];
// Which jobs you rejected make job `key` look like one to avoid (learned.json's rules, the same ones jf/learning.py applies): a rejected job
// that shares a switched-on title term, employer or industry rule with it, counting only the part its reason named.
function termIn(title, val) {
  const t = String(title || '').toLowerCase().replace(/\((m\/f\/d|f\/m\/d|m\/w\/d|all genders|remote|hybrid)\)/g, ' ');
  const toks = (t.match(/[\p{L}\p{N}][\p{L}\p{N}_+&.-]*/gu) || [])   // the same words as jf/matching/learning.py _tokens (LEARN1).filter(w => w.length > 2 && !/^\d+$/.test(w)).map(w => w.replace(/^[.-]+|[.-]+$/g, ''));
  return toks.includes(val) || toks.some((w, i) => i + 1 < toks.length && w + ' ' + toks[i + 1] === val);
}
function likeRules(j) {
  return ((D.learned || {}).rules || []).filter(r => !r.off && ['title', 'employer', 'industry'].includes(r.kind) && (r.kind === 'title' ? termIn(j.title, r.value)
    : r.kind === 'employer' ? String(j.employer || '').trim().toLowerCase() === r.value : (j.industry || '') === r.value));
}
function likeRejected(key, j) {
  const m = marks[j.key] || {}, me = D.jobs.find(x => x.key === key);
  if (!me || j.key === key || !m.rejected) return false;
  const reason = m.reason || '';
  return likeRules(me).some(r => r.kind === 'title' ? ['level', 'field'].includes(reason) && termIn(j.title, r.value)
    : r.kind === 'employer' ? reason === 'employer' && String(j.employer || '').trim().toLowerCase() === r.value
    : reason === 'industry' && (j.industry || '') === r.value);
}
function drillTest(s, j) {
  if (s.loc && s.loc !== 'Both' && j.market !== s.loc) return false;
  if (s.rel && !isRelevant(j)) return false;
  if (s.good && !'EG'.includes(j.category[0])) return false;
  if (s.search && j.carried) return false;                                // a number of the LAST SEARCH (Search details): a job you saved or applied for that is no longer in that search is carried into the list (line ~96), but was never part of the number
  if (s.visit && !sinceVisit.has(j.key)) return false;                    // not on the dashboard the last time you looked
  if (s.cat&& j.category !== s.cat) return false;
  if (s.area && j.area !== s.area) return false;
  if (s.intl && j.intl !== s.intl) return false;
  if (s.basis && j.basis !== s.basis) return false;
  if (s.grp && !srcGroups(j).includes(s.grp)) return false;
  if (s.only && srcGroups(j).length !== 1) return false;
  if (s.paid && !((j.sources || []).length && j.sources.every(x => /LinkedIn search \(Apify\)/.test(x.source)))) return false;
  if (s.nodate && jobDay(j)) return false;                                // relevant jobs with no publish date
  if (!inDateWindow(jobDay(j), s.since, s.until)) return false;
  if (s.keys && !s.keys.includes(j.key)) return false;                    // the applications behind a number in Your results by CV and angle
  if (s.stage && !((marks[j.key] || {}).applied && stageOf(marks[j.key]) === s.stage)) return false;   // an application at this stage
  if (s.firm && !((j.sources || []).some(x => x.source === 'Recruiter: ' + s.firm) || String(j.source || '').startsWith('Recruiter: ' + s.firm))) return false;   // what one recruiter brought
  if (s.like && !likeRejected(s.like, j)) return false;                   // the rejected jobs a card's "Like jobs you rejected" refers to
  if (s.mark) {
    const m = marks[j.key] || {};
    if (s.mark === 'opened' ? !m.opened_at : s.mark === 'saved' ? !m.saved : s.mark === 'applied' ? !m.applied
      : s.mark === 'undecided' ? (m.saved || m.applied || m.rejected || m.reviewed)
      : s.mark === 'decided' ? !(m.saved || m.applied || m.rejected || m.reviewed)
      : s.mark === 'openedundecided' ? !m.opened_at || m.saved || m.applied || m.rejected || m.reviewed   // opened, nothing decided yet
      : s.mark === 'noreason' ? !(m.rejected && !m.reason) : false) return false;   // rejected with no Why? answer: learning cannot start from these
  }
  return true;
}
// 'Save it' on a job the search filtered out or an import the rules dropped: it goes on your Apply list, assessed at the next search
function saveFiltered(c) {
  const key = 'near:' + (c.url || (c.title + '|' + c.employer));
  const have = D.jobs.find(x => x.key === key);
  const j = have || Object.assign(snapshotJob(key, c.title, c.employer, c.source || ''), {location: c.location || '', area: c.area || '', market: '', url: c.url || '',
    advert: '', full: false, added: true, carried: true, category: 'Added by you', basis: 'Not yet assessed',
    summary: 'Saved by you from a list of jobs the search left out. Job Finder reads and scores it at the next search.'});
  if (!have) D.jobs.push(j);
  const m = marks[key] || (marks[key] = {});
  const before = JSON.stringify(m);
  m.saved = true; delete m.rejected; m.t = Date.now();
  m.job = Object.assign({}, j, {carried: false});
  m.info = {title: j.title, employer: j.employer, area: j.area, market: j.market, url: j.url, score: j.score, category: j.category, industry: j.industry};
  save(); updateBackup(); render();
  toast(`Saved to Apply: ${c.title}`, () => { marks[key] = JSON.parse(before); if (!Object.keys(marks[key]).length) delete marks[key]; save(); updateBackup(); render(); });
}
let drillAll = false;     // U-29: a list longer than 120 shows its first 120 and a button for all of it
function openDrill(spec) { navPush(); drillAll = false; drill = spec; st.tab = 'drill'; stay.clear(); render(); window.scrollTo(0, 0); }
function drillHtml() {
  if (!drill) return `<p class="when">${esc(tr('drill.nothing'))}</p>`;
  if (drill.mail) { document.getElementById('showing').textContent = ''; return mailHtml({kind: drill.mail, since: drill.since || '', title: drill.title}); }
  const list = sorted(D.jobs.concat(infoJobs()).filter(j => drillTest(drill, j))), CAP = drillAll ? Infinity : 120;
  document.getElementById('showing').textContent = '';
  return `<section class="mpanel"><div class="shead"><h3>${esc(drill.title)} (${list.length})</h3>
    <div class="mbtns"><button class="btn" data-back="1">${tr('nav.back_arrow')}</button></div></div>
   <p class="when">${esc(tr('drill.intro'))} ${list.length > CAP ? `${esc(tr('drill.first', {cap: CAP, n: list.length}))} <button class="linkbtn" data-drillall="1">${esc(tr('drill.show_all', {n: list.length}))}</button> ` : ''}${esc(tr('drill.outro'))}</p></section>`
    + (list.length ? list.slice(0, CAP).map(card).join('') : `<div class="empty"><b>${esc(tr('drill.empty_b'))}</b>${esc(tr('drill.empty'))}</div>`);
}
// ---- the report for Arbetsförmedlingen is due on one day each month (the owner: the 20th; changeable in Settings). It
// covers the day after the last report up to the day before this one (20 Oct - 19 Nov for 20 Nov).
const reportDay = () => Math.min(28, Math.max(1, +((marks['pref:report'] || {}).day) || 20));
function reportDue() {          // -> {due, from, to, days}: the next due date (today counts) and the period it covers
  const now = new Date(), d0 = new Date(now.getFullYear(), now.getMonth(), now.getDate()), day = reportDay();
  let due = new Date(d0.getFullYear(), d0.getMonth(), day);
  if (due < d0) due = new Date(d0.getFullYear(), d0.getMonth() + 1, day);
  const from = new Date(due.getFullYear(), due.getMonth() - 1, day), to = new Date(due.getFullYear(), due.getMonth(), day - 1);
  return {due: ymd(due), from: ymd(from), to: ymd(to), days: Math.round((due - d0) / 864e5)};
}
// ---- the Next line beside the title (version 3): the single next thing to do, with a button, in the order of the
// day - good matches, saved jobs to apply for, Needs review, follow-ups, job e-mails. Everything due or wrong is in the
// notification bell beside it (drawBell).
function drawNext() {
  const pl = (x, one, many) => `${x} ${x === 1 ? one : (many || one + 's')}`;
  const count = id => D.jobs.filter(j => tabOf(j) === id).length;
  const dc = decideCounts(D.jobs), good = dc.good, saved = markCounts(D.jobs).saved.length;
  const dueA = Object.values(marks).filter(m => m.applied && followDue(m)).length;
  const dueS = Object.values(marks).filter(m => !m.applied && followDue(m)).length;
  const mt = mailEvents().filter(mailTodoItem).length;
  const steps = [
    [dc.todo, decideWords(dc), good ? 'data-tab="new"' : 'data-tab="review"', tr('next.decide')],
    [saved, saved === 1 ? tr('next.apply_1') : tr('next.apply_n', {n: saved}), 'data-tab="saved"', tr('next.apply')],
    [dueA + dueS, dueA + dueS === 1 ? tr('next.followup_1') : tr('next.followup_n', {n: dueA + dueS}), dueA ? 'data-tab="mine" data-jumpto="mj-cards"' : 'data-tab="saved"', dueA ? tr('dash.step.follow_link') : tr('next.apply')],
    [mt, mt === 1 ? tr('next.mail_1') : tr('next.mail_n', {n: mt}), 'data-tab="mine" data-jumpto="mj-mail"', tr('dash.step.follow_link')]];
  const next = steps.find(s => s[0]);
  const other = dc.potential;      // new jobs that are not good matches: "all done" would hide them (walk W26)
  document.getElementById('next').innerHTML = next ? `<b>${tr('next.label')}</b> ${next[1]} <button class="btn small primary nextgo" ${next[2]}>${next[3]} &rarr;</button>`
    : other > 0 ? `<b>${tr('next.no_good')}</b> ${other === 1 ? tr('next.other_1') : tr('next.other_n', {n: other})} ${tr('next.decide')}. <button class="btn small nextgo" data-tab="new">${tr('next.decide')} &rarr;</button>`
    : `<b>${tr('next.all_done')}</b> ${window.JF_CTL ? `${tr('next.search')} <button class="btn small nextgo" data-runfree="1" title="${tr('next.search_free_tip')}">${tr('next.search_free')}</button>` : `${tr('next.search')} ${tr('next.run_jf')}`}`;
  drawBell();
}
// ---- the notification bell (the owner, 16 Nov 2026: "a dedicated notification indication, and you can take action from
// there"): everything that is due or wrong, one row each with its own button, so the Next line stays one step.
// The count is red while anything is due today or something is wrong, so a due follow-up is never hidden (audit B2).
// Health step 7: the bell's condition rows are Health's "Needs you" list (jf/health_conditions.py, /api/health/needs): one bell row
// per counted condition (never the internal-fault row), the same sentence, a button to Health. The bell has no failure rule of its own.
let needsList = null;          // null: not asked yet; the local re-check only (no network)
const needsArg = v => typeof v !== 'string' ? v : v.startsWith('hc.') ? tr(v)
  : /^\d{4}-\d\d-\d\dT/.test(v) ? new Date(v).toLocaleDateString(I18N.language || 'en-GB', {day: 'numeric', month: 'short'}) : v;
const needsText = r => tr(r.key, Object.fromEntries(Object.entries(r.args || {}).map(([k, v]) => [k, needsArg(v)])));
// Health step 8: the actions that work so far (jf/health_actions.py); the others come with their own part of the step.
// A failing source's row brings its own list (r.acts: a whole source can only be switched off); data-hwhat is its search log key.
// Part 3: the other rows the conditions raise today. A button that only takes the person somewhere is a plain tab link (NEEDS_NAV);
// the rows not raised yet (AI, Gmail, paid searches) get their buttons with the step that gathers them.
const NEEDS_ACTS = {import_unreadable: ['show_file', 'remove_file'], source_failing: [], search_down: ['search_again'], alerts_misread: ['search_now'],
  no_search: ['search_now', 'timed_on'], backup_late: ['backup_now', 'choose_folder'], file_unreadable: ['restore'], disk_full: ['open_folder'],
  mail_silent: ['connect_mail'], paid_blocked: ['open_connections']};
const NEEDS_NAV = {timed_on: 'data-tab="profile" data-openstab="reminders" data-jumpto="sched"', choose_folder: 'data-tab="profile" data-openstab="data" data-jumpto="autobk"',
  restore: 'data-tab="profile" data-openstab="data" data-jumpto="restore"', connect_mail: 'data-tab="profile" data-openstab="connections" data-jumpto="pp-conn"',
  open_connections: 'data-tab="profile" data-openstab="sources"', review_recruiters: 'data-tab="recruiters"',
  review_employers: 'data-tab="recruiters" data-jumpto="emp-card"'};
const needsActs = r => (r.acts || NEEDS_ACTS[r.kind] || []).map(a => NEEDS_NAV[a] ? `<button class="btn small" ${NEEDS_NAV[a]}>${esc(tr('hc.act.' + a))}</button>`
  : `<button class="btn small" data-hact="${a}" data-hfile="${esc((r.args || {}).file || '')}"` +
  `${r.kind === 'source_failing' ? ` data-hwhat="${esc(r.id.slice('source_failing:'.length))}" data-hname="${esc((r.args || {}).name || '')}"` : ''}>${esc(tr('hc.act.' + a))}</button>`).join('');
// S52 E9: a backup or mail failure rings only after 3 in a row or 24 hours (jf/health_conditions.py repeated sets r.bell)
const needsBell = rows => (rows || []).filter(r => r.counted && r.bell !== false).map(r => ({text: esc(needsText(r)),
  acts: needsActs(r) + `<button class="btn small" data-tab="health">${tr('bell.details')}</button>`}));
function loadNeeds() {      // the old rows stay until the new ones arrive; a failed ask is not repeated by every drawBell, only when Health is read again
  if (!window.JF_CTL || loadNeeds.busy) return;
  loadNeeds.busy = true;
  window.JF_CTL.post('/api/health/needs', {}).then(r => { needsList = (r && r.rows) || []; loadNeeds.failed = false; drawBell(); if (st.tab === 'health') healthRedraw(); })
    .catch(() => { loadNeeds.failed = true; if (st.tab === 'health') healthRedraw(); }).finally(() => { loadNeeds.busy = false; });      // send() has already said so in red
}
function bellItems() {
  const items = [], sd = s => new Date(s + 'T12:00:00').toLocaleDateString(I18N.language || 'en-GB', {day: 'numeric', month: 'short'});
  const go = (attrs, label) => `<button class="btn small" ${attrs}>${label}</button>`;
  for (const [k, m] of Object.entries(marks)) {
    if (!followDue(m)) continue;
    const j = jobOfKey(k) || {};
    items.push({urgent: true, text: `<b>${tr('bell.followup')}</b> ${esc(sd(m.follow_up))}: ${esc(j.title || tr('bell.a_job'))}${j.employer ? tr('bell.at', {employer: esc(j.employer)}) : ''}${m.applied ? '' : tr('bell.saved_job')}`,
      acts: fuBtns(k) + go(m.applied ? 'data-tab="apps"' : 'data-tab="saved"', tr('bell.show'))});
  }
  // S32.9: the reports the person made (their own Remind me); the old single-agency row stays only while there is no report of the new kind
  for (const b of (RS.bell && RS.bell.rows) || []) items.push({urgent: b.urgent, text: `<b>${tr('bell.report')}</b> ${esc(b.text)}`, acts: go('data-tab="report"', tr('bell.open_report')) + go(`data-bellskip="${esc(b.id)}"`, esc(tr('report.skip.button'))) + go(`data-tab="report" data-bellday="${esc(b.id)}"`, esc(tr('report.skip.change_day')))});
  const r = reportDue();
  if (AFN && r.days <= 5 && !(RS.bell && RS.bell.reports)) items.push({urgent: r.days <= 1, text: `<b>${tr('bell.report_for', {who: esc(AFN)})}</b> ${r.days ? tr('bell.due_on', {d: esc(sd(r.due))}) : tr('bell.due_today')} (${esc(sd(r.from))} - ${esc(sd(r.to))})`,
    acts: go(`data-repdue="1" title="${esc(tr('bell.open_report_tip'))}"`, tr('bell.open_report'))});
  const mt = mailEvents().filter(mailTodoItem).length;
  if (mt) items.push({text: `<b>${mt === 1 ? tr('bell.mail_1') : tr('bell.mail_n', {n: mt})}</b> ${tr('bell.to_confirm')}`, acts: go('data-tab="mine" data-jumpto="mj-mail"', tr('bell.confirm'))});
  const recStale = (D.recruiters || []).filter(x => { if (x.group !== 'manual') return false; const c = (marks['rec:' + x.name] || {}).checked;
    return !c || (Date.now() - new Date(c + 'T12:00:00')) > 7 * 864e5; }).length;
  if (new Date().getDay() === 1 && recStale) items.push({text: `<b>${tr('bell.round')}</b>: ${recStale === 1 ? tr('bell.round_1') : tr('bell.round_n', {n: recStale})}`, acts: go('data-tab="recruiters"', tr('bell.recruiters'))});
  if (window.JF_GMAIL_OFF && D.mail_on) items.push({urgent: true, text: `<b>${tr('bell.gmail_off')}</b>: ${tr('bell.gmail_off_why')}`, acts: go('data-tab="profile" data-openstab="connections" data-jumpto="pp-conn"', tr('bell.connect'))});   // R61-2: only for a person who switched job e-mails on; the button lands on Connections
  if (needsList === null && document.querySelector('.wrap > .problem')) items.push({urgent: true, text: `<b>${tr('bell.last_problem')}</b>`, acts: go('data-tab="health"', tr('bell.details'))});      // Health step 13: the problems are on Health; Search details moved to Statistics
  if (needsList === null && !loadNeeds.failed) loadNeeds();
  items.push(...needsBell(needsList));      // Health step 7: the same rows as Health's "Needs you"
  return items;
}
// Health step 8: a row's buttons. Remove moves the file out of the import folder (never deleted) with Undo; the list is read again after each
document.addEventListener('click', e => {
  const b = e.target.closest('[data-hact]');
  if (!b || !window.JF_CTL) return;
  const act = b.dataset.hact, file = b.dataset.hfile, what = b.dataset.hwhat, name = b.dataset.hname || '', post = body => window.JF_CTL.post('/api/health/act', body);
  if (b.disabled) return;
  if (act === 'change_address') {        // part 2: one field under the row; Save reads the new address once, a bad one keeps the old
    const row = b.parentElement, open = row.querySelector('.hc-addr');
    if (open) { open.remove(); return; }
    row.insertAdjacentHTML('beforeend', `<span class="hc-addr"><input type="url" class="hc-addr-in" aria-label="${esc(tr('hc.addr_label', {name}))}"` +
      `> <button class="btn small" data-hact="save_address" data-hwhat="${esc(what)}" data-hname="${esc(name)}">${esc(tr('hc.addr_save'))}</button></span>`);
    row.querySelector('.hc-addr-in').focus();
    return;
  }
  if (act === 'search_now' || act === 'search_again') {      // part 3: the run bar's own Search button (it says when one is already running)
    const s = document.querySelector('#ctl [data-act="search"]');
    if (s && !s.disabled) s.click(); else toast(tr('hc.search_busy'), null);
    return;
  }
  if (act === 'backup_now') {           // part 3: the same backup as Settings > Your data; the row goes when the list is read again
    healthBackup(b, loadNeeds);
    return;
  }
  b.disabled = true;                     // a second click while the first runs sends nothing (it would hide the Undo)
  const undoSource = r => () => post({action: 'undo_source', undo: r.undo}).then(u => { if (!u || !u.ok) toast(tr('hc.undo_source_gone'), null); loadNeeds(); });
  const body = act === 'save_address' ? {action: 'change_address', what, address: (b.parentElement.querySelector('.hc-addr-in') || {}).value || ''}
    : what ? {action: act, what} : {action: act, file};
  if (act === 'save_address') toast(tr('hc.addr_reading', {name}), null);
  post(body).then(r => {
    if (what) {                          // the failing-source row
      b.disabled = false;
      if (!r || !r.ok) { toast(tr({still_failing: 'hc.still_failing', not_an_address: 'hc.addr_bad', cannot_read: 'hc.addr_cannot_read', already: 'hc.addr_already'}[r && r.code] || 'hc.source_gone', {name, other: (r && r.other) || ''}), null); loadNeeds(); return; }
      if (act === 'switch_off') toast(tr('hc.switched_off', {name}), undoSource(r));
      else if (act === 'try_again') toast(tr(r.listed === 1 ? 'hc.answered_one' : 'hc.answered', {name, n: r.listed}), null);
      else toast(tr(r.listed === 1 ? 'hc.addr_saved_one' : 'hc.addr_saved', {name, n: r.listed}), undoSource(r));
      if (act !== 'try_again') loadNeeds();
      return;
    }
    if (!r || !r.ok) { b.disabled = false; toast(tr(act === 'open_folder' ? 'hc.open_failed' : 'hc.act_failed'), null); loadNeeds(); return; }
    if (act === 'remove_file') {
      const row = b.closest('#imports li');
      if (row) { row.dataset.importRemoved = '1'; refreshImportActions(); }
      toast(tr('hc.removed', {file}), () => post({action: 'undo_remove', undo: r.undo}).then(u => {
        if (!u || !u.ok) toast(tr(u && u.code === 'exists' ? 'hc.undo_failed' : 'hc.undo_gone'), null);
        else if (row) { delete row.dataset.importRemoved; b.disabled = false; refreshImportActions(); }
        loadNeeds();
      }));
    }
    loadNeeds();
  }).catch(() => { b.disabled = false; });      // send() has already said so in red; after a success the redraw gives a fresh button
});
// ---- Statistics > Problems Job Finder noted (logging, second batch item 5): the newest entries of state\errors.log,
// read from the server when the page is served; looking at them clears the bell's count
const PROB_SEEN = 'jobfinder-problems-seen';
const probSeen = () => { try { return localStorage.getItem(PROB_SEEN) || ''; } catch (e) { return ''; } };
const newErrors = () => (window.JF_ERRORS24 || []).filter(t => t > probSeen()).length;
let problems = null;     // null: not read yet; [] read, none
function problemsHtml() {
  const head = `<section class="mpanel" id="st-problems"><div class="shead"><h3>${ICON.chart}${tr('prob.title')}</h3>
   <div class="mbtns">${window.JF_CTL ? `<button class="btn" id="probreload">${tr('prob.read_again')}</button>` : ''}</div></div>`;
  if (!window.JF_CTL) return head + `<p class="when">${tr('prob.open_jf')}</p></section>`;
  if (problems === null) { loadProblems(); return head + `<p class="when">${tr('prob.reading')}</p></section>`; }
  if (problems === false) return head + `<p class="when">${tr('prob.unreadable')}</p></section>`;
  // 18 Nov 2026 (the owner: every section needs an action): each problem can be dealt with where it is shown - try the site again,
  // stop watching it, copy the details to send to someone, or dismiss it. A problem the newest search no longer shows is
  // marked fixed. Dismissed problems are only hidden here (state\errors.log is kept).
  const gone = dismissedProblems(), when = s => new Date(s).toLocaleString(I18N.language || 'en-GB', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'});
  const shown = problems.map((p, i) => [p, i]).filter(([p]) => !gone.has(probId(p)));
  const paused = (pausedSites || []).map(s => `<span class="chip">${esc(s)} <button class="btn small" data-site-watch="${esc(s)}" title="${tr('prob.watch_again_tip')}">${tr('prob.watch_again')}</button></span>`).join(' ');
  const pausedLine = paused ? `<p class="when">${tr('prob.paused_line', {sites: paused})}</p>` : '';
  if (!shown.length) return head + `<p class="when">${tr('prob.nothing')}${gone.size ? ` <button class="btn small" data-prob-undismiss="1">${tr('prob.show_dismissed', {n: gone.size})}</button>` : ''}</p>${pausedLine}</section>`;
  const acts = (p, i) => {
    const copy = `<button class="btn small" data-prob-copy="${i}" title="${tr('prob.copy_tip')}">${tr('prob.copy')}</button>`;
    const dismiss = `<button class="btn small" data-prob-dismiss="${i}" title="${tr('prob.dismiss_tip')}">${tr('prob.dismiss')}</button>`;
    if (p.fixed) return `<span class="chip good" title="${esc(tr('prob.fixed_tip', {site: p.site}))}">${tr('prob.fixed')}</span> ${dismiss}`;
    if (p.paused) return `<span class="chip">${tr('prob.paused')}</span> ${copy} ${dismiss}`;
    if (p.site) return `<button class="btn small" data-site-retry="${esc(p.site)}" data-i="${i}" title="${esc(tr('prob.try_again_tip', {site: p.site}))}">${tr('prob.try_again')}</button>
      <button class="btn small" data-site-pause="${esc(p.site)}" title="${esc(tr('prob.stop_watching_tip', {site: p.site}))}">${tr('prob.stop_watching')}</button> ${copy} ${dismiss}`;
    return `${copy} ${dismiss}`;
  };
  return head + `<p class="when">${tr('prob.list_intro', {n: shown.length})} <b>${tr('prob.problem_b')}</b>: ${tr('prob.problem_def')}
   <b>${tr('prob.warning_b')}</b>: ${tr('prob.warning_def')}
   <button class="btn small" data-prob-dismiss-all="1" title="${tr('prob.dismiss_all_tip')}">${tr('prob.dismiss_all')}</button></p>${pausedLine}<div class="problist">`
    + probCapped(shown).map(([p, i]) => `<div class="probrow"><details class="prob${p.warning ? '' : ' err'}"><summary><span class="pwhen">${esc(when(p.at))}</span>
      <span class="pkind">${p.warning ? tr('prob.warning') : tr('prob.problem')}</span> ${esc(probWhere(p.where))}</summary><pre>${esc(p.text || tr('prob.no_detail'))}</pre></details>
      <div class="probacts">${acts(p, i)}<span class="probmsg" id="pm-${i}"></span></div></div>`).join('')
    + '</div>' + probMoreHtml(shown.length, shown.length) + '</section>';
}
const probId = p => p.at + '|' + p.where;
// E9-08: the heading of a problem says where it happened in words, never as an address ("dashboard server, POST /api/profile"); the full text with
// the address stays inside the opened problem and in Copy, for whoever has to look into it.
function probWhere(w) {
  w = String(w || '');
  if (w === 'automatic backup') return tr('prob.where.auto_backup');
  if (/^dashboard server\b/.test(w)) return tr('prob.where.page');
  const plain = w.replace(/https?:\/\/\S+|\/api\/\S*/g, '').replace(/\b(?:GET|POST|PUT|DELETE)\b\s*/g, '').replace(/\s+,/g, ',').replace(/\s+/g, ' ').replace(/[ ,]+$/, '').trim();
  return plain || tr('prob.where.page');
}
// E9-10: a long list of problems is drawn in pieces: the newest PROB_CAP rows, then "Show N more" (the whole list stays one press away).
const PROB_CAP = 20;
let probAll = false;
const probCapped = shown => probAll ? shown : shown.slice(0, PROB_CAP);
const probMoreHtml = (n, shown) => shown > PROB_CAP && !probAll ? `<p class="when"><button class="btn small" data-prob-more="1">${esc(tr('prob.show_more', {n: shown - PROB_CAP}))}</button></p>` : '';
// Health step 10: the log in For support is grouped: entries of the same place with the same words (a time written inside the words is ignored) are one row,
// "9 times, last 17 Nov 22:04". Each group keeps every entry's index, so Dismiss hides them all; the newest entry is the one shown and copied.
const probKey = p => (p.warning ? 'w' : 'p') + '|' + String(p.where || '') + '|' + String(p.text || '').replace(/\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d)?(\.\d+)?/g, '').replace(/\s+/g, ' ').trim();      // the whole text, not its first line: a traceback's first line is the same for every fault
function probGroups(shown) {
  const by = new Map();
  for (const [p, i] of shown) { const k = probKey(p), g = by.get(k); if (!g) by.set(k, {p, i, idx: [i], n: 1}); else { g.idx.push(i); g.n++; if (p.at > g.p.at) { g.p = p; g.i = i; } } }
  return [...by.values()].sort((a, b) => (a.p.at < b.p.at ? 1 : a.p.at > b.p.at ? -1 : 0));
}
let dismissedIds = new Set();        // kept on the server (state/health.json), so another browser shows the same
const dismissedProblems = () => dismissedIds;
function dismissProblems(ids, undo) {
  if (undo) dismissedIds = new Set(); else ids.forEach(x => dismissedIds.add(x));
  redrawProblems();
  drawBell();
  if (window.JF_CTL) window.JF_CTL.post('/api/health/dismiss', undo ? {undo: true} : {ids}).catch(() => {});      // send() has already said so in red
}
function redrawProblems() {         // the same list is drawn on Statistics (st-problems) and on the Health page (hl-problems)
  const a = document.getElementById('st-problems'); if (a) a.outerHTML = problemsHtml();
  const b = document.getElementById('hl-problems'); if (b) { const active = document.activeElement; b.outerHTML = healthProblemsHtml(); restoreHealthFocus(active); }
}
let pausedSites = [];
function loadProblems() {
  if (!window.JF_CTL || loadProblems.busy) return;
  loadProblems.busy = true;
  loadNeeds.failed = false; loadNeeds();       // Health step 7: opening Health or Read again also re-reads the bell's conditions
  window.JF_CTL.post('/api/problems', {}).then(r => {
    problems = (r && r.entries) || [];
    pausedSites = (r && r.paused) || [];
    testRows = (r && r.test_rows) || [];
    dismissedIds = new Set((r && r.dismissed) || []);
    if (r && r.last_check && !hcheck.res) { hcheck.res = r.last_check; hcheck.at = hwhen(new Date(r.last_check.at)); healthRedraw(); }
    const newest = problems.filter(p => !p.warning).map(p => p.at).sort().pop();
    if (newest && newest > probSeen()) { try { localStorage.setItem(PROB_SEEN, newest); } catch (e) { jfWarn('noting the problems seen in browser storage', e); } }
    drawBell();
    redrawProblems();
    healthFocusApply();
  }).catch(() => {         // send() has already said so in red
    problems = false;
    redrawProblems();
  }).finally(() => { loadProblems.busy = false; });
}
function drawBell() {
  if (!RS.bellAsked) RS.bellAsked = reportBellRefresh(drawBell);      // the reports due ask once, then the bell is drawn again
  const items = bellItems(), n = document.getElementById('belln'), p = document.getElementById('bellpanel');
  n.textContent = items.length || '';
  n.className = items.some(i => i.urgent) ? 'urgent' : '';
  document.getElementById('bell').title = items.length ? (items.length === 1 ? tr('bell.title_1') : tr('bell.title_n', {n: items.length})) : tr('bell.title_none');
  p.innerHTML = `<div class="bellhead">${tr('bell.head')}</div>` + (items.length
    ? items.map(i => `<div class="bellrow${i.urgent ? ' urgent' : ''}"><span class="belltext">${i.text}</span><span class="bellacts">${i.acts}</span></div>`).join('')
    : `<p class="when">${tr('bell.none')}</p>`);
}
// ---- Company websites (the owner, 18 Nov 2026): how many jobs have the employer's website, how many employers wait, whether LinkedIn paused the
// lookups, and 'Look up now' (up to 12 employers, 8 seconds apart - the pace LinkedIn tolerates - refused while a search runs).
function companiesHtml(embedded = false) {
  const c = D.company_sites || {}, nEmp = n => n === 1 ? tr('co.employers_1') : tr('co.employers_n', {n}), nJobs = n => n === 1 ? tr('co.jobs_1') : tr('co.jobs_n', {n});
  const hm = iso => iso ? new Date(iso).toLocaleString(I18N.language || 'en-GB', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'}) : '';
  const last = c.last && c.last.when ? tr('co.last', {when: hm(c.last.when), employers: nEmp(c.last.looked || 0), sites: c.last.found === 1 ? tr('co.sites_1') : tr('co.sites_n', {n: c.last.found || 0}), failed: c.last.failed ? tr('co.failed', {n: c.last.failed}) : '', blocked: c.last.blocked ? tr('co.blocked') : ''}) : tr('co.no_lookup');
  const state = !c.enabled ? tr('co.unavailable')
    : c.switched_on === false ? tr('co.switched_off')
    : c.linkedin_on === false ? tr('co.linkedin_off')
    : c.blocked_until ? tr('co.blocked_until', {when: hm(c.blocked_until)})
    : c.waiting ? tr('co.waiting', {employers: nEmp(c.waiting), n: Math.min(c.waiting, c.per_run || 12)}) : tr('co.none_waiting');
  const can = window.JF_CTL && c.enabled && c.switched_on !== false && c.linkedin_on !== false;        // never held back: it is the owner's button (a search running is the only thing that stops it)
  return `<section class="mpanel" id="st-companies"><div class="shead">${embedded ? '' : `<h3>${ICON.chart}${tr('co.title')}</h3>`}
   <div class="mbtns">${window.JF_CTL ? `<button class="btn" id="co-lookup"${can ? '' : ' disabled'} title="${esc(tr('co.look_up_tip', {n: c.per_run || 12}))}">${tr('co.look_up')}</button>
     <label class="pswitch"><input type="checkbox" id="co-switch"${c.switched_on === false ? '' : ' checked'}> ${tr('co.switch')}</label>${can ? '' : `<span class="when why">${tr('co.look_up_off')}</span>`}` : ''}</div></div>
   <p class="when"><b>${tr('co.have', {have: c.have || 0, jobs: nJobs(c.jobs || 0)})}</b> ${tr('co.show_site')} ${esc(state)} <span id="co-msg"></span></p>
   <p class="when">${esc(last)} ${tr('co.slow', {min: Math.round((c.per_run || 12) * 20 / 60), n: c.per_run || 12})} ${window.JF_CTL ? '' : tr('co.open_bat')}</p></section>`;
}
// the advert's own lines, one per bullet (R42-5); a job kept before the lines existed shows its old paragraph
const advertLines = (lines, text) => (lines || []).length ? '<ul class="advlines">' + lines.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul>' : '<p>' + esc(text) + '</p>';
// Statistics is the numbers; the problems and the search details are on the Health page, one link away (the owner, 26 Nov 2026; S20 section 3.6)
const healthLinkHtml = () => `<section class="mpanel" id="st-health-link"><p class="when">${tr('stats.health_link')} <button class="btn small" type="button" data-tab="health">${tr('stats.health_open')}</button></p></section>`;
const statsHtml = () => mine(null) + healthLinkHtml();      // N-E: Company websites moved to Settings > Places and sources
// ---- Health check (S52, #/health): the problems Job Finder noted, Check everything with its result, and the advanced diagnostics behind a disclosure.
// Every word comes from packs/health_copy.json (D.health_copy); nothing is spelled out here.
const HC = Object.assign({}, D.health_copy || {}, I18N.health_copy || {});      // the served page carries the Health words of the language in force
const hc = (k, v) => String(k.split('.').reduce((o, x) => (o && o[x] !== undefined ? o[x] : ''), HC)).replace(/\{(\w+)\}/g, (m, n) => (v && n in v ? v[n] : m));
let hcheck = {busy: false, res: null, at: '', failed: false};
const hwhen = d => d.toLocaleString(I18N.language || 'en-GB', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'});
function healthProblemsHtml() {
  const head = '<div id="hl-problems">';      // Health step 10: no heading and no Read again of its own; it sits inside For support (healthSupportHtml)
  if (!window.JF_CTL) return head + `<p class="when">${esc(hc('problems_open'))}</p></div>`;
  if (problems === null) { loadProblems(); return head + `<p class="when">${esc(hc('problems_reading'))}</p></div>`; }
  if (problems === false) return head + `<p class="when">${esc(hc('error.run.message'))} <button class="btn small" id="probreload">${esc(hc('error.run.button'))}</button></p></div>`;
  const gone = dismissedProblems();
  const shown = problems.map((p, i) => [p, i]).filter(([p]) => !gone.has(probId(p)));
  const paused = (pausedSites || []).map(s => `<span class="chip">${esc(s)} <button class="btn small" data-site-watch="${esc(s)}" title="${esc(hc('watch_again_tip'))}">${esc(hc('watch_again'))}</button></span>`).join(' ');
  const pausedLine = paused ? `<p class="when">${esc(hc('problems_paused'))} ${paused}</p>` : '';
  const nHidden = probGroups(problems.map((p, i) => [p, i]).filter(([p]) => gone.has(probId(p)))).length;      // rows, as the person saw them, not entries
  const undo = nHidden ? ` <button class="btn small" data-prob-undismiss="1">${esc(hc('problems_dismissed', {n: nHidden}))}</button>` : '';
  if (!shown.length) return head + `<p class="when">${esc(hc('problems_none'))}${undo}</p>${pausedLine}</div>`;
  const acts = (p, i, idx) => {
    const copy = `<button class="btn small" data-prob-copy="${i}" title="${esc(hc('copy_tip'))}">${esc(hc('copy'))}</button>`;
    const dismiss = `<button class="btn small" data-prob-dismiss-group="${idx.join(',')}" title="${esc(hc('dismiss_tip'))}">${esc(hc('dismiss'))}</button>`;
    if (p.fixed) return `<span class="chip good" title="${esc(hc('fixed_tip'))}">${esc(hc('fixed'))} ${p.fixed_at ? esc(hwhen(new Date(p.fixed_at))) : ''}</span> ${dismiss}`;
    if (p.paused) return `<span class="chip">${esc(hc('paused'))}</span> ${copy} ${dismiss}`;
    if (p.site) return `<button class="btn small" data-site-retry="${esc(p.site)}" data-i="${i}" title="${esc(hc('retry_tip'))}">${esc(hc('retry'))}</button>
      <button class="btn small" data-site-pause="${esc(p.site)}" title="${esc(hc('stop_watching_tip'))}">${esc(hc('stop_watching'))}</button> ${copy} ${dismiss}`;
    return `${copy} ${dismiss}`;
  };
  const groups = probGroups(shown);
  return head + `<p class="when">${esc(hc('history_count', {n: groups.length}))}${undo}</p>${pausedLine}<div class="problist">`
    + probCapped(groups).map(({p, i, idx, n}) => `<div class="probrow" data-pid="${esc(probId(p))}"><details class="prob${p.warning ? '' : ' err'}"><summary><span class="pwhen">${esc(n > 1 ? hc('times', {n, when: hwhen(new Date(p.at))}) : hwhen(new Date(p.at)))}</span>
      <span class="pkind">${esc(hc(p.warning ? 'kind.warning' : 'kind.problem'))}</span> ${esc(probWhere(p.where))}</summary><pre>${esc(p.text || hc('no_detail'))}</pre></details>
      <div class="probacts">${acts(p, i, idx)}<span class="probmsg" id="pm-${i}"></span></div></div>`).join('') + '</div>' + probMoreHtml(groups.length, groups.length) + '</div>';
}
function healthCheckHtml() {
  const r = hcheck.res, all = r?.items || [], items = all.filter(x => x.id !== 'problems');
  const word = s => hc('state.' + (s === 'bad' || s === 'warn' || s === 'ok' ? s : 'unknown'));
  const icon = s => (s === 'bad' ? '✕' : s === 'warn' ? '!' : s === 'ok' ? '✓' : '?');
  const hcname = x => hc('check_name.' + x.id) || x.name;
  const fix = x => x.fix ? ` <button class="btn small" data-hfix="${esc(x.fix.action)}" data-htarget="${esc(x.fix.target)}" data-hi="${all.indexOf(x)}">${esc(hc('fix.' + x.fix.label))}</button>` : '';
  const row = x => `<li class="hl-${esc(x.state)}"><div><b>${esc(hcname(x))}</b><p>${esc(x.text)}</p></div><div class="hl-check-action"><span class="hl-state"><b aria-hidden="true">${icon(x.state)}</b> ${esc(word(x.state))}</span>${fix(x)}</div></li>`;
  const faults = items.filter(x => x.state === 'bad').concat(items.filter(x => x.state === 'warn'), items.filter(x => !['bad', 'warn', 'ok'].includes(x.state)));
  const fine = items.filter(x => x.state === 'ok');
  const sum = !r ? hc('summary_never') : !faults.length ? hc('summary_ok', {when: hcheck.at}) : hc('summary_mixed', {when: hcheck.at});
  const fail = hcheck.failed ? `<p class="when" role="alert">${esc(hc('error.run.message'))}</p>` : '';
  const list = faults.length ? `<ul class="hl-list">${faults.slice(0, 3).map(row).join('')}</ul>` : '';
  const otherFaults = faults.slice(3);
  const more = otherFaults.length ? `<details class="hl-more" data-health-details="checks"><summary>${esc(hc('checks_more', {n: otherFaults.length}))}</summary><ul class="hl-list">${otherFaults.map(row).join('')}</ul></details>` : '';
  const passed = fine.length ? `<details class="hl-passed" data-health-details="passed"><summary>${esc(hc('checks_title', {n: fine.length}))}</summary><p>${esc(hc('working', {names: fine.map(hcname).join(' · ')}))}</p></details>` : '';
  return `<div id="hl-checks"><p class="when" id="hl-sum" aria-live="polite">${esc(hcheck.busy ? hc('checking') : sum)}</p>${fail}${hcheck.busy ? '' : list + more + passed}</div>`;
}
function refreshImportActions() {
  for (const b of document.querySelectorAll('#imports [data-hact="remove_file"]')) {
    const row = b.closest('li');
    b.hidden = !window.JF_CTL || Boolean(row.dataset.importRemoved);
    if (row.hasAttribute('data-import-local')) row.hidden = b.hidden;
    const group = row.closest('details.allprob');
    if (group && group.hasAttribute('data-import-local')) {
      group.hidden = !group.querySelector('li[data-import-local]:not([hidden])');
    }
  }
}

function importDiagnosticsHtml() {
  const rows = D.import_diagnostics || [];
  if (!rows.length) return '';
  const row = r => '<li>' + (r.file ? '<b>' + esc(r.file) + '</b> ' : '') +
    (r.problems.length ? r.problems.map(esc).join(' · ') : esc(tr('li.import_failed'))) + '</li>';
  return `<div id="hl-import-diagnostics" tabindex="-1"><h3>${esc(tr('li.import_health_title'))}</h3><ul>${rows.map(row).join('')}</ul></div>`;
}
function healthDiagHtml() {
  const real = (D.search_log || []).filter(r => !r.trial), last = real[real.length - 1], sl = window.JF_SCHEDLAST;
  const lastLine = last ? `${esc(hwhen(new Date(last.when)))} · ${esc(hc('last_line', {read: last.read, in_area: last.in_area, unique: last.unique, kept: last.kept, matches: last.matches}) + (last.potential != null ? ' · ' + hc('last_potential', {potential: last.potential}) : ''))}` : esc(hc('last_none'));
  const timed = sl ? `${esc(sl.at)} · ${esc(sl.result)}` : esc(hc('timed_none'));
  return `<div id="hl-diag"><h3>${esc(hc('last_title'))}</h3><p>${lastLine}</p><h3>${esc(hc('timed_title'))}</h3><p>${timed}</p></div>`;
}
// Health step 10 (audit section 7, "For support"): one closed section at the foot of the page for whoever is helping the person: the grouped log, then the
// last search and the timed searches in detail. Nothing in it is counted anywhere (the bell and "Needs you" never read it). It stays open across a redraw.
let supportOpen = false;
var testRows = [];       // Health step 15: the first lines of the log entries Job Finder's own tests wrote (jf/core/errlog.test_entries)
const testRowsHtml = () => !testRows.length ? '' : `<div id="hl-testrows" class="hl-row"><p>${esc(hc('test_rows', {n: testRows.length}))}</p>
  <details><summary>${esc(hc('test_rows_show'))}</summary><ul>${testRows.map(t => `<li>${esc(t.replace(/^=+\s*/, ''))}</li>`).join('')}</ul></details>
  <p><button class="btn small" data-clean-tests="${testRows.length}">${esc(hc('test_rows_remove', {n: testRows.length}))}</button></p></div>`;
function cleanTestRows(btn) {
  btn.disabled = true;
  window.JF_CTL.post('/api/health/clean_test_rows', {n: Number(btn.dataset.cleanTests)}).then(r => {
    if (r && r.ok) { problems = r.entries || problems; testRows = r.test_rows || []; redrawProblems(); healthRedraw(); toast(hc('test_rows_done', {n: r.removed}), null); }
    else { btn.disabled = false; toast(r && r.changed ? hc('test_rows_changed') : hc('test_rows_failed'), null); loadProblems(); }
  });
}
const healthSupportHtml = () => `<section class="mpanel" id="hl-support"><details${supportOpen ? ' open' : ''}><summary>${esc(hc('support_title'))}</summary><p class="when">${esc(hc('support_why'))}</p>${testRowsHtml()}${healthProblemsHtml()}${importDiagnosticsHtml()}${healthDiagHtml()}</details></section>`;
// Health step 9 (audit section 7): show live conditions and repair actions before the check report and history.
function healthNeedsHtml(checkButton = '', checkResults = '', hasFault = false) {
  const real = (D.search_log || []).filter(r => !r.trial), last = real[real.length - 1];
  const rows = (needsList || []).filter(r => r.counted);
  const lastLine = last ? `<p class="when" id="hl-last">${esc(hc('last_search', {when: hwhen(new Date(last.when)), read: last.read, matches: last.matches}))}</p>`
    : rows.some(r => r.kind === 'no_search') ? '' : `<p class="when" id="hl-last">${esc(hc('needs_never'))}${window.JF_CTL ? ` <button class="btn small" data-hact="search_now">${esc(tr('hc.act.search_now'))}</button>` : ''}</p>`;
  if (!window.JF_CTL) return `<section class="mpanel" id="hl-needs">${lastLine}</section>`;
  if (needsList === null && !loadNeeds.failed) loadNeeds();
  const urgent = r => ['disk_full', 'file_unreadable', 'search_down'].includes(r.kind);
  const sorted = rows.filter(urgent).concat(rows.filter(r => !urgent(r)));
  const row = r => `<li data-nid="${esc(r.id)}"><span>${esc(needsText(r))}</span><span class="hl-acts">${needsActs(r)}</span></li>`;
  const remainder = sorted.slice(4);
  const list = rows.length ? `<ul class="hl-needs">${sorted.slice(0, 4).map(row).join('')}</ul>` : '';
  const more = remainder.length ? `<details class="hl-more" data-health-details="more"><summary>${esc(hc('more_needs', {n: remainder.length}))}</summary><ul class="hl-needs">${remainder.map(row).join('')}</ul></details>` : '';
  const pending = loadNeeds.failed || needsList === null;
  const title = rows.length ? hc('needs_title', {n: rows.length}) : hasFault || pending ? hc('needs_title_none') : hc('needs_none');
  const status = pending ? `<p class="when" role="status">${esc(hc(loadNeeds.failed ? 'needs_failed' : 'needs_reading'))}</p>` : '';
  return `<section class="mpanel hl-overview${rows.length || hasFault ? ' hl-attention' : ''}" id="hl-needs"><div class="hl-header"><h2>${esc(title)}</h2>${checkButton}</div>${status}${list}${more}${checkResults}${lastLine}</section>`;
}
const healthHtml = () => {
  const btn = `<button type="button" class="btn primary" id="hl-check" aria-disabled="${hcheck.busy}" title="${esc(hc('check_why'))}">${esc(hc(hcheck.res ? 'check_again' : 'check'))}</button>`;
  return healthNeedsHtml(btn, healthCheckHtml(), Boolean(hcheck.failed || hcheck.res?.items?.some(x => x.id !== 'problems' && x.state !== 'ok'))) + healthSupportHtml();
};
function healthRun() {
  if (!window.JF_CTL || hcheck.busy) return;
  hcheck.busy = true; hcheck.failed = false; healthRedraw();
  window.JF_CTL.post('/api/check', {}).then(r => {
    hcheck.res = r && r.items ? r : null; hcheck.failed = !hcheck.res; hcheck.at = hwhen(new Date());
  }).catch(() => { hcheck.failed = true; }).finally(() => { hcheck.busy = false; problems = null; healthRedraw(); loadNeeds(); });      // Check again also reads the "Needs you" rows again
}
// opens For support (a fault's button or an address with ?focus= leads into it); returns the <details>, or null when the page is not drawn
const supportOpenNow = () => { const d = document.querySelector('#hl-support details'); if (d) { d.open = true; supportOpen = true; } return d; };
document.addEventListener('toggle', e => { if (e.target && e.target.closest && e.target.matches('#hl-support > details')) supportOpen = e.target.open; }, true);      // it stays as the person left it across a redraw
// one press for a fault (S52 E4): what each fix action does is named by packs/health_checks.json
function healthBackup(button, afterSuccess) {
  if (button.disabled) return;
  button.disabled = true;
  const failed = () => toast(tr('hc.backup_not_made'), null);
  window.JF_CTL.post('/api/backup', {}).then(r => {
    if (r?.partial) { toast(tr('hc.backup_partial'), null); return; }
    if (!r?.ok) { failed(); return; }
    toast(tr('hc.backup_made'), null);
    backupMade(); afterSuccess();
  }).catch(failed).finally(() => { button.disabled = false; });
}
function healthFix(action, target, i, button) {
  const x = ((hcheck.res || {}).items || [])[i] || {};
  if (action === 'copy') { copyText(`${x.name}: ${x.text}`, x.name || ''); return; }
  if (action === 'storage') { window.open('ms-settings:storagesense'); return; }
  if (action === 'backup') { healthBackup(button, healthRun); return; }
  if (action === 'setup_ai') { location.assign('/setup?at=ai'); return; }
  if (action === 'settings') { navPush(); st.tab = 'profile'; stabSet(target); settingsKeep(); render(); window.scrollTo(0, 0); return; }
  if (action === 'diag') { const d = supportOpenNow(), t = document.getElementById('hl-diag'); if (d && t) t.scrollIntoView({block: 'start'}); return; }
  if (action === 'problems') { supportOpenNow(); const p = document.getElementById('hl-problems'); if (p) p.scrollIntoView({block: 'start'}); }
}
// Copy details (S52 E8): the server builds and scrubs the block; the page only puts it on the clipboard
function healthCopy(p) {
  const done = () => toast(hc('copied'), null);
  const put = text => { if (navigator.clipboard && window.isSecureContext !== false) navigator.clipboard.writeText(text).then(done, () => fallbackCopy(text, done)); else fallbackCopy(text, done); };
  if (window.JF_CTL) window.JF_CTL.post('/api/health/details', {at: p.at, where: p.where, text: p.text, warning: !!p.warning}).then(r => { if (r && r.text) put(r.text); });
}
// #/health?focus=problems and #/health?focus=problem&id=<problem id>: where the Health page opens (an unknown word is ignored)
function healthFocusParse(hash) {
  const [path, q] = String(hash || '').split('?'), u = new URLSearchParams(q || ''), f = u.get('focus') || '';
  return {path, focus: f === 'problems' || f === 'problem' ? f : '', id: f === 'problem' ? (u.get('id') || '') : ''};
}
let hfocus = healthFocusParse(location.hash);
function healthFocusApply() {
  if (!hfocus.focus || problems === null) return;
  const f = hfocus; hfocus = {path: '', focus: '', id: ''};
  supportOpenNow();
  const row = f.focus === 'problem' ? [...document.querySelectorAll('.probrow[data-pid]')].find(r => r.dataset.pid === f.id) : null;
  const el = row || document.getElementById('hl-problems');
  if (!el) return;
  const d = row && row.querySelector('details'); if (d) d.open = true;
  el.scrollIntoView({block: 'start'}); if (!el.hasAttribute('tabindex')) el.setAttribute('tabindex', '-1'); el.focus({preventScroll: true});
}
function healthRedraw() {
  if (st.tab !== 'health') return;
  const list = document.getElementById('list'), active = document.activeElement;
  const open = [...list.querySelectorAll('details[data-health-details][open]')].map(d => d.dataset.healthDetails);
  list.innerHTML = healthHtml();
  for (const d of list.querySelectorAll('details[data-health-details]')) if (open.includes(d.dataset.healthDetails)) d.open = true;
  restoreHealthFocus(active);
  healthFocusApply();
}
function restoreHealthFocus(active) {
  if (!active || active.isConnected) return;
  const problem = active.matches('.probrow[data-pid]') && [...document.querySelectorAll('.probrow[data-pid]')].find(row => row.dataset.pid === active.dataset.pid);
  const next = problem || (['hl-problems', 'hl-import-diagnostics', 'hl-check'].includes(active.id) && document.getElementById(active.id));
  if (!next) return;
  if (problem && active.querySelector('details[open]')) problem.querySelector('details').open = true;
  if (active.hasAttribute('tabindex')) next.setAttribute('tabindex', active.getAttribute('tabindex'));
  next.focus({preventScroll: true});
}
{ const hb = document.getElementById('hl-go'); if (hb) { hb.textContent = hc('menu'); hb.title = hc('menu_tip'); } }     // the app menu's door to this page
// ---- end Health check
// ---- The page shell (audit 13 H3): render() redraws the whole page from the state above and is called from every screen; below it the toast
function render() {
  refreshToday();                                            // AZ-6.F37: a page left open past midnight counts what is due by today, not by the day it loaded
  if (!document.getElementById('trash')) trs.v = null;       // the Trash was not on screen: read it again when it is opened (R61-29)
  const all = D.jobs, counts = {}, totals = {};
  for (const t of TABS) { counts[t.id] = 0; totals[t.id] = 0; }
  for (const j of all) { const t = tabOf(j); totals[t]++; if (passes(j)) counts[t]++; }
  // Workflow stage 1 (16 Nov 2026): five tabs that follow the order you work in, each number "only you can clear this".
  // New jobs holds New matches and Needs review as sub-tabs, with the less-used lists in a menu beside them.
  const n = id => filtering() ? counts[id] : totals[id];
  const mailTodo = mailEvents().filter(mailTodoItem).length;
  const dueApplied = Object.values(marks).filter(m => m.applied && followDue(m)).length;
  const dueSaved = Object.values(marks).filter(m => !m.applied && followDue(m)).length;
  const recStale = (D.recruiters || []).filter(r => { if (r.group !== 'manual') return false; const c = (marks['rec:' + r.name] || {}).checked;
    return !c || (Date.now() - new Date(c + 'T12:00:00')) > 7 * 864e5; }).length;
  const MAIN = mainTabs();
  // version 3: step 1's number counts the Excellent and Good matches still to decide and Needs review; Potential
  // matches are optional reading (they stay in the list, shown as '+N optional'), so the step can reach 0 and get its
  // tick. Unfiltered (Fable's audit B1): a filter that hides everything never gives a false tick.
  const dc = decideCounts(all), optional = dc.potential;
  const numbers = {new: dc.todo, saved: totals.saved, mine: dueApplied + mailTodo, recruiters: recStale, profile: 0};
  const tips = {new: tr('dash.tip.new'), saved: tr('dash.tip.saved'), mine: AFN ? tr('dash.tip.mine_report', {af: AFN}) : tr('dash.tip.mine'),
    recruiters: tr('dash.tip.recruiters'), profile: tr('dash.tip.profile')};
  const mainOf = mainTabOf(st.tab);
  const evMarks = Object.values(marks), everDone = {saved: evMarks.some(m => m.saved || m.applied), mine: evMarks.some(m => m.applied)};      // N7-12: a tick means done: Apply and Follow up show none until something was once saved or applied
  const tabBtn = (t, cls) => `<button class="tab${cls || ''}${mainOf === t.id ? ' on' : ''}" data-tab="${t.id}" title="${esc(tips[t.id])}">`
    + (t.step ? `<span class="stepno">${t.step}</span>` : t.id === 'profile' ? ICON.gear : '') + t.label
    + (t.id === 'profile' || (!t.step && !numbers[t.id]) ? '' : t.step && !numbers[t.id] && (!(t.id in everDone) || everDone[t.id]) ? `<span class="tick" title="${tr('dash.tab.done')}">✓</span>` : `<span class="n${numbers[t.id] ? '' : ' zero'}">${numbers[t.id]}</span>`)
    + '</button>' + (t.id === 'new' && optional ? `<button type="button" class="opt" data-optpot="1" title="${optional === 1 ? tr('dash.tab.opt_tip_one') : tr('dash.tab.opt_tip_many', {n: optional})}">${tr('dash.tab.optional', {n: optional})}</button>` : '');      // K6-04: its own button, not a span inside the tab button
  document.getElementById('tabs').innerHTML = '<div class="tgroup">' + MAIN.filter(t => t.step).map(t => tabBtn(t)).join('')
    + tabBtn(MAIN.find(t => t.id === 'recruiters'), ' sep')
    + '</div>';

  // 26 Nov: the one-line guide can be closed for good (saved with the profile's marks as pref:tips, like the theme); Help > Show tips again brings it back
  const guideText = mainOf === 'saved' && !numbers.saved ? '' : (mainOf === 'mine' ? followStatusHtml() : (GUIDE[mainOf] || '')) + (st.tab === 'new' && optional ? newCountsLine(dc) : '');      // Statistics and Settings have no tip: then no bar at all
  document.getElementById('guide').innerHTML = (mainOf === 'new' ? resumeSetup() + keptNote() : '') + (tipsOff() || !guideText ? '' : '<span class="tiptext">' + guideText + '</span>'
    + (GUIDE[mainOf] ? '<button type="button" class="tipx" data-tips-close="1"><span aria-hidden="true">&times;</span><span class="vh">' + tr('hints.close') + '</span></button>' : ''));
  // the sub-tabs of New jobs: New matches and Needs review; one of the other lists, while it is open, as a third
  // (workflow stage 2: the other lists are one line at the foot of the list, not a menu)
  const subBtn = t => `<button class="tab${st.tab === t.id ? ' on' : ''}" data-tab="${t.id}"${filtering() ? ` title="${tr('dash.tab.matching', {n: counts[t.id], t: totals[t.id]})}"` : ''}>${t.label}${t.id === 'new' && !filtering() ? '' : `<span class="n">${totals[t.id]}</span>`}</button>`;     // New matches shows no count while nothing is filtered: the step-1 chip and the Next line give it (S9, W37)
  const others = TABS.filter(t => t.minor);
  document.getElementById('subtabs').innerHTML = mainOf !== 'new' ? '' : TABS.filter(t => t.id === 'new' || t.id === 'review' || t.id === st.tab).map(subBtn).join('');
  // hidden filters (in the More filters tray) that are on, so one is never forgotten
  const hiddenOn = ['intl', 'age', 'basis', 'source', 'role'].filter(k => st[k]).length;
  document.getElementById('advn').textContent = hiddenOn ? `(${hiddenOn})` : '';
  // 'Showing only': a filter you cannot see on the filter row - set by a link elsewhere (Show its jobs, a job in the
  // e-mail list) or in the More filters tray - is named above the list, with a way to clear it
  const onlyBits = (st.only === 'potential' ? [tr('dash.only.potential')] : []).concat(st.q ? [`"${esc(st.q)}"`] : []).concat(['intl', 'age', 'basis', 'source', 'role'].filter(k => st[k]).map(k => {
    const o = document.getElementById('f-' + k).selectedOptions[0]; return esc(o && o.value ? o.textContent : st[k]); }));
  const onlyEl = document.getElementById('only');
  onlyEl.hidden = mainOf !== 'new' || !onlyBits.length;
  onlyEl.innerHTML = onlyBits.length ? `<span>${tr('dash.only.showing', {what: '<b>' + onlyBits.join(' · ') + '</b>'})}</span><a id="onlyclear" title="${tr('dash.only.clear_tip')}">${tr('dash.only.clear')}</a>` : '';
  drawNext();
  drawNewBtn();
  document.getElementById('techbox').hidden = st.tab !== 'stats';     // Health step 13 (audit section 7): Search details (coverage, assessment, imports) are on Statistics; Health keeps what needs you
  if (st.tab === 'stats') refreshImportActions();
  { const wb = document.getElementById('whybox'); if (wb) wb.hidden = mainOf !== 'new'; }      // Health step 11: "Why you didn't see these" is on Decide, not Health
  const jobsTab = mainOf === 'new';                                   // filters, sort and bulk actions belong to New jobs
  document.querySelector('.filters').style.display = jobsTab ? '' : 'none';
  document.querySelector('.fpanel').classList.toggle('bare', !jobsTab);
  document.getElementById('adv').style.display = jobsTab ? '' : 'none';
  document.querySelector('.keys').style.display = jobsTab ? '' : 'none';
  document.getElementById('f-sort').style.display = jobsTab ? '' : 'none';
  if (!jobsTab) document.getElementById('bulk').style.display = 'none';
  if (st.tab === 'recruiters') {
    document.getElementById('list').innerHTML = recruitersHtml();
    document.getElementById('showing').textContent = cityWords() ? tr('dash.rec.showing', {cities: cityWords()}) : tr('dash.rec.showing_any');
    document.getElementById('clear').style.display = 'none';
    return;
  }
  if (st.tab === 'profile') {
    document.getElementById('list').innerHTML = profileHtml();
    document.getElementById('showing').textContent = '';    // the page says it in its own header
    document.getElementById('clear').style.display = 'none';
    return;
  }
  if (st.tab === 'stats') {
    document.getElementById('list').innerHTML = statsHtml();
    document.getElementById('showing').textContent = '';
    document.getElementById('clear').style.display = 'none';
    return;
  }
  if (fbTab()) {                           // BM.1 / S68: To do, People, Interview questions (jf/web/static/js/follow_page.js)
    document.getElementById('list').innerHTML = followPageHtml();
    document.getElementById('showing').textContent = '';
    document.getElementById('clear').style.display = 'none';
    return;
  }
  if (st.tab === 'report') {               // S32 Make a report: jf/web/static/js/reports_page.js
    document.getElementById('list').innerHTML = reportsHtml();
    document.getElementById('showing').textContent = '';
    document.getElementById('clear').style.display = 'none';
    return;
  }
  if (st.tab !== 'experience') XS.open = false;      // coming back to Your experience by its tab or menu item starts at its home, not at the last view
  if (st.tab === 'made') {                 // S31 Made for jobs: jf/web/static/js/made_page.js
    document.getElementById('list').innerHTML = madeHtml();
    document.getElementById('showing').textContent = '';
    document.getElementById('clear').style.display = 'none';
    mdFocus();
    return;
  }
  if (st.tab === 'saved' && jpKeyOf()) {   // P5.2: the job page (#/job/<key>)
    document.getElementById('list').innerHTML = jobPageHtml();
    document.getElementById('showing').textContent = '';
    document.getElementById('clear').style.display = 'none';
    return;
  }
  if (st.tab === 'saved' && fcKeyOf()) {   // S69: Check the files (#/apply/<key>/files)
    document.getElementById('list').innerHTML = filesHtml();
    document.getElementById('showing').textContent = '';
    document.getElementById('clear').style.display = 'none';
    return;
  }
  if (st.tab === 'experience') {           // S17 / S73: jf/web/static/js/experience_page.js
    if (!XS.open) { xParse(); XS.open = true; }
    document.getElementById('list').innerHTML = experienceHtml();
    document.getElementById('showing').textContent = '';
    document.getElementById('clear').style.display = 'none';
    return;
  }
  if (st.tab === 'trash') {               // R-05: Trash has its own page (the hamburger menu's Trash line), the same list as Settings > Your data
    document.getElementById('list').innerHTML = trashHtml();
    document.getElementById('showing').textContent = '';
    document.getElementById('clear').style.display = 'none';
    return;
  }
  if (st.tab === 'health') {               // S52: the Health page
    healthRedraw();
    document.getElementById('showing').textContent = '';
    document.getElementById('clear').style.display = 'none';
    return;
  }
  if (st.tab === 'drill') {                // the jobs behind a number on Statistics
    document.getElementById('list').innerHTML = drillHtml();
    document.getElementById('clear').style.display = 'none';
    return;
  }
  // Saved and My job search show their own cards without the filters, so a filter set on New jobs never hides them
  const own = id => sorted(all.filter(j => tabOf(j) === id || stay.get(j.key) === id));
  if (st.tab === 'saved') {
    const s = own('saved');
    document.getElementById('list').innerHTML = s.length ? s.map(card).join('') + (numbers.saved ? '' : stepDone('saved', numbers))
      : `<section class="mpanel" id="apply-empty"><p class="when">${esc(tr('apply.empty'))}</p>
         <button type="button" class="btn primary" data-tab="new">${esc(tr('apply.empty.button'))}</button></section>`;
    const sLive = s.filter(j => tabOf(j) === 'saved').length, sStay = s.length - sLive;      // N7-09: the heading counts what the tab counts; a job just removed is named apart, not counted
    document.getElementById('showing').textContent = s.length ? (sLive === 1 ? tr('dash.saved.showing_one') : tr('dash.saved.showing_many', {n: sLive})) + (sStay ? ' · ' + tr('dash.list.just_decided', {n: sStay}) : '') : '';
    document.getElementById('clear').style.display = 'none';
    return;
  }
  // the applications ledger: one compact row per application (the owner, 16 Nov 2026: "it's becoming a bit complicated") -
  // the job's name opens the whole card under it; follow-ups due on top in red, then the next follow-up dates; where
  // the applications stand is one line; Finished only once there is one. Shown on Applications (key 6, reachable from
  // every tab) and on 3 Follow up, the same list in both.
  const ledger = (foot = '') => {
    const a = own('applied'), ac = appCounts(a.map(j => j.key)), over = j => ac.finished.includes(j.key);
    const live = ledgerSort(a.filter(j => !over(j))), done = a.filter(over);
    const due = live.filter(j => followDue(marks[j.key] || {})).length;
    const stand = STAGES.map(s => [s, a.filter(j => stageOf(marks[j.key]) === s).length]).filter(p => p[1])
      .map(([s, n]) => `<span class="stage ${stageCls(s)}">${n} ${esc(stageWord(s).toLowerCase())}</span>`).join('');
    const apps = `<section class="mpanel" id="mj-cards"><div class="shead"><h3>${ICON.done}${tr('dash.ledger.title', {n: a.length})}</h3>${done.length ? `<span class="when" id="ledger-split">${tr('dash.ledger.live_fin', {live: live.length, fin: done.length})}</span>` : ''}${stand ? `<span class="apstand" title="${tr('dash.ledger.stand_tip')}">${stand}</span>` : ''}</div>`
      + (due ? `<p class="duehead">${due === 1 ? tr('dash.ledger.due_one') : tr('dash.ledger.due_many', {n: due})}</p>` : '')
      + (live.length ? `<div class="mrows">${apLabels()}${live.map(appRow).join('')}</div>` : `<p class="when">${a.length ? tr('dash.ledger.all_finished') : TABS.find(t => t.id === 'applied').empty[1]}</p>`)
      + foot + '</section>';
    const fin = !done.length ? '' : `<section class="mpanel" id="mj-finished"><div class="shead"><h3>${ICON.reject}${tr('dash.ledger.finished', {n: done.length})}</h3>
      <button class="btn small" data-finished="1">${showFinished ? tr('dash.ledger.fold') : tr('dash.ledger.show')}</button></div>
      <p class="when">${tr('dash.ledger.finished_note')} ${AFN ? tr('dash.ledger.in_report', {af: esc(AFN)}) : ''}</p>
      ${showFinished ? `<div class="mrows">${apLabels()}${done.map(appRow).join('')}</div>` : ''}</section>`;
    return {apps, fin};
  };
  if (st.tab === 'apps') {
    const {apps, fin} = ledger();
    document.getElementById('list').innerHTML = `<section class="mine">${apps}${fin}
      <p class="when">${appsPointer(D.mail_on || mailEvents().length, AFN)}</p></section>`;
    document.getElementById('showing').textContent = '';
    document.getElementById('clear').style.display = 'none';
    return;
  }
  if (st.tab === 'mine') {
    // 3 Follow up, in the order you need it: your applications (follow-ups due on top), job e-mails to confirm,
    // Finished (folded), then the monthly report
    const {apps, fin} = ledger(numbers.mine ? '' : stepDone('mine', numbers));
    document.getElementById('list').innerHTML = mine({apps: followNav() + (FB.view === 'board' && FB.copy && FB.board ? boardHtml() : apps), fin});
    document.getElementById('showing').textContent = '';
    document.getElementById('clear').style.display = 'none';
    return;
  }
  const qSig = st.tab + ':' + [...new Set(all.filter(j => tabOf(j) === st.tab || stay.get(j.key) === st.tab).map(j => j.category))].sort().join('|');
  if (qSig !== qSigWas) { qSigWas = qSig; fillFilters(); }      // N7-10: the Match quality choices follow the open list
  const list = sorted(all.filter(j => (tabOf(j) === st.tab || stay.get(j.key) === st.tab) && passes(j)));
  const tab = TABS.find(t => t.id === st.tab);
  // Y of 'Showing X of Y' is every job on this list before the filters, including the ones you just decided that stay on screen until you
  // leave (they are in X, so they must be in Y: walk W39 'Showing 163 of 162'). Never the whole search.
  const inTab = all.filter(j => tabOf(j) === st.tab || stay.get(j.key) === st.tab).length;
  // 'Employer A-Z' groups the cards under one heading per employer ('Ericsson · 3 roles')
  const byEmployer = (g, tag) => g.map((j, i) => (i === 0 || g[i - 1].employer !== j.employer
        ? `<${tag} class="grp">${esc(j.employer || tr('dash.card.employer_not_stated'))} · ${(nr => nr === 1 ? tr('dash.list.employer_roles_one') : tr('dash.list.employer_roles_many', {n: nr}))(g.filter(x => x.employer === j.employer).length)}</${tag}>` : '') + card(j)).join('');
  let htmlOut = st.tab === 'new' ? levelGroups(list, byEmployer)
    : st.sort === 'employer' ? byEmployer(list, 'h4')
    : st.tab === 'review' && st.sort === 'score'
    ? (g => g.map((j, i) => {
        const grp = reviewGroup(j), n = g.filter(x => reviewGroup(x) === grp).length;
        const head = i === 0 || reviewGroup(g[i - 1]) !== grp ? `<h4 class="grp">${REVIEW_GROUPS[grp]} · ${n}</h4>` : '';
        return head + card(j);
      }).join(''))(
        [...list].sort((a, b) => reviewGroup(a) - reviewGroup(b) || b.score - a.score))
    : list.map(card).join('');
  bulkBar();
  if (!list.length) {
    const elsewhere = TABS.filter(t => t.id !== st.tab && counts[t.id]).map(t => `<a data-tab="${t.id}">${tr('dash.list.in_tab', {n: counts[t.id], tab: t.label})}</a>`).join(' · ');
    htmlOut = filtering() && inTab
      ? `<div class="empty"><b>${tr('dash.list.no_match_h', {tab: tab.label})}</b>${inTab === 1 ? tr('dash.list.hidden_one') : tr('dash.list.hidden_many', {n: inTab})} <a id="clear2" class="btn small">${tr('dash.list.clear_filters')}</a>${elsewhere ? '<br>' + tr('dash.list.elsewhere', {list: elsewhere}) : ''}</div>`
      : `<div class="empty"><b>${tab.empty[0]}</b>${tab.empty[1]}${filtering() && elsewhere ? '<br>' + tr('dash.list.elsewhere', {list: elsewhere}) : ''}</div>`;
  }
  if (st.tab === 'low') htmlOut += `<p class="when" style="margin-top:14px">${tr('dash.list.low_note', {a: D.engine_rejected, b: D.total_rejected, link: '<a data-tech="whynot">' + tr('dash.list.diag') + '</a>'})}</p>`;
  if ((st.tab === 'new' || st.tab === 'review') && !numbers.new) htmlOut += stepDone('new', numbers);
  // the other lists of New jobs: one quiet line at the foot (workflow stage 2)
  htmlOut += `<p class="otherline">${tr('dash.list.other_lists', {lists: others.map(t => st.tab === t.id ? `<b>${t.label} (${n(t.id)})</b>` : `<a data-tab="${t.id}">${t.label} (${n(t.id)})</a>`).join(' · ')})}`
    + `${st.tab === 'new' || st.tab === 'review' ? '' : ` · <a data-tab="new">${tr('dash.list.back_new')}</a>`}`
    + `<br><span class="when">${tr('dash.list.optional_reading')}</span></p>`;
  if (st.tab === 'new') htmlOut += betterHtml();      // J-H5: the jobs first, the optional list after them
  if (st.tab === 'new') htmlOut = adjustmentHtml() + (list.length ? fewResultsNotice() : '') + htmlOut;      // 1 to 4 kept: what was searched and where else (the design's notice)
  document.getElementById('list').innerHTML = htmlOut;
  const stayN = all.filter(j => tabOf(j) !== st.tab && stay.get(j.key) === st.tab).length, stayShown = list.filter(j => tabOf(j) !== st.tab).length;      // N7-09: jobs just decided stay drawn but are not counted, so this count equals the 'in this list' line above
  document.getElementById('showing').textContent = (list.length === inTab ? jobsN(inTab - stayN) : tr('dash.list.showing_of', {a: list.length - stayShown, b: inTab - stayN})) + (stayShown ? ' · ' + tr('dash.list.just_decided', {n: stayShown}) : '');
  document.getElementById('clear').style.display = filtering() ? '' : 'none';
}

let undo = null, toastTimer = null, toastUntil = 0, toastFrom = null;
// K6-03: Undo is a real button and the message line is a status region. The line is drawn fixed at the bottom, so where it sits in the page is free: while it offers Undo it is put right
// after the control that has focus, and the first Tab from there lands on Undo.
let kbToast = false;       // R-W5-1: the message after a letter-key action; a redraw that drops focus must not leave Undo out of reach
function undoAnchor(at0) {      // focus the first control of the selected card that really takes focus, or the card itself, and put the message line after it: one Tab reaches Undo
  const all = cardEls(), c = all.find(x => x.dataset.key === sel) || all[Math.min(Math.max(at0 == null ? 0 : at0, 0), all.length - 1)];
  if (!c) return;
  const f = markIn(c).find(x => { x.focus({preventScroll: true}); return document.activeElement === x; });
  if (f) placeToast(); else { c.tabIndex = -1; c.focus({preventScroll: true}); placeToast(); }
}
function placeToast() {
  const t = document.getElementById('toast'), a = document.activeElement;
  if (!t || !t.classList.contains('show') || !undo || !a || a === document.body || a === t || t.contains(a) || !a.parentNode || /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) && !/^(checkbox|radio)$/.test(a.type) || a.closest('dialog')) return;   // AZ3-W1/W2: a tick box is a place to stand too: after a Reject the focus keeper can land on the card's tick box, and one Tab must still reach Undo
  (a.closest('label') || a).after(t);      // never inside a switch's label: a click on the message would tick the switch
}
// a part of the page that is drawn again by its own code may take the message line with it: it is put back at the end of the page at once
{ const kept = document.getElementById('toast'); if (kept) new MutationObserver(() => { if (!kept.isConnected) document.body.appendChild(kept); }).observe(document.body, {childList: true, subtree: true}); }
function toast(text, fn, whyKey, holdMs) {   // holdMs: the longest the Undo is really held (R109-4: the Gmail card's 10 seconds), so the button is never shown after it stopped working
  undo = fn; kbToast = false;       // a new message is not from a letter key until the key handler says so
  document.getElementById('undo').style.display = fn ? '' : 'none';   // no dead Undo after Copy details or Save settings
  const t = document.getElementById('toast');
  t.querySelector('span').textContent = text;
  // after a Reject: one optional click says WHAT was wrong, so Job Finder learns only that part
  const why = document.getElementById('why');
  why.dataset.key = whyKey || '';
  why.innerHTML = whyKey ? tr('dash.toast.why') + ' ' + QUICK_REASONS
    .map(k => `<button type="button" class="tl" data-why="${k}">${REASON_LABEL[k]}</button>`).join(' ') + ` <button type="button" class="tl" data-skip-reason>${esc(tr('teach.skip'))}</button>` : '';
  t.classList.add('show');
  clearTimeout(toastTimer);
  const ms = fn ? Math.min(20000, holdMs || 20000) : 6000;        // K6-03: a message with Undo stays 20 seconds (or until the next action); one without Undo 6
  toastFrom = focusMark();
  placeToast();
  toastUntil = Date.now() + ms;                 // a browser may delay the timer in a background tab: the time is kept as well (R38-8)
  toastTimer = setTimeout(hideToast, ms);
}
function hideToast() {      // AZ3-W4: a hidden message is emptied too, so no "Noted ... Undo" is left for a reader or a probe after the Undo was pressed
  kbToast = false; const t = document.getElementById('toast'); t.classList.remove('show');
  t.querySelector('span').innerHTML = ''; document.getElementById('why').innerHTML = ''; document.getElementById('undo').style.display = 'none';
}
// a toast whose time has run out goes when the tab changes, the page comes back to the front or anything is clicked; one still within its time stays
function toastExpired() { if (Date.now() >= toastUntil) hideToast(); }
document.addEventListener('visibilitychange', toastExpired);
window.addEventListener('hashchange', toastExpired);
document.addEventListener('click', toastExpired);
// ---- end The page shell
// ---- bulk actions: tick cards, then one click for all of them (one Undo brings them all back)
function bulkBar() {
  const b = document.getElementById('bulk');
  const keys = [...picked].filter(k => D.jobs.some(j => j.key === k));
  b.style.display = keys.length ? '' : 'none';
  b.innerHTML = keys.length ? `<b>${tr('dash.bulk.selected', {n: keys.length})}</b>
   <button class="btn" data-bulk="reviewed">${tr('vocab.not_now')}</button><button class="btn" data-bulk="saved">${tr('vocab.save')}</button>
   <button class="btn" data-bulk="rejected">${tr('vocab.reject')}</button><a data-bulk="all">${tr('dash.bulk.all')}</a> · <a data-bulk="none">${tr('dash.bulk.none')}</a>` : '';
}
function bulkAct(what, only) {     // only: the keys of one level group ('Not now for all', 'Reject all'); else the ticked cards
  if (what === 'none') { picked.clear(); render(); return; }
  if (what === 'all') { document.querySelectorAll('#list .card').forEach(c => picked.add(c.dataset.key)); render(); return; }
  const keys = only || [...picked], before = JSON.stringify(keys.map(k => [k, marks[k] || null]));
  for (const k of keys) {
    const j = D.jobs.find(x => x.key === k); if (!j || j.bare) continue;
    const m = marks[k] || (marks[k] = {});
    if (!only && !stay.has(k)) stay.set(k, st.tab);   // a whole group leaves at once; ticked cards stay in view, dimmed
    m[what] = true;
    if (what === 'saved') { delete m.rejected; m.job = Object.assign({}, j, {carried: false}); }
    if (what === 'rejected') { delete m.saved; if (!m.applied) delete m.job; }
    m.t = decisionTime(m);
    m.info = {title: j.title, employer: j.employer, area: j.area, market: j.market, url: j.url, score: j.score, category: j.category, industry: j.industry};
  }
  if (only) keys.forEach(k => picked.delete(k)); else picked.clear();
  save(); updateBackup(); render();
  const label = {reviewed: tr('dash.bulk.done_not_now'), saved: tr('dash.bulk.done_saved'), rejected: tr('dash.bulk.done_rejected')}[what];
  toast(tr('dash.bulk.result', {what: label, jobs: jobsN(keys.length)}), () => {
    for (const [k, m] of JSON.parse(before)) marks[k] = undone(m, marks[k]);
    save(); updateBackup(); render();
  });
}
// The marks file only accepts a newer change. Keep decisions and Undo ordered even if the clock does not advance.
// Undo restores the previous mark's fields, or keeps an empty mark if there was no previous decision.
function decisionTime(mark) {
  const previous = typeof mark?.t === 'string' ? Date.parse(mark.t) : mark?.t;
  return Math.max(Date.now(), Number.isFinite(previous) ? previous + 1 : 0);
}
function undone(before, current) {
  return Object.assign({}, before || {}, {t: decisionTime(current)});
}
// Undo of the e-mail buttons: every mark that changed goes back as it was, with a new time, because marks.json keeps the
// newer change of each mark and never drops one; the page is reloaded only after that save has reached Job Finder
// (reloading at once used to cancel it, so the e-mail actions stayed in marks.json).
function undoMarks(before) {
  const old = JSON.parse(before), now = Date.now();
  for (const k of new Set(Object.keys(marks).concat(Object.keys(old)))) {
    if (JSON.stringify(marks[k]) !== JSON.stringify(old[k])) marks[k] = Object.assign({}, old[k] || {}, {t: now});
  }
  save(); updateBackup();
  setTimeout(() => location.reload(), window.JF_CTL ? 1500 : 0);
}
function copyDetails(j) {
  const text = [`${j.title} - ${j.employer}`, `${j.location || j.area}${j.published ? tr('dash.copy.published', {d: niceDate(j.published)}) : ''}`, j.url,
    j.apply_url ? tr('dash.copy.apply', {url: j.apply_url}) : '', '', tr('dash.copy.fits'), ...j.fit.map(x => '- ' + reasonSay(x)), '', tr('dash.copy.check'), ...j.concerns.map(x => '- ' + reasonSay(x)),
    j.responsibilities ? '\n' + tr('dash.copy.resp') + '\n' + j.responsibilities : '', j.requirements ? '\n' + tr('dash.copy.req') + '\n' + j.requirements : '']
    .filter((x, i, a) => x !== '' || a[i - 1] !== '').join('\n');
  const done = () => toast(tr('dash.copy.copied', {title: j.title}), null);
  if (navigator.clipboard && window.isSecureContext !== false) navigator.clipboard.writeText(text).then(done, () => fallbackCopy(text, done));
  else fallbackCopy(text, done);
}
// ---- drafts you edit and send yourself: a note to someone you know, an introduction to a recruiter, a cover letter.
// Nothing is ever sent by Job Finder. Your pitch is in config.json ('outreach').
// card key or 'rec:<firm>' -> {title, text, link, linkText, note, busy}. Kept in this browser, so a draft and your edits
// survive the page reloading itself (after a search, after some undos) until you press Close.
const drafts = new Map((() => { try { return JSON.parse(localStorage.getItem('jobfinder-drafts') || '[]').filter(p => p[1] && !p[1].busy); } catch (e) { jfWarn('reading your drafts from browser storage', e); return []; } })());
const keepDrafts = () => { try { localStorage.setItem('jobfinder-drafts', JSON.stringify([...drafts].filter(p => !p[1].busy))); } catch (e) { jfWarn('saving your drafts in browser storage', e); } };
{ const set = drafts.set.bind(drafts), del = drafts.delete.bind(drafts);
  drafts.set = (k, v) => { set(k, v); keepDrafts(); return drafts; };
  drafts.delete = k => { const r = del(k); keepDrafts(); return r; }; }
const OUTREACH = () => Object.assign({pitch: '', looking_for: 'senior commercial roles in ' + cityList(' or '), sign_off: D.sign_off || ''}, D.outreach || {});
const firstName = n => String(n || '').trim().split(/\s+/)[0] || '';
function noteText(j, p, viaFirm) {
  const o = OUTREACH(), city = j.market || j.area || '';
  const what = viaFirm
    ? `I have just seen that ${viaFirm} is recruiting a ${j.title} ${j.employer && !j.employer.startsWith('Confidential') ? 'for ' + j.employer + ' ' : ''}in ${city}.`
    : `I have just seen that ${j.employer} is looking for a ${j.title} in ${city}.`;
  const ask = viaFirm ? 'Could we have a short call about it? I would be glad to send my CV.'
    : 'It looks like a strong fit, so I would value your view: do you know the team or the hiring manager, and would you be open to a short call or an introduction?';
  return `Hi ${firstName(p.name)},\n\nI hope you are well. ${what} ${o.pitch}\n\n${ask}\n\nThanks in advance,\n${o.sign_off}`;
}
function introText(firm, p) {
  const o = OUTREACH();
  return `${p ? 'Hi ' + firstName(p.name) + ',' : 'Hello,'}\n\nI am looking for my next role and wanted to get in touch with ${firm}. ${o.pitch}\n\n`
    + `I am looking at ${o.looking_for}. Do you have, or expect, assignments like that? I would be glad to send my CV.\n\nBest regards,\n${o.sign_off}`;
}
function draftBox(id) {
  const d = drafts.get(id);
  if (!d || d.closed) return '';           // a closed cover letter is kept: 'Open the letter you drafted on ...'
  return `<div class="draft"><h4>${esc(d.title)}</h4>${d.note || ''}
   <textarea data-draft="${esc(id)}" rows="${d.busy ? 2 : 11}"${d.busy ? ' disabled' : ''}>${esc(d.text)}</textarea>
   <div class="actions sub">${d.busy ? '' : `<button class="btn" data-dcopy="${esc(id)}">Copy</button>`}
    ${d.link ? `<a class="btn" href="${esc(d.link)}" target="_blank" rel="noopener">${esc(d.linkText || 'Open')}</a>` : ''}
    <button class="btn ghost" data-dclose="${esc(id)}">Close</button></div>
   <p class="when">Nothing is sent: edit it, copy it and send it yourself.</p></div>`;
}
function copyText(text, what) {
  const done = () => toast('Copied: ' + what, null);
  if (navigator.clipboard && window.isSecureContext !== false) navigator.clipboard.writeText(text).then(done, () => fallbackCopy(text, done));
  else fallbackCopy(text, done);
}
// ---- Several CVs (jf/cvs.py): which version to send with a job. Job Finder recommends one from the job's words; the row of buttons is
// always on the card (when there are two or more CVs), the recommended one marked, and one click chooses another (kept with your marks).
const cvChosen = j => (marks[j.key] || {}).cv || (j.cv && j.cv.pick) || '';
const cvLabelRaw = f => ((D.cvs || []).find(v => v.file === f) || {}).label || f;
const cvLabel = f => { const l = ((D.cvs || []).find(v => v.file === f) || {}).label || f; return l === 'Main CV' ? tr('set.cvs.main_cv') : l; };   // sv14f: the main CV's label is made in code in English
// Tailor CV edits a Word file (jf/tailor.build): only .docx CVs can be the base, and only they are counted by 'Which CV says more?'
const wordCvs = () => (D.cvs || []).filter(v => /\.docx$/i.test(v.file || ''));
// Make a CV also works from a .txt or .pdf CV (U-13): its text is turned into a plain Word file first (jf/cv/tailor.py build)
const tailorCvs = () => (D.cvs || []).filter(v => /\.(docx|txt|pdf)$/i.test(v.file || ''));
function cvRow(j) {
  if (j.bare) return '';      // an application with no job record has no advert to tailor a CV to (R3a)
  const vs = D.cvs || [], words = wordCvs().length, canMake = tailorCvs().length;
  const chosen = cvChosen(j), mine = (marks[j.key] || {}).cv || '', recommended = j.cv?.pick, terms = j.cv?.why || [];
  // 17 Nov 2026: "when will I get the customised CV?" - the button that makes it sits beside CV TO SEND, whatever the number of CVs.
  // P0 (18 Nov review): with no Word CV the button would only end in an error after ten questions, so it says what is needed instead.
  const ctl = typeof window !== 'undefined' && window.JF_CTL;
  const mk = !(ctl && j.full) ? '' : canMake ? `<button class="btn small primary" data-tailor="1" title="${tr('tl.make_tip')}">${tr('tl.make')}</button>`
    : `<span class="when">${tr('tl.make_need')}</span>`;
  const done = (marks[j.key] || {}).tailored;
  // the card's buttons need Job Finder running (a page opened as a plain file has no server to open the folder or ask the questions)
  const doneCard = done ? `<div class="tailored-card"><b>${tr('tl.yours')}</b> <span class="when">${esc(tr('tl.made_on', {name: done.name, date: niceDate(done.at)}))}</span>
    ${ctl ? `${canMake ? `<button class="btn small" data-tailor="1" title="${tr('tl.again_tip')}">${tr('tl.again')}</button>` : ''}
    <button class="btn small" data-tlfolder="1" title="${tr('tl.folder_tip')}">${tr('tl.folder')}</button>
    <a class="btn small" href="#/apply/${encodeURIComponent(j.key)}/files" data-fcopen="${esc(j.key)}">${tr('tl.check_files')}</a>` : `<span class="when">${tr('tl.in_folder')}</span>`}</div>` : '';
  // 'Which CV says more?' compares Word CVs only; the answer line keeps a button to ask again, and keyboard focus moves to the line (cvWhyAsk)
  const ask = (label, title) => ctl && j.full && words > 1 && !cvWhyBusy.has(j.key) ? ` <button class="btn small ghost" data-cvwhy="${esc(j.key)}" title="${title}">${label}</button>` : '';
  const why = cvWhy[j.key] ? `<span class="when" role="status" tabindex="-1" data-cvwhyline="${esc(j.key)}">${esc(cvWhy[j.key])}</span>${ask(tr('tl.ask_again'), tr('tl.ask_again_tip'))}`
    : ask(tr('tl.which'), tr('tl.which_tip')).trim();
  if (vs.length < 2) return mk || doneCard ? `<div class="cvrow"><span class="dlabel">${tr('tl.to_send')}</span>${mk}</div>${doneCard}` : '';
  return `<div class="cvrow"><span class="dlabel">${tr('tl.to_send')}</span>${mk}${vs.map(v => `<button class="btn small${v.file === chosen ? ' on' : ''}" data-cvpick="${esc(v.file)}" data-key="${esc(j.key)}" aria-pressed="${v.file === chosen}" title="${v.file === recommended ? tr('tl.recommended') : tr('tl.instead')}: ${esc(v.file)}">${esc(v.label === 'Main CV' ? tr('set.cvs.main_cv') : v.label)}${v.file === recommended ? ' ' + tr('tl.recommended_short') : ''}</button>`).join('')}
    <span class="when">${mine && mine !== recommended ? tr('tl.your_choice') : terms.length ? tr('tl.mentions', {words: esc(terms.join(', '))}) : recommended ? tr('tl.no_diff') : ''}</span> ${why}</div>${doneCard}`;
}
const cvWhy = {};            // job key -> the reason line from /api/tailor/recommend, read only when you pressed 'Which CV says more?'
const cvWhyBusy = new Set(); // job keys being read now: no second press until the answer is in
// R126-1: the note under a CV is worded here from the catalogue by the code the server sends (the English sentence stays for other readers)
function cvNote(v) {
  const f = {name: v.name + '.' + v.ext, n: Number(v.chars || 0).toLocaleString(I18N.language || 'en-GB'), why: String(v.note || '').replace(/^could not read [^:]*: ?/, '')};
  switch (v.note_code) {
    case 'read': return tr('set.cvs.note_read', f);
    case 'little': return tr('set.cvs.note_little');
    case 'little_pdf': return tr('set.cvs.note_little_pdf');
    case 'fail': return tr('set.cvs.note_fail', f);
    case 'none': return tr('set.cvs.note_none');
  }
  return v.note;
}
// ---- Your CVs, managed here (stage B2): list, add, replace, rename, make main, remove (to cvs\trash, with Undo), what it is for, which jobs it went to.
let cvRows = null, cvTrash = [], cvMsg = '';
function loadCvs() {
  if (loadCvs.busy) return; loadCvs.busy = true;
  window.JF_CTL.post('/api/cvs/list', {}).then(r => { cvRows = r.cvs || []; cvTrash = r.trash || []; if (r.error) cvMsg = r.error;
      if (r.versions) { D.cvs = r.versions; render(); } })      // R11-2: the Decide cards read D.cvs; without this they keep the list the page was built with
    .catch(err => { jfWarn('reading your CVs', err); cvRows = []; cvMsg = tr('set.cvs.err_list'); })
    .finally(() => { loadCvs.busy = false; const s = document.getElementById('mj-cvs'); if (s) s.innerHTML = cvsHtml(); });
}
// R126-3: a file in the removed list is named with a date stamp on disk ('20261126-232515 cv-main.txt'): show the name and a readable date
function cvTrashLabel(t) {
  const m = /^(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)(?:-\d+)? (.+)$/.exec(String(t));
  return m ? tr('set.cvs.trash_item', {name: m[7], date: niceDate(`${m[1]}-${m[2]}-${m[3]}`) + ' ' + m[4] + ':' + m[5]}) : String(t);
}
function cvAct(act, body, done) {
  return window.JF_CTL.post('/api/cvs/' + act, body).then(r => {
    if (r && r.error) { cvMsg = r.error; if (r.exists && body.data) { if (confirm(r.error + '\n' + tr('set.cvs.replace_old'))) return cvAct('add', Object.assign({}, body, {replace: true}), done); } }
    else { cvMsg = ''; if (done) done(r); }
    cvRows = null; const s = document.getElementById('mj-cvs'); if (s) s.innerHTML = cvsHtml();
  }).catch(err => jfWarn('changing your CVs', err));
}
function cvPick(file, replace) {
  const f = file && file.files && file.files[0]; if (!f) return;
  const rd = new FileReader();
  rd.onload = () => cvAct('add', {name: f.name, data: String(rd.result).split(',')[1] || '', replace: !!replace}, () => toast(tr('set.cvs.added', {name: f.name}), null));
  rd.onerror = () => jfWarn('reading the chosen file', rd.error);
  rd.readAsDataURL(f); file.value = '';
}
function cvsManageHtml() {
  if (cvRows === null) { loadCvs(); return `<p class="when">${esc(tr('set.cvs.reading'))}</p>`; }
  const title = k => { const j = (D.jobs || []).find(x => x.key === k); return j ? `${j.title} (${j.employer || ''})` : k; };
  const rows = cvRows.map((v, i) => `<tr><td><b>${esc(v.name)}</b>${v.main ? ` <span class="chip good">${esc(tr('set.cvs.main'))}</span>` : ''}<div class="when">${esc(v.ext.toUpperCase())}${v.note ? ' - ' + esc(cvNote(v)) : ''}</div></td>
    <td><span class="when">${v.purpose ? esc(v.purpose) : ''}</span> <button class="btn small" data-cvact="purpose" data-i="${i}">${esc(tr('set.cvs.what_for'))}</button></td>
    <td>${v.jobs.length ? `<details><summary>${esc(v.jobs.length === 1 ? tr('set.cvs.job_one', {n: 1}) : tr('set.cvs.job_many', {n: v.jobs.length}))}</summary><ul>${v.jobs.map(k => `<li>${esc(title(k))}</li>`).join('')}</ul></details>` : `<span class="when">${esc(tr('set.cvs.none_yet'))}</span>`}</td>
    <td class="cvbtns">${v.main ? '' : `<button class="btn small" data-cvact="main" data-i="${i}">${esc(tr('set.cvs.make_main'))}</button> `}<button class="btn small" data-cvact="rename" data-i="${i}">${esc(tr('set.cvs.rename'))}</button>
     <button class="btn small" data-cvact="replace" data-i="${i}" >${esc(tr('set.cvs.replace'))}</button>
     ${v.main ? '' : `<button class="btn small" data-cvact="remove" data-i="${i}" >${esc(tr('set.cvs.remove'))}</button>`}</td></tr>`).join('');
  return `${cvMsg ? `<p class="problem" role="alert">${esc(cvMsg)}</p>` : ''}
   ${cvRows.length ? `<table class="act"><tr><th>${esc(tr('set.cvs.col_cv'))}</th><th>${esc(tr('set.cvs.col_for'))}</th><th>${esc(tr('set.cvs.col_sent'))}</th><th></th></tr>${rows}</table>` : `<p class="when">${esc(tr('set.cvs.no_cv'))}</p>`}
   <input type="file" id="cv-file" accept=".pdf,.docx,.txt" hidden><input type="file" id="cv-replace" accept=".pdf,.docx,.txt" hidden>
   <button class="btn primary" id="cv-add" >${esc(tr('set.cvs.add'))}</button>
   ${cvTrash.length ? `<details><summary class="when">${esc(tr('set.cvs.trash', {n: cvTrash.length}))}</summary>${cvTrash.map(t => `<div>${esc(cvTrashLabel(t))} <button class="btn small" data-cvtrash="${esc(t)}">${esc(tr('set.cvs.bring_back'))}</button></div>`).join('')}</details>` : ''}`;
}
function cvWordsLabel(v) {      // R126-4: the main CV is headed in the page language, a version named by its own file keeps its name
  return v.main && !/\([^)]+\)/.test(String(v.file).replace(/^.*[\/]/, '').replace(/\.[^.]+$/, '')) ? tr('set.cvs.main_label') : v.label;
}

function cvsHtml() {
  const vs = D.cvs || [];
  const readable = vs.filter(v => v.chars > 0);
  const words = readable.length > 1 ? readable.filter(v => v.top && v.top.length) : [];
  if (window.JF_CTL) return `<h3>${ICON.done}${esc(tr('set.cvs.title'))}</h3>
   ${cvsManageHtml()}
   <button class="btn" id="cvs-reread" title="${esc(tr('set.cvs.reread_tip'))}">${esc(tr('set.cvs.reread'))}</button> <button class="btn" id="cvs-seed" title="${esc(tr('set.cvs.seed_tip'))}">${esc(tr('set.cvs.seed'))}</button>
   ${words.length ? '<details id="cv-words-only"><summary class="when">' + esc(tr('set.cvs.words_only')) + '</summary>' +
     words.map(v => '<p><b>' + esc(cvWordsLabel(v)) + '</b>: ' + esc(v.top.slice(0, 10).join(', ')) + '</p>').join('') + '</details>' : ''}`;
  return `<h3>${ICON.done}${esc(tr('set.cvs.title'))}</h3>
   ${vs.length ? `<table class="act"><tr><th>${esc(tr('set.cvs.col_cv'))}</th><th>${esc(tr('set.cvs.col_file'))}</th><th>${esc(tr('set.cvs.col_words'))}</th></tr>${vs.map(v => `<tr><td><b>${esc(cvLabel(v.file))}</b>${v.main ? ` <span class="chip good">${esc(tr('set.cvs.main'))}</span>` : ''}</td><td>${esc(v.file)}</td>
     <td>${v.top.length ? esc(v.top.slice(0, 10).join(', ')) : `<span class="when">${esc(tr('set.cvs.none_yet'))}</span>`}</td></tr>`).join('')}</table>` : `<p class="when">${esc(tr('set.cvs.no_cv_found'))}</p>`}`;
}
// ---- Your cities (stage B2 Places editor, jf/places.py): add or remove a city, its spellings and the commuter towns. Takes effect at the next search.
let plRows = null, plMsg = '', plNote = '', plForm = {};   // plForm: what you typed, kept when an add is refused (P0 walk: a refusal emptied the boxes)
function loadPlaces() {
  if (loadPlaces.busy) return; loadPlaces.busy = true;
  window.JF_CTL.post('/api/places/list', {}).then(r => { plRows = r.places || []; })
    .catch(err => { jfWarn('reading your cities', err); plRows = []; plMsg = tr('set.pl.list_failed'); })
    .finally(() => { loadPlaces.busy = false; const s = document.getElementById('mj-places'); if (s) s.innerHTML = placesHtml(); });
}
function plAct(act, body, done) {
  return window.JF_CTL.post('/api/places/' + act, body).then(r => {
    if (r && r.error) plMsg = r.error; else { plMsg = ''; plNote = (r.result && r.result.note) || ''; if (act === 'add') plForm = {}; if (done) done(r); }
    plRows = null; const s = document.getElementById('mj-places'); if (s) s.innerHTML = placesHtml();
    if (!(r && r.error) && window.JF_CTL && cov.r !== null) { cov.r = null; covLoad(); }       // R71-4: 'Where Job Finder looks' follows the cities at once, not after a reload
  }).catch(err => jfWarn('changing your cities', err));
}
function placesHtml() {
  if (!window.JF_CTL) return '';
  if (plRows === null) { loadPlaces(); return `<h3>${tr('set.pl.title')}</h3><p class="when">${tr('set.reading')}</p>`; }
  return `<h3>${tr('set.pl.title')}</h3>
   ${plMsg ? `<p class="problem" role="alert">${esc(plMsg)}</p>` : ''}${plNote ? `<p class="when">${esc(plNote)}</p>` : ''}
   ${plRows.length ? `<table class="act"><tr><th>${tr('set.pl.th_city')}</th><th>${tr('set.pl.th_spellings')}</th><th>${tr('set.pl.th_commuter')}</th><th></th></tr>${plRows.map((p, i) => `<tr><td><b>${esc(p.city)}</b><div class="when">${esc(countryName(p.country))}${p.known_country ? '' : tr('set.pl.no_pack')}</div></td>
     <td>${esc(p.variants.join(', ')) || `<span class="when">${tr('set.none')}</span>`}</td><td>${esc(p.commute.join(', ')) || `<span class="when">${tr('set.none')}</span>`}</td>
     <td><button class="btn small" data-plact="edit" data-i="${i}">${tr('set.pl.change_names')}</button> <button class="btn small" data-plact="radius" data-i="${i}">${p.radius_km ? esc(tr('set.pl.radius_value', {km: p.radius_km})) : esc(tr('set.pl.radius_change'))}</button> <button class="btn small" data-plact="remove" data-i="${i}" title="${tr('set.pl.remove_tip')}">${tr('set.remove')}</button></td></tr>`).join('')}</table>` : `<p class="when">${tr('set.pl.none_yet')}</p>`}
   <p class="when">${esc(tr('set.pl.scopes'))}</p>
   <div class="plform"><label>${tr('set.pl.th_city')} <input id="pl-city" type="text" maxlength="60" placeholder="${tr('set.pl.ph_city')}" value="${esc(plForm.city || '')}"></label>
    <label>${tr('set.pl.country')} <input id="pl-country" type="text" maxlength="60" placeholder="${tr('set.pl.ph_country')}" value="${esc(plForm.country || '')}"></label>
    <label>${tr('set.pl.th_spellings')} <input id="pl-var" type="text" placeholder="${tr('set.pl.ph_spellings')}" value="${esc(plForm.variants || '')}"></label>
    <label>${tr('set.pl.th_commuter')} <input id="pl-com" type="text" placeholder="${tr('set.pl.ph_commuter')}" value="${esc(plForm.commute || '')}"></label>
    <label>${esc(tr('set.pl.radius_change'))} <input id="pl-radius" type="number" min="1" max="500" step="1" value="${esc(plForm.radius || '')}"></label>
    <button class="btn primary" id="pl-add">${tr('set.pl.add_city')}</button></div>`;
}
// ---- Tailor CV (jf/tailor.py): the essence of one advert -> one question at a time (Yes / Similar / No / Skip, keys 1-4) -> a new CV.
// The wording box under each question starts as a SUGGESTION (the question in the CV's voice, or what you saved last time); what is in the box
// when you press the key is YOUR wording and is the only thing written into the CV. Answers are kept in answer_bank.db: the same question comes back
// answered; a near match only suggests (it shows the question you answered). A Skip is asked again.
const tl = {open: false, key: '', stage: 'load', items: [], i: 0, ans: [], cv: '', res: null, err: '', info: null, tok: 0, at: 0, back: null};
const TL_ANS = [['yes', 'tlp.ans.yes', '1'], ['similar', 'tlp.ans.similar', '2'], ['no', 'tlp.ans.no', '3'], ['skip', 'tlp.ans.skip', '4']];
const tlAnsName = a => ({yes: tr('tlp.ans.yes'), similar: tr('tlp.ans.similar'), no: tr('tlp.ans.no'), skip: tr('tlp.ans.skip')})[a] || a;
const TL_PAST = {driven: 'drove', grown: 'grew', run: 'ran', given: 'gave', known: 'knew', taken: 'took', done: 'did', seen: 'saw', begun: 'began'};
function tailorVoice(t) {          // 'driven new-logo growth' -> 'drove new-logo growth' (a suggestion for the wording box only)
  const m = String(t || '').match(/^(\S+)([\s\S]*)$/); if (!m) return '';
  const w = m[1], lw = w.toLowerCase();
  return (TL_PAST[lw] || (w.slice(1) === w.slice(1).toLowerCase() ? lw : w)) + m[2];
}
// What the wording box starts with. Your own earlier press for this question (after Back) wins; a saved wording is used only for the SAME question
// (exact): a near match goes in only when you press 'Use it for this question', never by pressing Yes. Else the box is EMPTY: the AI's phrase is only a grey
// hint (placeholder) that goes in when you press 'Use the suggestion' (18 Nov 2026: no AI words in your CV unless you chose them).
// A saved wording that is only the question turned into a suggestion (an earlier version pre-filled the box with it, so it may be in the bank) is not
// your wording: it counts as empty.
function tailorSavedWording(it) {
  const w = String((it.saved && it.saved.wording) || '').trim(), same = s => String(s || '').trim().toLowerCase();
  return !w || same(w) === same(tailorVoice(it.ask)) || same(w) === same(it.ask) ? '' : w;
}
function tailorPrefill(it) {
  const mine = tl.ans[tl.i];
  if (mine && mine.ask === it.ask && ['yes', 'similar'].includes(mine.answer)) return mine.wording;
  return it.saved && it.saved.exact && ['yes', 'similar'].includes(it.saved.answer) ? tailorSavedWording(it) : '';
}
function tailorEl() {
  let el = document.getElementById('tailor');
  if (!el) { el = document.createElement('div'); el.id = 'tailor'; el.className = 'tailor'; el.tabIndex = -1; el.setAttribute('role', 'dialog'); el.setAttribute('aria-modal', 'true'); el.setAttribute('aria-label', tr('tailor.title')); document.body.appendChild(el); }
  return el;
}
// Answers given so far are kept in this tab's sessionStorage (not the answer bank: that one only holds answers you pressed), so Escape, Close or a page
// reload part-way through does not lose them; opening the same job again offers to carry on. Cleared when the CV is built or you choose Start again.
const TL_STORE = 'jobfinder-tailor';
function tailorKeep() {
  try {
    if (!tl.items.length || !tl.ans.filter(Boolean).length) sessionStorage.removeItem(TL_STORE);
    else sessionStorage.setItem(TL_STORE, JSON.stringify({key: tl.key, items: tl.items, ans: tl.ans, i: tl.i, cv: tl.cv, cvBy: tl.cvBy, cvWas: tl.cvWas,
      cover: tl.cover, coverNote: tl.coverNote, at: Date.now()}));     // what chose the CV, so step 2's reason is still true after a reload
  } catch (e) { jfWarn('keeping your Tailor CV answers in this tab', e); }
}
function tailorKept(key) {
  try {
    const s = JSON.parse(sessionStorage.getItem(TL_STORE) || 'null');
    return s && s.key === key && Array.isArray(s.items) && Array.isArray(s.ans) && s.ans.filter(Boolean).length && s.i <= s.items.length ? s : null;
  } catch (e) { jfWarn('reading your kept Tailor CV answers', e); return null; }
}
function tailorForget() { try { sessionStorage.removeItem(TL_STORE); } catch (e) { jfWarn('clearing your kept Tailor CV answers', e); } }
const TL_SLOW_MS = 60000, TL_MAXW = 6;        // TL_MAXW = tailor.MAX_STRENGTHS: the server keeps this many wordings (a test keeps the two equal)
function tailorSlow(tok) { if (tl.tok !== tok || !tl.open || tl.stage !== 'load') return; tl.slow = true; tailorDraw(); }
function tailorStart(key, claude, fresh, common) {
  const tok = ++tl.tok;
  Object.assign(tl, {claude: !!claude, open: true, key, stage: 'load', items: [], i: 0, ans: [], res: null, err: '', info: null, slow: false, cover: {}, coverNote: '', note: '', same: null, sameNone: false, sameFor: ''});
  const j = D.jobs.find(x => x.key === key); tl.cv = key && j ? cvChosen(j) || ((D.cvs || []).find(v => v.main) || {}).file || '' : '';
  // what chose it, so step 2 can say so truthfully (P0 review: the line said 'main CV, or the best fit by its words' whatever chose it)
  tl.cvBy = !(key && j) ? '' : (marks[key] || {}).cv ? 'card' : j.cv && j.cv.pick ? 'rec' : 'main'; tl.cvWas = '';
  const kept = fresh ? null : tailorKept(key);
  if (kept) { tl.stage = 'resume'; tl.kept = kept; tailorDraw(); return; }
  tailorDraw();
  const slowTimer = setTimeout(() => tailorSlow(tok), TL_SLOW_MS);
  const request = () => key && !common ? window.JF_CTL.post('/api/tailor/essence', {key, use_claude: !!claude}) : window.JF_CTL.post('/api/tailor/seed', key ? {key} : {});
  // The server can read a pasted advert once its saved snapshot is acknowledged.
  const call = j && j.added && j.carried ? syncMarksNow().then(r => {
    if (tl.tok !== tok || !tl.open || (r && r.stale)) return null;
    return request();
  }) : request();
  call.then(r => {
    clearTimeout(slowTimer);
    if (tl.tok !== tok || !tl.open || !r) return;
    if (r.paste) { tl.stage = 'paste'; tl.paste = r.paste; tl.pasteErr = r.paste_error || ''; tl.copied = false; }      // AI.1 / S81: ai.mode 'paste': the person copies the request into their own app
    else if (r.error) { tl.stage = 'err'; tl.err = r.error; tl.info = r; tl.cloud = r.cloud || null; } else { tl.canClaude = !!r.can_claude; tl.cloud = r.cloud || null; tl.items = r.items || []; tl.note = r.note || ''; tl.cover = r.cover || {}; tailorDefaultCv(); tl.stage = tl.items.length ? 'ask' : 'err'; if (!tl.items.length) tl.err = tr('tlp.err_nothing'); }
    tailorDraw();
  }).catch(err => { clearTimeout(slowTimer); if (tl.tok !== tok) return; jfWarn('reading the questions for Tailor CV', err); tl.stage = 'err'; tl.err = tr('tlp.err_unreached'); tl.info = null; tailorDraw(); });
}
const tailorOpen = key => { tl.back = document.activeElement; tailorStart(key, false); const el = tailorEl(); el.focus({preventScroll: true}); };
const tailorOpenSeed = () => { tl.back = document.activeElement; tailorStart('', false); tailorEl().focus({preventScroll: true}); };
function tailorClose() { tl.open = false; tl.tok++; const el = document.getElementById('tailor'); if (el) el.hidden = true; if (tl.back && tl.back.focus) tl.back.focus({preventScroll: true}); }
function tailorReturn(saved) {
  const {session, scroll} = saved, tok = tl.tok + 1;
  const back = [...document.querySelectorAll('[data-tailor]')].find(el => el.dataset.tailor === session.key);
  Object.assign(tl, session, {tok, back});
  tailorDraw();
  const el = tailorEl(); el.scrollTop = scroll;
  el.querySelector('[data-tl="checksend"]')?.focus({preventScroll: true});
}
function tailorAnswer(answer, wording, origin) {
  const it = tl.items[tl.i]; if (!it || tl.stage !== 'ask') return;
  let w = (wording || '').trim();
  if (answer === 'no' || answer === 'skip') w = '';
  if (answer === 'similar' && w === tailorVoice(it.ask)) w = '';      // 'similar' never puts the question's own words in your CV: only wording you wrote
  const field = document.getElementById('tl-w');
  const wordingSource = origin || field?.dataset?.wordingSource || 'typed';
  tl.ans[tl.i] = {ask: it.ask, answer, wording: w, wording_source: wordingSource, their_words: it.their_words || '', must: it.must};
  window.JF_CTL.post('/api/tailor/answer', {ask: it.ask, answer, wording: w}).then(r => { if (r && r.ok === false) { jfWarn('saving an answer in the answer bank', new Error('the bank did not keep it')); toast(tr('tlp.toast_bank'), null); } })
    .catch(err => jfWarn('saving an answer in the answer bank', err));
  bankRows = null;
  tl.i++; if (tl.i >= tl.items.length) tl.stage = tl.key ? 'pick' : 'seeddone';
  if (tl.stage === 'seeddone') tailorForget(); else tailorKeep();
  tailorDraw();
}
// The base CV starts as the one that already says more of what THIS advert asks (words of each question found in the CV); a tie keeps the recommender's
// pick (cvChosen). Benchmark on 24 adverts: the word-count recommender agreed with this on only 4 of 12 jobs where one CV covered more. You can still press any CV.
function tailorDefaultCv() {
  const c = tl.cover || {}, docx = (D.cvs || []).filter(v => /\.docx$/i.test(v.file) && v.file in c);
  tl.coverNote = '';
  if (docx.length < 2) return;
  const best = Math.max(...docx.map(v => c[v.file])), top = docx.filter(v => c[v.file] === best);
  if (top.length !== 1 || top[0].file === tl.cv) return;
  const was = docx.find(v => v.file === tl.cv);
  tl.cv = top[0].file; tl.cvBy = 'cover';
  tl.coverNote = tr('tlp.cover_says', {best, n: tl.items.length}) + (was ? tr('tlp.cover_was', {was: cvWordsLabel(was), c: c[was.file]}) : '');      // the reason as a phrase: step 2 puts it after 'is pre-selected because'
}
function tailorResume() {
  const k = tl.kept; if (tl.stage !== 'resume' || !k) return;
  Object.assign(tl, {items: k.items, ans: k.ans, i: k.i, cv: k.cv || tl.cv, stage: k.i >= k.items.length ? 'pick' : 'ask'});
  // the kept reason goes with the kept CV; answers kept before 18 Nov have none, so the line then says only what is sure
  if (k.cv) Object.assign(tl, {cvBy: k.cvBy || 'kept', cvWas: k.cvWas || '', cover: k.cover || {}, coverNote: k.coverNote || ''});
  tl.kept = null; tailorDraw();
}
// 'Use it' applies the saved answer exactly as it was saved: its own wording (which may be empty), never the question turned into a suggestion
function tailorUseSaved() { const it = tl.items[tl.i]; if (it && it.saved) tailorAnswer(it.saved.answer, it.saved.answer === 'yes' || it.saved.answer === 'similar' ? tailorSavedWording(it) : '', 'saved'); }
function tailorAllSaved() {                // only answers to exactly the same question; a near match is never applied unread
  while (tl.stage === 'ask' && tl.items[tl.i] && tl.items[tl.i].saved && tl.items[tl.i].saved.exact) tailorUseSaved();
}
// Step 2 always has a Word CV pressed when there is one (P0 review: a PDF or no pick left Build enabled and the server refused it only
// after the questions). The CV chosen for the job wins when it is a Word file; else the main Word CV; else the first Word CV.
function tailorWordCv() {
  const docx = tailorCvs();
  if (!docx.length || docx.some(v => v.file === tl.cv)) return docx;
  tl.cvWas = tl.cv; tl.cv = (docx.find(v => v.main) || docx[0]).file; tl.cvBy = 'word'; tl.coverNote = '';
  return docx;
}
// why the pressed CV is the one pressed, said from what really chose it; labels are escaped here
function tailorCvWhy(cur, docx) {
  const c = tl.cover || {}, n = tl.items.length, have = docx.filter(v => v.file in c);
  const best = have.length ? Math.max(...have.map(v => c[v.file])) : -1, tops = have.filter(v => c[v.file] === best);
  const says = cur.file in c ? tr('tlp.cover_says', {best: esc(c[cur.file]), n}) : '';
  if (tl.cvBy === 'you') return tr('tlp.why_you') + (says ? '; ' + says : '');
  if (tl.cvBy === 'cover' && tl.coverNote) return esc(tl.coverNote);
  if (tl.cvBy === 'word') return (!tl.cvWas ? tr('tlp.why_word_none')
    : /\.docx$/i.test(tl.cvWas) ? tr('tlp.why_word_gone', {cv: esc(cvLabel(tl.cvWas))})
    : tr('tlp.why_word_notdocx', {cv: esc(cvLabel(tl.cvWas))})) + (cur.main ? tr('tlp.why_word_main') : tr('tlp.why_word_first'));
  if (tl.cvBy === 'kept') return tr('tlp.why_kept') + (says ? '; ' + says : '');
  const j = D.jobs.find(x => x.key === tl.key) || {};
  const basis = tl.cvBy === 'card' ? tr('tlp.why_card') : tl.cvBy === 'rec' && j.cv && (j.cv.why || []).length ? tr('tlp.why_rec_words', {words: esc(j.cv.why.join(', '))})
    : tl.cvBy === 'rec' ? tr('tlp.why_rec') : cur.main ? tr('tlp.why_main') : tr('tlp.why_first');
  if (says && tops.length > 1 && tops.includes(cur)) return tr('tlp.why_same', {basis, c: esc(c[cur.file]), n});
  return basis + (says ? '; ' + says : '');
}
// J-H3: before Build, ask the server (dry run, nothing written) whether the answers would change the CV at all; if not, the panel says so instead of offering a new CV
function tailorSameCheck() {
  if (!tl.cv || !tl.key || !window.JF_CTL) return;
  const sk = tl.cv + '|' + JSON.stringify(tl.ans.filter(Boolean)) + '|' + !!tl.bridgeOff;
  if (tl.sameFor === sk) return;
  tl.sameFor = sk; tl.same = null; const tok = tl.tok;
  window.JF_CTL.post('/api/tailor/build', {key: tl.key, cv: tl.cv, answers: tl.ans.filter(Boolean), use_bridge: !tl.bridgeOff, dry: true}).then(r => {
    if (tl.tok !== tok || tl.sameFor !== sk) return;
    tl.same = !!(r && r.unchanged); tl.sameNone = !!(r && r.said_nothing); if (tl.same && tl.open && tl.stage === 'pick') tailorDraw();
  }).catch(err => jfWarn('checking whether the CV would change', err));
}
// R101-3: the made file keeps its job's title and employer, so Made for jobs can name the job after the last search no longer lists it
function tailoredMark(key, name, cv) { const j = D.jobs.find(x => x.key === key) || {}; return {name, at: localDay(new Date()), cv, title: j.title || '', employer: j.employer || ''}; }
function tailorBuild() {
  if (!tailorCvs().some(v => v.file === tl.cv)) return;      // Enter in step 2 with no Word CV pressed: nothing to build from
  tl.stage = 'build'; tailorDraw(); const tok = tl.tok;
  const bkey = tl.key, bcv = tl.cv;
  window.JF_CTL.post('/api/tailor/build', {key: tl.key, cv: tl.cv, answers: tl.ans.filter(Boolean), use_bridge: !tl.bridgeOff}).then(r => {
    if (tl.tok !== tok) {          // closed while it was being built: the file is saved, so say so on the job card and drop the kept answers (no duplicate on reopening)
      if (!r.error && r.name) {
        const m = marks[bkey] || (marks[bkey] = {}); m.tailored = tailoredMark(bkey, r.name, bcv); m.t = Date.now(); save(); tailorForget(); render();
        if (tl.open && tl.key === bkey && tl.stage === 'resume') { tl.kept = null; tailorStart(bkey, false, true); }     // reopened meanwhile: the old answers are gone, so no second file from them
        toast(tr('tlp.toast_saved'), null);
      } else if (r.error) toast(tr('tlp.toast_fail', {error: r.error}), null);
      return;
    }
    if (r.unchanged) { tl.same = true; tl.sameNone = !!r.said_nothing; tl.stage = 'pick'; } else if (r.error) { tl.stage = 'err'; tl.err = r.error; tl.info = {back: 'pick'}; } else {
      tl.res = r; tl.stage = 'result'; tailorForget();
      const m = marks[tl.key] || (marks[tl.key] = {}); m.tailored = tailoredMark(tl.key, r.name, tl.cv); m.t = Date.now(); save();   // kept with your marks: the application row says which CV went out
    }
    tailorDraw();
  }).catch(err => { if (tl.tok !== tok) return; jfWarn('building the tailored CV', err); tl.stage = 'err'; tl.err = tr('tlp.err_build'); tl.info = {back: 'pick'}; tailorDraw(); });
}
function tailorFolder() {            // the server opens its own fixed folder; the page sends no path
  window.JF_CTL.post('/api/tailor/openfolder', {}).then(r => { if (!r.ok) toast(r.error || tr('tlp.err_folder'), null); })
    .catch(err => { jfWarn('opening the cv-tailored folder', err); toast(tr('tlp.err_noanswer'), null); });
}
// The re-draw replaces the pressed button, so keyboard focus moves to the answer line of that job (P0 review: it fell to the page top);
// when the answer arrives it goes back to the line only if it was still there (or nowhere) BEFORE the re-draw: focus you moved
// elsewhere is not taken away (the re-draw itself drops focus on any card, so this must be read before render()).
const cvWhyOnLine = key => { const a = document.activeElement; return !a || a === document.body || !!(a.dataset && a.dataset.cvwhyline === key); };
function cvWhyFocus(key) {
  const line = Array.from(document.querySelectorAll('[data-cvwhyline]')).find(x => x.dataset.cvwhyline === key);
  if (line) line.focus({preventScroll: true});
}
function cvWhyAsk(key) {             // 'Which CV says more?': read the advert, count what each CV says, show one line (never run for every job)
  if (cvWhyBusy.has(key)) return;
  cvWhyBusy.add(key); cvWhy[key] = tr('tlp.cvwhy_reading'); render(); cvWhyFocus(key);
  const done = text => { const back = cvWhyOnLine(key); cvWhyBusy.delete(key); cvWhy[key] = text; render(); if (back) cvWhyFocus(key); };
  window.JF_CTL.post('/api/tailor/recommend', {key}).then(r => {
    done(r.error ? r.error : r.few ? tr('tlp.cvwhy_few')
      : r.tie ? tr('tlp.cvwhy_tie') : r.why ? tr('tlp.cvwhy_rec', {cv: cvLabel(r.pick), why: r.why}) : tr('tlp.cvwhy_none'));
  }).catch(err => { jfWarn('asking which CV says more of an advert', err); done(tr('tlp.err_noanswer')); });
}
function tailorDownload() {
  const r = tl.res; if (!r || !r.b64) return;
  const bin = atob(r.b64), u8 = new Uint8Array(bin.length); for (let k = 0; k < bin.length; k++) u8[k] = bin.charCodeAt(k);
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([u8], {type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}));
  a.download = r.name; document.body.appendChild(a); a.click(); a.remove();
}
function tailorDraw() {
  const el = tailorEl(); el.hidden = !tl.open; if (!tl.open) return;
  const j = tl.key ? (D.jobs.find(x => x.key === tl.key) || {title: '', employer: ''}) : {title: tr('tlp.seed_title'), employer: ''};
  const head = `<div class="tlhead"><div><h3 class="tltitle">${esc(tr('tailor.title'))}</h3><span class="when"> ${esc(j.title)}${j.employer ? ' · ' + esc(j.employer) : ''}</span></div><button class="btn small" data-tl="close" title="${esc(tr('tailor.close_tip'))}">${esc(tr('tailor.close'))}</button></div>`;
  let body = '';
  if (tl.stage === 'load') body = tl.slow
    ? `<p class="when" role="status" data-tlfocus>${esc((tl.claude ? tr('tlp.slow_claude') : tr('tlp.slow_local')) + ' ' + tr('tlp.slow_wait'))}</p>`
    : `<p class="when" role="status" data-tlfocus>${esc(tl.key ? tr('tlp.reading_advert') : tr('tlp.getting_q'))}</p>`;
  else if (tl.stage === 'resume') {
    const k = tl.kept || {items: [], ans: []}, n = k.ans.filter(Boolean).length;
    body = `<h3 data-tlfocus>${esc(tr('tlp.resume_h'))}</h3><p>${esc(tr('tlp.resume_p', {n, total: k.items.length}))}</p>
     <div class="tlbtns"><button class="btn primary" data-tl="resume">${esc(tr('tlp.resume_go'))}</button><button class="btn" data-tl="fresh">${esc(tr('tlp.resume_fresh'))}</button></div>`;
  } else if (tl.stage === 'paste') { body = pasteHtml();
  } else if (tl.stage === 'claudeyes') {      // R56-5/6: the yes comes before anything is sent, and says what goes and what it costs
    const cl = tl.cloud || {label: 'Claude', cost: tr('tlp.cloud_default_cost')};
    body = `<p data-tlfocus><b>${esc(tr('tlp.send_q', {who: cl.label}))}</b></p><ul><li>${esc(tr('tlp.send_1'))}</li><li>${esc(tr('tlp.send_2'))}</li>
     <li>${esc(tr('tlp.send_3', {who: cl.label, cost: cl.cost}))}</li><li>${esc(tr('tlp.send_4'))}</li></ul>
     <div class="tlbtns"><button class="btn primary" data-tl="claudego">${esc(tr('tlp.send_yes'))}</button><button class="btn" data-tl="claudeno">${esc(tr('tlp.send_no'))}</button></div>`;
  } else if (tl.stage === 'err') {
    const i = tl.info || {};
    const calm = !!i.common && i.back !== 'pick';      // R61-9: no AI chosen is an expected state, not a fault: a quiet note and the way on as the main button
    body = `<p class="${calm ? 'when' : 'problem'}" role="${calm ? 'status' : 'alert'}" data-tlfocus>${esc(tl.err)}</p><div class="tlbtns">
      ${i.back === 'pick' ? `<button class="btn primary" data-tl="backpick">${esc(tr('tlp.back'))}</button>` : calm ? '' : `<button class="btn primary" data-tl="retry">${esc(tr('tlp.retry'))}</button>`}
      ${i.common ? `<button class="btn${calm ? ' primary' : ''}" data-tl="common">${esc(tr('tlp.common'))}</button>` : ''}
      ${i.can_claude ? `<button class="btn" data-tl="claude" aria-describedby="tl-cl">${esc(tr('tlp.use_instead', {who: (i.cloud || {}).label || 'Claude'}))}</button>` : ''}</div>
      ${i.can_claude ? `<p class="when" id="tl-cl">${esc(tr('tlp.use_instead_note', {who: (i.cloud || {}).label || 'Claude', cost: (i.cloud || {}).cost || tr('tlp.cloud_default_cost')}))}</p>` : ''}
      ${i.claude_possible && !i.can_claude ? `<p class="when">${esc(tr('tlp.backup'))}</p>` : ''}`;
  } else if (tl.stage === 'ask') {
    const it = tl.items[tl.i], n = tl.items.length, sv = it.saved, exact = sv && sv.exact, ansName = sv ? tlAnsName(sv.answer) : '';
    const exactN = tl.items.slice(tl.i).filter(x => x.saved && x.saved.exact).length;
    const previous = tl.ans[tl.i], prefill = tailorPrefill(it);
    const origin = previous && previous.ask === it.ask && prefill === previous.wording ? previous.wording_source || 'tailor_answer' : prefill ? 'saved' : 'typed';
    body = `<div class="tlprog">${esc(tr('tlp.progress', {i: tl.i + 1, n}))}</div><div class="tlbar"><i style="width:${100 * tl.i / n}%"></i></div>
     <div class="tlq" aria-live="polite">${tl.key ? (tl.items.some(x => x.must) ? `<span class="chip ${it.must ? 'warn' : ''}">${esc(it.must ? tr('tlp.insist') : tr('tlp.nice'))}</span>` : '') :(tl.note ? `<span class="chip">${esc(tl.note)}</span>` : '')}
      <h3 data-tlfocus>${esc(tr('tlp.question', {i: tl.i + 1, n, ask: it.shown || it.ask}))}</h3>${it.their_words ? `<p class="when">${esc(tr('tlp.advert_says'))} <i>${esc(it.their_words)}</i></p>` : ''}${tl.canClaude && tl.key && !tl.claude && tl.i === 0 ? `<p class="when"><button class="linkbtn" data-tl="claude">${esc(tr('tlp.read_with', {who: (tl.cloud || {}).label || 'Claude'}))}</button> ${esc(tr('tlp.asks_first'))}</p>` : ''}</div>
     ${tl.ans[tl.i] && tl.ans[tl.i].ask === it.ask ? `<div class="tlsaved">${esc(tr('tlp.answered_now'))} <b>${esc(tlAnsName(tl.ans[tl.i].answer))}</b>${tl.ans[tl.i].wording ? ' - ' + esc(tl.ans[tl.i].wording) : ''}. ${esc(tr('tlp.press_change'))}</div>` : ''}
     ${sv ? `<div class="tlsaved">${esc(exact ? tr('tlp.saved_exact') : tr('tlp.saved_similar', {q: sv.ask}))}: <b>${esc(ansName)}</b>${sv.wording ? ' - ' + esc(sv.wording) : ''}
        <button class="btn small ok" data-tl="saved">${esc(exact ? tr('tlp.use_it') : tr('tlp.use_it_q'))}</button>${exact && exactN > 1 ? ` <button class="btn small" data-tl="allsaved">${esc(tr('tlp.use_all', {n: exactN}))}</button>` : ''}</div>` : ''}
     <div class="tlbtns">${TL_ANS.map(a => `<button class="btn${a[0] === 'yes' ? ' primary' : ''}" data-tl="ans" data-a="${a[0]}"><kbd>${a[2]}</kbd> ${esc(tlAnsName(a[0]))}</button>`).join('')}</div>
     <label class="tlw">${esc(tr('tlp.wording') + ' ' + tr('tlp.wording_2'))}
      <input id="tl-w" maxlength="400" data-wording-source="${esc(origin)}" value="${esc(prefill)}" placeholder="${esc(tailorVoice(it.ask))}"></label>
     <button class="btn small ghost" data-tl="usehint">${esc(tr('tlp.use_hint'))}</button>
     <div class="tlnav">${tl.i ? '<button class="btn small ghost" data-tl="back">' + esc(tr('tlp.back_key')) + '</button>' : ''}<span class="when">${esc(tr('tlp.keys'))}</span></div>`;
  } else if (tl.stage === 'seeddone') {
    const n = tl.ans.filter(a => a && ['yes', 'similar'].includes(a.answer)).length;
    body = `<h3 data-tlfocus>${esc(tr('tlp.seed_h'))}</h3><p>${esc(tr('tlp.seed_p', {count: tl.ans.filter(Boolean).length, n}))}</p>
     <div class="tlbtns"><button class="btn primary" data-tl="close">${esc(tr('tlp.done'))}</button></div>`;
  } else if (tl.stage === 'pick') {
    const y = tl.ans.filter(a => a && a.answer === 'yes').length, s = tl.ans.filter(a => a && a.answer === 'similar').length, w = tl.ans.filter(a => a && a.wording && ['yes', 'similar'].includes(a.answer)).length;
    const docx = tailorWordCv(), cur = docx.find(v => v.file === tl.cv);
    tailorSameCheck();
    if (tl.same === true) { body = `${tl.sameNone ? `<h3 data-tlfocus>${esc(tr('tlp.same_none_h'))}</h3>` : `<h3 data-tlfocus>${esc(tr('tlp.same_h'))}</h3>`}<p class="when">${esc(tl.sameNone ? tr('tlp.same_none_p') : tr('tlp.same_p'))}</p>
     ${tailorAngleHtml()}
     <div class="tlbtns"><button class="btn primary" data-tl="usecv">${esc(tr('tlp.same_use'))}</button><button class="btn ghost" data-tl="back">${esc(tr('tlp.same_back'))}</button></div>`; }
    else body = `<h3 data-tlfocus>${esc(tr('tlp.counts', {y, s, no: tl.ans.filter(a => a && a.answer === 'no').length}))}</h3>
     <p class="when tlwhy">${esc(tr('tlp.which_cv'))} ${cur ? tr('tlp.preselected', {cv: esc(cur.label === 'Main CV' ? tr('set.cvs.main_cv') : cur.label), why: tailorCvWhy(cur, docx)}) + (docx.length > 1 ? ' ' + esc(tr('tlp.press_another')) : '') : ''}</p>
     ${tailorAngleHtml()}
     <div class="tlbtns">${docx.length ? docx.map(v => `<button class="btn${v.file === tl.cv ? ' on primary' : ''}" data-tl="cv" data-f="${esc(v.file)}"${v.file === tl.cv ? ' aria-pressed="true"' : ' aria-pressed="false"'}>${esc(v.label === 'Main CV' ? tr('set.cvs.main_cv') : v.label)}</button>`).join('') : `<span class="problem">${esc(tr('tlp.no_word_cv'))}</span>`}</div>
     <p class="when">${esc(w ? (w > TL_MAXW ? tr('tailor.pick.line_cap', {max: TL_MAXW, n: w}) + ' ' + tr('tailor.pick.cap_why') : w === 1 ? tr('tailor.pick.line_one') : tr('tailor.pick.line_many', {n: w})) : tr('tailor.pick.line_none'))} ${esc(tr('tailor.pick.moves') + ' ' + tr('tailor.pick.moves_tail'))}</p>
     <div class="tlbtns"><button class="btn primary" data-tl="build"${cur ? '' : ' disabled'}>${esc(tr('tlp.build'))}</button>${cur ? '' : `<span class="when why-off">${esc(tr('tlp.build_why'))}</span>`}<button class="btn ghost" data-tl="back">${esc(tr('tlp.back'))}</button></div>`;
  } else if (tl.stage === 'build') body = `<p class="when" role="status" data-tlfocus>${esc(tr('tlp.building'))}</p>`;
  else if (tl.stage === 'result' && tl.res) {
    body = `<h3 data-tlfocus>${esc(tr('tlp.ready'))}</h3><p><button class="btn primary" data-tl="download">${esc(tr('tlp.download', {name: tl.res.name}))}</button> <button class="btn" data-tl="openfolder" title="${esc(tr('tl.folder_tip'))}">${esc(tr('tl.folder'))}</button> <button class="btn" data-tl="checksend">${esc(tr('tlp.check_send'))}</button> <span class="when">${esc(tr('tlp.enter_dl'))}</span></p>
     ${(tl.res.preview || []).length ? `<div class="tlprev"><b>${esc(tr('tlp.added'))}</b>${tl.res.preview.map(t => `<p>${esc(t)}</p>`).join('')}</div>` : ''}
     <ul class="tlchanges">${(tl.res.changes || []).map(c => `<li>${esc(c)}</li>`).join('')}</ul>
     <p class="when">${esc(tr('tlp.saved_pc'))}</p>`;
  }
  // the way through, always visible (17 Nov 2026: "I do not understand the workflow"): three steps, where you are, and what you get
  const step = tl.stage === 'result' ? 2 : (tl.stage === 'pick' || tl.stage === 'build' || (tl.stage === 'err' && tl.info && tl.info.back === 'pick')) ? 1 : 0;
  // role="list"/"listitem": list-style:none makes some screen readers (Safari VoiceOver) drop the list, and with it 'step 2 of 3' (P0 review)
  const strip = tl.key ? `<ol class="tlsteps" role="list" aria-label="${esc(tr('tailor.steps'))}">${[tr('tailor.step1'), tr('tailor.step2'), tr('tailor.step3')].map((s, n) => `<li role="listitem"${n === step ? ' class="now" aria-current="step"' : n < step ? ' class="past"' : ''}>${s}</li>`).join('')}</ol>
    ${tl.stage === 'ask' || tl.stage === 'load' ? `<p class="when tlpromise">${esc(tl.stage === 'ask' && tl.items && tl.items.length ? tr('tailor.promise_n', {n: tl.items.length}) : tr('tailor.promise_few'))}</p>` : ''}` : '';
  el.innerHTML = head + strip + `<div class="tlbody">${body}</div>`;
  const wording = el.querySelector?.('#tl-w');
  wording?.addEventListener?.('input', () => { wording.dataset.wordingSource = 'typed'; });
  tl.at = Date.now();
  // keyboard focus moves to the new question (or message) after every redraw, so Tab starts from it and a screen reader reads it out;
  // never into the wording box: the number keys must still answer.
  const f = el.querySelector && el.querySelector('[data-tlfocus]'); if (f) { f.tabIndex = -1; f.focus({preventScroll: true}); }
}
// ---- AI.1 / S81: my own Claude or ChatGPT app by copy and paste. Job Finder shows a request made only of the advert's words; the person copies it into their own app and pastes the answer back.
// Nothing here is sent anywhere: the request is the server's (never typed here), Copy writes the clipboard and one log row (no text), Use the answer goes to the task's own route. Every word is the catalogue's (ai.paste.*).
function pasteHtml() {
  const q = tl.paste || {prompt: '', words: 0};
  return `<h3 data-tlfocus>${esc(tr('ai.paste.title'))}</h3><p class="when">${esc(tr('ai.paste.nothing_sent'))}</p>
   <ol class="pastesteps" role="list"><li><label class="when" for="tl-pq">${esc(tr('ai.paste.request'))}</label>
     <textarea id="tl-pq" class="pastebox" readonly rows="6">${esc(q.prompt)}</textarea>
     <p><button class="btn primary" data-tl="pastecopy">${esc(tr('ai.paste.copy'))}</button> <span class="when" id="tl-pcopied" role="status"></span></p>
     <details><summary>${esc(tr('ai.paste.what'))}</summary><p class="when">${esc(tr('ai.paste.what_in', {n: q.words}))}</p><p class="when">${esc(tr('ai.paste.what_not'))}</p></details></li>
    <li><p>${esc(tr('ai.paste.step2'))}</p></li>
    <li><label class="when" for="tl-pa">${esc(tr('ai.paste.answer'))}</label><textarea id="tl-pa" class="pastebox" rows="6" maxlength="20000"></textarea>
     ${tl.pasteErr ? `<p class="problem" role="alert">${esc(tl.pasteErr)}</p>` : ''}</li></ol>
   <div class="tlbtns"><button class="btn primary" data-tl="pasteuse" id="tl-puse" disabled>${esc(tr('ai.paste.use'))}</button><button class="btn" data-tl="close">${esc(tr('ai.paste.cancel'))}</button></div>`;
}
function pasteCopy() {
  const q = tl.paste; if (!q) return;
  const done = () => { const n = document.getElementById('tl-pcopied'); if (n) n.textContent = tr('ai.paste.copied'); const a = document.getElementById('tl-pa'); if (a) a.focus({preventScroll: true}); };
  const box = document.getElementById('tl-pq');
  (navigator.clipboard && navigator.clipboard.writeText ? navigator.clipboard.writeText(q.prompt) : Promise.reject(new Error('no clipboard')))
    .catch(() => { if (box) { box.focus(); box.select(); document.execCommand('copy'); } }).then(done).catch(err => jfWarn('copying the request for your own app', err));
  window.JF_CTL.post('/api/setup/ai/paste', {action: 'copied', task: q.task, prompt: q.prompt}).catch(err => jfWarn('writing the line in What left this PC', err));
}
function pasteUse() {
  const a = document.getElementById('tl-pa'); if (!a || !a.value.trim() || !tl.paste) return;
  const tok = ++tl.tok, text = a.value;
  tl.stage = 'load'; tl.pasteErr = ''; tailorDraw();
  window.JF_CTL.post('/api/tailor/essence', {key: tl.key, pasted: text}).then(r => {
    if (tl.tok !== tok || !tl.open) return;
    if (r.paste) { tl.stage = 'paste'; tl.paste = r.paste; tl.pasteErr = r.paste_error || ''; tailorDraw(); const b = document.getElementById('tl-pa'); if (b) { b.value = text; document.getElementById('tl-puse').disabled = false; b.focus(); } return; }
    if (r.error) { tl.stage = 'err'; tl.err = r.error; tl.info = r; tailorDraw(); return; }
    tl.canClaude = false; tl.cloud = null; tl.items = r.items || []; tl.note = r.note || ''; tl.cover = r.cover || {}; tailorDefaultCv(); tl.stage = tl.items.length ? 'ask' : 'err'; if (!tl.items.length) tl.err = tr('tlp.err_nothing'); tailorDraw();
  }).catch(err => { if (tl.tok !== tok) return; jfWarn('using the pasted answer for Tailor CV', err); tl.stage = 'err'; tl.err = tr('tlp.err_unreached'); tl.info = null; tailorDraw(); });
}
const pasteOnDoc = (kind, fn) => { if (typeof document.addEventListener === 'function') document.addEventListener(kind, fn); };   // a page-script test may stub `document` without listeners
pasteOnDoc('input', e => { if (e.target && e.target.id === 'tl-pa') { const u = document.getElementById('tl-puse'); if (u) u.disabled = !e.target.value.trim(); } });
// The card in Settings > Connections: switch the route on or off. On switches the cloud route off (a key kept in the vault cannot send while this is chosen); Undo puts the earlier mode back.
function pasteCardHtml() {
  if (!aiw.s) return '';
  const on = aiw.s.mode === 'paste';
  return `<section class="mpanel" id="pastecard"><h3>${esc(tr('ai.paste.card_title'))}</h3><p class="when">${esc(tr('ai.paste.card_leaves'))}</p>
   <p class="when">${esc(on ? tr('ai.paste.card_on') : tr('ai.paste.card_isoff'))} <button class="btn${on ? ' ghost' : ''}" data-pastecard="${on ? 'off' : 'on'}">${esc(on ? tr('ai.paste.card_off') : tr('ai.paste.card_use'))}</button></p></section>`;
}
function pasteCardSet(mode, was) {
  window.JF_CTL.post('/api/setup/ai/mode', {mode}).then(r => {
    if (!r || !r.ok) throw new Error('the mode was not kept');
    if (aiw.s) aiw.s.mode = mode;
    toast(mode === 'paste' ? tr('ai.paste.card_done_on') : tr('ai.paste.card_done_off'), () => pasteCardSet(was, mode));
    aiwConnRefresh();
  }).catch(err => jfWarn('switching your own app on or off', err));
}
pasteOnDoc('click', e => {
  const c = e.target.closest && e.target.closest('[data-pastecard]'); if (!c || !window.JF_CTL) return;
  pasteCardSet(c.dataset.pastecard === 'on' ? 'paste' : 'none', (aiw.s && aiw.s.mode) || 'none');
});
function tailorClick(e) {
  const bx = e.target.closest && e.target.closest('[data-tlbridge]'); if (bx && bx.dataset && bx.dataset.tlbridge) { tl.bridgeOff = !bx.checked; tailorDraw(); return true; }       // S12 E18: leave the bridge line off this CV (the page sends only the yes or no; the line itself is read from your own files)
  const b = e.target.closest('[data-tl]'); if (!b) return true;
  const a = b.dataset.tl;
  if ((a === 'ans' || a === 'saved' || a === 'allsaved') && Date.now() - tl.at < 300) return true;     // a double-click answers once, not twice
  if (a === 'close') tailorClose();
  else if (a === 'usecv') { tailorClose(); toast(tr('tlp.same_used'), null); }      // say what happened: nothing was built and the CV is as it was
  else if (a === 'pastecopy') pasteCopy();
  else if (a === 'pasteuse') pasteUse();
  else if (a === 'ans') tailorAnswer(b.dataset.a, (document.getElementById('tl-w') || {}).value);
  else if (a === 'saved') tailorUseSaved();
  else if (a === 'allsaved') tailorAllSaved();
  else if (a === 'back') { if (tl.stage === 'pick') { tl.i = Math.max(0, tl.items.length - 1); tl.stage = 'ask'; tailorDraw(); } else if (tl.i > 0) { tl.i--; tl.stage = 'ask'; tailorDraw(); } }
  else if (a === 'backpick') { tl.stage = 'pick'; tailorDraw(); }
  else if (a === 'resume') tailorResume();
  else if (a === 'fresh') { tailorForget(); tailorStart(tl.key, false, true); }
  else if (a === 'retry') tailorStart(tl.key, false, true);
  else if (a === 'claude') { tl.stage = 'claudeyes'; tailorDraw(); }                 // a question first: nothing is sent by this press
  else if (a === 'claudego') tailorStart(tl.key, true, true);
  else if (a === 'claudeno') { tl.stage = 'err'; tailorDraw(); }
  else if (a === 'common') tailorStart(tl.key, false, true, true);       // no AI: the common questions, for this job, so a CV can still be made (R11-3)
  else if (a === 'cv') { tl.cv = b.dataset.f; tl.cvBy = 'you'; tl.coverNote = ''; tailorKeep(); /* kept: Carry on after a reload keeps your press */ tailorDraw(); const on = document.querySelector('#tailor [data-tl="cv"][aria-pressed="true"]'); if (on) on.focus({preventScroll: true}); }
  else if (a === 'usehint') { const w = document.getElementById('tl-w'), it = tl.items[tl.i]; if (w && it) { w.value = tailorVoice(it.ask); w.dataset.wordingSource = 'suggestion'; w.focus(); } }
  else if (a === 'build') tailorBuild();
  else if (a === 'download') tailorDownload();
  else if (a === 'openfolder') tailorFolder();
  else if (a === 'checksend') { const jobKey = tl.key; if (jobKey) fcOpen(jobKey, true); else { tailorClose(); snd.want = tl.res && tl.res.name; snd.s = null; snd.pdf = ''; snd.res = null; snd.back = null; navPush(); st.tab = 'profile'; stab = 'cvs'; settingsKeep(); render(); window.scrollTo(0, 0); } }
  return true;
}
function tailorKey(e) {
  if (!tl.open) return false;
  if (tl.stage === 'paste' && e.key === 'Enter' && (e.ctrlKey || e.metaKey) && e.target.id === 'tl-pa') { e.preventDefault(); pasteUse(); return true; }
  const tag = (e.target.tagName || '').toLowerCase(), typing = tag === 'input' || tag === 'textarea';
  if (e.key === 'Escape') { if (typing) { e.target.blur(); return true; } tailorClose(); return true; }
  if (e.ctrlKey || e.metaKey || e.altKey || e.key === 'Tab' || e.key === 'Shift' || e.key === 'Control' || e.key === 'Alt') return false;   // browser shortcuts and Tab keep working
  if (typing) {
    if (e.key === 'Enter' && e.target.id === 'tl-w' && tl.stage === 'ask' && !e.repeat) { e.preventDefault(); tailorAnswer('yes', e.target.value); }
    return true;                                         // typing in the box never reaches the page's own shortcuts
  }
  if (e.repeat) return true;                              // a held key answers one question, not all of them
  if (tl.stage === 'ask') {
    const hit = TL_ANS.find(a => a[2] === e.key);
    if (hit) { e.preventDefault(); tailorAnswer(hit[0], (document.getElementById('tl-w') || {}).value); }
    else if (e.key === 'Enter' && tag !== 'button' && tl.items[tl.i] && tl.items[tl.i].saved && tl.items[tl.i].saved.exact) { e.preventDefault(); tailorUseSaved(); }
    else if (e.key === 'Enter' && tag !== 'button' && !(tl.items[tl.i] && tl.items[tl.i].saved)) { e.preventDefault(); tailorAnswer('yes', (document.getElementById('tl-w') || {}).value); }      // R109-1: the card says Enter = Yes, so it is
    else if (e.key === 'ArrowLeft' && tl.i > 0) { tl.i--; tailorDraw(); }
  } else if (tl.stage === 'resume' && e.key === 'Enter' && tag !== 'button') { e.preventDefault(); tailorResume(); }
  else if (tl.stage === 'pick' && e.key === 'Enter' && tag !== 'button') { e.preventDefault(); tailorBuild(); }
  else if (tl.stage === 'result' && e.key === 'Enter' && tag !== 'button') { e.preventDefault(); tailorDownload(); }
  return true;                                            // while the panel is open the page's shortcuts (x, a, s, 5 ...) stay quiet
}
// ---- Your saved answers (Settings): what the bank holds, delete one, export to Excel
let bankRows = null;
function loadBank() {
  if (!window.JF_CTL || loadBank.busy) return; loadBank.busy = true;
  window.JF_CTL.post('/api/tailor/bank', {}).then(r => { bankRows = r.rows || []; const s = document.getElementById('mj-bank'); if (s) s.innerHTML = bankHtml(); })
    .catch(err => { jfWarn('reading your saved answers', err); bankRows = []; const s = document.getElementById('mj-bank'); if (s) s.innerHTML = bankHtml(); }).finally(() => { loadBank.busy = false; });
}
function bankHtml() {
  if (!window.JF_CTL) return '';
  if (bankRows === null) { loadBank(); return `<h3>${esc(tr('set.cvs.bank_title'))}</h3><p class="when">${esc(tr('set.cvs.bank_reading'))}</p>`; }
  const nm = tlAnsName;
  return `<h3>${esc(tr('set.cvs.bank_title'))}</h3>
   ${bankRows.length ? `<table class="act"><tr><th>${esc(tr('set.cvs.col_question'))}</th><th>${esc(tr('set.cvs.col_answer'))}</th><th>${esc(tr('set.cvs.col_wording'))}</th><th></th></tr>${bankRows.map((r, i) => `<tr><td>${esc(tr('set.cvs.have_you', {ask: r.shown || r.ask}))}</td><td>${esc(nm(r.answer))}</td><td>${esc(r.wording)}</td>
     <td><button class="btn small" data-bankdel="${i}" title="${esc(tr('set.cvs.forget_tip'))}">${esc(tr('set.cvs.delete'))}</button></td></tr>`).join('')}</table>
    <button class="btn" id="bank-csv" title="${esc(tr('set.cvs.export_tip'))}">${esc(tr('set.cvs.export'))}</button>` : ''}`;
}
function bankCsv() {
  const q = csvCell;
  const lines = [['Question', 'Answer', 'Your wording', 'Times asked', 'Last used'].map(q).join(',')].concat((bankRows || []).map(r => [r.ask, r.answer, r.wording, r.asked, r.last_used].map(q).join(',')));
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob(['﻿' + lines.join('\r\n')], {type: 'text/csv;charset=utf-8'}));
  a.download = 'answer_bank.csv'; document.body.appendChild(a); a.click(); a.remove();
}
function refreshBank() {
  bankRows = null;
  const sec = document.getElementById('mj-bank');
  if (sec) sec.innerHTML = bankHtml();
}
// BM.10: 'Check if still open' on a saved job. One request per click (POST /api/setup/advert/check); the route writes the result onto the saved job,
// and says the wording itself (label, why, reposted, changed_text), so the page only shows what came back. A refused or failed answer leaves the card as it was.
const advertSeen = new Map();
const advertBtn = j => window.JF_CTL ? `<button class="btn small" data-advcheck="1">${(advertSeen.get(j.key) || {}).button || tr('employers.status.check')}</button>` : '';
function advertLine(r) {
  if (!r || !r.label) return '';
  return `<p class="when advert-check"><b>${esc(r.label)}</b>${r.reposted ? ' &middot; ' + esc(r.reposted) : ''}${r.changed_text ? ' &middot; ' + esc(r.changed_text) : ''}<br>${esc(r.why || '')}</p>`;
}
function advertCheckRun(key) {
  window.JF_CTL.post('/api/setup/advert/check', {key}).then(r => {
    if (!r || r.ok !== true) { if (r && r.message) jfWarn('checking whether an advert is still open: ' + r.message); return; }
    advertSeen.set(key, r); render();
  }).catch(e => jfWarn('checking whether an advert is still open', e));
}
// ---- Tailor CV angle line (WIRE.2): the angle chosen on the job card, its bridge line and the Meets count, shown read only on the pick step. It only reads ('get');
// choosing the angle and writing the bridge line stay on the card, and the bridge line is never sent to the CV build (D-10: nothing is added that the person did not put in the wordings).
function tailorAngleLoad() {
  if (!window.JF_CTL || !tl.key || (tl.ang && tl.ang.key === tl.key)) return;
  const s = tl.ang = {key: tl.key, a: null, f: null};
  const redraw = () => { if (tl.ang === s && tl.open && tl.stage === 'pick') tailorDraw(); };
  window.JF_CTL.post('/api/job/angle/get', {key: s.key}).then(r => { s.a = r; }).catch(err => jfWarn('reading the angle for Tailor CV', err)).finally(redraw);
  window.JF_CTL.post('/api/job/get', {key: s.key}).then(r => { s.f = r; }).catch(err => jfWarn('reading the requirements for Tailor CV', err)).finally(redraw);
}
function tailorAngleHtml() {
  if (!tl.key || !window.JF_CTL) return '';
  tailorAngleLoad();
  const s = tl.ang, a = s && s.a; if (!a || !a.ok) return '';
  const chosen = (a.angles || []).find(x => x.id === a.chosen);
  const f = s.f && s.f.ok && s.f.breakdown ? s.f.breakdown.face : null;
  const meets = f ? ` <span class="chip ${f.lacks ? 'warn' : 'good'}">${esc(tr('tailor.angle.meets', {n: f.meets, total: f.total, lacks: f.lacks, unclear: f.unclear}))}</span>` : '';
  const line = !chosen ? `<span class="when">${esc(tr('tailor.angle.none'))}</span>`
    : `<b>${esc(tr('tailor.angle.chosen', {name: chosen.name}))}</b>${a.bridge && a.bridge.usable ? `<br>${esc(tr('tailor.angle.bridge', {text: a.bridge.text}))}<br><label><input type="checkbox" data-tlbridge="1"${tl.bridgeOff ? '' : ' checked'}> ${esc(tr('tailor.angle.add'))}</label>${tl.bridgeOff ? ` <span class="when">${esc(tr('tailor.angle.not_added'))}</span>` : ''}`
      : `<br><span class="when">${esc(tr('tailor.angle.no_bridge'))}</span>`}`;
  return `<div class="tlangle" role="region" aria-label="${esc(tr('tailor.angle.title'))}"><p class="when">${esc(tr('tailor.angle.title'))}${meets}</p><p>${line}</p></div>`;
}
// ---- end Tailor CV angle line
function fallbackCopy(text, done) {
  const t = document.createElement('textarea'); t.value = text; document.body.appendChild(t); t.select();
  try { document.execCommand('copy'); done(); } catch (e) { toast(tr('dash.copy.failed'), null); }
  t.remove();
}
function reviewApplication(job) {
  if (!job || job.bare || document.getElementById('apply-review')) return;
  const mark = marks[job.key] || {}, cvs = D.cvs || [];
  const file = cvChosen(job) || (cvs.find(cv => cv.main) || cvs[0])?.file;
  const saved = cvs.find(cv => cv.file === file), tailored = mark.tailored;
  const cv = tailored?.name && (!mark.cv || tailored.cv === mark.cv) ? tailored.name : saved ? cvLabel(saved.file) : tr('dash.ap.review_no_cv');
  const dialog = document.createElement('dialog');
  dialog.id = 'apply-review';
  dialog.className = 'jfdlg';
  dialog.setAttribute('aria-labelledby', 'apply-review-h');
  dialog.setAttribute('aria-describedby', 'apply-review-note');
  dialog.innerHTML = `<form method="dialog">
    <h3 id="apply-review-h">${esc(tr('dash.ap.review_title'))}</h3>
    <p><b>${esc(jobTitle(job))}</b>${job.employer ? `<br>${esc(job.employer)}` : ''}</p>
    <p><b>${esc(tr('tl.to_send'))}</b><br>${esc(cv)}</p>
    <p id="apply-review-note" class="when">${esc(tr('dash.ap.review_note'))}</p>
    <div class="mbtns">
      <button class="btn" value="cancel" autofocus>${esc(tr('dash.ap.cv_cancel'))}</button>
      <button class="btn primary" value="confirm">${esc(tr('dash.ap.review_confirm'))}</button>
    </div>
  </form>`;
  dialog.addEventListener('close', () => {
    dialog.remove();
    if (dialog.returnValue !== 'confirm' || marks[job.key]?.applied) return;
    act(job.key, 'applied');
  }, {once: true});
  document.body.appendChild(dialog);
  dialog.showModal();
}
function actFromCard(key, what) {
  if (what === 'applied' && !marks[key]?.applied) {
    reviewApplication(jobOfKey(key));
    return true;
  }
  act(key, what);
  return false;
}
function act(key, what) {
  if (what === 'toggle') { open.has(key) ? open.delete(key) : open.add(key); render(); return; }
  if (what === 'copy') { copyDetails(D.jobs.find(x => x.key === key)); return; }
  if ((jobOfKey(key) || {}).bare) return;      // an application with no job record: nothing to save, reject or take back (its stage and dates are changed on its row)
  const before = JSON.stringify(marks[key] || null);
  const m = marks[key] || (marks[key] = {});
  const j = jobOfKey(key);
  if (!stay.has(key)) stay.set(key, st.tab);      // keep the card in view in the tab you are working in
  m[what] = !m[what];
  if (what === 'saved' && m.saved) delete m.rejected;
  if (what === 'rejected' && m.rejected) { delete m.saved; delete m.reason; delete m.reason_code; }
  // I applied also sets a first follow-up 7 days later (the owner, 16 Nov 2026), unless a date is there; change or Dismiss it
  // on the row. Taking the application back removes that date again if it is still the one set here.
  // AZ-6.F20: "I applied" records nothing about the CV; the Apply row asks which one went out (cvSentHtml) and the answer is kept with a copy
  if (what === 'applied') { if (m.applied) { m.applied_at = localDay(new Date()); delete m.rejected; if (!m.follow_up) m.follow_up = addDays(m.applied_at, 7); }
    else { if (m.applied_at && m.follow_up === addDays(m.applied_at, 7)) m.follow_up = ''; delete m.applied_at; } }
  m.t = decisionTime(m);    // a mark with every flag off is kept so the un-save also reaches backups
  if (m.saved || m.applied) m.job = Object.assign({}, j, {carried: false}); else delete m.job;
  m.info = {title: j.title, employer: j.employer, area: j.area, market: j.market, url: j.url, score: j.score, category: j.category, industry: j.industry};
  save(); updateBackup();
  if (what === 'applied') reloadTrackerAfterMark();
  const now = marks[key] || {};
  const text = what === 'applied' ? (now.applied ? tr('dash.act.applied_on') : tr('dash.act.applied_off'))
    : what === 'saved' ? (now.saved ? tr('dash.act.saved_on') : tr('dash.act.saved_off'))
    : what === 'rejected' ? (now.rejected ? tr('dash.act.rejected_on') : tr('dash.act.rejected_off')) : (now.reviewed ? tr('dash.act.reviewed_on') : tr('dash.act.reviewed_off'));
  render();
  toast(`${tr('dash.act.line', {text, title: j.title})}${what === 'applied' && now.applied && now.follow_up ? tr('dash.act.first_follow', {d: niceDate(now.follow_up)}) : ''}`, () => {
    marks[key] = undone(JSON.parse(before), marks[key]); save(); updateBackup(); render();
    if (what === 'applied') reloadTrackerAfterMark();
  }, what === 'rejected' && now.rejected ? key : '');
}

// ---- backup and restore of marks (the file is merged into Job Finder by the next search)
const EXPORT_KEY = 'jobfinder-last-export';
const lastExport = () => { try { return +localStorage.getItem(EXPORT_KEY) || 0; } catch (e) { return 0; } };
function updateBackup() {
  // a mark already in marks.json (the page carries a copy of it) is safe: only changes made since then need a backup
  const inFile = (k, m) => !!(D.marks && D.marks[k] && (D.marks[k].t || 0) >= (m.t || 0));
  const n = Object.entries(marks).filter(([k, m]) => (m.t || 0) > lastExport() && !inFile(k, m)).length;
  const b = document.getElementById('exp');
  if (window.JF_CTL) {      // opened with Open Job Finder.bat: every click is already in marks.json, so no reminder
    b.textContent = tr('dash.marks.backup'); b.classList.remove('on');
    b.title = tr('dash.marks.backup_tip');
    return;
  }
  b.textContent = n ? tr('dash.marks.backup_new', {n}) : tr('dash.marks.backup');
  b.classList.toggle('on', n > 0);
}
async function exportMarks() {
  const exported = {...marks};
  if (window.JF_CTL) {
    for (const [key, mark] of Object.entries(exported)) {
      const j = mark.job;
      if (!j?.advert_length || j.advert) continue;
      const advert = await fetchAdvert({...j, key});
      if (!advert) { toast(tr('load.failed'), null); return; }
      exported[key] = {...mark, job: {...j, advert}};
    }
  }
  const blob = new Blob([JSON.stringify({jobfinder_marks: 1, exported: new Date().toISOString(), marks: exported}, null, 1)], {type: 'application/json'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = 'jobfinder-marks.json';
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  try { localStorage.setItem(EXPORT_KEY, String(Date.now())); } catch (e) { jfWarn('noting the backup time in browser storage', e); }
  updateBackup();
  toast(`Saved jobfinder-marks.json to your Downloads folder (${Object.keys(marks).length} marks). The next search merges it.`, null);
}
document.getElementById('exp').addEventListener('click', exportMarks);
document.getElementById('imp').addEventListener('change', e => {
  const f = e.target.files[0];
  if (!f) return;
  f.text().then(t => {
    const d = JSON.parse(t);
    if (!d || typeof d.marks !== 'object') throw new Error('not a marks file');
    const n = mergeMarks(marks, d.marks);
    for (const m of Object.values(marks)) {
      if (m.saved && m.job && !D.jobs.some(x => x.key === m.job.key)) D.jobs.push(carriedJob(m.job, {carried: true, new: false}));
    }
    carryBareApplied();
    save(); updateBackup(); render();
    toast(`Restored ${n} mark${n === 1 ? '' : 's'} from ${f.name}`, null);
  }).catch(() => toast(`${f.name} is not a Job Finder marks file`, null));
  e.target.value = '';
});
document.addEventListener('click', e => {      // New matches' level groups and the 'Showing only' line (workflow stage 2)
  const gr = e.target.closest('[data-grp]');
  if (gr) { const keys = levelKeys(gr.dataset.lvl); if (keys.length) bulkAct(gr.dataset.grp, keys); return; }
  const sm = e.target.closest('[data-showmore]');
  if (sm) { showMore.add(sm.dataset.showmore); render(); return; }
  const fo = e.target.closest('[data-fold]');
  if (fo) { showMore.delete(fo.dataset.fold); render(); return; }
  if (e.target.id === 'onlyclear') {
    for (const k of ['intl', 'age', 'basis', 'source', 'role']) { st[k] = ''; document.getElementById('f-' + k).value = ''; }
    st.q = ''; st.only = ''; document.getElementById('f-q').value = ''; render(); return;
  }
});
document.addEventListener('click', e => {
  // the notification bell: opens and closes its list; a click outside it, or on one of its buttons, closes it
  const bp = document.getElementById('bellpanel');
  if (e.target.closest('#bell')) { bp.hidden = !bp.hidden; return; }
  if (!bp.hidden && (!e.target.closest('#bellpanel') || e.target.closest('button:not([data-hact="change_address"])'))) bp.hidden = true;      // Change the address opens its field inside the bell, so that one button keeps it open
  if (e.target.closest('[data-optpot]')) { navPush(); st.tab = 'new'; st.only = 'potential'; stay.clear(); render(); window.scrollTo({top: document.getElementById('tabs').offsetTop - 12}); return; }
  const t = e.target.closest('[data-tab]');
  if (e.target.closest('#probreload')) { problems = null; loadProblems(); return; }
  if (e.target.closest('#hl-check')) { healthRun(); return; }
  const hf = e.target.closest('[data-hfix]'); if (hf) { healthFix(hf.dataset.hfix, hf.dataset.htarget, +hf.dataset.hi, hf); return; }
  const mk = e.target.closest('[data-marks]');
  if (mk) { const t = document.getElementById(mk.dataset.marks === 'save' ? 'exp' : 'imp'); if (t) t.click(); return; }      // N-C: the marks file is saved and loaded beside the one backup
  if (e.target.closest('[data-bknow]')) { const b = document.getElementById('bk-go'); if (b) b.click(); return; }   // = More > Back up Job Finder
  if (t) {
    if (t.dataset.tab === 'stats') problems = null;       // read state\errors.log again each time Statistics opens
    if (t.dataset.tab === 'health') { problems = null; loadNeeds.failed = false; loadNeeds(); const m = document.querySelector('.ctlmore'); if (m) m.open = false; }      // step 9: Health reads its rows again each time it opens (the local re-check only)
    const newTab = t.dataset.tab === 'applied' ? 'mine' : t.dataset.tab;
    if (jpKeyOf()) { jp.key = ''; try { history.replaceState(history.state, '', '#/decide'); } catch (err) { jfWarn('leaving the job page address', err); } }
    if (newTab !== st.tab) navPush();                      // Back returns here
    if (t.dataset.openstab) { stab = t.dataset.openstab; settingsKeep(); }       // a line that names the Settings tab it belongs to (R61-2)
    else if (newTab === 'profile' && t.dataset.stab && SETTINGS_TABS.some(x => x.id === t.dataset.stab)) stabSet(t.dataset.stab);      // R114-1: a menu line that names its own Settings tab (Connections, Your data) opens that tab
    else if (newTab === 'profile' && st.tab !== 'profile') stabSet(SETTINGS_TABS[0].id);      // N-A: Settings opens the first tab
    const importDiagnostics = newTab === 'health' && t.dataset.jumpto === 'hl-import-diagnostics';
    if (importDiagnostics) supportOpen = true;
    st.tab = newTab; st.only = ''; stay.clear(); render();
    const to = t.dataset.jumpto && document.getElementById(t.dataset.jumpto);   // e.g. 'job e-mails to confirm' -> the e-mails
    if (to) {
      if (importDiagnostics) to.focus({preventScroll: true});
      to.scrollIntoView({block: 'start'});
    } else window.scrollTo({top: document.getElementById('tabs').offsetTop - 12});
    return;
  }
  if (e.target.closest('[data-repdue]')) {     // Next line: the report for Arbetsförmedlingen, on the period it covers
    const r = reportDue(); rep.kind = 'custom'; rep.from = r.from; rep.to = r.to;
    st.tab = 'mine'; stay.clear(); render();
    const to = document.getElementById('mj-report'); if (to) to.scrollIntoView({block: 'start'});
    return;
  }
  if (e.target.closest('[data-runfree]')) {    // Next line, all done: the free search, as More > Search free sources only
    const b = document.querySelector('#ctl [data-act="search"]'); if (b) b.click();
    return;
  }
  const rc = e.target.closest('[data-reccheck]');
  if (rc) {           // 'Mark as checked today' (with Undo); your note on the firm is kept
    const k = 'rec:' + rc.dataset.reccheck, was = marks[k] ? Object.assign({}, marks[k]) : null;
    marks[k] = Object.assign({}, marks[k] || {}, {checked: today, t: Date.now()}); save(); updateBackup(); render();
    toast(`Checked today: ${rc.dataset.reccheck}`, () => { marks[k] = Object.assign({}, was || {checked: ''}, {t: Date.now()}); save(); updateBackup(); render(); });
    return;
  }
  const rj = e.target.closest('[data-recjobs]');
  if (rj) {                                  // the firm's jobs: source filter on, first tab that has any of them
    st.source = 'Recruiter: ' + rj.dataset.recjobs;
    document.getElementById('f-source').value = st.source;
    showMore.add(LVL.potential);                 // a firm's few jobs are all shown, none folded
    st.tab =[...JUDGE_TABS].find(id => D.jobs.some(j => tabOf(j) === id && passes(j))) || 'new';   // filters belong to New jobs
    stay.clear(); render(); window.scrollTo({top: document.getElementById('tabs').offsetTop - 12}); return;
  }
  const bk = e.target.closest('[data-bulk]');
  if (bk) { bulkAct(bk.dataset.bulk); return; }
  if (e.target.closest('#newbtn')) { st.age = st.age === 'visit' ? '' : 'visit'; document.getElementById('f-age').value = st.age; if (st.age) st.tab = 'new'; render(); return; }
  const ag = e.target.closest('[data-age]');
  if (ag) { st.age = ag.dataset.age; document.getElementById('f-age').value = st.age; render(); return; }
  if (e.target.classList.contains('pick')) {
    const k = e.target.closest('.card').dataset.key;
    e.target.checked ? picked.add(k) : picked.delete(k);
    e.target.closest('.card').classList.toggle('picked', e.target.checked); bulkBar(); return;
  }
  const he = e.target.closest('[data-hide-emp]');
  if (he) { hideEmployer(he.dataset.hideEmp, !isHiddenEmp(he.dataset.hideEmp)); return; }
  const nt = e.target.closest('[data-note]');
  if (nt && nt.closest('.card')) {
    const key = nt.closest('.card').dataset.key, j = D.jobs.find(x => x.key === key);
    const ppl = (j.people || []).map(p => [p, '']).concat(j.people_via ? j.people_via.people.map(p => [p, j.people_via.firm]) : []);
    const [p, via] = ppl[+nt.dataset.note] || ppl[0];
    drafts.set(key + '|note', {title: `Note to ${p.name}`, text: noteText(j, p, via), link: p.url, linkText: `Open ${firstName(p.name)} on LinkedIn`});
    render(); return;
  }
  const it = e.target.closest('[data-intro]');
  if (it) {
    const r = (D.recruiters || []).find(x => x.name === it.dataset.intro), p = (r.known || [])[0];
    drafts.set('rec:' + r.name, {title: `Introduction to ${p ? p.name + ' at ' : ''}${r.name}`, text: introText(r.name, p),
                                 link: p ? p.url : r.people, linkText: p ? `Open ${firstName(p.name)} on LinkedIn` : 'Find their consultants on LinkedIn'});
    render(); return;
  }
  const ma = e.target.closest('[data-mailact]');
  if (ma) {
    const x = (D.mail || []).find(y => y.id === (ma.dataset.via || ma.dataset.mailact)) || {};
    const filled = id => ((document.querySelector(`[data-mailtitle="${id}"]`) || {}).value || '').trim() && ((document.querySelector(`[data-mailemp="${id}"]`) || {}).value || '').trim();
    if (ma.dataset.key.startsWith('mail:') && !(marks[ma.dataset.key] || {}).applied && !(x.title && x.employer) && !filled(x.id || ma.dataset.mailact)) {
      toast('Fill in the job title and the employer first - the e-mail does not say', null); return;
    }
    mailConfirmOne(ma.dataset.mailact, ma.dataset.key, ma.dataset.via).then(item => {
      render();
      if (item.duplicate && !item.recovered) toast('Done - see Your applications' + reportFor(', and the report for '), null);
      else toast('Done - see Your applications' + reportFor(', and the report for '), () => mailUndoMany([item]).catch(err => mailUndoFailure('undoing a confirmed e-mail', err)));
    }).catch(err => {
      jfWarn('confirming a job e-mail', err); render();
      toast(err && err.code === 'confirmation_pending' ? tr('dash.mail.confirm_pending') : tr('dash.mail.confirm_failed'), null);
    });
    return;
  }
  if (e.target.id === 'mail-all') {        // oldest first, so an application is in place before its rejection
    (async () => {
      const done = [];
      try {
        for (const x of mailEvents().slice().sort((a, b) => a.date.localeCompare(b.date))) {
          if (!mailClear(x)) continue;
          const o = mailOptions(x); done.push(await mailConfirmOne(x.id, o[0].key, o[0].via));
        }
        render();
        const undoable = done.filter(x => !x.duplicate || x.recovered);
        toast(`Done: ${done.length} - see Your applications${reportFor(' and the report for ')}`, undoable.length ? () => mailUndoMany(undoable).catch(err => mailUndoFailure('undoing confirmed e-mails', err)) : null);
      } catch (err) {
        jfWarn('confirming clear job e-mails', err);
        const undoable = done.filter(x => !x.duplicate || x.recovered);
        if (err && err.code === 'confirmation_pending') {
          render();
          toast(done.length ? tr('dash.mail.confirm_pending_many', {n: done.length}) : tr('dash.mail.confirm_pending'), undoable.length ? () => mailUndoMany(undoable).catch(e2 => mailUndoFailure('undoing confirmed e-mails', e2)) : null);
        } else if (done.length) toast(`Done: ${done.length} - see Your applications`, () => mailUndoMany(undoable).catch(e2 => mailUndoFailure('undoing confirmed e-mails', e2)));
        else toast(tr('dash.mail.confirm_many_failed'), null);
      }
    })();
    return;
  }
  const mi = e.target.closest('[data-mailignore]');
  if (mi) {           // 'Not a job': left out of the list, with Undo like every other write button
    const before = JSON.stringify(marks);
    marks['mail:' + mi.dataset.mailignore] = {ignored: true, t: Date.now()}; save(); updateBackup(); render();
    toast('Left out: not a job e-mail', () => undoMarks(before)); return;
  }
  const gt = e.target.closest('[data-goto]');
  if (gt) {           // a job named in the e-mail list: its card, wherever it is (an applied job is on My job search)
    const j = D.jobs.find(x => x.key === gt.dataset.goto); if (!j) return;
    const t = tabOf(j);
    if (t === 'new') showMore.add(j.category);
    if (JUDGE_TABS.has(t)) { st.q = j.title.toLowerCase(); document.getElementById('f-q').value = st.q; }   // named in 'Showing only'
    if (t === 'applied' && CLOSED_STAGE.test(stageOf(marks[j.key]))) showFinished = true;
    if (t === 'applied') appOpen.add(j.key);           // an application: its compact row opens to the whole card
    st.tab = t === 'applied' ? 'mine' : t; stay.clear(); kbd = true; render(); select(j.key, true);
    return;
  }
  const tc = e.target.closest('[data-tech]');
  if (tc) {                                   // 'details' links: the technical sections are on the Health page
    if (tc.dataset.tech === 'li-search') profOpen.add('__li');                       // except LinkedIn Search Automation
    const techTab = tc.dataset.tech === 'li-search' && window.JF_CTL ? 'profile' : tc.dataset.tech === 'whynot' ? (mainTabOf(st.tab) === 'new' ? st.tab : 'new') : 'stats';      // "Why you didn't see these" is on Decide
    if (techTab !== st.tab) navPush();
    st.tab = techTab; stay.clear(); render();
    const d = document.getElementById(tc.dataset.tech); if (d) { d.open = true; d.scrollIntoView({block: 'start'}); }
    return;
  }
  const rp = e.target.closest('[data-rep]');
  if (rp) { rep.kind = rp.dataset.rep; render(); return; }
  const jmp = e.target.closest('[data-jump]');
  if (jmp) { const t = document.getElementById(jmp.dataset.jump); if (t) t.scrollIntoView({behavior: 'smooth', block: 'start'}); return; }
  // follow-ups: Done asks for the next date in the row (in 7 days / a date / no further one); Dismiss clears the date
  // without asking - a follow-up is never mandatory (the owner, 16 Nov 2026). Each change has one Undo.
  const fd = e.target.closest('[data-fudone]');
  if (fd) {
    const k = fd.dataset.fudone, m = marks[k] || {};
    fuAsk.add(k);
    if (fd.closest('#bellpanel')) { st.tab = m.applied ? 'apps' : 'saved'; stay.clear(); }   // from the bell: to its row
    render();
    const row = [...document.querySelectorAll('.approw, .card')].find(x => x.dataset.key === k);
    if (row) row.scrollIntoView({block: 'center'});
    return;
  }
  const as = e.target.closest('[data-apstage]');
  if (as) { apStage(as.dataset.apstage, as.dataset.to); return; }
  const ar = e.target.closest('[data-apremove]');
  if (ar) { act(ar.dataset.apremove, 'applied'); return; }
  const fc = e.target.closest('[data-fucancel]');
  if (fc) { fuAsk.delete(fc.dataset.fucancel); render(); return; }
  const fn = e.target.closest('[data-funext], [data-fudismiss]');
  if (fn) {
    const k = fn.dataset.funext || fn.dataset.fudismiss, days = +(fn.dataset.days || 0);
    refreshToday();                                          // AZ-6.F37: "in 7 days" counts from the day it is pressed
    followNext(k, fn.dataset.fudismiss ? null : days ? addDays(today, days) : '');
    return;
  }
  // AZ-6.F20: which CV did you send? (open or close the choice; a choice is recorded with a copy of the file)
  const ca = e.target.closest('[data-cvask]');
  if (ca) { const k = ca.dataset.cvask; cvAsk.has(k) ? cvAsk.delete(k) : cvAsk.add(k); render(); return; }
  const cp = e.target.closest('[data-cvsentpick]');
  if (cp) { cvSentPick(cp); return; }
  // an application's name in its compact row opens (or closes) the whole card under it
  const ao = e.target.closest('[data-appopen]');
  if (ao) { const k = ao.dataset.appopen; appOpen.has(k) ? appOpen.delete(k) : appOpen.add(k); render();
    if (appOpen.has(k)) { kbd = true; select(k, false); } return; }
  // Needs you: the job's name or Card opens the application's card in Your applications (or Finished)
  const sc = e.target.closest('[data-showcard]');
  if (sc) { const k = sc.dataset.showcard; appOpen.add(k);
    if (CLOSED_STAGE.test(stageOf(marks[k]))) showFinished = true;
    render(); const c = [...document.querySelectorAll('#mj-cards .card, #mj-finished .card')].find(x => x.dataset.key === k);
    if (c) { kbd = true; select(c.dataset.key, true); } return; }
  if (e.target.closest('[data-finished]')) { showFinished = !showFinished; render(); return; }
  if (e.target.id === 'rep-copy') { copyText(repText(), 'the report for ' + AFN); return; }
  if (e.target.id === 'rep-csv') { repCsv(); return; }
  if (e.target.id === 'rep-print') { document.body.classList.add('printrep'); window.print(); setTimeout(() => document.body.classList.remove('printrep'), 500); return; }
  const rd = e.target.closest('[data-read],[data-read-again]');
  if (rd) {
    const j = jobOfKey(rd.closest('.card').dataset.key);
    if (rd.hasAttribute('data-read-again') && j) readAdvert(j); else toggleAdvert(j);
    return;
  }
  if (e.target.closest('#tailor')) { if (tailorClick(e)) return; }          // inside the Tailor CV panel
  const tlr = e.target.closest('[data-tailor]');
  if (tlr) { tailorOpen(tlr.closest('.card').dataset.key); return; }
  const tlf = e.target.closest('[data-tlfolder]');
  if (tlf && window.JF_CTL) { tailorFolder(); return; }
  const cw = e.target.closest('[data-cvwhy]');
  if (cw && window.JF_CTL) { cvWhyAsk(cw.dataset.cvwhy); return; }
  const av = e.target.closest('[data-advcheck]');
  if (av && window.JF_CTL) { advertCheckRun(av.closest('.card').dataset.key); return; }
  const dc = e.target.closest('[data-dcopy]');
  if (dc) { const d = drafts.get(dc.dataset.dcopy); copyText(d.text, d.title); return; }
  const dx = e.target.closest('[data-dclose]');
  if (dx) {           // a note or a draft is dropped when closed
    const id = dx.dataset.dclose;
    drafts.delete(id);
    render(); return;
  }
  const b = e.target.closest('.card [data-act]');   // the Run bar's buttons also carry data-act (control.py), outside a card
  if (b) { actFromCard(b.closest('.card').dataset.key, b.dataset.act); return; }
  const lnk = e.target.closest('.card a[href]');
  if (lnk && !lnk.closest('.research')) { opened(lnk.closest('.card').dataset.key); return; }
  const pd = e.target.closest('[data-pdel]');
  if (pd) { const l = prof.find(x => x.key === pd.dataset.pdel); const was = profSnap(); l.items = l.items.filter(w => w !== pd.dataset.w); profChanged(l.key, was); return; }
  const pa = e.target.closest('[data-paddbtn]');
  if (pa) {
    const inp = document.querySelector(`[data-padd="${pa.dataset.paddbtn}"]`), v = inp.value.trim();
    const l = prof.find(x => x.key === pa.dataset.paddbtn);
    if (v && !l.items.some(w => w.toLowerCase() === v.toLowerCase())) { const was = profSnap(); l.items.push(v); profChanged(l.key, was); }
    return;
  }
  const lists = () => Object.fromEntries(prof.map(l => [l.key, l.items]));
  if (e.target.id === 's-preview') {
    document.getElementById('s-out').innerHTML = `<p class="when">${esc(tr('set.data.sc_working'))}</p>`;
    window.JF_CTL.post('/api/scoring/preview', {scoring: scoreS}).then(r => {
      scorePreviewed = !r.error; scoreOut = scorePreviewHtml(r); render();
    });
    return;
  }
  if (e.target.id === 's-save') {
    window.JF_CTL.post('/api/scoring/save', {scoring: scoreS}).then(r => {
      if (!r.error) { scoreS = null; scoreEdited = scorePreviewed = false; scoreOut = ''; }
      render();
      toast(r.error ? r.error : tr('set.data.sc_saved', {backup: r.backup}), null);
    });
    return;
  }
  if (e.target.id === 's-undo') { scoreS = null; scoreEdited = scorePreviewed = false; scoreOut = ''; render(); return; }
  if (e.target.id === 'wn-go') {
    const q = document.getElementById('wn-q').value, out = document.getElementById('wn-out');
    out.innerHTML = '<p class="when">Looking ...</p>';
    window.JF_CTL.whynot(q).then(r => {
      out.innerHTML = (r.note ? `<p class="when">${esc(r.note)}</p>` : '') + (r.hits.length ? `<table class="act"><tr><th>Job</th><th>Employer</th><th>Place</th><th>What happened</th></tr>${r.hits.map(h =>
        `<tr><td>${h.url ? `<a href="${esc(h.url)}" target="_blank" rel="noopener">${esc(h.title)}</a>` : esc(h.title)}</td><td>${esc(h.employer)}</td><td>${esc(h.location)}</td>
         <td style="color:${h.shown ? 'var(--green)' : 'var(--amber)'}">${esc(h.outcome)}</td></tr>`).join('')}</table>${r.more ? `<p class="when">and ${r.more} more - type more words to narrow it.</p>` : ''}` : '');
    });
    return;
  }
  if (e.target.id === 'w-add') {
    const v = document.getElementById('w-new').value.trim();
    if (v) saveWords(myWords.concat([v])).then(() => toast(tr('set.w.added', {word: v, n: D.jobs.filter(j => wordRx(v).test(j.title || '')).length}), () => saveWords(myWords.filter(x => x !== v))));
    return;
  }
  const uw = e.target.closest('[data-unword]');
  if (uw) { const v = uw.dataset.unword; saveWords(myWords.filter(x => x !== v)).then(() => toast(tr('set.w.removed', {word: v}), () => saveWords(myWords.concat([v])))); return; }
  if (e.target.closest('[data-skip-reason]')) {
    const prompt = document.getElementById('why');
    prompt.replaceChildren(); prompt.dataset.key = '';
    document.getElementById('undo').focus({preventScroll: true});
    return;
  }
  const w = e.target.closest('[data-why]');
  if (w) {
    const prompt = document.getElementById('why'), key = w.dataset.key || prompt.dataset.key;
    const m = marks[key];
    if (!m?.rejected) return;
    const before = JSON.stringify(m), rejectUndo = prompt.dataset.key === key ? undo : null;
    m.reason = w.dataset.why;
    const j = jobOfKey(key); m.reason_code = j ? reasonCode(m.reason, j) : '';
    m.t = decisionTime(m); save(); updateBackup(); render();
    toast(w.dataset.why === 'this' ? tr('dash.reason.noted_this') : w.dataset.why === 'pay' ? tr('dash.reason.noted_pay') : LEARNS.includes(w.dataset.why) ? tr('dash.reason.noted', {why: w.textContent}) : tr('dash.reason.noted_kept', {why: w.textContent}), rejectUndo || (() => {
      marks[key] = undone(JSON.parse(before), marks[key]); save(); updateBackup(); render();
    }));
    return;
  }
  const lr = e.target.closest('[data-rule]');
  if (lr && window.JF_CTL) {            // switch a learned rule off or on, with Undo
    const kind = lr.dataset.kind, value = lr.dataset.rule, off = lr.dataset.off === '1';
    const flip = o => window.JF_CTL.rule(kind, value, o).then(() => {
      ruleState[kind + '|' + value] = o;
      render();                          // the row shows (off) and the button the opposite choice
    });
    flip(off).then(() => toast((off ? tr('set.rule.switched_off', {value}) : tr('set.rule.switched_on', {value})), () => flip(!off)));
    return;
  }
  // Statistics tiles are buttons: the number opens the jobs (or the applications) behind it, in the city you picked
  const goBtn = e.target.closest('[data-go]');
  if (goBtn) {
    navPush();
    if (goBtn.dataset.go === 'decide') {
      Object.assign(st, {tab: 'new', area: statsF.loc === 'Both' ? '' : 'm:' + statsF.loc, quality: '', intl: '', age: '', q: '', basis: '', source: '', role: ''});
      for (const [id, k] of [['f-area','area'],['f-quality','quality'],['f-intl','intl'],['f-age','age'],['f-basis','basis'],['f-source','source'],['f-role','role']]) {
        const el = document.getElementById(id); if (el) el.value = st[k] || '';       // the boxes show what the list is filtered by
      }
      const fq = document.getElementById('f-q'); if (fq) fq.value = '';
      stay.clear(); render(); window.scrollTo(0, 0); return;
    }
    st.tab = goBtn.dataset.go; stay.clear(); render(); window.scrollTo(0, 0); return;
  }
  // Problems Job Finder noted: what you can do about each one
  const pcp = e.target.closest('[data-prob-copy]');
  if (pcp) {
    const p = problems[+pcp.dataset.probCopy]; if (!p) return;
    healthCopy(p);
    return;
  }
  const pdm = e.target.closest('[data-prob-dismiss]');
  if (pdm) { const p = problems[+pdm.dataset.probDismiss]; if (p) dismissProblems([probId(p)]); return; }
  const pdg = e.target.closest('[data-prob-dismiss-group]');       // For support: one grouped row hides every entry in it
  if (pdg) { dismissProblems(pdg.dataset.probDismissGroup.split(',').map(i => problems[+i]).filter(Boolean).map(probId)); return; }
  if (e.target.closest('[data-prob-dismiss-all]')) { dismissProblems(problems.map(probId)); return; }
  if (e.target.closest('[data-prob-undismiss]')) { dismissProblems([], true); return; }
  if (e.target.closest('[data-prob-more]')) { probAll = true; redrawProblems(); return; }
  { const lr = e.target.closest('[data-loadretry]'); if (lr) { if (loads[lr.dataset.loadretry]) loads[lr.dataset.loadretry].failed = false; render(); return; } }
  const cvp = e.target.closest('[data-cvpick]');          // CV to send: choose a version for this job
  if (cvp) {
    const k = cvp.dataset.key, m = marks[k] || (marks[k] = {}), before = JSON.stringify(m);
    m.cv = cvp.dataset.cvpick; m.t = decisionTime(m); save(); render();
    toast(`${tr('tl.to_send')}: ${cvLabel(m.cv)}`, () => { marks[k] = undone(JSON.parse(before), marks[k]); save(); render(); });
    return;
  }
  if (e.target.closest('#cvs-seed') && window.JF_CTL) { tailorOpenSeed(); return; }
  const cva = e.target.closest('[data-cvact]'), cvr = cva && cvRows ? cvRows[+cva.dataset.i] : null;          // Your CVs
  if (cva && cvr && window.JF_CTL) {
    const a = cva.dataset.cvact;
    if (a === 'main') cvAct('main', {file: cvr.file}, () => toast(tr('set.cvs.main_toast', {name: cvr.name}), null));
    else if (a === 'rename') { const n = prompt(tr('set.cvs.rename_prompt', {ext: cvr.ext}), cvr.name); if (n && n.trim() && n.trim() !== cvr.name) cvAct('rename', {file: cvr.file, name: n.trim()}); }
    else if (a === 'purpose') { const t = prompt(tr('set.cvs.purpose_prompt'), cvr.purpose || ''); if (t !== null) cvAct('purpose', {file: cvr.file, text: t}); }
    else if (a === 'replace') { const inp = document.getElementById('cv-replace'); inp.onchange = () => { const f = inp.files[0]; if (f && f.name.toLowerCase() !== cvr.file.split('/').pop().toLowerCase() && !confirm(tr('set.cvs.replace_confirm', {name: f.name, old: cvr.name}))) { inp.value = ''; return; } cvPick(inp, true); }; inp.click(); }
    else if (a === 'remove') { cvAct('remove', {file: cvr.file}, r => toast(tr('set.cvs.removed', {name: cvr.name}), () => window.JF_CTL.post('/api/cvs/restore', {trash: r.result}).then(u => { if (u && u.error) cvMsg = u.error; cvRows = null; const s = document.getElementById('mj-cvs'); if (s) s.innerHTML = cvsHtml(); }).catch(err => jfWarn('bringing the CV back', err)))); }
    return;
  }
  const cvt = e.target.closest('[data-cvtrash]'); if (cvt && window.JF_CTL) { cvAct('restore', {trash: cvt.dataset.cvtrash}, () => toast(tr('set.cvs.brought_back'), null)); return; }
  if (e.target.closest('#cv-add') && window.JF_CTL) { const inp = document.getElementById('cv-file'); inp.onchange = () => cvPick(inp, false); inp.click(); return; }
  const pla = e.target.closest('[data-plact]'), plr = pla && plRows ? plRows[+pla.dataset.i] : null;           // Your cities
  if (pla && plr && window.JF_CTL) {
    if (pla.dataset.plact === 'remove') { if (confirm(tr('set.pl.confirm_remove', {city: plr.city}))) plAct('remove', {city: plr.city}, r => toast(tr('set.pl.removed', {city: plr.city}), () => undoRemoved(r.result.trash_id, () => plAct('list', {})))); }
    else if (pla.dataset.plact === 'radius') { const radius = prompt(tr('set.pl.radius_prompt', {place: plr.city}), plr.radius_km ?? ''); if (radius !== null) plAct('update', {city: plr.city, radius}); }
    else { const v = prompt(tr('set.pl.prompt_spellings', {city: plr.city}), plr.variants.join(', ')); if (v === null) return; const c = prompt(tr('set.pl.prompt_commuter', {city: plr.city}), plr.commute.join(', ')); if (c === null) return; plAct('update', {city: plr.city, variants: v, commute: c}); }
    return;
  }
  if (e.target.closest('#pl-add') && window.JF_CTL) { const g = id => (document.getElementById(id) || {}).value || ''; plForm = {city: g('pl-city'), country: g('pl-country'), variants: g('pl-var'), commute: g('pl-com'), radius: g('pl-radius')}; plAct('add', Object.assign({}, plForm), r => toast(tr('set.pl.added', {city: r.result.city}), null)); return; }
  if (e.target.closest('#bank-csv')) { bankCsv(); return; }
  const bdl = e.target.closest('[data-bankdel]');
  if (bdl && window.JF_CTL && bankRows) {
    const r0 = bankRows[+bdl.dataset.bankdel];
    if (r0) window.JF_CTL.post('/api/tailor/forget', {ask: r0.ask}).then(r => {
      if (!r.ok) { toast(tr('set.cvs.bank_delete_failed'), null); return; }
      if (r.trash_id) toast(tr('set.cvs.bank_deleted'), () => undoRemoved(r.trash_id, refreshBank));
      refreshBank();
    }).catch(err => { jfWarn('deleting a saved answer', err); toast(tr('set.cvs.bank_delete_failed'), null); });
    return;
  }
  if (e.target.closest('#cvs-reread') && window.JF_CTL) { window.JF_CTL.post('/api/run', {action: 'redraw'}).then(() => toast(tr('set.cvs.reread_toast'), null)); return; }
  const cosw = e.target.closest('#co-switch');           // Company websites: the switch
  if (cosw && window.JF_CTL) {
    const on = cosw.checked;
    window.JF_CTL.post('/api/companies/switch', {on}).then(r => { if (r.error) { cosw.checked = !on; toast(r.error, null); return; } D.company_sites.switched_on = on; render();
      toast('Company websites ' + (on ? 'switched on' : 'switched off'), () => window.JF_CTL.post('/api/companies/switch', {on: !on}).then(() => { D.company_sites.switched_on = !on; render(); })); })
      .catch(err => { jfWarn('switching the company website lookup', err); cosw.checked = !on; });
    return;
  }
  const colk = e.target.closest('#co-lookup');           // Company websites: Look up now
  if (colk && window.JF_CTL) {
    const msg = document.getElementById('co-msg'); colk.disabled = true;
    if (msg) msg.textContent = 'Starting ... the Run bar shows each employer as it is read.';
    window.JF_CTL.post('/api/companies/lookup', {}).then(r => { if (msg) msg.textContent = r.error ? r.error : 'Looking up (about 4 minutes). The page reloads with the result when it ends; Stop is the red button above.'; if (r.error) colk.disabled = false; })
      .catch(err => { jfWarn('starting the company website lookup', err); colk.disabled = false; });
    return;
  }
  const sret = e.target.closest('[data-site-retry]');
  if (sret && window.JF_CTL) {
    const msg = document.getElementById('pm-' + sret.dataset.i); if (msg) msg.textContent = ' Trying ... (up to a minute)';
    sret.disabled = true;
    window.JF_CTL.post('/api/site/retry', {site: sret.dataset.siteRetry}).then(r => { if (msg) msg.textContent = ' ' + (r.error || r.text || 'No answer.'); })
      .finally(() => { sret.disabled = false; });
    return;
  }
  // LinkedIn Search Automation: a search's On/Off button, and the suggestions' buttons
  if (e.target.closest('[data-sug-titles]')) { navPush(); st.tab = 'profile'; stay.clear(); render(); window.scrollTo(0, 0); return; }
  if (e.target.closest('[data-back]')) { goBack(); return; }
  if (e.target.closest('[data-mkreport]')) {          // S20 E2: Make a report with this period carried (the report has dates, not places)
    const from = statsF.days === 7 ? daysAgoStr((new Date().getDay() + 6) % 7) : statsF.days ? daysAgoStr(27) : '';
    RS.over = from ? {from, to: ymd(new Date())} : null; RS.prev = null; navPush(); st.tab = 'report'; stay.clear(); render(); window.scrollTo(0, 0); return; }
  if (e.target.closest('[data-drillall]')) { drillAll = true; render(); return; }
  // small actions used by the diagnostics: copy what happened, press a Run bar button, find a job, save a rejected one
  const cpy = e.target.closest('[data-copy]');
  if (cpy) { const text = cpy.dataset.copy, done = () => toast('Copied', null);
    if (navigator.clipboard && window.isSecureContext !== false) navigator.clipboard.writeText(text).then(done, () => fallbackCopy(text, done)); else fallbackCopy(text, done); return; }
  const opn = e.target.closest('[data-open]');
  if (opn) { const b = document.getElementById(opn.dataset.open); if (b) b.click(); else toast('Open Job Finder with Open Job Finder.bat to do this from here.', null); return; }
  if (e.target.closest('[data-run-free]')) { const b = document.getElementById('se-free'); if (b && !b.disabled) b.click(); else toast(b ? 'A search is already running.' : 'Open Job Finder with Open Job Finder.bat to search from here.', null); return; }
  if (e.target.closest('[data-find-focus]')) { const f = document.getElementById('find'); if (f) { window.scrollTo(0, 0); f.focus(); } return; }
  const ft = e.target.closest('[data-find-term]');
  if (ft) { const f = document.getElementById('find'); if (f) { window.scrollTo(0, 0); f.value = ft.dataset.findTerm; f.dispatchEvent(new Event('input', {bubbles: true})); f.focus(); } return; }
  const ctr = e.target.closest('[data-clean-tests]');
  if (ctr && window.JF_CTL) {                  // Health step 15: the person's press removes exactly the test entries they were shown
    cleanTestRows(ctr);
    return;
  }
  const wsh = e.target.closest('[data-why-show]');
  if (wsh) {                                   // Health step 11: "Show them" keeps only that reason's rows in the filtered-out table; pressed again, all rows come back
    const box = document.getElementById('whynot'), k = wsh.dataset.whyShow, again = wsh.classList.contains('on');
    box.querySelectorAll('[data-why-show]').forEach(b => b.classList.remove('on'));
    const rows = [...box.querySelectorAll('tr[data-why]')];
    rows.forEach(r => { r.hidden = !again && r.dataset.why !== k; });
    if (!again) wsh.classList.add('on');
    const first = rows.find(r => !r.hidden); if (first) first.scrollIntoView({block: 'center'});
    return;
  }
  const nsv = e.target.closest('[data-nearsave]');
  if (nsv) { try { saveFiltered(JSON.parse(nsv.dataset.nearsave)); } catch (err) { jfWarn('saving a filtered-out job', err); } return; }
  const sbt = e.target.closest('[data-source-key]');
  if (sbt) {
    if (!window.JF_CTL) { toast('Open Job Finder with Open Job Finder.bat (or the desktop shortcut) to switch sources on or off.', null); return; }
    const key = sbt.dataset.sourceKey, want = sbt.dataset.on !== '1';
    const apply = on => {
      document.querySelectorAll(`[data-source-key="${key}"]`).forEach(b => {
        b.dataset.on = on ? '1' : '0';
        if (b.closest('tr') || b.closest('[data-srcrow]')) b.textContent = tr(on ? 'diag.switch_off' : 'diag.switch_on');
      });
      if (key === 'workable_search' && cov.r) covLoad();
    };
    window.JF_CTL.post('/api/source/toggle', {key, enabled: want}).then(r => {
      if (r.error) { toast(r.error, null); return; }
      apply(r.enabled);
      toast(hc(r.enabled ? 'toast.source_on' : 'toast.source_off', {name: key}),
        () => window.JF_CTL.post('/api/source/toggle', {key, enabled: !r.enabled}).then(u => { if (u.ok) apply(u.enabled); }));
    });
    return;
  }
  const drl = e.target.closest('[data-drill]');                    // a number you can click: the jobs behind it
  if (drl) { try { openDrill(JSON.parse(drl.dataset.drill)); } catch (err) { jfWarn('opening the jobs behind a number', err); } return; }
  const lad = e.target.closest('[data-lis-add],[data-lis-regen]');
  if (lad && window.JF_CTL) {                  // Health step 12: Add a search / Make them again from my profile; the panel is drawn again from the server
    const add = !!lad.dataset.lisAdd;
    const body = add ? {words: (document.getElementById('lis-words') || {}).value || '', place: (document.getElementById('lis-place') || {}).value || ''} : {};
    lad.disabled = true;
    window.JF_CTL.post(add ? '/api/search/add' : '/api/search/regenerate', body).then(r => {
      lad.disabled = false;
      if (r.error) { toast(r.error, null); return; }
      if (r.panel) { LI_PANEL = r.panel; render(); }
      toast((add ? tr('lis.added', {n: r.on, all: r.total}) : tr('lis.made', {n: r.on, all: r.total})) + (r.stale ? ' ' + tr('lis.shown_next') : ''), null);
    });
    return;
  }
  const sw = e.target.closest('[data-srch]');
  if (sw) {
    if (!window.JF_CTL) { toast('Open Job Finder with Open Job Finder.bat (or the desktop shortcut) to switch searches on or off.', null); return; }
    const id = sw.dataset.srch, want = sw.dataset.on !== '1';
    const apply = (on, n) => {
      document.querySelectorAll(`[data-srch="${id}"]`).forEach(b => { if (b.closest('td')) { b.dataset.on = on ? '1' : '0'; b.textContent = on ? 'On' : 'Off'; b.classList.toggle('on', on); b.closest('tr').classList.toggle('ok', on); } });
      document.querySelectorAll('#li-search summary').forEach(s => { s.textContent = s.textContent.replace(/\(\d+ of (\d+) searches on/, `(${n} of $1 searches on`); });
      shApply(id, on);       // SEARCH-HEALTH-01: the Statistics list of searches follows the switch, and its Undo
    };
    window.JF_CTL.post('/api/search/toggle', {id, enabled: want}).then(r => {
      if (r.error) { toast(r.error, null); return; }
      apply(r.enabled, r.on);
      toast(`${r.enabled ? 'Switched on' : 'Switched off'}: ${id}. ${r.on} of ${r.total} searches are on.`,
        () => window.JF_CTL.post('/api/search/toggle', {id, enabled: !r.enabled}).then(u => { if (u.ok) apply(u.enabled, u.on); }));
    });
    return;
  }
  const spa = e.target.closest('[data-site-pause],[data-site-watch]');
  if (spa && window.JF_CTL) {
    const pause = !!spa.dataset.sitePause, site = spa.dataset.sitePause || spa.dataset.siteWatch;
    window.JF_CTL.post('/api/site/pause', {site, pause}).then(r => {
      if (r.error) { toast(r.error, null); return; }
      toast(pause ? hc('toast.site_stopped', {name: site}) : hc('toast.site_watching', {name: site}), () => window.JF_CTL.post('/api/site/pause', {site, pause: !pause}).then(() => { problems = null; redrawProblems(); }));
      problems = null; redrawProblems();
    });
    return;
  }
  const sf = e.target.closest('[data-sf]');            // Statistics: the city and period buttons (always visible, one click)
  if (sf) {
    const [k, v] = sf.dataset.sf.split(':');
    if (k === 'loc') statsF.loc = v; else statsF.days = +v;
    try { localStorage.setItem(SF_KEY, JSON.stringify(statsF)); } catch (err) { jfWarn('saving the Statistics buttons in browser storage', err); }
    render(); return;
  }
  if (e.target.id === 'csv') { activityCsv(); return; }
  if (e.target.id === 'print') { window.print(); return; }
  if (e.target.id === 'retry-search') { const go = document.getElementById('se-free'); if (go) go.click(); return; }
  if (e.target.id === 'clear' || e.target.id === 'clear2') {
    Object.assign(st, {area:'', quality:'', intl:'', age:'', q:'', basis:'', source:'', role:'', only:''});
    document.querySelectorAll('.filters select, .adv select').forEach(s => { if (s.id !== 'f-sort') s.value = ''; });
    document.getElementById('f-q').value = ''; render(); return;
  }
  const ab = e.target.closest('#advbtn');
  if (ab) { document.getElementById('adv').classList.toggle('open'); ab.classList.toggle('on'); return; }
  if (e.target.id === 'undo' && undo) { const u = undo, from = toastFrom; undo = null; hideToast(); u(); focusBack(from, true); }
});
function fill(id, values, label) {
  document.getElementById(id).innerHTML = `<option value="">${label}</option>` + values.map(v => `<option value="${esc(v[0])}">${esc(v[1])}</option>`).join('');
}
const uniq = a => [...new Set(a)].filter(Boolean);
// a whole city first ("London (all areas)" = London, commuter belt, Greater London, remote UK), then the single areas
// the choice lists are filled again when the language changes, and keep what was chosen
function fillFilters() {
  const ids = ['f-area', 'f-quality', 'f-intl', 'f-age', 'f-basis', 'f-source', 'f-role'], was = ids.map(id => (document.getElementById(id) || {}).value || '');
  const markets = uniq(D.jobs.map(j => j.market));
  fill('f-area', markets.map(m => ['m:' + m, tr('flt.all_areas', {place: m})]).concat(D.areas.filter(a => D.jobs.some(j => j.area === a)).map(a => [a, a])), tr('flt.all_locations'));
  // N7-10: only the kinds that can be in the list that is open (New matches never holds Needs review or Low relevance); the kind already chosen stays offered
  const qPool = D.jobs.filter(j => ['new', 'review', 'low'].includes(st.tab) ? tabOf(j) === st.tab || stay.get(j.key) === st.tab : true), qWas = was[1];
  fill('f-quality', [[LVL.excellent, tr('flt.q_excellent')],[LVL.good, tr('flt.q_good')],[LVL.potential, tr('flt.q_potential')],[LVL.review, tr('flt.q_review')],[LVL.low, tr('flt.q_low')]].filter(q => q[0] === qWas || qPool.some(j => j.category === q[0])), tr('flt.any_quality'));
  // an option that matches no job is not offered (the audit found 'First found earlier' and 'Rules and local AI' empty)
  fill('f-intl', [['Confirmed', tr('flt.intl_yes')],['Unclear', tr('flt.intl_unclear')]].filter(o => D.jobs.some(j => j.intl === o[0])), tr('flt.any_intl'));
  fill('f-age', [['visit', tr('flt.age_visit', {n: sinceVisitShown().length})], ['new', tr('flt.age_week')],['seen', tr('flt.age_earlier')]]
    .filter(o => o[0] === 'visit' ? sinceVisitShown().length : D.jobs.some(j => j.new === (o[0] === 'new'))), tr('flt.age_all'));
  fill('f-basis', [['Local AI + rules', tr('flt.basis_ai')],['Rule-based', tr('flt.basis_rules')],['Insufficient information', tr('flt.basis_part')]].filter(o => D.jobs.some(j => j.basis === o[0])), tr('flt.any_basis'));
  fill('f-source', uniq(D.jobs.flatMap(j => ((j.sources || []).length ? j.sources.map(s => s.source) : [j.source]).map(s => s.split(' (')[0]))).sort().map(s => [s, s]), tr('flt.any_source'));
  fill('f-role', uniq(D.jobs.map(j => j.role_type)).sort().map(s => [s, calcSay(s)]), tr('flt.any_role'));
  ids.forEach((id, i) => { const el = document.getElementById(id); if (el && was[i] && [...el.options].some(o => o.value === was[i])) el.value = was[i]; });
}
fillFilters();
document.addEventListener('jf-language', fillFilters);
for (const [id, k] of [['f-area','area'],['f-quality','quality'],['f-intl','intl'],['f-age','age'],['f-basis','basis'],['f-source','source'],['f-role','role'],['f-sort','sort']])
  document.getElementById(id).addEventListener('change', e => { st[k] = e.target.value; render(); });
// ---- Find any job (workflow stage 1): one box for every list, replacing the list's own search box and "Why didn't I
// see this job?". A result says where the job is and goes to its card; if nothing is found: what the search rejected,
// or Add a job. (st.q stays for links that narrow the list to one job, e.g. from an e-mail; Clear filters ends it.)
const PLACE = () => ({new: tr('dash.find.p_new'), review: tr('dash.find.p_review'), saved: tr('dash.find.p_saved'), applied: tr('dash.find.p_applied'),
  seen: tr('dash.find.p_seen'), titleonly: tr('dash.find.p_titleonly'), rejected: tr('dash.find.p_rejected'), low: tr('dash.find.p_low')});
function findJobs(q) {
  q = q.trim().toLowerCase();
  if (q.length < 2) return [];
  const id = (q.match(/\d{7,}/) || [])[0], words = q.split(/\s+/).filter(Boolean);
  return D.jobs.filter(j => {
    const t = [j.title, j.employer, j.location, j.url, ...(j.sources || []).map(s => (s && s.url) || '')].join(' ').toLowerCase();
    return id ? t.includes(id) : words.every(w => t.includes(w));
  }).sort((a, b) => b.score - a.score).slice(0, 15);
}
function drawFind(extra) {
  const q = document.getElementById('find').value, box = document.getElementById('findres');
  if (q.trim().length < 2) { box.hidden = true; return; }
  const hits = findJobs(q);
  box.innerHTML = (hits.length ? hits.map(j => `<a data-find="${esc(j.key)}">${esc(j.title)}<span>${esc(j.employer || tr('dash.find.no_employer'))}${j.location || j.area ? ' · ' + esc(j.location || j.area) : ''} · ${esc(tr('dash.find.in', {place: PLACE()[tabOf(j)] || tabOf(j)}))}</span></a>`).join('')
      : `<p>${tr('dash.find.none')}</p>`)
    + (extra || '')
    + (window.JF_CTL ? `<div class="ffoot"><a data-findwhy>${tr('dash.find.why')}</a><a data-findadd>${tr('dash.find.add')}</a></div>`
      : `<div class="ffoot"><p>${tr('dash.find.offline')}</p></div>`);
  kbdEnhance(box);
  box.hidden = false;
}
document.getElementById('find').addEventListener('input', () => drawFind());
document.getElementById('find').addEventListener('focus', () => drawFind());
document.getElementById('find').addEventListener('keydown', e => {
  if (e.key === 'Escape') { document.getElementById('findres').hidden = true; e.target.blur(); }
  if (e.key === 'Enter') { const a = document.querySelector('#findres a[data-find]'); if (a) a.click(); }
});
document.addEventListener('click', e => {
  const box = document.getElementById('findres'), q = document.getElementById('find').value.trim();
  const f = e.target.closest('[data-find]');
  if (f) {
    const j = D.jobs.find(x => x.key === f.dataset.find), t = tabOf(j);
    box.hidden = true;
    if (JUDGE_TABS.has(t) && !passes(j)) document.getElementById('clear').click();   // a filter must not hide it
    if (t === 'new') showMore.add(j.category);                                         // nor a folded level group
    st.tab = t === 'applied' ? 'mine' : t; stay.clear(); kbd = true; render(); select(j.key, true);
    return;
  }
  if (e.target.closest('[data-findwhy]') && window.JF_CTL) {
    window.JF_CTL.whynot(q).then(r => drawFind('<div class="ffoot"><p>' + tr('dash.find.last') + '</p>' + ((r.hits || []).map(h =>
      `<a ${h.url ? `href="${esc(h.url)}" target="_blank" rel="noopener"` : ''}>${esc(h.title)}<span>${esc(h.employer || '')} · ${esc(h.outcome)}</span></a>`).join('')
      || `<p>${esc(r.note || tr('dash.find.not_there'))}</p>`) + '</div>'));
    return;
  }
  if (e.target.closest('[data-findadd]')) {
    box.hidden = true;
    if (document.getElementById('aj-box').hidden) document.getElementById('aj-open').click();
    document.getElementById(/^https?:/i.test(q) ? 'aj-url' : 'aj-title').value = q;
    document.getElementById('aj-url').focus();
    return;
  }
  if (!e.target.closest('.findwrap')) box.hidden = true;
});
document.addEventListener('input', e => {        // your edits to a draft are kept while the page redraws
  const id = e.target.dataset && e.target.dataset.draft;
  if (id && drafts.has(id)) { drafts.get(id).text = e.target.value; keepDrafts(); }
});
for (const el of document.querySelectorAll('.tile[data-tab]')) el.addEventListener('click', () => {});
// open on New jobs (the owner, 16 Nov 2026): New matches, or Needs review when New matches is empty
(function () { const c = {}; for (const j of D.jobs) c[tabOf(j)] = (c[tabOf(j)] || 0) + 1; st.tab = c.review && !c.new ? 'review' : 'new'; })();
// a search started from the page has just finished and the page reloaded (version 3, stage C): say what it found
try {
  const f = JSON.parse(sessionStorage.getItem('jobfinder-finished') || 'null');
  sessionStorage.removeItem('jobfinder-finished');
  if (f && f.text && Date.now() - f.at < 30 * 60e3) setTimeout(() => toast(/^search finished/i.test(f.text) ? f.text : 'Search finished: ' + f.text, null), 400);
} catch (e) {}

// ---- keyboard triage: J/K move, O open, S save, X reject, R reviewed, E expand, 1-6 tabs, / Find any job, Z undo
let sel = null, kbd = false;
const cardEls = () => [...document.querySelectorAll('#list .card')];
function select(key, scroll) {
  sel = key; fpEnsure(key);
  cardEls().forEach(c => c.classList.toggle('sel', c.dataset.key === key));
  const c = cardEls().find(x => x.dataset.key === key);
  if (c && scroll) c.scrollIntoView({block: 'nearest', behavior: 'smooth'});
}
const baseRender = render;
render = function () {
  const before = cardEls().map(c => c.dataset.key), at = before.indexOf(sel);
  baseRender();
  if (!kbd) return;
  const now = cardEls();
  if (!now.length) { sel = null; return; }
  // the card acted on has left the list: the next one takes its place
  select(now.some(c => c.dataset.key === sel) ? sel : now[Math.min(Math.max(at, 0), now.length - 1)].dataset.key, true);
};
// stage, follow-up date and note on an applied or saved job
document.addEventListener('change', e => {
  if (e.target.dataset && e.target.dataset.pintl) { const was = profSnap(); profX.intl[e.target.dataset.pintl] = e.target.checked; profChanged(undefined, was); return; }
  if (e.target.dataset && e.target.dataset.sc) { scoreSet(e.target.dataset.sc, e.target.value); return; }
  if (e.target.dataset && e.target.dataset.repdate) {          // your own dates for the Arbetsförmedlingen report
    const [f, t] = repRange();
    if (rep.kind !== 'custom') { rep.from = f; rep.to = t; }
    rep[e.target.dataset.repdate] = e.target.value; rep.kind = 'custom'; render(); return;
  }
  if (e.target.dataset && e.target.dataset.reportto !== undefined) {      // Settings > Reminders: who the report is for (D-26: typed by the person)
    const before = JSON.stringify(marks);
    marks['pref:report'] = Object.assign({}, marks['pref:report'] || {}, {to: e.target.value.trim().slice(0, 60), t: Date.now()}); save(); updateBackup(); setTimeout(render);
    toast(e.target.value.trim() ? tr('set.rem.report_for_toast', {name: e.target.value.trim()}) : tr('set.rem.report_none_toast'), () => undoMarks(before)); return;
  }
  if (e.target.dataset && e.target.dataset.repday) {           // Settings > Reminders: the day the report is due
    const d = Math.round(+e.target.value);
    if (!(d >= 1 && d <= 28)) { e.target.value = reportDay(); toast(tr('set.rem.report_day_bad'), null); return; }
    const before = JSON.stringify(marks);
    marks['pref:report'] = Object.assign({}, marks['pref:report'] || {}, {day: d, t: Date.now()}); save(); updateBackup(); setTimeout(render);   // not while the box is losing focus
    toast(tr('set.rem.report_day_set', {day: d}), () => undoMarks(before)); return;
  }
  if (e.target.dataset && e.target.dataset.bkhours) {          // Settings > Reminders: hours between automatic backups
    const h = Math.round(+e.target.value);
    if (!(h >= 0 && h <= 720)) { e.target.value = backupHours(); toast(tr('set.rem.bk_bad'), null); return; }
    const before = JSON.stringify(marks);
    marks['pref:backup'] = Object.assign({}, marks['pref:backup'] || {}, {hours: h, t: Date.now()}); save(); updateBackup(); setTimeout(render);
    toast(h ? (h === 1 ? tr('set.rem.bk_set_one') : tr('set.rem.bk_set_n', {n: h})) : tr('set.rem.bk_set_off'), () => undoMarks(before)); return;
  }
  if (e.target.dataset && e.target.dataset.recnote !== undefined) {   // your one-line note on a recruitment firm
    const k = 'rec:' + e.target.dataset.recnote;
    marks[k] = Object.assign({}, marks[k] || {}, {note: e.target.value.trim(), t: Date.now()}); save(); updateBackup();
    toast('Note saved', null); return;
  }
  if (e.target.dataset && e.target.dataset.fupick) {           // Done, then a date picked for the next follow-up
    if (e.target.value) followNext(e.target.dataset.fupick, e.target.value);
    return;
  }
  const f = e.target.dataset && e.target.dataset.track;
  if (!f) return;
  if (f === 'stage' && e.target.dataset.kbd && e.isTrusted) { e.target.dataset.pend = '1'; return; }      // K6-06: waits for Enter or the box losing focus

  const k = e.target.closest('.card, .approw').dataset.key, m = marks[k] || (marks[k] = {});   // a card or a compact application row
  m[f] = e.target.value.trim(); m.t = decisionTime(m);
  if (f === 'stage') m.stage_at = m.t;        // the person chose this stage now: Statistics can tell it from a stage that only came with the old marks (activity().stage_source)
  save(); updateBackup();
  if (f !== 'note') render(); else toast('Note saved', null);
  if (f === 'stage' || f === 'applied_at' || f === 'follow_up') reloadTrackerAfterMark();
  if (f === 'stage' && m.applied && CLOSED_STAGE.test(stageOf(m))) toast(tr('dash.ap.t_finished', {stage: stageWord(stageOf(m))}), null);
});
// ---- S55 Keyboard shortcuts: '?' (outside a field) opens this list. Every word comes from packs/keys_copy.json (D.keys_copy); the rows say what the keydown handler below does and
// tests/test_walk_r44.py checks every key the handler reads is in them. Find a key filters the rows; Escape or Close shuts it and focus goes back to where it was.
const KC = D.keys_copy || {};
function keysOverlay() {
  let d = document.getElementById('keysbox');
  if (d && d._lang !== I18N.language) { d.remove(); d = null; }      // the words follow the chosen language
  if (!d) {
    d = document.createElement('dialog'); d.id = 'keysbox'; d.className = 'jfdlg'; d.setAttribute('aria-labelledby', 'keys-h'); d._lang = I18N.language;
    const kt = s => s ? tr(s) : '';      // the pack holds catalogue keys (dash.keys.*)
    d.innerHTML = `<h3 id="keys-h">${esc(kt(KC.title))}</h3><input id="keys-q" type="search" placeholder="${esc(kt(KC.find))}" aria-label="${esc(kt(KC.find))}">
      <div id="keys-rows"></div><p class="when">${esc(kt(KC.note))}</p><button class="btn" id="keys-x">${esc(kt(KC.close))}</button>`;
    document.body.appendChild(d);
    const draw = () => { const q = d.querySelector('#keys-q').value.trim().toLowerCase();
      d.querySelector('#keys-rows').innerHTML = (KC.groups || []).map(g => { const r = g.rows.filter(([k, w]) => !q || k.toLowerCase().includes(q) || kt(w).toLowerCase().includes(q));
        return r.length ? `<h4 class="grp">${esc(kt(g.name))}</h4><table class="act">${r.map(([k, w]) => `<tr><td><kbd>${esc(k)}</kbd></td><td>${esc(kt(w))}</td></tr>`).join('')}</table>` : ''; }).join('') || `<p class="when">${esc(kt(KC.none))}</p>`; };
    d.querySelector('#keys-q').addEventListener('input', draw);
    d.querySelector('#keys-x').addEventListener('click', () => d.close());
    d.addEventListener('click', ev => { if (ev.target === d) d.close(); });      // a click outside shuts it
    d._draw = draw;
  }
  d.querySelector('#keys-q').value = ''; d._draw();
  if (!d.open) d.showModal();
  d.querySelector('#keys-q').focus();
}
// SEARCH-QUALITY-01 labelling round, "Teach Job Finder" (owner, 30 Nov 2026): one advert at a time, one press: Suitable, one of the Reject quick
// reasons (QUICK_REASONS, stored with reasonCode as on a Reject) or Skip; Undo takes back the last press. The server keeps owner_labels.json
// (jf/label_round.py) and picks the cards; nothing here touches marks, so a label never rejects a job on Decide. Keys work only while it is open.
const teach = {q: [], counts: {done: 0}, target: 60, most: 100, last: '', busy: false, msg: ''};
function teachCard(d) {
  const byKey = new Map(D.jobs.map(j => [j.key, j]));
  const key = teach.q.find(k => byKey.has(k)), j = key && byKey.get(key);
  const n = teach.counts.done || 0;
  d.querySelector('#teach-prog').textContent = tr('teach.progress', {n, target: teach.target});
  d.querySelector('#teach-bar').style.width = Math.min(100, Math.round(100 * n / teach.target)) + '%';
  d.querySelector('#teach-undo').disabled = !teach.last || teach.busy;
  d.querySelector('#teach-msg').textContent = teach.msg || (n >= teach.target ? tr('teach.done', {n, most: teach.most}) : '');
  const body = d.querySelector('#teach-card');
  if (!j || n >= teach.most) { body.innerHTML = `<p class="when">${esc(tr('teach.empty'))}</p>`; body.dataset.key = ''; d.querySelectorAll('[data-teach]').forEach(b => { b.disabled = true; }); return; }
  body.dataset.key = j.key;
  const facts = [j.employer, j.location, j.seniority, j.industry, j.salary].filter(Boolean).map(esc).join(' &middot; ');
  const text = String(advertPreview(j) || j.summary || '').slice(0, 700);
  body.innerHTML = `<h4 id="teach-t">${esc(j.title)}</h4><p>${facts}</p><p class="when">${esc(tr('teach.verdict', {cat: catWord(j.category)}))}</p>`
    + (text ? `<p class="teach-text">${esc(text)}${text.length >= 700 ? '&hellip;' : ''}</p>` : '');
  d.querySelectorAll('[data-teach]').forEach(b => { b.disabled = teach.busy; });
}
function teachApply(d, r) {
  if (!r || !r.ok) { teach.msg = r && r.unreadable ? tr('teach.damaged') : tr('teach.failed'); return; }
  teach.q = r.queue || []; if (r.undone) teach.q = [r.undone].concat(teach.q.filter(k => k !== r.undone));      // the card taken back is shown again at once
  teach.counts = r.counts || {done: 0}; teach.target = r.target || 60; teach.most = r.most || 100; teach.last = r.last || ''; teach.msg = '';
}
function teachSend(d, route, body) {
  if (teach.busy || !window.JF_CTL) return;
  teach.busy = true; teachCard(d);
  window.JF_CTL.post('/api/labels/' + route, body).then(r => teachApply(d, r)).catch(e => { teach.msg = tr('teach.failed'); jfWarn('saving a label of the labelling round', e); })
    .finally(() => { teach.busy = false; teachCard(d); });
}
function teachPress(d, answer, why) {
  const key = d.querySelector('#teach-card').dataset.key; if (!key) return;
  const j = D.jobs.find(x => x.key === key) || {};
  teachSend(d, 'press', {key, answer, reason: why || '', reason_code: why ? reasonCode(why, j) : ''});
}
function teachOverlay() {
  let d = document.getElementById('teachbox');
  if (d && d._lang !== I18N.language) { d.remove(); d = null; }
  if (!d) {
    d = document.createElement('dialog'); d.id = 'teachbox'; d.className = 'jfdlg'; d.setAttribute('aria-labelledby', 'teach-h'); d._lang = I18N.language;
    d.innerHTML = `<h3 id="teach-h">${esc(tr('teach.title'))}</h3><p class="when">${esc(tr('teach.intro'))}</p>
      <p><b id="teach-prog" aria-live="polite"></b></p><div class="teach-track"><div id="teach-bar"></div></div>
      <div id="teach-card" aria-live="polite"></div>
      <p><button class="btn primary" type="button" data-teach="suitable">${esc(tr('teach.suitable'))} <kbd>S</kbd></button></p>
      <p class="whyrow"><b>${esc(tr('teach.not_because'))}</b> ${QUICK_REASONS.map((k, i) => `<button class="btn small" type="button" data-teach="reject" data-why="${k}">${esc(REASON_LABEL[k])} <kbd>${i + 1}</kbd></button>`).join(' ')}</p>
      <p><button class="btn ghost" type="button" data-teach="skip">${esc(tr('teach.skip'))}</button> <button class="btn ghost" type="button" id="teach-undo">${esc(tr('teach.undo'))}</button> <button class="btn" type="button" id="teach-x">${esc(tr('teach.stop'))}</button></p>
      <p class="when" id="teach-msg" role="status"></p><p class="when">${esc(tr('teach.keys'))}</p>`;
    document.body.appendChild(d);
    d.addEventListener('click', ev => {
      const b = ev.target.closest('[data-teach]');
      if (b && !b.disabled) return teachPress(d, b.dataset.teach, b.dataset.why);
      if (ev.target.closest('#teach-undo')) return teachSend(d, 'undo', {});
      if (ev.target.closest('#teach-x') || ev.target === d) d.close();
    });
    document.addEventListener('keydown', ev => {      // on the document, so the keys still work after a clicked button was disabled and lost the focus (Opus review)
      if (!d.open || ev.repeat || ev.ctrlKey || ev.altKey || ev.metaKey) return;      // a held key judges one card, not one per repeat
      const k = ev.key.toLowerCase(), i = '123456'.indexOf(ev.key);
      if (k === 's') teachPress(d, 'suitable');
      else if (i >= 0 && ev.key.length === 1) teachPress(d, 'reject', QUICK_REASONS[i]);
      else if (ev.key === ' ') teachPress(d, 'skip');
      else if (ev.key === 'Backspace') teachSend(d, 'undo', {});
      else return;
      ev.preventDefault();
    });
  }
  teach.msg = ''; teachCard(d);
  if (!d.open) d.showModal();
  teachSend(d, 'state', {});
}
// the button sits beside 'New since last visit' on Decide; drawn here so a page written by an older version gets it too
(() => {
  const nb = document.getElementById('newbtn');
  if (!nb || document.getElementById('teachbtn')) return;
  const b = document.createElement('button'); b.className = 'btn ghost'; b.id = 'teachbtn'; b.type = 'button';
  b.dataset.i18n = 'teach.open'; b.dataset.i18nTitle = 'teach.open_tip'; b.textContent = tr('teach.open'); b.title = tr('teach.open_tip');
  nb.after(b);
  b.addEventListener('click', teachOverlay);
})();
// K6-01: the letter shortcuts can be switched off in the Job Finder menu (saved with the profile's marks as pref:keys, like the hints switch)
const lettersOn = () => (marks['pref:keys'] || {}).off !== true;
const keysBlocked = () => !!document.querySelector('dialog[open]') || !!(document.getElementById('hsheet') && !document.getElementById('hsheet').hidden);
const syncKeysSwitch = () => document.querySelectorAll('[data-keys-set]').forEach(b => b.setAttribute('aria-checked', String((b.dataset.keysSet === 'off') === !lettersOn())));
document.addEventListener('click', e => {
  const c = e.target.closest('[data-keys-set]'); if (!c) return;
  marks['pref:keys'] = {off: c.dataset.keysSet === 'off', t: Date.now()}; save(); updateBackup(); syncKeysSwitch();
});
document.addEventListener('keydown', e => {
  if (tailorKey(e)) return;
  if (e.target.id === 'w-new' && e.key === 'Enter') { document.getElementById('w-add').click(); return; }
  if (e.target.id === 'wn-q' && e.key === 'Enter') { document.getElementById('wn-go').click(); return; }
  if (e.target.dataset && e.target.dataset.lk && e.key === 'Enter' && lk.dirty) { e.preventDefault(); const b = document.querySelector('[data-lksave]'); if (b) b.click(); return; }      // R61-7: Return in an answer saves it
  if (e.target.dataset && e.target.dataset.padd && e.key === 'Enter') { document.querySelector(`[data-paddbtn="${e.target.dataset.padd}"]`).click(); return; }
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  const tag = (e.target.tagName || '').toLowerCase();
  if (e.key === '/' && !['input', 'textarea', 'select'].includes(tag)) { e.preventDefault(); document.getElementById('find').focus(); return; }
  if (e.key === 'Escape') { const results = document.getElementById('findres'); if (!results.hidden && e.target.closest && e.target.closest('#findres a')) document.getElementById('find').focus(); results.hidden = true; document.getElementById('bellpanel').hidden = true; }   // K6-04: a result returns to Find; Find results and the bell close on Escape
  if (e.key === 'Escape' && ['input', 'select'].includes(tag)) { e.target.blur(); return; }
  const kz = e.key.toLowerCase();
  // K6-01: Z (Undo) also works on a tick box; every other letter key never does
  if (kz === 'z' && undo && tag === 'input' && e.target.type === 'checkbox' && lettersOn() && !keysBlocked()) { const u = undo, from = toastFrom; undo = null; hideToast(); u(); focusBack(from, false); return; }
  if (['input', 'textarea', 'select'].includes(tag)) return;
  if (e.key === '?') { e.preventDefault(); keysOverlay(); return; }
  // K6-01 (audit 06): the letter and number keys run only when no dialog and no menu is open, and only if the person has not switched them off.
  // On the page itself or on a job card they act on the chosen job; on a button or a link only Z (Undo) does, so a slip never rejects a job that cannot be seen.
  if (!lettersOn() || keysBlocked()) return;
  const onPage = e.target === document.body || e.target === document.documentElement || !!(e.target.classList && e.target.classList.contains('card'));
  if (!onPage && !(kz === 'z' && undo)) return;
  const k = kz, list = cardEls();
  if ('jk'.includes(k) && k.length === 1) {
    if (!list.length) return;
    kbd = true;
    const i = list.findIndex(c => c.dataset.key === sel);
    select(list[k === 'j' ? Math.min(i + 1, list.length - 1) : Math.max(i < 0 ? 0 : i - 1, 0)].dataset.key, true);
    return;
  }
  if (/^[1-6]$/.test(k)) {              // keys 1-5: the five tabs; 1 again switches New matches / Needs review; 6: Applications
    const id = k === '6' ? 'apps' : mainTabs()[+k - 1].id;
    st.tab = id === 'new' && st.tab === 'new' ? 'review' : id;
    stay.clear(); kbd = true; sel = null; render(); const c = cardEls()[0]; if (c) select(c.dataset.key, false);
    window.scrollTo({top: document.getElementById('tabs').offsetTop - 12}); return;
  }
  if (k === 'z' && undo) { const u = undo, from = toastFrom; undo = null; hideToast(); u(); focusBack(from, false); return; }
  if (!sel || !list.some(c => c.dataset.key === sel)) return;
  const j = D.jobs.find(x => x.key === sel);
  if (k === 'o' && j.url) { opened(j.key); window.open(j.url, '_blank', 'noopener'); return; }
  if (k === 'v' && canReadAdvert(j)) { toggleAdvert(j); return; }
  // S, X and R only on New jobs, A on New jobs and Saved: a key press never un-saves a job or rejects an application
  if ('sxr'.includes(k) && !JUDGE_TABS.has(st.tab)) return;
  if (k === 'a' && !(JUDGE_TABS.has(st.tab) || st.tab === 'saved')) return;
  const what = {s: 'saved', x: 'rejected', r: 'reviewed', e: 'toggle', a: 'applied'}[k];
  if (what) {
    e.preventDefault();
    const at0 = cardEls().findIndex(x => x.dataset.key === sel);
    if (actFromCard(sel, what)) return;
    // AZ3-W2: pressed with focus on the page itself, the redraw leaves focus on the body and the next Tab starts from the top of the page: focus goes to the first control of the card now
    // in place (the one the focus keeper uses after a click) and the message line is put after it, so one Tab reaches Undo
    if (what !== 'toggle' && (!document.activeElement || document.activeElement === document.body)) { kbToast = true; undoAnchor(at0); }   // R-W5-1: see undoAnchor; kbToast keeps it so after a redraw that drops focus
  }
});
document.getElementById('list').addEventListener('mousedown', e => {
  const c = e.target.closest('.card');
  if (c && kbd) select(c.dataset.key, false);
});
// the tab and filters survive a reload of the page (for example after a search started from here), for this browser tab only
try {
  const keep = JSON.parse(sessionStorage.getItem('jobfinder-view') || 'null');
  if (keep && keep.v === 1) {
    Object.assign(st, keep.st);
    if (st.tab === 'applied') st.tab = 'mine';      // the Applied list is part of My job search since workflow stage 1
    for (const [id, k] of [['f-area','area'],['f-quality','quality'],['f-intl','intl'],['f-age','age'],['f-basis','basis'],['f-source','source'],['f-role','role'],['f-sort','sort']]) {
      const el = document.getElementById(id);
      el.value = st[k] || (k === 'sort' ? 'score' : '');
      if (el.value !== (st[k] || (k === 'sort' ? 'score' : ''))) st[k] = k === 'sort' ? 'score' : '';   // an option that no longer exists
    }
    document.getElementById('f-q').value = st.q || '';
  }
} catch (e) {}
// walk W45 (S8 section 2): the address #/decide, #/apply, #/follow-up, #/settings or #/statistics opens that tab, over the one kept for this browser tab
try {
  const fromAddr = drillFromHash(location.hash);
  if (fromAddr) { drill = fromAddr; st.tab = 'drill'; }
  if (location.hash.startsWith('#/experience/made')) { mdParse(); st.tab = 'made'; }          // S31
  xParse(); setTimeout(xLoad, 0);        // Your experience: the tab's count and the page's words, after the first draw
  const route = fcKeyOf() || jpKeyOf() ? 'saved' : location.hash.startsWith('#/follow-up/report') ? 'report' : (location.hash.startsWith('#/experience') && !location.hash.startsWith('#/experience/made')) ? 'experience' : stabFromHash(location.hash) ? 'profile' : fbFromHash(location.hash) || {'#/decide': 'new', '#/apply': 'saved', '#/follow-up': 'mine', '#/settings': 'profile', '#/statistics': 'stats', '#/health': 'health', '#/trash': 'trash'}[healthFocusParse(location.hash).path];
  if (route === 'report') RS.sel = location.hash.split('/')[3] || '';
  if (route === 'profile' && stabFromHash(location.hash)) stabSet(stabFromHash(location.hash));      // N-A: a typed Settings address opens that tab
  if (route && TABS.concat([{id:'mine'}, {id:'profile'}, {id:'stats'}, {id:'health'}, {id:'trash'}, {id:'tasks'}, {id:'people'}, {id:'questions'}, {id:'prepare'}, {id:'application'}, {id:'experience'}]).some(x => x.id === route)) st.tab = route;
} catch (e) { jfWarn('opening the tab named in the address', e); }
const paintView = render;
// N-B: the name Job Finder is the way Home: it opens Decide from any screen (a page opened from a list keeps its Back step)
document.addEventListener('click', e => {
  if (!e.target.closest || !e.target.closest('[data-home]')) return;
  e.preventDefault();
  if (jpKeyOf()) { jp.key = ''; try { history.replaceState(history.state, '', '#/decide'); } catch (err) { jfWarn('leaving the job page address', err); } }
  if (st.tab !== 'new') navPush();
  st.tab = 'new'; st.only = ''; stay.clear(); render(); window.scrollTo(0, 0);
});
// N-B: the fixed top block's height, so the other bars that stick (bulk, Settings head, buttons) sit under it and a jump never lands behind it
try {
  const fx = document.getElementById('fixedtop'), nv = document.querySelector('nav.tabs');
  const fixedH = () => { const el = fx && getComputedStyle(fx).display !== 'contents' ? fx : nv; document.documentElement.style.setProperty('--fixedh', (el ? el.offsetHeight : 0) + 'px'); };
  fixedH(); if (window.ResizeObserver) { const ro = new ResizeObserver(fixedH); if (fx) ro.observe(fx); if (nv) ro.observe(nv); } addEventListener('resize', fixedH);
} catch (e) { jfWarn('measuring the fixed header', e); }
// R-05 (the owner, 26 Nov): every screen has a visible name and its own browser-tab title ('Statistics - Job Finder'); the words are catalogue rows pg.*
const PAGE_NAMES = {new: () => tr('pg.decide'), review: () => tr('pg.decide'), seen: () => tr('pg.decide'), titleonly: () => tr('pg.decide'), rejected: () => tr('pg.decide'), low: () => tr('pg.decide'), saved: () => tr('pg.apply'), applied: () => tr('pg.apply'),
  mine: () => tr('pg.follow_up'), tasks: () => tr('pg.tasks'), people: () => tr('pg.people'), questions: () => tr('pg.questions'), made: () => tr('pg.made'), apps: () => tr('pg.apps'), recruiters: () => tr('pg.recruiters'), stats: () => tr('pg.stats'), report: () => tr('pg.reports'),
  health: () => tr('pg.health'), experience: () => tr('pg.experience'), profile: () => tr('pg.settings'), trash: () => tr('pg.trash'), drill: () => tr('pg.drill')};
function setPageName() {
  const name = (PAGE_NAMES[st.tab] || (() => tr('pg.other')))(), h = document.getElementById('pagename');
  if (h && h.textContent !== name) h.textContent = name;
  const active = document.activeElement;
  if (st.tab === 'health' && h && !hfocus.focus && (!active || active === document.body || !active.isConnected)) h.focus({preventScroll: true});
  document.title = PAGE_NAMES[st.tab] ? tr('pg.title', {page: name}) : name;
}
addEventListener('hashchange', () => { if (fcKeyOf() && (st.tab !== 'saved' || fc.key !== fcKeyOf())) { st.tab = 'saved'; render(); } });   // S69: a Check the files address opens that page on Apply
// R41-13 (jf-res15): a page opened by an address (a link to #/follow-up/report, #/health ..., or a list's own address) is opened like a click on its tab: the place you were is pushed first,
// so Back says where you really were (it kept the label of an older page) and takes you there
const HASH_TABS = {'#/decide': 'new', '#/apply': 'saved', '#/follow-up': 'mine', '#/settings': 'profile', '#/statistics': 'stats', '#/health': 'health', '#/trash': 'trash'};
addEventListener('hashchange', () => {
  if (location.hash.startsWith('#/experience/made')) { mdParse(); MS.r = null; st.tab = 'made'; render(); window.scrollTo(0, 0); return; }
  const h = location.hash, d = drillFromHash(h), healthLink = healthFocusParse(h), route = d ? 'drill' : h.startsWith('#/follow-up/report') ? 'report' : (h.startsWith('#/experience') && !h.startsWith('#/experience/made')) ? 'experience' : fbFromHash(h) || (stabFromHash(h) ? 'profile' : HASH_TABS[healthLink.path]);
  const sh = stabFromHash(h);
  if (sh && st.tab === 'profile' && sh !== stab) { stabSet(sh); render(); window.scrollTo(0, 0); return; }
  if (sh && st.tab === 'profile' && h.split('?')[0] !== '#/settings/' + sh) { render(); return; }      // an old address of a tab already open (#/settings/paid on Search sources) is redrawn so the bar shows the tab's own address
  if (route === 'experience' && st.tab === route) { xParse(); render(); return; }       // Back between the import and the review of Your experience
  if (route === 'health' && healthLink.focus) {
    hfocus = healthLink;
    if (st.tab === route) { healthFocusApply(); return; }
  }
  if (!route || (st.tab === route && !d)) return;
  if (sh) stabSet(sh);
  navPush(); if (route === 'experience') { xParse(); setTimeout(xLoad, 0); } if (d) drill = d; if (route === 'report') RS.sel = h.split('/')[3] || '';
  st.tab = route; st.only = ''; stay.clear(); render(); window.scrollTo(0, 0);
});
render = function () { paintView(); setPageName(); try { const at = st.tab === 'drill' && drill ? drillHash(drill) : fbTab() ? fbHashOf(st.tab) : st.tab === 'experience' ? xHash() : st.tab === 'made' ? (location.hash.startsWith('#/experience/made') ? location.hash : '#/experience/made') : st.tab === 'health' ? '#/health' : st.tab === 'trash' ? '#/trash' : st.tab === 'profile' ? '#/settings/' + stab : st.tab === 'report' ? '#/follow-up/report' + (RS.sel ? '/' + RS.sel : '') : (location.hash === '' || location.hash === '#/' || location.hash in HASH_TABS || /^#\/(stats\/|settings\/|health|follow-up|experience|application)/.test(location.hash)) ? ({new: '#/decide', saved: '#/apply', mine: '#/follow-up', profile: '#/settings', stats: '#/statistics'}[mainTabOf(st.tab)] || '#/') : ''; if (at && location.hash !== at) history.replaceState(history.state, '', at); } catch (e) {} try { sessionStorage.setItem('jobfinder-view', JSON.stringify({v: 1, st})); } catch (e) {} };
// K6-02 (audit 06): the focus keeper. Almost every press redraws the page, which dropped the focused control and sent the next Tab back to the Find box. Before a redraw the focused
// control is remembered by a mark (its id, or its job card plus its own data-attributes and words); after it, the same control is focused again. If it is gone (the card left the list)
// the next card's first control takes the focus, and if there is none the page name does. Nothing happens when the control survived the redraw, so typing in a box is never disturbed.
const FOCUSABLE = 'a[href],button,input,select,textarea,summary,[tabindex]:not([tabindex="-1"])';
const markScope = el => el.closest('[data-key],[data-appkey],[data-row]');
const markSig = el => el.tagName + '|' + [...el.attributes].filter(a => /^data-/.test(a.name) && a.name !== 'data-key').map(a => a.name + '=' + a.value).sort().join(',') + '|' + (el.getAttribute('aria-label') || el.textContent || el.value || '').trim().slice(0, 40);
const markIn = root => [...root.querySelectorAll(FOCUSABLE)].filter(x => !x.closest('[hidden]'));
function focusMark() {
  const el = document.activeElement;
  if (!el || el === document.body || el === document.documentElement || !el.closest) return null;
  const scope = markScope(el), sig = markSig(el);
  const attr = !scope ? '' : scope.dataset.key !== undefined ? 'data-key' : scope.dataset.appkey !== undefined ? 'data-appkey' : 'data-row';
  return {el, id: el.id || '', sig, scopeAttr: attr, scopeKey: scope ? scope.getAttribute(attr) : null,
    idxIn: scope ? markIn(scope).indexOf(el) : -1, occ: scope ? 0 : markIn(document).filter(x => markSig(x) === sig).indexOf(el),
    cardKeys: cardEls().map(c => c.dataset.key)};
}
function focusBack(m, force) {
  if (!m) return;
  if (!force && m.el.isConnected && document.activeElement !== document.body) return;        // the control survived, or focus is somewhere sensible already
  const go = el => { if (el) el.focus({preventScroll: true}); return !!el; };
  if (m.id && go(document.getElementById(m.id))) return;
  if (m.scopeKey !== null) {
    const scope = [...document.querySelectorAll('[' + m.scopeAttr + ']')].find(x => x.getAttribute(m.scopeAttr) === m.scopeKey);
    if (scope) { const own = markIn(scope); if (go(own.find(x => markSig(x) === m.sig) || (pos => pos[Math.min(Math.max(m.idxIn, 0), pos.length - 1)])(own))) return; }
    const now = cardEls();        // the job left this list: the next one takes its place
    if (now.length) { const at = Math.max(m.cardKeys.indexOf(m.scopeKey), 0), c = now[Math.min(at, now.length - 1)]; if (go(markIn(c)[0])) return; }
  } else {
    const same = markIn(document).filter(x => markSig(x) === m.sig);
    if (go(same[Math.min(Math.max(m.occ, 0), same.length - 1)])) return;
  }
  go(document.getElementById('pagename'));
}
// K6-03: the one place that says something to a screen reader without drawing it (the screen's name and count after a change, how many Find results); the message line is the other
function say(text) {
  const r = document.getElementById('saynow'); if (!r) return;
  r.replaceChildren(); setTimeout(() => { r.append(text); }, 60);
}
let sayTab = null;
let dlgWas = false, dlgOpener = null;
const renderPlain = render;
render = function () {
  const m = focusMark(), t = document.getElementById('toast');
  if (t && t.parentNode !== document.body) document.body.appendChild(t);       // the message line is put next to the focused control again after the redraw (K6-03)
  renderPlain();
  kbdEnhance();
  const dlgNow = !!document.querySelector('.yddlg,.trdialog');      // R123-2: an in-page dialog remembers what opened it and gives focus back there when it goes
  if (dlgNow && !dlgWas) dlgOpener = m;
  focusBack(m, false);
  if (!dlgNow && dlgWas && dlgOpener) focusBack(dlgOpener, true);
  if (!dlgNow) dlgOpener = null;
  dlgWas = dlgNow;
  placeToast();
  if (kbToast && undo && document.getElementById('toast').classList.contains('show') && (!document.activeElement || document.activeElement === document.body)) undoAnchor(0);
  if (st.tab !== sayTab) { const first = sayTab === null; sayTab = st.tab; if (!first) say(tr('say.screen', {name: (document.getElementById('pagename') || {}).textContent || '', count: (document.getElementById('showing') || {}).textContent || ''})); }
};
// K6-04: clickable means button. A link with no address (<a data-...>), and a heading or span a click handler listens for, get the button role, a place in
// the Tab order, and Enter and Space; "Why it fits" says whether it is open. Nothing is left that only a mouse can use. Called after every redraw and after the Find list.
function kbdEnhance(root) {
  const r = root || document;
  r.querySelectorAll('a:not([href])').forEach(a => { if (!a.hasAttribute('role')) a.setAttribute('role', 'button'); if (!a.hasAttribute('tabindex')) a.setAttribute('tabindex', '0'); });
  r.querySelectorAll('[role=button]:not(button):not([tabindex])').forEach(x => x.setAttribute('tabindex', '0'));
  r.querySelectorAll('[data-fppanel]').forEach(h => { const c = h.closest('.card'), s = c && fp.get(c.dataset.key); h.setAttribute('aria-expanded', s && s.open ? 'true' : 'false'); });
}
document.addEventListener('keydown', e => {
  if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || (e.key !== 'Enter' && e.key !== ' ')) return;
  const t = e.target;
  if (!t || !t.getAttribute || t.getAttribute('role') !== 'button' || /^(BUTTON|INPUT|TEXTAREA|SELECT|SUMMARY)$/.test(t.tagName) || (t.tagName === 'A' && t.hasAttribute('href'))) return;
  e.preventDefault(); t.click();
});
// K6-09: the first Tab stop is "Skip to the list"; it puts focus on the page name, so the next Tab is the first control of the list
document.addEventListener('click', e => { const k = e.target.closest('[data-skip]'); if (!k) return; e.preventDefault(); const h = document.getElementById('pagename'); if (h) { h.focus(); h.scrollIntoView({block: 'start'}); } });
// Find: Down and Up move through the results (the box, then each result); Enter on a result opens it (the keydown above), Escape goes back to the box
document.addEventListener('keydown', e => {
  if ((e.key !== 'ArrowDown' && e.key !== 'ArrowUp') || e.ctrlKey || e.metaKey || e.altKey) return;
  const box = document.getElementById('findres'), find = document.getElementById('find');
  if (!box || box.hidden || !find) return;
  const stops = [find, ...box.querySelectorAll('a')], at = stops.indexOf(document.activeElement);
  if (at < 0) return;
  const to = stops[Math.min(Math.max(at + (e.key === 'ArrowDown' ? 1 : -1), 0), stops.length - 1)];
  e.preventDefault(); to.focus();
});
// K6-06: a stage picked with the arrow keys is saved when the box loses focus or Enter is pressed, never on each step (the page redraws and the row may move); a pick with the mouse saves at once
document.addEventListener('keydown', e => {
  const s = e.target; if (!s || s.tagName !== 'SELECT' || !s.dataset || s.dataset.track !== 'stage') return;
  if (e.key === 'Enter') { if (s.dataset.pend) { e.preventDefault(); stageCommit(s); } return; }
  if (/^(Arrow(Up|Down)|Home|End|PageUp|PageDown|[a-zA-Z0-9])$/.test(e.key) && !e.ctrlKey && !e.metaKey) s.dataset.kbd = '1';
});
document.addEventListener('focusout', e => { const s = e.target; if (s && s.dataset && s.dataset.track === 'stage' && s.dataset.pend) setTimeout(() => stageCommit(s), 0); });
document.addEventListener('pointerdown', e => { const s = e.target; if (s && s.dataset && s.dataset.track === 'stage') delete s.dataset.kbd; });
function stageCommit(s) {
  const row = s.closest('.card,.approw'), k = row && (row.dataset.key || row.dataset.appkey), keep = document.activeElement === s;
  delete s.dataset.pend; delete s.dataset.kbd; s.dispatchEvent(new Event('change', {bubbles: true}));
  if (keep && k && !(document.activeElement && document.activeElement.matches('select[data-track="stage"]'))) { const n = [...document.querySelectorAll('[data-track="stage"]')].find(x => { const r = x.closest('.card,.approw'); return r && (r.dataset.key === k || r.dataset.appkey === k); }); if (n) n.focus({preventScroll: true}); }      // K6-06: focus stays on that row's Stage
}
// R43-4: the page is drawn from the last redraw, so the CV list (and the 'Add your CV' step) could be older than the folder; read it once when the page has loaded
window.addEventListener('load', () => { if (window.JF_CTL && D.cvs !== undefined) loadCvs(); });
function backupMade() { rs.list = null; rs.loading = false; if (st.tab === 'profile') render(); }   // R-W5-4: every place that makes a backup calls this, so the Restore list is read again and never says 'No backup was found' beside 'Backup made.'
window.addEventListener('jf-backup-made', backupMade);      // R43-3: a backup just made is in the Restore list at once

// ---- Header menus (26 Nov: option B): Do, How it's going and the Job Finder menu are three buttons that open one sheet showing their own groups; on a phone the
// Job Finder button shows every group. Menu lines act through data-tab (the pages), data-click (a button of the Run bar), data-dialog (Help, About) or data-theme-set.
// Keyboard: Enter or Space opens (ArrowDown too, first line focused); arrows, Home and End move; Esc closes and gives focus back to the button; Tab closes.
let menuBtn = null;

// K6-07: one dialog helper. Every dialog that opens is remembered with what opened it (the header menu's own button when it came from a menu line, else the
// focused control) and gives focus back there when it closes; a dialog that is drawn in the page (Delete all my data, the Trash question) holds Tab inside it.
let menuFrom = null;
const showModalPlain = HTMLDialogElement.prototype.showModal;
HTMLDialogElement.prototype.showModal = function () {
  if (this.id === 'about-box' && I18N.app_version && !this.querySelector('#about-version')) {
    const version = document.createElement('p');
    version.id = 'about-version';
    version.className = 'when';
    version.textContent = tr('dash.about.version', {version: I18N.app_version});
    this.querySelector('#about-h').after(version);
  }
  this._opener = menuFrom || document.activeElement;
  showModalPlain.call(this);
};
document.addEventListener('close', e => {
  const d = e.target, from = d && d._opener; if (!d || d.tagName !== 'DIALOG') return;
  d._opener = null; if (typeof setPageName === 'function') setPageName();      // R123: Help and About change the tab title while open; it is the screen's again on close
  if (from && from !== document.body && document.contains(from)) setTimeout(() => { try { from.focus(); } catch (err) { /* the control is gone: focus stays where it is */ } }, 0);
}, true);
document.addEventListener('keydown', e => {
  if (e.key !== 'Tab' || e.ctrlKey || e.metaKey || e.altKey) return;
  const dlg = document.querySelector('.yddlg[aria-modal="true"],.trdialog'); if (!dlg) return;
  const stops = [...dlg.querySelectorAll('a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])')].filter(x => x.offsetParent !== null);
  if (!stops.length) return;
  const at = stops.indexOf(document.activeElement), first = stops[0], last = stops[stops.length - 1];
  if (at < 0) { e.preventDefault(); (e.shiftKey ? last : first).focus(); }
  else if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
});
const sheetEl = () => document.getElementById('hsheet');
const menuItems = () => [...sheetEl().querySelectorAll('.mg:not([hidden]) [role=menuitem]:not([aria-disabled=true]),.mg:not([hidden]) [role=menuitemradio]')];
function closeMenus(focusBack) {
  const sh = sheetEl(); if (!sh) return;
  sh.hidden = true;
  document.querySelectorAll('[data-menu]').forEach(b => { b.setAttribute('aria-expanded', 'false'); b.classList.remove('open'); });
  const b = menuBtn; menuBtn = null;
  if (focusBack && b) b.focus();
}
function openMenu(btn, focusFirst) {
  const sh = sheetEl(); if (!sh) return;
  closeMenus(false);
  const key = btn.dataset.menu;
  sh.querySelectorAll('.mg').forEach(g => { g.hidden = false; });      // N-C: one menu, three groups, the same at every width
  sh.dataset.for = key;
  sh.querySelectorAll('[data-click]').forEach(m => { const t = document.querySelector(m.dataset.click); m.setAttribute('aria-disabled', !t || t.disabled ? 'true' : 'false'); m.title = t ? (t.disabled ? 'Not while a search is running.' : m.title) : 'Open Job Finder with Open Job Finder.bat to use this.'; });
  sh.querySelectorAll('[data-theme-set]').forEach(b => b.setAttribute('aria-checked', String(b.dataset.themeSet === curTheme())));
  syncTipsSwitch(); syncKeysSwitch();
  sh.hidden = false;
  const r = btn.getBoundingClientRect();
  // The menu is absolute inside the sticky header on desktop and the page on mobile.
  const top = sh.offsetParent.getBoundingClientRect().top;
  sh.style.top = (r.bottom - top + 6) + 'px';
  sh.style.right = Math.max(8, document.documentElement.clientWidth - r.right) + 'px';
  menuBtn = btn;
  btn.setAttribute('aria-expanded', 'true'); btn.classList.add('open');
  const its = menuItems(); if (focusFirst && its.length) its[0].focus();
}
document.addEventListener('click', e => {
  const b = e.target.closest('[data-menu]');
  if (b) { if (b.getAttribute('aria-expanded') === 'true') closeMenus(true); else openMenu(b, false); return; }
  const it = e.target.closest('.hsheet [role=menuitem],.hsheet [role=menuitemradio]');
  if (!it) { if (!e.target.closest('.hsheet')) closeMenus(false); return; }
  if (it.getAttribute('aria-disabled') === 'true') { e.preventDefault(); return; }
  menuFrom = menuBtn; setTimeout(() => { menuFrom = null; }, 600);      // K6-07: a dialog opened by this menu line gives focus back to the menu's button
  if (it.dataset.themeSet) { setTheme(it.dataset.themeSet); sheetEl().querySelectorAll('[data-theme-set]').forEach(x => x.setAttribute('aria-checked', String(x === it))); return; }
  if (it.dataset.click) { const t = document.querySelector(it.dataset.click); closeMenus(false); if (t && !t.disabled) t.click(); return; }
  if (it.dataset.dialog) { closeMenus(false); const d = document.getElementById(it.dataset.dialog); if (d && d.showModal) { d.showModal(); const h = d.querySelector('h3'), back = document.title; if (h) document.title = tr('pg.title', {page: h.textContent}); d.addEventListener('close', () => { document.title = back; }, {once: true}); } return; }   // R95-9: Help and About have their own browser title while open
  if (it.id === 'impbtn') { closeMenus(false); return; }
  closeMenus(false);        // data-tab / data-stab lines: the page handlers above and below do the work
});
document.addEventListener('keydown', e => {
  const k = e.key, sh = sheetEl();
  const onBtn = e.target.closest && e.target.closest('[data-menu]');
  if (onBtn && (k === 'ArrowDown') && onBtn.getAttribute('aria-expanded') !== 'true') { e.preventDefault(); openMenu(onBtn, true); return; }
  if (onBtn && k === 'Enter' && false) return;
  if (!sh || sh.hidden) { const cm = document.querySelector('.ctlmore[open]'); if (cm && k === 'Escape') { cm.open = false; cm.querySelector('summary').focus(); } return; }
  if (k === 'Escape') { e.preventDefault(); closeMenus(true); return; }
  if (k === 'Tab') { closeMenus(false); return; }
  if (!e.target.closest('.hsheet') && !onBtn) return;
  const its = menuItems(); if (!its.length) return;
  const at = its.indexOf(document.activeElement);
  if (k === 'ArrowDown') { e.preventDefault(); its[(at + 1) % its.length].focus(); }
  else if (k === 'ArrowUp') { e.preventDefault(); its[(at <= 0 ? its.length : at) - 1].focus(); }
  else if (k === 'Home') { e.preventDefault(); its[0].focus(); }
  else if (k === 'End') { e.preventDefault(); its[its.length - 1].focus(); }
});
document.addEventListener('click', e => { const c = e.target.closest('[data-dialog-close]'); if (c) c.closest('dialog').close(); });
window.addEventListener('resize', () => closeMenus(false));
// Appearance: dark (marine blue and gold) is the default, light is a choice; it is saved with the profile's marks (pref:theme), so it travels with the profile
const curTheme = () => document.documentElement.dataset.theme === 'light' ? 'light' : 'dark';
function setTheme(t) {
  document.documentElement.dataset.theme = t === 'light' ? 'light' : 'dark';
  marks['pref:theme'] = {v: curTheme(), t: Date.now()}; save(); updateBackup();
}
{ const p = (marks['pref:theme'] || {}).v; if (p === 'light' || p === 'dark') document.documentElement.dataset.theme = p; }

// the guide's close button, and Help > Show tips again (saved in marks as pref:tips, so it travels with the profile; Undo on the toast)
document.addEventListener('click', e => {
  const c = e.target.closest('[data-tips-close],[data-tips-show],[data-tips-set]'); if (!c) return;
  const hide = c.hasAttribute('data-tips-close') || c.dataset.tipsSet === 'off', before = JSON.stringify(marks);
  marks['pref:tips'] = {off: hide, t: Date.now()}; save(); updateBackup(); render();
  syncTipsSwitch();
  if (c.dataset.tipsSet) return;           // the switch in the Job Finder menu needs no toast
  if (hide) toast('Hints hidden. Turn them back on in the Job Finder menu (Show the hints) or in Help.', () => undoMarks(before));
  else { const d = c.closest('dialog'); if (d) d.close(); toast('Hints are shown again', () => undoMarks(before)); }
});
// ---- Job Finder's language (S53 E2, P6.3). The Job Finder menu has a choice per complete catalogue, each named in its own language. Choosing saves config profile.ui_language at once
// (POST /api/language), redraws the page in that language without a reload, and says so in BOTH languages with an Undo, so a person who cannot read the new one can go back (S53.3).
// Labels written in the markup carry data-i18n="key" and are filled from the catalogue here; everything the page draws in script asks tr().
function applyI18n() {
  const put = (id, prop, v) => { const el = document.getElementById(id); if (el) el[prop] = v; };      // the Add a job dialog (drawn by the Run bar's markup)
  document.documentElement.lang = String(I18N.language || 'en-GB').slice(0, 2);
  document.querySelectorAll('[data-i18n]').forEach(el => { el.textContent = tr(el.dataset.i18n); });
  document.querySelectorAll('[data-i18n-fill]').forEach(el => { let v = {}; try { v = JSON.parse(el.dataset.i18nFill); } catch (e) { jfWarn('reading the values of a counted line', e); } el.textContent = tr(el.dataset.i18nKey, v); });      // a line with numbers in it: the key says the words, the values come from the page
  document.querySelectorAll('[data-i18n-title]').forEach(el => { el.title = tr(el.dataset.i18nTitle); });
  { const hl = document.querySelector('.homelink'); if (hl) hl.title = tr('menu.home_tip'); }      // N-B: the name is the way Home
  document.querySelectorAll('[data-i18n-aria]').forEach(el => { el.setAttribute('aria-label', tr(el.dataset.i18nAria)); });
  put('find', 'placeholder', tr('vocab.find_box') + ' (/)');
  put('keyshint', 'title', [tr('chrome.keys_tip1'), tr('chrome.keys_tip2'), tr('chrome.keys_tip3')].join(' · '));
  put('aj-h', 'textContent', tr('add.title')); put('aj-intro', 'textContent', tr('add.intro')); put('aj-go', 'textContent', tr('add.go')); put('aj-no', 'textContent', tr('add.cancel'));
  [['aj-url', tr('add.url_label')], ['aj-title', tr('add.job_title_label')], ['aj-emp', tr('add.employer_label')], ['aj-loc', tr('add.place_label')], ['aj-text', tr('add.text_label')]].forEach(([id, t]) => { const l = document.querySelector('label[for="' + id + '"]'); if (l) l.textContent = t; });      // R136-3: the dialog's labels
  put('aj-url', 'placeholder', tr('add.url')); put('aj-title', 'placeholder', tr('add.job_title')); put('aj-emp', 'placeholder', tr('add.employer'));
  put('aj-loc', 'placeholder', tr('add.place')); put('aj-text', 'placeholder', tr('add.text')); put('aj-open', 'title', tr('add.open_tip'));
  document.querySelectorAll('[data-lang-set]').forEach(b => b.setAttribute('aria-checked', String(b.dataset.langSet === I18N.language)));
  const g = document.querySelector('[data-lang-group]'); if (g) g.setAttribute('aria-label', tr('lang.ui.label'));
  document.dispatchEvent(new Event('jf-language'));      // the pages that keep their words from a route forget them (made_page.js, follow_page.js, reports_page.js, experience_page.js)
  window.dispatchEvent(new Event('jf-language'));      // the Run bar (jf/web/server.py) repaints its own words
}
async function setLanguage(code, quiet) {
  if (!code || code === I18N.language) return;
  const old = {language: I18N.language, was: tr('lang.ui.changed_back')};      // the second line of the message is in the language being left
  let out;
  try { out = await window.JF_CTL.post('/api/language', {language: code}); } catch (e) { toast('The language was not saved. Try again.'); return; }
  if (!out || !out.ok) { toast((out && out.text) || 'That language is not available.'); return; }
  Object.assign(I18N, {language: out.language, catalogue: out.catalogue});
  if (out.health_copy) { Object.keys(HC).forEach(k => { delete HC[k]; }); Object.assign(HC, out.health_copy); }      // the Health words live in the page's data: put them over in place
  const once = Object.assign({}, out.diagnostics ? {diagnostics: out.diagnostics} : {}, out.drawn_once || {});      // the Health blocks drawn once by the server (details, LinkedIn searches panel): the report was drawn again in the new language
  Object.entries(once).forEach(([id, html]) => { const dg = document.getElementById(id); if (dg && html) { const was = dg.open; dg.outerHTML = html; const nd = document.getElementById(id); if (nd && was) nd.open = true; } });
  stw.words = null; applyI18n(); updateBackup(); render();
  if (quiet) return;
  const name = (I18N.choices.find(c => c.code === out.language) || {}).name || out.language;
  toast(tr('lang.ui.changed', {name}) + ' · ' + old.was, () => setLanguage(old.language, true));      // the first line in the new language, the second in the old one (S53.3)
}
document.addEventListener('click', e => { const b = e.target.closest('[data-lang-set]'); if (b) setLanguage(b.dataset.langSet); });
document.addEventListener('click', e => { const b = e.target.closest('[data-look-theme]'); if (b) { setTheme(b.dataset.lookTheme); render(); } });      // N-D: Settings > Language and appearance
applyI18n();

// the first draw is the LAST statement of the script: every const and let of the file exists before any render code can run, and a draw that fails cannot leave the rest of the file undeclared (a bare application card had thrown here, and every later const read 'before initialization')
updateBackup();
carryBareApplied();
render();
