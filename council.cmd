@echo off
rem AI council - cmd entry. Usage: council ask codex "question"
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
python -X utf8 "%~dp0council.py" %*
