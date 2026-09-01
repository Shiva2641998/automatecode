@echo off
setlocal
cd /d "%~dp0"

if not exist .venv\Scripts\activate.bat (
    echo Virtual environment not found.
    echo Run setup.bat first.
    pause
    exit /b 1
)

call .venv\Scripts\activate.bat
python run_ncd.py --headed

if errorlevel 1 (
    echo.
    echo Automation exited with an error.
    pause
    exit /b 1
)

pause
