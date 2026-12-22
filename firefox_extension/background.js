// Carries one press of Fill from the popup to the page and the helper. It runs here because the popup can close halfway.
const HELPER = 'http://127.0.0.1:47653';   // the same port as in autofill/server.py
const START = 'python -m tools.autofill';
const ROUNDS = 150;   // each one fills what is known, or opens or searches one dropdown
const TRIES = 3;      // for a question whose answer the site clears, as when it builds the form again
const results = new Map();   // tab -> what the last Fill did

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
      await new Promise(next => setTimeout(next, 400));
      continue;
    }
    if (plan.look) { await inFrame(tab.id, frameId, call('look', plan.look)); continue; }
    break;
  }
  const keys = new Map(seen.fields.map(f => [f.id, f.key]));
  const stuck = plan.fill.filter(a => !did.kept.has(keys.get(a.id)))
    .map(a => ({ id: a.id, label: a.label, why: did.why.get(keys.get(a.id)) || 'the site keeps clearing the answer' }));
  for (const s of stuck) did.filled.delete(keys.get(s.id));
  return [...plan.needs, ...stuck].sort((a, b) => a.id - b.id);
}

async function fill(tab) {
  await ask('/status');   // before touching the page
  const frameId = await findForm(tab.id);
  await browser.tabs.insertCSS(tab.id, { frameId, file: 'marks.css', cssOrigin: 'user' });
  const did = { asked: false, job: null, tries: new Map(), kept: new Set(), why: new Map(), filled: new Map() };
  const needs = await fillForm(tab, frameId, did);
  await inFrame(tab.id, frameId, call('mark', needs.map(n => n.id)));
  return { state: 'done', url: tab.url, frameId, job: did.job, filled: [...did.filled.values()], needs };
}

async function press(tabId) {
  if ((results.get(tabId) || {}).state === 'working') return;
  const tab = await browser.tabs.get(tabId);
  results.set(tabId, { state: 'working', url: tab.url });
  try {
    results.set(tabId, await fill(tab));
  } catch (e) {
    results.set(tabId, { state: 'problem', url: tab.url, kind: e.kind || 'problem',
      message: e instanceof Problem ? e.message : `The page changed while it was being filled. Press Fill again. (${e.message})` });
  }
}

browser.tabs.onRemoved.addListener(tabId => results.delete(tabId));
browser.webNavigation.onCommitted.addListener(({ tabId, frameId }) => {   // another page: the old result says nothing about it
  if (frameId === 0 && (results.get(tabId) || {}).state !== 'working') results.delete(tabId);
});

browser.runtime.onMessage.addListener(async (message, sender) => {
  if (sender.id !== browser.runtime.id || sender.url !== browser.runtime.getURL('popup.html')) return;
  if (message.do === 'status') {
    try { return { ok: true, ...await ask('/status') }; } catch (e) { return { ok: false, kind: e.kind || 'problem', message: e.message }; }
  }
  if (message.do === 'fill') { await press(message.tabId); return results.get(message.tabId); }
  if (message.do === 'result') return results.get(message.tabId) || null;
  if (message.do === 'show') {
    const result = results.get(message.tabId);
    return result && result.state === 'done' ? inFrame(message.tabId, result.frameId, call('show', message.id)).catch(() => false) : false;
  }
});
