// perf_probe.js — замер загрузки сайта на слабом устройстве (CDP, без зависимостей)
//
// Что делает: запускает Edge headless, подключается по Chrome DevTools Protocol,
// измеряет TTFB / FCP / LCP / вес запросов каждой страницы на холодном кэше
// и собирает ошибки JS (исключения + console.error).
//
// Профили:
//   fast — без ограничений (локальный стенд, для сравнения);
//   slow — 150 мс RTT, 200 КБ/с вниз (1,6 Мбит/с), загрузка 4x CPU — как старый телефон.
//
// Запуск:  node src/tools/perf_probe.js [порт сайта] [отчёт.json]
// Пример:  node src/tools/perf_probe.js 8157 ../perf-baseline.json
// Требования: Edge (msedge.exe), Node 22+ (встроенный WebSocket).
'use strict';
const { spawn } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const PORT = process.argv[2] || '8157';
const BASE = `http://127.0.0.1:${PORT}`;
const OUT = process.argv[3];
const CDP_PORT = 9223;

const PAGES = ['index.html','price.html','prokladki-p.html','prokladki-pf.html',
  'prokladki-bx.html','custom.html','order.html','cart.html','contacts.html','privacy.html'];

const PROFILES = [
  { name: 'fast', net: null, cpu: 1 },
  { name: 'slow', net: { latency: 150, download: 200000, upload: 150000 }, cpu: 4 },
];

// ---------------------------------------------------------------- CDP-клиент
class CDP {
  constructor(ws) { this.ws = ws; this.id = 0; this.pending = new Map(); this.listeners = []; }
  static connect(url) {
    return new Promise((resolve, reject) => {
      const ws = new WebSocket(url);
      const cdp = new CDP(ws);
      ws.addEventListener('open', () => resolve(cdp));
      ws.addEventListener('error', (e) => reject(new Error('WS error: ' + (e.message || e))));
      ws.addEventListener('message', (ev) => cdp._onMessage(String(ev.data)));
    });
  }
  _onMessage(text) {
    let msg; try { msg = JSON.parse(text); } catch { return; }
    if (msg.id !== undefined && this.pending.has(msg.id)) {
      const { resolve, reject } = this.pending.get(msg.id); this.pending.delete(msg.id);
      msg.error ? reject(new Error(msg.error.message + ' ' + (msg.error.data || ''))) : resolve(msg.result);
    } else if (msg.method) {
      for (const fn of this.listeners) { try { fn(msg); } catch { /* ignore */ } }
    }
  }
  send(method, params = {}, sessionId) {
    const id = ++this.id;
    this.ws.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
    return new Promise((resolve, reject) => this.pending.set(id, { resolve, reject }));
  }
  onEvent(fn) { this.listeners.push(fn); return () => { const i = this.listeners.indexOf(fn); if (i >= 0) this.listeners.splice(i, 1); }; }
}

// ---------------------------------------------------------------- измерение страницы
const waitLoad = (cdp, sessionId, timeoutMs) => new Promise((resolve) => {
  let done = false;
  const off = cdp.onEvent((m) => {
    if (m.sessionId === sessionId && (m.method === 'Page.loadEventFired' || m.method === 'Page.crashed')) {
      off(); if (!done) { done = true; resolve(m.method); }
    }
  });
  setTimeout(() => { if (!done) { done = true; off(); resolve('timeout'); } }, timeoutMs);
});

const EVAL_SCRIPT = `
new Promise((resolve) => {
  const paint = performance.getEntriesByType('paint');
  const nav = performance.getEntriesByType('navigation')[0] || {};
  let lcp = null;
  try {
    const po = new PerformanceObserver((list) => { const e = list.getEntries(); if (e.length) lcp = e[e.length-1]; });
    po.observe({ type: 'largest-contentful-paint', buffered: true });
    setTimeout(() => {
      po.disconnect();
      const res = performance.getEntriesByType('resource').map(r => ({
        n: r.name.replace('http://127.0.0.1:${PORT}',''), t: r.initiatorType,
        start: Math.round(r.startTime), wait: Math.round(r.requestStart - r.startTime),
        dur: Math.round(r.responseEnd - r.startTime),
        bytes: r.transferSize, dec: r.decodedBodySize, size: r.encodedBodySize
      }));
      const whats = (lcp && lcp.element) ? (lcp.element.tagName + '.' + String(lcp.element.className||'').split(' ').slice(0,2).join('.')) : null;
      resolve(JSON.stringify({
        ttfb: nav.responseStart != null ? Math.round(nav.responseStart) : null,
        htmlBytes: nav.transferSize || 0, htmlDecoded: nav.decodedBodySize || 0,
        fcp: paint.length ? Math.round(paint[paint.length-1].startTime) : null,
        lcp: lcp ? { at: Math.round(lcp.startTime), bytes: lcp.size, el: whats } : null,
        loadDur: nav.duration ? Math.round(nav.duration) : null,
        domComplete: nav.domComplete ? Math.round(nav.domComplete) : null,
        res
      }));
    }, 1300);
  } catch (e) { resolve(JSON.stringify({ err: String(e) })); }
})`;

