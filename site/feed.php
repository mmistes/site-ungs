<?php
/**
 * YML-фид для Яндекс.Бизнеса: прайс-лист «Товары и услуги» в карточке организации.
 *
 * Адрес для кабинета Яндекса: https://ungs-ural.ru/feed-ungs.yml
 * (правило в .htaccess отправляет этот адрес сюда, файл feed.php).
 *
 * Почему фид собирается на лету, а не собирается один раз при сборке сайта:
 * цены и остатки меняются в админке — она пишет data/stock.json, и сайт читает его
 * при каждом открытии страницы (assets/site.js). Статический файл после правки цены
 * сразу бы разошёлся с сайтом, а Яндекс показывал бы старую цену в Картах.
 *
 * Откуда что берётся:
 *   data/stock.json  — цены и остатки (правит админка);
 *   data/sizes.json  — размеры D, h, b, b1 (tools/gen_sizes.py из таблицы прайса);
 *   src/data/site.json — домен и название (файл на сервере не нужен, домен зашит).
 *
 * Формат — YML (тот же, что у Яндекс Маркета): yml_catalog → shop → categories, offers.
 * Обязательные для Бизнеса поля предложения: id, name, price (> 0), currencyId.
 * Товар без цены или с ценой 0 Яндекс не публикует, поэтому такие строки пропускаются.
 *
 * Секретов здесь нет, config.php не читается.
 */

declare(strict_types=1);

header('Content-Type: application/xml; charset=utf-8');
header('X-Content-Type-Options: nosniff');
header('Cache-Control: no-store, max-age=0');

const DOMAIN = 'https://ungs-ural.ru';
const SHOP_NAME = 'Уралнефтегазсервис (УНГС)';
const SHOP_COMPANY = 'ООО «Уралнефтегазсервис»';

/* Категории прайса: код типа из данных → id и название. */
const CATEGORIES = [
    'p'  => [1, 'Прокладки П по ГОСТ 28919-91'],
    'pf' => [2, 'Прокладки Пф по ГОСТ 28919-91'],
    'bx' => [3, 'Прокладки БХ по ГОСТ 28919-91'],
];

/* Исполнение: метка, полное название стали, короткая запись для заголовка. */
const STEEL = [
    'u2' => ['У2', 'углеродистая сталь 20', 'сталь 20'],
    'k1' => ['К1', 'нержавеющая сталь 12Х18Н9Т', '12Х18Н9Т'],
    'k3' => ['К3', 'нержавеющая сталь 10Х17Н13М3Т', '10Х17Н13М3Т'],
];

function e(string $s): string
{
    return htmlspecialchars($s, ENT_QUOTES | ENT_XML1, 'UTF-8');
}

/** Файл → массив; при любой беде отвечаем понятной ошибкой и 503. */
function load_json(string $name): array
{
    $path = __DIR__ . '/data/' . $name;
    if (!is_file($path)) {
        http_response_code(503);
        exit("Нет файла data/{$name} — фид собрать не из чего");
    }
    $data = json_decode((string)file_get_contents($path), true);
    if (!is_array($data)) {
        http_response_code(503);
        exit("Файл data/{$name} — не JSON");
    }
    return $data;
}

/** П23 → p23, Пф1 → pf1, БХ152 → bx152: как в именах страниц типоразмеров. */
function slug(string $code): string
{
    $map = ['П' => 'p', 'ф' => 'f', 'Б' => 'b', 'Х' => 'h', 'К' => 'k'];
    return strtolower(strtr($code, $map));
}

/** Куда ведёт ссылка из фида: своя страница типоразмера, если она есть. */
function url_for(string $code, string $type): string
{
    $own = 'prokladka-' . slug($code) . '.html';
    if ($type === 'p' && is_file(__DIR__ . '/' . $own)) {
        return DOMAIN . '/' . $own;
    }
    $hub = ['p' => 'prokladki-p.html', 'pf' => 'prokladki-pf.html', 'bx' => 'prokladki-bx.html'];
    return DOMAIN . '/' . ($hub[$type] ?? 'price.html');
}

/** «Прокладка П23 по ГОСТ 28919-91, исполнение У2 — углеродистая сталь 20. …» */
function description(string $code, string $mark, string $material, array $size, int $qty): string
{
    $text = "Прокладка {$code} по ГОСТ 28919-91, исполнение {$mark} — {$material}.";

    $parts = [];
    foreach (['d' => 'D', 'h' => 'h', 'b' => 'b', 'b1' => 'b1'] as $key => $label) {
        $value = trim((string)($size[$key] ?? ''));
        if ($value !== '' && $value !== '—') {
            $parts[] = "{$label} {$value} мм";
        }
    }
    if ($parts) {
        $text .= ' Размеры: ' . implode(', ', $parts) . '.';
    }

    $text .= ' Цена за штуку с НДС 22%.';
    $text .= $qty > 0
        ? " Есть на складе в Челябинске ({$qty} шт.), отгружаем без изготовления."
        : ' Изготовим под заказ.';
    $text .= ' Самовывоз в Челябинске, ул. Барбюса, 269, или отправка транспортной компанией по России.'
        . ' Делаем прокладки и по чертежам заказчика.';

    return $text;
}

