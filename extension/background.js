// Asks J.A.R.V.I.S on this PC for work: list, open, read, click, type or close tabs. Nothing else.
importScripts('config.js');
let running = false;

// Runs inside the web page, so it must not use anything outside itself.
function inPage(job) {
  const describe = e => {
    const kind = e.tagName.toLowerCase() + (e.type ? ' ' + e.type : '');
    const label = e.getAttribute('aria-label') || e.labels?.[0]?.innerText || e.innerText
      || e.placeholder || e.name || e.title || (e.type === 'submit' ? e.value : '') || '';
    const link = e.href ? ' -> ' + String(e.href).slice(0, 120) : '';
    return kind + ' "' + label.trim().replace(/\s+/g, ' ').slice(0, 80) + '"' + link;
  };
  if (job.action === 'state') {
    // Only a number leaves the page: enough to tell whether a click changed anything.
    const controls = 'input,textarea,select,[aria-expanded],[aria-pressed],[aria-selected],[aria-checked],details';
    const seen = location.href + (document.body?.innerText || '') + [...document.querySelectorAll(controls)]
      .map(e => [e.value, e.checked, e.open, e.getAttribute('aria-expanded'), e.getAttribute('aria-pressed'),
        e.getAttribute('aria-selected'), e.getAttribute('aria-checked')].join()).join(';');
    let hash = 0;
    for (let i = 0; i < seen.length; i++) hash = (hash * 31 + seen.charCodeAt(i)) | 0;
    return `${seen.length}:${hash}`;
  }
  if (job.url !== location.href) return null; // only the page the backend checked

  if (job.action === 'read') {
    document.querySelectorAll('[data-jarvis-ref]').forEach(e => e.removeAttribute('data-jarvis-ref'));
    const elements = [];
    const query = 'a[href],button,input,textarea,select,[role=button],[role=link],[contenteditable=true]';
    for (const e of document.querySelectorAll(query)) {
      const box = e.getBoundingClientRect();
      if (!box.width || !box.height || getComputedStyle(e).visibility === 'hidden') continue;
      if (job.find) {
        const name = describe(e).split(' -> ')[0].toLowerCase(); // the name, not the link address
        if (!job.find.every(word => name.includes(word))) continue;
      }
      e.setAttribute('data-jarvis-ref', elements.length + 1);
      elements.push(`[${elements.length + 1}] ${describe(e)}`);
      if (elements.length >= (job.limit || 60)) break;
    }
    return { text: (document.body?.innerText || '').slice(0, 8000), elements };
  }

  const e = document.querySelector(`[data-jarvis-ref="${Number(job.ref)}"]`);
  if (!e) return null;
  const secret = e.type === 'password' || /cc-|password|one-time-code/.test(e.autocomplete || '');
  if (job.action === 'describe') return { element: describe(e), secret };
  if (describe(e) !== job.element) return null; // changed since the approval card

  if (job.action === 'click') {
    setTimeout(() => e.click(), 0); // reply before the page navigates
    return true;
  }
  if (secret) return null;
  e.focus();
  if (e.isContentEditable) {
    e.textContent = job.text;
  } else {
    const proto = e instanceof HTMLTextAreaElement ? HTMLTextAreaElement : HTMLInputElement;
    if (!(e instanceof proto)) return null;
    // The native setter, so sites built with React notice the change.
    Object.getOwnPropertyDescriptor(proto.prototype, 'value').set.call(e, job.text);
  }
  e.dispatchEvent(new Event('input', { bubbles: true }));
  e.dispatchEvent(new Event('change', { bubbles: true }));
  if (job.submit) {
    setTimeout(() => {
      const key = { key: 'Enter', code: 'Enter', keyCode: 13, bubbles: true, cancelable: true };
      if (e.dispatchEvent(new KeyboardEvent('keydown', key))) e.form?.requestSubmit();
    }, 0);
  }
  return true;
}

async function handle(command) {
  if (command.action === 'list') {
    const tabs = await chrome.tabs.query({});
    return tabs.map(t => ({ id: t.id, title: t.title || '', url: t.url || '', lastAccessed: t.lastAccessed || 0 }));
  }
  if (command.action === 'open') {
    // Use an existing normal window, so no new one appears.
    const [win] = await chrome.windows.getAll({ windowTypes: ['normal'] })
      .then(all => all.sort((a, b) => b.focused - a.focused));
    if (!win) {
      await chrome.windows.create({ url: command.url });
      return true;
    }
    await chrome.tabs.create({ windowId: win.id, url: command.url });
    await chrome.windows.update(win.id, { focused: true });
    return true;
  }
  if (['read', 'describe', 'click', 'type', 'state'].includes(command.action)) {
    try {
      const [page] = await chrome.scripting.executeScript({
        target: { tabId: command.tab },
        func: inPage,
        args: [command],
      });
      return page.result;
    } catch {
      return null; // Chrome does not allow scripts on some pages.
    }
  }
  if (command.action === 'close') {
    await chrome.tabs.remove(command.ids);
    return true;
  }
  return null;
}

async function loop() {
  if (running) return;
  running = true;
  let reply = {};
  try {
    for (;;) {
      const response = await fetch(`http://127.0.0.1:${JARVIS.port}/ext/poll`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Jarvis-Extension': JARVIS.token },
        body: JSON.stringify(reply),
      });
      if (!response.ok) break;
      const { command } = await response.json();
      reply = command ? { id: command.id, result: await handle(command) } : {};
    }
  } catch {
    // J.A.R.V.I.S is not running. The alarm tries again.
  } finally {
    running = false;
  }
}

chrome.alarms.create('jarvis', { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(loop);
chrome.runtime.onStartup.addListener(loop);
chrome.runtime.onInstalled.addListener(loop);
loop();
