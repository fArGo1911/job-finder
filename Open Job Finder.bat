@echo off
setlocal
cd /d "%~dp0"
title Job Finder (keep this window open)
chcp 65001 >nul

if not exist ".venv\Scripts\python.exe" (
    echo Job Finder is not installed yet. Double-click Install.bat first.
    echo.
    pause
    exit /b 1
)

rem JF_LAUNCHER tells Job Finder that this window can start it again: the Restart button on the page stops it with exit
rem code 75 and the loop below starts the new copy here, without opening another browser tab.
set JF_LAUNCHER=1
set JF_ARGS=
:run
".venv\Scripts\python.exe" job_finder.py --ui %JF_ARGS%
if %errorlevel%==75 (
    set JF_ARGS=--no-browser
    goto run
)
echo.
pause
exit /b 0
