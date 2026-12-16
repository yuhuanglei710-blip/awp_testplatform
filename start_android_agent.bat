@echo off
setlocal
cd /d "%~dp0"
if "%~1"=="" (
    echo Usage: start_android_agent.bat https://tools.example.com
    exit /b 2
)
set "AGENT_PYTHON=python"
if exist ".venv\Scripts\python.exe" set "AGENT_PYTHON=.venv\Scripts\python.exe"
if exist "runtime\python\python.exe" set "AGENT_PYTHON=runtime\python\python.exe"
"%AGENT_PYTHON%" -B android_agent.py --origin "%~1"
exit /b %errorlevel%
