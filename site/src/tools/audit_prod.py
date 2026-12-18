#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Супертест прода: обход всех страниц и проверка того, что видит посетитель,
поисковик и злоумышленник.

Что проверяет:
  1. Коды ответа и время ответа для всех страниц из sitemap + служебных адресов.
  2. Метаданные: title, description, canonical, H1, lang, viewport, robots, OG.
  3. JSON-LD: разбирается ли и какие типы объявлены.
  4. Внутренние ссылки: все ли отдают 200 (без повторов).
  5. Статика: ответ, вес, сжатие, кэш, тип содержимого.
  6. Безопасность: закрыты ли src/, config.php, leads/, data/, .git, .env, админка.
  7. Редиректы: http→https, www→без-www, /index.html, без .html, слэш в конце.
  8. 404: своя страница, код 404, noindex.
  9. Форма: отвечает ли send.php на пустой запрос и на ловушку (без создания заявки).
 10. Заголовки безопасности: HSTS, nosniff, frame-options, referrer-policy, CSP.

Запуск:  python src/tools/audit_prod.py [базовый-адрес]
Отчёт:   src/tools/audit_report.txt (текст для чтения)

Только стандартная библиотека. Ничего не меняет на сервере: POST-запросы
к форме используют ловушку и пустое тело, заявки не создаются.
"""

from __future__ import annotations

import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = (sys.argv[1] if len(sys.argv) > 1 else "https://ungs-ural.ru").rstrip("/")
HOST = urllib.parse.urlparse(BASE).netloc
OUT = Path(__file__).resolve().parent / "audit_report.txt"

CTX = ssl.create_default_context()
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 UNGS-audit/1.0"

lines: list[str] = []


def w(text: str = "") -> None:
    lines.append(text)
    print(text)


def head(text: str) -> None:
    w("")
    w("=" * 78)
    w(text)
    w("=" * 78)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: A002
        return None


opener_follow = urllib.request.build_opener()
opener_raw = urllib.request.build_opener(NoRedirect)


def fetch(url: str, method: str = "GET", data: bytes | None = None, follow: bool = True,
          headers: dict[str, str] | None = None, timeout: int = 25):
    """Возвращает (код, заголовки, тело, время_ответа, финальный_адрес)."""
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("User-Agent", UA)
    req.add_header("Accept-Encoding", "gzip, deflate")
    req.add_header("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    opener = opener_follow if follow else opener_raw
    started = time.perf_counter()
    try:
        with opener.open(req, timeout=timeout) as resp:
            body = resp.read()
            elapsed = time.perf_counter() - started
            return resp.status, dict(resp.headers), body, elapsed, resp.geturl()
    except urllib.error.HTTPError as exc:
        body = exc.read() if exc.fp else b""
        elapsed = time.perf_counter() - started
        return exc.code, dict(exc.headers or {}), body, elapsed, getattr(exc, "url", url) or url
    except Exception as exc:  # noqa: BLE001
        elapsed = time.perf_counter() - started
        return 0, {"X-Error": f"{type(exc).__name__}: {exc}"}, b"", elapsed, url


def decode(code: int, hdrs: dict[str, str], body: bytes) -> str:
    enc = (hdrs.get("Content-Encoding") or "").lower()
    if "gzip" in enc:
        import gzip
        try:
            body = gzip.decompress(body)
        except OSError:
            pass
    elif "br" in enc:
        try:
            import brotli  # type: ignore
            body = brotli.decompress(body)
        except Exception:  # noqa: BLE001
            pass
    charset = "utf-8"
    ctype = hdrs.get("Content-Type") or ""
    m = re.search(r"charset=([\w-]+)", ctype, re.I)
    if m:
        charset = m.group(1)
    try:
        return body.decode(charset, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def text_of(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|svg)\b.*?</\1>", " ", html)
    html = re.sub(r"(?s)<!--.*?-->", " ", html)
    return re.sub(r"\s+", " ", re.sub(r"(?s)<[^>]+>", " ", html)).strip()


def tag_attr(html: str, pattern: str) -> str | None:
    m = re.search(pattern, html, re.I | re.S)
    if not m:
        return None
    return re.sub(r"\s+", " ", m.group(1)).strip()


def length_range(value: str | None, lo: int, hi: int) -> str:
    if value is None:
        return "нет"
    n = len(value)
    if n < lo:
        return f"{n} симв. — коротко"
    if n > hi:
        return f"{n} симв. — длинно"
    return f"{n} симв."


# ---------------------------------------------------------------- сбор адресов
head(f"СУПЕРТЕСТ {BASE}   ({time.strftime('%d.%m.%Y %H:%M')})")

code, hdrs, body, _, _ = fetch(BASE + "/sitemap.xml")
sitemap_xml = decode(code, hdrs, body) if code == 200 else ""
sm_urls = re.findall(r"<loc>([^<]+)</loc>", sitemap_xml)
w(f"sitemap.xml: код {code}, адресов {len(sm_urls)}")

extra = ["/404.html", "/prokladki-p.html", "/index.html"]
pages = list(dict.fromkeys(sm_urls + [BASE + p for p in extra]))
paths = [urllib.parse.urlparse(u).path for u in pages]

# ---------------------------------------------------------------- 1. страницы
head("1. СТРАНИЦЫ: код, время, вес, заголовки страницы")
page_data: dict[str, dict] = {}


def scan_page(url: str) -> dict:
    code, hdrs, body, elapsed, final = fetch(url)
    html = decode(code, hdrs, body)
    path = urllib.parse.urlparse(url).path or "/"
    title = tag_attr(html, r"<title[^>]*>(.*?)</title>")
    desc = tag_attr(html, r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']')
    canon = tag_attr(html, r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\'](.*?)["\']')
    robots = tag_attr(html, r'<meta[^>]+name=["\']robots["\'][^>]+content=["\'](.*?)["\']')
    lang = tag_attr(html, r"<html[^>]+lang=[\"'](.*?)[\"']")
    viewport = tag_attr(html, r'<meta[^>]+name=["\']viewport["\'][^>]+content=["\'](.*?)["\']')
    og = dict(re.findall(r'<meta[^>]+property=["\'](og:[^"\']+)["\'][^>]+content=["\'](.*?)["\']', html))
    h1s = re.findall(r"(?is)<h1[^>]*>(.*?)</h1>", html)
    h1_texts = [text_of(h) for h in h1s]
    ld_raw = re.findall(r'(?is)<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html)
    ld_types: list[str] = []
    ld_errors: list[str] = []
    for chunk in ld_raw:
        try:
            obj = json.loads(chunk.strip())
        except json.JSONDecodeError as exc:
            ld_errors.append(f"{exc.msg} (поз. {exc.pos})")
            continue
        for item in (obj if isinstance(obj, list) else [obj]):
            if isinstance(item, dict):
                t = item.get("@type")
                ld_types.append(str(t))
                if "@graph" in item:
                    for sub in item["@graph"]:
                        if isinstance(sub, dict):
                            ld_types.append(str(sub.get("@type")))
    http_links = len(re.findall(r'(?:href|src)=["\']http://', html))
    imgs = re.findall(r"<img\b[^>]*>", html, re.I)
    no_alt = [i for i in imgs if not re.search(r'\balt=', i, re.I)]
    phone_links = len(re.findall(r'href=["\']tel:', html))
    return {
        "url": url, "path": path, "code": code, "elapsed": elapsed, "final": final,
        "bytes": len(body), "html": html, "title": title, "desc": desc, "canon": canon,
        "robots": robots, "lang": lang, "viewport": viewport, "og": og,
        "h1": h1_texts, "ld_types": ld_types, "ld_errors": ld_errors,
        "http_links": http_links, "imgs": len(imgs), "no_alt": len(no_alt),
        "tel": phone_links, "hdrs": hdrs,
        "text_len": len(text_of(html)),
    }


with ThreadPoolExecutor(max_workers=8) as pool:
    for item in pool.map(scan_page, pages):
        page_data[item["path"]] = item

w(f"{'адрес':34} {'код':>4} {'сек':>6} {'КБ':>7} {'текст':>6}  H1")
for path in [urllib.parse.urlparse(u).path for u in pages]:
    d = page_data[path]
    w(f"{path:34} {d['code']:>4} {d['elapsed']:>6.2f} {d['bytes']/1024:>7.1f} {d['text_len']:>6}  {len(d['h1'])}")

bad = [d for d in page_data.values() if d["code"] != 200]
w("")
w("НЕ 200: " + (", ".join(f"{d['path']}({d['code']})" for d in bad) if bad else "нет"))

# ---------------------------------------------------------------- 2. метаданные
head("2. МЕТАДАННЫЕ")
w(f"{'адрес':34} {'title':>18} {'description':>20}  прочее")
titles: dict[str, list[str]] = {}
descs: dict[str, list[str]] = {}
for path in [urllib.parse.urlparse(u).path for u in pages]:
    d = page_data[path]
    titles.setdefault((d["title"] or "").strip(), []).append(path)
    descs.setdefault((d["desc"] or "").strip(), []).append(path)
    notes = []
    if len(d["h1"]) != 1:
        notes.append(f"H1={len(d['h1'])}")
    if d["h1"] and d["title"] and d["h1"][0].lower() == d["title"].lower():
        notes.append("H1=title")
    if not d["canon"]:
        notes.append("нет canonical")
    elif not d["canon"].startswith("https://"):
        notes.append(f"canonical={d['canon']}")
    elif urllib.parse.urlparse(d["canon"]).path not in (path, "/" if path == "/index.html" else path):
        notes.append(f"canonical≠{urllib.parse.urlparse(d['canon']).path}")
    if (d["lang"] or "")[:2] != "ru":
        notes.append(f"lang={d['lang']}")
    if not d["viewport"]:
        notes.append("нет viewport")
    if d["robots"]:
        notes.append(f"robots={d['robots']}")
    if d["http_links"]:
        notes.append(f"http-ссылок {d['http_links']}")
    if d["no_alt"]:
        notes.append(f"img без alt {d['no_alt']}")
    if d["ld_errors"]:
        notes.append("JSON-LD ошибка: " + "; ".join(d["ld_errors"]))
    w(f"{path:34} {length_range(d['title'], 30, 70):>18} {length_range(d['desc'], 70, 180):>20}  {', '.join(notes) or 'ок'}")

w("")
for key, where in ((titles, "title"), (descs, "description")):
    dupes = {tag: paths for tag, paths in key.items() if len(paths) > 1 and tag}
    if dupes:
        w(f"Повторы {where}:")
        for val, where_list in dupes.items():
            w(f"  «{val[:70]}» → {', '.join(where_list)}")
    else:
        w(f"Повторов {where} нет.")

# ---------------------------------------------------------------- 3. JSON-LD
head("3. JSON-LD")
for path in sorted(page_data):
    d = page_data[path]
    if d["ld_types"] or d["ld_errors"]:
        w(f"{path:34} {', '.join(d['ld_types'])}  {'ОШИБКИ: ' + '; '.join(d['ld_errors']) if d['ld_errors'] else ''}")
    else:
        w(f"{path:34} — нет разметки")

og_missing = [p for p, d in page_data.items() if not d["og"].get("og:image") or not d["og"].get("og:title")]
w("")
w("OG без картинки/заголовка: " + (", ".join(sorted(og_missing)) if og_missing else "нет"))
og_images = sorted({d["og"]["og:image"] for d in page_data.values() if d["og"].get("og:image")})
for img in og_images:
    u = img if img.startswith("http") else BASE + "/" + img.lstrip("/")
    c, h, b, _, _ = fetch(u)
    w(f"  og:image {u} → {c}, {len(b)/1024:.0f} КБ, {h.get('Content-Type')}")

# ---------------------------------------------------------------- 4. ссылки
head("4. ВНУТРЕННИЕ ССЫЛКИ")
links: dict[str, set[str]] = {}
for path, d in page_data.items():
    for href in re.findall(r'href=["\']([^"\']+)["\']', d["html"]):
        if href.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
            continue
        absolute = urllib.parse.urljoin(BASE + path, href)
        parsed = urllib.parse.urlparse(absolute)
        if parsed.netloc != HOST:
            continue
        target = parsed.path or "/"
        links.setdefault(target, set()).add(path)
w(f"Уникальных внутренних адресов: {len(links)}")


def check_link(target: str) -> tuple[str, int, str]:
    url = BASE + urllib.parse.quote(target)
    code, hdrs, body, _, final = fetch(url, follow=False)
    loc = hdrs.get("Location") or ""
    return target, code, loc


bad_links = []
with ThreadPoolExecutor(max_workers=8) as pool:
    for target, code, loc in pool.map(check_link, sorted(links)):
        if code not in (200, 301, 302, 304) or (code in (301, 302) and not loc):
            bad_links.append((target, code, loc))
if bad_links:
    for target, code, loc in bad_links:
        w(f"  БИТАЯ {code:>4} {target}  (со страниц: {', '.join(sorted(links[target]))})")
else:
    w("  битых ссылок нет")

# ---------------------------------------------------------------- 5. статика
head("5. СТАТИКА: вес, сжатие, кэш")
assets: set[str] = set()
for path, d in page_data.items():
    for ref in re.findall(r'(?:href|src)=["\']([^"\']+\.(?:css|js|ico|png|jpg|jpeg|webp|avif|svg|woff2?))', d["html"], re.I):
        absolute = urllib.parse.urljoin(BASE + path, ref)
        parsed = urllib.parse.urlparse(absolute)
        if parsed.netloc == HOST:
            assets.add(parsed.path)
for ref in re.findall(r'url\(["\']?([^"\')]+\.(?:woff2?|png|svg|jpg))', "".join(d["html"] for d in page_data.values()), re.I):
    if ref.startswith(("data:", "http")):
        continue

w(f"{'файл':46} {'код':>4} {'КБ':>7} {'gzip/br':>8}  cache-control")
assets_extra = ["/favicon.ico", "/apple-touch-icon.png", "/robots.txt"]
for target in sorted(assets | set(assets_extra)):
    url = BASE + urllib.parse.quote(target)
    c, h, b, _, _ = fetch(url)
    comp = (h.get("Content-Encoding") or "—").lower()
    w(f"{target:46} {c:>4} {len(b)/1024:>7.1f} {comp:>8}  {h.get('Cache-Control') or '—'}")
    if c != 200:
        w(f"    !!! статика не отдаётся")

# ---------------------------------------------------------------- 6. закрытые пути
head("6. ЧТО ДОЛЖНО БЫТЬ ЗАКРЫТО")
probes = [
    "/src/build.py", "/src/pages/index.html", "/config.php", "/config.example.php",
    "/leads/", "/leads/2026-12-16.txt", "/data/stock.json", "/data/",
    "/data/backups/", "/.git/config", "/.gitignore", "/.env", "/.htaccess",
    "/admin.php", "/send.php", "/dist.zip", "/dist/", "/assets/", "/src/",
    "/site.sql", "/composer.json", "/package.json", "/README.md", "/docs/",
]
w(f"{'путь':30} {'код':>4}  вердикт")
for p in probes:
    c, h, b, _, _ = fetch(BASE + p, follow=False)
    if p == "/send.php":
        verdict = "норма (405 для GET)" if c == 405 else f"ПРОВЕРИТЬ: {c}"
    elif p == "/admin.php":
        # 200 у админки — это нормально, если показывается вход. Опасны два случая:
        # открытая первичная настройка (её может пройти любой) и таблица без входа.
        body_text = decode(c, h, b)
        if c in (403, 404):
            verdict = "закрыто"
        elif "Первый запуск" in body_text:
            verdict = "!!! ОТКРЫТА первичная настройка"
        elif "Вход" in body_text or "Пароль" in body_text:
            verdict = "норма (форма входа, noindex)"
        else:
            verdict = "!!! таблица без входа — проверить"
    elif p == "/data/stock.json":
        verdict = "норма, публичный прайс-файл" if c == 200 else f"{c} (закрыт)"
    elif c in (403, 404, 410, 451):
        verdict = "закрыто"
    elif c in (301, 302):
        verdict = f"редирект → {h.get('Location')}"
    else:
        verdict = "!!! ОТКРЫТО"
    w(f"{p:30} {c:>4}  {verdict}")

# ---------------------------------------------------------------- 7. редиректы
head("7. РЕДИРЕКТЫ И АДРЕСА")
varianty = [
    "http://" + HOST + "/",
    "http://www." + HOST + "/",
    "https://www." + HOST + "/",
    BASE + "/index.html",
    BASE + "/price.html",
    BASE + "/prokladki-p",
    BASE + "/price",
    BASE + "/?utm_source=test",
    "http://" + HOST + "/price.html",
]
w(f"{'запрос':50} {'код':>4}  →")
for v in varianty:
    c, h, b, _, _ = fetch(v, follow=False)
    w(f"{v:50} {c:>4}  {h.get('Location') or ''}")

# ---------------------------------------------------------------- 8. 404
head("8. СТРАНИЦА 404")
for p in ["/net-takoy-stranicy-123", "/prokladka-p99.html", "/price.htm"]:
    c, h, b, _, _ = fetch(BASE + p)
    html = decode(c, h, b)
    title = tag_attr(html, r"<title[^>]*>(.*?)</title>") or ""
    robots = tag_attr(html, r'<meta[^>]+name=["\']robots["\'][^>]+content=["\'](.*?)["\']') or "—"
    w(f"{p:32} код {c}, title «{title[:50]}», robots={robots}, {len(b)/1024:.1f} КБ")

# ---------------------------------------------------------------- 9. форма
head("9. ФОРМА send.php (без создания заявки)")
c, h, b, el, _ = fetch(BASE + "/send.php", method="GET")
w(f"GET → {c} {decode(c, h, b)[:120]}")
c, h, b, el, _ = fetch(BASE + "/send.php", method="POST", data=b"")
w(f"POST пустой → {c} {decode(c, h, b)[:160]}")
trap = json.dumps({"website": "spam", "name": "тест", "phone": "+70000000000"}).encode()
c, h, b, el, _ = fetch(BASE + "/send.php", method="POST", data=trap,
                       headers={"Content-Type": "application/json"})
w(f"POST ловушка для ботов → {c} {decode(c, h, b)[:160]} (заявка не должна сохраниться)")
bad_json = b"{not json"
c, h, b, el, _ = fetch(BASE + "/send.php", method="POST", data=bad_json,
                       headers={"Content-Type": "application/json"})
w(f"POST мусор → {c} {decode(c, h, b)[:160]}")

# ---------------------------------------------------------------- 10. заголовки
head("10. ЗАГОЛОВКИ ОТВЕТА")
c, h, b, el, _ = fetch(BASE + "/")
for key in sorted(h):
    w(f"  {key}: {h[key]}")
w("")
required = ["Strict-Transport-Security", "X-Content-Type-Options", "X-Frame-Options",
            "Referrer-Policy", "Content-Security-Policy", "Permissions-Policy"]
for key in required:
    w(f"  {key:32} {'есть' if key in h else 'НЕТ'}")

# ---------------------------------------------------------------- 11. фид
head("11. YML-ФИД ДЛЯ ЯНДЕКС.БИЗНЕСА")
feed_url = BASE + "/feed-ungs.yml"
c, h, b, el, _ = fetch(feed_url)
w(f"адрес {feed_url} → код {c}, тип {h.get('Content-Type')}, {len(b) / 1024:.1f} КБ")
feed_offers = 0
feed_ok = False
if c == 200:
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(decode(c, h, b))   # тело приходит в gzip
        feed_ok = True
        shop = root.find("./shop")
        offers = shop.findall("./offers/offer") if shop is not None else []
        cats = shop.findall("./categories/category") if shop is not None else []
        feed_offers = len(offers)
        w(f"  XML разобран: категорий {len(cats)}, предложений {len(offers)}")
        bad_fields = []
        for o in offers:
            for f in ("name", "price", "currencyId", "categoryId", "url", "description"):
                if not (o.findtext(f) or "").strip():
                    bad_fields.append(f"{o.get('id')}: пустое {f}")
            try:
                if float(o.findtext("price") or 0) <= 0:
                    bad_fields.append(f"{o.get('id')}: цена не больше нуля")
            except ValueError:
                bad_fields.append(f"{o.get('id')}: цена не число")
        ids = [o.get("id") for o in offers]
        if len(ids) != len(set(ids)):
            bad_fields.append("повторы id")
        w(f"  обязательные поля: {'ок' if not bad_fields else 'ОШИБКИ: ' + '; '.join(bad_fields[:5])}")
        # сверка с опубликованным stock.json — цены и наличие
        cc, hh, bb, _, _ = fetch(BASE + "/data/stock.json")
        if cc == 200:
            stock = json.loads(decode(cc, hh, bb)).get("items", {})
            steel = {"У2": "u2", "К1": "k1", "К3": "k3"}
            mismatch = 0
            for o in offers:
                oid = o.get("id") or ""
                code, _, mark = oid.rpartition("-")
                src = stock.get(f"{code}|{steel.get(mark, '')}")
                if not src or int(float(src.get("price") or 0)) != int(float(o.findtext("price") or 0)):
                    mismatch += 1
            w(f"  сверка с stock.json: расхождений {mismatch}, позиций в файле {len(stock)}")
            if len(stock) != feed_offers:
                w(f"  ВНИМАНИЕ: в фиде {feed_offers} предложений, в stock.json {len(stock)}")
    except ET.ParseError as exc:
        w(f"  XML НЕ РАЗБИРАЕТСЯ: {exc}")
else:
    w("  ФИД НЕ ОТДАЁТСЯ")

# ---------------------------------------------------------------- итог
head("ИТОГ")
ok_pages = sum(1 for d in page_data.values() if d["code"] == 200)
w(f"Страниц проверено: {len(page_data)}, отдали 200: {ok_pages}")
w(f"Битых ссылок: {len(bad_links)}")
w(f"Страниц с ошибками JSON-LD: {sum(1 for d in page_data.values() if d['ld_errors'])}")
w(f"YML-фид: {'ок' if feed_ok and feed_offers else 'ПРОБЛЕМА'} ({feed_offers} предложений)")
w(f"Отчёт сохранён: {OUT}")

OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")

