@echo off
rem ============================================================================
rem  SS Neural - stop everything started by start_app.bat.
rem  Stops whatever is listening on ports 8001 (ML predictor),
rem  8000 (backend) and 5173 (frontend), plus their child processes.
rem ============================================================================
setlocal
title SS Neural - Stop

echo.
echo  Stopping SS Neural...
call :kill_port 8001 "ML Predictor"
call :kill_port 8000 "Backend"
call :kill_port 5173 "Frontend"

rem Close the leftover service windows (titles set by start_app.bat).
taskkill /FI "WINDOWTITLE eq SS Neural - ML Predictor*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq SS Neural - Backend*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq SS Neural - Frontend*" /T /F >nul 2>&1

echo  Done.
echo.
timeout /t 3 >nul
exit /b 0

:kill_port
set "FOUND="
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /R /C:":%1 .*LISTENING"') do (
    taskkill /PID %%p /T /F >nul 2>&1
    set "FOUND=1"
)
if defined FOUND (echo    %~2 on port %1 stopped) else (echo    %~2 on port %1 was not running)
exit /b 0
