<?php
/**
 * Админка УНГС: цены, остатки, пользователи, журнал изменений.
 *
 * Один файл, без базы данных. Данные — data/stock.json, который сайт читает
 * на лету (assets/site.js), поэтому правки видны сразу, без пересборки страниц.
 *
 * Защита:
 *   · вход без пароля: на почту уходит 6-значный код (живёт 10 минут, 5 попыток ввода);
 *   · учётки (логин + почта) — в data/admins.php, коды — в data/login-codes.php;
 *   · сессия httponly + SameSite, CSRF-токен на каждой форме, 30 дней без повторного входа;
 *   · лимиты: одно письмо в 60 секунд, 5 писем в час на учётку;
 *   · data/admins.php, data/login-codes.php, data/audit.log, data/backups/ закрыты
 *     и в .htaccess, и префиксом `<?php exit;` (если .htaccess когда-нибудь отключат).
 *
 * Аварийный вход: удалить на сервере data/admins.php и добавить в config.php строку
 * 'admin_setup_key' => 'любой ключ от 16 символов', затем открыть admin.php?setup=ключ.
 * Без ключа первичная настройка закрыта (403) — иначе первый, кто откроет адрес,
 * заберёт себе цены и остатки.
 *
 * Кто заводит учётки: только владелец — логин из config.php ('admin_owner').
 * Если настройка не задана, владельцем считается самая первая учётка.
 * Остальные администраторы работают с ценами и остатками, но новых доступов не выдают.
 *
 * Что важно знать про файл stock.json:
 *   ключ строки — «обозначение|исполнение» (П35|u2, П35|k1);
 *   есть ключ — сайт берёт цену и остаток из файла;
 *   нет ключа — сайт показывает цену, вшитую при сборке страницы.
 */

declare(strict_types=1);

const DATA_DIR      = __DIR__ . '/data';
const STOCK_FILE    = DATA_DIR . '/stock.json';
const ADMIN_FILE    = DATA_DIR . '/admins.php';
const AUDIT_FILE    = DATA_DIR . '/audit.log';
const BACKUP_DIR    = DATA_DIR . '/backups';
const THROTTLE_FILE = DATA_DIR . '/admin-throttle.json';
const DEVICE_FILE   = DATA_DIR . '/devices.php';
const DEVICE_COOKIE = 'ungsdev';
const DEVICE_TTL    = 2592000;  /* 30 дней */
const TOTP_DIGITS   = 6;
const TOTP_PERIOD   = 30;
const LOGIN_FILE    = DATA_DIR . '/login-codes.php';
const CODE_TTL      = 600;     /* 10 минут */
const CODE_TRIES    = 5;
const CODE_RESEND   = 60;      /* секунд между письмами */
const CODE_PER_HOUR = 5;
const MAX_ATTEMPTS  = 10;
const WINDOW_SEC    = 900;
const KEEP_BACKUPS  = 50;
const AUDIT_SHOW    = 20;

