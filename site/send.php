<?php
/**
 * Приём заявок с сайта УНГС.
 *
 * Что делает по шагам:
 *   1. проверяет, что пришёл POST и данные похожи на форму;
 *   2. отсекает ботов (скрытое поле-ловушка) и спам (лимит заявок с одного адреса);
 *   3. проверяет поля и обязательное согласие на обработку данных;
 *   4. сохраняет заявку файлом в leads/ — заявка не теряется, даже если почта упала;
 *   5. отправляет письмо и, если настроен, дубль в Telegram;
 *   6. отвечает JSON: {ok:true, id, mail, telegram} либо {ok:false, error}.
 *
 * Настройки — в config.php рядом (образец: config.example.php).
 * Файл config.php и папка leads/ на сервере должны быть недоступны из браузера.
 */

declare(strict_types=1);

const MAX_BODY_BYTES = 65536;
const MAX_PER_HOUR = 5;

header('Content-Type: application/json; charset=utf-8');
header('X-Content-Type-Options: nosniff');
header('Cache-Control: no-store');

function respond(array $payload, int $code = 200): never
{
    http_response_code($code);
    echo json_encode($payload, JSON_UNESCAPED_UNICODE);
    exit;
}

function fail(string $message, int $code = 400): never
{
    respond(['ok' => false, 'error' => $message], $code);
}

function str_field(array $data, string $key, int $max = 200): string
{
    $value = $data[$key] ?? '';
    if (!is_string($value)) {
        return '';
    }
    $value = trim(preg_replace('/\s+/u', ' ', $value) ?? '');
    return mb_substr($value, 0, $max);
}

if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
    fail('Метод не поддерживается', 405);
}

$configFile = __DIR__ . '/config.php';
if (!is_file($configFile)) {
    fail('Приём заявок не настроен. Позвоните: +7 904 819-51-71', 500);
}
$config = require $configFile;

/* Кому писать. В тестовом режиме — разработчику, иначе — заказчику. */
$testMode = !empty($config['test_mode']) && !empty($config['test_to']);
$to       = $testMode ? (string)$config['test_to'] : (string)($config['to'] ?? 'ungs74@mail.ru');

$raw = file_get_contents('php://input', false, null, 0, MAX_BODY_BYTES);
if ($raw === false || $raw === '') {
    fail('Пустой запрос');
}
$data = json_decode($raw, true);
if (!is_array($data)) {
    parse_str($raw, $data);
}
if (!is_array($data)) {
    fail('Не удалось прочитать данные формы');
}

// Ловушка для ботов: поле скрыто от человека, автозаполнение его заполняет.
// Отвечаем «успехом», чтобы бот не понял, что его отсекли.
if (!empty($data['website'])) {
    respond(['ok' => true, 'id' => '', 'mail' => false, 'telegram' => false]);
}

$leadsDir = rtrim((string)($config['leads_dir'] ?? __DIR__ . '/leads'), '/\\');
if (!is_dir($leadsDir) && !mkdir($leadsDir, 0750, true) && !is_dir($leadsDir)) {
    fail('Не удалось сохранить заявку. Позвоните: +7 904 819-51-71', 500);
}

/* ---- ограничение частоты: не больше MAX_PER_HOUR заявок с одного адреса ---- */
$ip = (string)($_SERVER['REMOTE_ADDR'] ?? '0.0.0.0');
$rateDir = $leadsDir . '/.rate';
if (!is_dir($rateDir)) {
    @mkdir($rateDir, 0750, true);
}
$rateFile = $rateDir . '/' . hash('sha256', $ip) . '.json';
$now = time();
$recent = [];
if (is_file($rateFile)) {
    $recent = json_decode((string)file_get_contents($rateFile), true) ?: [];
    $recent = array_values(array_filter($recent, static fn($t) => is_int($t) && $t > $now - 3600));
}
if (count($recent) >= MAX_PER_HOUR) {
    fail('Слишком много заявок подряд. Позвоните: +7 904 819-51-71', 429);
}

/* ---- проверка полей ---- */
$name     = str_field($data, 'name', 200);
$email    = str_field($data, 'email', 200);
$phone    = str_field($data, 'phone', 40);
$org      = str_field($data, 'inn', 40);
$city     = str_field($data, 'city', 100);
$product  = str_field($data, 'product', 60);
$message  = str_field($data, 'message', 4000);
$consent  = !empty($data['consent']);

/* Позиции корзины: обозначение и количество. Ограничиваем 50 строками,
   чтобы один запрос не превратился в простыню. */
$items = [];
if (isset($data['items']) && is_array($data['items'])) {
    foreach (array_slice($data['items'], 0, 50) as $row) {
        if (!is_array($row)) {
            continue;
        }
        $code = str_field($row, 'c', 60);
        $qty  = (int)($row['q'] ?? 0);
        if ($code === '' || $qty < 1) {
            continue;
        }
        $items[] = ['code' => $code, 'qty' => min($qty, 100000)];
    }
}

