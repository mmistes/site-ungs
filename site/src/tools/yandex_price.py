#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Прайс-лист для Яндекс.Бизнеса из файла остатков.

Берёт позиции и цены из site/data/stock.json, а размеры — из таблицы прайса
(site/src/pages/price.html), чтобы цифры не перепечатывались руками.
Собирает строки в формате шаблона Яндекс.Бизнеса и пишет TSV, который потом
заливается в сам шаблон (это делает fill_yandex_price.ps1 через Excel).

Запуск (из папки site/):
    python src/tools/yandex_price.py                 # TSV в docs/yandex-business/rows.tsv
    python src/tools/yandex_price.py --out путь.tsv

Колонки шаблона: Категория, Название, Идентификатор, Описание, Короткое описание,
Цена, Фото, Популярный товар, В наличии, Количество, Единицы измерения, Ссылка.

Важно про «Количество» и «Единицы измерения»: в прайс-листе Яндекс.Бизнеса это единица
продажи (за что платит клиент), а не остаток на складе. Поэтому везде «1» и «штука».
Остаток пишем словами в описании, а наличие — в поле «В наличии».
Ноль в этом поле Яндекс считает ошибкой: после первой загрузки 17 строк с нулём
вернулись с предупреждением «некорректное значение».

Только стандартная библиотека Python.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
SITE = HERE.parent.parent
STOCK = SITE / "data" / "stock.json"
PRICE_PAGE = SITE / "src" / "pages" / "price.html"
SITE_JSON = SITE / "src" / "data" / "site.json"

# исполнение → (метка, полное название материала, короткая запись для названия)
STEEL = {
    "u2": ("У2", "углеродистая сталь 20", "сталь 20"),
    "k1": ("К1", "нержавеющая сталь 12Х18Н9Т", "12Х18Н9Т"),
    "k3": ("К3", "нержавеющая сталь 10Х17Н13М3Т", "10Х17Н13М3Т"),
}
CATEGORY = {
    "p": "Прокладки П по ГОСТ 28919-91",
    "pf": "Прокладки Пф по ГОСТ 28919-91",
    "bx": "Прокладки БХ по ГОСТ 28919-91",
}
HUB = {"p": "prokladki-p.html", "pf": "prokladki-pf.html", "bx": "prokladki-bx.html"}

# Пределы из справки Яндекс.Бизнеса
MAX_NAME = 250
MAX_CATEGORY = 250
MAX_DESC = 3000

# Размеры: код → (D, h, b, b1), прочерк остаётся прочерком
SIZES: dict[str, tuple[str, str, str, str]] = {}
TYPES: dict[str, str] = {}


