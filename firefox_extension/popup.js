const $ = id => document.getElementById(id);
const send = message => browser.runtime.sendMessage(message);
const SOURCES = { rule: 'your details', learned: 'an answer you saved', given: 'your answer for this job' };
let tabId = null;

function say(text, problem = false) {
  $('status').textContent = text;
  $('status').className = problem ? 'problem' : '';
}

function item(label, detail, press) {
  const li = document.createElement('li'), box = press ? document.createElement('button') : li;
  const name = document.createElement('span'), small = document.createElement('small');
  name.textContent = label.length > 140 ? label.slice(0, 140) + '…' : label;
  small.textContent = detail;
  box.append(name, small);
  if (press) { box.addEventListener('click', press); li.append(box); }
  return li;
}

function draw(result) {
  $('result').hidden = !result || result.state !== 'done';
  if (!result) return;
  if (result.state === 'working') return say('Filling…');
  if (result.state === 'problem') {
    if (result.kind === 'key') $('keyForm').hidden = false;
    return say(result.message, true);
  }
  $('job').textContent = result.job ? `${result.job.title} at ${result.job.company}` : "This job isn't in your database.";
  $('needsTitle').textContent = result.needs.length ? `${result.needs.length} for you to answer` : 'No required question is left for you';
  $('needs').replaceChildren(...result.needs.map(n => item(n.label, n.why, () => send({ do: 'show', tabId, id: n.id }))));
  $('filledTitle').textContent = `${result.filled.length} filled`;
  $('filled').replaceChildren(...result.filled.map(f => item(f.label, `${f.shown} (${SOURCES[f.source] || f.source})`)));
}

async function check() {
  const status = await send({ do: 'status' });
  $('keyForm').hidden = status.kind !== 'key';
  $('fill').disabled = !status.ok;
  say(status.ok ? `Ready, with the profile "${status.profile}".` : status.message, !status.ok);
  return status.ok;
}

$('keyForm').addEventListener('submit', async event => {
  event.preventDefault();
  await browser.storage.local.set({ key: $('key').value.trim() });
  $('key').value = '';
  await check();
});

$('fill').addEventListener('click', async () => {
  $('fill').disabled = true;
  draw({ state: 'working' });
  const result = await send({ do: 'fill', tabId });
  $('fill').disabled = false;
  if (result && result.state === 'done') say('Done. Nothing was submitted.');
  draw(result);
});

(async () => {
  tabId = (await browser.tabs.query({ active: true, currentWindow: true }))[0].id;
  if (!await check()) return;
  let result = await send({ do: 'result', tabId });
  while (result && result.state === 'working') {   // you closed this while it was filling
    draw(result);
    $('fill').disabled = true;
    await new Promise(next => setTimeout(next, 300));
    result = await send({ do: 'result', tabId });
  }
  $('fill').disabled = false;
  if (result) { if (result.state === 'done') say('Done. Nothing was submitted.'); draw(result); }
})();
