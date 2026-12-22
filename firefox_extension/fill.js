// Runs inside the page's form, only after you press Fill. Lists the fields, fills the ones it is told to, marks the rest.
// It never presses Next, Submit or any other button, except the Yes / No buttons that are the answer to a question.
globalThis.hanapply = globalThis.hanapply || (() => {
  let fields = new Map();
  const wait = ms => new Promise(done => setTimeout(done, ms));
  const find = id => document.querySelector(`[data-aj="${id}"]`);
  const visible = el => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
  const key = text => text.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
  const send = (el, type) => el.dispatchEvent(new Event(type, { bubbles: true }));

  const scan = () => {
    const found = hanapplyScan();
    const same = {};
    for (const f of found) if (f.kind !== 'file' && f.label) (same[key(f.label)] = same[key(f.label)] || []).push(f.id);
    for (const f of found) {
      const ids = same[key(f.label)] || [];
      if (ids.length > 1 || /\bleav/i.test(f.label)) f.beside = hanapplyBeside({ id: f.id, same: ids });
    }
    fields = new Map(found.map(f => [f.id, f]));
    return { url: location.href, fields: found, password: [...document.querySelectorAll('input[type=password]')].some(visible) };
  };

  // The setter of the page's own box is not used: sites built with React only notice a value that is set this way.
  const type = (el, value) => {
    const kind = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement : HTMLInputElement;
    el.focus({ preventScroll: true });
    Object.getOwnPropertyDescriptor(kind.prototype, 'value').set.call(el, value);
    el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: value }));
    send(el, 'change');
    el.blur();
  };

  const setOne = async (f, a) => {
    if (f.kind === 'text' || f.kind === 'textarea') {
      const el = find(f.id);
      if (!el) throw new Error('the page changed');
      type(el, a.value);
      await wait(30);
      const now = find(f.id);
      if (now && key(now.value).replace(/ /g, '') !== key(a.value).replace(/ /g, '')) throw new Error('the box did not keep the answer');
      return;
    }
    if (f.kind === 'select') {
      const el = find(f.id);
      const index = el ? [...el.options].findIndex(o => !o.disabled && o.text.trim() === f.options[a.index]) : -1;
      if (index < 0) throw new Error('the page changed');
      el.focus({ preventScroll: true });
      el.selectedIndex = index;
      send(el, 'input');
      send(el, 'change');
      el.blur();
      await wait(30);
      const now = find(f.id);
      if (now && (now.selectedOptions[0] || { text: '' }).text.trim() !== f.options[a.index]) throw new Error('the list did not keep the answer');
      return;
    }
    const id = f.option_ids[a.index], choice = find(id);   // radio, checkboxes, buttons
    if (!choice) throw new Error('the page changed');
    choice.click();
    await wait(f.kind === 'buttons' ? 150 : 30);
    const now = find(id);
    if (now && (f.kind === 'buttons' ? now.getAttribute('aria-pressed') !== 'true' : !now.checked)) throw new Error('the choice did not stay');
  };

  const fill = async answers => {
    const failed = [];
    for (const a of answers) {
      const f = fields.get(a.id);
      try {
        if (!f) throw new Error('the page changed');
        await setOne(f, a);
      } catch (e) {
        failed.push({ id: a.id, label: a.label, why: e.message });
      }
    }
    return failed;
  };

  // What to draw the line around: the box itself, or everything that belongs to a question with several choices.
  const area = id => {
    const f = fields.get(id), el = find(id);
    if (!el) return null;
    const all = ((f && f.option_ids) || [id]).map(find).filter(Boolean);
    if (all.length === 1 && visible(el) && !['radio', 'checkbox', 'file'].includes(el.type)) return el;
    let box = el.parentElement;
    while (box && box !== document.body && !(all.every(x => box.contains(x)) && visible(box))) box = box.parentElement;
    return box && box !== document.body ? box : el;
  };

  const clearMarks = () => document.querySelectorAll('[data-hanapply]').forEach(el => el.removeAttribute('data-hanapply'));
  const mark = ids => {
    clearMarks();
    for (const id of ids) { const el = area(id); if (el) el.setAttribute('data-hanapply', 'needs'); }
  };
  const show = id => {
    const el = area(id);
    if (!el) return false;
    el.scrollIntoView({ block: 'center', behavior: 'smooth' });
    const box = find(id);
    if (box && visible(box)) box.focus({ preventScroll: true });
    return true;
  };

  // The line goes away as soon as you answer that question yourself.
  for (const event of ['input', 'change']) document.addEventListener(event, e => {
    const marked = e.isTrusted && e.target.closest && e.target.closest('[data-hanapply]');
    if (marked) marked.removeAttribute('data-hanapply');
  }, true);

  return { scan, fill, mark, clearMarks, show };
})();
null;   // what a script ends with is sent back, and functions can't be
