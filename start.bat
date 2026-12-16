@echo off
setlocal
cd /d "%~dp0"
if exist "runtime\python\python.exe" (
    set "PYTHON=runtime\python\python.exe"
    goto check_python
)
set "BUNDLED=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies"
set "PYTHON=python"
python --version >nul 2>&1
if errorlevel 1 set "PYTHON=%BUNDLED%\python\python.exe"
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"
:check_python
"%PYTHON%" --version >nul 2>&1
if errorlevel 1 (
    echo Python is required. Install Python 3.10 or later and add it to PATH.
    goto failed
)

if exist "frontend\dist\index.html" goto serve
if exist "runtime\python\python.exe" (
    echo Frontend files are missing. Extract the complete release archive.
    goto failed
)

where node >nul 2>&1
if errorlevel 1 if exist "%BUNDLED%\node\bin\node.exe" set "PATH=%BUNDLED%\node\bin;%PATH%"
node --version >nul 2>&1
if errorlevel 1 (
    echo Node.js is required to build the frontend.
    goto failed
)

set "PNPM=pnpm"
where pnpm >nul 2>&1
if errorlevel 1 set "PNPM=%BUNDLED%\bin\fallback\pnpm.cmd"
call "%PNPM%" --version >nul 2>&1
if errorlevel 1 (
    echo pnpm 11 is required to build the frontend.
    goto failed
)

pushd frontend
call "%PNPM%" install --frozen-lockfile
if errorlevel 1 goto build_failed
call "%PNPM%" run build
if errorlevel 1 goto build_failed
popd

:serve
"%PYTHON%" -B server.py --open-browser
if errorlevel 1 goto failed
exit /b 0

:build_failed
popd

:failed
pause
exit /b 1
