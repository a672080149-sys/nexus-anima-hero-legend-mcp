$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$host.UI.RawUI.WindowTitle = 'na-bridge'
Set-Location $PSScriptRoot
$py = if ($env:NA_PYTHON) { $env:NA_PYTHON } else { 'python' }
& $py -X utf8 (Join-Path $PSScriptRoot 'server.py')
Write-Host ''
Write-Host "na-bridge 已退出（代码 $LASTEXITCODE），按回车关闭"
Read-Host | Out-Null
