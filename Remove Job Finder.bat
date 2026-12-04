@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
title Job Finder - Remove
rem I15-17: removes the program's own environment and the two shortcuts. Your data (in %LOCALAPPDATA%\JobFinder) is never touched here: delete it in the
rem page first (Settings > Your data > Delete all my data) if you want it gone. JF_REMOVE_DRYRUN=1 prints what would happen and removes nothing (tests).
echo Job Finder - remove
echo ===================
echo This removes the private Python environment (.venv) in this folder and the Job Finder shortcuts on your desktop and in the Start menu.
echo It does NOT remove your own data. To remove that too, open Settings, then Your data, in Job Finder, and press Delete all my data first.
echo Python itself stays on your PC: other programs may use it. Remove it in Windows Settings, Apps, if you want to.
echo.
if "%JF_REMOVE_DRYRUN%"=="1" ( echo [dry run] would ask, then remove .venv and the two shortcuts. & exit /b 0 )
set "JF_ANS="
set /p "JF_ANS=Press Y and Enter to remove, or just Enter to cancel: "
if /i not "!JF_ANS!"=="Y" ( echo Nothing was removed. & pause & exit /b 0 )
if exist ".venv" rmdir /s /q ".venv"
powershell -NoProfile -Command "foreach ($p in @((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Job Finder.lnk'), (Join-Path ([Environment]::GetFolderPath('Programs')) 'Job Finder.lnk'))) { if (Test-Path $p) { Remove-Item -LiteralPath $p } }" >nul 2>&1
echo Done. You can now delete this whole folder.
pause
exit /b 0
