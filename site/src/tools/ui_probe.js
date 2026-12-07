// ui_probe.js — визуальные проверки интерфейса через CDP (Edge headless).
//
// Сценарий mobile-menu: окно 390x780, открыть бургер, замерить высоту панели меню.
// Сценарий dark-hover:  окно 1000x740, навести курсор на тёмную кнопку, прочитать фон.
//
// Запуск: node src/tools/ui_probe.js [порт]
'use strict';
const { spawn } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const PORT = process.argv[2] || '8167';
const BASE = `http://127.0.0.1:${PORT}`;
const CDP_PORT = 9225;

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
      msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result);
    } else if (msg.method) for (const fn of this.listeners) { try { fn(msg); } catch { } }
  }
  send(method, params = {}, sessionId) {
    const id = ++this.id;
    this.ws.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
    return new Promise((resolve, reject) => this.pending.set(id, { resolve, reject }));
  }
  onEvent(fn) { this.listeners.push(fn); return () => { const i = this.listeners.indexOf(fn); if (i >= 0) this.listeners.splice(i, 1); }; }
}

async function session(cdp, width, height) {
  const { targetId } = await cdp.send('Target.createTarget', { url: 'about:blank' });
  const { sessionId: S } = await cdp.send('Target.attachToTarget', { targetId, flatten: true });
  await cdp.send('Page.enable', {}, S);
  await cdp.send('Runtime.enable', {}, S);
  await cdp.send('Emulation.setDeviceMetricsOverride',
    { width, height, deviceScaleFactor: 2, mobile: width < 700 }, S);
  return { S, targetId };
}

async function goto(cdp, S, url) {
  await new Promise((res) => {
    const off = cdp.onEvent((m) => { if (m.sessionId === S && m.method === 'Page.loadEventFired') { off(); res(); } });
    cdp.send('Page.navigate', { url }, S).catch(console.error);
  });
  await new Promise(r => setTimeout(r, 500));
}

async function ev(cdp, S, expr) {
  const { result } = await cdp.send('Runtime.evaluate', { expression: expr, returnByValue: true }, S);
  return result.value;
}

async function shot(cdp, S, file) {
  const { data } = await cdp.send('Page.captureScreenshot', { format: 'png' }, S);
  fs.writeFileSync(file, Buffer.from(data, 'base64'));
  return file;
}

const sleep = (ms) => new Promise(r => setTimeout(r, ms));

