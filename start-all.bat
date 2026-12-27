@echo off
rem Starts Veritas and opens it in the browser. Arguments go to start-services.ps1.
title Veritas
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-services.ps1" %*
if errorlevel 1 (
  echo.
  echo Veritas did not start. Read the message above.
  pause
  exit /b 1
)
if "%~1"=="" start "" http://127.0.0.1:5173
echo.
echo The services run in the background. To stop them, run stop-services.ps1.
pause
