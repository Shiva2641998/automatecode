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
echo Next steps (REQUIRED before first run):
echo   1. Open .env in Notepad
echo   2. Set WEBSITE_USERNAME and WEBSITE_PASSWORD (eKavach login)
echo   3. Save .env, then double-click start.bat
echo.
echo   Do NOT run start.bat until .env has your credentials.
echo.
pause
