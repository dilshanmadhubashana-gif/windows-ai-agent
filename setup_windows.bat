@echo off
setlocal
echo ============================================
echo  Hybrid PC AI Agent - Windows Setup
echo ============================================
echo.

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python is not installed or not in PATH.
    echo Download Python 3.10-3.12 from https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during install.
    pause
    exit /b 1
)

if not exist ".venv" (
    echo [1/3] Creating virtual environment (.venv)...
    python -m venv .venv
)

echo [2/3] Installing Python packages...
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt

if not exist ".env" (
    echo [3/3] Creating .env from .env.example...
    copy .env.example .env >nul
)

echo.
echo Setup complete!
echo Optional (for offline voice input, ~40MB):
echo   .venv\Scripts\python.exe scripts\download_vosk.py
echo.
echo To start the AI Agent, double-click run.bat!
pause
