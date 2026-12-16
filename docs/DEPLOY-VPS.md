# DEPLOY — запуск сайта УНГС на VPS

Составлено: 2026-12-10. Цель: сайт работает по HTTPS на своём домене, форма присылает заявки.

---

## 0. Что нужно до запуска (от Ивана)

| Что | Зачем | Статус |
|---|---|---|
| **Домен** (например `ungs.ru`) | без него нельзя SSL и индексация | купить |
| **VPS** 2 vCPU / 2 ГБ / 30 ГБ SSD, Ubuntu 24.04 | сайт + запас на VPN/бота | оплатить |
| **IP сервера и root-пароль** | доступ для развёртывания | получим после оплаты |
| **Пароль почты** `ungs74@mail.ru` (для SMTP) | чтобы письма не падали в спам | запросить у заказчика |
| **Аккаунт Яндекса** | Вебмастер, Метрика, Бизнес | чей аккаунт — решить |

**Домен и VPS — блокеры. Всё остальное сделаю сам.**

---

## 1. Первичная настройка сервера

```bash
# от root
apt update && apt upgrade -y
adduser deploy && usermod -aG sudo deploy      # рабочая учётка вместо root
# ssh-ключ (на локальной машине): ssh-keygen -t ed25519
# копируем ключ: ssh-copy-id deploy@IP

apt install -y nginx php8.3-fpm php8.3-mbstring php8.3-curl certbot python3-certbot-nginx ufw rsync

ufw allow OpenSSH && ufw allow 'Nginx Full' && ufw enable
sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication no/' /etc/ssh/sshd_config
systemctl restart ssh
```

**Проверка:** `ssh deploy@IP` пускает по ключу, `ufw status` — active.

---

## 2. Каталог и файлы сайта

```bash
sudo mkdir -p /var/www/ungs && sudo chown -R deploy:www-data /var/www/ungs
# с локальной машины, из корня проекта:
python site/src/tools/package.py --domain https://ungs.ru
rsync -avz --delete site/dist/ deploy@IP:/var/www/ungs/
```

В `dist/` уже лежит всё нужное: HTML, `assets/`, `data/`, `send.php`, `.htaccess`.
`src/`, `leads/`, `config.php` туда не попадают — так и задумано.

---

## 3. Конфиг nginx

`/etc/nginx/sites-available/ungs`:

```nginx
server {
    listen 80;
    server_name ungs.ru www.ungs.ru;
    root /var/www/ungs;
    index index.html;

    charset utf-8;
    gzip on;
    gzip_types text/css application/javascript application/json image/svg+xml text/xml;
    gzip_min_length 1024;

    # остатки: не кэшировать, иначе браузер покажет вчерашние цифры
    location = /data/stock.json {
        add_header Cache-Control "no-store, max-age=0";
    }

    # статика с версией в адресе — кэшируем надолго
    location ~* \.(css|js|woff2|svg|png|jpg|webp|ico)$ {
        expires 1y;
        add_header Cache-Control "public, immutable";
    }

    location ~ \.php$ {
        include snippets/fastcgi-php.conf;
        fastcgi_pass unix:/run/php/php8.3-fpm.sock;
    }

    # служебное — наружу не отдаём
    location ~ ^/(src|leads)/ { deny all; }
    location ~ ^/config(-example)?\.php$ { deny all; }

    error_page 404 /404.html;
    location = /404.html { internal; }
}
```

```bash
ln -s /etc/nginx/sites-available/ungs /etc/nginx/sites-enabled/
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx
```

---

## 4. Почта для заявок

```bash
cd /var/www/ungs
cp config.example.php config.php
# вписать SMTP-логин и пароль, токен Telegram (если дубль нужен)
sudo mkdir -p leads && sudo chown www-data:www-data leads && sudo chmod 750 leads
sudo chown www-data:www-data config.php && sudo chmod 640 config.php
```

`config.php` и `leads/` **никогда** не попадают в git и не лежат в `dist/`.

