// cta_probe.js — проверка кнопок на обложках: не перекрыты ли клики (CDP).
// Запуск: node src/tools/cta_probe.js [порт]
'use strict';
const { spawn } = require('child_process');
const os = require('os');
const path = require('path');

const PORT = process.argv[2] || '8247';
const CDP_PORT = 9241;
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

class CDP {
  constructor(ws) { this.ws = ws; this.id = 0; this.pending = new Map(); this.listeners = []; }
  static connect(url) {
    return new Promise((resolve, reject) => {
      const ws = new WebSocket(url);
      const cdp = new CDP(ws);
      ws.addEventListener('open', () => resolve(cdp));
      ws.addEventListener('message', (ev) => cdp._on(String(ev.data)));
      ws.addEventListener('error', reject);
    });
  }
  _on(text) {
    let m; try { m = JSON.parse(text); } catch { return; }
    if (m.id !== undefined && this.pending.has(m.id)) {
      const { resolve, reject } = this.pending.get(m.id);
      this.pending.delete(m.id);
      m.error ? reject(new Error(m.error.message)) : resolve(m.result);
    } else if (m.method) {
      for (const f of this.listeners) { try { f(m); } catch { } }
    }
  }
  send(method, params = {}, sessionId) {
    const id = ++this.id;
    this.ws.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
    return new Promise((resolve, reject) => this.pending.set(id, { resolve, reject }));
  }
}

(async () => {
  const tmp = path.join(os.tmpdir(), 'ungs-ui-probe');
  const edge = spawn('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', [
    '--headless=new', '--disable-gpu', '--no-first-run',
    `--user-data-dir=${tmp}/profile`, `--remote-debugging-port=${CDP_PORT}`, 'about:blank',
  ], { stdio: 'ignore' });

  let cdp = null;
  for (let i = 0; i < 40 && !cdp; i++) {
    try {
      const info = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/version`)).json();
      cdp = await CDP.connect(info.webSocketDebuggerUrl);
    } catch { await sleep(400); }
  }
  if (!cdp) { edge.kill(); console.error('CDP не поднялся'); process.exit(1); }

  const { targetId } = await cdp.send('Target.createTarget', { url: 'about:blank' });
  const { sessionId: S } = await cdp.send('Target.attachToTarget', { targetId, flatten: true });
  await cdp.send('Page.enable', {}, S);
  await cdp.send('Runtime.enable', {}, S);
  await cdp.send('Emulation.setDeviceMetricsOverride',
    { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false }, S);

  const run = async (expr) => {
    const { result } = await cdp.send('Runtime.evaluate',
      { expression: `JSON.stringify(${expr})`, returnByValue: true }, S);
    return JSON.parse(result.value);
  };

  const pages = ['index.html', 'price.html', 'order.html', 'prokladki-bx.html',
    'prokladki-p.html', 'prokladki-pf.html', 'custom.html', 'contacts.html', 'order.html'];

  for (const page of pages) {
    await cdp.send('Page.navigate', { url: `http://127.0.0.1:${PORT}/${page}` }, S);
    await sleep(900);
    const res = await run(`(() => {
      const links = [...document.querySelectorAll('.pagehead__cta a, .hero__cta a')];
      return links.map(a => {
        const r = a.getBoundingClientRect();
        const el = document.elementFromPoint(Math.round(r.left + r.width / 2), Math.round(r.top + r.height / 2));
        const ok = !!(el && (el === a || a.contains(el)));
        return { t: a.textContent.trim(), href: a.getAttribute('href'), ok,
          blocker: ok ? null : (el ? el.tagName + '.' + String(el.className || '').split(' ')[0] : 'нет элемента') };
      });
    })()`);
    const bad = res.filter(r => !r.ok);
    console.log(page.padEnd(20) + ` кнопок: ${res.length}, перекрыто: ${bad.length}` +
      (bad.length ? '  ' + JSON.stringify(bad) : ''));
  }

  await cdp.send('Browser.close').catch(() => { });
  await sleep(300);
  edge.kill();
  process.exit(0);
})().catch((e) => { console.error(e); process.exit(1); });
