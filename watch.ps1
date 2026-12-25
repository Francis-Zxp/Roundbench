# Roundbench · 实时窗口：边讨论边显示记录；甲（青色）、乙（黄色）、丙（品红，三方辩论时）、主持人（绿色）。
# 用法：pwsh -File watch.ps1 <会商记录目录> [-NoPause]
param([Parameter(Mandatory = $true)][string]$Dir, [switch]$NoPause, [string]$PythonPath = 'python')
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$name = Split-Path $Dir -Leaf
$t = Join-Path $Dir 'transcript.md'
$ui = switch ([Globalization.CultureInfo]::CurrentUICulture.TwoLetterISOLanguageName) {
  'en' { @{ brand = 'Roundbench'; close = 'Press any key to close this window.' } }
  'ko' { @{ brand = '라운드벤치'; close = '아무 키나 누르면 창이 닫힙니다.' } }
  default { @{ brand = 'Roundbench'; close = '按任意键关闭窗口……' } }
}
try { $Host.UI.RawUI.WindowTitle = "$($ui.brand) · $name" } catch {}
$received = $false
$pos = 0; $last = ''; $lastNote = ''; $color = 'Gray'
& $PythonPath -X utf8 (Join-Path $PSScriptRoot 'council.py') status $Dir --watch-json | ForEach-Object {
  $st = $_ | ConvertFrom-Json
  if (-not $received -and $st.watch_ui) {
    $received = $true
    $ui = $st.watch_ui
    $title = "$($ui.brand) · $name"
    try { $Host.UI.RawUI.WindowTitle = $title } catch {}
    Write-Host $title -ForegroundColor Cyan
    Write-Host "$($ui.directory) · $Dir`n" -ForegroundColor DarkGray
  }
  if (Test-Path -LiteralPath $t) {
    $text = $null
    try { $text = [IO.File]::ReadAllText($t, [Text.Encoding]::UTF8) } catch {}
    if ($text -and $text.Length -gt $pos) {
      foreach ($line in ($text.Substring($pos) -split "`n")) {
        $line = $line.TrimEnd("`r")
        if ($line -match '^#{1,3} .*甲') { $color = 'Cyan' }
        elseif ($line -match '^#{1,3} .*乙') { $color = 'Yellow' }
        elseif ($line -match '^#{1,3} .*丙') { $color = 'Magenta' }
        elseif ($line -match '^#{1,3} .*主持') { $color = 'Green' }
        elseif ($line -match '^#{1,2} ') { $color = 'White' }
        Write-Host $line -ForegroundColor $color
      }
      $pos = $text.Length
    }
  }
  if ($st -and $st.progress -and $st.progress -ne $last) { $last = $st.progress; Write-Host "[$($ui.progress)] $($st.progress)" -ForegroundColor Magenta }
  if ($st -and ($st.state -eq 'done' -or $st.state -eq 'error')) {
    if ($st.state -eq 'done') { Write-Host "`n$($ui.done) · $($st.summary_file)$($st.answer_file)" -ForegroundColor Green }
    else { Write-Host "`n$($ui.error) · $($st.error)" -ForegroundColor Red }
  }
  elseif ($st.state -eq 'interrupted' -or $st.stale_reason -eq 'exited') { Write-Host "`n$($ui.interrupted)" -ForegroundColor Yellow }
  elseif ($st.state -eq 'stopped') { Write-Host "`n$($st.progress)" -ForegroundColor Yellow }
  elseif ($st.watch_note -and $st.watch_note -ne $lastNote) { Write-Host $st.watch_note -ForegroundColor Yellow }
  if ($st.resume) { Write-Host $st.resume }
  $lastNote = $st.watch_note
}
if (-not $received) { Write-Host "$($ui.brand) · $name" -ForegroundColor Cyan }
if (-not $NoPause) { Write-Host "`n$($ui.close)" -ForegroundColor DarkGray; [void][Console]::ReadKey($true) }
