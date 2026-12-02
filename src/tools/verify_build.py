#!/usr/bin/env python3
"""Сверка сборки с эталоном: что изменилось по смыслу, а не по разметке.

Сравнивает собранные страницы с версией из git (по умолчанию HEAD) по двум осям:
  1. видимый текст — всё, что прочитает человек и поисковик;
  2. последовательность тегов — не потерялся ли блок, кнопка, ссылка.

Запуск (из папки site/):
    python src/tools/verify_build.py            # сравнить с последним коммитом
    python src/tools/verify_build.py v2.2       # сравнить с тегом или коммитом
"""

import html
import re
import subprocess
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parents[2]
TAG = re.compile(r"<\s*(/?)([a-zA-Z][\w-]*)")
BODY = re.compile(r"<(script|style)\b.*?</\1>", re.S)


def visible_text(source: str) -> str:
    text = BODY.sub(" ", source)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def tag_sequence(source: str) -> str:
    return " ".join(f"{slash}{name}".lower() for slash, name in TAG.findall(BODY.sub("", source)))


def main() -> None:
    ref = sys.argv[1] if len(sys.argv) > 1 else "HEAD"
    pages = sorted(p for p in SITE.glob("*.html") if not p.name.startswith("_"))
    problems = 0

    for page in pages:
        old = subprocess.run(
            ["git", "show", f"{ref}:{page.name}"],
            cwd=SITE, capture_output=True, text=True, encoding="utf-8",
        )
        if old.returncode != 0:
            print(f"{page.name:22} нет в {ref} — пропущена")
            continue
        new = page.read_text(encoding="utf-8")

        lost = set(visible_text(old.stdout).split()) - set(visible_text(new).split())
        added = set(visible_text(new).split()) - set(visible_text(old.stdout).split())
        tags_old, tags_new = tag_sequence(old.stdout), tag_sequence(new)

        if not lost and tags_old == tags_new:
            state = "ТЕКСТ СОХРАНЁН" + (f", добавлено слов: {len(added)}" if added else "")
            print(f"{page.name:22} {state}")
            continue

        problems += 1
        print(f"{page.name:22} ВНИМАНИЕ")
        if lost:
            print(f"   потерян текст: {' '.join(sorted(lost))[:200]}")
        if tags_old != tags_new:
            a, b = tags_old.split(), tags_new.split()
            import difflib

            for line in list(difflib.unified_diff(a, b, "HEAD", "сборка", lineterm="", n=2))[:24]:
                print("   ", line)

    print("\nИТОГ:", "расхождений по смыслу нет" if problems == 0 else f"страниц с вопросами: {problems}")


if __name__ == "__main__":
    main()
