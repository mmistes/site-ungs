#!/usr/bin/env bash
# deploy.sh — выкладка сайта УНГС на сервер одной командой.
#
# Что делает: пересобирает страницы, собирает пакет dist с нужным доменом,
# проверяет его и заливает на сервер по rsync.
#
# Запуск (из папки site/):
#   ./src/tools/deploy.sh deploy@1.2.3.4 https://ungs.ru
#   ./src/tools/deploy.sh deploy@1.2.3.4 https://ungs.ru --dry-run   # показать, что изменится
#
# Требования: ssh-доступ по ключу, rsync на сервере, путь /var/www/ungs.

set -euo pipefail

HOST="${1:-}"
DOMAIN="${2:-}"
REMOTE_DIR="${REMOTE_DIR:-/var/www/ungs}"
DRY=""
[[ "${3:-}" == "--dry-run" ]] && DRY="--dry-run"

if [[ -z "$HOST" || -z "$DOMAIN" ]]; then
  echo "нужно: $0 <user@host> <https://домен> [--dry-run]"
  exit 2
fi

cd "$(dirname "$0")/../.."     # в корень site/

echo "== 1/4 сборка страниц"
python src/build.py >/dev/null
python src/tools/verify_build.py | tail -2

echo "== 2/4 пакет для выкладки (домен $DOMAIN)"
python src/tools/package.py --domain "$DOMAIN" | tail -6

echo "== 3/4 проверка пакета"
test -f dist/index.html || { echo "нет dist/index.html"; exit 1; }
test -f dist/send.php   || { echo "нет dist/send.php — форма не заработает"; exit 1; }
test -f dist/data/stock.json || echo "ВНИМАНИЕ: нет data/stock.json — остатки не подтянутся"
grep -q "ungs74.ru" dist/sitemap.xml && echo "ВНИМАНИЕ: в sitemap осталась заглушка домена"

echo "== 4/4 заливка на $HOST:$REMOTE_DIR"
rsync -avz --delete $DRY dist/ "$HOST:$REMOTE_DIR/"
# data/ и .htaccess копируются вместе с dist; config.php и leads/ на сервере не трогаются

echo
echo "Готово. Дальше:"
echo "  1) https://${DOMAIN#https://} — открывается, замок зелёный"
echo "  2) форма на /order.html уходит на почту (проверить письмо и папку leads/)"
echo "  3) Яндекс.Вебмастер: sitemap принят, регион Челябинск"
