#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Вордстат через Wordstat API (Yandex Search API v2) — частотность запросов.

Зачем: собрать семантическое ядро для SITE-89 и понимать, что реально ищут
снабженцы, а не что мы придумали.

Что умеет:
    python src/tools/wordstat.py --top "прокладка п35"     # топ фраз и частотность
    python src/tools/wordstat.py --regions "прокладки гост 28919"  # по регионам
    python src/tools/wordstat.py --core                    # ядро по всем позициям
    python src/tools/wordstat.py --core --refresh          # игнорировать кэш

Кэш: docs/seo/wordstat-cache.json (дата + ответы). Повторный запуск не тратит квоту.
Квота сервиса — 100 запросов в час, поэтому ядро собирается один раз.

Ключ: первая строка D:\\dev\\УНГС\\.secrets\\yandex cloud.txt (API-ключ сервисного
аккаунта) или переменная WORDSTAT_API_KEY.
Методы и адреса взяты из proto yandex/cloud/searchapi/v2/wordstat_service.proto:
    POST /v2/wordstat/topRequests   (GetTop)
    POST /v2/wordstat/regions       (GetRegionsDistribution)
    POST /v2/wordstat/getRegionsTree (GetRegionsTree)
Только стандартная библиотека Python.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

API = "https://searchapi.api.cloud.yandex.net/v2/wordstat"
KEY_FILE = pathlib.Path(r"D:\dev\УНГС\.secrets\yandex cloud.txt")
SITE = pathlib.Path(__file__).resolve().parent.parent.parent   # корень site/
CACHE = pathlib.Path(r"D:\dev\УНГС\docs\seo\wordstat-cache.json")

REGION_RU = "225"
REGION_URAL = "52"
REGION_CHELYABINSK_OBL = "11225"
REGION_CHELYABINSK = "56"


def api_key() -> str:
    env = os.environ.get("WORDSTAT_API_KEY", "").strip()
    if env:
        return env
    if not KEY_FILE.is_file():
        sys.exit(f"нет файла с ключом: {KEY_FILE}")
    for line in KEY_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if line:
            return line
    sys.exit("файл с ключом пустой")


def call(method: str, body: dict) -> dict:
    req = urllib.request.Request(f"{API}/{method}", data=json.dumps(body).encode(), method="POST")
    req.add_header("Authorization", "Api-Key " + api_key())
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        text = exc.read().decode("utf-8", "replace")
        if exc.code == 429:
            sys.exit("квота сервиса исчерпана (100 запросов в час) — повторите позже")
        sys.exit(f"Wordstat ответил {exc.code}: {text[:300]}")
    except Exception as exc:  # noqa: BLE001
        sys.exit(f"нет связи с Wordstat: {exc}")


# ------------------------------------------------------------------ кэш
def load_cache() -> dict:
    if CACHE.is_file():
        try:
            return json.loads(CACHE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"updated": "", "top": {}, "regions": {}, "tree": {}}


def save_cache(cache: dict) -> None:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    cache["updated"] = dt.date.today().isoformat()
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")


def cached(cache: dict, bucket: str, key: str, factory, refresh: bool):
    if not refresh and key in (cache.get(bucket) or {}):
        return cache[bucket][key], True
    value = factory()
    if not isinstance(cache.get(bucket), dict):
        cache[bucket] = {}
    cache[bucket][key] = value
    save_cache(cache)
    time.sleep(0.4)   # не долбить сервис
    return value, False


# ------------------------------------------------------------------ команды
def top(phrase: str, cache: dict, refresh: bool, num: int = 50, regions: list[str] | None = None) -> dict:
    key = f"{phrase}|{','.join(regions or [])}"
    body = {"phrase": phrase, "numPhrases": num, "regions": regions or [REGION_RU]}
    data, was_cached = cached(cache, "top", key, lambda: call("topRequests", body), refresh)
    return data


