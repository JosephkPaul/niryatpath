@echo off
rem Passwords and keys of the live version, see docs\live.md. It needs the account ID of Cloudflare, and "after" behind it once the first release is online.
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%CD%\services\api\src;%CD%\packages\tradecore\src"
set "PYTHON=%~dp0..\full-text\.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=%~dp0.venv\Scripts\python.exe"
"%PYTHON%" scripts\live_setup.py %*
