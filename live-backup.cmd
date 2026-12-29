@echo off
rem An encrypted copy of the live accounts and conversations on this computer, when GitHub cannot make one. See docs\live.md.
rem With "nightly" behind it, GitHub makes one every night from then on.
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%CD%\services\api\src;%CD%\packages\tradecore\src"
set "PYTHON=%~dp0..\full-text\.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=%~dp0.venv\Scripts\python.exe"
"%PYTHON%" scripts\live_backup.py %*
echo.
pause
