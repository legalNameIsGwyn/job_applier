// Carries one press of Fill from the popup to the page and the helper. It runs here because the popup can close halfway.
const HELPER = 'http://127.0.0.1:47653';   // the same port as in autofill/server.py
const START = 'python -m tools.autofill';
const PASSES = 3;   // questions that appear after an answer, and forms that build themselves again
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
      await inFrame(tabId, frameId, 'hanapply.clearMarks()');
      const seen = await inFrame(tabId, frameId, 'hanapply.scan()');
      reached = true;
      if (!best || seen.fields.length > best.seen.fields.length) best = { frameId, seen };
    } catch (e) { /* a frame Firefox keeps extensions out of */ }
  }
  if (!reached) throw new Problem("Firefox doesn't let extensions read this page.");
  if (!best.seen.fields.length) throw new Problem('No form on this page. Open the application form first.');
  if (best.seen.password && best.seen.fields.length <= 3) throw new Problem('This looks like a sign-in page. Sign in yourself, then press Fill on the form.');
  return best;
}

async function fill(tab) {
  await ask('/status');   // before touching the page
  const { frameId, seen: first } = await findForm(tab.id);
  await browser.tabs.insertCSS(tab.id, { frameId, file: 'marks.css', cssOrigin: 'user' });
  const filled = new Map();
  let seen = first, needs = [], job = null;
  for (let pass = 0; pass < PASSES; pass++) {
    const plan = await ask('/answers', { url: tab.url, frame_url: seen.url, fields: seen.fields, again: pass > 0 });
    job = plan.job;
    const failed = await inFrame(tab.id, frameId, call('fill', plan.fill));
    const bad = new Set(failed.map(f => f.id));
    const done = plan.fill.filter(a => !bad.has(a.id));
    const kinds = new Map(seen.fields.map(f => [f.id, f.kind])), times = {};
    for (const a of done) {
      const name = `${kinds.get(a.id)} ${a.label}`, nth = times[name] = (times[name] || 0) + 1;
      filled.set(`${name} ${nth}`, { label: a.label, shown: a.shown, source: a.source });
    }
    needs = [...plan.needs, ...failed].sort((a, b) => a.id - b.id);
    if (!done.length) break;
    await new Promise(next => setTimeout(next, 400));
    if (pass + 1 < PASSES) seen = await inFrame(tab.id, frameId, 'hanapply.scan()');
  }
  await inFrame(tab.id, frameId, call('mark', needs.map(n => n.id)));
  return { state: 'done', url: tab.url, frameId, job, filled: [...filled.values()], needs };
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
