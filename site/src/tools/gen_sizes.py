#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Размеры прокладок как данные: таблица прайса → site/data/sizes.json.

Зачем: YML-фид для Яндекс.Бизнеса (SITE-88) собирается на PHP на лету и должен
писать размеры D, h, b, b1 в описание каждой позиции. Парсить HTML страницы прайса
из PHP — значит зависеть от вёрстки: переименовали класс — фид сломался.
Поэтому размеры один раз вынимаются в data/sizes.json, и оба места (сайт и фид)
берут их оттуда.

Источник истины — таблица `src/pages/price.html`. Поэтому скрипт умеет --check:
сравнивает таблицу с data/sizes.json и ругается, если разошлись.

Запуск (из папки site/):
    python src/tools/gen_sizes.py            # записать data/sizes.json
    python src/tools/gen_sizes.py --check    # только сверить, код возврата 1 при расхождении
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parents[2]
PRICE = SITE / "src" / "pages" / "price.html"
OUT = SITE / "data" / "sizes.json"

ROW = re.compile(
    r'<tr data-code="([^"]+)" data-type="([^"]+)" data-steel="([^"]+)"[^>]*>(.*?)</tr>',
    re.S,
)
CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)


def read_sizes() -> dict:
    """{код: {type, d, h, b, b1}} из таблицы прайса."""
    html = PRICE.read_text(encoding="utf-8")
    out: dict[str, dict] = {}
    for code, typ, _steel, rest in ROW.findall(html):
        cells = [re.sub(r"<[^>]+>", "", c).strip() for c in CELL.findall(rest)]
        if len(cells) < 6:      # обозначение, исп., D, h, b, b1 …
            continue
        d, h, b, b1 = cells[2], cells[3], cells[4], cells[5]
        entry = {"type": typ, "d": d, "h": h, "b": b, "b1": b1}
        if code in out and out[code] != entry:
            print(f"  ВНИМАНИЕ: у {code} размеры исполнений разошлись: {out[code]} vs {entry}")
        out.setdefault(code, entry)
    return out


def main() -> None:
    sizes = read_sizes()
    if not sizes:
        sys.exit("в таблице прайса не нашлось ни одной строки с размерами")

    check = "--check" in sys.argv
    if check:
        if not OUT.is_file():
            sys.exit(f"нет {OUT} — запустите без --check")
        current = json.loads(OUT.read_text(encoding="utf-8")).get("items", {})
        only_file = sorted(set(current) - set(sizes))
        only_html = sorted(set(sizes) - set(current))
        diff = sorted(k for k in set(current) & set(sizes) if current[k] != sizes[k])
        if only_file or only_html or diff:
            print("РАСХОЖДЕНИЕ sizes.json и таблицы прайса:")
            for k in only_html:
                print(f"  нет в файле: {k}")
            for k in only_file:
                print(f"  нет в прайсе: {k}")
            for k in diff:
                print(f"  другие размеры: {k}: файл {current[k]} / прайс {sizes[k]}")
            sys.exit(1)
        print(f"sizes.json совпадает с прайсом: {len(current)} обозначений")
        return

    payload = {
        "updated": __import__("datetime").date.today().isoformat(),
        "source": "таблица прайса src/pages/price.html",
        "note": "Размеры D, h, b, b1 в мм по ГОСТ 28919-91. Нужны YML-фиду и описаниям.",
        "items": dict(sorted(sizes.items(), key=lambda kv: (
            {"p": 1, "pf": 2, "bx": 3}.get(kv[1]["type"], 9),
            int(re.sub(r"\D", "", kv[0]) or 0), kv[0]))),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"записано {OUT}: обозначений {len(sizes)}")
    by_type: dict[str, int] = {}
    for v in sizes.values():
        by_type[v["type"]] = by_type.get(v["type"], 0) + 1
    print("по типам:", by_type)


if __name__ == "__main__":
    main()
