#!/usr/bin/env python3
"""Чтение файла остатков заказчика (.xlsx) без внешних библиотек.

Зачем: при переносе цен от 07.12.2026 я разобрал файл регуляркой, которая
не понимала пустые (самозакрывающиеся) ячейки вида <c r="B24" s="5"/>.
Из-за этого значение из соседней ячейки приклеивалось к предыдущему столбцу,
и у П49/БХ156 цена попала в колонку «Количество». Этот скрипт разбирает
каждую ячейку отдельно и не путает пустые.

Структура листа: «Позиция | У2 Кол-во | У2 Цена | У2 Итого | К1 Кол-во | К1 Цена | К1 Итого»
(A, B, C, D, E, F, G).

Запуск (из папки site/):
    python src/tools/read_stock.py "../путь/Остатки 07.12.2026.xlsx"
    python src/tools/read_stock.py <файл> --json      # только цены У2 в JSON
"""

import json
import re
import sys
import zipfile
from pathlib import Path

# Одна ячейка: и пустая (<c .../>), и с содержимым (<c ...>...</c>)
CELL = re.compile(r'<c\s+r="([A-Z]+)(\d+)"([^>]*?)(?:/>|>(.*?)</c>)', re.S)
ISO = re.compile(r"Остатки\s+(\d{2}\.\d{2}\.\d{4})")


def read_rows(path: Path):
    z = zipfile.ZipFile(path)
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        shared = [re.sub(r"<[^>]+>", "", s) for s in
                  re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode("utf-8"), re.S)]
    sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    rows = {}
    for m in CELL.finditer(sheet):
        col, rnum, attrs, inner = m.group(1), int(m.group(2)), m.group(3), m.group(4) or ""
        v = re.search(r"<v>([^<]*)</v>", inner)
        val = v.group(1) if v else ""
        if 't="s"' in attrs and val != "":
            val = shared[int(val)]
        rows.setdefault(rnum, {})[col] = val
    return rows


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    path = Path(sys.argv[1])
    as_json = "--json" in sys.argv
    m = ISO.search(path.name)
    date = m.group(1) if m else "?"

    rows = read_rows(path)
    items = []
    for rnum in sorted(rows):
        r = rows[rnum]
        name = (r.get("A") or "").strip()
        code = re.sub(r"\s+", "", name)          # «БХ 156» → «БХ156»
        # код позиции: П35, Пф1, К2, БХ152 — заголовки и служебные строки отсекаются
        if not re.match(r"^(П\d+|Пф\d+|К\d+|БХ\d+)$", code, re.I):
            continue
        items.append({
            "code": code,
            "name": name,
            "qty_u2": r.get("B", ""),
            "price_u2": r.get("C", ""),
            "price_k1": r.get("F", ""),
        })

    if as_json:
        out = {i["code"]: (int(i["price_u2"]) if i["price_u2"] else None) for i in items}
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0

    print(f"Файл: {path.name} · дата в имени: {date}")
    print(f"{'позиция':18} {'У2, шт':>8} {'У2, ₽':>8} {'К1, ₽':>8}")
    for i in items:
        print(f"{i['name']:18} {i['qty_u2'] or '—':>8} {i['price_u2'] or '—':>8} {i['price_k1'] or '—':>8}")
    print(f"\nвсего позиций: {len(items)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
