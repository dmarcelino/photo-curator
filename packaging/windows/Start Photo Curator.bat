@echo off
setlocal
title Photo Curator v@VERSION@
cd /d "%~dp0"

set "PY=%~dp0python\python.exe"
set "PYTHONPATH=%~dp0libs"
set "PYTHONDONTWRITEBYTECODE=1"
set "PHOTOCURATOR_PORT=5014"
set "URL=http://127.0.0.1:%PHOTOCURATOR_PORT%"

if not exist "%PY%" (
  echo.
  echo   Python runtime not found next to this file.
  echo   Keep the whole PhotoCurator-Win folder together and try again.
  echo.
  pause
  exit /b 1
)

cls
echo.
echo   ----------------------------------------------------------
echo          P H O T O   C U R A T O R   v@VERSION@
echo   ----------------------------------------------------------
echo.
echo   Starting the engine... this can take 10-20 seconds the
echo   first time while Windows scans the libraries.
echo.

set "LOG=%TEMP%\photocurator.log"
pushd "%~dp0app"
start "" /b "%PY%" photo_curator.py > "%LOG%" 2>&1
popd

set /a tries=0
:wait
timeout /t 1 /nobreak >nul
powershell -NoProfile -Command "try { (New-Object Net.Sockets.TcpClient('127.0.0.1',%PHOTOCURATOR_PORT%)).Close(); exit 0 } catch { exit 1 }" >nul 2>&1
if %errorlevel%==0 goto ready
set /a tries+=1
if %tries% lss 90 goto wait

echo.
echo   Photo Curator could not start. Details:
echo.
type "%LOG%"
echo.
pause
exit /b 1

:ready
cls
echo.
echo   Photo Curator is running at:  %URL%
echo.
echo   Keep this window open while you use it.
echo   To quit: close this window, or press Ctrl-C.
echo.
start "" "%URL%"
echo   --- log ---
powershell -NoProfile -Command "Get-Content -LiteralPath $env:LOG -Wait -Tail 5"
