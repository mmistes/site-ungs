#!/usr/bin/env python3
"""Создание config.php для приёма заявок.

Зачем отдельный скрипт: токен Telegram-бота — секрет. Если вписать его в переписку
или в команду терминала, он останется в истории. Здесь токен вводится скрыто
и сразу пишется в файл config.php, который не попадает в git.

Запуск (из папки site/):
    python src/tools/setup_config.py

Можно ничего не вводить и нажать Enter — тогда дубль в Telegram отключается,
заявки будут приходить только на почту.
"""

import getpass
import json
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parents[2]
CONFIG = SITE / "config.php"


def ask(prompt: str, default: str) -> str:
    value = input(f"{prompt} [{default}]: ").strip()
    return value or default


def main() -> None:
    print("Настройка приёма заявок. Enter — оставить значение по умолчанию.\n")

    to = ask("Куда присылать заявки (e-mail)", "ungs74@mail.ru")
    sender = ask("Адрес отправителя", "noreply@ungs-ural.ru")

    print("\nTelegram-бот необязателен. Токен берётся у @BotFather: /newbot")
    print("Ввод не отображается на экране и не попадёт в историю команд.")
    token = getpass.getpass("Токен бота (Enter — пропустить): ").strip()
    chat = ""
    if token:
        chat = ask("ID чата для уведомлений (см. getUpdates)", "")

    php = f"""<?php
// Файл создан скриптом src/tools/setup_config.py. В git не попадает.
return [
    'to'             => {json.dumps(to, ensure_ascii=False)},
    'from'           => {json.dumps(sender, ensure_ascii=False)},
    'telegram_token' => {json.dumps(token)},
    'telegram_chat'  => {json.dumps(chat)},
    'telegram_api'   => 'https://api.telegram.org',
    'leads_dir'      => __DIR__ . '/leads',
];
"""
    CONFIG.write_text(php, encoding="utf-8", newline="\n")
    print(f"\nГотово: {CONFIG}")
    print("Telegram: " + ("включён" if token else "выключен (заявки только на почту)"))
    print("Не выкладывайте config.php в открытый доступ — .htaccess это уже закрывает.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nОтменено, файл не изменён.")
        sys.exit(1)
