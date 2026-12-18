#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Метрика УНГС: сводка по счётчику без захода в интерфейс.

Что показывает:
  1. Визиты и посетители по дням за период.
  2. Источники визитов (поиск, прямой заход, ссылки, соцсети).
  3. Поисковые системы и запросы (запросы — только если Метрика связана с Вебмастером).
  4. Устройства и города.
  5. Страницы входа: с чего начинают.
  6. Цели: сколько раз достигнута каждая (заявка = цель lead).
  7. Техническое: включён ли Вебвизор и какие цели заведены.

Запуск (из папки site/):
    python src/tools/metrika.py              # последние 30 дней
    python src/tools/metrika.py --days 7     # последняя неделя
    python src/tools/metrika.py --days 90

Токен берётся из D:\\dev\\УНГС\\.secrets\\metrica.txt (в git не попадает)
или из переменной окружения METRIKA_TOKEN. Номер счётчика — из src/data/site.json.
Только стандартная библиотека. Токен нигде не печатается.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import re
import sys
import urllib.parse
import urllib.request

API = "https://api-metrika.yandex.net"
TOKEN_FILE = pathlib.Path(r"D:\dev\УНГС\.secrets\metrica.txt")
SITE_JSON = pathlib.Path(__file__).resolve().parent.parent / "data" / "site.json"   # src/data/site.json


def token() -> str:
    env = os.environ.get("METRIKA_TOKEN", "").strip()
    if env:
        return env
    if not TOKEN_FILE.is_file():
        sys.exit(f"нет файла с токеном: {TOKEN_FILE}")
    text = TOKEN_FILE.read_text(encoding="utf-8", errors="replace")
    # Сначала токен вида y0_… (так Яндекс выдаёт с 2023 года). ClientID и Client secret
    # лежат в том же файле и тоже длинные, поэтому 32-символьные строки берём только
    # как запасной вариант — иначе вместо токена подставится идентификатор приложения.
    m = re.search(r"y0_[A-Za-z0-9_\-]{20,}", text)
    if m:
        return m.group(0)
    legacy = re.search(r"[0-9a-f]{32}", text)
    if legacy:
        return legacy.group(0)
    sys.exit("в файле не нашёлся токен")


def counter_id() -> int:
    if not SITE_JSON.is_file():
        return 115027702
    try:
        data = json.loads(SITE_JSON.read_text(encoding="utf-8"))
        return int(str(data.get("metrika") or 115027702))
    except (ValueError, json.JSONDecodeError):
        return 115027702


def call(path: str, params: dict | None = None) -> dict:
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url)
    req.add_header("Authorization", "OAuth " + token())
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:300]
        sys.exit(f"Метрика ответила {exc.code}: {body}")
    except Exception as exc:  # noqa: BLE001
        sys.exit(f"не смог связаться с Метрикой: {exc}")


