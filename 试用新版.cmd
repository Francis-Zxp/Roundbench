@echo off
setlocal
chcp 65001 >nul
rem 试用 Roundbench v4 新版设计：打开新版面板（真实会商数据只读）和新版贴边小窗。正式版不受影响。
where pythonw.exe >nul 2>&1
if errorlevel 1 goto :no_python
where python.exe >nul 2>&1
if errorlevel 1 goto :no_python
rem 由同一进程核对服务指纹，并把解析后的数据根和端口传给小窗。
set "PREVIEW_URL="
for /f "delims=" %%U in ('python.exe -B -X utf8 "%~dp0设计预览.py" --ensure --widget') do set "PREVIEW_URL=%%U"
if not defined PREVIEW_URL goto :failed
set "EDGE=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" set "EDGE=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
if exist "%EDGE%" (
  start "" "%EDGE%" --app="%PREVIEW_URL%" --window-size=1560,960
) else (
  start "" "%PREVIEW_URL%"
)
exit /b 0

:no_python
echo 找不到 Python 3 / Python 3 not found / Python 3을 찾을 수 없습니다. 1>&2
:failed
timeout /t 5 /nobreak >nul 2>&1
exit /b 1
