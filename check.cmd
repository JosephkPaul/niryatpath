@rem Runs every automatic check with one command and prints one table. See scripts\check.py for the options.
@"%~dp0.venv\Scripts\python.exe" -X utf8 "%~dp0scripts\check.py" %*
