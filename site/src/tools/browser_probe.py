#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Браузерный супертест: настоящие клики и скриншоты в Edge без окна (CDP).

Что делает:
  1. Открывает каждую страницу (из sitemap) в двух ширинах — 390 и 1280 —
     и проверяет: код ответа, горизонтальную прокрутку, ошибки в консоли,
     применённые шрифты, высоту шапки, сдвиг вёрстки (CLS).
  2. Переключает тему и проверяет, что выбор сохранился после перезагрузки.
  3. Настоящими кликами мышью проходит путь: «+» на прайсе → счётчик в шапке →
     страница корзины → калькулятор на странице заказа.
  4. Открывает мобильное меню бургером и закрывает Escape.
  5. Снимает скриншоты в src/tools/shots/.

Запуск:  python src/tools/browser_probe.py [базовый-адрес]
Отчёт:   src/tools/browser_report.txt

Зависимостей нет: минимальный клиент WebSocket на стандартной библиотеке.
Браузер — Edge (Chromium), путь можно задать переменной EDGE_PATH.
Ввод в формы заявок не отправляется: тест останавливается до отправки.
"""

from __future__ import annotations

import base64
import json
import os
import re
import socket
import struct
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

BASE = (sys.argv[1] if len(sys.argv) > 1 else "https://ungs-ural.ru").rstrip("/")
PORT = int(os.environ.get("CDP_PORT", "9333"))
HERE = Path(__file__).resolve().parent
SHOTS = HERE / "shots"
OUT = HERE / "browser_report.txt"
EDGE = os.environ.get("EDGE_PATH") or r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PROFILE = Path(os.environ.get("TEMP", "/tmp")) / "ungs-edge-probe"

log: list[str] = []


def w(line: str = "") -> None:
    log.append(line)
    print(line)


# ------------------------------------------------------------ минимальный WS
class WS:
    def __init__(self, url: str) -> None:
        m = re.match(r"ws://([^:/]+):(\d+)(/.*)", url)
        if not m:
            raise ValueError(f"плохой адрес: {url}")
        host, port, path = m.group(1), int(m.group(2)), m.group(3)
        self.sock = socket.create_connection((host, port), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (
            f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("соединение закрыто при рукопожатии")
            buf += chunk
        if b"101" not in buf.split(b"\r\n")[0]:
            raise ConnectionError(buf.decode(errors="replace")[:200])
        self.buf = buf.split(b"\r\n\r\n", 1)[1]
        self.msg_id = 0
        self.events: list[dict] = []

    def _recv_exact(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("соединение закрыто")
            self.buf += chunk
        data, self.buf = self.buf[:n], self.buf[n:]
        return data

    def _frame(self) -> tuple[int, bytes]:
        b0, b1 = self._recv_exact(2)
        opcode = b0 & 0x0F
        masked = b1 & 0x80
        length = b1 & 0x7F
        if length == 126:
            length = struct.unpack(">H", self._recv_exact(2))[0]
        elif length == 127:
            length = struct.unpack(">Q", self._recv_exact(8))[0]
        mask = self._recv_exact(4) if masked else b""
        payload = self._recv_exact(length) if length else b""
        if masked:
            payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
        return opcode, payload

    def send(self, text: str) -> None:
        data = text.encode()
        header = bytearray([0x81])
        n = len(data)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack(">H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", n)
        mask = os.urandom(4)
        header += mask
        self.sock.sendall(bytes(header) + bytes(c ^ mask[i % 4] for i, c in enumerate(data)))

    def recv_message(self) -> dict:
        while True:
            opcode, payload = self._frame()
            if opcode == 0x8:
                raise ConnectionError("сервер закрыл соединение")
            if opcode == 0x9:  # ping
                continue
            if opcode in (0x1, 0x2):
                return json.loads(payload.decode())

    def call(self, method: str, params: dict | None = None, timeout: float = 30) -> dict:
        self.msg_id += 1
        mid = self.msg_id
        self.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        started = time.time()
        while time.time() - started < timeout:
            msg = self.recv_message()
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
            if "method" in msg:
                self.events.append(msg)
        raise TimeoutError(method)


# ------------------------------------------------------------ запуск браузера
def start_browser() -> subprocess.Popen:
    free_port()
    PROFILE.mkdir(parents=True, exist_ok=True)
    global _browser
    proc = _browser = subprocess.Popen(
        [EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
         "--disable-extensions", "--hide-scrollbars", "--mute-audio",
         f"--user-data-dir={PROFILE}", f"--remote-debugging-port={PORT}", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for _ in range(60):
        time.sleep(0.5)
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list", timeout=2) as resp:
                targets = json.load(resp)
            pages = [t for t in targets if t.get("type") == "page"]
            if pages:
                return proc
        except Exception:  # noqa: BLE001
            continue
    raise RuntimeError("браузер не поднялся")


_browser: subprocess.Popen | None = None


def free_port() -> None:
    """Освободить порт отладки — и только его, не трогая остальные окна браузера.

    Раньше здесь был taskkill по имени процесса: он закрывал вообще все окна Edge,
    включая те, где человек работает. Теперь убиваем только тот процесс, который
    держит наш порт.
    """
    try:
        res = subprocess.run(["netstat", "-ano"], capture_output=True, text=True,
                             encoding="cp866", errors="replace")
        out = res.stdout or ""
    except (OSError, ValueError):
        out = ""
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[1].endswith(f":{PORT}") and parts[3] == "LISTENING":
            subprocess.run(["taskkill", "/F", "/T", "/PID", parts[4]], capture_output=True)
            time.sleep(0.5)


def kill_browser() -> None:
    """Закрыть только наш браузер (и его дочерние процессы)."""
    global _browser
    if _browser is not None and _browser.poll() is None:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(_browser.pid)], capture_output=True)
        time.sleep(0.3)
    _browser = None


def ws_for_page() -> str:
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list", timeout=5) as resp:
        targets = json.load(resp)
    pages = [t for t in targets if t.get("type") == "page"]
    if not pages:
        raise RuntimeError("нет открытой вкладки")
    return pages[0]["webSocketDebuggerUrl"]


# ------------------------------------------------------------ обёртки CDP
class Page:
    def __init__(self, ws: WS) -> None:
        self.ws = ws
        for domain in ("Page", "Runtime", "Log", "Network"):
            try:
                ws.call(f"{domain}.enable")
            except RuntimeError:
                pass

    def viewport(self, width: int, height: int, mobile: bool) -> None:
        self.ws.call("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height, "deviceScaleFactor": 1, "mobile": mobile,
        })

    def go(self, url: str, wait: float = 1.2) -> None:
        self.ws.events.clear()
        self.ws.call("Page.navigate", {"url": url})
        deadline = time.time() + 25
        while time.time() < deadline:
            try:
                state = self.eval("document.readyState")
            except Exception:  # noqa: BLE001
                state = None
            if state == "complete":
                break
            time.sleep(0.15)
        time.sleep(wait)
        errs = self.collect_errors(window=0.4)
        self.last_errors = errs

    def collect_errors(self, window: float = 0.3) -> list[str]:
        found: list[str] = []
        self.ws.sock.settimeout(0.25)
        deadline = time.time() + window
        while time.time() < deadline:
            try:
                msg = self.ws.recv_message()
            except (TimeoutError, socket.timeout, ConnectionError):
                break
            except Exception:  # noqa: BLE001
                break
            self.ws.events.append(msg)
        for ev in self.ws.events:
            method = ev.get("method")
            params = ev.get("params", {})
            if method == "Runtime.exceptionThrown":
                desc = params.get("exceptionDetails", {}).get("exception", {}).get("description") or \
                       params.get("exceptionDetails", {}).get("text", "")
                found.append(f"исключение: {str(desc).splitlines()[0][:160]}")
            elif method == "Log.entryAdded":
                entry = params.get("entry", {})
                if entry.get("level") == "error" and entry.get("source") != "network":
                    found.append(f"log: {entry.get('text', '')[:160]}")
            elif method == "Runtime.consoleAPICalled" and params.get("type") == "error":
                args = " ".join(str(a.get("value", a.get("description", ""))) for a in params.get("args", []))
                found.append(f"console.error: {args[:160]}")
            elif method == "Network.loadingFailed" and not params.get("canceled"):
                found.append(f"сеть: {params.get('errorText', '')} {params.get('type', '')}")
            elif method == "Network.responseReceived":
                resp = params.get("response", {})
                if int(resp.get("status", 200)) >= 400:
                    found.append(f"HTTP {resp.get('status')} {resp.get('url', '')[:120]}")
        self.ws.events.clear()
        self.ws.sock.settimeout(30)
        return sorted(set(found))

    def eval(self, expression: str, await_promise: bool = True):
        res = self.ws.call("Runtime.evaluate", {
            "expression": expression, "returnByValue": True, "awaitPromise": await_promise,
            "userGesture": True,
        })
        if res.get("exceptionDetails"):
            detail = res["exceptionDetails"].get("exception", {}).get("description", "ошибка JS")
            raise RuntimeError(str(detail).splitlines()[0][:200])
        return res.get("result", {}).get("value")

    def rect(self, selector: str):
        return self.eval(
            "(() => { const el = document.querySelector(%s); if (!el) return null;"
            " const r = el.getBoundingClientRect();"
            " return {x: r.x + r.width/2, y: r.y + r.height/2, w: r.width, h: r.height,"
            " top: r.top, vis: getComputedStyle(el).visibility, disp: getComputedStyle(el).display}; })()"
            % json.dumps(selector)
        )

    def click(self, selector: str, wait: float = 0.45) -> bool:
        box = self.rect(selector)
        if not box or box["w"] == 0 or box["h"] == 0:
            return False
        for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
            self.ws.call("Input.dispatchMouseEvent", {
                "type": kind, "x": box["x"], "y": box["y"],
                "button": "left", "clickCount": 1, "pointerType": "mouse",
            })
        time.sleep(wait)
        return True

    def key(self, key: str) -> None:
        base = {"key": key, "code": key, "windowsVirtualKeyCode": 27 if key == "Escape" else 0}
        for kind in ("keyDown", "keyUp"):
            self.ws.call("Input.dispatchKeyEvent", {**base, "type": kind})
        time.sleep(0.3)

    def type(self, selector: str, text_value: str) -> None:
        self.eval(
            "(() => { const el = document.querySelector(%s); if (!el) return;"
            " el.focus(); el.value = %s;"
            " el.dispatchEvent(new Event('input', {bubbles: true}));"
            " el.dispatchEvent(new Event('change', {bubbles: true})); })()"
            % (json.dumps(selector), json.dumps(text_value))
        )
        time.sleep(0.35)

    def shot(self, name: str, full: bool = False) -> Path:
        SHOTS.mkdir(parents=True, exist_ok=True)
        params = {"format": "png", "captureBeyondViewport": full}
        res = self.ws.call("Page.captureScreenshot", params, timeout=60)
        path = SHOTS / f"{name}.png"
        path.write_bytes(base64.b64decode(res["data"]))
        return path


CLS_HOOK = """
window.__cls = 0; window.__lcp = 0;
try {
  new PerformanceObserver((l) => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__cls += e.value; })
    .observe({type: 'layout-shift', buffered: true});
  new PerformanceObserver((l) => { const e = l.getEntries(); window.__lcp = e[e.length-1].startTime; })
    .observe({type: 'largest-contentful-paint', buffered: true});
} catch (e) {}
"""


def main() -> None:
    w(f"БРАУЗЕРНЫЙ ТЕСТ {BASE}   ({time.strftime('%d.%m.%Y %H:%M')})")
    w(f"браузер: {EDGE}")

    proc = start_browser()
    try:
        page = Page(WS(ws_for_page()))
        page.ws.call("Page.addScriptToEvaluateOnNewDocument", {"source": CLS_HOOK})
        page.ws.call("Page.bringToFront")

        # адреса страниц — из sitemap
        with urllib.request.urlopen(BASE + "/sitemap.xml", timeout=20) as resp:
            sm = resp.read().decode("utf-8", errors="replace")
        paths = [re.sub(r"^https?://[^/]+", "", u) or "/" for u in re.findall(r"<loc>([^<]+)</loc>", sm)]
        paths += ["/404.html"]
        paths = list(dict.fromkeys(paths))
        w(f"страниц к обходу: {len(paths)}")

        # ---------------------------------------------------- 1. обход страниц
        w("")
        w("1. ОБХОД СТРАНИЦ (390 и 1280 px)")
        w(f"{'адрес':30} {'ширина':>7} {'код':>4} {'overflow':>9} {'шапка':>6} {'CLS':>6}  ошибки")
        problems: list[str] = []
        for width, mobile in ((390, True), (1280, False)):
            page.viewport(width, 844 if mobile else 900, mobile)
            for path in paths:
                url = BASE + (path if path != "/" else "/")
                try:
                    page.go(url, wait=0.9)
                except Exception as exc:  # noqa: BLE001
                    w(f"{path:30} {width:>7}  --  {exc}")
                    problems.append(f"{path} @{width}: не открылась — {exc}")
                    continue
                try:
                    info = page.eval(
                        """(() => {
                          const de = document.documentElement;
                          const hdr = document.querySelector('.hdr, header.hdr, header');
                          const fonts = new Set();
                          document.querySelectorAll('h1,h2,p').forEach(el => {
                            if (el.textContent.trim()) fonts.add(getComputedStyle(el).fontFamily.split(',')[0].replace(/["']/g,''));
                          });
                          return {
                            overflow: Math.max(0, de.scrollWidth - de.clientWidth),
                            hdr: hdr ? Math.round(hdr.getBoundingClientRect().height) : null,
                            cls: Math.round((window.__cls || 0) * 1000) / 1000,
                            lcp: Math.round(window.__lcp || 0),
                            fonts: [...fonts],
                            h1: document.querySelectorAll('h1').length,
                            title: document.title.slice(0, 60),
                            theme: de.getAttribute('data-theme'),
                          };
                        })()"""
                    )
                except Exception as exc:  # noqa: BLE001
                    w(f"{path:30} {width:>7}  --  замер не удался: {exc}")
                    continue
                errs = getattr(page, "last_errors", [])
                flag = "!" if info["overflow"] > 0 else ""
                w(f"{path:30} {width:>7} {'ok':>4} {str(info['overflow']) + flag:>9} {str(info['hdr']):>6} "
                  f"{info['cls']:>6}  {len(errs)} {('| ' + '; '.join(errs[:2])) if errs else ''}")
                if info["overflow"] > 0:
                    problems.append(f"{path} @{width}: горизонтальная прокрутка на {info['overflow']} px")
                if errs:
                    problems.append(f"{path} @{width}: {errs[0]}")
                if info["hdr"] not in (None, 68):
                    problems.append(f"{path} @{width}: шапка {info['hdr']} px вместо 68")
                if info["cls"] > 0.01:
                    problems.append(f"{path} @{width}: CLS {info['cls']}")
                if info["h1"] != 1:
                    problems.append(f"{path} @{width}: H1 = {info['h1']}")
                if width == 1280:
                    fonts = ", ".join(info["fonts"])
                    if "PT Sans" not in fonts:
                        problems.append(f"{path}: шрифт не PT Sans ({fonts})")

        # ---------------------------------------------------- 2. сценарии
        w("")
        w("2. СЦЕНАРИИ")
        page.viewport(1280, 900, False)

        # тема
        page.go(BASE + "/", wait=0.8)
        theme_before = page.eval("document.documentElement.getAttribute('data-theme')")
        clicked = page.click("[data-theme-toggle]")
        theme_after = page.eval("document.documentElement.getAttribute('data-theme')")
        page.go(BASE + "/", wait=0.8)
        theme_reload = page.eval("document.documentElement.getAttribute('data-theme')")
        w(f"тема: была {theme_before} → клик {'да' if clicked else 'НЕТ'} → стало {theme_after} → после перезагрузки {theme_reload}"
          + ("  ок" if theme_after != theme_before and theme_reload == theme_after else "  ПРОБЛЕМА"))
        if not (clicked and theme_after != theme_before and theme_reload == theme_after):
            problems.append("переключение темы или её сохранение не работает")
        page.click("[data-theme-toggle]")
        page.go(BASE + "/", wait=0.6)

        # корзина: «+» на прайсе
        page.go(BASE + "/price.html", wait=1.0)
        added = page.click('button.add[data-add="П23"][data-steel="u2"]')
        counter = page.eval(
            "(() => { const el = document.querySelector('[data-cart-count]');"
            " return el ? {hidden: el.hasAttribute('hidden'), text: el.textContent.trim(),"
            " label: document.querySelector('[data-cart-link]').getAttribute('aria-label')} : null; })()"
        )
        w(f"корзина: клик по «+» {'да' if added else 'НЕТ'}, счётчик в шапке = {counter}")
        if not added or not counter or counter["hidden"] or counter["text"] in ("", "0"):
            problems.append(f"кнопка «+» или счётчик корзины не сработали: {counter}")

        page.go(BASE + "/order.html", wait=1.0)
        cart = page.eval(
            "(() => { const box = document.getElementById('cartBox');"
            " const rows = box ? box.querySelectorAll('tr, .cart-row, li').length : 0;"
            " return {rows, text: (box ? box.innerText : '').replace(/\\s+/g,' ').slice(0, 180),"
            " total: (() => { const m = (box ? box.innerText : '').match(/[\\d\\s]{3,}\\s*₽/); return m ? m[0].trim() : null; })()}; })()"
        )
        w(f"страница корзины: строк {cart['rows']}, сумма {(cart['total'] or 'не найдена')}")
        w(f"  состав: {cart['text'][:140]}")
        if not cart["rows"]:
            problems.append("в корзине нет добавленной позиции")
        page.shot("cart-1280")

        # калькулятор и итоги заявки на одной странице (SITE-97)
        page.go(BASE + "/order.html", wait=1.0)
        page.type("#cSize", "П23")
        page.type("#cQty", "50")
        calc = page.eval(
            "(() => ({hint: (document.getElementById('cHint') || {}).textContent,"
            " rows: [...document.querySelectorAll('#cartBox .out__row')].map(r => r.innerText.replace(/\s+/g,' ')),"
            " total: (document.querySelector('#cartBox .out__total') || {}).textContent}))()"
        )
        w(f"калькулятор: подсказка «{calc['hint']}»")
        w(f"итоги заявки: {calc['rows']}")
        w(f"итого: {calc['total']}")
        if not calc["hint"] or "₽" not in calc["hint"]:
            problems.append(f"калькулятор не показал цену: {calc}")
        if not calc["total"] or "₽" not in calc["total"]:
            problems.append(f"итог заявки не посчитан: {calc}")
        page.shot("order-1280")

        # ---------------------------------------------------- 3. мобильное меню
        w("")
        w("3. МОБИЛЬНОЕ МЕНЮ (390 px)")
        page.viewport(390, 844, True)
        page.go(BASE + "/", wait=0.9)
        def menu_state() -> dict:
            return page.eval(
                "(() => { const m = document.getElementById('mnav');"
                " if (!m) return {нет: 'элемента #mnav нет'}; const r = m.getBoundingClientRect();"
                " return {open: m.classList.contains('open'), w: Math.round(r.width), h: Math.round(r.height),"
                " top: Math.round(r.top), vis: getComputedStyle(m).visibility,"
                " links: m.querySelectorAll('a').length,"
                " expanded: document.getElementById('burger').getAttribute('aria-expanded')}; })()"
            )

        before = menu_state()
        opened = page.click("#burger", wait=0.6)
        menu = menu_state()
        w(f"бургер: до клика {before}, клик {'да' if opened else 'НЕТ'}, после {menu}")
        page.shot("menu-390")
        page.key("Escape")
        closed = menu_state()
        w(f"после Escape: {closed}")
        if not opened or not menu.get("open") or menu.get("h", 0) == 0:
            problems.append(f"мобильное меню не открывается кликом по бургеру: {menu}")
        if closed.get("open"):
            problems.append(f"мобильное меню не закрывается по Escape: {closed}")
        if menu.get("expanded") != "true":
            problems.append(f"aria-expanded у бургера не стал true: {menu}")

        # клик мимо меню должен закрывать
        page.click("#burger", wait=0.5)
        page.click("main, .hero, h1", wait=0.5)
        away = menu_state()
        w(f"после клика мимо меню: {away}")
        if away.get("open"):
            problems.append(f"меню не закрывается кликом мимо: {away}")

        # ---------------------------------------------------- 4. скриншоты
        w("")
        w("4. СКРИНШОТЫ")
        shots = []
        for width, mobile in ((390, True), (1280, False)):
            page.viewport(width, 844 if mobile else 900, mobile)
            for path in ("/", "/price.html", "/order.html"):
                page.go(BASE + path, wait=0.9)
                name = f"{path.strip('/').replace('.html', '') or 'index'}-{width}"
                shots.append(page.shot(name, full=(path == "/")))
        for s in shots:
            w(f"  {s.relative_to(HERE)}")

        # ---------------------------------------------------- итог
        w("")
        w("ИТОГ")
        if problems:
            w(f"Замечаний: {len(problems)}")
            seen = set()
            for p in problems:
                if p in seen:
                    continue
                seen.add(p)
                w(f"  - {p}")
        else:
            w("Замечаний нет.")
    finally:
        kill_browser()
        OUT.write_text("\n".join(log) + "\n", encoding="utf-8")
        print(f"\nОтчёт: {OUT}")


if __name__ == "__main__":
    main()
