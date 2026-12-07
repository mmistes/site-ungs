// hero_shot.js — скриншоты обложки главной для разбора stil-правок (CDP).
// Запуск: node src/tools/hero_shot.js [порт] [ширина]
'use strict';
const { spawn } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const PORT = process.argv[2] || '8187';
const W = parseInt(process.argv[3] || '1236', 10);
const H = Math.round(W * 0.62);
const BASE = `http://127.0.0.1:${PORT}`;
const CDP_PORT = 9227;

class CDP {
  constructor(ws) { this.ws = ws; this.id = 0; this.pending = new Map(); this.listeners = []; }
  static connect(url) {
    return new Promise((resolve, reject) => {
      const ws = new WebSocket(url);
      const cdp = new CDP(ws);
      ws.addEventListener('open', () => resolve(cdp));
      ws.addEventListener('error', (e) => reject(new Error('WS: ' + e.message)));
      ws.addEventListener('message', (ev) => cdp._onMessage(String(ev.data)));
    });
  }
  _onMessage(text) {
    let m; try { m = JSON.parse(text); } catch { return; }
    if (m.id !== undefined && this.pending.has(m.id)) {
      const { resolve, reject } = this.pending.get(m.id); this.pending.delete(m.id);
      m.error ? reject(new Error(m.error.message)) : resolve(m.result);
    } else if (m.method) for (const f of this.listeners) { try { f(m); } catch { } }
  }
  send(method, params = {}, sessionId) {
    const id = ++this.id;
    this.ws.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
    return new Promise((res, rej) => this.pending.set(id, { resolve: res, reject: rej }));
  }
  onEvent(fn) { this.listeners.push(fn); }
}
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

async function main() {
  const out = path.join(os.tmpdir(), 'ungs-ui-probe');
  fs.mkdirSync(out, { recursive: true });
  const edge = spawn('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-service-autorun',
    `--user-data-dir=${out}/profile`, `--remote-debugging-port=${CDP_PORT}`, 'about:blank',
  ], { stdio: 'ignore' });
  let cdp;
  for (let i = 0; i < 40; i++) {
    try {
      const info = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/version`)).json();
      cdp = await CDP.connect(info.webSocketDebuggerUrl); break;
    } catch { await sleep(400); }
  }
  if (!cdp) { edge.kill(); console.error('нет CDP'); process.exit(1); }

  const { targetId } = await cdp.send('Target.createTarget', { url: 'about:blank' });
  const { sessionId: S } = await cdp.send('Target.attachToTarget', { targetId, flatten: true });
  await cdp.send('Page.enable', {}, S);
  await cdp.send('Emulation.setDeviceMetricsOverride', { width: W, height: H, deviceScaleFactor: 1, mobile: false }, S);
  await new Promise((res) => {
    const off = (f) => { };
    cdp.onEvent((m) => { if (m.sessionId === S && m.method === 'Page.loadEventFired') res(); });
    cdp.send('Page.navigate', { url: `${BASE}/index.html` }, S).catch(console.error);
  });
  await sleep(600);

  for (const theme of ['day', 'night']) {
    await cdp.send('Runtime.evaluate', {
      expression: `localStorage.setItem('ungs_theme','${theme}');document.documentElement.setAttribute('data-theme','${theme}');void 0;`,
    }, S);
    await sleep(250);
    const { data } = await cdp.send('Page.captureScreenshot', { format: 'png' }, S);
    const f = path.join(out, `hero-${theme}-${W}.png`);
    fs.writeFileSync(f, Buffer.from(data, 'base64'));
    console.log('снимок:', f);
  }
  await cdp.send('Browser.close').catch(() => { });
  await sleep(400);
  edge.kill();
  process.exit(0);
}
main().catch(e => { console.error(e); process.exit(1); });
