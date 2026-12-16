@echo off
setlocal
chcp 65001 >nul
where pwsh.exe >nul 2>&1
if errorlevel 1 goto :windows_powershell
pwsh -NoProfile -ExecutionPolicy Bypass -File "%~dp0安装.ps1"
if errorlevel 1 goto :failed
exit /b 0
:windows_powershell
where powershell.exe >nul 2>&1
if errorlevel 1 goto :need_pwsh
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0安装.ps1"
if errorlevel 1 goto :failed
exit /b 0
:need_pwsh
echo 请先安装 PowerShell 7，然后重新双击本文件。
echo Please install PowerShell 7, then double-click this file again.
echo winget install Microsoft.PowerShell
pause
exit /b 1
:failed
echo 安装未完成，请查看上方提示。 / Installation did not finish. Read the message above.
pause
exit /b 1
