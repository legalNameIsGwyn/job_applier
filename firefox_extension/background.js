// Carries one press of Fill from the popup to the page and the helper. It runs here because the popup can close halfway.
const HELPER = 'http://127.0.0.1:47653';   // the same port as in autofill/server.py
const START = 'python -m tools.autofill';
const ROUNDS = 150;   // each one fills what is known, or opens or searches one dropdown
const TRIES = 3;      // for a question whose answer the site clears, as when it builds the form again
const results = new Map();   // tab -> what the last Fill did, or is doing
const pause = ms => new Promise(next => setTimeout(next, ms));

class Problem extends Error {
  constructor(message, kind = 'problem') { super(message); this.kind = kind; }
}

async function ask(path, body) {
  const { key } = await browser.storage.local.get('key');
  if (!key) throw new Problem('Paste the key that the helper shows in its window.', 'key');
  const stop = new AbortController(), timer = setTimeout(() => stop.abort(), 20000);
  let reply, data;
  try {
    reply = await fetch(HELPER + path, {
      method: body ? 'POST' : 'GET', body: body && JSON.stringify(body), signal: stop.signal, cache: 'no-store', credentials: 'omit',
      headers: { 'X-Autofill-Key': key, 'Content-Type': 'application/json' } });
    data = await reply.json();
  } catch (e) {
    throw new Problem(stop.signal.aborted ? 'The helper took too long to answer.' : `The helper isn't running. Start it with:  ${START}`, 'off');
  } finally {
    clearTimeout(timer);
  }
  if (reply.status === 403) throw new Problem("The key doesn't match. Paste the one that the helper shows in its window.", 'key');
  if (!reply.ok) throw new Problem(data.error || 'The helper had a problem.');
  return data;
}

const inFrame = async (tabId, frameId, code) => (await browser.tabs.executeScript(tabId, { frameId, code }))[0];
const call = (name, value) => `hanapply.${name}(${JSON.stringify(value)})`;

// The frame with the most fields you can see: the page itself, or a form the site shows inside it.
async function findForm(tabId) {
  let best = null, reached = false;
  for (const { frameId } of await browser.webNavigation.getAllFrames({ tabId }) || []) {
    try {
      await browser.tabs.executeScript(tabId, { frameId, file: 'fields.js' });
      await browser.tabs.executeScript(tabId, { frameId, file: 'fill.js' });
      await inFrame(tabId, frameId, 'hanapply.clearMarks(); hanapply.reset();');
      const seen = await inFrame(tabId, frameId, 'hanapply.scan()');
      reached = true;
      if (!best || seen.fields.length > best.seen.fields.length) best = { frameId, seen };
    } catch (e) { /* a frame Firefox keeps extensions out of */ }
  }
  if (!reached) throw new Problem("Firefox doesn't let extensions read this page.");
  if (!best.seen.fields.length) throw new Problem('No form on this page. Open the application form first.');
  if (best.seen.password && best.seen.fields.length <= 3) throw new Problem('This looks like a sign-in page. Sign in yourself, then press Fill on the form.');
  return best.frameId;
}

// Fills, opens dropdowns and asks again until there is nothing more to do. Everything it did is kept in `did`, by question.
async function fillForm(tab, frameId, did) {
  let canAdd = true, plan = { needs: [] }, seen = null;
  for (let round = 0; round < ROUNDS; round++) {
    seen = await inFrame(tab.id, frameId, 'hanapply.scan()');
    if (!canAdd) seen.add_job.button = false;
    plan = await ask('/answers', { url: tab.url, frame_url: seen.url, fields: seen.fields, add_job: seen.add_job, again: did.asked });
    did.asked = true;
    did.job = plan.job;
    if (plan.add_job) { canAdd = await inFrame(tab.id, frameId, 'hanapply.addJob()'); continue; }
    const fields = new Map(seen.fields.map(f => [f.id, f]));
    const todo = plan.fill.filter(a => !did.kept.has(fields.get(a.id).key) && (did.tries.get(fields.get(a.id).key) || 0) < TRIES);
    if (todo.length) {
      const failed = new Map((await inFrame(tab.id, frameId, call('fill', todo))).map(f => [f.id, f.why]));
      for (const a of todo) {
        const { key, kind } = fields.get(a.id);
        did.tries.set(key, (did.tries.get(key) || 0) + 1);
        if (failed.has(a.id)) { did.why.set(key, failed.get(a.id)); did.filled.delete(key); continue; }
        did.why.delete(key);
        did.filled.set(key, { label: a.label, shown: a.shown, source: a.source });
        if (kind === 'combobox') did.kept.add(key);   // it was seen to stay; not every site shows a scan what is chosen
      }
      await pause(400);
      continue;
    }
    if (plan.look) { await inFrame(tab.id, frameId, call('look', plan.look)); continue; }
    break;
  }
  const keys = new Map(seen.fields.map(f => [f.id, f.key]));
  const stuck = plan.fill.filter(a => !did.kept.has(keys.get(a.id)))
    .map(a => ({ id: a.id, label: a.label, why: did.why.get(keys.get(a.id)) || 'the site keeps clearing the answer' }));
  for (const s of stuck) did.filled.delete(keys.get(s.id));
  return { needs: [...plan.needs, ...stuck].sort((a, b) => a.id - b.id), files: plan.files, drafts: plan.drafts, keys };
}

