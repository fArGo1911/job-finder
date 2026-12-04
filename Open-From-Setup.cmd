@echo off
rem Run by Setup.exe's last page ("Open Job Finder"). A program started by Setup.exe cannot use the Python that uv installed (its link folder is
rem refused: "uv trampoline failed to spawn Python child process", clean Windows 11 VM, 30 Nov 2026), so Job Finder is started through Task Scheduler,
rem outside Setup's process tree, exactly as the desktop shortcut starts it. The task is removed again when Job Finder is uninstalled.
setlocal
cd /d "%~dp0"
schtasks /create /tn "JobFinderOpen" /tr "\"%~dp0Open Job Finder.bat\"" /sc once /st 23:59 /f >nul 2>&1
if errorlevel 1 goto direct
schtasks /run /tn "JobFinderOpen" >nul 2>&1
if errorlevel 1 goto direct
exit /b 0
:direct
start "" "%~dp0Open Job Finder.bat"
exit /b 0
