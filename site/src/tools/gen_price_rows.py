#!/usr/bin/env python3
"""Перестройка таблицы прайса: строка на КАЖДОЕ исполнение, у которого есть цена.

Правило заказчика (2026-12-06):
  • есть цена — строка попадает в прайс (и в XLS/CSV);
  • цены нет — строка не добавляется;
  • остаток 0 при наличии цены — строка всё равно добавляется.

Источник цен — файл остатков заказчика (У2 — колонка C, К1 — колонка F).
Размеры D/h/b/b1 берутся из текущей таблицы, чтобы не потерять данные.
Наличие у существующих позиций сохраняется как было; новые строки К1 — «под заказ».

Запуск: python src/tools/gen_price_rows.py "<путь к xlsx>" [--apply]
"""
import re
import sys
import zipfile
from pathlib import Path

SITE = Path(__file__).resolve().parents[2]
PRICE = SITE / "src" / "pages" / "price.html"

CELL = re.compile(r'<c\s+r="([A-Z]+)(\d+)"([^>]*?)(?:/>|>(.*?)</c>)', re.S)


def read_stock(path: Path):
    """{код: {'u2':цена|None, 'k1':цена|None, 'q_u2':n, 'q_k1':n}}"""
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

    out = {}
    for rn in sorted(rows):
        r = rows[rn]
        code = re.sub(r"\s+", "", (r.get("A") or "").strip())
        if not re.match(r"^(П\d+|Пф\d+|К\d+|БХ\d+)$", code, re.I):
            continue
        def num(x):
            return int(float(x)) if x not in ("", None) else None
        out[code.upper()] = {
            "u2": num(r.get("C", "")), "k1": num(r.get("F", "")),
            "q_u2": num(r.get("B", "")), "q_k1": num(r.get("E", "")),
        }
    return out


def read_stock_js():
    """Статусы «в наличии» из site.js: var STOCK={...} — единственный источник,
    потому что при перегенерации таблиц признак в HTML может потеряться."""
    js = (SITE / "assets" / "site.js").read_text(encoding="utf-8")
    m = re.search(r"var STOCK=\{(.*?)\};", js, re.S)
    return {c.upper() for c in re.findall(r"'([^']+)':1", m.group(1))} if m else set()


def read_sizes(html: str):
    """Размеры и текущий статус наличия по коду из существующей таблицы.

    ВАЖНО: размеры — это числовые ячейки ПОСЛЕ колонки «Исп.»; статус наличия
    сидит в атрибутах самого <tr>, а не в теле строки — проверяем открывающий тег.
    """
    info = {}
    for m in re.finditer(r'<tr data-code="([^"]+)"[^>]*>(.*?)</tr>', html, re.S):
        code, body, whole = m.group(1), m.group(2), m.group(0)
        open_tag = whole[:whole.index('>')]
        num = re.findall(r'<td class="r">([\d,]+)</td>', body)
        info[code.upper()] = {"dims": num[:4], "stock": 'data-stock="1"' in open_tag}
    return info


def money_cell(price: int) -> str:
    return f'<td class="r"><b>{price} ₽</b></td>'


def make_row(code, steel, price, dims, in_stock, type_code):
    d = dims + ["—"] * (4 - len(dims)) if dims else ["—"] * 4
    tag = ('<span class="tag tag--in">в наличии</span>' if in_stock
           else '<span class="tag tag--order">под заказ</span>')
    label = "У2" if steel == "u2" else "К1"
    size_param = code if steel == "u2" else f"{code}&amp;steel=k1"
    add_attr = f'data-add="{code}" data-steel="{steel}"'
    aria = f"Добавить {code} ({label}) в заказ"
    return (
        f'          <tr data-code="{code}" data-type="{type_code}" data-steel="{steel}" '
        f'data-stock="{"1" if in_stock else "0"}">'
        f'<td><a class="plink" href="order.html?size={size_param}">{code}</a></td>'
        f'<td><span class="steel">{label}</span></td>'
        f'<td class="r">{d[0]}</td><td class="r">{d[1]}</td><td class="r">{d[2]}</td><td class="r">{d[3]}</td>'
        f'<td>{tag}</td>{money_cell(price)}'
        f'<td class="r"><button type="button" class="add" {add_attr} aria-label="{aria}">+</button></td>'
        f'</tr>'
    )


def kind(code):
    if code.startswith("БХ"): return "bx"
    if code.startswith("Пф") or re.match(r"^К\d", code): return "pf"
    return "p"


ORDER = (["П23", "П24", "П26", "П27", "П31", "П35", "П37", "П39", "П45", "П46",
          "П49", "П50", "П53", "П54", "П57", "П65", "П66", "П73", "П74",
          "Пф1", "Пф2", "Пф3", "Пф4", "К2", "К3"]
         + [f"БХ{n}" for n in (152, 153, 154, 155, 156, 157, 158, 159, 160,
                               162, 163, 164, 165, 166, 167, 168)])


