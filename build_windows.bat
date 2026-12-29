@echo off
setlocal
cd /d "%~dp0"

echo [JARVIS] Building the Windows desktop bundle...
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
  py -3.12 -m venv .venv 2>nul
  if errorlevel 1 python -m venv .venv
  if errorlevel 1 goto :fail
)

"%PY%" -m pip install --upgrade pip
"%PY%" -m pip install -r backend\requirements.txt
if errorlevel 1 goto :fail
"%PY%" -m pip install -r backend\requirements-desktop.txt
if errorlevel 1 goto :fail
"%PY%" -m pip install -r backend\requirements-build.txt
if errorlevel 1 goto :fail

where npm >nul 2>&1
if errorlevel 1 (
  echo [JARVIS] npm was not found. Install Node.js 20 or newer first.
  goto :fail
)
pushd frontend
call npm install
if errorlevel 1 (
  popd
  goto :fail
)
call npm run build
set "BUILD_ERR=%ERRORLEVEL%"
popd
if not "%BUILD_ERR%"=="0" goto :fail

"%PY%" -m PyInstaller --noconfirm --clean --distpath dist-windows --workpath build\pyinstaller packaging\jarvis.spec
if errorlevel 1 goto :fail

echo.
echo [JARVIS] Build complete: dist-windows\JARVIS\JARVIS.exe
echo Keep the whole JARVIS folder together when you copy it to another computer.
exit /b 0

:fail
echo [JARVIS] Build failed. Read the messages above.
exit /b 1
