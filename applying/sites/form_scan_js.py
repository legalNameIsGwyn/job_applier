"""The script that runs inside the page and lists every form field: its question, kind, choices and current value."""

SCAN_JS = r"""
() => {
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
  const groupLabel = members => {
    const first = members[0];
    const fs = first.closest('fieldset');
    if (fs) { const lg = fs.querySelector('legend'); if (lg && txt(lg)) return txt(lg); }
    let p = first.parentElement;
    for (let i = 0; i < 6 && p; i++, p = p.parentElement) {
      const inner = [...p.querySelectorAll('input, select, textarea')].filter(x => x.type !== 'hidden');
      if (inner.some(x => !members.includes(x))) break;
      const cands = [...p.querySelectorAll('legend, label, [class*="label" i], [class*="question" i]')]
        .filter(l => !members.some(m => l.contains(m) || (m.id && l.getAttribute('for') === m.id)));
      const hit = cands.find(l => txt(l));
      if (hit) return txt(hit);
    }
    return '';
  };

  document.querySelectorAll('[data-aj]').forEach(e => e.removeAttribute('data-aj'));  // ids from an earlier scan
  const out = [], radios = {};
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
    const raw = ownLabel(c) || groupLabel([c]) || c.getAttribute('placeholder') || c.name || '';
    const required = c.required || c.getAttribute('aria-required') === 'true' || /[*✱]/.test(raw);
    const label = raw.replace(/[*✱]/g, '').replace(/\s+/g, ' ').trim();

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
    if (t === 'checkbox') { out.push({ id, kind: 'checkbox', label, required, options: [], value: c.checked ? 'on' : '' }); continue; }
    if (t === 'file') { out.push({ id, kind: 'file', label: label + ' ' + (c.name || '') + ' ' + (c.id || ''), required, options: [], value: '' }); continue; }
    if (c.tagName === 'SELECT') {
      const options = [...c.options].filter(o => !o.disabled && o.value !== '' && !/^(select|choose|please select|--)/i.test(o.text.trim())).map(o => o.text.trim());
      const cur = c.selectedIndex >= 0 && c.value !== '' ? c.options[c.selectedIndex].text.trim() : '';
      out.push({ id, kind: 'select', label, required, options, value: cur });
      continue;
    }
    const combo = c.getAttribute('role') === 'combobox' || c.getAttribute('aria-haspopup') === 'listbox';
    out.push({ id, kind: c.tagName === 'TEXTAREA' ? 'textarea' : (combo ? 'combobox' : 'text'),
               label, required, options: [], value: c.value || '' });
  }
  for (const key in radios) {
    const members = radios[key];
    const raw = groupLabel(members) || members[0].getAttribute('aria-label') || key;
    out.push({ id: members[0].getAttribute('data-aj'), kind: 'radio',
      label: raw.replace(/[*✱]/g, '').replace(/\s+/g, ' ').trim(),
      required: members.some(m => m.required) || /[*✱]/.test(raw),
      options: members.map(m => optionLabel(m)), option_ids: members.map(m => m.getAttribute('data-aj')),
      value: members.some(m => m.checked) ? 'on' : '' });
  }
  return out;
}
"""
