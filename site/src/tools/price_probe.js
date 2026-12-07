// price_probe.js — проверка переключателя типов на прайсе (CDP, Edge headless).
// Запуск: node src/tools/price_probe.js [порт] [скрин.png]
'use strict';
const { spawn } = require('child_process');
const os = require('os');
const path = require('path');
const fs = require('fs');

const PORT = process.argv[2] || '8217';
const OUT_SHOT = process.argv[3] || '';
const CDP_PORT = 9229;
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
  await cdp.send('Runtime.enable', {}, S);

  const errs = [];
  cdp.listeners.push((m) => {
    if (m.sessionId !== S) return;
    if (m.method === 'Runtime.exceptionThrown') errs.push('exc ' + String(m.params?.exceptionDetails?.text || ''));
    if (m.method === 'Runtime.consoleAPICalled' && m.params?.type === 'error') {
      errs.push('console ' + JSON.stringify(m.params.args || []).slice(0, 140));
    }
  });

  await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false }, S);
  await cdp.send('Page.navigate', { url: `http://127.0.0.1:${PORT}/price.html` }, S);
  await sleep(1500);

  const run = async (expr) => {
    const { result } = await cdp.send('Runtime.evaluate', { expression: `JSON.stringify(${expr})`, returnByValue: true }, S);
    return JSON.parse(result.value);
  };

  const counters = await run(`(() => {
    const o = {};
    document.querySelectorAll('#priceTypes button').forEach(b => o[b.dataset.type] = b.querySelector('i').textContent);
    return o;
  })()`);
  console.log('счётчики на кнопках:', JSON.stringify(counters));

  const snap = () => run(`(() => {
    const rows = [...document.querySelectorAll('#priceBody tr')];
    const vis = rows.filter(t => !t.classList.contains('hide'));
    return {
      n: vis.length,
      types: [...new Set(vis.map(t => t.dataset.type))],
      first: vis[0] ? vis[0].dataset.code : null,
      last: vis.length ? vis[vis.length - 1].dataset.code : null,
      emptyShown: !document.getElementById('priceEmpty').hidden,
      pressed: [...document.querySelectorAll('#priceTypes button')].filter(b => b.getAttribute('aria-pressed') === 'true').map(b => b.dataset.type),
    };
  })()`);

  console.log('старт:', JSON.stringify(await snap()));

  for (const [label, type] of [['Тип П', 'p'], ['Пф и К', 'pf'], ['БХ', 'bx'], ['Все типы', 'all']]) {
    await cdp.send('Runtime.evaluate', {
      expression: `document.querySelector('#priceTypes button[data-type="${type}"]').click()`,
    }, S);
    await sleep(120);
    console.log(`${label}:`, JSON.stringify(await snap()));
  }

  await cdp.send('Runtime.evaluate', {
    expression: `document.querySelector('#priceTypes button[data-type="bx"]').click();
                 document.querySelector('.tools .seg button[data-f="in"]').click()`,
  }, S);
  await sleep(150);
  console.log('БХ + «В наличии» (ожидаем пусто):', JSON.stringify(await snap()));

  await cdp.send('Runtime.evaluate', {
    expression: `document.querySelector('#priceTypes button[data-type="p"]').click();
                 document.querySelector('.tools .seg button[data-f="all"]').click();
                 (function(){ const el = document.querySelector('#priceSearch');
                   el.value = 'П3'; el.dispatchEvent(new Event('input')); })()`,
  }, S);
  await sleep(150);
  console.log('Тип П + поиск «П3»:', JSON.stringify(await snap()));

  // «Без дёрганья»: переключение не должно менять вертикальную позицию таблицы
  await cdp.send('Runtime.evaluate', {
    expression: `(function(){ const el = document.querySelector('#priceSearch');
      el.value = ''; el.dispatchEvent(new Event('input')); })()`,
  }, S);
  await sleep(120);
  const before = await run(`Math.round(document.querySelector('.tw').getBoundingClientRect().top)`);
  await cdp.send('Runtime.evaluate', { expression: `document.querySelector('#priceTypes button[data-type="bx"]').click()` }, S);
  await sleep(120);
  const after = await run(`Math.round(document.querySelector('.tw').getBoundingClientRect().top)`);
  console.log(`позиция таблицы до/после переключения: ${before}px / ${after}px (совпадает: ${before === after})`);

  if (OUT_SHOT) {
    const shot = await cdp.send('Page.captureScreenshot', { format: 'png' }, S);
    fs.writeFileSync(OUT_SHOT, Buffer.from(shot.data, 'base64'));
    console.log('скриншот:', OUT_SHOT);
  }

  console.log('ошибок JS:', errs.length, errs.slice(0, 3).join(' | '));
  await cdp.send('Browser.close').catch(() => { });
  await sleep(300);
  edge.kill();
  process.exit(0);
})().catch((e) => { console.error(e); process.exit(1); });
