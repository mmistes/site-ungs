#!/usr/bin/env python3
"""Сборка встроенных шрифтов (assets/fonts.css).

Зачем: шрифт, который грузится файлом, браузер может не успеть применить и показать
страницу системным — тогда одна страница выглядит одним шрифтом, другая другим,
и «размер текста около лого» меняется при переходах. Встроенный в CSS шрифт
(data: URI) доступен в момент разбора стилей, поэтому подмены не бывает никогда.

Что делает:
  1. скачивает исходные PT Sans (Regular/Bold) и JetBrains Mono с репозитория Google Fonts;
  2. вырезает только нужные символы (латиница, кириллица, пунктуация, №, ₽, тире);
  3. убирает хинтинг (современные браузеры его почти не используют, а весит он больше
     половины файла) и сжимает в woff2;
  4. пишет assets/fonts.css с @font-face и data: URI.

Требуется: pip install fonttools brotli
Запуск (из папки site/):
    python src/tools/build_fonts.py

Пересобирать нужно только если меняется шрифт или набор символов.
"""

import base64
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

SITE = Path(__file__).resolve().parents[2]
OUT = SITE / "assets" / "fonts.css"

GOOGLE = "https://raw.githubusercontent.com/google/fonts/main/ofl"

UNICODES = ",".join([
    "U+0020-007E",   # латиница, цифры, базовая пунктуация
    "U+00A0",        # неразрывный пробел
    "U+00AB", "U+00BB",          # кавычки-ёлочки
    "U+00B7",                    # средняя точка
    "U+0400-045F", "U+0490-0491",  # кириллица
    "U+2013", "U+2014",          # короткое и длинное тире
    "U+2018-201D",               # типографские кавычки
    "U+2026",                    # многоточие
    "U+2116",                    # №
    "U+2122",                    # ™
    "U+20BD",                    # ₽
    "U+0301",                    # знак ударения
    # символы, встречающиеся в текстах сайта — иначе их рисует системный шрифт
    "U+00A9",                   # ©
    "U+00B0",                   # градус °
    "U+00B1",                   # плюс-минусы ±
    "U+00D7",                   # знак умножения ×
    "U+2032",                   # минута угла ′
    "U+2082",                   # нижний индекс 2 (H₂ и т. п.)
    "U+2190", "U+2192",        # стрелки ← →
    "U+2212",                   # знак минус −
    "U+2264",                   # меньше или равно ≤
    "U+2715",                   # крестик закрытия ✕
])

FONTS = [
    # (файл на Google Fonts, начертание в CSS, имя для @font-face)
    ("ptsans/PT_Sans-Web-Regular.ttf", 400, "'PT Sans'"),
    ("ptsans/PT_Sans-Web-Bold.ttf", 700, "'PT Sans'"),
    ("jetbrainsmono/JetBrainsMono%5Bwght%5D.ttf", 400, "'JetBrains Mono'"),
]


def run(*args: str) -> None:
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"ошибка: {' '.join(args)}\n{result.stderr[:800]}")


def build_one(remote: str, workdir: Path) -> bytes:
    src = workdir / "src.ttf"
    urllib.request.urlretrieve(f"{GOOGLE}/{remote}", src)

    # переменный шрифт приводим к одному весу, иначе в woff2 тащится вся шкала
    if "[wght]" in remote:
        static = workdir / "static.ttf"
        run(sys.executable, "-m", "fontTools.varLib.instancer", str(src), "wght=400",
            "--output", str(static))
        src = static

    out = workdir / "out.woff2"
    run(sys.executable, "-m", "fontTools.subset", str(src),
        f"--unicodes={UNICODES}", "--flavor=woff2", "--no-hinting",
        "--layout-features=kern,liga", f"--output-file={out}")
    return out.read_bytes()


def main() -> None:
    blocks = [
        "/* Шрифты встроены как data: URI — подмены на ходу быть не может.\n"
        "   Файл собран скриптом src/tools/build_fonts.py, вручную не править. */\n"
    ]
    total = 0
    with tempfile.TemporaryDirectory() as tmp:
        for remote, weight, family in FONTS:
            data = build_one(remote, Path(tmp))
            total += len(data)
            b64 = base64.b64encode(data).decode("ascii")
            blocks.append(
                f"@font-face{{font-family:{family};font-style:normal;font-weight:{weight};"
                f"font-display:block;src:url(data:font/woff2;base64,{b64}) format('woff2')}}"
            )
            print(f"  {family} {weight}: {len(data) // 1024} КБ")

    OUT.write_text("\n".join(blocks) + "\n", encoding="utf-8", newline="\n")
    print(f"готово: {OUT.relative_to(SITE)} · {OUT.stat().st_size // 1024} КБ · "
          f"шрифтов {total // 1024} КБ до base64")


if __name__ == "__main__":
    main()