def regions_map(phrase: str, cache: dict, refresh: bool) -> dict:
    data, _ = cached(cache, "regions", phrase, lambda: call("regions", {"phrase": phrase}), refresh)
    return data


def regions_tree(cache: dict, refresh: bool) -> dict:
    data, _ = cached(cache, "tree", "all", lambda: call("getRegionsTree", {}), refresh)
    return data


def show_top(phrase: str, cache: dict, refresh: bool) -> None:
    data = top(phrase, cache, refresh)
    total = int(data.get("totalCount") or 0)
    print(f"\n«{phrase}» — частотность за 30 дней: {total}")
    rows = [(r.get("phrase"), int(r.get("count") or 0)) for r in data.get("results", [])]
    if not rows:
        print("   фраз с этой основой не найдено")
    for name, count in sorted(rows, key=lambda x: -x[1])[:25]:
        print(f"   {count:>7}  {name}")


def show_regions(phrase: str, cache: dict, refresh: bool) -> None:
    data = regions_map(phrase, cache, refresh)
    rows = [(r.get("region"), int(r.get("count") or 0)) for r in data.get("results", [])]
    if not rows:
        print(f"«{phrase}»: по регионам данных нет")
        return
    total = sum(c for _, c in rows)
    print(f"\n«{phrase}» — по регионам, всего {total}")
    names = region_names(cache, refresh)
    for rid, count in sorted(rows, key=lambda x: -x[1])[:20]:
        print(f"   {count:>7}  {names.get(str(rid), rid)}")


def region_names(cache: dict, refresh: bool) -> dict[str, str]:
    tree = regions_tree(cache, refresh)
    flat: dict[str, str] = {}

    def walk(items):
        for item in items or []:
            rid, label = str(item.get("id", "")), str(item.get("label", ""))
            if rid:
                flat[rid] = label
            walk(item.get("children"))

    walk(tree.get("regions"))
    return flat


# ------------------------------------------------------------------ ядро
def codes_from_stock() -> list[str]:
    """Обозначения из остатков: П23, Пф1, БХ152… — основа ядра."""
    stock = SITE / "data" / "stock.json"
    if not stock.is_file():
        return []
    items = json.loads(stock.read_text(encoding="utf-8")).get("items", {})
    return sorted({key.split("|")[0] for key in items})


GENERIC = [
    # группа: тип и форма
    ("форма", "восьмиугольная прокладка"),
    ("форма", "прокладка фланцевая"),
    ("форма", "прокладка фланцевая гост"),
    ("форма", "прокладка металлическая фланцевая"),
    ("тип", "прокладки гост 28919"),
    ("тип", "гост 28919-91"),
    ("тип", "прокладки пф"),
    ("тип", "прокладки бх"),
    ("тип", "прокладка кольцевая фланцевая"),
    # сталь
    ("сталь", "прокладка нержавеющая фланцевая"),
    ("сталь", "прокладка 12х18н9т"),
    # отрасль
    ("отрасль", "прокладка api 6a"),
    ("отрасль", "прокладки для нефтегазового оборудования"),
    ("отрасль", "прокладка фонтанной арматуры"),
    ("отрасль", "прокладки для фланцев трубопровода"),
    # изготовление
    ("изготовление", "изготовление прокладок"),
    ("изготовление", "прокладки по чертежам"),
    ("изготовление", "прокладки на заказ по чертежам"),
    # целевой кластер: фланцевые соединения (наша ниша, мусора меньше, чем в «прокладках»)
    ("фланцы", "прокладки для фланцев"),
    ("фланцы", "прокладка фланцевого соединения"),
    ("фланцы", "прокладки для фланцевых соединений"),
    ("фланцы", "прокладки для фланцевых соединений гост"),
    ("фланцы", "прокладка стальная фланцевая"),
    # покупка и гео
    ("покупка", "прокладки гост 28919 купить"),
    ("гео", "прокладки челябинск"),
    ("гео", "прокладки купить челябинск"),
    # чего не таргетируем — здесь только для контроля, в работу не идёт
    ("не_наше", "прокладки"),
    ("не_наше", "гигиенические прокладки"),
    ("не_наше", "прокладки купить"),
    ("не_наше", "прокладка гбц"),
]


