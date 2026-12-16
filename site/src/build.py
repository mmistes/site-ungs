#!/usr/bin/env python3
"""Сборка сайта УНГС.

Что делает: берёт страницы из src/pages/, подставляет их в src/templates/base.html,
добавляет шапку и подвал, пишет готовый HTML в корень сайта. Заодно собирает
sitemap.xml и robots.txt из тех же данных.

Запуск (из папки site/):
    python src/build.py

Правила:
  · Правим src/pages/*.html, src/templates/*.html и src/data/*.json — не готовый HTML:
    он перезаписывается при каждой сборке.
  · Данные страницы лежат в её первой строке, в блоке <!--PAGE {...} -->.
  · Внешних зависимостей нет — только стандартная библиотека Python.
"""

import json
import re
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent        # site/src
SITE = SRC.parent                            # site
PAGES = SRC / "pages"
TPL = SRC / "templates"
DATA = SRC / "data"

FRONT_MATTER = re.compile(r"^<!--PAGE\s*(\{.*?\})\s*-->\s*", re.S)
PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


def fail(msg: str) -> None:
    print(f"  ОШИБКА: {msg}", file=sys.stderr)
    sys.exit(1)


def read(path: Path) -> str:
    if not path.exists():
        fail(f"нет файла {path}")
    return path.read_text(encoding="utf-8")


def render(template: str, values: dict, where: str) -> str:
    """Подставляет {{ключи}}. Неизвестный ключ — ошибка, а не пустая строка:
    иначе опечатка в шаблоне тихо превращается в дырку на странице."""
    missing = sorted({k for k in PLACEHOLDER.findall(template) if k not in values})
    if missing:
        fail(f"{where}: неизвестные подстановки {', '.join(missing)}")
    return PLACEHOLDER.sub(lambda m: str(values[m.group(1)]), template)



# ------------------------------------------------------------------ JSON-LD
STEEL_LABEL = {"У2": ("У2", "Сталь 20"), "К1": ("К1", "12Х18Н9Т")}
GOST = "ГОСТ 28919-91"


def _products(body: str, site: dict, meta: dict) -> list[dict]:
    """Product-элементы из строк таблицы: обозначение, исполнение, цена, наличие."""
    domain = site["domain"].rstrip("/")
    out = []
    for m in re.finditer(r'<tr data-code="([^"]+)"(?![^>]*data-cta)[^>]*>(.*?)</tr>', body, re.S):
        code, row = m.group(1), m.group(2)
        steel_m = re.search(r'<span class="steel">(У2|К1)</span>', row)
        steel = steel_m.group(1) if steel_m else "У2"
        price_m = re.search(r'<b>(\d+) ₽</b>', row)
        if not price_m:
            continue                      # без цены в разметку не отдаём
        price = int(price_m.group(1))
        in_stock = 'tag--in' in row
        label, material = STEEL_LABEL.get(steel, (steel, ""))
        urlize = f"order.html?size={code}" + ("&steel=k1" if steel == "К1" else "")
        out.append({
            "@type": "Product",
            "name": f"Прокладка {code} ({label}) по {GOST}",
            "sku": f"{code}-{label}",
            "material": material,
            "brand": {"@type": "Brand", "name": "УНГС"},
            "offers": {
                "@type": "Offer",
                "price": str(price),
                "priceCurrency": "RUB",
                "availability": "https://schema.org/InStock" if in_stock else "https://schema.org/PreOrder",
                "url": f"{domain}/{urlize}",
            },
        })
    return out


def _breadcrumbs(body: str, site: dict, meta: dict) -> dict | None:
    """Крошки из навигации страницы: Главная → Прайс-лист → страница."""
    domain = site["domain"].rstrip("/")
    nav = re.search(r'<nav class="note crumb">(.*?)</nav>', body, re.S)
    if not nav:
        return None
    items, pos = [], 1
    for href, text in re.findall(r'<a href="([^"]+)">([^<]+)</a>', nav.group(1)):
        items.append({"@type": "ListItem", "position": pos,
                      "name": text.strip(),
                      "item": f"{domain}/{href.lstrip('/')}"})
        pos += 1
    tail = re.sub(r"<[^>]+>", "", re.sub(r'<a [^>]*>[^<]*</a>', "", nav.group(1)))
    tail = tail.strip(" /").strip()
    if tail:
        items.append({"@type": "ListItem", "position": pos, "name": tail,
                      "item": f"{domain}{meta['path']}"})
    if len(items) < 2:
        return None
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items}


