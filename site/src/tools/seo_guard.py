#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Страж SEO-текста: не пускать бытовой спрос на страницы сайта (SITE-94).

Зачем: голое слово «прокладки» — это 2,3 млн показов в месяц женской гигиены,
автозапчастей и сантехники. Если такое слово попадает в title, H1 или description
без уточнителя, страница начинает собирать не тех людей, и портит и статистику,
и репутацию.

Что проверяет:
  1. «прокладк*» в title / H1 / description без уточнителя рядом — нарушение.
  2. Длину title (30–70) и description (70–180) — предупреждения.
  3. Пустой H1 или несколько H1 — нарушение.
  4. Упоминание конкурентных технологий в title/H1 (паронит, асбест, силикон) —
     предупреждение: это не наша продукция.

Запуск (из папки site/):
    python src/tools/seo_guard.py           # проверка собранных страниц
    python src/tools/seo_guard.py --fail    # код возврата 1 при нарушениях (для CI)

Отчёт: src/tools/seo_guard_report.txt. Только стандартная библиотека.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE = HERE.parent.parent
OUT = HERE / "seo_guard_report.txt"

# Слова-уточнители: если рядом со «прокладк*» есть хоть одно — запрос наш.
QUALIFIERS = re.compile(
    r"(фланцев|фланц|соединен|гост|стальн|восьмиугольн|овальн|нержавеющ|нержавеющ"
    r"|по\s+чертеж|чертеж|устьев|нефтегаз|трубопровод|api|кольцев|металлич|изготовлен"
    r"|челябинск|уплотнен|пф\d|бх\d|п\d{2}\b|деталей|арматур"
    # Пф и БХ сами по себе — обозначения из ГОСТа, уточнять их нечем
    r"|пф(?!\w)|бх(?!\w))",
    re.I,
)
# Технологии, которых у нас нет: попадут в заголовок — придут не те люди.
NOT_OURS = re.compile(r"(паронит|асбест|силикон|резинов|гигиенич|женск)", re.I)

TITLE_MIN, TITLE_MAX = 30, 70
DESC_MIN, DESC_MAX = 70, 180


def text_of(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|svg)\b.*?</\1>", " ", html)
    return re.sub(r"\s+", " ", re.sub(r"(?s)<[^>]+>", " ", html)).strip()


def attr(html: str, pattern: str) -> str | None:
    m = re.search(pattern, html, re.I | re.S)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else None


def main() -> None:
    fail_mode = "--fail" in sys.argv
    problems: list[str] = []
    warnings: list[str] = []
    lines: list[str] = []

    pages = sorted(p for p in SITE.glob("*.html"))
    for page in pages:
        html = page.read_text(encoding="utf-8", errors="replace")
        name = page.name
        title = attr(html, r"<title[^>]*>(.*?)</title>") or ""
        desc = attr(html, r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']') or ""
        h1s = [text_of(h) for h in re.findall(r"(?is)<h1[^>]*>(.*?)</h1>", html)]

        # 1. голое «прокладки»
        for label, value in (("title", title), ("description", desc),
                             *[(f"H1[{i+1}]", h) for i, h in enumerate(h1s)]):
            if "прокладк" in value.lower() and not QUALIFIERS.search(value):
                problems.append(f"{name}: «прокладк*» без уточнителя в {label}: «{value[:90]}»")

        # 2. длины (у служебных страниц длина не важна: они закрыты от индексации)
        service = "noindex" in html
        if title and not service and not (TITLE_MIN <= len(title) <= TITLE_MAX):
            warnings.append(f"{name}: title {len(title)} симв. (норма {TITLE_MIN}–{TITLE_MAX})")
        if desc and not service and not (DESC_MIN <= len(desc) <= DESC_MAX):
            warnings.append(f"{name}: description {len(desc)} симв. (норма {DESC_MIN}–{DESC_MAX})")

        # 3. H1
        if len(h1s) != 1:
            problems.append(f"{name}: H1 = {len(h1s)}, должен быть один")

        # 4. не наша технология в заголовке
        for label, value in (("title", title), ("H1", h1s[0] if h1s else "")):
            if NOT_OURS.search(value):
                warnings.append(f"{name}: не наша технология в {label}: «{value[:80]}»")

    lines.append(f"Проверено страниц: {len(pages)}")
    lines.append("")
    lines.append(f"НАРУШЕНИЯ ({len(problems)}):")
    lines += [f"  - {p}" for p in problems] or ["  нет"]
    lines.append("")
    lines.append(f"ПРЕДУПРЕЖДЕНИЯ ({len(warnings)}):")
    lines += [f"  - {w}" for w in warnings] or ["  нет"]

    report = "\n".join(lines) + "\n"
    OUT.write_text(report, encoding="utf-8", newline="\n")
    print(report)
    print(f"отчёт: {OUT}")
    if fail_mode and problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