def table(rows: list[tuple], limit: int = 12) -> None:
    if not rows:
        print("   данных пока нет")
        return
    width = max(len(str(r[0])) for r in rows[:limit])
    for name, *values in rows[:limit]:
        print(f"   {str(name):<{width}}  " + "  ".join(str(v) for v in values))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    args = ap.parse_args()

    cid = counter_id()
    today = dt.date.today()
    date1 = (today - dt.timedelta(days=args.days - 1)).isoformat()
    date2 = today.isoformat()

    info = call(f"/management/v1/counter/{cid}")["counter"]
    print("=" * 74)
    print(f"МЕТРИКА · {info.get('name')} · счётчик {cid} · сайт {info.get('site')}")
    print(f"период: {date1} … {date2} ({args.days} дн.) · сегодня {date2}")
    print("=" * 74)

    base = {"ids": cid, "date1": date1, "date2": date2, "accuracy": "full"}

    # 1. итоги и динамика
    totals = call("/stat/v1/data", {**base,
                                    "metrics": "ym:s:visits,ym:s:users,ym:s:pageviews,ym:s:bounceRate,ym:s:avgVisitDurationSeconds"})
    t = totals.get("totals") or []
    if t and isinstance(t[0], list):
        t = t[0]
    print("\n1. ИТОГИ")
    if t and any(t):
        print(f"   визитов {int(t[0])}, посетителей {int(t[1])}, просмотров {int(t[2])}, "
              f"отказов {t[3]:.0f}%, средняя длительность {int(t[4])} с")
    else:
        print("   визитов нет — за период счётчик не зафиксировал ни одного захода")

    daily = call("/stat/v1/data", {**base,
                                   "metrics": "ym:s:visits", "dimensions": "ym:s:date",
                                   "sort": "ym:s:date"})
    days = []
    for row in daily.get("data", []):
        dims = row.get("dimensions") or []
        metrics = row.get("metrics") or []
        if dims and metrics:
            label = (dims[0].get("name") or dims[0].get("id") or "")[:10]
            days.append((label, int(metrics[0])))
    print("\n   по дням:")
    table(days, limit=args.days)

    # 2. источники
    print("\n2. ИСТОЧНИКИ")
    src = call("/stat/v1/data", {**base, "metrics": "ym:s:visits",
                                 "dimensions": "ym:s:lastsignTrafficSource", "sort": "-ym:s:visits"})
    table([(r["dimensions"][0].get("name", "?"), int(r["metrics"][0])) for r in src.get("data", [])])

    # 3. поисковые системы и запросы
    print("\n3. ПОИСК")
    engines = call("/stat/v1/data", {**base, "metrics": "ym:s:visits",
                                     "dimensions": "ym:s:searchEngine", "sort": "-ym:s:visits"})
    table([(r["dimensions"][0].get("name", "?"), int(r["metrics"][0])) for r in engines.get("data", [])])
    phrases = call("/stat/v1/data", {**base, "metrics": "ym:s:visits",
                                     "dimensions": "ym:s:searchPhrase", "sort": "-ym:s:visits"})
    rows = [(r["dimensions"][0].get("name", "(не определён)"), int(r["metrics"][0]))
            for r in phrases.get("data", [])]
    if rows:
        table(rows)
    else:
        print("   запросов нет: либо переходов из поиска ещё не было,")
        print("   либо Метрика не связана с Вебмастером (тогда фразы не подтягиваются)")

    # 4. устройства и города
    print("\n4. УСТРОЙСТВА И ГЕО")
    devices = call("/stat/v1/data", {**base, "metrics": "ym:s:visits",
                                     "dimensions": "ym:s:deviceCategory", "sort": "-ym:s:visits"})
    table([(r["dimensions"][0].get("name", "?"), int(r["metrics"][0])) for r in devices.get("data", [])])
    geo = call("/stat/v1/data", {**base, "metrics": "ym:s:visits",
                                 "dimensions": "ym:s:regionArea", "sort": "-ym:s:visits"})
    table([(r["dimensions"][0].get("name", "?"), int(r["metrics"][0])) for r in geo.get("data", [])])

    # 5. страницы входа и просмотренные
    print("\n5. СТРАНИЦЫ")
    for title, dim in (("вход", "ym:s:startURLPath"), ("просмотры", "ym:pv:URLPath")):
        path = "/stat/v1/data" if dim.startswith("ym:s:") else "/stat/v1/data"
        metrics = "ym:s:visits" if dim.startswith("ym:s:") else "ym:pv:pageviews"
        res = call(path, {**base, "metrics": metrics, "dimensions": dim, "sort": f"-{metrics}"})
        print(f"   {title}:")
        rows = [((r["dimensions"][0].get("name") or r["dimensions"][0].get("id") or "?"), int(r["metrics"][0]))
                for r in res.get("data", [])]
        for name, value in rows[:8]:
            print(f"     {name} — {value}")

    # 6. цели
    print("\n6. ЦЕЛИ")
    goals = call(f"/management/v1/counter/{cid}/goals").get("goals", [])
    if not goals:
        print("   цели не заведены — заявки не считаются")
    else:
        metrics = ",".join(f"ym:s:goal{g['id']}reaches" for g in goals)
        res = call("/stat/v1/data", {**base, "metrics": metrics})
        totals_goals = res.get("totals") or []
        if totals_goals and isinstance(totals_goals[0], list):
            totals_goals = totals_goals[0]
        for goal, value in zip(goals, totals_goals):
            mark = " (заявка)" if goal.get("name", "").lower().startswith("lead") else ""
            print(f"   {goal.get('name')}{mark}: {int(value)} достижений · тип {goal.get('type')}")

    # 7. техническое
    print("\n7. НАСТРОЙКИ СЧЁТЧИКА")
    print(f"   Вебвизор: {'включён' if info.get('webvisor', {}).get('enabled') else 'выключен'}")
    print(f"   Электронная коммерция: {'да' if info.get('ecommerce') else 'нет'}")
    print(f"   Часовой пояс: {info.get('time_zone_name')} ({info.get('time_zone_offset')})")
    print(f"   Код счётчика: {info.get('code_options', {}).get('async') and 'асинхронный' or 'обычный'}")
    print(f"   Связан с Метрикой-аудиторией: {'да' if info.get('metrica_audience') else '—'}")
    print()


if __name__ == "__main__":
    main()
