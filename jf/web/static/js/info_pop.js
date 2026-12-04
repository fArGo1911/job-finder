// A small shared "info" button with a popover panel (26 Nov 2026, the owner: help steps sit behind an info button, closed by default, never raw on the page).
// infoBtn(key, label) draws the round button (label = its accessible name and tooltip); infoPanel(key, title, bodyHtml, closeLabel) draws the panel, and a caller draws it
// ONLY while infoOpen(key) is true, so the content is not on the page until the button is pressed. The button is a real <button>: Tab reaches it, Enter and Space press it.
// Opening moves focus into the panel; Escape, the close button or a press outside closes it and puts focus back on the button. Every word comes from the caller (a pack).
// Any page may use it: `${infoBtn(k, label)}${infoOpen(k) ? infoPanel(k, title, body, closeLabel) : ''}`. Colours are the design tokens (page.css .infobtn, .infopanel).
const INFO = {open: ''};
const infoOpen = k => INFO.open === k;
const infoBtn = (k, label) => `<span class="infowrap"><button type="button" class="infobtn" data-info="${k}" aria-expanded="${infoOpen(k)}" aria-controls="info-${k}" aria-label="${esc(label)}" title="${esc(label)}">i</button>`
  + `<span class="infolabel">${esc(label)}</span></span>`;
const infoPanel = (k, title, body, closeLabel) => `<div class="infopanel" id="info-${k}" role="dialog" aria-modal="false" aria-labelledby="info-${k}-t" tabindex="-1">`
  + `<div class="infohead"><b id="info-${k}-t">${esc(title)}</b><button type="button" class="btn small" data-infoclose="${k}">${esc(closeLabel)}</button></div>${body}</div>`;
function infoSet(k, focusTo) {          // open k (or close with ''), redraw, then put focus where the keyboard user expects it
  const was = INFO.open;
  INFO.open = k;
  render();
  setTimeout(() => {
    const el = k ? document.getElementById('info-' + k) : document.querySelector('[data-info="' + was + '"]');
    if (el && focusTo !== false) el.focus();
  }, 0);
}
document.addEventListener('click', e => {
  const b = e.target.closest('[data-info]');
  if (b) { infoSet(INFO.open === b.dataset.info ? '' : b.dataset.info); return; }
  if (e.target.closest('[data-infoclose]')) { infoSet(''); return; }
  if (INFO.open && !e.target.closest('.infopanel')) infoSet('', false);       // a press anywhere else closes it
});
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && INFO.open) { e.preventDefault(); infoSet(''); }
});
