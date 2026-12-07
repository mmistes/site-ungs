// price_shots.js — снимки прайса на разных ширинах и в обеих темах (CDP).
// Запуск: node src/tools/price_shots.js [порт]
'use strict';
const { spawn } = require('child_process');
const os = require('os');
const path = require('path');
const fs = require('fs');

const PORT = process.argv[2] || '8217';
const CDP_PORT = 9231;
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
  fs.mkdirSync(tmp, { recursive: true });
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

  const cases = [
    { w: 390, h: 844, name: 'price-390-night', theme: 'night', type: 'pf' },
    { w: 1280, h: 900, name: 'price-day-pf', theme: 'day', type: 'pf' },
    { w: 768, h: 1024, name: 'price-768-day-all', theme: 'day', type: 'all' },
  ];

  for (const c of cases) {
    await cdp.send('Emulation.setDeviceMetricsOverride',
      { width: c.w, height: c.h, deviceScaleFactor: 1, mobile: c.w < 700 }, S);
    await cdp.send('Page.navigate', { url: `http://127.0.0.1:${PORT}/price.html` }, S);
    await sleep(1200);
    await cdp.send('Runtime.evaluate', {
      expression: `localStorage.setItem('ungs_theme','${c.theme}');
        document.documentElement.setAttribute('data-theme','${c.theme}');
        document.querySelector('#priceTypes button[data-type="${c.type}"]').click()`,
    }, S);
    await sleep(250);
    const { result } = await cdp.send('Runtime.evaluate', {
      expression: `JSON.stringify((() => {
        const bar = document.getElementById('priceTypes');
        const scroller = bar.parentElement;
        return {
          overflowX: getComputedStyle(scroller).overflowX,
          barW: Math.round(bar.getBoundingClientRect().width),
          availW: Math.round(scroller.getBoundingClientRect().width),
          pageHScroll: document.documentElement.scrollWidth > document.documentElement.clientWidth,
          visible: [...document.querySelectorAll('#priceBody tr')].filter(t => !t.classList.contains('hide')).length,
        };
      })())`, returnByValue: true,
    }, S);
    console.log(c.name, result.value);
    const shot = await cdp.send('Page.captureScreenshot', { format: 'png' }, S);
    fs.writeFileSync(path.join(tmp, c.name + '.png'), Buffer.from(shot.data, 'base64'));
  }

  await cdp.send('Browser.close').catch(() => { });
  await sleep(300);
  edge.kill();
  process.exit(0);
})().catch((e) => { console.error(e); process.exit(1); });