// ---- the resume and cover letter

const HERE = { resume: 'your resume', letter: 'your cover letter' };
const waiting = files => files.filter(f => f.required).map(f => ({ id: f.id, label: f.label, why: f.text ? `${HERE[f.which]} goes here` : `attach ${HERE[f.which]}` }));

// What the pages say about the job. A form on a page of its own (.../apply) doesn't, so then the posting itself is read too.
async function readPosting(run) {
  const found = [await inFrame(run.tab.id, run.frameId, 'hanapply.posting()')];
  if (run.frameId) found.unshift(await inFrame(run.tab.id, 0, 'hanapply.posting()').catch(() => null));
  const pages = found.filter(Boolean), all = { ...pages[0], blocks: pages.flatMap(p => p.blocks) };
  const link = new URL(run.tab.url), above = link.pathname.replace(/\/(apply|application)(\/.*)?$/i, '');
  if (!all.blocks.some(b => b.includes('JobPosting')) && above !== link.pathname.replace(/\/$/, '')) {
    try {
      const page = await fetch(link.origin + above + link.search, { credentials: 'omit' });
      if (page.ok) all.html = (await page.text()).slice(0, 1200000);
    } catch (e) { /* then you are asked */ }
  }
  return all;
}

// Waits for the helper to finish something. null: you pressed Fill again, or went to another page.
async function finished(run, number) {
  for (;;) {
    const task = await ask('/task', { task: number });
    if (results.get(run.tab.id) !== run.result) return null;
    if (task.state !== 'working') return task;
    report(run, 'working', { message: `${task.step}… You can go on with the form meanwhile.`, later: true });
    await pause(1500);
  }
}

// Has the documents made, attaches them and goes on filling: sites often build the form again after a resume.
// True when it can go on from there.
async function documents(run, files, typed) {
  report(run, 'working', { message: 'Looking up the job…', later: true });
  const links = { url: run.tab.url, frame_url: run.frameUrl };
  const started = await ask('/prepare', { ...links, posting: typed ? { typed } : await readPosting(run) });
  if (started.missing) { report(run, 'done', { posting: started.missing }); return false; }
  const task = await finished(run, started.task);
  if (!task) return false;
  if (task.state === 'failed') { run.trouble = `No documents: ${task.error}`; return !!run.did.job; }
  report(run, 'working', { message: 'Attaching the documents…' });
  const tried = new Set();   // by question: the form can be built again after the first file
  for (let left = files; left.length;) {
    const file = left[0], key = run.keys.get(file.id), own = task.files[file.which];
    tried.add(key);
    let why = `there is no ${file.which === 'letter' ? 'cover letter' : 'resume'} for this job`;
    if (own && file.text) why = ((await inFrame(run.tab.id, run.frameId, call('fill', [{ id: file.id, value: own.text }])))[0] || {}).why || '';
    else if (own) why = await inFrame(run.tab.id, run.frameId, call('attach', { id: file.id, name: own.name, data: own.data }));
    if (why) run.did.why.set(key, why); else run.did.filled.set(key, { label: file.text ? file.label : HERE[file.which], shown: own.name, source: 'file' });
    const seen = await inFrame(run.tab.id, run.frameId, 'hanapply.scan()');
    const plan = await ask('/answers', { ...links, fields: seen.fields, again: true });
    run.keys = new Map(seen.fields.map(f => [f.id, f.key]));
    left = plan.files.filter(f => !tried.has(run.keys.get(f.id)));
  }
  await again(run);
  return true;
}

// Fills what is left, and notes what is for you.
async function again(run) {
  const { needs, files, drafts, keys } = await fillForm(run.tab, run.frameId, run.did);
  const files_ = waiting(files).filter(f => !run.did.filled.has(keys.get(f.id))).map(f => ({ ...f, why: run.did.why.get(keys.get(f.id)) || f.why }));
  const long = drafts.map(d => ({ id: d.id, label: d.label, why: run.did.why.get(keys.get(d.id)) || 'a long answer' }));
  const at = [...needs, ...files_, ...long].map(n => ({ ...n, at: keys.get(n.id) }));
  Object.assign(run, { files, keys, drafts: drafts.map(d => ({ ...d, at: keys.get(d.id) })), needs: at.sort((a, b) => a.id - b.id) });
  await mark(run);
}

