@echo off
REM ==========================================================================
REM  OATMS offline demonstration launcher (Windows)
REM  Educational simulation. Runs on a local SQLite database.
REM ==========================================================================
setlocal enabledelayedexpansion
cd /d "%~dp0.."

set PYEXE=
if exist ".venv\Scripts\python.exe" set PYEXE=.venv\Scripts\python.exe
if "%PYEXE%"=="" (
  where py >nul 2>nul
  if !errorlevel! equ 0 set PYEXE=py
)
if "%PYEXE%"=="" (
  where python >nul 2>nul
  if !errorlevel! equ 0 set PYEXE=python
)
if "%PYEXE%"=="" (
  echo Python was not found. Install Python 3.11 or newer, then run this file again.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Preparing the local environment. This needs internet access once.
  %PYEXE% -m venv .venv
  if errorlevel 1 (
    echo Could not create the virtual environment.
    pause
    exit /b 1
  )
  .venv\Scripts\python.exe -m pip install --upgrade pip
  .venv\Scripts\python.exe -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Dependency installation failed. Connect to the internet and try again.
    pause
    exit /b 1
  )
  set PYEXE=.venv\Scripts\python.exe
)

if not exist ".env" (
  echo Creating a local .env file with a random session key...
  %PYEXE% -c "import secrets, pathlib; pathlib.Path('.env').write_text('SECRET_KEY=' + secrets.token_urlsafe(48) + '\nAUTH_MODE=local\nDATABASE_URL=sqlite:///instance/oatms.db\nAPP_BASE_URL=http://127.0.0.1:5000\nCOOKIE_SECURE=0\nSEED_DEMO_DATA=1\n', encoding='utf-8')"
)

echo.
echo   OATMS - Online Air Traffic Management System
echo   Educational simulation - offline demonstration
echo.
echo   Address : http://127.0.0.1:5000
echo   Admin   : admin01   / Oatms2026!
echo   Control : ctrl2026  / Oatms2026!
echo.
echo   Close this window to stop the server.
echo.

start "" http://127.0.0.1:5000/login
%PYEXE% run.py --port 5000
pause