$stock  = load_json('stock.json');
$sizes  = load_json('sizes.json');
$items  = is_array($stock['items'] ?? null) ? $stock['items'] : [];
$sizeOf = is_array($sizes['items'] ?? null) ? $sizes['items'] : [];
$updated = (string)($stock['updated'] ?? date('Y-m-d'));

/* Порядок как в прайсе: тип, затем номер размера, затем исполнение. */
$typeOrder  = ['p' => 1, 'pf' => 2, 'bx' => 3];
$steelOrder = ['u2' => 1, 'k1' => 2, 'k3' => 3];

$rows = [];
foreach ($items as $key => $val) {
    $parts = explode('|', (string)$key, 2);
    $code  = $parts[0];
    $steel = $parts[1] ?? 'u2';
    $price = $val['price'] ?? null;
    if (!is_numeric($price) || (float)$price <= 0) {
        continue;                       // без цены Яндекс товар не публикует
    }
    $type = (string)($sizeOf[$code]['type'] ?? 'p');
    $rows[] = [
        'code' => $code, 'steel' => $steel, 'type' => $type,
        'qty' => (int)($val['qty'] ?? 0), 'price' => (int)$price,
    ];
}

usort($rows, static function (array $a, array $b) use ($typeOrder, $steelOrder): int {
    $ta = $typeOrder[$a['type']] ?? 9;
    $tb = $typeOrder[$b['type']] ?? 9;
    if ($ta !== $tb) {
        return $ta <=> $tb;
    }
    $na = (int)preg_replace('~\D~', '', $a['code']);
    $nb = (int)preg_replace('~\D~', '', $b['code']);
    if ($na !== $nb) {
        return $na <=> $nb;
    }
    if ($a['code'] !== $b['code']) {
        return strcmp($a['code'], $b['code']);
    }
    return ($steelOrder[$a['steel']] ?? 9) <=> ($steelOrder[$b['steel']] ?? 9);
});

$out  = '<?xml version="1.0" encoding="UTF-8"?>' . "\n";
$out .= '<yml_catalog date="' . e($updated . ' 00:00') . '">' . "\n";
$out .= "  <shop>\n";
$out .= '    <name>' . e(SHOP_NAME) . "</name>\n";
$out .= '    <company>' . e(SHOP_COMPANY) . "</company>\n";
$out .= '    <url>' . e(DOMAIN) . "</url>\n";
$out .= "    <currencies><currency id=\"RUR\" rate=\"1\"/></currencies>\n";
$out .= "    <categories>\n";
foreach (CATEGORIES as [$id, $title]) {
    $out .= '      <category id="' . $id . '">' . e($title) . "</category>\n";
}
$out .= "    </categories>\n";
$out .= "    <offers>\n";

foreach ($rows as $row) {
    $code  = $row['code'];
    $type  = $row['type'];
    [$mark, $material, $short] = STEEL[$row['steel']] ?? [strtoupper($row['steel']), $row['steel'], $row['steel']];
    $size  = is_array($sizeOf[$code] ?? null) ? $sizeOf[$code] : [];
    [$catId] = CATEGORIES[$type] ?? CATEGORIES['p'];

    $id   = $code . '-' . $mark;
    $name = "Прокладка {$code} {$mark} ({$short}) по ГОСТ 28919-91";

    $out .= '      <offer id="' . e($id) . '" available="' . ($row['qty'] > 0 ? 'true' : 'false') . "\">\n";
    $out .= '        <name>' . e($name) . "</name>\n";
    $out .= '        <vendor>УНГС</vendor>' . "\n";
    $out .= '        <price>' . $row['price'] . "</price>\n";
    $out .= "        <currencyId>RUR</currencyId>\n";
    $out .= '        <categoryId>' . $catId . "</categoryId>\n";
    $out .= '        <url>' . e(url_for($code, $type)) . "</url>\n";
    $out .= '        <description>' . e(description($code, $mark, $material, $size, $row['qty'])) . "</description>\n";
    $out .= "      </offer>\n";
}

$out .= "    </offers>\n";
$out .= "  </shop>\n";
$out .= "</yml_catalog>\n";

echo $out;
