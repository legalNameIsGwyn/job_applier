const $ = id => document.getElementById(id);
const send = message => browser.runtime.sendMessage(message);
const SOURCES = { rule: 'your details', learned: 'an answer you saved', given: 'your answer for this job', file: 'document' };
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
  const left = result.state === 'left';
  const shown = result.state !== 'problem' && result.frameId !== undefined;
  $('result').hidden = !shown && !left;
  $('details').hidden = left;
  say(left ? 'This is another page than the one that was filled.' : result.state === 'done' ? 'Done. Nothing was submitted.' : result.message, result.state === 'problem');
  if (result.kind === 'key') $('keyForm').hidden = false;
  if (!shown && !left) return;
  const { job } = result, sent = job && job.status && !['parked', 'opened', 'filled'].includes(job.status);
  $('job').textContent = job ? `${job.title} at ${job.company}` + (sent ? `. In your list as "${job.status}".` : '') : "This job isn't in your database.";
  $('trouble').textContent = result.trouble || '';
  $('applied').hidden = !job || !!sent || !(left || result.state === 'done');
  if (left) return;
  if ($('posting').hidden && result.posting) for (const name of ['title', 'company', 'location', 'description']) $(name).value = result.posting[name] || '';
  $('posting').hidden = !result.posting;
  $('needsTitle').textContent = result.needs.length ? `${result.needs.length} for you to answer` : 'No required question is left for you';
  $('needs').replaceChildren(...result.needs.map(n => item(n.label, n.why, () => send({ do: 'show', tabId, id: n.id }))));
  $('filledTitle').textContent = `${result.filled.length} filled`;
  $('filled').replaceChildren(...result.filled.map(f => item(f.label, `${f.shown} (${SOURCES[f.source] || f.source})`)));
}

let following = 0;
async function follow() {   // shows what is going on until it is done
  const mine = ++following;
  for (let last = null; mine === following;) {
    const result = await send({ do: 'result', tabId });
    if (!result) { $('fill').disabled = false; return; }
    if (JSON.stringify(result) !== last) draw(result);
    last = JSON.stringify(result);
    $('fill').disabled = result.state === 'working' && !result.later;
    if (result.state !== 'working') return;
    await new Promise(next => setTimeout(next, 300));
  }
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

async function press(typed) {
  $('fill').disabled = true;
  $('posting').hidden = true;
  say('Filling…');
  await send({ do: 'fill', tabId, typed });
  await follow();
}
$('fill').addEventListener('click', () => press());
$('posting').addEventListener('submit', event => {
  event.preventDefault();
  press(Object.fromEntries(['title', 'company', 'location', 'description'].map(name => [name, $(name).value])));
});
$('applied').addEventListener('click', async () => {
  const problem = await send({ do: 'applied', tabId });
  if (problem) return say(problem, true);
  await follow();
  say('Saved: you applied to this job.');
});

(async () => {
  tabId = (await browser.tabs.query({ active: true, currentWindow: true }))[0].id;
  if (await check() && await send({ do: 'result', tabId })) await follow();   // you closed this while it was filling
})();
