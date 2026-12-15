// Asks J.A.R.V.I.S on this PC for work: list tabs or close tabs. Nothing else.
importScripts('config.js');
let running = false;

async function handle(command) {
  if (command.action === 'list') {
    const tabs = await chrome.tabs.query({});
    return tabs.map(t => ({ id: t.id, title: t.title || '', url: t.url || '' }));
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
