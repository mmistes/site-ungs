#!/usr/bin/env python3
"""ОДНОРАЗОВЫЙ скрипт миграции (SITE-01). Больше не нужен после переезда.

Разбирает готовые страницы из корня site/ на содержимое и метаданные и раскладывает
их в src/pages/<имя>.html с блоком <!--PAGE {...} --> в первой строке.
Нужен ровно один раз, чтобы перенос был без переписывания текста вручную.
Запускать повторно нельзя — перезапишет правки, сделанные уже в src/pages/.
"""

import json
import re
from pathlib import Path

SITE = Path(__file__).resolve().parents[2]          # site/
PAGES = SITE / "src" / "pages"
SKIP = {"_metrics.html"}

sitemap = (SITE / "sitemap.xml").read_text(encoding="utf-8")

sm = {
    m[0]: {"priority": m[1], "changefreq": m[2]}
    for m in re.findall(
        r"<loc>https://[^/]+([^<]*)</loc><priority>([\d.]+)</priority><changefreq>(\w+)</changefreq>",
        sitemap,
    )
}
# порядок страниц — как в исходном sitemap.xml, чтобы поисковик не видел перестановки
order = re.findall(r"<loc>https://[^/]+([^<]*)</loc>", sitemap)

PAGES.mkdir(parents=True, exist_ok=True)

for path in sorted(SITE.glob("*.html")):
    if path.name.startswith("_") or path.name in SKIP:
        continue
    raw = path.read_text(encoding="utf-8")

    title = re.search(r"<title>(.*?)</title>", raw, re.S).group(1).strip()
    desc = re.search(r'<meta name="description" content="(.*?)">', raw, re.S).group(1).strip()
    canonical = re.search(r'<link rel="canonical" href="(.*?)">', raw).group(1)
    page_path = re.sub(r"^https?://[^/]+", "", canonical) or "/"
    if page_path.endswith("index.html"):
        page_path = "/"

    start = raw.index("</header>") + len("</header>")
    end = raw.index('<footer class="ftr">')
    body = raw[start:end].strip("\n")

    # Хвост после подвала: только собственные скрипты страницы (если есть)
    tail = raw[raw.index("</footer>"):]
    own_scripts = re.findall(
        r"<script(?![^>]*\bsrc=)[^>]*>.*?</script>", tail, re.S
    )
    if own_scripts:
        body += "\n\n<!--SCRIPT-->\n" + "\n".join(own_scripts)

    prefetch = re.findall(r'<link rel="prefetch" href="(.*?)">', raw)

    meta = {"slug": path.name, "path": page_path, "title": title, "description": desc}
    if prefetch:
        meta["prefetch"] = prefetch
    if page_path in sm:
        meta["sitemap"] = sm[page_path]
        meta["order"] = order.index(page_path) + 1

    out = f"<!--PAGE {json.dumps(meta, ensure_ascii=False)} -->\n{body}\n"
    (PAGES / path.name).write_text(out, encoding="utf-8", newline="\n")
    print(f"{path.name:22} {len(body):>6} симв. содержимого")