---

## 5. SSL

```bash
certbot --nginx -d ungs.ru -d www.ungs.ru --redirect --agree-tos -m ungs74@mail.ru
systemctl status certbot.timer     # автопродление
```

**Проверка:** `https://ungs.ru` с зелёным замком, `http://` перекидывает на `https://`.

---

## 6. Проверки после выкладки (обязательные)

```bash
# 1) страницы отвечают 200
for p in / /price.html /order.html /contacts.html /privacy.html; do
  curl -s -o /dev/null -w "$p %{http_code}\n" https://ungs.ru$p; done

# 2) служебное закрыто
curl -s -o /dev/null -w "src %{http_code}\n" https://ungs.ru/src/build.py        # ждём 403
curl -s -o /dev/null -w "config %{http_code}\n" https://ungs.ru/config.php        # ждём 403

# 3) остатки отдаются без кэша
curl -sI https://ungs.ru/data/stock.json | grep -i cache-control                  # ждём no-store

# 4) сжатие работает
curl -sI -H 'Accept-Encoding: gzip' https://ungs.ru/assets/site.css | grep -i content-encoding
```

**Форма (глазами и по факту):**
- [ ] заполнить форму на `order.html`, отправить;
- [ ] письмо пришло на `ungs74@mail.ru` (проверить и «Спам»);
- [ ] заявка сохранилась в `/var/www/ungs/leads/`;
- [ ] если настроен Telegram — дубль пришёл;
- [ ] повторная отправка с того же IP в течение часа даёт понятный отказ (лимит 5/час).

**Скорость:** PageSpeed Insights на мобильном — LCP < 2,5 с, CLS = 0.

---

## 6.5. Бэкапы вне сервера (обязательно, в день запуска)

Урок атаки на Beget: бэкапы внутри провайдера не спасают, если уничтожен
управляющий слой. Делаем свою копию вне сервера.

```bash
# на сервере: /usr/local/bin/backup-ungs.sh
#!/usr/bin/env bash
STAMP=$(date +%F)
tar czf /tmp/ungs-$STAMP.tar.gz -C /var/www/ungs --exclude=leads .
rsync -az /tmp/ungs-$STAMP.tar.gz /var/www/ungs/leads/ backup@ДРУГОЙ-ХОСТ:/backup/ungs/
find /tmp -name 'ungs-*.tar.gz' -mtime +2 -delete
```

Cron: `0 4 * * * /usr/local/bin/backup-ungs.sh`
Хранить 7 дневных и 4 недельных копии. Раз в месяц — проверить восстановление
на локальной машине.

## 7. После запуска (в тот же день)

1. **Яндекс.Вебмастер** — добавить сайт, подтвердить (мета-тег или DNS), отдать `sitemap.xml`,
   указать регион «Челябинск».
2. **Яндекс.Метрика** — счётчик, цели: заявка, клик по телефону, переход в калькулятор,
   скачивание прайса. Номер записать в `docs/INFRA.md`.
3. **Яндекс.Бизнес** — карточка организации: адрес, телефон, сайт, часы, 5+ фото.
4. Проверить `robots.txt` и `sitemap.xml` по реальному домену (заглушка заменяется
   автоматически при `package.py --domain`).

---

## 8. Откат (если что-то пошло не так)

```bash
# пакет собран заранее — вернуть предыдущую версию одной командой
rsync -avz --delete site/dist/ deploy@IP:/var/www/ungs/
```

Пересборка и повторная заливка занимают меньше минуты. Данные заявок в `leads/`
не затрагиваются: `--delete` работает только внутри `dist/`, а `leads/` и `config.php`
в пакет не входят.

---

## 9. Регламент обновления остатков

```bash
python src/tools/gen_stock.py "../Остатки ДД.ММ.ГГГГ.xlsx" --apply
rsync -avz site/data/stock.json deploy@IP:/var/www/ungs/data/
```

Один файл, без пересборки страниц. Сайт сам подхватит при следующем заходе.
