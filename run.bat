@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Running setup_windows.bat first...
    call setup_windows.bat
    if not exist ".venv\Scripts\python.exe" (
        echo [ERROR] Setup did not finish. Please check the errors above.
        pause
        exit /b 1
    )
)

echo Starting Hybrid PC AI Agent...
.venv\Scripts\python.exe main.py %*
if errorlevel 1 (
    echo.
    echo [ERROR] The AI Agent stopped with an error. Please copy the message above!
    pause
)
