#!/usr/bin/env python3
"""Обновление цен в прайсе из файла остатков заказчика (SITE-48).

Источник: «Остатки 07.12.2026.xlsx», лист «Лист1» (актуальный: совпадает
с августовским, кроме БХ155 — 1250 вместо 1050), колонки «У2 → Цена».
Остатки и итоговые суммы из файла НЕ используются — только цены за штуку.

Что делает:
  1. переписывает PRICES в assets/site.js (калькулятор, корзина, XLS/CSV);
  2. правит ячейки цены в таблицах страниц (прайс, П, Пф, БХ);
  3. обновляет «от N ₽» на главной и в мета-описаниях.

Запуск (из папки site/):  python src/tools/apply_prices.py --check
                          python src/tools/apply_prices.py --apply
"""

import re
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parents[2]
PAGES = SITE / "src" / "pages"

# Цена за штуку, исполнение У2 (сталь 20), с НДС. Из «Остатки 07.12.2026.xlsx», Лист1.
NEW_PRICES = {
    "П23": 395, "П24": 454, "П26": 430, "П27": 498, "П31": 595,
    "П35": 695, "П37": 712, "П39": 850, "П45": 2275, "П46": 2450,
    "П49": 1750, "П50": 3250, "П53": 2750, "П54": 3100, "П57": 7500,
    "Пф1": 412, "Пф2": 475, "Пф3": 2450, "Пф4": 2650,
    "БХ152": 255, "БХ153": 489, "БХ154": 636, "БХ155": 1250, "БХ156": 2675,
}

# Цен нет — остаются «по запросу».
NO_PRICE = {"П65", "П66", "П73", "П74",
            "БХ157", "БХ158", "БХ159", "БХ160", "БХ162", "БХ163",
            "БХ164", "БХ165", "БХ166", "БХ167", "БХ168"}

# К2/К3 в файле отсутствуют: цены не выдумываем, оставляем как есть
KEEP = {"К2": 450, "К3": 450}


def money(cell_html: str, code: str) -> str:
    """Внутренность ячейки цены для позиции."""
    if code in NEW_PRICES:
        return f"<b>{NEW_PRICES[code]} ₽</b>"
    if code in KEEP:
        return f"<b>{KEEP[code]} ₽</b>"
    return f'<a class="ask" href="order.html?size={code}&amp;ask=1">запросить цену →</a>'


def fix_rows(html: str) -> tuple[str, int]:
    """Заменяет ячейку цены в каждой строке таблицы по data-code."""
    changed = 0
    pattern = re.compile(r'(<tr data-code="([^"]+)"[^>]*>)(.*?)(</tr>)', re.S)
    # цена — последняя <td class="r"> перед кнопкой «+»
    cell = re.compile(r'<td class="r">(<b>\d+ ₽</b>|<a class="ask"[^>]*>запросить цену →</a>)</td>(<td class="r"><button)')

    def repl(m):
        nonlocal changed
        open_tag, code, body, close_tag = m.group(1), m.group(2), m.group(3), m.group(4)
        new_body, n = cell.subn(lambda mm: f'<td class="r">{money(mm.group(0), code)}</td>{mm.group(2)}', body)
        if n:
            changed += n
        return open_tag + new_body + close_tag

    return pattern.sub(repl, html), changed


def main() -> int:
    apply = "--apply" in sys.argv

    # 1) site.js — PRICES
    js_path = SITE / "assets" / "site.js"
    js = js_path.read_text(encoding="utf-8")
    m = re.search(r"var PRICES=\{.*?\};", js, re.S)
    if not m:
        print("НЕ НАЙДЕН блок PRICES в site.js")
        return 1
    rows = []
    all_codes = list(NEW_PRICES) + sorted(set(KEEP))
    line = []
    order = ["П23", "П24", "П26", "П27", "П31", "П35", "П37", "П39",
             "П45", "П46", "П49", "П50", "П53", "П54", "П57",
             "П65", "П66", "П73", "П74", "Пф1", "Пф2", "Пф3", "Пф4", "К2", "К3",
             # БХ раньше вообще не было в PRICES: калькулятор и корзина считали всё
             # «по запросу». Теперь на пять позиций цены есть — вносим, остальные null.
             "БХ152", "БХ153", "БХ154", "БХ155", "БХ156", "БХ157", "БХ158",
             "БХ159", "БХ160", "БХ162", "БХ163", "БХ164", "БХ165", "БХ166",
             "БХ167", "БХ168"]
    for code in order:
        val = NEW_PRICES.get(code, KEEP.get(code))
        line.append(f"'{code}':{val if val else 'null'}")
        if len(line) == 8:
            rows.append("    " + ",".join(line))
            line = []
    if line:
        rows.append("    " + ",".join(line))
    new_block = "var PRICES={\n" + ",\n".join(rows) + "\n  };"
    print("site.js PRICES:")
    for code in order:
        old = re.search(rf"'{code}':(null|\d+)", m.group(0))
        new = "null" if code in NO_PRICE else str(NEW_PRICES.get(code, KEEP.get(code)))
        if old and old.group(1) != new:
            print(f"  {code:7} {old.group(1):>6} → {new}")
    if apply:
        js = js[:m.start()] + new_block + js[m.end():]
        js_path.write_text(js, encoding="utf-8", newline="\n")

    # 2) таблицы на страницах
    for name in ("price.html", "prokladki-p.html", "prokladki-pf.html", "prokladki-bx.html"):
        path = PAGES / name
        html = path.read_text(encoding="utf-8")
        new_html, count = fix_rows(html)
        print(f"{name:22} ячеек цены обновлено: {count}")
        if apply and count:
            path.write_text(new_html, encoding="utf-8", newline="\n")

    # 3) главная: «от N ₽» и минимум в hero
    idx = PAGES / "index.html"
    html = idx.read_text(encoding="utf-8")
    min_p = min(NEW_PRICES[c] for c in NEW_PRICES if c.startswith("П") and not c.startswith("Пф"))
    min_pf = min(NEW_PRICES[c] for c in NEW_PRICES if c.startswith("Пф"))
    subs = [
        ('<b class="num">412 ₽ / шт</b>', f'<b class="num">{min_p} ₽ / шт</b>'),
        ('от 412 ₽ · смотреть →', f'от {min_p} ₽ · смотреть →'),
        ('от 450 ₽ · смотреть →', f'от {min_pf} ₽ · смотреть →'),
        ('Цены с НДС 22%, от 412 ₽', f'Цены с НДС 22%, от {min_p} ₽'),
    ]
    print("index.html:")
    for old, new in subs:
        hit = html.count(old)
        print(f"  {'есть' if hit else 'НЕТ '} {old[:40]:42} → {new[:40]}")
        if apply and hit:
            html = html.replace(old, new)
    if apply:
        idx.write_text(html, encoding="utf-8", newline="\n")

    # 4) мета-описание прайса
    pr = PAGES / "price.html"
    html = pr.read_text(encoding="utf-8")
    old_meta = "П23–П74 от 412 ₽, Пф1 и К2/К3 от 450 ₽, тип БХ под заказ."
    new_meta = f"П от {min_p} ₽, Пф от {min_pf} ₽, БХ от {NEW_PRICES['БХ152']} ₽."
    print("price.html мета:", "есть" if old_meta in html else "НЕТ", "→", new_meta)
    if apply and old_meta in html:
        html = html.replace(old_meta, new_meta)
        pr.write_text(html, encoding="utf-8", newline="\n")

    print("\nрежим:", "ПРИМЕНЕНО" if apply else "проверка (--apply чтобы записать)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
