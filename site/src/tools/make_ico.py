#!/usr/bin/env python3
"""Сборка favicon.ico из готовых PNG.

Зачем отдельный скрипт: favicon.ico должен содержать РАЗНЫЕ картинки для разных
размеров — на 16 и 32 буквы не читаются, поэтому там только кольцо, а с 48 уже
можно знак. Pillow так не умеет: он уменьшает один исходник во все размеры.
Здесь кадры берутся как есть, по одному PNG на размер.

Формат ICO простой: 6 байт заголовка, затем по 16 байт описания на кадр,
затем данные кадров. Внутри кадра допустим PNG (так делают все современные
браузеры и Windows начиная с Vista).

Запуск (из папки site/):
    python src/tools/make_ico.py 16=путь.png 32=путь.png 48=путь.png
    python src/tools/make_ico.py --out favicon.ico 16=a.png 32=b.png
"""

import struct
import sys
from pathlib import Path

from PIL import Image


def build(frames: dict[int, Path], target: Path) -> None:
    entries = []
    for size in sorted(frames):
        img = Image.open(frames[size])
        if img.size != (size, size):
            raise SystemExit(f"{frames[size]}: ожидался {size}×{size}, а внутри {img.size}")

        import io

        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        entries.append((size, buf.getvalue()))

    header = struct.pack("<HHH", 0, 1, len(entries))   # reserved, тип 1 = иконка, число кадров
    directory, body, offset = b"", b"", 6 + 16 * len(entries)

    for size, data in entries:
        directory += struct.pack(
            "<BBBBHHII",
            size if size < 256 else 0,      # ширина (0 = 256)
            size if size < 256 else 0,      # высота
            0,                              # цветов в палитре
            0,                              # резерв
            1,                              # плоскостей
            32,                             # бит на пиксель
            len(data),
            offset,
        )
        body += data
        offset += len(data)

    target.write_bytes(header + directory + body)
    print(f"{target.name}: кадры {', '.join(str(s) for s, _ in entries)} · "
          f"{target.stat().st_size // 1024} КБ")


def main() -> None:
    args = sys.argv[1:]
    target = Path("favicon.ico")
    frames: dict[int, Path] = {}

    if "--out" in args:
        i = args.index("--out")
        target = Path(args[i + 1])
        del args[i:i + 2]

    for arg in args:
        if "=" not in arg:
            raise SystemExit(f"не понял аргумент {arg!r}; нужно вида 16=путь.png")
        size, path = arg.split("=", 1)
        frames[int(size)] = Path(path)

    if not frames:
        raise SystemExit(__doc__)

    build(frames, target)


if __name__ == "__main__":
    main()
