@echo off
setlocal
if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Running setup_windows.bat first...
    call setup_windows.bat
)
.venv\Scripts\python.exe main.py %*
if %errorlevel% neq 0 pause