if (mb_strlen($name) < 2) {
    fail('Укажите имя или организацию');
}
if (!filter_var($email, FILTER_VALIDATE_EMAIL)) {
    fail('Проверьте e-mail');
}
if ($phone !== '' && !preg_match('~^[0-9+()\-\s]{5,30}$~', $phone)) {
    fail('Проверьте телефон');
}
if (!$consent) {
    fail('Нужно согласие на обработку персональных данных');
}

/* ---- сохранение заявки ---- */
$lead = [
    'test'    => $testMode,
    'id'      => bin2hex(random_bytes(6)),
    'created' => date('c'),
    'ip'      => $ip,
    'page'    => str_field($data, 'page', 200),
    'mail_to' => $to,
    'name'    => $name,
    'email'   => $email,
    'phone'   => $phone,
    'inn'     => $org,
    'city'    => $city,
    'product' => $product,
    'message' => $message,
    'items'   => $items,
    'agent'   => mb_substr((string)($_SERVER['HTTP_USER_AGENT'] ?? ''), 0, 300),
];

$dayDir = $leadsDir . '/' . date('Y-m-d');
if (!is_dir($dayDir)) {
    @mkdir($dayDir, 0750, true);
}
$leadFile = $dayDir . '/' . date('His') . '-' . $lead['id'] . '.json';
$saved = @file_put_contents(
    $leadFile,
    json_encode($lead, JSON_UNESCAPED_UNICODE | JSON_PRETTY_PRINT),
    LOCK_EX
) !== false;

if (!$saved) {
    fail('Не удалось сохранить заявку. Позвоните: +7 904 819-51-71', 500);
}

$recent[] = $now;
@file_put_contents($rateFile, json_encode($recent), LOCK_EX);

/* ---- письмо ---- */
$lines = [
    'Заявка с сайта УНГС',
    'Номер: ' . $lead['id'],
    'Дата: ' . date('d.m.Y H:i'),
    '---',
    'Имя / организация: ' . $name,
    'E-mail: ' . $email,
];
if ($phone !== '')   { $lines[] = 'Телефон: ' . $phone; }
if ($org !== '')     { $lines[] = 'ИНН: ' . $org; }
if ($city !== '')    { $lines[] = 'Город: ' . $city; }
if ($product !== '') { $lines[] = 'Обозначение: ' . $product; }
if ($items) {
    $lines[] = '';
    $lines[] = 'Состав заказа:';
    foreach ($items as $row) {
        $lines[] = '  ' . $row['code'] . ' — ' . $row['qty'] . ' шт.';
    }
}
if ($message !== '') { $lines[] = ''; $lines[] = 'Сообщение:'; $lines[] = $message; }
if ($lead['page'] !== '') { $lines[] = ''; $lines[] = 'Страница: ' . $lead['page']; }

$body = implode("\n", $lines);
$subject = '=?UTF-8?B?' . base64_encode(
    ($testMode ? 'ТЕСТ · ' : '') . 'Заявка с сайта — ' . ($product !== '' ? $product : $name)
) . '?=';
$headers = implode("\r\n", [
    'From: ' . ($config['from'] ?? 'noreply@ungs-ural.ru'),
    'Reply-To: ' . $email,
    'MIME-Version: 1.0',
    'Content-Type: text/plain; charset=UTF-8',
    'Content-Transfer-Encoding: 8bit',
]);
$mailOk = @mail($to, $subject, $body, $headers);

/* ---- дубль в Telegram (необязательный) ---- */
$tgOk = false;
$token = (string)($config['telegram_token'] ?? '');
$chat  = (string)($config['telegram_chat'] ?? '');
if ($token !== '' && $chat !== '' && function_exists('curl_init')) {
    $text = "🔔 Заявка с сайта\n"
        . "{$name}" . ($phone !== '' ? " · {$phone}" : '') . "\n"
        . $email . ($city !== '' ? " · {$city}" : '') . "\n"
        . ($product !== '' ? "Позиция: {$product}\n" : '')
        . ($message !== '' ? "\n{$message}\n" : '')
        . "\n№ {$lead['id']}";
    $api = rtrim((string)($config['telegram_api'] ?? 'https://api.telegram.org'), '/');
    $ch = curl_init($api . '/bot' . $token . '/sendMessage');
    curl_setopt_array($ch, [
        CURLOPT_POST           => true,
        CURLOPT_POSTFIELDS     => ['chat_id' => $chat, 'text' => $text, 'disable_web_page_preview' => 'true'],
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_TIMEOUT        => 6,
    ]);
    curl_exec($ch);
    $tgOk = curl_getinfo($ch, CURLINFO_HTTP_CODE) === 200;
    curl_close($ch);
}

/* Заявка сохранена в любом случае. Но если не ушло ни письмо, ни в Telegram —
   человек должен об этом узнать, а не ждать ответа в пустоту. */
if (!$mailOk && !$tgOk) {
    respond([
        'ok'    => false,
        'saved' => true,
        'id'    => $lead['id'],
        'error' => 'Заявка сохранена, но уведомление не ушло. Позвоните: +7 904 819-51-71',
    ], 200);
}

respond(['ok' => true, 'id' => $lead['id'], 'mail' => $mailOk, 'telegram' => $tgOk]);
