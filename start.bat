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

python -c "from config import WEBSITE_USERNAME, WEBSITE_PASSWORD; import sys; sys.exit(0 if (WEBSITE_USERNAME and WEBSITE_PASSWORD) else 1)"
if errorlevel 1 (
    echo.
    echo ERROR: WEBSITE_USERNAME or WEBSITE_PASSWORD is empty in .env
    echo.
    echo Open .env in this folder and add your eKavach login:
    echo   WEBSITE_USERNAME=your_username
    echo   WEBSITE_PASSWORD=your_password
    echo.
    pause
    exit /b 1
)

python run_ncd.py --headed

if errorlevel 1 (
    echo.
    echo Automation exited with an error.
    pause
    exit /b 1
)

pause
