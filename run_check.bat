@echo off
chcp 65001 >nul
cd /d "%~dp0"
if "%~1"=="" (
    python desktop_app.py
) else (
    python check_figures.py "%~1"
    pause
)
