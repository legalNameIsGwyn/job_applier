// Written by  python -m autofill.fields_js  from applying/sites/. Don't edit it here.
globalThis.hanapplyScan = () => {
  const vis = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && r.right > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const txt = el => (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
  const optionLabel = c => {
    if (c.id) { const l = document.querySelector('label[for="' + CSS.escape(c.id) + '"]'); if (l) return txt(l); }
    const w = c.closest('label'); if (w) return txt(w);
    const sib = c.nextElementSibling || c.nextSibling; if (sib && txt(sib)) return txt(sib);
    return txt(c.parentElement) || c.value || '';
  };
  const ownLabel = c => {
    const al = c.getAttribute('aria-label'); if (al) return al;
    const ids = c.getAttribute('aria-labelledby');
    if (ids) { const t = ids.split(/\s+/).map(i => document.getElementById(i)).filter(Boolean).map(txt).join(' '); if (t) return t; }
    if (c.id) { const l = document.querySelector('label[for="' + CSS.escape(c.id) + '"]'); if (l) return txt(l); }
    const w = c.closest('label'); if (w) return txt(w);
    return '';
  };
  // The label a site marks as required with styling only: a * drawn by CSS, or a "required" class on the label.
  const styledRequired = label => {
    if (!label) return false;
    if (/(^|[\s_-])(is-?)?required(?![a-z])/i.test(label.className) && !/(not|non|un)[-_]?required|required[-_]?(false|no)\b/i.test(label.className)) return true;
    return [label, ...label.querySelectorAll('*')].some(e => ['::before', '::after'].some(side => /[*✱]/.test(getComputedStyle(e, side).content)));
  };
  // Required, written in words: "First Name (required)", or a label that ends in "Required". Not "Is a visa required?".
  const REQUIRED_WORD = /\s*[(\[]\s*required\s*[)\]]|(?<!\b(not|Not|NOT))\s+(Required|REQUIRED)\s*$/;
  const clean = text => text.replace(/[*✱]/g, '').replace(REQUIRED_WORD, '').replace(/\s+/g, ' ').trim();
  // A label that says nothing ("Question", "multiQuestionAnswer1995340"): the text around the box, if that is its alone.
  const aroundLabel = (members, label) => {
    const machine = label === clean(members[0].name || '') && /^\S*(\d|[a-z][A-Z]|[.\[_])\S*$/.test(label);
    if (label && !machine && !/^(question|answer)$/i.test(label)) return label;
    for (let p = members[0].parentElement, i = 0; p && i < 6; p = p.parentElement, i++) {
      if ([...p.querySelectorAll('input, select, textarea')].some(x => x.type !== 'hidden' && !members.includes(x))) break;
      let around = clean(txt(p));
      if (members[0].type === 'radio') for (const m of members) around = clean(around.replace(optionLabel(m), ''));   // the question, not its choices
      if (around.length > 12 && around.length < 600 && !/^(question|answer)( required)?$/i.test(around)) return around.slice(0, 300);
    }
    return label;
  };
  let labelElement = null;   // the element groupLabel took its text from
  const groupLabel = members => {
    labelElement = null;
    const first = members[0];
    const fs = first.closest('fieldset');
    if (fs) { const lg = fs.querySelector('legend'); if (lg && txt(lg)) { labelElement = lg; return txt(lg); } }
    let p = first.parentElement;
    for (let i = 0; i < 6 && p; i++, p = p.parentElement) {
      const inner = [...p.querySelectorAll('input, select, textarea')].filter(x => x.type !== 'hidden');
      if (inner.some(x => !members.includes(x))) break;
      const cands = [...p.querySelectorAll('legend, label, [class*="label" i], [class*="question" i]')]
        .filter(l => !members.some(m => l.contains(m) || (m.id && l.getAttribute('for') === m.id)));
      const hit = cands.find(l => txt(l));
      if (hit) { labelElement = hit; return txt(hit); }
      // No label at all (Appcast): the nearest plain text before the box, if its styling marks it as required.
      const title = [...p.querySelectorAll('p, span, div, h2, h3, h4, h5, h6, strong, b')].filter(e => clean(txt(e)) && txt(e).length < 600 && vis(e)
        && !members.some(m => e.contains(m)) && (e.compareDocumentPosition(first) & Node.DOCUMENT_POSITION_FOLLOWING) && styledRequired(e)).pop();
      if (title) { labelElement = title; return txt(title); }
    }
    return '';
  };

  // "First" and "Last" under the title "Name" (Gravity Forms): your first and last name. Under any other title, such as
  // "Name of reference", or a second time on the page, the label stays as it is and you are asked.
  const named = new Set();
  const nameLabel = (c, label) => {
    const part = /^(first|last|middle)$/i.test(label) ? label[0].toUpperCase() + label.slice(1).toLowerCase() : '';
    if (!part || (c.tagName !== 'INPUT')) return label;
    const box = c.closest('fieldset, [role=group], .gfield');
    const title = box && [...box.querySelectorAll('legend, label, .gfield_label')].find(l => txt(l) && !l.htmlFor && !l.contains(c));
    const yours = title ? /^((your|applicant|candidate|full|legal)('?s)? )*name$/i.test(clean(txt(title)))
      : /(^|\s)(given|family|additional)-name$/.test(c.getAttribute('autocomplete') || '');
    if (!yours || named.has(part)) return label;
    named.add(part);
    return part + ' Name';
  };

  const labelOf = c => (c.id && document.querySelector('label[for="' + CSS.escape(c.id) + '"]')) || c.closest('label');
  // Yes / No drawn as two buttons around a hidden checkbox (Ashby). Returns the buttons, or null.
  const choiceButtons = c => {
    const found = c.parentElement ? [...c.parentElement.querySelectorAll('button[aria-pressed]')] : [];
    return found.length === 2 && found.every(b => /^(yes|no)$/i.test(txt(b))) ? found : null;
  };

  // A required question answered by ticking boxes (Ashby's "How did you hear about us?"): the title is marked as required,
  // the boxes are not. Returns {box, title}, or null for boxes that stand on their own.
  const checkboxGroup = c => {
    const box = c.closest('fieldset, [role=group]');
    if (!box) return null;
    const members = [...box.querySelectorAll('input, select, textarea')].filter(x => x.type !== 'hidden');
    if (members.length < 2 || members.some(m => m.type !== 'checkbox')) return null;
    const title = [...box.querySelectorAll('legend, label')].find(l => txt(l) && !members.some(m => l.contains(m) || (m.id && l.htmlFor === m.id)));
    const marked = l => !!l && (/[*✱]/.test(txt(l)) || REQUIRED_WORD.test(txt(l)) || styledRequired(l));
    if (!marked(title) || members.some(m => m.required || m.getAttribute('aria-required') === 'true' || marked(labelOf(m)))) return null;
    return { box, title };
  };

  // What a dropdown widget shows as chosen. Many (react-select) empty their box and draw the choice beside it.
  const shownChoice = c => {
    for (let e = c.parentElement, i = 0; e && i < 5 && e.querySelectorAll('input:not([type=hidden]), select, textarea').length <= 1; e = e.parentElement, i++) {
      const hit = e.querySelector('[class*="single-value" i], [class*="singleValue"], [class*="multi-value" i], [class*="multiValue"]');
      if (hit && vis(hit)) return txt(hit);
    }
    return '';
  };

  const NOT_CHOSEN = /^(select|choose|please select|--|(month|year|day|mm|dd|yy(yy)?)$)/i;   // what a dropdown says before you choose

  document.querySelectorAll('[data-aj]').forEach(e => e.removeAttribute('data-aj'));  // ids from an earlier scan
  const out = [], radios = {}, groups = new Map();
  let n = 0;
  for (const c of document.querySelectorAll('input, select, textarea, button[aria-haspopup="listbox"]')) {
    const isList = c.tagName === 'BUTTON';
    const t = isList ? 'listbox' : (c.type || '').toLowerCase();
    if (['hidden', 'submit', 'button', 'image', 'reset', 'password'].includes(t)) continue;
    if (c.disabled || c.getAttribute('aria-hidden') === 'true') continue;
    const boxy = t === 'radio' || t === 'checkbox';
    // Radios, checkboxes and file inputs are often styled invisible with a visible label or wrapper,
    // so for those the parent counts. Anything inside a hidden section (an earlier wizard page) is skipped.
    const shown = vis(c) || (c.parentElement && vis(c.parentElement));
    if (!shown && (boxy || t === 'file')) continue;
    if (t !== 'file' && !boxy && (!vis(c) || c.tabIndex === -1)) continue;   // skips honeypot fields
    c.setAttribute('data-aj', String(n));
    const id = String(n++);
    labelElement = null;
    const own = ownLabel(c);
    const raw = own || groupLabel([c]) || c.getAttribute('placeholder') || c.name || '';
    const shownLabel = own && !boxy && labelOf(c) ? txt(labelOf(c)) : '';   // aria-label can hide it: "Phone number with country code" on a box titled "Phone *"
    const required = c.required || c.getAttribute('aria-required') === 'true' || [raw, shownLabel].some(t => /[*✱]/.test(t) || REQUIRED_WORD.test(t))
      || styledRequired(own ? labelOf(c) : labelElement);
    let label = boxy || t === 'file' ? clean(raw) : nameLabel(c, aroundLabel([c], clean(raw)));

    if (isList) {
      const shown = txt(c);
      out.push({ id, kind: 'combobox', label, required, options: [], value: /^(select|choose)/i.test(shown) ? '' : shown });
      continue;
    }
    if (t === 'radio') {
      const key = c.name || ('r' + id);
      (radios[key] = radios[key] || []).push(c);
      continue;
    }
    const buttons = t === 'checkbox' ? choiceButtons(c) : null;
    if (buttons) {
      const pressed = buttons.find(b => b.getAttribute('aria-pressed') === 'true');
      const ids = buttons.map(b => { b.setAttribute('data-aj', String(n)); return String(n++); });
      out.push({ id, kind: 'buttons', label, required, options: buttons.map(txt), option_ids: ids, value: pressed ? txt(pressed) : '' });
      continue;
    }
    const group = t === 'checkbox' ? checkboxGroup(c) : null;
    if (group) {
      let f = groups.get(group.box);
      if (!f) {
        f = { id, kind: 'checkboxes', label: clean(txt(group.title)), required: true,
              options: [], option_ids: [], value: '' };
        groups.set(group.box, f);
        out.push(f);
      }
      f.options.push(optionLabel(c));
      f.option_ids.push(id);
      if (c.checked) f.value = 'on';
      continue;
    }
    if (t === 'checkbox') { out.push({ id, kind: 'checkbox', label, required, options: [], value: c.checked ? 'on' : '' }); continue; }
    if (t === 'file') { out.push({ id, kind: 'file', label: label + ' ' + (c.name || '') + ' ' + (c.id || ''), required, options: [], value: '' }); continue; }
    if (c.tagName === 'SELECT') {
      const options = [...c.options].filter(o => !o.disabled && o.value !== '' && !NOT_CHOSEN.test(o.text.trim())).map(o => o.text.trim());
      const cur = c.selectedIndex >= 0 && c.value !== '' ? c.options[c.selectedIndex].text.trim() : '';   // Taleo gives "Select One..." a value too
      out.push({ id, kind: 'select', label, required, options, value: NOT_CHOSEN.test(cur) ? '' : cur });
      continue;
    }
    const combo = c.getAttribute('role') === 'combobox' || c.getAttribute('aria-haspopup') === 'listbox'
      || (c.tagName === 'INPUT' && c.getAttribute('aria-autocomplete') === 'list');
    const chosen = combo && !c.value ? shownChoice(c) : '';
    if (chosen && label.length > chosen.length && label.endsWith(chosen)) label = label.slice(0, -chosen.length).trim();   // "Country United States"
    out.push({ id, kind: c.tagName === 'TEXTAREA' ? 'textarea' : (combo ? 'combobox' : 'text'),
               label, required, options: [], number: t === 'number', max: c.maxLength > 0 ? c.maxLength : null, value: c.value || (/^(select|choose|please select)\b/i.test(chosen) ? '' : chosen) });
  }
  for (const key in radios) {
    const members = radios[key];
    const raw = groupLabel(members) || members[0].getAttribute('aria-label') || key;
    out.push({ id: members[0].getAttribute('data-aj'), kind: 'radio',
      label: aroundLabel(members, clean(raw)),
      required: members.some(m => m.required) || /[*✱]/.test(raw) || REQUIRED_WORD.test(raw) || styledRequired(labelElement),
      options: members.map(m => optionLabel(m)), option_ids: members.map(m => m.getAttribute('data-aj')),
      value: members.some(m => m.checked) ? 'on' : '' });
  }
  return out;
};

globalThis.hanapplyBeside = ({id, same}) => {
  const find = i => document.querySelector('[data-aj="' + i + '"]');
  const c = find(id), others = same.filter(i => i !== id).map(find).filter(Boolean);
  let best = '';
  for (let p = c && c.parentElement, i = 0; p && i < 10; p = p.parentElement, i++) {
    if (others.some(x => p.contains(x))) break;
    const filled = [...p.querySelectorAll('input, select, textarea')]
      .filter(x => x !== c && !['hidden', 'password', 'radio', 'checkbox', 'file'].includes(x.type) && x.value)
      .map(x => x.tagName === 'SELECT' ? (x.options[x.selectedIndex] || {}).text || '' : x.value);
    best = [...filled, (p.innerText || '').replace(/\s+/g, ' ').trim()].filter(Boolean).join(' | ');
  }
  return best.slice(0, 600);
};

globalThis.hanapplyOptions = "[role=\"option\"], [role=\"listbox\"] li, [class*=\"menu-list\"] [role=\"listitem\"]";
globalThis.hanapplyAddJob = new RegExp("^\\W*add (another |a |an |new |more |additional )*((work|job|employment|previous) )?(experience|history|employer|employment|job|position)\\W*$", 'i');
globalThis.hanapplyEntryNeeded = new RegExp("enter at least (\\d+|one) entr", 'i');
null;