async function runProfile(cdp, url, prof, label) {
  const { targetId } = await cdp.send('Target.createTarget', { url: 'about:blank' });
  const { sessionId } = await cdp.send('Target.attachToTarget', { targetId, flatten: true });
  const S = sessionId;
  await cdp.send('Page.enable', {}, S);
  await cdp.send('Network.enable', {}, S);
  await cdp.send('Runtime.enable', {}, S);

  const errs = [];
  const offErrors = cdp.onEvent((m) => {
    if (m.sessionId !== S) return;
    if (m.method === 'Runtime.exceptionThrown') {
      const d = (m.params.exceptionDetails || {});
      errs.push('exc: ' + String((d.exception && (d.exception.description || d.exception.value)) || d.text || '?').slice(0, 220));
    }
    if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') {
      errs.push('console: ' + (m.params.args || []).map(a => a.value != null ? a.value : a.description || '').join(' ').slice(0, 220));
    }
  });

  await cdp.send('Network.setCacheDisabled', { cacheDisabled: true }, S);
  await cdp.send('Emulation.setCPUThrottlingRate', { rate: prof.cpu }, S);
  if (prof.net) {
    await cdp.send('Network.emulateNetworkConditions', {
      offline: false, latency: prof.net.latency,
      downloadThroughput: prof.net.download, uploadThroughput: prof.net.upload,
    }, S);
  }
  const t0 = Date.now();
  await cdp.send('Page.navigate', { url }, S);
  const ended = await waitLoad(cdp, S, 45000);
  offErrors();

  const { result } = await cdp.send('Runtime.evaluate',
    { expression: EVAL_SCRIPT, awaitPromise: true, returnByValue: true }, S);
  let data;
  try { data = JSON.parse(result.value); } catch { data = { err: result.value }; }
  const report = { page: label, profile: prof.name, wallClock: Date.now() - t0, loadEnded: ended, ...data, errs };
  await cdp.send('Target.closeTarget', { targetId });
  return report;
}

const fmt = (row) => {
  const lcp = row.lcp ? `${row.lcp.at}ms (${row.lcp.el || '?'})` : 'n/a';
  const errs = (row.errs && row.errs.length) ? `  ОШИБКИ ${row.errs.length}: ${row.errs[0]}` : '';
  return `${row.page.padEnd(16)} ${row.profile.padEnd(5)} TTFB ${String(row.ttfb).padStart(5)}ms  ` +
    `FCP ${String(row.fcp).padStart(5)}ms  LCP ${lcp.padEnd(26)} load ${String(row.loadDur).padStart(5)}ms  doc ${row.htmlBytes}B${errs}`;
};

const bytes = (rows) => rows.reduce((a, r) => a + (r.bytes || 0), 0);

async function main() {
  const edgePath = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
  const profileDir = path.join(os.tmpdir(), 'ungs-perf-probe');
  const edge = spawn(edgePath, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-service-autorun',
    `--user-data-dir=${profileDir}`, `--remote-debugging-port=${CDP_PORT}`, 'about:blank',
  ], { stdio: 'ignore' });
  console.log(`Edge pid=${edge.pid}, CDP on :${CDP_PORT}`);

  let cdp;
  for (let i = 0; i < 40; i++) {
    try {
      const res = await fetch(`http://127.0.0.1:${CDP_PORT}/json/version`);
      const info = await res.json();
      cdp = await CDP.connect(info.webSocketDebuggerUrl);
      break;
    } catch { await new Promise(r => setTimeout(r, 400)); }
  }
  if (!cdp) { edge.kill(); console.error('Не подключился к CDP'); process.exit(1); }

  const rows = [];
  for (const prof of PROFILES) {
    for (const page of PAGES) {
      if (prof.name === 'fast' && !['index.html', 'order.html'].includes(page)) continue;
      try {
        const row = await runProfile(cdp, `${BASE}/${page}`, prof, page);
        rows.push(row); console.log('OK  ' + fmt(row));
      } catch (e) { rows.push({ page, profile: prof.name, errs: [String(e.message || e)] }); console.log('ERR ' + page + ' ' + e.message); }
    }
  }

  console.log('\n=== Размер по сети (slow, холодный кэш) ===');
  for (const row of rows.filter(r => r.profile === 'slow' && r.res)) {
    const tot = row.htmlBytes + bytes(row.res);
    const chain = row.res.filter(r => r.bytes > 0).sort((a, b) => b.bytes - a.bytes).slice(0, 7)
      .map(r => `${r.n.slice(0, 24)}=${r.bytes}B(end${r.start + r.dur}ms,wait${r.wait}ms)`).join('; ');
    console.log(`${row.page.padEnd(16)} запросов=${row.res.filter(r => r.bytes > 0).length} по сети=${tot}B\n    ${chain}`);
  }

  if (OUT) { fs.mkdirSync(path.dirname(OUT), { recursive: true }); fs.writeFileSync(OUT, JSON.stringify(rows, null, 1)); console.log('\nОтчёт: ' + OUT); }
  cdp.send('Browser.close').catch(() => {});
  await new Promise(r => setTimeout(r, 700));
  edge.kill();
  process.exit(0);
}

main().catch((e) => { console.error(e); process.exit(1); });
