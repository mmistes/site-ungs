"""Разово: починить переводы строк в SMTP-части send.php (правка по номерам строк)."""
import io

P = "D:/dev/УНГС/site/send.php"
BS = chr(92)               # обратный слэш
CRLF = BS + "r" + BS + "n"  # как это выглядит в исходнике PHP: \r\n
LF = BS + "n"               # \n в исходнике PHP

lines = io.open(P, encoding="utf-8").read().split("\n")
out = []
i = 0
changed = 0
while i < len(lines):
    line = lines[i]
    if line.strip().startswith("fwrite($fp, $cmd . \"") :
        out.append("        fwrite($fp, $cmd . \"" + CRLF + "\");")
        i += 2
        changed += 1
        continue
    if line.startswith("    $body = preg_replace('/^" + BS + "./m'"):
        out.append('    $body = preg_replace(\'/^' + BS + './m\', \'..\', str_replace("'
                   + CRLF + '", "' + LF + '", $raw));')
        i += 3
        changed += 1
        continue
    if line.startswith("    $body = str_replace(\""):
        out.append('    $body = str_replace("' + LF + '", "' + CRLF + '", $body);')
        i += 1
        while i < len(lines) and not lines[i].strip().startswith("    [, $code] = $read();"):
            i += 1
        out.append('    fwrite($fp, $body . "' + CRLF + '.' + CRLF + '");')
        changed += 1
        continue
    if line.startswith("$rawMail = 'To: '"):
        out.append("$rawMail = 'To: ' . $to . \"" + CRLF + "\" . 'Subject: ' . $subject . \""
                   + CRLF + "\"")
        out.append('    . $headers . "' + CRLF + CRLF + '" . $body;')
        i += 1
        while i < len(lines) and not lines[i].startswith("$mailOk = smtp_send"):
            i += 1
        changed += 1
        continue
    out.append(line)
    i += 1

io.open(P, "w", encoding="utf-8", newline="\n").write("\n".join(out))
print("правок:", changed)
