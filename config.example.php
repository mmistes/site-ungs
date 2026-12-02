<?php
/**
 * Настройки приёма заявок.
 *
 * Как включить на сервере:
 *   1. скопировать этот файл в config.php рядом (cp config.example.php config.php);
 *   2. вписать адрес получателя и, если нужен дубль, токен Telegram-бота;
 *   3. убедиться, что файл config.php закрыт от браузера (.htaccess это уже делает).
 *
 * Что где взять:
 *   · telegram_token — у @BotFather: /newbot → он выдаст токен вида 123456:AA...
 *   · telegram_chat  — id чата: напишите боту любое сообщение и откройте
 *                      https://api.telegram.org/bot<токен>/getUpdates → "chat":{"id":...}
 *                      Для личного чата это число, для группы — отрицательное.
 */

return [
    'to'             => 'ungs74@mail.ru',
    'from'           => 'no-reply@ungs74.ru',

    // Дубль уведомления в Telegram. Оставьте пустым, если не нужен.
    'telegram_token' => '',
    'telegram_chat'  => '',

    // Адрес API Telegram. Менять не нужно — вынесено для проверки формы без реальной отправки.
    'telegram_api'   => 'https://api.telegram.org',

    // Куда складывать заявки файлами. Папка должна быть доступна на запись PHP,
    // но закрыта от браузера (.htaccess уже закрывает).
    'leads_dir'      => __DIR__ . '/leads',
];
