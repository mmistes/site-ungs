#!/usr/bin/env python3
"""Подтверждение прав в Яндекс.Вебмастере одной командой.

Что делает:
  1. кладёт код в site.json (поле yandex_verification);
  2. пересобирает сайт;
  3. выкладывает обновлённые HTML и sitemap на хостинг по FTP;
  4. проверяет снаружи, что метатег виден на живом сайте.

Запуск (из папки site/):
    python src/tools/set_verify.py a1b2c3d4e5f6g7h8      # поставить код
    python src/tools/set_verify.py --clear                # убрать код
    python src/tools/set_verify.py a1b2 --no-upload        # только собрать

Код берётся в Вебмастере: Добавить сайт → https://ungs-ural.ru → способ «Метатег».
"""
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

SITE = Path(__file__).resolve().parents[2]           # site/
SECRETS = SITE.parent / ".secrets" / "timeweb.txt"
DOMAIN = "https://ungs-ural.ru"


def read_site():
    path = SITE / "src" / "data" / "site.json"
    return path, json.loads(path.read_text(encoding="utf-8"))


def write_site(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8", newline="\n")


def ftp_session():
    import ftplib
    conf = {}
    for line in SECRETS.read_text(encoding="utf-8", errors="replace").splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            conf[key.strip().lower()] = value.strip()
    ftp = ftplib.FTP()
    ftp.connect(conf["хост"].replace(":21", ""), 21, timeout=30)
    ftp.login(conf["логин"], conf["пароль"])
    ftp.cwd("/ungs/public_html")
    return ftp


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    code = "" if "--clear" in sys.argv else (args[0] if args else "")
    if not code and "--clear" not in sys.argv:
        print("нужен код подтверждения из Вебмастера"); return 2

    path, data = read_site()
    if code:
        data["yandex_verification"] = code
    else:
        data.pop("yandex_verification", None)
    write_site(path, data)

    build = subprocess.run([sys.executable, str(SITE / "src" / "build.py")],
                           cwd=SITE, capture_output=True, text=True)
    print(build.stdout.strip().splitlines()[0] if build.stdout else "сборка без вывода")
    if build.returncode:
        print(build.stderr[-500:]); return 1

    if "--no-upload" in sys.argv:
        return 0

    ftp = ftp_session()
    files = sorted(p.name for p in SITE.glob("*.html")) + ["sitemap.xml", "robots.txt"]
    sent = 0
    for name in files:
        with (SITE / name).open("rb") as fh:
            ftp.storbinary("STOR " + name, fh)
            sent += 1
    ftp.quit()
    print(f"выложено файлов: {sent}")

    html = urllib.request.urlopen(DOMAIN + "/", timeout=20).read().decode("utf-8", "replace")
    if code:
        found = re.search(r'<meta name="yandex-verification" content="([^"]+)"', html)
        print("метатег на живом сайте:", found.group(1) if found else "НЕ НАЙДЕН")
    else:
        print("метатег убран с живого сайта:", "yandex-verification" not in html)
    return 0


if __name__ == "__main__":
    sys.exit(main())