$isHttps = (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off')
    || (($_SERVER['HTTP_X_FORWARDED_PROTO'] ?? '') === 'https');

session_name('ungsadmin');
session_set_cookie_params([
    'lifetime' => 2592000,   /* 30 дней: месяц не думать о входе */
    'httponly' => true,
    'samesite' => 'Lax',
    'secure'   => $isHttps,
    'path'     => '/',
]);
session_start();

mb_internal_encoding('UTF-8');
header('X-Content-Type-Options: nosniff');
header('X-Frame-Options: DENY');
header('Referrer-Policy: same-origin');
header('Cache-Control: no-store, max-age=0');

/* ─────────────────────────── мелкие помощники ─────────────────────────── */

function e(?string $s): string
{
    return htmlspecialchars((string)$s, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

function redirect(string $to = 'admin.php'): never
{
    header('Location: ' . $to, true, 303);
    exit;
}

function flash(?string $msg = null): ?string
{
    if ($msg !== null) {
        $_SESSION['flash'] = $msg;
        return null;
    }
    $m = $_SESSION['flash'] ?? null;
    unset($_SESSION['flash']);
    return $m;
}

function csrf_token(): string
{
    if (empty($_SESSION['csrf'])) {
        $_SESSION['csrf'] = bin2hex(random_bytes(16));
    }
    return $_SESSION['csrf'];
}

function csrf_ok(): bool
{
    return isset($_POST['csrf']) && is_string($_POST['csrf'])
        && hash_equals($_SESSION['csrf'] ?? '', $_POST['csrf']);
}

/** Читает JSON-файл, у которого первой строкой может стоять `<?php exit;` */
function read_json(string $path): ?array
{
    if (!is_file($path)) {
        return null;
    }
    $raw = (string)file_get_contents($path);
    $pos = strpos($raw, "\n");
    if (str_starts_with($raw, '<?php')) {
        $raw = $pos === false ? '' : substr($raw, $pos + 1);
    }
    $data = json_decode($raw, true);
    return is_array($data) ? $data : null;
}

/** Атомарная запись: сначала временный файл, потом rename — файл не бывает «полузаписанным» */
function write_json(string $path, array $data, bool $phpGuard = false): bool
{
    $dir = dirname($path);
    if (!is_dir($dir) && !@mkdir($dir, 0750, true) && !is_dir($dir)) {
        return false;
    }
    $json = json_encode($data, JSON_UNESCAPED_UNICODE | JSON_PRETTY_PRINT);
    if ($json === false) {
        return false;
    }
    $body = ($phpGuard ? "<?php exit; ?>\n" : '') . $json . "\n";
    $tmp = $path . '.tmp' . bin2hex(random_bytes(3));
    if (@file_put_contents($tmp, $body, LOCK_EX) === false) {
        return false;
    }
    if (!@rename($tmp, $path)) {
        @unlink($tmp);
        return false;
    }
    @chmod($path, 0640);
    return true;
}

/* ─────────────────────────────── цена/остаток ─────────────────────────── */

function stock_load(): array
{
    $data = read_json(STOCK_FILE);
    if (!$data || !isset($data['items']) || !is_array($data['items'])) {
        $data = ['updated' => '', 'source' => '', 'note' => '', 'items' => []];
    }
    return $data;
}

/** Разбор ключа «П35|u2» → [обозначение, исполнение] */
/* Исполнения: в прайсе бывают не только У2/К1 — есть У1, У3, К3 и другие.
   В ключе хранится латинский слаг (u2, k3), на экран выводится русская подпись. */
const STEEL_LABELS = ['u1' => 'У1', 'u2' => 'У2', 'u3' => 'У3', 'k1' => 'К1', 'k2' => 'К2', 'k3' => 'К3'];

/** Произвольное исполнение → слаг: «У3»/«u3» → u3, «К3»/«k3» → k3. */
function steel_slug(string $raw): string
{
    $raw = trim($raw);
    if ($raw === '') {
        return 'u2';
    }
    $upper = mb_strtoupper($raw);
    if (preg_match('~^(У|U)\s*(\d{1,2})$~u', $upper, $m)) {
        return 'u' . $m[2];
    }
    if (preg_match('~^(К|K)\s*(\d{1,2})$~u', $upper, $m)) {
        return 'k' . $m[2];
    }
    $latin = preg_replace('~[^a-z0-9]~', '', mb_strtolower($raw));
    return $latin !== '' ? mb_substr($latin, 0, 6) : 'u2';
}

function split_key(string $key): array
{
    $parts = explode('|', $key, 2);
    return [$parts[0] ?? $key, steel_slug((string)($parts[1] ?? 'u2'))];
}

function steel_label(string $steel): string
{
    return STEEL_LABELS[$steel] ?? mb_strtoupper($steel);
}

function backup_stock(): void
{
    if (!is_file(STOCK_FILE)) {
        return;
    }
    if (!is_dir(BACKUP_DIR)) {
        @mkdir(BACKUP_DIR, 0750, true);
    }
    $name = BACKUP_DIR . '/stock-' . date('Ymd-His') . '.json';
    @copy(STOCK_FILE, $name);
    $files = glob(BACKUP_DIR . '/stock-*.json') ?: [];
    if (count($files) > KEEP_BACKUPS) {
        sort($files);
        foreach (array_slice($files, 0, count($files) - KEEP_BACKUPS) as $old) {
            @unlink($old);
        }
    }
}

function audit(string $user, string $action, array $changes): void
{
    $line = json_encode([
        't'       => date('c'),
        'user'    => $user,
        'ip'      => $_SERVER['REMOTE_ADDR'] ?? '',
        'action'  => $action,
        'changes' => array_slice($changes, 0, 200),
    ], JSON_UNESCAPED_UNICODE);
    if ($line !== false) {
        @file_put_contents(AUDIT_FILE, $line . "\n", FILE_APPEND | LOCK_EX);
        @chmod(AUDIT_FILE, 0640);
    }
}

function audit_tail(int $limit = AUDIT_SHOW): array
{
    if (!is_file(AUDIT_FILE)) {
        return [];
    }
    $lines = file(AUDIT_FILE, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES) ?: [];
    $out = [];
    foreach (array_reverse(array_slice($lines, -$limit)) as $line) {
        $row = json_decode($line, true);
        if (is_array($row)) {
            $out[] = $row;
        }
    }
    return $out;
}

/* ─────────────────────────────── пользователи ─────────────────────────── */

function admins_load(): array
{
    $data = read_json(ADMIN_FILE);
    return is_array($data['users'] ?? null) ? $data['users'] : [];
}

function admins_save(array $users): bool
{
    return write_json(ADMIN_FILE, ['users' => $users], true);
}

function current_user(): ?string
{
    return $_SESSION['user'] ?? null;
}

/* ───────────────────────── вход по коду на почту ────────────────────────── */

function codes_load(): array
{
    return read_json(LOGIN_FILE) ?: [];
}

function codes_save(array $codes): bool
{
    return write_json(LOGIN_FILE, $codes, true);
}

function find_user(string $who): ?array
{
    $who = mb_strtolower(trim($who));
    if ($who === '') {
        return null;
    }
    foreach (admins_load() as $u) {
        if (mb_strtolower((string)($u['login'] ?? '')) === $who
            || mb_strtolower((string)($u['email'] ?? '')) === $who) {
            return $u;
        }
    }
    return null;
}

/** Отправка кода. На локальном сервере письма нет — код пишется в data/debug-codes.log */
function send_login_code(array $user, string $code): bool
{
    $to = (string)($user['email'] ?? '');
    if (!filter_var($to, FILTER_VALIDATE_EMAIL)) {
        return false;
    }
    if (PHP_SAPI === 'cli-server') {
        @file_put_contents(DATA_DIR . '/debug-codes.log', date('c') . " $to $code\n", FILE_APPEND | LOCK_EX);
        return true;
    }
    return send_mail($to, 'Код входа в админку УНГС', "Код для входа в админку УНГС: {$code}\n\n"
        . "Код действует 10 минут. Если вы не запрашивали вход — просто проигнорируйте письмо.\n");
}

/** Общая отправка письма от ящика noreply@<домен> (создан в панели Timeweb) */
function send_mail(string $to, string $subject, string $body): bool
{
    if (!filter_var($to, FILTER_VALIDATE_EMAIL)) {
        return false;
    }
    if (PHP_SAPI === 'cli-server') {
        @file_put_contents(DATA_DIR . '/debug-mail.log', date('c') . " -> $to | $subject\n$body\n", FILE_APPEND | LOCK_EX);
        return true;
    }
    $host    = preg_replace('~^www\.~i', '', (string)($_SERVER['HTTP_HOST'] ?? 'ungs-ural.ru')) ?: 'ungs-ural.ru';
    $from    = 'noreply@' . $host;
    $headers = implode("\r\n", [
        'From: УНГС <' . $from . '>',
        'MIME-Version: 1.0',
        'Content-Type: text/plain; charset=UTF-8',
        'Content-Transfer-Encoding: 8bit',
    ]);
    $enc = '=?UTF-8?B?' . base64_encode($subject) . '?=';
    return @mail($to, $enc, $body, $headers);
}

/* ─────────────── двухфакторный вход: TOTP (приложение) ────────────────── */

function b32_encode(string $bin): string
{
    $alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
    $bits = '';
    $len  = strlen($bin);
    for ($i = 0; $i < $len; $i++) {
        $bits .= str_pad(decbin(ord($bin[$i])), 8, '0', STR_PAD_LEFT);
    }
    $out = '';
    foreach (str_split($bits, 5) as $chunk) {
        $out .= $alphabet[bindec(str_pad($chunk, 5, '0', STR_PAD_RIGHT))];
    }
    return $out;
}

function b32_decode(string $s): string
{
    $alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
    $s = strtoupper(preg_replace('~[^A-Za-z2-7]~', '', $s) ?? '');
    $bits = '';
    for ($i = 0, $n = strlen($s); $i < $n; $i++) {
        $pos = strpos($alphabet, $s[$i]);
        if ($pos === false) {
            return '';
        }
        $bits .= str_pad(decbin($pos), 5, '0', STR_PAD_LEFT);
    }
    $out = '';
    foreach (str_split($bits, 8) as $byte) {
        if (strlen($byte) === 8) {
            $out .= chr(bindec($byte));
        }
    }
    return $out;
}

function totp_code(string $secretBin, int $slot): string
{
    $bin = pack('N*', 0) . pack('N*', $slot);
    $hash = hash_hmac('sha1', $bin, $secretBin, true);
    $offset = ord($hash[strlen($hash) - 1]) & 0x0F;
    $part = substr($hash, $offset, 4);
    $value = unpack('N', $part)[1] & 0x7FFFFFFF;
    return str_pad((string)($value % (10 ** TOTP_DIGITS)), TOTP_DIGITS, '0', STR_PAD_LEFT);
}

/** Проверка кода с допуском на расхождение часов ±1 шаг (30 сек) */
function totp_verify(string $secretBin, string $code): bool
{
    $code = preg_replace('~\D~', '', $code) ?? '';
    if (strlen($code) !== TOTP_DIGITS || $secretBin === '') {
        return false;
    }
    $slot = (int)floor(time() / TOTP_PERIOD);
    foreach ([-1, 0, 1] as $shift) {
        if (hash_equals(totp_code($secretBin, $slot + $shift), $code)) {
            return true;
        }
    }
    return false;
}

function totp_new_secret(): array
{
    $bin = random_bytes(20);
    return ['bin' => $bin, 'b32' => b32_encode($bin)];
}

function totp_uri(string $b32, string $login): string
{
    return 'otpauth://totp/' . rawurlencode('УНГС: ' . $login)
        . '?secret=' . $b32 . '&issuer=' . rawurlencode('УНГС') . '&digits=' . TOTP_DIGITS . '&period=' . TOTP_PERIOD;
}

/** Резервные коды на случай потери телефона: показываем один раз, храним хеши */
function recovery_new(int $count = 8): array
{
    $plain = [];
    for ($i = 0; $i < $count; $i++) {
        $raw = strtoupper(bin2hex(random_bytes(4)));
        $plain[] = substr($raw, 0, 4) . '-' . substr($raw, 4, 4);
    }
    $hash = array_map(static fn($c) => hash('sha256', str_replace('-', '', $c)), $plain);
    return ['plain' => $plain, 'hash' => $hash];
}

/* ──────────────────── доверенные устройства (30 дней) ───────────────────── */

function devices_load(): array
{
    return read_json(DEVICE_FILE) ?: [];
}

function devices_save(array $d): bool
{
    return write_json(DEVICE_FILE, $d, true);
}

function device_new(string $login): string
{
    $token = bin2hex(random_bytes(24));
    $devs  = devices_load();
    $now   = time();
    foreach ($devs as $k => $d) {
        if (($d['exp'] ?? 0) < $now) {
            unset($devs[$k]);
        }
    }
    $devs[hash('sha256', $token)] = [
        'user'  => $login,
        'added' => $now,
        'exp'   => $now + DEVICE_TTL,
        'ua'    => mb_substr((string)($_SERVER['HTTP_USER_AGENT'] ?? ''), 0, 200),
        'ip'    => (string)($_SERVER['REMOTE_ADDR'] ?? ''),
    ];
    devices_save($devs);
    $secure = (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off');
    setcookie(DEVICE_COOKIE, $token, [
        'expires'  => time() + DEVICE_TTL,
        'path'     => '/',
        'httponly' => true,
        'samesite' => 'Lax',
        'secure'   => $secure,
    ]);
    return $token;
}

/** Вход без пароля по доверенному устройству */
function device_user(): ?string
{
    $token = (string)($_COOKIE[DEVICE_COOKIE] ?? '');
    if ($token === '') {
        return null;
    }
    $devs = devices_load();
    $key  = hash('sha256', $token);
    $rec  = $devs[$key] ?? null;
    if (!$rec || (int)($rec['exp'] ?? 0) < time()) {
        if ($rec) {
            unset($devs[$key]);
            devices_save($devs);
        }
        return null;
    }
    return (string)($rec['user'] ?? '') ?: null;
}

/** Отозвать текущее устройство (обычный выход) и удалить cookie */
function device_drop_current(): void
{
    $token = (string)($_COOKIE[DEVICE_COOKIE] ?? '');
    if ($token !== '') {
        $devs = devices_load();
        unset($devs[hash('sha256', $token)]);
        devices_save($devs);
    }
    $secure = (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off');
    setcookie(DEVICE_COOKIE, '', [
        'expires'  => time() - 3600,
        'path'     => '/',
        'httponly' => true,
        'samesite' => 'Lax',
        'secure'   => $secure,
    ]);
}

function device_forget_user(string $login): int
{
    $devs = devices_load();
    $n = 0;
    foreach ($devs as $k => $d) {
        if (($d['user'] ?? '') === $login) {
            unset($devs[$k]);
            $n++;
        }
    }
    devices_save($devs);
    return $n;
}

/* ──────────────────────────────── блокировка ──────────────────────────── */

function throttle_check(string $ip): bool
{
    $data = read_json(THROTTLE_FILE) ?: [];
    $key  = hash('sha256', $ip);
    $list = array_values(array_filter(
        (array)($data[$key] ?? []),
        static fn($t) => is_int($t) && $t > time() - WINDOW_SEC
    ));
    return count($list) < MAX_ATTEMPTS;
}

function throttle_fail(string $ip): void
{
    $data = read_json(THROTTLE_FILE) ?: [];
    $key  = hash('sha256', $ip);
    $list = array_values(array_filter(
        (array)($data[$key] ?? []),
        static fn($t) => is_int($t) && $t > time() - WINDOW_SEC
    ));
    $list[] = time();
    $data[$key] = $list;
    write_json(THROTTLE_FILE, $data, true);
}

function throttle_reset(string $ip): void
{
    $data = read_json(THROTTLE_FILE) ?: [];
    unset($data[hash('sha256', $ip)]);
    write_json(THROTTLE_FILE, $data, true);
}

/* Разрешена ли первичная настройка.
   Пока в data/ нет файла учёток, админка предлагает создать первую учётку. Если это
   может сделать любой, кто откроет адрес, — цены и остатки забирает себе первый
   желающий. Поэтому настройка открывается только по ключу из config.php
   (admin_setup_key, от 16 символов) в адресе: admin.php?setup=ключ.
   Нет ключа в настройках — настройка закрыта совсем. */
function setup_allowed(): bool
{
    $cfgFile = __DIR__ . '/config.php';
    if (!is_file($cfgFile)) {
        return false;
    }
    $cfg = require $cfgFile;
    $key = is_array($cfg) ? (string)($cfg['admin_setup_key'] ?? '') : '';
    if (strlen($key) < 16) {
        return false;
    }
    $given = (string)($_GET['setup'] ?? $_POST['setup_key'] ?? '');
    return $given !== '' && hash_equals($key, $given);
}

/* Кто владелец админки. Задаётся в config.php: 'admin_owner' => 'логин'.
   Если не задан — владельцем считается самая первая учётка (кто создал админку).
   Создавать новых пользователей может только владелец: иначе любой добавленный
   администратор заводит себе ещё учёток и «расползается» доступ к ценам. */
function owner_login(): string
{
    $cfgFile = __DIR__ . '/config.php';
    if (is_file($cfgFile)) {
        $cfg = require $cfgFile;
        $owner = is_array($cfg) ? trim((string)($cfg['admin_owner'] ?? '')) : '';
        if ($owner !== '') {
            return $owner;
        }
    }
    $users = admins_load();
    usort($users, static fn($a, $b) => strcmp((string)($a['added'] ?? ''), (string)($b['added'] ?? '')));
    return (string)($users[0]['login'] ?? '');
}

function is_owner(?string $user): bool
{
    $owner = owner_login();
    return $user !== null && $owner !== '' && mb_strtolower($user) === mb_strtolower($owner);
}

/* ─────────────────────────────── POST-действия ────────────────────────── */

$user = current_user();
$ip   = (string)($_SERVER['REMOTE_ADDR'] ?? '0.0.0.0');

/* доверенное устройство: вход без пароля и кода, если cookie жив */
if (!$user) {
    $devLogin = device_user();
    if ($devLogin !== null) {
        foreach (admins_load() as $u) {
            if ((string)$u['login'] === $devLogin) {
                $_SESSION['user'] = $devLogin;
                $user = $devLogin;
                break;
            }
        }
    }
}

$needSetup = !is_file(ADMIN_FILE);
$setupOpen = setup_allowed();

/* В сессии может остаться логин, которого уже нет в файле (например, после
   аварийного сброса data/admins.php). Такую сессию считаем недействительной. */
if ($user) {
    $alive = false;
    foreach (admins_load() as $u) {
        if ((string)$u['login'] === $user) {
            $alive = true;
            break;
        }
    }
    if (!$alive) {
        $_SESSION = [];
        session_destroy();
        $user = null;
    }
}

$stage     = (string)($_SESSION['stage'] ?? '');
$pending   = (string)($_SESSION['pending'] ?? '');

if (($_SERVER['REQUEST_METHOD'] ?? '') === 'POST') {
    $action = (string)($_POST['action'] ?? '');

    /* 1. первый запуск: логин, почта, пароль (пароль — первый фактор) */
    if ($action === 'setup') {
        if (!$needSetup) {
            redirect();
        }
        if (!$setupOpen) {
            http_response_code(403);
            exit('Первичная настройка закрыта: добавьте admin_setup_key в config.php и откройте admin.php?setup=ключ');
        }
        $login = trim((string)($_POST['login'] ?? ''));
        $email = trim((string)($_POST['email'] ?? ''));
        $p1    = (string)($_POST['pass1'] ?? '');
        $p2    = (string)($_POST['pass2'] ?? '');
        if (!preg_match('~^[a-zA-Z0-9._-]{3,32}$~', $login)) {
            flash('Логин: 3–32 символа, латиница, цифры, точка, дефис.');
            redirect();
        }
        if (!filter_var($email, FILTER_VALIDATE_EMAIL)) {
            flash('Укажите рабочий e-mail — на него придут уведомления о входах.');
            redirect();
        }
        if (mb_strlen($p1) < 10) {
            flash('Пароль не короче 10 символов: он первый фактор защиты.');
            redirect();
        }
        if ($p1 !== $p2) {
            flash('Пароли не совпадают.');
            redirect();
        }
        if (!admins_save([[
            'login'    => $login,
            'email'    => $email,
            'hash'     => password_hash($p1, PASSWORD_DEFAULT),
            'secret'   => '',
            'recovery' => [],
            'added'    => date('c'),
        ]])) {
            flash('Не удалось сохранить пользователя: проверьте права на папку data/.');
            redirect();
        }
        audit($login, 'user.create', [['k' => $login, 'note' => 'первый администратор, ' . $email]]);
        $_SESSION['pending'] = $login;
        $_SESSION['stage']   = 'totp_setup';
        flash('Теперь подключите приложение-аутентификатор.');
        redirect();
    }

    if (!csrf_ok()) {
        flash('Страница устарела. Обновите её и попробуйте снова.');
        redirect();
    }

    /* 2. вход: почта/логин + пароль */
    if ($action === 'login') {
        $who  = (string)($_POST['who'] ?? '');
        $pass = (string)($_POST['pass'] ?? '');
        if (!throttle_check($ip)) {
            flash('Слишком много попыток входа. Подождите 15 минут.');
            redirect();
        }
        $found = find_user($who);
        if (!$found || !password_verify($pass, (string)($found['hash'] ?? ''))) {
            throttle_fail($ip);
            flash('Неверный логин или пароль.');
            redirect();
        }
        throttle_reset($ip);
        audit((string)$found['login'], 'auth.password', [['k' => 'password', 'note' => 'верный пароль']]);

        /* Учётка без приложения-аутентификатора: только пароль. Заводится для директора —
           ему важна простота входа, лишние шаги только отпугивают. Риск снижен паролем
           от 10 символов и HTTPS; если станет некомфортно — включается приложение. */
        if (array_key_exists('totp', $found) && $found['totp'] === false) {
            session_regenerate_id(true);
            $_SESSION['user'] = (string)$found['login'];
            device_new((string)$found['login']);
            audit((string)$found['login'], 'auth.login', [['k' => 'password', 'note' => 'вход без приложения']]);
            send_mail((string)$found['email'], 'Вход в админку УНГС',
                "Выполнен вход в админку УНГС.\n\nВремя: " . date('d.m.Y H:i') . "\nIP: {$ip}\n\n"
                . "Если это были не вы — смените пароль и удалите data/admins.php на сервере.");
            flash('Вы вошли.');
            redirect();
        }

        $_SESSION['pending'] = (string)$found['login'];
        $_SESSION['stage']   = empty($found['secret']) ? 'totp_setup' : 'totp';
        redirect();
    }

    /* 3. код из приложения: и первичная настройка, и обычный вход */
    if ($action === 'verify_totp') {
        if ($pending === '') {
            flash('Сначала введите логин и пароль.');
            redirect();
        }
        $found = find_user($pending);
        if (!$found) {
            $_SESSION = [];
            flash('Учётная запись не найдена.');
            redirect();
        }
        /* при первичной настройке секрет уже сохранён на странице — берём его */
        $secret = b32_decode((string)($found['secret'] ?? ''));
        if ($secret === '') {
            flash('Секрет не найден. Начните настройку заново.');
            redirect();
        }
        $code = (string)($_POST['code'] ?? '');
        if (!totp_verify($secret, $code)) {
            throttle_fail($ip);
            flash('Код не подошёл. Проверьте время на телефоне — оно должно быть точным.');
            redirect();
        }
        throttle_reset($ip);
        $first = ($stage === 'totp_setup');
        unset($_SESSION['pending'], $_SESSION['stage'], $_SESSION['show_recovery']);
        session_regenerate_id(true);
        $_SESSION['user'] = (string)$found['login'];
        device_new((string)$found['login']);
        audit((string)$found['login'], 'auth.login', [['k' => 'totp', 'note' => $first ? 'первый вход, 2FA настроена' : 'вход по коду']]);
        if (!$first) {
            send_mail((string)$found['email'], 'Вход в админку УНГС',
                "Выполнен вход в админку УНГС.

Время: " . date('d.m.Y H:i') . "
IP: {$ip}
"
                . "Устройство: " . mb_substr((string)($_SERVER['HTTP_USER_AGENT'] ?? ''), 0, 120) . "

"
                . "Если это были не вы — смените пароль почты и удалите data/admins.php на сервере.");
        }
        flash($first ? 'Готово. Приложение подключено, вход выполнен.' : 'Вы вошли.');
        redirect();
    }

    /* 4. вход по резервному коду (телефон потерян) */
    if ($action === 'verify_recovery') {
        if ($pending === '') {
            flash('Сначала введите логин и пароль.');
            redirect();
        }
        $found = find_user($pending);
        if (!$found) {
            $_SESSION = [];
            redirect();
        }
        $code = strtoupper(preg_replace('~[^A-Za-z0-9]~', '', (string)($_POST['recovery'] ?? '')) ?? '');
        $hash = hash('sha256', $code);
        $list = (array)($found['recovery'] ?? []);
        $hit  = array_search($hash, $list, true);
        if ($hit === false) {
            throttle_fail($ip);
            flash('Резервный код не подошёл.');
            redirect();
        }
        $users = admins_load();
        foreach ($users as $i => $u) {
            if ((string)$u['login'] === (string)$found['login']) {
                $users[$i]['recovery'] = array_values(array_diff($list, [$hash]));
            }
        }
        admins_save($users);
        unset($_SESSION['pending'], $_SESSION['stage']);
        session_regenerate_id(true);
        $_SESSION['user'] = (string)$found['login'];
        device_new((string)$found['login']);
        audit((string)$found['login'], 'auth.login', [['k' => 'recovery', 'note' => 'вход по резервному коду']]);
        flash('Вы вошли по резервному коду. Он больше не действует — выпустите новые.');
        redirect();
    }

    /* 5. выход: сессия + текущее устройство (иначе «выход» сразу отменялся бы сам) */
    if ($action === 'logout') {
        if ($user) {
            audit($user, 'auth.logout', []);
        }
        device_drop_current();
        $stage = '';
        $_SESSION = [];
        session_destroy();
        redirect();
    }

    /* 6. выйти на всех устройствах */
    if ($action === 'logout_all' && $user) {
        $n = device_forget_user($user);
        $secure = (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off');
        setcookie(DEVICE_COOKIE, '', ['expires' => time() - 3600, 'path' => '/', 'httponly' => true, 'samesite' => 'Lax', 'secure' => $secure]);
        audit($user, 'auth.logout_all', [['k' => 'devices', 'note' => 'сброшено устройств: ' . $n]]);
        $_SESSION = [];
        session_destroy();
        flash('Все устройства отключены. Войдите заново.');
        redirect();
    }

    /* дальше — только для вошедших */
    if (!$user) {
        flash('Сначала войдите.');
        redirect();
    }

    /* 4. сохранение цен и остатков */
    if ($action === 'save') {
        $stock   = stock_load();
        $items   = $stock['items'];
        $prices  = (array)($_POST['p'] ?? []);
        $qtys    = (array)($_POST['q'] ?? []);
        $changes = [];
        $errors  = [];

        foreach ($items as $key => $old) {
            if (!isset($prices[$key]) || !isset($qtys[$key])) {
                continue;
            }
            $rawPrice = str_replace(',', '.', trim((string)$prices[$key]));
            $rawQty   = trim((string)$qtys[$key]);

            if ($rawPrice === '' || !is_numeric($rawPrice) || (float)$rawPrice < 0) {
                $errors[] = $key;
                continue;
            }
            if ($rawQty === '' || !preg_match('~^\d+$~', $rawQty)) {
                $errors[] = $key;
                continue;
            }

            $price = round((float)$rawPrice, 2);
            $qty   = (int)$rawQty;
            if ($price > 10_000_000 || $qty > 1_000_000) {
                $errors[] = $key;
                continue;
            }

            $oldPrice = $old['price'] ?? null;
            $oldQty   = $old['qty'] ?? null;
            if ((float)$oldPrice === $price && (int)$oldQty === $qty) {
                continue;
            }
            $items[$key] = ['qty' => $qty, 'price' => $price];
            $changes[] = [
                'k'     => $key,
                'price' => [$oldPrice, $price],
                'qty'   => [$oldQty, $qty],
            ];
        }

        if ($errors) {
            flash('Не сохранено, проверьте строки: ' . implode(', ', array_slice($errors, 0, 8))
                . (count($errors) > 8 ? ' и ещё ' . (count($errors) - 8) : ''));
            redirect();
        }
        if (!$changes) {
            flash('Изменений нет — сохранять нечего.');
            redirect();
        }

        backup_stock();
        $stock['items']   = $items;
        $stock['updated'] = date('Y-m-d');
        $stock['source']  = 'админка';
        if (!write_json(STOCK_FILE, $stock)) {
            flash('Не удалось записать data/stock.json: проверьте права на папку data/.');
            redirect();
        }
        audit($user, 'stock.save', $changes);
        flash('Сохранено: ' . count($changes) . ' ' . plural(count($changes), 'строка', 'строки', 'строк') . '.');
        redirect();
    }

    /* 5. добавить позицию */
    if ($action === 'add') {
        $code  = trim((string)($_POST['code'] ?? ''));
        $steel = steel_slug((string)($_POST['steel'] ?? 'u2'));
        $price = str_replace(',', '.', trim((string)($_POST['price'] ?? '')));
        $qty   = trim((string)($_POST['qty'] ?? '0'));

        if (!preg_match('~^[А-ЯЁA-Zа-яёa-z0-9]{1,12}$~u', $code)) {
            flash('Обозначение: до 12 символов, без пробелов (например П35 или БХ152).');
            redirect();
        }
        if (!is_numeric($price) || (float)$price < 0) {
            flash('Цена должна быть числом.');
            redirect();
        }
        if (!preg_match('~^\d+$~', $qty)) {
            flash('Остаток должен быть целым числом.');
            redirect();
        }
        $key = $code . '|' . $steel;
        $stock = stock_load();
        if (isset($stock['items'][$key])) {
            flash('Такая позиция уже есть: ' . $code . ' (' . steel_label($steel) . ').');
            redirect();
        }
        backup_stock();
        $stock['items'][$key] = ['qty' => (int)$qty, 'price' => round((float)$price, 2)];
        $stock['updated'] = date('Y-m-d');
        if (!write_json(STOCK_FILE, $stock)) {
            flash('Не удалось записать data/stock.json.');
            redirect();
        }
        audit($user, 'stock.add', [['k' => $key, 'price' => [null, (float)$price], 'qty' => [null, (int)$qty]]]);
        flash('Добавлено: ' . $code . ' (' . steel_label($steel) . ').');
        redirect();
    }

    /* 6. убрать позицию из учёта */
    if ($action === 'delete') {
        $key   = (string)($_POST['key'] ?? '');
        $stock = stock_load();
        if (isset($stock['items'][$key])) {
            backup_stock();
            $old = $stock['items'][$key];
            unset($stock['items'][$key]);
            $stock['updated'] = date('Y-m-d');
            if (write_json(STOCK_FILE, $stock)) {
                audit($user, 'stock.delete', [['k' => $key, 'price' => [$old['price'] ?? null, null], 'qty' => [$old['qty'] ?? null, null]]]);
                flash('Убрано из учёта: ' . $key . '. На сайте вернётся цена из собранной страницы.');
            } else {
                flash('Не удалось записать data/stock.json.');
            }
        }
        redirect();
    }

    /* 7. добавить пользователя — только владелец админки */
    if ($action === 'user_add') {
        if (!is_owner($user)) {
            audit($user ?? '-', 'user.create.denied', [['k' => trim((string)($_POST['login'] ?? '-')),
                'note' => 'не владелец админки, владелец: ' . (owner_login() ?: 'не задан')]]);
            flash('Создавать учётные записи может только владелец админки.');
            redirect();
        }
        $login = trim((string)($_POST['login'] ?? ''));
        $email = trim((string)($_POST['email'] ?? ''));
        if (!preg_match('~^[a-zA-Z0-9._-]{3,32}$~', $login)) {
            flash('Логин: 3–32 символа, латиница, цифры, точка, дефис.');
            redirect();
        }
        $pass = (string)($_POST['pass'] ?? '');
        if (!filter_var($email, FILTER_VALIDATE_EMAIL)) {
            flash('Укажите рабочий e-mail — на него придут уведомления о входах.');
            redirect();
        }
        if (mb_strlen($pass) < 10) {
            flash('Пароль не короче 10 символов.');
            redirect();
        }
        $users = admins_load();
        foreach ($users as $u) {
            if (mb_strtolower((string)$u['login']) === mb_strtolower($login)) {
                flash('Пользователь с таким логином уже есть.');
                redirect();
            }
            if (mb_strtolower((string)($u['email'] ?? '')) === mb_strtolower($email)) {
                flash('Этот e-mail уже закреплён за другой учёткой.');
                redirect();
            }
        }
        if (count($users) >= 10) {
            flash('Больше 10 учётных записей не нужно.');
            redirect();
        }
        $users[] = [
            'login'    => $login,
            'email'    => $email,
            'hash'     => password_hash($pass, PASSWORD_DEFAULT),
            'secret'   => '',
            'recovery' => [],
            /* галочка «вход только по паролю»: для директора, чтобы не возиться с приложением */
            'totp'     => empty($_POST['no_totp']),
            'added'    => date('c'),
        ];
        if (!admins_save($users)) {
            flash('Не удалось сохранить пользователя.');
            redirect();
        }
        audit($user, 'user.create', [['k' => $login, 'note' => $email]]);
        flash('Пользователь добавлен: ' . $login . ' (' . $email . ').');
        redirect();
    }
}

function plural(int $n, string $one, string $few, string $many): string
{
    $n = abs($n) % 100;
    $n1 = $n % 10;
    if ($n > 10 && $n < 20) {
        return $many;
    }
    if ($n1 > 1 && $n1 < 5) {
        return $few;
    }
    if ($n1 === 1) {
        return $one;
    }
    return $many;
}

/* ─────────────── Excel: выгрузка и загрузка цен и остатков ───────────────
   Своя запись xlsx: на хостинге есть ZipArchive, а тянуть PHPExcel ради четырёх
   колонок нет смысла. Тот же файл служит формой для обратной загрузки. */

function xlsx_esc(string $s): string
{
    return htmlspecialchars($s, ENT_QUOTES | ENT_XML1, 'UTF-8');
}

function xlsx_cell(string $ref, $value): string
{
    if ($value === null || $value === '') {
        return '';
    }
    if (is_int($value) || is_float($value)) {
        return '<c r="' . $ref . '"><v>' . $value . '</v></c>';
    }
    return '<c r="' . $ref . '" t="inlineStr"><is><t>' . xlsx_esc((string)$value) . '</t></is></c>';
}

function xlsx_build(array $items): string
{
    $rows = [['Позиция', 'Исполнение', 'Цена, ₽', 'Остаток, шт']];
    foreach ($items as $key => $it) {
        [$code, $steel] = split_key((string)$key);
        $rows[] = [$code, steel_label($steel), (float)($it['price'] ?? 0), (int)($it['qty'] ?? 0)];
    }
    $sheet = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        . '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        . '<cols><col min="1" max="1" width="16" customWidth="1"/>'
        . '<col min="2" max="2" width="14" customWidth="1"/>'
        . '<col min="3" max="4" width="14" customWidth="1"/></cols><sheetData>';
    foreach ($rows as $r => $cells) {
        $sheet .= '<row r="' . ($r + 1) . '">';
        foreach ($cells as $c => $value) {
            $sheet .= xlsx_cell(chr(65 + $c) . ($r + 1), $value);
        }
        $sheet .= '</row>';
    }
    $sheet .= '</sheetData></worksheet>';

    $parts = [
        '[Content_Types].xml' => '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            . '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            . '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            . '<Default Extension="xml" ContentType="application/xml"/>'
            . '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            . '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            . '</Types>',
        '_rels/.rels' => '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            . '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            . '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            . '</Relationships>',
        'xl/workbook.xml' => '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            . '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            . 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            . '<sheets><sheet name="Остатки" sheetId="1" r:id="rId1"/></sheets></workbook>',
        'xl/_rels/workbook.xml.rels' => '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            . '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            . '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            . '</Relationships>',
        'xl/worksheets/sheet1.xml' => $sheet,
    ];

    $tmp = tempnam(sys_get_temp_dir(), 'ungsxlsx');
    $zip = new ZipArchive();
    if ($zip->open($tmp, ZipArchive::OVERWRITE) !== true) {
        return '';
    }
    foreach ($parts as $name => $content) {
        $zip->addFromString($name, $content);
    }
    $zip->close();
    $bytes = (string)file_get_contents($tmp);
    @unlink($tmp);
    return $bytes;
}

/** Читает нашу же книгу: строка → [код, исполнение, цена, остаток]. */
function xlsx_rows(string $path): array
{
    $zip = new ZipArchive();
    if ($zip->open($path) !== true) {
        return [];
    }
    $sheet = (string)$zip->getFromName('xl/worksheets/sheet1.xml');
    $sharedRaw = $zip->getFromName('xl/sharedStrings.xml');
    $zip->close();
    if ($sheet === '') {
        return [];
    }
    $shared = [];
    if ($sharedRaw) {
        $sx = @simplexml_load_string($sharedRaw);
        if ($sx) {
            foreach ($sx->si as $si) {
                $shared[] = (string)($si->t ?? '');
            }
        }
    }
    $xml = @simplexml_load_string($sheet);
    if (!$xml) {
        return [];
    }
    $out = [];
    foreach ($xml->sheetData->row as $row) {
        $cells = [];
        foreach ($row->c as $c) {
            $col = preg_replace('~[0-9]+~', '', (string)$c['r']);
            $type = (string)$c['t'];
            if ($type === 'inlineStr') {
                $value = (string)$c->is->t;
            } elseif ($type === 's') {
                $value = $shared[(int)$c->v] ?? '';
            } else {
                $value = (string)$c->v;
            }
            $cells[$col] = trim($value);
        }
        if (isset($cells['A']) && $cells['A'] !== '') {
            $out[] = [$cells['A'], $cells['B'] ?? '', $cells['C'] ?? '', $cells['D'] ?? ''];
        }
    }
    return $out;
}

/* выгрузка: admin.php?export=xlsx */
if (isset($_GET['export']) && $user) {
    $snap  = stock_load();
    $bytes = xlsx_build((array)($snap['items'] ?? []));
    header('Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
    header('Content-Disposition: attachment; filename="ungs-ostaki-' . date('Y-m-d') . '.xlsx"');
    header('Content-Length: ' . strlen($bytes));
    echo $bytes;
    exit;
}

/* загрузка: тот же файл после правки */
if (($_SERVER['REQUEST_METHOD'] ?? '') === 'POST' && $action === 'import' && $user) {
    if (!csrf_ok()) {
        flash('Страница устарела. Обновите её и повторите.');
        redirect();
    }
    $file = $_FILES['file'] ?? null;
    if (!$file || (int)($file['error'] ?? 1) !== UPLOAD_ERR_OK) {
        flash('Файл не загрузился. Попробуйте ещё раз.');
        redirect();
    }
    if ((int)$file['size'] > 3 * 1024 * 1024) {
        flash('Файл больше 3 МБ — это не наш шаблон.');
        redirect();
    }
    $parsed = xlsx_rows((string)$file['tmp_name']);
    if (!$parsed) {
        flash('Не удалось прочитать файл. Скачайте форму с этой страницы и заполните её.');
        redirect();
    }

    $snap   = stock_load();
    $items  = (array)($snap['items'] ?? []);
    $changes = [];
    $unknown = [];

    foreach ($parsed as $n => $row) {
        if ($n === 0 && mb_strtolower((string)$row[0]) === 'позиция') {
            continue;                       // строка заголовка
        }
        $code  = trim((string)$row[0]);
        $steelRaw = mb_strtoupper(trim((string)$row[1]));
        $steel = steel_slug((string)$row[1]);
        $price = trim(str_replace([' ', ','], ['', '.'], (string)$row[2]));
        $qty   = trim((string)$row[3]);
        if ($code === '' || !is_numeric($price) || !preg_match('~^\d+$~', $qty)) {
            continue;
        }
        $key = $code . '|' . $steel;
        if (!isset($items[$key])) {
            $unknown[] = $code . ' ' . steel_label($steel);
            continue;
        }
        $newPrice = round((float)$price, 2);
        $newQty   = (int)$qty;
        if ($newPrice > 10_000_000 || $newQty > 1_000_000) {
            continue;
        }
        $oldPrice = $items[$key]['price'] ?? null;
        $oldQty   = $items[$key]['qty'] ?? null;
        if ((float)$oldPrice === $newPrice && (int)$oldQty === $newQty) {
            continue;
        }
        $items[$key] = ['qty' => $newQty, 'price' => $newPrice];
        $changes[] = ['k' => $key, 'price' => [$oldPrice, $newPrice], 'qty' => [$oldQty, $newQty]];
    }

    if (!$changes) {
        flash('В файле нет отличий от текущих цен и остатков.'
            . ($unknown ? ' Не найдены в учёте: ' . implode(', ', array_slice($unknown, 0, 5)) : ''));
        redirect();
    }

    backup_stock();
    $snap['items']   = $items;
    $snap['updated'] = date('Y-m-d');
    $snap['source']  = 'загрузка Excel (' . mb_substr((string)($file['name'] ?? ''), 0, 60) . ')';
    if (!write_json(STOCK_FILE, $snap)) {
        flash('Не удалось записать data/stock.json: проверьте права на папку data/.');
        redirect();
    }
    audit($user, 'stock.import', $changes);
    flash('Из файла обновлено строк: ' . count($changes) . '.'
        . ($unknown ? ' Пропущены незнакомые позиции: ' . implode(', ', array_slice($unknown, 0, 5)) . '.' : ''));
    redirect();
}

/* смена своего пароля из админки */
if (($_SERVER['REQUEST_METHOD'] ?? '') === 'POST' && $action === 'pass_change' && $user) {
    if (!csrf_ok()) {
        flash('Страница устарела. Обновите её и повторите.');
        redirect();
    }
    $old = (string)($_POST['pass_old'] ?? '');
    $new1 = (string)($_POST['pass_new1'] ?? '');
    $new2 = (string)($_POST['pass_new2'] ?? '');
    $users = admins_load();
    $idx = null;
    foreach ($users as $i => $u) {
        if ((string)$u['login'] === $user) {
            $idx = $i;
        }
    }
    if ($idx === null) {
        flash('Учётная запись не найдена.');
        redirect();
    }
    if (!password_verify($old, (string)($users[$idx]['hash'] ?? ''))) {
        flash('Текущий пароль не подошёл.');
        redirect();
    }
    if (mb_strlen($new1) < 10) {
        flash('Новый пароль короче 10 символов.');
        redirect();
    }
    if ($new1 !== $new2) {
        flash('Новые пароли не совпадают.');
        redirect();
    }
    if ($new1 === $old) {
        flash('Новый пароль совпадает с текущим.');
        redirect();
    }
    $users[$idx]['hash'] = password_hash($new1, PASSWORD_DEFAULT);
    if (!admins_save($users)) {
        flash('Не удалось сохранить пароль: проверьте права на папку data/.');
        redirect();
    }
    /* старые доверенные устройства больше не должны пускать без пароля */
    device_forget_user($user);
    audit($user, 'user.password', [['k' => $user, 'note' => 'смена своего пароля']]);
    send_mail((string)($users[$idx]['email'] ?? ''), 'Пароль в админке УНГС изменён',
        "Пароль от админки УНГС изменён.\n\nВремя: " . date('d.m.Y H:i')
        . "\nIP: " . (string)($_SERVER['REMOTE_ADDR'] ?? '') . "\n\n"
        . "Все доверенные устройства отключены.\n"
        . "Если это были не вы — сразу напишите администратору сайта.");
    flash('Пароль изменён. Доверенные устройства отключены — на них нужно войти заново.');
    redirect();
}

/* ───────────────────────────────── разметка ───────────────────────────── */

$needSetup = !is_file(ADMIN_FILE);
if ($needSetup && !$setupOpen) {
    http_response_code(403);
}

/* Первичная настройка 2FA: секрет и резервные коды создаём один раз и показываем */
$setupSecrets = null;
if (!$user && $stage === 'totp_setup' && $pending !== '') {
    $found = find_user($pending);
    if ($found) {
        if (empty($found['secret'])) {
            $s = totp_new_secret();
            $r = recovery_new();
            $users = admins_load();
            foreach ($users as $i => $u) {
                if ((string)$u['login'] === (string)$found['login']) {
                    $users[$i]['secret']   = $s['b32'];
                    $users[$i]['recovery'] = $r['hash'];
                }
            }
            admins_save($users);
            $_SESSION['show_recovery'] = $r['plain'];

            /* Резервные коды сразу уходят на почту: набирать 32 символа ключа руками
               тяжело, а коды нужно сохранить до того, как закроется страница.
               В письме просим распечатать или сохранить и удалить письмо. */
            $codesForMail = implode("\n", (array)$r['plain']);
            @send_mail((string)($found['email'] ?? ''), 'Резервные коды админки УНГС',
                "Резервные коды для входа в админку УНГС\n\n"
                . $codesForMail . "\n\n"
                . "Каждый код срабатывает один раз и заменяет код из приложения,\n"
                . "если телефон потерялся или недоступен.\n\n"
                . "Что сделать сейчас:\n"
                . "1. Распечатайте это письмо или перепишите коды в надёжное место.\n"
                . "2. Удалите письмо из почты — в переписке коды хранить нельзя.\n\n"
                . "Админка: https://ungs-ural.ru/admin.php\n");

            $found['secret'] = $s['b32'];
        }
        $setupSecrets = [
            'b32'      => (string)$found['secret'],
            'uri'      => totp_uri((string)$found['secret'], (string)$found['login']),
            'recovery' => (array)($_SESSION['show_recovery'] ?? []),
        ];
    }
}

$stock     = $needSetup || !$user ? null : stock_load();
$users     = $needSetup || !$user ? [] : admins_load();
$msg       = flash();
$rows      = $stock['items'] ?? [];
uksort($rows, static function ($a, $b) {
    [$ca, $sa] = split_key((string)$a);
    [$cb, $sb] = split_key((string)$b);
    $ta = preg_match('~^Пф~u', $ca) ? 0 : (preg_match('~^П~u', $ca) ? 1 : (preg_match('~^БХ~u', $ca) ? 2 : 3));
    $tb = preg_match('~^Пф~u', $cb) ? 0 : (preg_match('~^П~u', $cb) ? 1 : (preg_match('~^БХ~u', $cb) ? 2 : 3));
    if ($ta !== $tb) {
        return $ta <=> $tb;
    }
    $na = (int)preg_replace('~\D~', '', $ca);
    $nb = (int)preg_replace('~\D~', '', $cb);
    if ($na !== $nb) {
        return $na <=> $nb;
    }
    /* внутри одного обозначения сначала углеродистая (У2), потом нержавеющая (К1) */
    $bySteel = ($sa === 'k1' ? 1 : 0) <=> ($sb === 'k1' ? 1 : 0);
    return $bySteel !== 0 ? $bySteel : strcmp($ca . $sa, $cb . $sb);
});
?><!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>УНГС · остатки и цены</title>
<style>
  :root{
    --bg:#0f1216; --sf:#161b22; --sf2:#1d232c; --tx:#e8ecf1; --tx2:#9aa6b4;
    --ln:#2a323c; --am:#d9a441; --ok:#5cb87a; --err:#e06c6c;
    --r:8px; --mono:ui-monospace,"JetBrains Mono",Consolas,monospace;
  }
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--tx);
    font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif}
  a{color:var(--am)}
  .wrap{max-width:1080px;margin:0 auto;padding:20px 16px 80px}
  header.top{display:flex;align-items:center;gap:16px;flex-wrap:wrap;
    padding:14px 16px;background:var(--sf);border:1px solid var(--ln);border-radius:var(--r);margin-bottom:20px}
  .brand{font-weight:700;letter-spacing:.02em}
  .brand span{color:var(--am)}
  .who{margin-left:auto;color:var(--tx2);font-size:14px}
  h2{font-size:17px;margin:28px 0 10px}
  .card{background:var(--sf);border:1px solid var(--ln);border-radius:var(--r);padding:16px}
  .msg{padding:12px 14px;border-radius:var(--r);margin-bottom:16px;border:1px solid}
  .msg.ok{border-color:#2f5c40;background:#14231a;color:#b9e3c6}
  .msg.err{border-color:#66353a;background:#241618;color:#f0c0c4}
  label{display:block;font-size:13px;color:var(--tx2);margin-bottom:5px}
  input[type=text],input[type=password],input[type=number],input[type=email],input[type=search]{width:100%;padding:9px 11px;
    background:var(--sf2);border:1px solid var(--ln);border-radius:6px;color:var(--tx);font-size:15px}
  input:focus{outline:2px solid var(--am);outline-offset:1px}
  .btn{display:inline-flex;align-items:center;justify-content:center;padding:9px 16px;
    border-radius:6px;border:1px solid var(--ln);line-height:1.2;
    background:var(--sf2);color:var(--tx);font-size:15px;cursor:pointer;text-decoration:none;
    box-sizing:border-box;font-family:inherit}
  .btn:hover{border-color:var(--am)}
  .btn--am{background:var(--am);border-color:var(--am);color:#1a1206;font-weight:600}
  .btn--sm{padding:0 12px;height:32px;font-size:13px}
  .btn--err{color:var(--err);border-color:#4a2a2d}
  /* в шапке и на строке файлов кнопки разной природы (a, label, button):
     высота и выравнивание заданы жёстко, иначе одна стоит на пиксель выше другой */
  .who{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
  .who form{display:inline-flex;align-items:center;margin:0}
  .filebar .btn,.search .btn{height:32px}
  .grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px}
  .grid3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:14px}
  .row{display:flex;gap:14px;flex-wrap:wrap;align-items:flex-end}
  table{width:100%;border-collapse:collapse;font-size:14px}
  th,td{padding:8px 10px;border-bottom:1px solid var(--ln);text-align:left;vertical-align:middle}
  th{position:sticky;top:0;background:var(--sf2);font-size:12px;text-transform:uppercase;
    letter-spacing:.06em;color:var(--tx2);z-index:1}
  td.code{font-family:var(--mono);white-space:nowrap}
  td input{padding:6px 8px;font-family:var(--mono);font-size:14px}
  td.p input{text-align:right}
  td.q input{text-align:right;max-width:110px}
  .hint{color:var(--tx2);font-size:13px}
  .tag{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px;
    background:var(--sf2);border:1px solid var(--ln);color:var(--tx2)}
  .tag--k1{border-color:#4a3a1e;color:#e2bf7a;background:#211a0f}
  .savebar{position:sticky;bottom:0;background:linear-gradient(180deg,transparent,var(--bg) 30%);
    padding:14px 0 4px;display:flex;gap:12px;align-items:center;margin-top:10px}
  .log{font-family:var(--mono);font-size:12.5px;color:var(--tx2);white-space:pre-wrap}
  .log b{color:var(--tx);font-weight:600}
  details{margin-top:10px}
  summary{cursor:pointer;color:var(--am);font-size:14px}
  .search{margin:0 0 12px;max-width:320px}
  .tbl-scroll{max-height:65vh;overflow:auto;border:1px solid var(--ln);border-radius:var(--r)}
  @media (max-width:640px){
    .grid2,.grid3{grid-template-columns:1fr}
    .tbl-scroll{max-height:none}
    td.q input{max-width:80px}
  }
  /* фильтры и обмен файлами */
  .flt{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:0 0 10px}
  .flt__lbl{font-size:12.5px;color:var(--tx-3);letter-spacing:.04em;text-transform:uppercase}
  .flt__btn{border:1px solid var(--ln);background:var(--sf2);color:var(--tx-2);border-radius:999px;
    padding:5px 12px;font-size:13px;cursor:pointer;font-family:inherit}
  .flt__btn:hover{border-color:var(--am)}
  .flt__btn[aria-pressed="true"]{background:var(--am);border-color:var(--am);color:#111;font-weight:600}
  .filebar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:0 0 12px}
  .dropzone{border:2px dashed var(--ln);border-radius:10px;padding:14px 16px;margin:0 0 14px;
    font-size:13.5px;color:var(--tx-3);text-align:center;transition:border-color .15s,background .15s}
  .dropzone.is-over{border-color:var(--am);background:rgba(192,139,46,.08);color:var(--tx-1)}
</style>
<script src="assets/qr.min.js"></script>
</head>
<body>
<div class="wrap">
  <header class="top">
    <div class="brand">УНГС <span>·</span> остатки и цены</div>
    <?php if ($user): ?>
      <div class="who">
        <?= e($user) ?>
        <form method="post" style="display:inline">
          <input type="hidden" name="action" value="logout">
          <input type="hidden" name="csrf" value="<?= e(csrf_token()) ?>">
          <button class="btn btn--sm" type="submit">Выйти</button>
        </form>
        <form method="post" style="display:inline"
              onsubmit="return confirm('Отключить все доверенные устройства? На них придётся входить заново — пароль и код приложения.')">
          <input type="hidden" name="action" value="logout_all">
          <input type="hidden" name="csrf" value="<?= e(csrf_token()) ?>">
          <button class="btn btn--sm btn--err" type="submit">Выйти на всех</button>
        </form>
      </div>
    <?php endif; ?>
  </header>

  <?php if ($msg): ?>
    <div class="msg <?= str_starts_with((string)$msg, 'Не ') || str_contains((string)$msg, 'Неверный') || str_contains((string)$msg, 'Слишком') || str_contains((string)$msg, 'Пароли') ? 'err' : 'ok' ?>">
      <?= e($msg) ?>
    </div>
  <?php endif; ?>

<?php if ($needSetup && !$setupOpen): ?>
  <h2>Настройка закрыта</h2>
  <div class="card" style="max-width:560px">
    <p class="hint" style="margin-top:0">
      Учёток пока нет, а создавать их без ключа нельзя: иначе первый, кто откроет этот адрес,
      получит доступ к ценам и остаткам.
    </p>
    <p class="hint">
      Как открыть: в <code>config.php</code> добавьте строку<br>
      <code>'admin_setup_key' =&gt; 'ключ из 16 и более символов',</code><br>
      затем откройте <code>admin.php?setup=ваш ключ</code> — появится форма создания администратора.
      Когда учётки созданы, ключ из настроек лучше убрать.
    </p>
  </div>

<?php elseif ($needSetup): ?>
  <h2>Первый запуск: создайте администратора</h2>
  <div class="card" style="max-width:460px">
    <p class="hint">Пароль — первый фактор, код из приложения-аутентификатора — второй.
      Вторую учётку (для заказчика) добавите ниже, когда войдёте.</p>
    <form method="post">
      <input type="hidden" name="action" value="setup">
      <div style="margin-bottom:12px">
        <label for="s_login">Логин</label>
        <input id="s_login" type="text" name="login" autocomplete="username" required>
      </div>
      <div style="margin-bottom:12px">
        <label for="s_email">E-mail для уведомлений о входах</label>
        <input id="s_email" type="email" name="email" autocomplete="email" required>
      </div>
      <div style="margin-bottom:12px">
        <label for="s_p1">Пароль (от 10 символов)</label>
        <input id="s_p1" type="password" name="pass1" autocomplete="new-password" required>
      </div>
      <div style="margin-bottom:16px">
        <label for="s_p2">Пароль ещё раз</label>
        <input id="s_p2" type="password" name="pass2" autocomplete="new-password" required>
      </div>
      <button class="btn btn--am" type="submit">Создать</button>
    </form>
  </div>

<?php elseif (!$user && $stage === 'totp_setup' && $setupSecrets): ?>
  <h2>Подключите приложение-аутентификатор</h2>
  <div class="card" style="max-width:640px">
    <p class="hint" style="margin-top:0">
      Откройте <b>Яндекс Ключ</b> (подойдёт и Google Authenticator, Aegis, 1Password),
      нажмите «Добавить» → «Сканировать QR-код» и наведите камеру на квадрат ниже.
    </p>
    <div id="qr" style="background:#fff;padding:10px;border-radius:8px;display:inline-block;line-height:0"></div>
    <style>#qr svg{display:block;width:220px;height:220px}</style>
    <script>
      (function () {
        var box = document.getElementById('qr');
        try {
          var qr = qrcode(0, 'M');
          qr.addData(<?= json_encode((string)$setupSecrets['uri'], JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE) ?>);
          qr.make();
          /* scalable:true давал svg без размеров — на экране оставался пустой белый прямоугольник. */
          box.innerHTML = qr.createSvgTag({ cellSize: 6, margin: 4 });
        } catch (e) {
          box.style.color = '#B00020';
          box.style.fontSize = '14px';
          box.textContent = 'QR не построился: ' + e.message + '. Откройте блок ниже и введите ключ вручную.';
        }
      })();
    </script>

    <details style="margin-top:16px">
      <summary>Камера не читает — ввести ключ вручную</summary>
      <p class="hint">В приложении выберите «Ввести ключ вручную» и наберите эти символы
        (пробелы для читаемости, вводить их не нужно):</p>
      <p style="font-family:var(--mono);font-size:18px;letter-spacing:.1em;background:var(--sf2);
                border:1px solid var(--ln);border-radius:6px;padding:12px 14px;word-break:break-all">
        <?= e(chunk_split((string)$setupSecrets['b32'], 4, ' ')) ?>
      </p>
      <p class="hint">Ссылка для телефона (скопируйте и откройте в браузере телефона):<br>
        <span style="word-break:break-all;font-size:12px"><?= e((string)$setupSecrets['uri']) ?></span></p>
    </details>

    <?php if (!empty($setupSecrets['recovery'])): ?>
      <h2 style="margin-top:24px">Резервные коды</h2>
      <p class="hint">Каждый срабатывает один раз, если телефон потеряется.
        <b>Эти же коды отправлены на вашу почту.</b> Распечатайте их или сохраните
        в менеджере паролей — и удалите письмо из почты.</p>
      <p style="font-family:var(--mono);font-size:16px;line-height:1.9;background:var(--sf2);
                border:1px solid var(--ln);border-radius:6px;padding:12px 14px;white-space:pre-line">
        <?= e(implode("\n", (array)$setupSecrets['recovery'])) ?>
      </p>
    <?php endif; ?>

    <form method="post" style="margin-top:20px">
      <input type="hidden" name="action" value="verify_totp">
      <input type="hidden" name="csrf" value="<?= e(csrf_token()) ?>">
      <div style="margin-bottom:14px">
        <label for="t_code">Код из приложения</label>
        <input id="t_code" type="text" name="code" inputmode="numeric" maxlength="6" required
               autocomplete="one-time-code"
               style="font-family:var(--mono);font-size:22px;letter-spacing:.25em;text-align:center">
      </div>
      <button class="btn btn--am" type="submit">Подтвердить и войти</button>
    </form>
  </div>

<?php elseif (!$user && $stage === 'totp'): ?>
  <h2>Код из приложения</h2>
  <div class="card" style="max-width:420px">
    <p class="hint" style="margin-top:0">Логин: <b><?= e($pending) ?></b>. Введите 6 цифр
      из Google Authenticator / Яндекс Ключа.</p>
    <form method="post">
      <input type="hidden" name="action" value="verify_totp">
      <input type="hidden" name="csrf" value="<?= e(csrf_token()) ?>">
      <div style="margin-bottom:16px">
        <label for="t_code2">Код</label>
        <input id="t_code2" type="text" name="code" inputmode="numeric" maxlength="6" required
               autocomplete="one-time-code" autofocus
               style="font-family:var(--mono);font-size:22px;letter-spacing:.25em;text-align:center">
      </div>
      <button class="btn btn--am" type="submit">Войти</button>
    </form>
    <details style="margin-top:16px">
      <summary>Нет телефона? Ввести резервный код</summary>
      <form method="post" style="margin-top:12px">
        <input type="hidden" name="action" value="verify_recovery">
        <input type="hidden" name="csrf" value="<?= e(csrf_token()) ?>">
        <div style="margin-bottom:12px">
          <label for="r_code">Резервный код вида A1B2-C3D4</label>
          <input id="r_code" type="text" name="recovery" autocomplete="off" required
                 style="font-family:var(--mono)">
        </div>
        <button class="btn" type="submit">Войти по резервному коду</button>
      </form>
    </details>
  </div>

<?php elseif (!$user): ?>
  <h2>Вход</h2>
  <div class="card" style="max-width:420px">
    <form method="post">
      <input type="hidden" name="action" value="login">
      <input type="hidden" name="csrf" value="<?= e(csrf_token()) ?>">
      <div style="margin-bottom:12px">
        <label for="l_who">E-mail или логин</label>
        <input id="l_who" type="text" name="who" autocomplete="username" required>
      </div>
      <div style="margin-bottom:16px">
        <label for="l_pass">Пароль</label>
        <input id="l_pass" type="password" name="pass" autocomplete="current-password" required>
      </div>
      <button class="btn btn--am" type="submit">Далее</button>
    </form>
    <p class="hint" style="margin-bottom:0;margin-top:12px">
      Два шага: пароль, затем код из приложения. С этого устройства вход запомнится на 30 дней.
    </p>
  </div>

<?php else: ?>

  <h2>Цены и остатки</h2>
  <p class="hint">
    Данные сайта: <b><?= e($stock['updated'] ?: '—') ?></b>
    <?php if (!empty($stock['source'])): ?>· источник: <?= e($stock['source']) ?><?php endif; ?>
    · позиций: <b><?= count($rows) ?></b>
  </p>

  <?php if (!$rows): ?>
    <div class="card">В файле пока нет ни одной позиции. Добавьте первую формой ниже.</div>
  <?php else: ?>
  <form method="post" id="stockForm">
    <input type="hidden" name="action" value="save">
    <input type="hidden" name="csrf" value="<?= e(csrf_token()) ?>">
    <div class="search" style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;max-width:none">
      <input type="text" id="find" placeholder="Поиск по обозначению…" autocomplete="off" style="max-width:260px">
      <button class="btn btn--sm" type="button" id="btnExport">Скачать Excel</button>
      <button class="btn btn--sm" type="button" id="btnImport">Загрузить Excel</button>
      <input id="xlsFile" type="file" name="file" accept=".xlsx" form="importForm" hidden>
    </div>
    <form method="post" id="importForm" action="admin.php" enctype="multipart/form-data">
      <input type="hidden" name="action" value="import">
      <input type="hidden" name="csrf" value="<?= e(csrf_token()) ?>">
    </form>
    <div class="dropzone" id="dropzone">
      Перетащите сюда файл <b>ungs-ostaki-….xlsx</b> после правки — цены и остатки обновятся сразу.
    </div>
    <div class="flt">
      <span class="flt__lbl">Тип</span>
      <button type="button" class="flt__btn" data-type="all" aria-pressed="true">Все</button>
      <button type="button" class="flt__btn" data-type="p" aria-pressed="false">П</button>
      <button type="button" class="flt__btn" data-type="pf" aria-pressed="false">Пф</button>
      <button type="button" class="flt__btn" data-type="bh" aria-pressed="false">БХ</button>
      <span class="flt__lbl" style="margin-left:10px">Исполнение</span>
      <button type="button" class="flt__btn" data-steel="all" aria-pressed="true">Все</button>
      <?php
      /* кнопки исполнений строим по данным: появится К3 — появится и кнопка */
      $steelSet = [];
      foreach ($rows as $key => $it) {
          [$c, $s] = split_key((string)$key);
          $steelSet[$s] = steel_label($s);
      }
      /* углеродистые (У) раньше нержавеющих (К), внутри — по номеру */
      uksort($steelSet, static function ($a, $b) {
          $ga = $a[0] === 'k' ? 1 : 0;
          $gb = $b[0] === 'k' ? 1 : 0;
          return $ga === $gb ? strnatcmp($a, $b) : $ga <=> $gb;
      });
      foreach ($steelSet as $slug => $label): ?>
        <button type="button" class="flt__btn" data-steel="<?= e($slug) ?>" aria-pressed="false"><?= e($label) ?></button>
      <?php endforeach; ?>
    </div>
    <div class="tbl-scroll">
      <table id="stockTable">
        <thead>
          <tr>
            <th style="width:110px">Обозначение</th>
            <th style="width:70px">Исп.</th>
            <th style="width:150px">Цена, ₽</th>
            <th style="width:130px">Остаток, шт</th>
            <th style="width:60px"></th>
          </tr>
        </thead>
        <tbody>
        <?php foreach ($rows as $key => $it):
            [$code, $steel] = split_key((string)$key);
            $type = preg_match('~^Пф~u', $code) ? 'pf'
                : (preg_match('~^П~u', $code) ? 'p'
                : (preg_match('~^БХ~u', $code) ? 'bh' : 'other')); ?>
          <tr data-search="<?= e(mb_strtolower($code)) ?>" data-type="<?= e($type) ?>" data-steel="<?= e($steel) ?>">
            <td class="code"><?= e($code) ?></td>
            <td><span class="tag <?= str_starts_with($steel, 'k') ? 'tag--k1' : '' ?>"><?= e(steel_label($steel)) ?></span></td>
            <td class="p"><input type="number" step="0.01" min="0" name="p[<?= e($key) ?>]" value="<?= e((string)($it['price'] ?? '')) ?>" inputmode="decimal"></td>
            <td class="q"><input type="number" step="1" min="0" name="q[<?= e($key) ?>]" value="<?= e((string)($it['qty'] ?? '0')) ?>" inputmode="numeric"></td>
            <td>
              <button class="btn btn--sm btn--err" type="submit" form="delForm<?= e(md5((string)$key)) ?>"
                      onclick="return confirm('Убрать <?= e($code . ' ' . steel_label($steel)) ?> из учёта? На сайте вернётся цена из собранной страницы.')"
                      title="Убрать из учёта">×</button>
            </td>
          </tr>
        <?php endforeach; ?>
        </tbody>
      </table>
    </div>
    <div class="savebar">
      <button class="btn btn--am" type="submit">Сохранить изменения</button>
      <span class="hint" id="dirty"></span>
    </div>
  </form>

  <?php foreach ($rows as $key => $it): ?>
    <form method="post" id="delForm<?= e(md5((string)$key)) ?>" style="display:none">
      <input type="hidden" name="action" value="delete">
      <input type="hidden" name="csrf" value="<?= e(csrf_token()) ?>">
      <input type="hidden" name="key" value="<?= e((string)$key) ?>">
    </form>
  <?php endforeach; ?>
  <?php endif; ?>

  <h2>Добавить позицию</h2>
  <div class="card">
    <form method="post" class="row">
      <input type="hidden" name="action" value="add">
      <input type="hidden" name="csrf" value="<?= e(csrf_token()) ?>">
      <div style="flex:1 1 160px">
        <label for="a_code">Обозначение</label>
        <input id="a_code" type="text" name="code" placeholder="П58 или БХ160" required>
      </div>
      <div style="flex:0 1 170px">
        <label for="a_steel">Исполнение</label>
        <input id="a_steel" type="text" name="steel" list="steelList" value="У2"
               placeholder="У2, К1, К3…" autocomplete="off"
               title="Можно вписать любое: У1, У3, К1, К3 или своё обозначение">
        <datalist id="steelList">
          <?php foreach (STEEL_LABELS as $slug => $label): ?>
            <option value="<?= e($label) ?>">
          <?php endforeach; ?>
        </datalist>
      </div>
      <div style="flex:0 1 130px">
        <label for="a_price">Цена, ₽</label>
        <input id="a_price" type="number" step="0.01" min="0" name="price" placeholder="695" required>
      </div>
      <div style="flex:0 1 120px">
        <label for="a_qty">Остаток, шт</label>
        <input id="a_qty" type="number" step="1" min="0" name="qty" value="0" required>
      </div>
      <div>
        <button class="btn btn--am" type="submit">Добавить</button>
      </div>
    </form>
    <p class="hint" style="margin-bottom:0">
      Если обозначения нет в прайсе, оно появится только в данных — таблицу прайса
      собираю я. Скажите, и добавлю строку в страницу.
    </p>
  </div>

  <h2>Настройки</h2>
  <div class="card" style="max-width:560px">
    <p class="hint" style="margin-top:0">
      Смена пароля для <b><?= e($user) ?></b>. После смены все доверенные устройства
      отключаются — на них придётся войти заново.
    </p>
    <form method="post">
      <input type="hidden" name="action" value="pass_change">
      <input type="hidden" name="csrf" value="<?= e(csrf_token()) ?>">
      <div style="margin-bottom:12px">
        <label for="p_old">Текущий пароль</label>
        <input id="p_old" type="password" name="pass_old" autocomplete="current-password" required>
      </div>
      <div style="margin-bottom:12px">
        <label for="p_new1">Новый пароль (от 10 символов)</label>
        <input id="p_new1" type="password" name="pass_new1" autocomplete="new-password" required>
      </div>
      <div style="margin-bottom:14px">
        <label for="p_new2">Новый пароль ещё раз</label>
        <input id="p_new2" type="password" name="pass_new2" autocomplete="new-password" required>
      </div>
      <button class="btn btn--am" type="submit">Сменить пароль</button>
    </form>
  </div>

  <h2>Пользователи</h2>
  <div class="card">
    <p class="hint" style="margin-top:0">
      Учётки:
      <?= e(implode('; ', array_map(static fn($u) => (string)$u['login'] . ' — ' . (string)($u['email'] ?? 'без почты')
          . (array_key_exists('totp', $u) && $u['totp'] === false
                ? ' (вход по паролю)'
                : (empty($u['secret']) ? ' (приложение не подключено)' : '')), $users))) ?>
    </p>
<?php if (!is_owner($user)): ?>
    <p class="hint" style="margin-bottom:0">Учётные записи создаёт владелец админки.
      Если нужен новый доступ — напишите ему.</p>
<?php else: ?>
    <p class="hint">Новый пользователь по умолчанию при первом входе подключит
      приложение-аутентификатор (QR-код покажет админка).
      Галочка ниже — для тех, кому нужен вход только по паролю: так заводится директор.</p>
    <form method="post" class="row">
      <input type="hidden" name="action" value="user_add">
      <input type="hidden" name="csrf" value="<?= e(csrf_token()) ?>">
      <div style="flex:1 1 160px">
        <label for="u_login">Новый логин</label>
        <input id="u_login" type="text" name="login" autocomplete="off" required>
      </div>
      <div style="flex:1 1 200px">
        <label for="u_email">E-mail для уведомлений</label>
        <input id="u_email" type="email" name="email" autocomplete="off" required>
      </div>
      <div style="flex:1 1 180px">
        <label for="u_pass">Пароль (от 10 символов)</label>
        <input id="u_pass" type="password" name="pass" autocomplete="new-password" required>
      </div>
      <div style="flex:1 1 100%">
        <label style="display:flex;gap:8px;align-items:center;text-transform:none;letter-spacing:0">
          <input type="checkbox" name="no_totp" value="1" style="width:auto;margin:0">
          <span>Вход только по паролю, без приложения (для директора)</span>
        </label>
      </div>
      <div>
        <button class="btn" type="submit">Добавить пользователя</button>
      </div>
    </form>
<?php endif; ?>
  </div>

  <h2>Журнал</h2>
  <div class="card">
    <?php $log = audit_tail(); ?>
    <?php if (!$log): ?>
      <p class="hint" style="margin:0">Пока пусто.</p>
    <?php else: ?>
      <details open>
        <summary>Последние <?= count($log) ?> записей</summary>
        <div class="log" style="margin-top:12px">
<?php foreach ($log as $rec):
    $when = htmlspecialchars((string)($rec['t'] ?? ''), ENT_QUOTES, 'UTF-8');
    $when = str_replace(['T', '+05:00'], [' ', ''], $when);
    $changesTxt = [];
    foreach ((array)($rec['changes'] ?? []) as $ch) {
        $k = (string)($ch['k'] ?? '');
        $parts = [];
        if (isset($ch['price'])) {
            $parts[] = 'цена ' . ($ch['price'][0] ?? '—') . ' → ' . ($ch['price'][1] ?? '—');
        }
        if (isset($ch['qty'])) {
            $parts[] = 'остаток ' . ($ch['qty'][0] ?? '—') . ' → ' . ($ch['qty'][1] ?? '—');
        }
        $changesTxt[] = $k . ($parts ? ': ' . implode(', ', $parts) : '');
    }
    if (count($changesTxt) > 6) {
        $changesTxt = array_slice($changesTxt, 0, 6);
        $changesTxt[] = '…';
    }
?>
<b><?= e($when) ?></b> <?= e((string)($rec['user'] ?? '')) ?> · <?= e((string)($rec['action'] ?? '')) ?>
<?= $changesTxt ? "\n  " . e(implode("\n  ", $changesTxt)) : '' ?>

<?php endforeach; ?>
        </div>
      </details>
    <?php endif; ?>
  </div>

  <script>
  (function () {
    var find = document.getElementById('find');
    var form = document.getElementById('stockForm');
    var dirty = document.getElementById('dirty');
    var rows = [].slice.call(document.querySelectorAll('#stockTable tbody tr'));
    var type = 'all';
    var steel = 'all';

    function applyFilter() {
      var q = find ? find.value.trim().toLowerCase() : '';
      rows.forEach(function (tr) {
        var okText = !q || tr.getAttribute('data-search').indexOf(q) !== -1;
        var okType = type === 'all' || tr.getAttribute('data-type') === type;
        var okSteel = steel === 'all' || tr.getAttribute('data-steel') === steel;
        tr.style.display = (okText && okType && okSteel) ? '' : 'none';
      });
    }

    if (find) { find.addEventListener('input', applyFilter); }

    [].forEach.call(document.querySelectorAll('.flt__btn'), function (btn) {
      btn.addEventListener('click', function () {
        var group = btn.hasAttribute('data-type') ? 'data-type' : 'data-steel';
        if (group === 'data-type') { type = btn.getAttribute('data-type'); }
        else { steel = btn.getAttribute('data-steel'); }
        [].forEach.call(document.querySelectorAll('.flt__btn[' + group + ']'), function (b) {
          b.setAttribute('aria-pressed', b === btn ? 'true' : 'false');
        });
        applyFilter();
      });
    });

    /* перетаскивание файла в таблицу: сразу отправляет форму загрузки */
    var zone = document.getElementById('dropzone');
    var input = document.getElementById('xlsFile');
    var imp = document.getElementById('importForm');
    var btnExp = document.getElementById('btnExport');
    var btnImp = document.getElementById('btnImport');
    if (btnExp) { btnExp.addEventListener('click', function () { window.location.href = 'admin.php?export=xlsx'; }); }
    if (btnImp && input) { btnImp.addEventListener('click', function () { input.click(); }); }
    if (zone && input && imp) {
      ['dragenter', 'dragover'].forEach(function (ev) {
        zone.addEventListener(ev, function (e) {
          e.preventDefault();
          zone.classList.add('is-over');
        });
      });
      ['dragleave', 'drop'].forEach(function (ev) {
        zone.addEventListener(ev, function () { zone.classList.remove('is-over'); });
      });
      zone.addEventListener('drop', function (e) {
        e.preventDefault();
        if (!e.dataTransfer || !e.dataTransfer.files.length) { return; }
        var f = e.dataTransfer.files[0];
        if (!/\.xlsx$/i.test(f.name)) {
          zone.textContent = 'Нужен файл .xlsx — скачайте форму кнопкой «Скачать Excel».';
          return;
        }
        var dt = new DataTransfer();
        dt.items.add(f);
        input.files = dt.files;
        zone.textContent = 'Загружаю ' + f.name + '…';
        imp.submit();
      });
      /* кнопка «Загрузить Excel»: выбрали файл — сразу отправляем */
      input.addEventListener('change', function () {
        if (input.files && input.files.length) {
          zone.textContent = 'Загружаю ' + input.files[0].name + '…';
          imp.submit();
        }
      });
    }

    if (form) {
      form.addEventListener('input', function () { dirty.textContent = 'есть несохранённые правки'; });
      window.addEventListener('beforeunload', function (ev) {
        if (dirty.textContent) { ev.preventDefault(); ev.returnValue = ''; }
      });
      form.addEventListener('submit', function () { dirty.textContent = ''; });
    }
  })();
  </script>

<?php endif; ?>
</div>
</body>
</html>
