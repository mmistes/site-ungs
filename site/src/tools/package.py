#!/usr/bin/env python3
"""Сборка пакета для выкладки на хостинг.

Кладёт в dist/ ТОЛЬКО то, что должно попасть в корень сайта:
готовые HTML, стили, скрипты, иконки, данные остатков, обработчик формы.

Что НЕ копируется:
  src/            — исходники и генератор, на сервере не нужны
  leads/          — заявки клиентов (личные данные), создаётся на сервере
  config.php      — почта и токен бота (в git не хранится, заливается отдельно)
  *.md, tools/    — документация и утилиты

Запуск (из папки site/):
    python src/tools/package.py            # собрать dist/
    python src/tools/package.py --domain https://ungs.ru   # сразу заменить домен
"""
import re
import shutil
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parents[2]
DIST = SITE / "dist"

INCLUDE_FILES = [
    "404.html", "apple-touch-icon.png", "cart.html", "contacts.html", "custom.html",
    "favicon.ico", "index.html", "order.html", "price.html",
    "privacy.html", "prokladki-bx.html", "prokladki-p.html", "prokladki-pf.html",
    "robots.txt", "send.php", "sitemap.xml", ".htaccess",
]
INCLUDE_DIRS = ["assets", "data"]


def main() -> int:
    domain = None
    if "--domain" in sys.argv:
        domain = sys.argv[sys.argv.index("--domain") + 1].rstrip("/")

    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir()

    copied, missing = [], []
    for name in INCLUDE_FILES:
        src = SITE / name
        if src.exists():
            shutil.copy2(src, DIST / name)
            copied.append(name)
        else:
            missing.append(name)

    for d in INCLUDE_DIRS:
        src = SITE / d
        if src.exists():
            shutil.copytree(src, DIST / d)
            copied.append(d + "/")

    # замена домена-заглушки во всех текстовых файлах пакета
    if domain:
        changed = 0
        for p in DIST.rglob("*"):
            if p.is_file() and p.suffix in (".html", ".xml", ".txt", ".json"):
                t = p.read_text(encoding="utf-8")
                if "ungs74.ru" in t:
                    p.write_text(t.replace("ungs74.ru", domain.split("//")[-1]),
                                 encoding="utf-8", newline="\n")
                    changed += 1
        print(f"домен заменён на {domain} в {changed} файлах")

    total = sum(f.stat().st_size for f in DIST.rglob("*") if f.is_file())
    print(f"\nпакет: {DIST}")
    print(f"файлов: {sum(1 for f in DIST.rglob('*') if f.is_file())}, вес: {total // 1024} КБ")
    if missing:
        print("нет в проекте (проверить):", ", ".join(missing))
    print("\nНЕ копировалось (и не должно): src/, leads/, config.php, *.md")
    print("После заливки: залить config.php отдельно; папке leads/ дать права на запись;")
    print("проверить, что /src/ и /config.php отвечают 403.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
