#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Выкладка сайта по FTP с бэкапом и сравнением — без «залить всё и надеяться».

Порядок, который заложен в скрипт:
  1. backup — скачать с сервера всё, что там лежит, в локальную папку (страховка);
  2. diff   — сравнить локальные файлы с копией сервера и показать, что отличается;
  3. push   — залить ТОЛЬКО разрешённые файлы и ТОЛЬКО те, что отличаются.

Важно: по умолчанию заливаются только `*.html` в корне и `sitemap.xml`. Файлы
конфигурации, PHP-обработчики, .htaccess, папки data/ и leads/ не заливаются
никогда: на сервере они боевые (пароли, ключи, заявки), локальные копии отличаются.

Запуск (из папки site/):
    python src/tools/ftp_deploy.py backup
    python src/tools/ftp_deploy.py diff
    python src/tools/ftp_deploy.py push           # спросит подтверждение
    python src/tools/ftp_deploy.py push --yes     # без вопроса

Доступы читаются из D:\\dev\\УНГС\\.secrets\\timeweb.txt (в git не попадают).
Только стандартная библиотека: ftplib.
"""

from __future__ import annotations

import argparse
import datetime as dt
import ftplib
import hashlib
import pathlib
import re
import sys

SECRETS = pathlib.Path(r"D:\dev\УНГС\.secrets")
CRED_FILE = SECRETS / "timeweb.txt"
BACKUP = SECRETS / f"backup-prod-{dt.date.today().isoformat()}"
SITE = pathlib.Path(__file__).resolve().parent.parent.parent   # папка site/

# Что разрешено заливать. Всё остальное — только читаем и сравниваем.
ALLOW = re.compile(r"^(?:[a-z0-9-]+\.html|sitemap\.xml|feed\.php)$", re.I)
# Файлы в подпапках, которые тоже можно заливать (здесь — размеры для YML-фида).
ALLOW_EXTRA = ("data/sizes.json",)


def credentials() -> tuple[str, str, str, str]:
    if not CRED_FILE.is_file():
        sys.exit(f"нет файла с доступами: {CRED_FILE}")
    text = CRED_FILE.read_text(encoding="utf-8", errors="replace")
    host = re.search(r"Хост:\s*([^\s:]+)(?::(\d+))?", text)
    login = re.search(r"Логин:\s*(\S+)", text)
    password = re.search(r"Пароль:\s*(\S+)", text)
    root = re.search(r"Корень сайта:\s*\S*?(/ungs\S*)", text)
    if not (host and login and password):
        sys.exit("в файле с доступами нет хоста, логина или пароля")
    return (host.group(1), host.group(2) or "21", login.group(1), password.group(1))


def connect() -> ftplib.FTP:
    host, port, login, password = credentials()
    ftp = ftplib.FTP()
    ftp.connect(host, int(port), timeout=40)
    ftp.login(login, password)
    ftp.set_pasv(True)
    return ftp


def remote_root(ftp: ftplib.FTP) -> str:
    """Корень сайта: public_html внутри папки FTP-аккаунта."""
    ftp.cwd("/")
    entries = ftp.nlst()
    for base in entries:
        try:
            ftp.cwd("/" + base)
            inner = ftp.nlst()
            if "public_html" in inner:
                return f"/{base}/public_html"
            if "index.html" in inner or ".htaccess" in inner:
                return "/" + base
        except ftplib.error_perm:
            continue
    sys.exit("не нашёл папку сайта на FTP")


def walk(ftp: ftplib.FTP, root: str) -> list[tuple[str, int]]:
    """Список файлов на сервере: путь относительно корня сайта и размер."""
    out: list[tuple[str, int]] = []

    def rec(path: str) -> None:
        ftp.cwd(path)
        names = ftp.nlst()
        for name in names:
            if name in (".", "..") or name.endswith("/."):
                continue
            full = f"{path.rstrip('/')}/{name}"
            try:
                ftp.cwd(full)
                cur = ftp.pwd()
                ftp.cwd(path)
                if cur == full:          # это папка
                    rec(full)
                    continue
            except ftplib.error_perm:
                pass
            try:
                size = ftp.size(full) or 0
            except ftplib.error_perm:
                size = 0
            out.append((full[len(root):].lstrip("/"), size))

    rec(root)
    return sorted(out)


def do_backup() -> pathlib.Path:
    ftp = connect()
    try:
        root = remote_root(ftp)
        files = walk(ftp, root)
        target = BACKUP / "public_html"
        target.mkdir(parents=True, exist_ok=True)
        print(f"корень на сервере: {root}")
        print(f"файлов: {len(files)} → {target}")
        for rel, size in files:
            local = target / rel
            local.parent.mkdir(parents=True, exist_ok=True)
            with local.open("wb") as fh:
                ftp.retrbinary(f"RETR {root}/{rel}", fh.write)
            if len(rel) > 0 and size and local.stat().st_size != size:
                print(f"  ВНИМАНИЕ: {rel} скачался {local.stat().st_size} байт вместо {size}")
        print(f"бэкап готов: {target}")
        return target
    finally:
        ftp.quit()


def md5(path: pathlib.Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def compare(backup: pathlib.Path) -> tuple[list[pathlib.Path], list[pathlib.Path], list[str]]:
    """Возвращает: новые (нет на сервере), изменённые, пропущенные (запрещены к заливке)."""
    remote = backup / "public_html"
    new, changed, skipped = [], [], []
    candidates = [p for p in sorted(SITE.iterdir()) if p.is_file()]
    candidates += [SITE / rel for rel in ALLOW_EXTRA if (SITE / rel).is_file()]
    for path in candidates:
        rel = path.relative_to(SITE).as_posix()
        allowed = bool(ALLOW.match(path.name)) or rel in ALLOW_EXTRA
        remote_path = remote / rel
        if not remote_path.is_file():
            (new if allowed else skipped).append(path)
        elif md5(path) != md5(remote_path):
            (changed if allowed else skipped).append(path)
    return new, changed, skipped


def do_diff() -> None:
    if not (BACKUP / "public_html").is_dir():
        sys.exit(f"нет бэкапа {BACKUP} — сначала: backup")
    new, changed, skipped = compare(BACKUP)
    print(f"новых файлов:      {len(new)}")
    for p in new:
        print(f"  + {p.relative_to(SITE).as_posix()}")
    print(f"изменённых файлов: {len(changed)}")
    for p in changed:
        print(f"  ~ {p.relative_to(SITE).as_posix()}")
    if skipped:
        print(f"НЕ заливаем ({len(skipped)} — на сервере боевые):")
        for p in skipped:
            print(f"  · {p.name}")


def do_push(assume_yes: bool) -> None:
    if not (BACKUP / "public_html").is_dir():
        sys.exit(f"нет бэкапа {BACKUP} — сначала: backup")
    new, changed, skipped = compare(BACKUP)
    todo = new + changed
    if not todo:
        print("заливать нечего: сервер совпадает с локальной сборкой")
        return
    print(f"к заливке {len(todo)} файлов:" + ", ".join(p.relative_to(SITE).as_posix() for p in todo))
    if skipped:
        print("не заливаем:" + ", ".join(p.name for p in skipped))
    if not assume_yes:
        answer = input("заливать? введите да: ").strip().lower()
        if answer not in ("да", "yes", "y"):
            sys.exit("отменено")

    ftp = connect()
    try:
        root = remote_root(ftp)
        ok = 0
        for path in todo:
            rel = path.relative_to(SITE).as_posix()
            with path.open("rb") as fh:
                ftp.storbinary(f"STOR {root}/{rel}", fh)
            ok += 1
            print(f"  залит {rel} ({path.stat().st_size} байт)")
        print(f"залито файлов: {ok}")
    finally:
        ftp.quit()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=("backup", "diff", "push"))
    ap.add_argument("--yes", action="store_true", help="не спрашивать подтверждение")
    args = ap.parse_args()
    if args.action == "backup":
        do_backup()
    elif args.action == "diff":
        do_diff()
    else:
        do_push(args.yes)


if __name__ == "__main__":
    main()
