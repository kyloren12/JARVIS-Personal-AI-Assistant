@echo off
setlocal
cd /d "%~dp0"

set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo [JARVIS] Creating the Python virtual environment...
  py -3.12 -m venv .venv 2>nul
  if errorlevel 1 python -m venv .venv
  if errorlevel 1 goto :fail
)

"%PY%" -c "import fastapi, uvicorn, webview" >nul 2>&1
if errorlevel 1 (
  echo [JARVIS] Installing Python dependencies...
  "%PY%" -m pip install --upgrade pip
  "%PY%" -m pip install -r backend\requirements.txt
  if errorlevel 1 goto :fail
  "%PY%" -m pip install -r backend\requirements-desktop.txt
  if errorlevel 1 goto :fail
)

if not exist "frontend\dist\index.html" (
  where npm >nul 2>&1
  if errorlevel 1 (
    echo [JARVIS] npm was not found. Install Node.js 20 or newer, then run this file again.
    goto :fail
  )
  echo [JARVIS] Building the dashboard. This runs only once...
  pushd frontend
  if not exist node_modules call npm install
  if errorlevel 1 (
    popd
    goto :fail
  )
  call npm run build
  set "BUILD_ERR=%ERRORLEVEL%"
  popd
  if not "%BUILD_ERR%"=="0" goto :fail
)

echo [JARVIS] Starting...
"%PY%" desktop\jarvis_desktop.py %*
set "RUN_ERR=%ERRORLEVEL%"
if not "%RUN_ERR%"=="0" (
  echo [JARVIS] JARVIS exited with an error.
  pause
)
exit /b %RUN_ERR%

:fail
echo [JARVIS] Startup failed. Read the messages above.
pause
exit /b 1
