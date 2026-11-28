Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like '*bridge*server.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Get-Process powershell -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -eq 'na-bridge' } | Stop-Process -Force
Remove-Item (Join-Path $PSScriptRoot '.token') -ErrorAction SilentlyContinue
Start-Process powershell -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File',(Join-Path $PSScriptRoot 'run_server.ps1')
