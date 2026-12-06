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
