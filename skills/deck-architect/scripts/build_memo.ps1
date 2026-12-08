# Build a memo .docx from the Word template and a memo Markdown file, through Word COM.
# Opening the template in Word and saving a copy keeps its sensitivity label and DRM.
#
# Markdown accepted (the memo recipe's subset):
#   # Title
#   Contact: ... / Date: ... / Revision: ...   (before the first ##)
#   ## Heading      -> Heading 1 (numbered like the template)
#   - bullet        -> List Bullet
#   1. step         -> List Number
#   other text      -> Normal
#
# Usage from WSL:
#   powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$(wslpath -w build_memo.ps1)" `
#     -Template "$(wslpath -w memo_template.docx)" -Markdown "$(wslpath -w x_memo.md)" -Out "$(wslpath -w x_memo.docx)"
param(
  [Parameter(Mandatory)][string]$Template,
  [Parameter(Mandatory)][string]$Markdown,
  [Parameter(Mandatory)][string]$Out,
  [double]$BodySize = 10,
  [double]$HeadingSize = 14
)
$ErrorActionPreference = 'Stop'

$meta = @{}
$items = New-Object System.Collections.Generic.List[object]
$inBody = $false
foreach ($line in (Get-Content -LiteralPath $Markdown -Encoding UTF8)) {
  $l = $line.TrimEnd()
  if ($l -eq '') { continue }
  if (-not $inBody) {
    if ($l -match '^#\s+(.+)$') { $meta['Title'] = $Matches[1]; continue }
    if ($l -match '^(Contact|Date|Revision):\s*(.*)$') { $meta[$Matches[1]] = $Matches[2]; continue }
  }
  if ($l -match '^##\s+(.+)$') { $inBody = $true; $items.Add(@('h1', $Matches[1])); continue }
  if ($l -match '^\s*[-*]\s+(.+)$') { $items.Add(@('bullet', $Matches[1])); continue }
  if ($l -match '^\s*\d+\.\s+(.+)$') { $items.Add(@('number', $Matches[1])); continue }
  $items.Add(@('para', $l))
}
if (-not $meta['Title']) { throw "No '# Title' line in $Markdown" }

function Set-CellValue($cell, [string]$label, [string]$value) {
  $r = $cell.Range
  $r.MoveEnd(1, -1) | Out-Null          # drop the end-of-cell mark
  $text = $r.Text
  if ($label -and $text.StartsWith("${label}:")) {
    $r.MoveStart(1, $label.Length + 1) | Out-Null
    $r.Text = " $value"                  # keep the label and its formatting
  } elseif ($label) {
    $r.Text = "${label}: $value"
  } else {
    $r.Text = $value
  }
}

$started = $false
try { $word = [Runtime.InteropServices.Marshal]::GetActiveObject('Word.Application') }
catch { $word = New-Object -ComObject Word.Application; $started = $true }
if ($started) { $word.Visible = $false }

$doc = $word.Documents.Open($Template, $false, $true, $false)
try {
  $t = $doc.Tables.Item(1)
  Set-CellValue $t.Cell(1, 1) '' $meta['Title']
  if ($meta['Contact'])  { Set-CellValue $t.Cell(2, 1) 'Contact'  $meta['Contact'] }
  if ($meta['Date'])     { Set-CellValue $t.Cell(3, 1) 'Date'     $meta['Date'] }
  if ($meta['Revision']) { Set-CellValue $t.Cell(3, 2) 'Revision' $meta['Revision'] }

  $headingList = $null
  foreach ($p in $doc.Paragraphs) {
    if ($p.Style.NameLocal -eq 'Heading 1' -and $p.Range.ListFormat.ListTemplate) { $headingList = $p.Range.ListFormat.ListTemplate; break }
  }

  $doc.Range($t.Range.End, $doc.Content.End).Delete() | Out-Null

  $doc.Styles.Item('Normal').Font.Size = $BodySize
  $doc.Styles.Item('List Bullet').Font.Size = $BodySize
  $doc.Styles.Item('List Number').Font.Size = $BodySize
  $doc.Styles.Item('Heading 1').Font.Size = $HeadingSize

  $first = $true
  $firstHeading = $true
  foreach ($it in $items) {
    if (-not $first) { $doc.Content.InsertParagraphAfter() }
    $first = $false
    $p = $doc.Paragraphs.Last
    $p.Range.ListFormat.RemoveNumbers()
    $p.Range.ParagraphFormat.Reset()
    $p.Range.Font.Reset()
    $end = $doc.Content.End - 1
    $doc.Range($end, $end).InsertAfter($it[1])
    $p = $doc.Paragraphs.Last
    switch ($it[0]) {
      'h1' {
        $p.Style = 'Heading 1'
        if ($headingList) { $p.Range.ListFormat.ApplyListTemplate($headingList, (-not $firstHeading)) }
        $firstHeading = $false
      }
      'bullet' { $p.Style = 'List Bullet' }
      'number' { $p.Style = 'List Number' }
      default  { $p.Style = 'Normal' }
    }
  }

  $doc.SaveAs2($Out, 12)
  "Saved: $Out"
  "Pages: " + $doc.ComputeStatistics(2)
} finally {
  $doc.Close($false)
  if ($started) { $word.Quit() }
}
