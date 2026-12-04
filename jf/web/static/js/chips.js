// Suggestion chips (ON06, shared with PROFILE BUILD): ONE ghost chip for every suggested title, word, leave-out word and
// category, on Settings and in the setup wizard. The saved shape and its rules live in jf/suggested.py.
// A chip shows its words and, small, where they came from (the caller passes that label already translated, so this
// file needs no catalogue). One press toggles added <-> removed; an offered chip becomes added.
// Plain script, no imports: page.py inlines it before page.js, and setup_page.html may include it the same way.
function suggestChipEsc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'})[c]);
}

// s: {text, kind, source, from?, evidence?, state}; field: the group the caller keys its handler on;
// sourceLabel: the translated words for s.source (e.g. "from your CV").
function suggestChipHtml(s, field, sourceLabel) {
  const on = s.state === 'added';
  const tip = s.evidence ? ` title="${suggestChipEsc(s.evidence)}"` : '';
  return `<button type="button" class="chip${on ? '' : ' ghost'}" data-sugchip="${suggestChipEsc(field)}"` +
    ` data-kind="${suggestChipEsc(s.kind)}" data-text="${suggestChipEsc(s.text)}" data-source="${suggestChipEsc(s.source)}"` +
    ` data-state="${suggestChipEsc(s.state || 'offered')}" aria-pressed="${on}"${tip}>` +
    `${suggestChipEsc(s.text)}${sourceLabel ? ` <small class="when">${suggestChipEsc(sourceLabel)}</small>` : ''}</button>`;
}

// One press: returns the new state ('added' or 'removed') and updates the button in place.
function suggestChipToggle(el) {
  const next = el.dataset.state === 'added' ? 'removed' : 'added';
  el.dataset.state = next;
  el.setAttribute('aria-pressed', String(next === 'added'));
  el.classList.toggle('ghost', next !== 'added');
  return next;
}
