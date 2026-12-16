# AI 会商台 · PowerShell 入口：& "<本文件路径>" ask codex "问题"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = 'utf-8'
& python -X utf8 (Join-Path $PSScriptRoot 'council.py') @args
exit $LASTEXITCODE
