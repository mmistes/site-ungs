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
    "admin.php", "apple-touch-icon.png", "favicon.ico", "feed.php",
    "robots.txt", "send.php", "sitemap.xml", ".htaccess",
]
# Все страницы берём по маске: пока список был ручным, новая страница могла
# не попасть в архив — и на хостинге получался 404 при рабочей сборке.
INCLUDE_FILES += [p.name for p in sorted(SITE.glob("*.html")) if not p.name.startswith("_")]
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


    # roadmap/ — графика для README и документов, на сервере не нужна (~1 МБ)
    for extra in ("assets/roadmap",):
        target = DIST / extra
        if target.exists():
            shutil.rmtree(target)
            print(f"исключено из пакета: {extra}")

    total = sum(f.stat().st_size for f in DIST.rglob("*") if f.is_file())
    print(f"\nпакет: {DIST}")
    print(f"файлов: {sum(1 for f in DIST.rglob('*') if f.is_file())}, вес: {total // 1024} КБ")
    if missing:
        print("нет в проекте (проверить):", ", ".join(missing))
    print("\nНЕ копировалось (и не должно): src/, leads/, config.php, *.md")
    print("После заливки: залить config.php отдельно; папке leads/ дать права на запись;")
    print("проверить, что /src/ и /config.php отвечают 403.")

    # --zip: один архив для загрузки через файловый менеджер панели хостинга
    # (виртуальный хостинг Timeweb: нет SSH, заливать 25 файлов по одному неудобно).
    # Внутрь кладём и config.php: если своего нет — берём образец, чтобы форма
    # сразу отвечала, а не «приём заявок не настроен».
    if "--zip" in sys.argv:
        import zipfile

        cfg = SITE / "config.php"
        if not cfg.exists():
            cfg = SITE / "config.example.php"
        archive = SITE / "dist.zip"
        if archive.exists():
            archive.unlink()
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for f in sorted(DIST.rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(DIST).as_posix())
            z.write(cfg, "config.php")
        print(f"\nархив: {archive.name}, {archive.stat().st_size // 1024} КБ (внутри config.php)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
