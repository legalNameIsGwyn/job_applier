// Runs inside the page's form, only after you press Fill. Lists the fields, fills the ones it is told to, marks the rest.
// It never presses Next or Submit. The only buttons it presses: Yes / No buttons and dropdowns that are the answer to a
// question, and "Add Work Experience" when the form asks for your jobs.
globalThis.hanapply = globalThis.hanapply || (() => {
  let fields = new Map();
  const lists = new Map();   // dropdown -> the choices it showed: {options, searched: {text: options}, again}
  const wait = ms => new Promise(done => setTimeout(done, ms));
  const find = id => document.querySelector(`[data-aj="${id}"]`);
  const visible = el => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
  const plain = text => (text || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
  const same = (a, b) => plain(a).replace(/ /g, '') === plain(b).replace(/ /g, '');
  const send = (el, type) => el.dispatchEvent(new Event(type, { bubbles: true }));
  const isBox = el => el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement;

  const jobButtons = () => [...document.querySelectorAll('a, button, [role=button], input[type=button]')].filter(el => {
    const link = el.tagName === 'A' ? el.getAttribute('href') || '' : '';
    return visible(el) && (!link || /^(#|javascript:)/.test(link)) && hanapplyAddJob.test((el.innerText || el.value || '').replace(/\s+/g, ' ').trim());
  });

  const scan = () => {
    const found = hanapplyScan(), alike = {}, times = {};
    for (const f of found) if (f.kind !== 'file' && f.label) (alike[plain(f.label)] = alike[plain(f.label)] || []).push(f.id);
    for (const f of found) {
      const ids = alike[plain(f.label)] || [], name = `${f.kind}|${f.label}`;
      f.key = `${name}|${times[name] = (times[name] || 0) + 1}`;   // stays the same when the site draws the form again
      if (ids.length > 1 || /\bleav/i.test(f.label)) f.beside = hanapplyBeside({ id: f.id, same: ids });
      if (f.kind === 'file') { const file = find(f.id).files[0]; if (file) f.value = file.name; }
      const list = f.kind === 'combobox' && lists.get(f.key);
      if (list && list.options) Object.assign(f, { opened: true, options: list.options, searched: list.searched });
    }
    fields = new Map(found.map(f => [f.id, f]));
    return { url: location.href, fields: found, password: [...document.querySelectorAll('input[type=password]')].some(visible),
      add_job: { button: jobButtons().length === 1, needed: hanapplyEntryNeeded.test(document.body.innerText) } };
  };

  // While the popup is open the page isn't the active window, and Firefox then leaves out the focus and blur events that forms wait for.
  const focusEvents = (el, action, names) => {
    let sent = false;
    const heard = () => { sent = true; };
    el.addEventListener(names[0], heard, { once: true });
    action();
    el.removeEventListener(names[0], heard);
    if (!sent) {
      el.dispatchEvent(new FocusEvent(names[0]));
      el.dispatchEvent(new FocusEvent(names[1], { bubbles: true }));
    }
  };
  const enter = el => focusEvents(el, () => el.focus({ preventScroll: true }), ['focus', 'focusin']);
  const leave = el => focusEvents(el, () => el.blur(), ['blur', 'focusout']);

  // The setter of the page's own box is not used: sites built with React only notice a value that is set this way.
  const setText = (el, value) => {
    const kind = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement : HTMLInputElement;
    Object.getOwnPropertyDescriptor(kind.prototype, 'value').set.call(el, value);
    el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: value ? 'insertText' : 'deleteContentBackward', data: value || null }));
  };

  // ---- dropdowns the site draws itself
  const press = el => {   // everything a mouse does: each kind of dropdown listens to another part of it
    const mouse = { bubbles: true, cancelable: true, composed: true, button: 0 };
    el.dispatchEvent(new PointerEvent('pointerdown', { ...mouse, buttons: 1, pointerType: 'mouse', isPrimary: true }));
    el.dispatchEvent(new MouseEvent('mousedown', { ...mouse, buttons: 1 }));
    el.dispatchEvent(new PointerEvent('pointerup', { ...mouse, pointerType: 'mouse', isPrimary: true }));
    el.dispatchEvent(new MouseEvent('mouseup', mouse));
    el.click();
  };
  const tap = (el, key) => { for (const type of ['keydown', 'keyup']) el.dispatchEvent(new KeyboardEvent(type, { key, code: key, bubbles: true, cancelable: true })); };
  const words = el => (el.innerText || '').trim();
  const allChoices = () => [...document.querySelectorAll(hanapplyOptions)].filter(o => visible(o) && words(o));
  const choicesOf = (el, before) => {
    for (const id of `${el.getAttribute('aria-controls') || ''} ${el.getAttribute('aria-owns') || ''}`.split(/\s+/).filter(Boolean)) {
      const list = document.getElementById(id), own = list ? allChoices().filter(o => list.contains(o)) : [];
      if (own.length) return own;
    }
    return allChoices().filter(o => !before.has(o));   // another list that is always on the page isn't this one's
  };
  const until = async (test, ms, step = 100) => {
    for (let waited = 0; ; waited += step) {
      const got = test();
      if (got || waited >= ms) return got;
      await wait(step);
    }
  };

  const open = async el => {
    const before = new Set(el.getAttribute('aria-expanded') === 'true' ? [] : allChoices());
    const now = () => choicesOf(el, before);
    enter(el);
    press(el);
    if (!await until(() => now().length, 800) && isBox(el)) {
      tap(el, 'ArrowDown');
      await until(() => now().length, 500);
    }
    return now;
  };
  const search = async (el, now, text) => {
    if (!isBox(el) || el.readOnly) return;
    const start = now().map(words).join('\n');
    setText(el, text);
    let last = null;
    for (let waited = 250; waited <= 4000; waited += 250) {
      await wait(250);
      const texts = now().map(words).join('\n');
      if (texts && texts === last && (texts !== start || waited >= 1500)) return;   // they are in, and no longer changing
      last = texts;
    }
  };
  const close = async (el, now) => {
    leave(el);
    await wait(50);
    if (now().length) { tap(el, 'Escape'); await wait(50); }
    if (now().length && el.getAttribute('aria-expanded') === 'true') { el.click(); await wait(50); }
  };

  // Opens (text null) or searches one dropdown, and remembers what it offers for the next scan.
  const look = async ({ id, text }) => {
    const f = fields.get(id), el = find(id);
    if (!f || !el) return;
    const list = lists.get(f.key) || { options: null, searched: {}, again: true };
    lists.set(f.key, list);
    const now = await open(el);
    if (text !== null) await search(el, now, text);
    const found = [...new Set(now().map(words))].slice(0, 2000);
    if (text === null) list.options = found; else list.searched[text] = found;
    if (text !== null && isBox(el) && el.value) setText(el, '');
    await close(el, now);
  };

  const shows = (el, option) => {
    if (plain(isBox(el) ? el.value : words(el)).startsWith(plain(option))) return true;
    for (let box = el.parentElement, i = 0; box && i < 5 && box.querySelectorAll('input:not([type=hidden]), select, textarea').length <= 1; box = box.parentElement, i++) {
      if (` ${plain(words(box))} `.includes(` ${plain(option)} `)) return true;
    }
    return false;
  };
  const choose = async (f, a) => {
    const el = find(f.id);
    if (!el) throw new Error('the page changed');
    const now = await open(el);
    if (a.option === undefined) {   // your address, which it doesn't suggest
      setText(el, a.value);
      await wait(300);
      await close(el, now);
      if (el.value.trim() !== a.value.trim()) throw new Error('the site only takes one of its own suggestions');
      return;
    }
    if (a.typed) await search(el, now, a.typed);
    const choice = await until(() => now().find(o => words(o) === a.option), 1000);
    if (!choice) { await close(el, now); throw new Error('the choice was no longer there'); }
    choice.scrollIntoView({ block: 'nearest' });
    press(choice);
    await wait(250);
    const again = find(f.id);
    if (!again) return;   // drawn again: the next scan shows whether it stayed
    await close(again, now);
    if (!shows(again, a.option)) throw new Error('the dropdown did not keep the choice');
  };

  // ---- every kind of field
  const setOne = async (f, a) => {
    if (f.kind === 'combobox') return choose(f, a);
    if (f.kind === 'text' || f.kind === 'textarea') {
      const el = find(f.id);
      if (!el) throw new Error('the page changed');
      enter(el);
      setText(el, a.value);
      send(el, 'change');
      leave(el);
      await wait(30);
      const now = find(f.id);
      if (now && !same(now.value, a.value)) throw new Error('the box did not keep the answer');
      return;
    }
    if (f.kind === 'select') {
      const el = find(f.id);
      const index = el ? [...el.options].findIndex(o => !o.disabled && o.text.trim() === f.options[a.index]) : -1;
      if (index < 0) throw new Error('the page changed');
      enter(el);
      el.selectedIndex = index;
      send(el, 'input');
      send(el, 'change');
      leave(el);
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
        failed.push({ id: a.id, why: e.message });
      }
    }
    // A dropdown that was empty can have choices now (state, after country): look once more.
    for (const list of lists.values()) {
      if (list.again && list.options && ![list.options, ...Object.values(list.searched)].some(o => o.length)) Object.assign(list, { options: null, searched: {}, again: false });
    }
    return failed;
  };

  // ---- the resume and cover letter
  const named = (el, name) => {   // some sites empty the box but show the file's name beside it
    if (el.files.length) return true;
    for (let box = el.parentElement, i = 0; box && i < 5 && box.querySelectorAll('input, select, textarea').length <= 1; box = box.parentElement, i++) {
      if (box.innerText.includes(name)) return true;
    }
    return false;
  };
  const attach = async ({ id, name, data }) => {
    const el = find(id);
    if (!el) return 'the page changed';
    if (named(el, name)) return '';
    const takes = (el.accept || '').toLowerCase();
    if (takes && !/doc|word|\*\/\*|application\/\*/.test(takes)) return `it only takes ${takes}, and your document is a Word file`;
    const bytes = Uint8Array.from(atob(data), c => c.charCodeAt(0)), all = new DataTransfer();
    all.items.add(new File([bytes], name, { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' }));
    el.files = all.files;
    send(el, 'input');
    send(el, 'change');
    // Many sites read the resume now and build the form again: wait until it has stopped changing.
    const count = () => document.querySelectorAll('input, select, textarea').length;
    for (let waited = 0, still = 0, last = count(); waited < 8000 && still < 1000; waited += 250) {
      await wait(250);
      still = count() === last ? still + 250 : 0;
      last = count();
    }
    const now = find(id);
    return !now || named(now, name) || document.body.innerText.includes(name) ? '' : 'the site did not keep the file';
  };

  // What the page says about the job: the data it has for search engines, and otherwise its title and words.
  const posting = () => {
    const meta = name => (document.querySelector(`meta[property="${name}"]`) || {}).content || '';
    const h1 = [...document.querySelectorAll('h1')].find(visible), main = document.querySelector('main, article') || document.body;
    return { blocks: [...document.querySelectorAll('script[type="application/ld+json"]')].map(s => s.textContent.slice(0, 200000)).slice(0, 10),
      title: h1 ? words(h1) : meta('og:title') || document.title, company: meta('og:site_name') || (/ at ([^|]+)$/.exec(document.title.trim()) || ['', ''])[1], text: words(main).slice(0, 20000) };
  };

  // Presses the form's own "Add Work Experience". True when more boxes appeared.
  const addJob = async () => {
    const [button, ...others] = jobButtons(), count = () => document.querySelectorAll('input, select, textarea').length;
    if (!button || others.length) return false;
    const before = count();
    button.click();
    const grew = await until(() => count() > before, 8000, 200);
    if (grew) await wait(300);
    return grew;
  };

  // What to draw the line around: the box itself, or everything that belongs to a question with several choices.
  const area = id => {
    const f = fields.get(id), el = find(id);
    if (!el) return null;
    const all = ((f && f.option_ids) || [id]).map(find).filter(Boolean);
    const small = f && f.kind === 'combobox' && el.getBoundingClientRect().width < 80;   // the box inside a dropdown can be a few pixels wide
    if (all.length === 1 && visible(el) && !small && !['radio', 'checkbox', 'file'].includes(el.type)) return el;
    let box = el.parentElement;
    while (box && box !== document.body && !(all.every(x => box.contains(x)) && visible(box) && (!small || box.getBoundingClientRect().width >= 80))) box = box.parentElement;
    return box && box !== document.body ? box : el;
  };

  const clearMarks = () => document.querySelectorAll('[data-hanapply]').forEach(el => el.removeAttribute('data-hanapply'));
  const answered = id => {   // by you, while the documents or drafts were being made
    const f = fields.get(id), el = find(id);
    if (!f || !el) return false;
    return f.kind === 'checkbox' ? el.checked : f.kind === 'file' ? el.files.length > 0 : f.kind === 'textarea' ? !!el.value.trim() : id in values([id]);
  };
  const mark = ({ needs, drafts }) => {
    clearMarks();
    for (const [ids, kind] of [[drafts, 'draft'], [needs.filter(id => !answered(id)), 'needs']]) for (const id of ids) {
      const el = area(id);
      if (el) el.setAttribute('data-hanapply', kind);
    }
  };
  // What you answered yourself since: {id: answer}
  const values = ids => {
    const said = {};
    for (const id of ids) {
      const f = fields.get(id), el = find(id);
      if (!f || !el) continue;
      let value = '';
      if (f.kind === 'text' || f.kind === 'textarea') value = el.value;
      else if (f.kind === 'select') value = el.value && el.selectedOptions[0] ? el.selectedOptions[0].text : '';
      else if (f.kind === 'combobox') {
        for (let box = el.parentElement, i = 0; isBox(el) && box && i < 5 && !value; box = box.parentElement, i++) {
          value = words(box.querySelector('[class*="single-value" i], [class*="singleValue"]') || {});
          if (box.querySelectorAll('input:not([type=hidden]), select, textarea').length > 1) value = '';
        }
        value = value || (isBox(el) ? el.value : words(el));
      } else if (f.option_ids) {
        const at = f.option_ids.findIndex(o => { const c = find(o); return c && (c.checked || c.getAttribute('aria-pressed') === 'true'); });
        value = at < 0 ? '' : f.options[at];
      }
      value = value.trim();
      if (value && !(!['text', 'textarea'].includes(f.kind) && /^(select|choose|please select|--)/i.test(value))) said[id] = value;
    }
    return said;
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
  for (const event of ['input', 'change', 'click']) document.addEventListener(event, e => {
    const marked = e.isTrusted && e.target.closest && e.target.closest('[data-hanapply]');
    if (marked && !(event === 'click' && isBox(e.target) && !['radio', 'checkbox'].includes(e.target.type))) marked.removeAttribute('data-hanapply');
  }, true);

  return { scan, look, fill, attach, posting, addJob, mark, values, clearMarks, show, reset: () => lists.clear() };
})();
null;   // what a script ends with is sent back, and functions can't be
