# fill_yandex_price.ps1 — заполнить шаблон прайс-листа Яндекс.Бизнеса строками из rows.tsv
#
# Что делает: копирует шаблон (образец не трогает), стирает примерные строки,
# вставляет позиции из TSV, сохраняет рядом готовый файл в формате .xls.
#
# Запуск (из папки site/):
#   powershell -File src/tools/fill_yandex_price.ps1 `
#       -Template "D:\Cherry\Data\Files\...\price-list-template.xls" `
#       -Rows "D:\dev\УНГС\docs\yandex-business\rows.tsv" `
#       -Out "D:\dev\УНГС\docs\yandex-business\price-list-ungs-2026-12-17.xls"
#
# Требует установленного Excel (используется через COM). Шаблон открывается только на чтение.

param(
  [Parameter(Mandatory = $true)][string]$Template,
  [Parameter(Mandatory = $true)][string]$Rows,
  [Parameter(Mandatory = $true)][string]$Out
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path $Template)) { throw "нет шаблона: $Template" }
if (-not (Test-Path $Rows)) { throw "нет файла со строками: $Rows" }
$outDir = Split-Path -Parent $Out
if (-not (Test-Path $outDir)) { New-Item -ItemType Directory -Path $outDir | Out-Null }
Copy-Item $Template $Out -Force   # работаем с копией, шаблон остаётся как был

$data = Import-Csv -Path $Rows -Delimiter "`t" -Encoding UTF8
if ($data.Count -eq 0) { throw "в TSV нет строк" }

$xl = New-Object -ComObject Excel.Application
$xl.Visible = $false
$xl.DisplayAlerts = $false
try {
  $wb = $xl.Workbooks.Open($Out)
  $ws = $wb.Worksheets.Item(1)

  # шапку не трогаем, примерные строки стираем
  $headerRows = 1
  $lastRow = $ws.Cells.Item($ws.Rows.Count, 1).End(-4162).Row   # xlUp
  if ($lastRow -gt $headerRows) {
    $ws.Rows.Item("$($headerRows + 1):$lastRow").Delete() | Out-Null
  }

  $cols = @('Категория','Название','Идентификатор','Описание','Короткое описание','Цена',
            'Фото','Популярный товар','В наличии','Количество','Единицы измерения','Ссылка')

  $r = $headerRows + 1
  foreach ($row in $data) {
    for ($c = 0; $c -lt $cols.Count; $c++) {
      $name = $cols[$c]
      $value = $row.$name
      $cell = $ws.Cells.Item($r, $c + 1)
      if ($name -eq 'Цена' -or $name -eq 'Количество') {
        $num = 0.0
        if ([double]::TryParse(($value -replace ',', '.'), [ref]$num)) {
          $cell.Value2 = $num
          $cell.NumberFormat = if ($name -eq 'Цена') { '0' } else { '0' }
        } else { $cell.Value2 = $value }
      } else {
        $cell.Value2 = [string]$value
        $cell.NumberFormat = '@'   # текст, чтобы Excel не съел «П23» и длинные описания
      }
    }
    $r++
  }

  $ws.Columns.Item(4).ColumnWidth = 60      # Описание
  $ws.Columns.Item(2).ColumnWidth = 42      # Название
  $ws.Columns.Item(12).ColumnWidth = 42     # Ссылка
  $ws.Columns.Item(1).ColumnWidth = 30
  $ws.Cells.WrapText = $false
  $ws.Columns.Item(4).WrapText = $true

  $wb.SaveAs($Out, 56)   # 56 = xls (Excel 97-2003); перезапись делает сам Excel
  $wb.Close($false)

  $check = $xl.Workbooks.Open($Out, 0, $true)
  $sheet = $check.Worksheets.Item(1)
  $used = $sheet.UsedRange.Address(0, 0)
  $rowsCount = $sheet.UsedRange.Rows.Count
  $first = $sheet.Cells.Item(2, 3).Text
  $lastCode = $sheet.Cells.Item($rowsCount, 3).Text
  $check.Close($false)
  "готово: $Out"
  "диапазон: $used · строк с данными: $($rowsCount - 1) · первая $first, последняя $lastCode"
}
finally {
  $xl.Quit()
  [System.Runtime.InteropServices.Marshal]::ReleaseComObject($xl) | Out-Null
}
