#!/usr/bin/env python3
"""Выгрузка прайса и остатков в файлы .xls с датой в имени (SITE-51).

Формат .xls здесь — HTML-таблица: Excel открывает её без предупреждений,
а нам не нужны сторонние библиотеки.

Запуск (из папки site/):
    python src/tools/export_files.py "<папка назначения>" [дата ДД.ММ.ГГГГ]
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

SITE = Path(__file__).resolve().parents[2]
STOCK = SITE / "data" / "stock.json"
PRICE = SITE / "price.html"

HEAD = ("<html><head><meta charset=\"utf-8\">"
        "<style>td,th{border:1px solid #999;font-family:Arial;font-size:11pt;padding:4px 7px}"
        "th{background:#0E1216;color:#fff;text-align:left}</style></head><body>")


def dims():
    """D/h/b/b1 по коду из собранной таблицы прайса."""
    out = {}
    html = PRICE.read_text(encoding="utf-8")
    for m in re.finditer(r'<tr data-code="([^"]+)"[^>]*>(.*?)</tr>', html, re.S):
        code, body = m.group(1), m.group(2)
        nums = re.findall(r'<td class="r">([\d,]+|—)</td>', body)
        if len(nums) >= 4:
            out[code] = nums[:4]
    return out


def table(rows, header):
    cells = "".join(f"<th>{h}</th>" for h in header)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tr>{cells}</tr>{body}</table>"


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__); return 2
    dest = Path(sys.argv[1]); dest.mkdir(parents=True, exist_ok=True)
    stamp = sys.argv[2] if len(sys.argv) > 2 else date.today().strftime("%d.%m.%Y")

    data = json.loads(STOCK.read_text(encoding="utf-8"))
    items = data["items"]
    d = dims()

    price_rows, stock_rows = [], []
    for key in sorted(items, key=lambda k: (k.split("|")[0], k.endswith("|k1"))):
        code, steel = key.split("|")
        it = items[key]
        label = "У2" if steel == "u2" else "К1"
        qty = it.get("qty") or 0
        price = it.get("price")
        size = d.get(code, ["—"] * 4)
        price_rows.append([code, label, *size, f"{price}", "в наличии" if qty else "под заказ"])
        stock_rows.append([code, label, qty, f"{price}", f"{qty * price:,}".replace(",", " ")])

    p_path = dest / f"Прайс УНГС {stamp}.xls"
    s_path = dest / f"Остатки УНГС {stamp}.xls"

    p_path.write_text(
        HEAD + f"<h2>ООО «Уралнефтегазсервис» (УНГС) — прайс-лист на {stamp}</h2>"
        "<p>ГОСТ 28919-91. Цены за штуку с НДС 22%. У2 — сталь 20, К1 — нержавеющая 12Х18Н9Т. "
        "Тел. +7 904 819-51-71 · ungs74@mail.ru · Челябинск</p>"
        + table(price_rows, ["Обозначение", "Исполнение", "D, мм", "h, мм", "b, мм", "b1, мм", "Цена с НДС, ₽", "Наличие"])
        + "</body></html>", encoding="utf-8")

    s_path.write_text(
        HEAD + f"<h2>УНГС — остатки на {stamp}</h2>"
        "<p>Количество на складе и цена за штуку с НДС 22%. Источник: файл заказчика.</p>"
        + table(stock_rows, ["Обозначение", "Исполнение", "Остаток, шт", "Цена, ₽", "Стоимость остатка, ₽"])
        + "</body></html>", encoding="utf-8")

    print("созданы:")
    print(" ", p_path, f"({p_path.stat().st_size} байт, строк {len(price_rows)})")
    print(" ", s_path, f"({s_path.stat().st_size} байт, строк {len(stock_rows)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