def build_core(cache: dict, refresh: bool) -> None:
    codes = codes_from_stock()
    phrases: list[tuple[str, str, str]] = []   # (группа, фраза, что это)
    for code in codes:
        phrases.append(("обозначение", f"прокладка {code.lower()}", code))
    for group, phrase in GENERIC:
        phrases.append((group, phrase, ""))

    out: list[dict] = []
    for i, (group, phrase, code) in enumerate(phrases, 1):
        data = top(phrase, cache, refresh)
        total = int(data.get("totalCount") or 0)
        results = [(r.get("phrase"), int(r.get("count") or 0)) for r in data.get("results", [])]
        out.append({
            "group": group, "phrase": phrase, "code": code,
            "total": total, "top": sorted(results, key=lambda x: -x[1])[:8],
        })
        print(f"[{i}/{len(phrases)}] {group:12} {phrase:42} {total:>7}")

    core_file = pathlib.Path(r"D:\dev\УНГС\docs\seo\wordstat-core.json")
    core_file.parent.mkdir(parents=True, exist_ok=True)
    core_file.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nядро сохранено: {core_file}")
    hits = [r for r in out if r["total"] > 0]
    print(f"фраз с ненулевой частотностью: {len(hits)} из {len(out)}")
    print("топ-10 по частотности:")
    for r in sorted(out, key=lambda x: -x["total"])[:10]:
        print(f"   {r['total']:>7}  {r['phrase']}")


# ------------------------------------------------------------------ документ
# Куда ведёт каждая общая фраза: страница, статус, чем закрыта.
# Статусы: "ok" — страница отвечает на запрос, "частично" — отвечает наполовину,
# "дыра" — страницы нет.
MAPPING: dict[str, tuple[str, str, str]] = {
    "восьмиугольная прокладка": ("prokladki-p.html", "ok", "хаб серии П: «восьмиугольное сечение» в H1"),
    "прокладка фланцевая": ("prokladki-flancevye.html", "ok", "страница SITE-91 (17.12)"),
    "прокладка фланцевая гост": ("prokladki-flancevye.html", "ok", "страница SITE-91 (17.12)"),
    "прокладка металлическая фланцевая": ("prokladki-flancevye.html", "ok", "страница SITE-91 (17.12)"),
    "прокладки гост 28919": ("price.html", "частично", "прайс отвечает, но это таблица без текста"),
    "гост 28919-91": ("prokladki-p.html", "частично", "стандарт упомянут везде, отдельной страницы про ГОСТ нет"),
    "прокладки пф": ("prokladki-pf.html", "ok", "своя страница типа"),
    "прокладки бх": ("prokladki-bx.html", "ok", "своя страница типа"),
    "прокладка кольцевая фланцевая": ("prokladki-flancevye.html", "ok", "страница SITE-91 (17.12)"),
    "прокладка нержавеющая фланцевая": ("—", "дыра", "исполнение К1/К3 не имеет своей страницы"),
    "прокладка 12х18н9т": ("—", "дыра", "марка стали только в текстах прайса"),
    "прокладка api 6a": ("—", "дыра", "API 6A на сайте не упоминается ни разу"),
    "прокладки для нефтегазового оборудования": ("index.html", "частично", "главная про нефтегаз, но без отдельного текста"),
    "прокладка фонтанной арматуры": ("—", "дыра", "нет страницы и нет слов"),
    "прокладки для фланцев трубопровода": ("prokladki-flancevye.html", "ok", "страница SITE-91 (17.12)"),
    "изготовление прокладок": ("custom.html", "частично", "H1 «Изготовление по чертежам заказчика», слова «прокладок» в H1 нет"),
    "прокладки по чертежам": ("custom.html", "ok", "страница ровно про это"),
    "прокладки на заказ по чертежам": ("custom.html", "ok", "та же страница"),
    "прокладки гост 28919 купить": ("price.html", "ok", "прайс с ценами и наличием"),
    "прокладки челябинск": ("contacts.html", "частично", "город есть в контактах и подвале, отдельной страницы нет"),
    "прокладки купить челябинск": ("price.html", "частично", "цена есть, города на странице нет"),
    "прокладки для фланцев": ("prokladki-flancevye.html", "ok", "ядро ниши: страница SITE-91 (17.12)"),
    "прокладка фланцевого соединения": ("prokladki-flancevye.html", "ok", "страница SITE-91 (17.12)"),
    "прокладки для фланцевых соединений": ("prokladki-flancevye.html", "ok", "страница SITE-91 (17.12)"),
    "прокладки для фланцевых соединений гост": ("prokladki-flancevye.html", "ok", "страница SITE-91 (17.12)"),
    "прокладка стальная фланцевая": ("prokladki-flancevye.html", "ok", "страница SITE-91 (17.12)"),
}