def build_metrika(counter: object) -> str:
    """Счётчик Яндекс.Метрики. Пустой номер — ничего не вставляем.

    Вебвизор выключен: он записывает действия посетителя, а у нас политика ПДн
    и минимальный вес страницы. Клик-карта и внешние ссылки — включены.
    window.UNG_METRIKA нужен, чтобы страничный скрипт мог отправлять цель «заявка».
    """
    cid = str(counter or "").strip()
    if not cid.isdigit():
        return ""
    return f"""<script>
window.UNG_METRIKA={cid};
(function(m,e,t,r,i,k,a){{m[i]=m[i]||function(){{(m[i].a=m[i].a||[]).push(arguments)}};
m[i].l=1*new Date();
for (var j = 0; j < document.scripts.length; j++) {{if (document.scripts[j].src === r) {{ return; }}}}
k=e.createElement(t),a=e.getElementsByTagName(t)[0],k.async=1,k.src=r,a.parentNode.insertBefore(k,a)}})
(window, document, "script", "https://mc.yandex.ru/metrika/tag.js", "ym");
ym({cid}, "init", {{clickmap:true, trackLinks:true, accurateTrackBounce:true, webvisor:false}});
</script>
<noscript><div><img src="https://mc.yandex.ru/watch/{cid}" style="position:absolute; left:-9999px;" alt=""></div></noscript>
"""


def build_jsonld(meta: dict, body: str, site: dict) -> str:
    domain = site["domain"].rstrip("/")
    blocks = []

    if meta["slug"] == "index.html":
        blocks.append({
            "@context": "https://schema.org",
            "@type": "Organization",
            "name": site["legal"],
            "url": domain + "/",
            "telephone": site["phone_href"],
            "email": site["email"],
            "address": {
                "@type": "PostalAddress",
                "streetAddress": "ул. Барбюса, 269, 1а",
                "addressLocality": "Челябинск",
                "postalCode": site["addr_office"].split(",")[0],
                "addressCountry": "RU",
            },
            "description": "Токарное изготовление прокладок П и БХ по ГОСТ 28919-91.",
        })

    products = _products(body, site, meta)
    if products:
        blocks.append({
            "@context": "https://schema.org",
            "@type": "ItemList",
            "name": meta["title"],
            "numberOfItems": len(products),
            "itemListElement": [
                {"@type": "ListItem", "position": i + 1, "item": p}
                for i, p in enumerate(products)
            ],
        })

    crumbs = _breadcrumbs(body, site, meta)
    if crumbs:
        blocks.append(crumbs)

    if not blocks:
        return ""
    out = []
    for b in blocks:
        payload = json.dumps(b, ensure_ascii=False, separators=(",", ":"))
        payload = payload.replace("</", "<\/")   # безопасность: не закрыть <script> раньше времени
        out.append(f'<script type="application/ld+json">{payload}</script>')
    return chr(10).join(out) + chr(10)


def load_pages() -> list[tuple[dict, str, str]]:
    pages = []
    for path in sorted(PAGES.glob("*.html")):
        raw = read(path)
        match = FRONT_MATTER.match(raw)
        if not match:
            fail(f"src/pages/{path.name}: нет блока <!--PAGE {{...}} --> в первой строке")
        try:
            meta = json.loads(match.group(1))
        except json.JSONDecodeError as exc:
            fail(f"src/pages/{path.name}: некорректный JSON в блоке PAGE — {exc}")
        body = raw[match.end():].strip("\n")
        if not body:
            fail(f"src/pages/{path.name}: пустое содержимое страницы")
        # Свой скрипт страницы отделён маркером: попадёт после site.js, а не внутри контента
        page_script = ""
        if "<!--SCRIPT-->" in body:
            body, page_script = body.split("<!--SCRIPT-->", 1)
            body, page_script = body.strip("\n"), page_script.strip("\n")
        pages.append((meta, body, page_script))
    if not pages:
        fail("в src/pages/ нет ни одной страницы")
    pages.sort(key=lambda p: p[0].get("order", 99))
    return pages


