@echo off
chcp 65001 >nul
cd /d "%~dp0"
start "" pythonw "%~dp0obs_oto_yayin.py"
if errorlevel 1 (
    python "%~dp0obs_oto_yayin.py"
    pause
)