def read_sizes() -> None:
    html = PRICE_PAGE.read_text(encoding="utf-8")
    for m in re.finditer(
        r'<tr data-code="([^"]+)" data-type="([^"]+)" data-steel="([^"]+)"[^>]*>(.*?)</tr>',
        html, re.S,
    ):
        code, typ, _steel, rest = m.groups()
        cells = [re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", rest, re.S)]
        if len(cells) >= 6:
            # cells: обозначение, исп., D, h, b, b1, наличие, цена
            SIZES.setdefault(code, (cells[2], cells[3], cells[4], cells[5]))
            TYPES.setdefault(code, typ)


def domain() -> str:
    try:
        return str(json.loads(SITE_JSON.read_text(encoding="utf-8"))["domain"]).rstrip("/")
    except Exception:  # noqa: BLE001
        return "https://ungs-ural.ru"


TRANSLIT = {"П": "p", "ф": "f", "Б": "b", "Х": "h", "К": "k"}


def slug(code: str) -> str:
    """П23 → p23, Пф1 → pf1, БХ152 → bx152 — как в именах файлов страниц."""
    return "".join(TRANSLIT.get(ch, ch) for ch in code).lower()


def link_for(code: str, typ: str, domain_url: str) -> str:
    """Своя страница у 12 типоразмеров серии П, у остальных — страница типа."""
    own = SITE / f"prokladka-{slug(code)}.html"
    if typ == "p" and own.is_file():
        return f"{domain_url}/prokladka-{slug(code)}.html"
    return f"{domain_url}/{HUB.get(typ, 'price.html')}"


def size_text(code: str) -> str:
    d, h, b, b1 = SIZES.get(code, ("—", "—", "—", "—"))
    parts = []
    if d != "—":
        parts.append(f"D {d} мм")
    if h != "—":
        parts.append(f"h {h} мм")
    if b != "—":
        parts.append(f"b {b} мм")
    if b1 != "—":
        parts.append(f"b1 {b1} мм")
    return ", ".join(parts)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(SITE.parent / "docs" / "yandex-business" / "rows.tsv"))
    args = ap.parse_args()

    read_sizes()
    stock = json.loads(STOCK.read_text(encoding="utf-8"))
    items = stock.get("items", {})
    updated = stock.get("updated", "")
    dom = domain()

    order_type = {"p": 1, "pf": 2, "bx": 3}
    order_steel = {"u2": 1, "k1": 2, "k3": 3}

    def sort_key(item: tuple[str, dict]):
        code, _ = item
        code = code.split("|")[0]
        num = int(re.sub(r"\D", "", code) or 0)
        steel = item[0].partition("|")[2] or "u2"
        return (order_type.get(TYPES.get(code, "p"), 9), num, code,
                order_steel.get(steel, 9))

    rows: list[list[str]] = []
    problems: list[str] = []
    seen_ids: set[str] = set()

    for key, val in sorted(items.items(), key=sort_key):
        code, _, steel = key.partition("|")
        steel = steel or "u2"
        typ = TYPES.get(code, "p")
        mark, material, material_short = STEEL.get(steel, (steel.upper(), steel, steel))
        qty = int(val.get("qty") or 0)
        price = val.get("price")
        if price in (None, ""):
            problems.append(f"{code} {mark}: нет цены — строка пропущена")
            continue

        sizes = size_text(code)
        sizes_part = f" Размеры: {sizes}." if sizes else ""

        name = f"Прокладка {code} {mark} ({material_short}) по ГОСТ 28919-91"
        short = f"Прокладка {code} {mark}, {material_short}, ГОСТ 28919-91"
        desc = (
            f"Прокладка {code} по ГОСТ 28919-91, исполнение {mark} — {material}."
            f"{sizes_part} Цена за штуку с НДС 22%."
        )
        if qty > 0:
            desc += f" Есть на складе в Челябинске ({qty} шт.), отгружаем без изготовления."
        else:
            desc += " Изготовим под заказ."
        desc += (
            " Самовывоз в Челябинске, ул. Барбюса, 269, или отправка транспортной компанией"
            " по России. Делаем прокладки и по чертежам заказчика."
        )

        ident = f"{code}-{mark}"
        if ident in seen_ids:
            problems.append(f"повтор идентификатора {ident}")
        seen_ids.add(ident)

        row = [
            CATEGORY.get(typ, "Прокладки по ГОСТ 28919-91"),
            name,
            ident,
            desc,
            short,
            f"{price}",
            "",                                  # фото — своих фото пока нет
            "Нет",                               # популярный товар
            "Да" if qty > 0 else "Нет",           # в наличии
            "1",                                 # единица продажи, не остаток
            "штука",                             # единицы: полностью, без склонения
            link_for(code, typ, dom),
        ]

        if len(name) > MAX_NAME:
            problems.append(f"{code}: название {len(name)} симв. > {MAX_NAME}")
        if len(desc) > MAX_DESC:
            problems.append(f"{code}: описание {len(desc)} симв. > {MAX_DESC}")
        if len(row[0]) > MAX_CATEGORY:
            problems.append(f"{code}: категория длиннее {MAX_CATEGORY}")
        rows.append(row)

    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    header = ["Категория", "Название", "Идентификатор", "Описание", "Короткое описание",
              "Цена", "Фото", "Популярный товар", "В наличии", "Количество",
              "Единицы измерения", "Ссылка"]
    lines = ["\t".join(header)]
    for row in rows:
        assert len(row) == len(header)
        clean = [str(x).replace("\t", " ").replace("\n", " ").replace("\r", " ") for x in row]
        lines.append("\t".join(clean))
    out.write_text("\n".join(lines) + "\n", encoding="utf-8-sig", newline="\n")

    in_stock = sum(1 for r in rows if r[8] == "Да")
    stock_qty = sum(int(v.get("qty") or 0) for v in items.values())
    print(f"остатки от {updated}: позиций {len(items)}, строк в прайсе {len(rows)}")
    print(f"в наличии {in_stock} строк, на складе суммарно {stock_qty} шт. (в прайсе — 1 штука на строку)")
    print(f"категории: " + ", ".join(sorted({r[0] for r in rows})))
    print(f"файл: {out}")
    if problems:
        print("\nЗАМЕЧАНИЯ:")
        for p in problems:
            print("  -", p)
    else:
        print("проверка длин и идентификаторов: чисто")


if __name__ == "__main__":
    main()
