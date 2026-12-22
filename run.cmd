@rem Starts the local version. A plain .\scripts\dev.ps1 is refused where Windows blocks scripts, so allow this one run only.
@powershell -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0scripts\dev.ps1" %*
