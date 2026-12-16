#!/usr/bin/env python3
"""Генератор страниц типоразмеров (SITE-15) из таблицы серии П.

Одноразовый инструмент: берёт строки таблицы из src/pages/prokladki-p.html
(там лежат проверенные D, h, b, b1, цены и наличие) и пишет страницы
src/pages/prokladka-p<NN>.html — по одной на обозначение.

Зачем так, а не руками: числа не перепечатываются, поэтому цена и размер
на странице типоразмера не могут разойтись с прайсом. Разойдутся только
если прайс пересобрали, а этот скрипт не перезапустили — это проверяется
сверкой ниже (см. --check).

Запуск (из папки site/):
    python src/tools/gen_size_pages.py            # создать/обновить страницы
    python src/tools/gen_size_pages.py --check    # только сверить с прайсом
"""

import json
import re
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parents[2]
PRICE_PAGE = SITE / "src" / "pages" / "prokladki-p.html"
OUT = SITE / "src" / "pages"

# 12 самых ходовых размеров серии П — первая порция SITE-15.
BATCH = ["П23", "П24", "П26", "П27", "П31", "П35", "П37", "П39", "П45", "П46", "П49", "П50"]

ROW = re.compile(r'<tr data-code="([^"]+)"[^>]*>(.*?)</tr>', re.S)
CELL = re.compile(r'<td[^>]*>(.*?)</td>', re.S)
STEEL = {"У2": ("u2", "сталь 20", "У2"), "К1": ("k1", "12Х18Н9Т", "К1")}

# Латиница для URL: П35 → p35, БХ152 → bx152. Кириллица в адресе превращается
# в %D0%9F… и выглядит в выдаче мусором.
TRANSLIT = str.maketrans({
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ж": "zh",
    "з": "z", "и": "i", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "x",
    "ц": "c", "ч": "ch", "ш": "sh", "щ": "sch", "ы": "y", "э": "e", "ю": "yu",
    "я": "ya",
})


def slugify(code: str) -> str:
    return code.lower().translate(TRANSLIT)


