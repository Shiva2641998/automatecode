@echo off
setlocal
cd /d "%~dp0"

echo ========================================
echo  automatecode - first-time setup
echo ========================================
echo.

echo [1/5] Creating virtual environment...
python -m venv .venv
if errorlevel 1 (
    echo ERROR: Could not create .venv. Is Python installed?
    exit /b 1
)

echo [2/5] Activating virtual environment...
call .venv\Scripts\activate.bat

echo [3/5] Installing Python packages...
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: pip install failed.
    exit /b 1
)

echo [4/5] Installing Playwright Chromium...
playwright install chromium
if errorlevel 1 (
    echo ERROR: playwright install failed.
    exit /b 1
)

echo [5/5] Creating .env file...
if exist .env (
    echo .env already exists - left unchanged.
) else (
    copy /Y .env.example .env
    echo Created .env from .env.example
)

echo.
echo ========================================
echo  Setup complete
echo ========================================
echo.
echo Next steps:
echo   1. Edit .env with your eKavach username and password
echo   2. Double-click start.bat   OR   run: python run_ncd.py --headed
echo.
pause
