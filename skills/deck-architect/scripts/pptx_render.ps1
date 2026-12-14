# Render a .pptx with the user's desktop PowerPoint (COM): PDF export plus PowerPoint's own text measurements.
# Called by build_deck.py on Windows or from WSL (powershell.exe with \\wsl.localhost\... paths).
# Opens the file read-only and without a window, never touches other open presentations, and quits
# PowerPoint only if it was not running before.
param([Parameter(Mandatory)][string]$Pptx, [Parameter(Mandatory)][string]$Pdf, [Parameter(Mandatory)][string]$Json)
$ErrorActionPreference = 'Stop'
$wasRunning = [bool](Get-Process POWERPNT -ErrorAction SilentlyContinue)
$app = New-Object -ComObject PowerPoint.Application
$pres = $null
try {
  $pres = $app.Presentations.Open($Pptx, -1, 0, 0)   # ReadOnly, Untitled=false, WithWindow=false
  $pres.SaveCopyAs($Pdf, 32)                          # ppSaveAsPDF
  $shapes = New-Object System.Collections.Generic.List[object]
  foreach ($s in $pres.Slides) {
    foreach ($sh in $s.Shapes) {
      $o = [ordered]@{ slide = $s.SlideIndex; id = $sh.Id; name = $sh.Name; left = $sh.Left; top = $sh.Top
                       width = $sh.Width; height = $sh.Height }
      if ($sh.HasTable) {
        $worst = 0.0
        foreach ($r in 1..$sh.Table.Rows.Count) { foreach ($c in 1..$sh.Table.Columns.Count) {
          $tf = $sh.Table.Cell($r, $c).Shape.TextFrame
          $x = $tf.TextRange.BoundHeight - ($sh.Table.Rows.Item($r).Height - $tf.MarginTop - $tf.MarginBottom)
          if ($x -gt $worst) { $worst = $x } } }
        $o.table = $true; $o.cell_excess = $worst
      } elseif ($sh.HasTextFrame -and $sh.TextFrame.HasText) {
        $tf = $sh.TextFrame
        $o.text_excess_h = $tf.TextRange.BoundHeight - ($sh.Height - $tf.MarginTop - $tf.MarginBottom)
        $o.text_excess_w = $tf.TextRange.BoundWidth - ($sh.Width - $tf.MarginLeft - $tf.MarginRight)
        $o.wrap = [bool]$tf.WordWrap
      }
      $shapes.Add([pscustomobject]$o)
    }
  }
  $fonts = @($pres.Fonts | ForEach-Object { $_.Name })
  [pscustomobject]@{ version = $app.Version; fonts = $fonts; shapes = $shapes } |
    ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $Json -Encoding UTF8
} finally {
  if ($pres) { $pres.Close() }
  if (-not $wasRunning -and $app.Presentations.Count -eq 0) { $app.Quit() }
}