async function main() {
  const outDir = path.join(os.tmpdir(), 'ungs-ui-probe');
  fs.mkdirSync(outDir, { recursive: true });
  const edge = spawn('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-service-autorun',
    `--user-data-dir=${outDir}/profile`, `--remote-debugging-port=${CDP_PORT}`, 'about:blank',
  ], { stdio: 'ignore' });

  let cdp;
  for (let i = 0; i < 40; i++) {
    try {
      const info = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/version`)).json();
      cdp = await CDP.connect(info.webSocketDebuggerUrl); break;
    } catch { await sleep(400); }
  }
  if (!cdp) { edge.kill(); console.error('нет CDP'); process.exit(1); }

  // ---- Сценарий 1: мобильное меню 390px, дневная тема ----
  {
    const { S, targetId } = await session(cdp, 390, 780);
    await goto(cdp, S, `${BASE}/index.html`);
    await ev(cdp, S, `localStorage.setItem('ungs_theme','day'); document.documentElement.setAttribute('data-theme','day'); true`);
    const r = await ev(cdp, S, `(() => {
      document.getElementById('burger').click();
      const m = document.getElementById('mnav');
      const rect = m.getBoundingClientRect();
      const rows = Array.from(m.querySelectorAll('a')).map(a => Math.round(a.getBoundingClientRect().height));
      return { open: m.classList.contains('open'), panel: { top: Math.round(rect.top), height: Math.round(rect.height) },
               viewport: window.innerHeight, rows, overflow: getComputedStyle(m).overflowY };
    })()`);
    console.log('=== Мобильное меню 390px (день) ===');
    console.log(JSON.stringify(r));
    const h = r.panel.height, rh = r.rows[0] || 0;
    console.log(`строка: ${rh}px (была ~46-48), панель: ${h}px из ${r.viewport}px экрана = ${(100 * h / r.viewport).toFixed(0)}%`);
    console.log(`прокрутка внутри панели: ${r.overflow}, кап работает: ${h <= r.viewport * 0.5 + 2 ? 'да' : 'НЕТ — превышает 50vh'}`);
    await sleep(300);
    await shot(cdp, S, path.join(outDir, 'menu-390.png'));
    await cdp.send('Target.closeTarget', { targetId });
  }

  // ---- Сценарий 2: тёмная кнопка, дневная тема, hover ----
  {
    const { S, targetId } = await session(cdp, 1100, 800);
    await goto(cdp, S, `${BASE}/index.html`);
    await ev(cdp, S, `localStorage.setItem('ungs_theme','day'); document.documentElement.setAttribute('data-theme','day'); true`);
    const btn = await ev(cdp, S, `(() => {
      const b = Array.from(document.querySelectorAll('.btn--dark')).find(x => x.textContent.includes('Подробнее'));
      b.scrollIntoView({block:'center'});
      const rc = b.getBoundingClientRect();
      return { x: Math.round(rc.left + rc.width / 2), y: Math.round(rc.top + rc.height / 2),
               before: getComputedStyle(b).backgroundColor };
    })()`);
    await cdp.send('Input.dispatchMouseEvent', {
      type: 'mouseMoved', x: btn.x, y: btn.y,
    }, S);
    await sleep(400); // transition .18s
    const after = await ev(cdp, S, `getComputedStyle(document.querySelector('.btn--dark')).backgroundColor`);
    console.log('\n=== Тёмная кнопка, дневная тема ===');
    console.log('фон до hover:   ' + btn.before);
    console.log('фон при hover:  ' + after);
    console.log('дневная тема: --pn-ln тёмно-серый rgb(36, 52, 64): ' + (after.includes('rgb(36, 52, 64)') ? 'да' : 'ПРОВЕРИТЬ: ' + after));
    await shot(cdp, S, path.join(outDir, 'dark-hover.png'));
    await cdp.send('Target.closeTarget', { targetId });
  }

  // ---- Сценарий 3: планшет 768x1024 (жалоба Ильи — iPad mini), ночная тема ----
  {
    const { S, targetId } = await session(cdp, 768, 1024);
    await goto(cdp, S, `${BASE}/index.html`);
    await ev(cdp, S, `document.documentElement.setAttribute('data-theme','night'); true`);
    const r = await ev(cdp, S, `(() => {
      document.getElementById('burger').click();
      const m = document.getElementById('mnav');
      const rc = m.getBoundingClientRect();
      return { open: m.classList.contains('open'), width: Math.round(rc.width),
               height: Math.round(rc.height), right: Math.round(window.innerWidth - rc.right),
               viewport: window.innerWidth + 'x' + window.innerHeight };
    })()`);
    console.log('\n=== Планшет 768x1024, ночь ===');
    console.log(JSON.stringify(r), '· карточка', (100 * r.height / 1024).toFixed(0) + '% экрана по высоте, ширина ' +
      r.width + ' из 768 (' + (100 * r.width / 768).toFixed(0) + '%)');
    await sleep(300);
    await shot(cdp, S, path.join(outDir, 'menu-768.png'));
    await cdp.send('Target.closeTarget', { targetId });
  }

  await cdp.send('Browser.close').catch(() => { });
  await sleep(500);
  edge.kill();
  console.log('\nСкрины: ' + outDir);
  process.exit(0);
}
main().catch(e => { console.error(e); process.exit(1); });