TRANSLIT = {"П": "p", "ф": "f", "Б": "b", "Х": "h", "К": "k"}


def page_for_code(code: str) -> str:
    slug = "".join(TRANSLIT.get(ch, ch) for ch in code).lower()
    if (SITE / f"prokladka-{slug}.html").is_file():
        return f"prokladka-{slug}.html"
    if code.startswith("Пф"):
        return "prokladki-pf.html"
    if code.startswith("БХ"):
        return "prokladki-bx.html"
    return "prokladki-p.html"


def build_doc(cache: dict, refresh: bool) -> None:
    core_file = pathlib.Path(r"D:\dev\УНГС\docs\seo\wordstat-core.json")
    if not core_file.is_file():
        sys.exit("сначала соберите ядро: python src/tools/wordstat.py --core")
    core = json.loads(core_file.read_text(encoding="utf-8"))
    today = dt.date.today().strftime("%d.%m.%Y")

    codes = [r for r in core if r["group"] == "обозначение"]
    generic = [r for r in core if r["group"] not in ("обозначение", "не_наше")]
    not_ours = [r for r in core if r["group"] == "не_наше"]

    cov_ok = cov_part = hole = 0
    for r in generic:
        _page, status, _note = MAPPING.get(r["phrase"], ("—", "дыра", "не размечено"))
        if status == "ok":
            cov_ok += r["total"]
        elif status == "частично":
            cov_part += r["total"]
        else:
            hole += r["total"]
    codes_total = sum(r["total"] for r in codes)
    generic_total = sum(r["total"] for r in generic)

    lines: list[str] = []
    add = lines.append
    add("# Семантика: что ищут заказчики (SITE-89)")
    add("")
    add(f"Данные Вордстата через Wordstat API, регион — Россия, период — последние 30 дней, "
        f"снято {today}. Частотность — это показы запроса в Яндексе, а не гарантия клика.")
    add("")
    add("Пересобрать: `python src/tools/wordstat.py --core`, затем `--doc`.")
    add("")
    add("## Итог в цифрах")
    add("")
    add(f"- спрос по **точным обозначениям** ({len(codes)} запросов) — {codes_total} показов/мес;")
    add(f"- спрос по **общим запросам** ({len(generic)} запросов) — {generic_total} показов/мес;")
    covered = cov_ok + cov_part
    add(f"- из общих запросов закрыто страницами: {covered} ({covered * 100 // max(generic_total, 1)}%), "
        f"из них полноценно — {cov_ok};")
    add(f"- **не закрыто совсем: {hole} показов/мес** — это и есть список дыр ниже.")
    add("")
    add("## Точные обозначения")
    add("")
    add("| Запрос | Показов/мес | Страница | Лучшие фразы из Вордстата |")
    add("|---|---:|---|---|")
    for r in sorted(codes, key=lambda x: -x["total"]):
        best = "; ".join(f"{p} — {c}" for p, c in r["top"][:2]) or "—"
        add(f"| {r['phrase']} | {r['total']} | {page_for_code(r['code'])} | {best} |")
    add("")
    add("## Общие запросы и покрытие")
    add("")
    for group in ("фланцы", "форма", "тип", "сталь", "отрасль", "изготовление", "покупка", "гео"):
        rows = [r for r in generic if r["group"] == group]
        if not rows:
            continue
        add(f"### {group.capitalize()}")
        add("")
        add("| Запрос | Показов/мес | Страница | Статус | Заметка |")
        add("|---|---:|---|---|---|")
        for r in sorted(rows, key=lambda x: -x["total"]):
            page, status, note = MAPPING.get(r["phrase"], ("—", "дыра", "не размечено"))
            mark = {"ok": "✅ есть", "частично": "🟡 наполовину", "дыра": "❌ нет"}[status]
            add(f"| {r['phrase']} | {r['total']} | {page} | {mark} | {note} |")
        add("")
    add("## Чего не таргетируем — и почему")
    add("")
    add("Голое слово «прокладки» — это не наш запрос. Там женская гигиена, автозапчасти")
    add("и всё подряд, и любая попытка за него бороться притащит мусорный трафик.")
    add("Эти фразы не должны попадать ни в `title`, ни в `H1`, ни в текст, ни в рекламу:")
    add("")
    add("| Запрос | Показов/мес | Что там на самом деле |")
    add("|---|---:|---|")
    for r in not_ours:
        what = {"прокладки": "гигиена, автозапчасти, сантехника",
                "гигиенические прокладки": "женская гигиена",
                "прокладки купить": "розница, гигиена",
                "прокладка гбц": "авторемонт"}.get(r["phrase"], "не наше")
        add(f"| {r['phrase']} | {r['total']} | {what} |")
    add("")
    add("Правило: слово «прокладка» у нас всегда с уточнителем — фланцевая, для фланцевых")
    add("соединений, по ГОСТ 28919-91, стальная, для нефтегазового оборудования.")
    add("")
    add("## Дыры, из-за которых мы теряем спрос")
    add("")
    holes = [r for r in generic if MAPPING.get(r["phrase"], ("", "дыра", ""))[1] == "дыра"]
    for r in sorted(holes, key=lambda x: -x["total"]):
        add(f"- **{r['phrase']}** — {r['total']} показов/мес.")
    add("")
    add("Задачи по дырам — в `BACKLOG.md` (SITE-91…93).")
    add("")
    add("## Замечания, чтобы не обманываться цифрами")
    add("")
    add("- «Прокладка фланцевая» (8102) — запрос широкий: в нём автомобильные, сантехнические")
    add("  и паронитовые прокладки. Гнаться за ним бессмысленно, но зонтичная страница нужна:")
    add("  она собирает длинный хвост и объясняет, чем наше изделие отличается.")
    add("- Точные обозначения дают мало показов (единицы–десятки в месяц), зато это")
    add("  готовый к покупке человек: он уже знает «П35». Один такой визит дороже ста общих.")
    add("- Объём спроса проверен по России; по Челябинской области он меньше в разы,")
    add("  но и конкуренция там ниже — для карточки в Картах это плюс.")

    out = pathlib.Path(r"D:\dev\УНГС\docs\SEMANTICS.md")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"готово: {out}")
    print(f"точные обозначения: {codes_total} показов/мес, общие: {generic_total}, "
          f"не закрыто: {hole}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", metavar="ФРАЗА")
    ap.add_argument("--regions", metavar="ФРАЗА")
    ap.add_argument("--core", action="store_true")
    ap.add_argument("--doc", action="store_true")
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()

    cache = load_cache()
    if args.top:
        show_top(args.top, cache, args.refresh)
    elif args.regions:
        show_regions(args.regions, cache, args.refresh)
    elif args.core:
        build_core(cache, args.refresh)
    elif args.doc:
        build_doc(cache, args.refresh)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