PAGES = {  # страница -> какие коды на ней
    "prokladki-p.html": [c for c in ORDER if c.startswith("П") and not c.startswith("Пф")],
    "prokladki-pf.html": ["Пф1", "Пф2", "Пф3", "Пф4", "К2", "К3"],
    "prokladki-bx.html": [c for c in ORDER if c.startswith("БХ")],
}


def rebuild_page(path: Path, codes, stock, sizes, legacy, apply):
    """Перестраивает таблицу .dim на странице типа по тому же правилу."""
    html = path.read_text(encoding="utf-8")
    rows, dropped = [], []
    for code in codes:
        st = stock.get(code.upper(), {})
        s = sizes.get(code.upper(), {})
        dims, was_stock = s.get("dims", []), s.get("stock", False)
        type_code = kind(code)
        u2 = st.get("u2") if st.get("u2") is not None else legacy.get(code)
        k1 = st.get("k1")
        if u2 is None and k1 is None:
            dropped.append(code); continue
        if u2 is not None:
            rows.append(make_row(code, "u2", u2, dims, was_stock, type_code))
        if k1 is not None:
            rows.append(make_row(code, "k1", k1, dims, False, type_code))
    body = "\n".join(rows)
    # заменяем содержимое ПЕРВОГО tbody в таблице .dim
    new_html, n = re.subn(
        r'(<table class="dim">.*?<tbody>)(.*?)(</tbody>)',
        lambda m: m.group(1) + "\n" + body + "\n        " + m.group(3),
        html, count=1, flags=re.S)
    if not n:
        print(f"{path.name}: tbody не найден"); return
    new_html = new_html.replace(
        '<thead><tr><th>Обозначение</th><th class="r">D, мм</th>',
        '<thead><tr><th>Обозначение</th><th>Исп.</th><th class="r">D, мм</th>')
    print(f"{path.name}: строк {len(rows)}, убрано {len(dropped)} ({chr(44).join(dropped) or '—'})")
    if apply:
        path.write_text(new_html, encoding="utf-8", newline=chr(10))


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__); return 2
    apply = "--apply" in sys.argv
    stock = read_stock(Path(sys.argv[1]))
    html = PRICE.read_text(encoding="utf-8")
    # размеры и статусы «в наличии» берём из собранной страницы: она хранит
    # состояние ДО перестройки (перегенерация могла обнулить data-stock)
    built = SITE / "price.html"
    sizes = read_sizes(built.read_text(encoding="utf-8") if built.exists() else html)
    # наличие — из site.js (STOCK), а не из разметки: разметку мы сами переписываем
    stock_js = read_stock_js()
    for code, info in sizes.items():
        info["stock"] = code.upper() in stock_js

    # цены, которых нет в файле, но есть в прайсе (К2/К3) — сохраняем
    legacy = {}
    for code in ("К2", "К3"):
        m = re.search(rf'<tr data-code="{code}".*?</tr>', html, re.S)
        if m:
            p = re.search(r'<b>(\d+) ₽</b>', m.group(0))
            if p:
                legacy[code] = int(p.group(1))

    rows, dropped, added = [], [], []
    for code in ORDER:
        st = stock.get(code.upper(), {})
        s = sizes.get(code.upper(), {})
        dims, was_stock = s.get("dims", []), s.get("stock", False)
        type_code = kind(code)
        pass_u2 = st.get("u2")
        pass_k1 = st.get("k1")
        if pass_u2 is None and code in legacy:
            pass_u2 = legacy[code]
        if pass_u2 is None and pass_k1 is None:
            dropped.append(code)
            continue
        if pass_u2 is not None:
            rows.append(make_row(code, "u2", pass_u2, dims, was_stock, type_code))
        else:
            dropped.append(code + " (У2)")
        if pass_k1 is not None:
            rows.append(make_row(code, "k1", pass_k1, dims, False, type_code))
            added.append(f"{code} К1")

    body = "\n".join(rows)
    new_html, n = re.subn(r'(<tbody id="priceBody">\n).*?(\n        </tbody>)',
                          lambda m: m.group(1) + body + m.group(2), html, count=1, flags=re.S)
    if not n:
        print("НЕ НАЙДЕН tbody#priceBody"); return 1

    # шапка: колонка «Исп.» после обозначения
    new_html = new_html.replace(
        '<thead><tr><th>Обозначение</th><th class="r">D, мм</th>',
        '<thead><tr><th>Обозначение</th><th>Исп.</th><th class="r">D, мм</th>')
    # colspan в пустом состоянии (если есть)
    new_html = new_html.replace('colspan="8"', 'colspan="9"')

    print(f"строк в прайсе: {len(rows)} (было 41)")
    print(f"добавлены К1: {len(added)}")
    print(f"убраны без цены ({len(dropped)}): {', '.join(dropped)}")
    if apply:
        PRICE.write_text(new_html, encoding="utf-8", newline="\n")
        print("ЗАПИСАНО в price.html")
    else:
        print("проверка: --apply чтобы записать")

    # страницы типов — по тому же правилу (есть цена -> строка, нет -> не добавляем)
    pages_dir = SITE / 'src' / 'pages'
    for name, codes in PAGES.items():
        rebuild_page(pages_dir / name, codes, stock, sizes, legacy, apply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
