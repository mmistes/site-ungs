#!/usr/bin/env python3
"""Генерация data/stock.json — остатки для автоматической подгрузки сайтом.

Вариант обновления №1 (выбран заказчиком): файл остатков лежит на хостинге,
страница сама подтягивает его при загрузке. Обновление = заменить один файл.

Источник — xlsx заказчика («Остатки ДД.ММ.ГГГГ.xlsx»): количество берём из
колонок B (У2) и E (К1), цену — из C и F. Нули сохраняем: 0 означает «нет
на складе, только изготовление».

Запуск (из папки site/):
    python src/tools/gen_stock.py "<путь к xlsx>" [--apply]
    python src/tools/gen_stock.py "<путь к xlsx>" --apply --out data/stock.json
"""
import json
import re
import sys
import zipfile
from datetime import date
from pathlib import Path

SITE = Path(__file__).resolve().parents[2]
OUT = SITE / "data" / "stock.json"
CELL = re.compile(r'<c\s+r="([A-Z]+)(\d+)"([^>]*?)(?:/>|>(.*?)</c>)', re.S)


def read_xlsx(path: Path):
    z = zipfile.ZipFile(path)
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        shared = [re.sub(r"<[^>]+>", "", s)
                  for s in re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode("utf-8"), re.S)]
    sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    rows = {}
    for m in CELL.finditer(sheet):
        col, rn, attrs, inner = m.group(1), int(m.group(2)), m.group(3), m.group(4) or ""
        v = re.search(r"<v>([^<]*)</v>", inner)
        val = v.group(1) if v else ""
        if 't="s"' in attrs and val != "":
            val = shared[int(val)]
        rows.setdefault(rn, {})[col] = val
    return rows


def num(x):
    if x in ("", None):
        return None
    try:
        return int(float(x))
    except ValueError:
        return None


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__); return 2
    src = Path(sys.argv[1])
    apply = "--apply" in sys.argv
    rows = read_xlsx(src)

    m = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", src.name)
    stock_date = f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else date.today().isoformat()

    items = {}
    for rn in sorted(rows):
        r = rows[rn]
        code = re.sub(r"\s+", "", (r.get("A") or "").strip())
        if not re.match(r"^(П\d+|Пф\d+|К\d+|БХ\d+)$", code, re.I):
            continue
        # приводим к написанию сайта: П23, Пф1, К2, БХ152
        mm = re.match(r"^(пф|п|к|бх)(\d+)$", code, re.I)
        if not mm:
            continue
        pref = mm.group(1).lower()
        code = {"п": "П", "пф": "Пф", "к": "К", "бх": "БХ"}[pref] + mm.group(2)
        for steel, qcol, pcol in (("u2", "B", "C"), ("k1", "E", "F")):
            price = num(r.get(pcol, ""))
            qty = num(r.get(qcol, ""))
            if price is None:
                continue          # строки без цены в прайсе не участвуют
            items[f"{code}|{steel}"] = {"qty": qty if qty is not None else 0, "price": price}

    payload = {
        "updated": stock_date,
        "source": src.name,
        "note": "Остатки и цены за штуку с НДС. Обновляется заменой файла на сервере.",
        "items": items,
    }

    print(f"файл: {src.name} · дата {stock_date}")
    print(f"позиций (код|исполнение): {len(items)}")
    u2 = sum(1 for k in items if k.endswith("|u2"))
    k1 = sum(1 for k in items if k.endswith("|k1"))
    print(f"  У2: {u2} · К1: {k1}")
    print("пример:", json.dumps(dict(list(items.items())[:3]), ensure_ascii=False))

    if apply:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print("ЗАПИСАНО:", OUT.relative_to(SITE))
    else:
        print("проверка: --apply чтобы записать")
    return 0


if __name__ == "__main__":
    sys.exit(main())
