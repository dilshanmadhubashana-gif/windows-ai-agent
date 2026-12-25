@echo off
setlocal
cd /d "%~dp0"
echo ============================================
echo  Hybrid PC AI Agent - Windows Setup
echo ============================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python is not installed or not in PATH.
    echo Download Python 3.10-3.12 from https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during install.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Creating virtual environment .venv ...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
)

echo [2/3] Installing Python packages...
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Package installation failed. Check the error message above.
    pause
    exit /b 1
)

if not exist ".env" (
    echo [3/3] Creating .env from .env.example...
    copy .env.example .env >nul
)

echo.
echo ============================================
echo  Setup complete!
echo ============================================
echo Optional for offline voice input - about 40MB:
echo   .venv\Scripts\python.exe scripts\download_vosk.py
echo.
echo To start the AI Agent, double-click run.bat!
pause