def build_sitemap(pages: list[tuple[dict, str, str]], domain: str) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for meta, _body, _script in pages:
        if not meta.get("sitemap"):
            continue
        lines.append(
            f'  <url><loc>{domain}{meta["path"]}</loc>'
            f'<priority>{meta["sitemap"]["priority"]}</priority>'
            f'<changefreq>{meta["sitemap"]["changefreq"]}</changefreq></url>'
        )
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def main() -> None:
    site = json.loads(read(DATA / "site.json"))
    domain = site["domain"].rstrip("/")

    base = read(TPL / "base.html")
    header_tpl = read(TPL / "header.html").rstrip("\n")
    footer_tpl = read(TPL / "footer.html").rstrip("\n")

    header = render(header_tpl, site, "templates/header.html")
    footer = render(footer_tpl, site, "templates/footer.html")

    pages = load_pages()
    written = []
    for meta, body, page_script in pages:
        for key in ("slug", "path", "title", "description"):
            if key not in meta:
                fail(f"странице {meta.get('slug', '?')} не хватает поля «{key}»")

        # Активный пункт меню: aria-current ставится на ссылку, ведущую на эту страницу.
        # На главной не ставится — там активен логотип.
        page_header = header
        if meta["slug"] != "index.html":
            page_header = page_header.replace(
                f'<a href="{meta["slug"]}">', f'<a href="{meta["slug"]}" aria-current="page">'
            )

        # Предзагрузку соседних страниц делает site.js — после полной загрузки страницы
        # и только в нормальной сети. В HTML ставим только служебную заметку:
        # <link rel="prefetch"> начинает качать страницы сразу после HTML и на медленном
        # интернете отбирает полосу у CSS критического пути.
        to_prefetch = meta.get("prefetch", [])
        prefetch = (
            f'<meta name="x-prefetch" content="{" ".join(to_prefetch)}">\n'
            if to_prefetch else ""
        )

        robots = meta.get("robots")
        robots_tag = f'<meta name="robots" content="{robots}">\n' if robots else ""

        # Подтверждение прав в Яндекс.Вебмастере одним метатегом на всех страницах:
        # код лежит в site.json, а не размазан по шаблонам. Пусто — тега нет.
        verify_code = str(site.get("yandex_verification", "")).strip()
        verify_tag = (
            f'<meta name="yandex-verification" content="{verify_code}">\n'
            if verify_code else ""
        )

        values = {
            **site,
            "title": meta["title"],
            "description": meta["description"],
            "path": meta["path"],
            "prefetch": prefetch,
            "header": page_header,
            "footer": footer,
            "content": body,
            "page_script": page_script,
            "robots": robots_tag,
            "verify": verify_tag,
            "jsonld": build_jsonld(meta, body, site),
            "metrika": build_metrika(site.get("metrika", "")),
        }
        html = render(base, values, f"страница {meta['slug']}")
        target = SITE / meta["slug"]
        target.write_text(html, encoding="utf-8", newline="\n")
        written.append((meta["slug"], len(html)))

    sitemap = build_sitemap(pages, domain)
    (SITE / "sitemap.xml").write_text(sitemap, encoding="utf-8", newline="\n")

    robots = render(read(TPL / "robots.txt"), {**site, "domain": domain}, "templates/robots.txt")
    (SITE / "robots.txt").write_text(robots, encoding="utf-8", newline="\n")

    print(f"Собрано страниц: {len(written)}")
    for slug, size in written:
        print(f"  {slug:22} {size // 1024:>3} КБ")
    print("  sitemap.xml, robots.txt")


if __name__ == "__main__":
    main()