// Drafts the long answers one after the other. What you type in the meantime is never replaced.
async function drafts(run) {
  const links = { url: run.tab.url, frame_url: run.frameUrl };
  for (const { at, label, max } of run.drafts) {
    if (run.did.why.has(at)) continue;   // tried already
    report(run, 'working', { message: 'Drafting an answer… You can go on with the form meanwhile.', later: true });
    const task = await finished(run, (await ask('/draft', { ...links, question: label, max })).task);
    if (!task) return false;
    const seen = await inFrame(run.tab.id, run.frameId, 'hanapply.scan()'), field = seen.fields.find(f => f.key === at);
    const now = new Map(seen.fields.map(f => [f.key, f.id]));   // the form can have changed while you waited
    for (const list of [run.needs, run.did.drafted]) for (const n of list) n.id = now.get(n.at) || n.id;
    const need = run.needs.find(n => n.at === at);
    let why = task.state === 'failed' ? `no draft: ${task.error}` : '';
    if (!field || field.value) { run.needs = run.needs.filter(n => n !== need); await mark(run); continue; }
    if (!why) why = ((await inFrame(run.tab.id, run.frameId, call('fill', [{ id: field.id, value: task.text }])))[0] || {}).why || '';
    if (why) { run.did.why.set(at, why); if (need) need.why = why; } else {
      run.needs = run.needs.filter(n => n !== need);
      run.did.drafted.push({ id: field.id, at, label, why: task.text });
    }
    await mark(run);
  }
  return true;
}

const mark = run => inFrame(run.tab.id, run.frameId, call('mark', { needs: run.needs.map(n => n.id), drafts: run.did.drafted.map(d => d.id) }));

async function goOn(run, typed) {
  if (run.files.length || (run.drafts.length && !run.did.job)) if (!await documents(run, run.files, typed)) return report(run, 'done', run.result.posting ? { posting: run.result.posting } : {});
  if (run.did.job && !await drafts(run)) return;
  report(run, 'done');
}

// ---- one press of Fill

function report(run, state, more = {}) {
  if (run.result && results.get(run.tab.id) !== run.result) return;   // another press took over
  run.result = { state, url: run.tab.url, frameId: run.frameId, job: run.did.job, filled: [...run.did.filled.values()], needs: run.needs, drafts: run.did.drafted, trouble: run.trouble, ...more };
  results.set(run.tab.id, run.result);
}

async function fill(run) {
  await ask('/status');   // before touching the page
  run.frameId = await findForm(run.tab.id);
  await browser.tabs.insertCSS(run.tab.id, { frameId: run.frameId, file: 'marks.css', cssOrigin: 'user' });
  await again(run);
  run.frameUrl = await inFrame(run.tab.id, run.frameId, 'location.href');
  await goOn(run);
}

const runs = new Map();   // tab -> the last press, to go on from when you say which job it is

async function press(tabId, typed) {
  const before = results.get(tabId);
  if (before && before.state === 'working' && !before.later) return;
  const tab = await browser.tabs.get(tabId);
  const run = typed && runs.get(tabId) || { tab, needs: [], files: [], drafts: [], did: { drafted: [], asked: false, job: null, tries: new Map(), kept: new Set(), why: new Map(), filled: new Map() } };
  runs.set(tabId, run);
  run.result = null;
  run.trouble = '';
  report(run, 'working', { message: 'Filling…' });
  try {
    await (typed ? goOn(run, typed) : fill(run));
  } catch (e) {
    const known = e instanceof Problem;
    report(run, 'problem', { kind: known ? e.kind : 'problem', message: known ? e.message : `The page changed while it was being filled. Press Fill again. (${e.message})` });
  }
}

async function applied(tabId) {
  const { result } = runs.get(tabId) || {};
  if (!result) return;
  const { job } = await ask('/applied', { url: result.url, frame_url: runs.get(tabId).frameUrl });
  for (const shown of [result, results.get(tabId)]) if (shown) shown.job = job;
}

const forget = tabId => { results.delete(tabId); runs.delete(tabId); };
browser.tabs.onRemoved.addListener(forget);
browser.webNavigation.onCommitted.addListener(({ tabId, frameId }) => {   // another page: the old result says nothing about it
  const result = results.get(tabId);
  if (frameId || !result || (result.state === 'working' && !result.later)) return;
  if (result.job) results.set(tabId, { state: 'left', job: result.job }); else results.delete(tabId);   // submitting often opens another page
});

browser.runtime.onMessage.addListener(async (message, sender) => {
  if (sender.id !== browser.runtime.id || sender.url !== browser.runtime.getURL('popup.html')) return;
  const { tabId } = message;
  if (message.do === 'status') {
    try { return { ok: true, ...await ask('/status') }; } catch (e) { return { ok: false, kind: e.kind || 'problem', message: e.message }; }
  }
  if (message.do === 'fill') { press(tabId, message.typed); return; }   // the popup asks for the result until it is done
  if (message.do === 'result') return results.get(tabId) || null;
  if (message.do === 'applied') { try { await applied(tabId); return ''; } catch (e) { return e.message; } }
  if (message.do === 'save') {
    try { await ask('/save', { save_as: message.save_as, value: message.value }); return ''; } catch (e) { return e.message; }
  }
  if (message.do === 'values') {   // what you answered yourself, to offer to save it
    const { state, frameId, needs } = results.get(tabId) || {};
    return state === 'done' ? inFrame(tabId, frameId, call('values', needs.filter(n => n.save_as).map(n => n.id))).catch(() => ({})) : {};
  }
  if (message.do === 'show') {
    const result = results.get(tabId);
    return result && result.frameId !== undefined ? inFrame(tabId, result.frameId, call('show', message.id)).catch(() => false) : false;
  }
});