def clean(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def read_table() -> tuple[dict, list[str]]:
    """Разбирает таблицу серии П: {код: [строки по исполнениям]} + порядок кодов."""
    src = PRICE_PAGE.read_text(encoding="utf-8")
    data, order = {}, []
    for code, body in ROW.findall(src):
        cells = [clean(c) for c in CELL.findall(body)]
        if len(cells) < 8:
            continue
        steel = cells[1]
        if steel not in STEEL:
            continue
        if code not in data:
            data[code] = []
            order.append(code)
        data[code].append({
            "steel": steel,
            "d": cells[2], "h": cells[3], "b": cells[4], "b1": cells[5],
            "stock": "в наличии" in cells[6],
            "price": cells[7].replace("₽", "").replace("\u00a0", "").strip(),
            "row": f'<tr data-code="{code}" data-type="p" data-steel="{STEEL[steel][0]}" '
                   f'data-stock="{1 if "в наличии" in cells[6] else 0}">{body.strip()}</tr>',
        })
    return data, order


def money(value: str) -> str:
    return f"{int(value):,}".replace(",", " ") + " ₽"


def build_page(code: str, rows: list[dict], order: list[str], index: int, row_map: dict) -> str:
    slug = f"prokladka-{slugify(code)}.html"
    u2 = next((r for r in rows if r["steel"] == "У2"), None)
    k1 = next((r for r in rows if r["steel"] == "К1"), None)
    prices = [int(r["price"]) for r in rows]
    base = u2 or rows[0]

    in_stock = any(r["stock"] for r in rows)
    stock_short = "в наличии" if in_stock else "под заказ"
    stock_lead = (
        "Часть исполнений есть на складе в Челябинске — отгружаем без изготовления."
        if in_stock else
        "Позиция изготавливается под заказ: объём и срок согласуем по заявке."
    )

    prev_code = order[order.index(code) - 1] if order.index(code) > 0 else None
    next_code = order[order.index(code) + 1] if order.index(code) + 1 < len(order) else None
    have_pages = set(BATCH)

    def size_of(c: str | None) -> str | None:
        if not c or c not in row_map:
            return None
        return row_map[c][0]["d"]

    # Тексты
    title = f"Прокладка {code} по ГОСТ 28919-91 — размеры, цена, наличие | УНГС"
    description = (
        f"Прокладка {code} ГОСТ 28919-91: D {base['d']} мм, h {base['h']} мм. "
        f"Цена {money(base['price'])} с НДС 22%, {stock_short}. Изготовление и отгрузка — УНГС, Челябинск."
    )

    price_line = f"У2 (сталь 20) — {u2['price']} ₽" if u2 else ""
    if k1:
        price_line += f", К1 (12Х18Н9Т) — {k1['price']} ₽" if price_line else f"К1 (12Х18Н9Т) — {k1['price']} ₽"

    lead = (
        f"Восьмиугольная прокладка по ГОСТ 28919-91, таблица 4. Размеры: D {base['d']} мм, "
        f"h {base['h']} мм, b {base['b']} мм, b1 {base['b1']} мм. Цена с НДС 22%: {price_line}. {stock_lead}"
    )

    rows_html = "\n".join("          " + r["row"] for r in rows)

    # Место в размерном ряду — текст уникален для каждого размера
    rel = []
    if prev_code:
        rel.append(f"предыдущий в таблице — {prev_code} (D {size_of(prev_code)} мм)")
    if next_code:
        rel.append(f"следующий — {next_code} (D {size_of(next_code)} мм)")
    rel_text = "; ".join(rel) if rel else "это первый размер в таблице"

    # Соседи бывают с тем же D (П45/П46, П49/П50) — тогда про «разницу по диаметру»
    # писать нельзя, там отличаются h и b. Иначе на странице получится неправда.
    same_d = [c for c in (prev_code, next_code)
              if c and c in row_map and row_map[c][0]["d"] == base["d"]]
    if same_d:
        closing = (f"С {', '.join(same_d)} у {code} совпадает наружный диаметр — {base['d']} мм, "
                   f"но отличаются h и b: это разные позиции прайса, один размер другим не заменяют.")
    else:
        closing = ("Наружный диаметр у соседних размеров разный, поэтому один размер другим "
                   "не заменяют: кольцо подбирают по таблице 4 под конкретное фланцевое соединение.")

    neighbours = []
    for label, c in (("← " + prev_code if prev_code else None, prev_code),
                     (next_code + " →" if next_code else None, next_code)):
        if not c:
            continue
        href = f"prokladka-{slugify(c)}.html" if c in have_pages else "prokladki-p.html"
        neighbours.append(f'<a class="plink" href="{href}">{label}</a>')
    neighbours_html = " · ".join(neighbours)

    return f'''<!--PAGE {{"slug": "{slug}", "path": "/{slug}", "title": "{title}", "description": "{description}", "prefetch": ["price.html", "prokladki-p.html"], "sitemap": {{"priority": "0.7", "changefreq": "monthly"}}, "order": {11 + index}}} -->
<section class="pagehead">
  <div class="hero__bg"></div>
  <div class="wrap pagehead__in">
    <nav class="note crumb"><a href="index.html">Главная</a> / <a href="price.html">Прайс-лист</a> / <a href="prokladki-p.html">Прокладки П</a> / {code}</nav>
    <div class="plaque">
      <h1>Прокладка {code} — размеры и цена</h1>
      <p class="lead">{lead}</p>
      <div class="pagehead__cta">
        <a class="btn btn--amber" href="order.html?size={code}">Заказать {code}</a>
        <a class="btn btn--line" href="prokladki-p.html">Все размеры серии П</a>
      </div>
    </div>
  </div>
</section>

<section class="sec sec--paper sec--bt" style="padding-top:36px">
  <div class="wrap">
    <h2>Размеры, наличие и цена</h2>
    <p class="muted" style="margin-top:6px;font-size:14.5px">ГОСТ 28919-91, таблица 4. Цены с НДС 22% за штуку. У2 — сталь 20, К1 — нержавеющая 12Х18Н9Т, К3 (10Х17Н13М3Т) — по запросу.</p>
    <div class="tw" style="margin-top:16px">
      <table class="dim">
        <thead><tr><th>Обозначение</th><th>Исп.</th><th class="r">D, мм</th><th class="r">h, мм</th><th class="r">b, мм</th><th class="r">b1, мм</th><th>Наличие</th><th class="r">Цена</th><th></th></tr></thead>
        <tbody>
{rows_html}
        </tbody>
      </table>
    </div>
  </div>
</section>

<section class="sec sec--white sec--bt">
  <div class="wrap grid grid--2" style="gap:32px;align-items:start">
    <div>
      <h2>Место в размерном ряду</h2>
      <p style="margin-top:10px">Прокладка {code} идёт в таблице 4 ГОСТ 28919-91 с наружным диаметром {base['d']} мм: {rel_text}. {closing}</p>
      <p style="margin-top:10px">Профиль сечения восьмиугольный: две линии контакта по уплотнительным поверхностям. Вытачиваем на своём станке в Челябинске, поэтому геометрия повторяется от партии к партии.</p>
    </div>
    <div>
      <h2>Исполнения и материалы</h2>
      <div class="tw" style="margin-top:12px">
        <table class="dim" style="min-width:0">
          <thead><tr><th>Исп.</th><th>Материал</th><th class="r">HB</th></tr></thead>
          <tbody>
            <tr><td>У2</td><td>Ст20 ГОСТ 1050</td><td class="r">≤127</td></tr>
            <tr><td>К1</td><td>12Х18Н9Т ГОСТ 5632</td><td class="r">≤160</td></tr>
            <tr><td>К3</td><td>10Х17Н13М3Т ГОСТ 5632</td><td class="r">≤160</td></tr>
          </tbody>
        </table>
      </div>
      <p class="note" style="margin-top:10px">У2 — для некоррозионностойкого оборудования, покрытие 5–13 мкм по ГОСТ 9.301. К1 — среда с CO₂ до 6%, К3 — CO₂ и H₂S до 25%.</p>
    </div>
  </div>
</section>

<section class="sec sec--paper sec--bt">
  <div class="wrap">
    <h2>Соседние размеры</h2>
    <p style="margin-top:10px">{neighbours_html}</p>
    <p class="note" style="margin-top:10px">Полная таблица серии П — <a href="prokladki-p.html">размеры и цены</a>, все обозначения — <a href="price.html">прайс-лист</a>. Нужного размера нет? Выточим <a href="custom.html">по чертежу или образцу</a>.</p>
  </div>
</section>

<div class="sec sec--white sec--bt"><div class="wrap notice">
  <div><b>Нужна прокладка {code} или другой размер?</b><div class="note">Ответим по цене, наличию и документам на партию.</div></div>
  <a class="btn btn--dark btn--sm" href="order.html?size={code}">Оставить заявку</a>
</div></div>
'''


def main() -> int:
    data, order = read_table()
    row_map = data

    if "--check" in sys.argv:
        bad = 0
        for code in BATCH:
            page = OUT / f"prokladka-{slugify(code)}.html"
            if not page.exists():
                print(f"{code}: страницы нет"); bad += 1; continue
            text = page.read_text(encoding="utf-8")
            for row in data[code]:
                if row["row"] not in text:
                    print(f"{code} ({row['steel']}): строка разошлась с прайсом"); bad += 1
        print("расхождений нет" if not bad else f"расхождений: {bad}")
        return 1 if bad else 0

    for i, code in enumerate(BATCH):
        page = OUT / f"prokladka-{slugify(code)}.html"
        page.write_text(build_page(code, data[code], order, i, row_map), encoding="utf-8", newline="\n")
        print(f"  {page.name:24} строк в таблице: {len(data[code])}")
    print(f"создано страниц: {len(BATCH)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
